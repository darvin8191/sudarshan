"""A close above the freeze quantity, sent as two orders, that Upstox or the sandbox refused whole
(M6.9, v0.29.0: `split_close.py`).

By the scalping terminal's Close, by an approval in the Action Center and by a stop that is hit, over a
fake Upstox account and the real sandbox (`approvals_world.py`): a refusal of every part reads as a
refusal and leaves no hold; one part placed, or one whose answer is not known, reads as it did.
"""

from __future__ import annotations

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, KEY, WORLDS, Reply, refusal

from sudarshan.books import approved, exit_guard, split_close, surface_exits

FREEZE = 1755  # NIFTY's freeze quantity in whole lots, as `route_world` gives it
HELD = 2 * FREEZE
NO_FUNDS = "You need to add Rs 500 to place this order"
CLOSED = "The market is closed"
LOST = httpx.ReadTimeout("The read operation timed out")
CLOSE = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "action": "SELL"}


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


@pytest.fixture
def told(monkeypatch):
    """The events published, by class."""
    from utils.event_bus import bus

    events: list = []
    monkeypatch.setattr(bus, "publish", events.append)
    return lambda: [type(each).__name__ for each in events if each.api_type == "splitorder"]


def _refuse(world, words: str = NO_FUNDS, times: int = 2) -> None:
    """The next ``times`` orders are refused in plain words."""
    if world.pipe == "live":
        world.upstox.says = [refusal(words)] * times
        return
    import services.sandbox_service as sandbox

    real, left = sandbox.sandbox_place_order, [words] * times

    def place(*args, **kwargs):
        if left:
            return False, {"status": "error", "message": left.pop(), "mode": "analyze"}, 400
        return real(*args, **kwargs)

    world.monkeypatch.setattr(sandbox, "sandbox_place_order", place)


def _close(world, quantity: int = HELD) -> tuple[int, dict]:
    """The terminal's Close of the whole position, sent at once."""
    world.fresh()
    world.switch(world.pipe, "auto")
    reply = world.post(
        "/scalping/api/close_leg",
        quantity=quantity,
        expected_mode=world.pipe,
        may_wait=True,
        **CLOSE,
    )
    return reply.status_code, reply.get_json()


def _holds() -> set:
    return exit_guard.EXITS.placed_lately("live")


@pytest.mark.parametrize(
    "parts", [[FREEZE, FREEZE], [FREEZE, 65]], ids=["equal", "a small last one"]
)
def test_refused_whole_it_says_why_holds_nothing_and_the_next_close_goes(world, told, parts):
    held = sum(parts)
    world.hold(held)
    world.sent_now()
    _refuse(world)
    code, answer = _close(world, held)
    assert (code, answer["status"], answer["message"]) == (400, "error", NO_FUNDS)
    assert [part["status"] for part in answer["results"]] == ["error", "error"]
    # The page takes a sandbox answer as said already, by the event.
    assert answer.get("mode") == ("analyze" if world.pipe == "analyze" else None)
    # Not a completed split: that alerts on Telegram, and a refused stop tries every few seconds.
    assert told() == ["OrderFailedEvent"]
    assert (world.net(), _holds()) == (held, set())
    world.sent_now()
    code, answer = _close(world, held)
    assert (code, answer["status"], world.net()) == (200, "success", 0)
    assert world.sent_now() == [("SELL", each, "MARKET") for each in parts]


def test_two_reasons_are_both_said(live):
    live.hold(HELD)
    live.upstox.says = [refusal(NO_FUNDS), refusal(CLOSED)]
    assert _close(live)[1]["message"] == f"{NO_FUNDS}. {CLOSED}."


def test_a_refusal_without_a_word_is_still_one(live):
    live.hold(HELD)
    live.upstox.says = [refusal("")] * 2
    code, answer = _close(live)
    assert (code, _holds()) == (400, set())
    assert answer["message"] == "The order was refused, and no reason was given."


def test_never_sent_because_the_broker_s_queue_was_too_long_is_a_refusal_too(live):
    from broker.upstox.api import order_api
    from utils.broker_backpressure import BROKER_BUSY_MESSAGE, BrokerBusyError

    def busy(*_args):
        raise BrokerBusyError(BROKER_BUSY_MESSAGE)

    live.hold(HELD)
    live.monkeypatch.setattr(order_api, "place_order_api", busy)
    code, answer = _close(live)
    assert (code, answer["message"], _holds()) == (400, BROKER_BUSY_MESSAGE, set())


@pytest.mark.parametrize(
    ("says", "parts", "unknown"),
    [
        ([None, refusal(NO_FUNDS)], ["success", "error"], None),
        ([refusal(NO_FUNDS), None], ["error", "success"], None),
        ([refusal(NO_FUNDS), LOST], ["error", "error"], 1),
        ([None, LOST], ["success", "error"], 1),
        ([LOST, LOST], ["error", "error"], 2),
        ([refusal(NO_FUNDS), Reply(502, {"message": "Bad gateway"})], ["error", "error"], 1),
        ([None, Reply(500, {"message": "Try again"})], ["success", "error"], 1),
    ],
    ids=[
        "one placed, then refused",
        "refused, then placed",
        "one not answered",
        "one placed, one not answered",
        "none answered",
        "one that a gateway answered",
        "one Upstox failed on",
    ],
)
def test_one_part_that_may_have_gone_reads_as_it_did_and_is_held(live, told, says, parts, unknown):
    live.hold(HELD)
    live.upstox.says = list(says)
    code, answer = _close(live)
    assert (code, answer["status"]) == (200, "success")
    assert [part["status"] for part in answer["results"]] == parts
    assert answer.get(surface_exits.PARTS_UNKNOWN) == unknown
    assert told() == ["SplitCompletedEvent"]
    assert _holds() == {("NFO", CONTRACT, "NRML")}


@pytest.mark.parametrize("second", [refusal(NO_FUNDS), LOST], ids=["refused", "not answered"])
def test_the_next_close_goes_beside_no_part_that_may_still_be_on_its_way(live, second):
    """The part that was named has filled. Its hold ended with it, and the next close was sized while
    the other was in no book yet: both filled."""
    live.hold(HELD)
    live.upstox.says = [None, second]
    _close(live)
    if second is LOST:  # it reached Upstox, whose order book does not list it yet
        live.upstox.orders[-1]["hidden"] = 100
    sent = live.sent_now()
    code, answer = _close(live)
    if second is LOST:
        assert (code, live.sent_now()) == (409, [])
        assert "is not confirmed" in answer["message"]
        assert live.net() == 0
    else:
        assert (code, live.sent_now(), live.net()) == (200, [("SELL", FREEZE, "MARKET")], 0)
    assert sent == [("SELL", FREEZE, "MARKET")] * 2


def test_once_it_can_be_told_what_is_left_goes(live, monkeypatch):
    """The part whose answer was lost never reached Upstox."""

    def cut_off():
        raise LOST

    live.hold(HELD)
    live.upstox.on = {"place": [None, cut_off]}
    _close(live)
    assert (live.sent_now(), live.net()) == ([("SELL", FREEZE, "MARKET")], FREEZE)
    assert _close(live)[0] == 409 and live.sent_now() == []
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", 0.0)
    assert _close(live)[0] == 200
    assert (live.sent_now(), live.net()) == ([("SELL", FREEZE, "MARKET")], 0)


def test_refused_whole_an_approval_says_so_and_ends(world):
    world.hold(HELD)
    number = world.leave("close", quantity=HELD)
    _refuse(world)
    answer = world.approve(number)
    says = f"The order was approved, but it was not placed. {NO_FUNDS}."
    assert (answer["code"], answer["message"]) == (400, says)
    assert (world.net(), world.state(number), _holds()) == (HELD, ("approved", "rejected"), set())


@pytest.mark.parametrize("second", [LOST, Reply(502, {"message": "Bad gateway"})])
def test_an_approval_with_one_part_out_says_what_is_not_known_of_the_other(live, second):
    live.hold(HELD)
    number = live.leave("close", quantity=HELD)
    live.upstox.says = [None, second]
    answer = live.approve(number)
    assert answer["message"] == (
        "Approved. 1 of its 2 orders went out; the rest are not confirmed and may have gone through. "
        "Check Orders before you place any of them again."
    )


def test_an_approval_with_a_part_that_may_have_gone_is_not_confirmed(live):
    live.hold(HELD)
    number = live.leave("close", quantity=HELD)
    live.upstox.says = [refusal(NO_FUNDS), LOST]
    answer = live.approve(number)
    assert (answer["code"], answer["message"]) == (502, approved.NOT_CONFIRMED)
    assert _holds() == {("NFO", CONTRACT, "NRML")}


def _stop(world):
    """The server's own watch, with one stop set, and the call that says it was hit."""
    from database.scalping_db import get_active_sl_states, upsert_sl_state
    from services.scalping_risk_monitor_service import ScalpingRiskMonitor

    monitor = ScalpingRiskMonitor()
    world.monkeypatch.setattr(monitor, "_resolve_auth", lambda: (KEY, None, None))  # as it answers
    world.monkeypatch.setattr(monitor, "_unsubscribe", lambda symbols: None)
    world.monkeypatch.setattr(monitor, "_emit_update", lambda *args, **kwargs: None)
    where = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "mode": world.pipe}
    upsert_sl_state({**where, "side": "BUY", "quantity": HELD, "entry_price": 110.0,
                     "current_sl": 101.0})  # fmt: skip

    def hit() -> list:
        world.fresh()
        monitor._exit_worker(f"NFO:{CONTRACT}:NRML", dict(where), "sl", 100.0)
        return get_active_sl_states(mode=world.pipe)

    return hit


def test_a_stop_refused_whole_stays_and_is_tried_again(world, told):
    """It was dropped as done, and nobody watched the position."""
    world.hold(HELD)
    world.switch(world.pipe, "auto")
    hit = _stop(world)
    _refuse(world)
    assert len(hit()) == 1 and world.net() == HELD
    assert told() == ["OrderFailedEvent"]
    assert hit() == [] and world.net() == 0


@pytest.mark.parametrize("named", [True, False], ids=["the app's own", "an outside platform's"])
def test_any_other_split_order_is_answered_as_it_was(world, told, named):
    """Neither closes by a surface of ours, so OpenAlgo's answer stands, whoever sends it."""
    world.switch(world.pipe, "auto")
    _refuse(world)
    body = {**CLOSE, "quantity": 130, "splitsize": 65, "strategy": "TradingView"}
    more = {"expected_mode": world.pipe} if named else {}
    reply = world.post("/api/v1/splitorder", **body, **more)
    answer = reply.get_json()
    parts = [{"order_num": n, "quantity": 65, "status": "error"} for n in (1, 2)]
    words = [part.pop("message") for part in answer["results"]]
    assert (reply.status_code, answer) == (
        200,
        {
            "status": "success",
            "total_quantity": 130,
            "split_size": 65,
            "results": parts,
            **({"mode": "analyze"} if world.pipe == "analyze" else {}),
        },
    )
    assert all(NO_FUNDS in each for each in words)
    assert told() == ["SplitCompletedEvent"]


def test_what_is_counted_ends_with_the_close():
    with pytest.raises(RuntimeError), split_close.asked():
        split_close.part_not_placed(400)
        raise RuntimeError
    split_close.part_not_placed(400)
    assert split_close.refused_whole([{"status": "error"}], "live", {}, {}) is None


def test_a_part_whose_answer_was_lost_is_no_refusal_whatever_its_code():
    """A broker module may answer a lost connection with a code of its own (`split_order_service`)."""
    with split_close.asked():
        split_close.part_not_placed(400, ["POST api.example"])
        assert split_close.refused_whole([{"status": "error"}], "live", {}, {}) is None
