"""A close that waited for approval goes at what is held when it is approved (M6.9, v0.28.0:
`kept.a_close`, `approved.close`).

The scalping terminal's Close through its own route, kept by OpenAlgo's own Action Center and approved
on its own route, in Live and in Analyze (`route_world.py`): only the two ends and what they hold are
stand-ins. `vectors/approved_close.json` holds what each case sends and says. One file more runs the
sandbox itself (`test_the_real_sandbox...`).
"""

# ruff: noqa: F811 - a fixture is imported

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import route_world
from route_world import KEY, LOT, OWNER, X
from test_books_sandbox_day import (  # noqa: F401 - the real sandbox, a throwaway file, no network
    USER,
    _no_outside_connection,
    sandbox,
)

from sudarshan.books import approved, exit_guard, expected_mode, kept, surface_exits

VECTORS = json.loads((Path(__file__).parent / "vectors" / "approved_close.json").read_text())
POSITION = ("NFO", X, "MIS")
PIPES = ["live", "analyze"]
END = {"live": "upstox", "analyze": "sandbox"}
OTHER = {"live": "analyze", "analyze": "live"}
#: `route_world` puts stand-ins there for each test; the one reads through the other.
REAL = {name: getattr(surface_exits, name) for name in ("upstox_book", "upstox_books")}


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    route_world.Routes.forget()


@pytest.fixture
def world(monkeypatch):
    made = route_world.Routes(monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0  # no claim is left behind, whatever became of the approval
    made.rest()


def _hold(world, held, working=0, side="SELL") -> None:
    """What both ends say is held now; None: their books cannot be read."""
    import services.sandbox_service as sandbox

    row = {"symbol": X, "exchange": "NFO", "product": "MIS"}
    order = {**row, "action": side, "quantity": working, "pricetype": "MARKET",
             "order_status": "open"}  # fmt: skip
    book = (
        surface_exits.Book(positions_read=False)
        if held is None
        else surface_exits.Book(
            statuses={},
            held=held,
            working=(exit_guard.WorkingOrder(side, working, "MARKET"),) if working else (),
        )
    )
    patch = world.monkeypatch.setattr
    patch(surface_exits, "upstox_book", lambda *args: book)
    patch(sandbox, "sandbox_get_positions", lambda *args: (
        (False, {"status": "error", "message": "Error getting positions"}, 500) if held is None
        else (True, {"data": [{**row, "quantity": held}, {**row, "symbol": "SBIN", "quantity": 9}]},
              200)
    ))  # fmt: skip
    patch(sandbox, "sandbox_get_orderbook",
          lambda *args: (True, {"data": {"orders": [order] if working else []}}, 200))  # fmt: skip


def _close(world, pipe, side="SELL", quantity=LOT, **more) -> int:
    """The terminal's Close, left waiting: its number in the Action Center."""
    world.switch(pipe, "semi_auto")
    # Sized, as the terminal sizes it, on what is held as it is pressed.
    _hold(world, quantity if side == "SELL" else -quantity)
    asked = {"action": side, "quantity": quantity, "expected_mode": pipe, "may_wait": True, **more}
    did = world.ask("/scalping/api/close_leg", **asked)
    assert (did["status"], did["sent"], len(did["waiting"])) == (200, [], 1)
    return json.loads(did["answer"])["pending_order_id"]


def _approve(world, number: int, pipe: str) -> tuple[list[tuple], dict]:
    """What the approval sent, as ``(end, side, quantity)``, and its answer."""
    did = world.ask(f"/action-center/approve/{number}", expected_mode=pipe)
    sent = [(end, order["action"], int(order["quantity"])) for end, _call, order in did["sent"]]
    return sent, {"code": did["status"], **json.loads(did["answer"])}


def _row(number: int):
    from database.action_center_db import db_session, get_pending_order_by_id

    db_session.remove()
    row = get_pending_order_by_id(number)
    return row.status, row.broker_status


@pytest.mark.parametrize("pipe", PIPES)
@pytest.mark.parametrize("case", VECTORS, ids=[case["what"] for case in VECTORS])
def test_an_approved_close_goes_at_what_is_held_then_and_says_what_it_did(world, case, pipe):
    number = _close(world, pipe, case["side"], case["asked"])
    _hold(world, case["held"], case.get("working", 0), case["side"])
    sent, answer = _approve(world, number, pipe)
    assert sent == [(END[pipe], case["side"], quantity) for quantity in case["sends"]]
    says = case.get("says")
    says = says[pipe] if isinstance(says, dict) else says
    if case["sends"]:
        assert answer["code"] == 200
        assert answer["message"] == (says or "Order approved and executed successfully")
        assert _row(number) == ("approved", "open")
    else:
        assert (answer["code"], answer["message"]) == (424, says)
        # It ends there: not waiting, not "being sent", and one approval is one attempt.
        assert _row(number) == ("approved", "no_action")
    assert world.waiting() == []


@pytest.mark.parametrize("pipe", PIPES)
def test_two_closes_of_one_position_approved_together_close_it_once(world, pipe):
    """Close pressed twice, or a Close and the stop's: the second finds it closed."""
    numbers = [_close(world, pipe), _close(world, pipe)]
    world.on_send = lambda call: _hold(world, 0)  # filled as it reaches the end
    did = world.ask("/action-center/approve-all", expected_mode=pipe)
    body = json.loads(did["answer"])
    assert [(end, order["action"]) for end, _call, order in did["sent"]] == [(END[pipe], "SELL")]
    assert (body["status"], body["approved_count"], body["executed_count"]) == ("warning", 2, 1)
    assert body["message"].startswith("1 of 2 approved orders went out. ")
    assert sorted(_row(number) for number in numbers) == [
        ("approved", "no_action"), ("approved", "open"),
    ]  # fmt: skip


@pytest.mark.parametrize("named", [True, False], ids=["the page", "a page of v0.27.0"])
@pytest.mark.parametrize("pipe", PIPES)
def test_approve_all_sends_the_closes_first(world, pipe, named):
    """A Close left waiting, its position exited by hand since, and a newer buy of the contract: the
    newest went first, and the old Close then found the buy held and sold it."""
    from database.action_center_db import PendingOrder, db_session

    old = _close(world, pipe)
    PendingOrder.query.filter_by(id=old).update({"created_at": datetime(2026, 12, 1, 10, 15)})
    db_session.commit()
    _hold(world, 0)
    entry = world.post("/scalping/api/order", expected_mode=pipe).get_json()["pending_order_id"]
    world.on_send = lambda call: _hold(world, LOT)  # it is held as soon as it reaches the end
    did = world.ask("/action-center/approve-all", **({"expected_mode": pipe} if named else {}))
    assert [(end, order["action"]) for end, _call, order in did["sent"]] == [(END[pipe], "BUY")]
    assert (_row(old), _row(entry)) == (("approved", "no_action"), ("approved", "open"))


@pytest.mark.parametrize("newest", ["the sell", "the close"])
@pytest.mark.parametrize("pipe", PIPES)
def test_approve_all_sends_a_sell_of_the_same_contract_before_its_close(world, pipe, newest):
    """An alert's sell and a Close of one position both wait. With the close first the sell then opened
    a short, and the page said that both were executed. The close is sized at its turn: it goes last,
    and finds nothing left."""
    from database.action_center_db import PendingOrder, db_session

    close = _close(world, pipe)
    asked = {"symbol": X, "exchange": "NFO", "action": "SELL", "product": "MIS",
             "pricetype": "MARKET", "quantity": LOT}  # fmt: skip
    sell = world.post("/api/v1/placeorder", **asked).get_json()["pending_order_id"]
    old = sell if newest == "the close" else close
    PendingOrder.query.filter_by(id=old).update({"created_at": datetime(2026, 12, 1, 10, 15)})
    db_session.commit()
    world.on_send = lambda call: _hold(world, 0)  # filled as it reaches the end
    did = world.ask("/action-center/approve-all", expected_mode=pipe)
    assert [(end, order["action"]) for end, _call, order in did["sent"]] == [(END[pipe], "SELL")]
    assert (_row(sell), _row(close)) == (("approved", "open"), ("approved", "no_action"))


def test_without_a_close_approve_all_keeps_its_order_newest_first():
    rows = [SimpleNamespace(id=n, order_data=text) for n, text in enumerate((
        '{"symbol": "A"}', "not an order", '{"sudarshan": {"closes": true}}', "[]", None,
        '{"sudarshan": {"decided_in": "live", "opens": true}}', '{"sudarshan": {"closes": true}}',
    ))]  # fmt: skip
    assert [row.id for row in kept.Press(rows).orders] == [2, 6, 0, 1, 3, 4, 5]
    del rows[6], rows[2]
    assert kept.Press(rows).orders == rows


@pytest.mark.parametrize("pipe", PIPES)
def test_two_closes_approved_at_the_same_moment_from_two_screens_send_one(world, pipe):
    """The second approval comes while the first is on its way to the end."""
    first, second = _close(world, pipe), _close(world, pipe)
    beside = []

    def approve_the_other(call):
        world.on_send = lambda call: None
        client = route_world.Routes._app().test_client()
        with client.session_transaction() as session:
            session.update(user=OWNER, broker="upstox", logged_in=True)
        reply = client.post(f"/action-center/approve/{second}", json={"expected_mode": pipe})
        beside.append((reply.status_code, reply.get_json()["message"]))

    world.on_send = approve_the_other
    sent, _answer = _approve(world, first, pipe)
    assert sent == [(END[pipe], "SELL", LOT)]
    [(code, said)] = beside
    assert code == 424
    assert said.startswith(
        "Approved, but nothing was sent. An exit for NIFTY 25900 CE is already on its way (sent "
    )
    assert _row(second) == ("approved", "no_action")


@pytest.mark.parametrize("pipe", PIPES)
def test_a_close_refused_a_moment_ago_is_never_an_approval_s_answer(world, pipe):
    """The terminal and a strategy are answered from one refusal for two seconds, without a read
    (`surface_exits.REFUSALS`). An approval ends the order, so it said "no longer held" of a
    position still held, for good: it reads the books itself."""
    number = _close(world, pipe)
    _hold(world, 0)  # for a moment the books show nothing held, and Close is pressed again
    again = world.ask("/scalping/api/close_leg", expected_mode=pipe, may_wait=True)
    assert again["sent"] == []
    _hold(world, LOT)
    sent, answer = _approve(world, number, pipe)
    assert (sent, answer["code"]) == ([(END[pipe], "SELL", LOT)], 200)


@pytest.mark.parametrize("pipe", PIPES)
def test_each_approval_reads_the_books_for_itself(world, pipe):
    first, second = _close(world, pipe), _close(world, pipe)
    _hold(world, None)
    sent, answer = _approve(world, first, pipe)
    assert (sent, answer["code"]) == ([], 424) and "could not be read" in answer["message"]
    _hold(world, LOT)
    assert _approve(world, second, pipe)[0] == [(END[pipe], "SELL", LOT)]


def test_an_approval_that_sent_nothing_is_no_other_close_s_answer(world):
    number = _close(world, "live")
    _hold(world, 0)
    assert _approve(world, number, "live")[0] == []
    _hold(world, LOT)
    world.switch("live", "auto")
    did = world.ask("/scalping/api/close_leg", expected_mode="live", may_wait=True)
    assert (did["status"], len(did["sent"])) == (200, 1)


@pytest.mark.parametrize("pipe", PIPES)
def test_an_approval_beside_an_exit_of_the_same_position_sends_nothing(world, pipe):
    number = _close(world, pipe)
    with exit_guard.EXITS.one(pipe if pipe == "live" else "sandbox", POSITION) as busy:
        assert busy is None
        sent, answer = _approve(world, number, pipe)
    assert (sent, answer["code"]) == ([], 424)
    assert "already on its way" in answer["message"]


def test_an_exit_pressed_while_an_approved_close_goes_is_refused(world):
    """The other way round: the approval holds the position like every other exit, until it is
    noted; the next exit of it then waits for the order book."""
    number = _close(world, "live")
    beside = []
    world.on_send = lambda call: beside.append(exit_guard.EXITS.why_busy("live", POSITION))
    sent, _answer = _approve(world, number, "live")
    assert sent == [("upstox", "SELL", LOT)]
    assert "already on its way" in beside[0]
    assert exit_guard.EXITS.placed_lately("live") == {POSITION}
    working = exit_guard.EXITS.hold_verdict("live", POSITION, {"261227000001": "open"})
    assert "still working" in working


def test_an_earlier_exit_not_seen_ended_holds_the_approval_back(world):
    number = _close(world, "live")
    exit_guard.EXITS.placed("live", POSITION, ("261227009999",), "SELL")
    book = surface_exits.Book(statuses={"261227009999": "open"}, held=LOT)
    world.monkeypatch.setattr(surface_exits, "upstox_book", lambda *args: book)
    sent, answer = _approve(world, number, "live")
    assert (sent, answer["code"]) == ([], 424)
    assert "still working" in answer["message"]


def test_a_contract_upstox_s_positions_do_not_list_is_looked_at_in_the_upstox_app(
    world, monkeypatch
):
    """Upstox's own two reads, as it answers them: traded an hour ago, and no row of it. There is no
    Exit for it in Positions either, where the page sent him."""
    from broker.upstox.api import order_api as upstox

    number = _close(world, "live")
    for name, real in REAL.items():
        monkeypatch.setattr(surface_exits, name, real)
    monkeypatch.setattr(upstox, "_position_rows", lambda *_: [])
    order = {"order_id": "1", "instrument_token": "NSE_FO|1001", "exchange": "NFO", "product": "I",
             "transaction_type": "SELL", "status": "complete", "filled_quantity": LOT,
             "exchange_timestamp": "2026-12-28 09:16:03"}  # fmt: skip
    monkeypatch.setattr(upstox, "_read_order_rows", lambda *_: [order])
    sent, answer = _approve(world, number, "live")
    assert (sent, answer["code"]) == ([], 424)
    assert answer["message"] == (
        "Approved, but nothing was sent. Upstox's positions do not list NIFTY 25900 CE just now, so "
        "how much you hold of it is not known. Look in the Upstox app, and close it there with a "
        "market order if it is still open."
    )
    assert _row(number) == ("approved", "no_action")


def test_a_close_whose_answer_never_came_is_not_confirmed_and_holds_the_position(world):
    number = _close(world, "live")
    world.broker_says["place_order_api"] = TimeoutError("The read operation timed out")
    sent, answer = _approve(world, number, "live")
    assert sent == [("upstox", "SELL", LOT)]
    assert answer["code"] >= 500 and answer["message"] == approved.NOT_CONFIRMED
    assert exit_guard.EXITS.placed_lately("live") == {POSITION}
    assert _row(number) == ("approved", "rejected")


@pytest.mark.parametrize("pipe", PIPES)
@pytest.mark.parametrize("named", [True, False])
def test_a_close_approved_after_a_switch_waits_on_and_reads_no_book(world, pipe, named):
    """Whoever asked: the terminal's page, or the server's watch of a stop, which has no request."""
    number = _close(world, pipe, **({} if named else {"expected_mode": None}))
    world.switch(OTHER[pipe])
    world.monkeypatch.setattr(surface_exits, "upstox_book", lambda *args: 1 / 0)
    sent, answer = _approve(world, number, OTHER[pipe])
    assert (sent, answer["code"], answer["message"]) == ([], 412, kept.still_waits(pipe))
    assert _row(number) == ("pending", None)


def test_a_switch_that_lands_between_the_look_and_the_send_sends_nothing(world, monkeypatch):
    import services.place_order_service as service

    number = _close(world, "analyze")
    real = service.get_analyze_mode
    monkeypatch.setattr(service, "get_analyze_mode", lambda: world.switch("live") or real())
    sent, answer = _approve(world, number, "analyze")
    assert (sent, answer["code"], answer["platform_mode"]) == ([], 412, "live")
    assert _row(number) == ("pending", None)


def test_the_stop_s_own_exit_waits_as_a_close_too(world):
    """`services/scalping_risk_monitor_service.py` sends it from a thread, with no request."""
    from blueprints.scalping import _reducing_exit

    world.switch("live", "semi_auto")
    ok, answer, _status = _reducing_exit(X, "NFO", "MIS", "SELL", LOT, None, None, KEY)
    assert ok and answer["mode"] == "semi_auto"
    [[kind, order]] = world.waiting()
    assert kind == "placeorder" and order[kept.KEY] == {"decided_in": "live", "closes": True}
    _hold(world, 0)
    sent, said = _approve(world, answer["pending_order_id"], "live")
    assert (sent, said["code"]) == ([], 424)


def test_only_a_close_is_sized_an_order_goes_as_it_was_placed(world):
    """Control: a Buy, and an alert's own sell, are orders: what is held is nobody's business."""
    world.switch("live", "semi_auto")
    for route, more in (("/scalping/api/order", {}), ("/api/v1/placeorder", {"action": "SELL"})):
        number = world.post(route, **more).get_json()["pending_order_id"]
        _hold(world, 0)
        sent, answer = _approve(world, number, "live")
        assert answer["code"] == 200 and [quantity for _end, _side, quantity in sent] == [LOT]


def test_the_page_is_told_that_it_is_a_close(world):
    _close(world, "live")
    [order] = world.client.get("/action-center/api/data").get_json()["data"]["orders"]
    assert (order["closes"], order["placed_in"]) == (True, "Live")
    assert kept.KEY not in order["raw_order_data"]


def test_a_mark_left_over_from_one_close_never_reaches_the_next_order():
    with kept.a_close(expected_mode.LIVE):
        assert kept.noted({"symbol": X})[kept.KEY]["closes"] is True
    assert kept.noted({"symbol": X}) == {"symbol": X}
    with pytest.raises(RuntimeError), kept.a_close(expected_mode.LIVE):
        raise RuntimeError
    assert kept.noted({"symbol": X}) == {"symbol": X}


# -- the sandbox itself ------------------------------------------------------------------------------


@pytest.fixture
def real_sandbox(sandbox, monkeypatch):
    import services.sandbox_service as service
    from database import settings_db
    from sandbox.position_manager import PositionManager

    settings_db.init_db()
    settings_db.set_analyze_mode(True)
    monkeypatch.setattr(service, "get_user_id_from_apikey", lambda key: USER)
    # The positions are read with their price: a fixed one, or each run asked Upstox for it.
    quote = {"ltp": 800.0}
    monkeypatch.setattr(PositionManager, "_fetch_quote", lambda self, symbol, exchange: quote)
    monkeypatch.setattr(
        PositionManager, "_fetch_quotes_batch", lambda self, symbols: dict.fromkeys(symbols, quote)
    )
    yield sandbox
    settings_db.set_analyze_mode(False)
    settings_db.db_session.remove()


@pytest.mark.parametrize(("held", "goes"), [(10, 10), (4, 4), (0, 0), (-4, 0)])
def test_the_real_sandbox_s_rows_size_it(real_sandbox, held, goes):
    from decimal import Decimal

    from database.sandbox_db import SandboxPositions, db_session

    db_session.add(SandboxPositions(
        user_id=USER, symbol="SBIN", exchange="NSE", product="MIS", quantity=held,
        average_price=Decimal("790"), ltp=Decimal("800"), margin_blocked=Decimal("7900"),
    ))  # fmt: skip
    db_session.commit()
    db_session.remove()
    order = {"strategy": "Scalping", "symbol": "SBIN", "exchange": "NSE", "action": "SELL",
             "pricetype": "MARKET", "product": "MIS", "quantity": 10}  # fmt: skip
    with expected_mode.expecting("analyze"):
        ok, answer, status = approved.close("placeorder", order, "KEY", "token", "upstox")
    db_session.remove()
    left = SandboxPositions.query.filter_by(user_id=USER, symbol="SBIN").one().quantity
    assert (ok, int(left)) == (bool(goes), held - goes), (answer, status)
    assert answer.get("sent_quantity") == (goes if 0 < goes < 10 else None)
    assert len(exit_guard.EXITS) == 0
