"""Approve all, pressed on every pair of orders that can wait for one contract (M6.9, v0.29.0:
`kept.Press`).

`vectors/approve_all_pairs.json` holds the pairs: what is held as they are left waiting, the orders
from the oldest, and how the press must end: what is held, what rests, and which order waits on. Each
goes through the real route, in Live over a fake Upstox account and in Analyze over the real sandbox
(`approvals_world.py`), left waiting in either order, for a long position and turned round for a
short one. Whatever the pair: one press never turns a position that nobody asked it to, and leaves no
order resting for a position it closed.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import approvals_world
import httpx
import pytest
from approvals_world import LOT, NAME, PRICE, SHARE, WORLDS, refusal

from sudarshan.books import exit_guard, kept

PAIRS = json.loads((Path(__file__).parent / "vectors" / "approve_all_pairs.json").read_text())
FLIP = {"SELL": "BUY", "BUY": "SELL"}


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


def _turned(pair: dict) -> dict:
    """The same pair for a short position: every side, sign and distance from the price the other way."""
    rows = [
        {**row, "side": FLIP[row["side"]],
         **({"price": 2 * PRICE - row["price"]} if "price" in row else {})}
        for row in pair["rows"]
    ]  # fmt: skip
    resting = [[FLIP[side], quantity, kind] for side, quantity, kind in pair["resting"]]
    return {**pair, "held": -pair["held"], "net": -pair["net"], "rows": rows, "resting": resting}


def _leave(world, row: dict) -> int:
    more = {key: row[key] for key in ("price",) if key in row}
    who = "app" if row["who"] == "not compared" else row["who"]
    number = world.leave(who, row["side"], row["quantity"], row["kind"], **more)
    if row["who"] == "not compared":
        world.rewrite(number, {"decided_in": world.pipe})
    return number


def _waiting(world, pair: dict, turned_order: bool) -> list[int]:
    """Leave the pair waiting, the last one first when ``turned_order``; the numbers as listed."""
    world.hold(pair["held"])
    rows = list(enumerate(pair["rows"]))
    numbers = dict.fromkeys(range(len(rows)), 0)
    for at, row in reversed(rows) if turned_order else rows:
        numbers[at] = _leave(world, row)
    if pair.get("gone"):
        world.closed_by_hand("SELL" if pair["held"] > 0 else "BUY", abs(pair["held"]))
    return list(numbers.values())


#: Each pair for a long position in either order, and turned round for a short one. An entry is newer
#: than a close whose position is gone: left waiting before it, it would be what the close was for.
WAYS = [
    pytest.param(pair, way, id=f"{pair['what']}, {way}")
    for pair in PAIRS
    for way in ("long", "long, the first is newer", "short")
    if way != "long, the first is newer" or not pair.get("gone")
]


@pytest.mark.parametrize(("pair", "way"), WAYS)
def test_a_press_ends_as_the_pair_says(world, pair, way):
    pair = _turned(pair) if way == "short" else pair
    numbers = _waiting(world, pair, way.endswith("newer"))
    said = world.approve_all()
    assert (world.net(), sorted(map(list, world.resting()))) == (
        pair["net"], sorted(pair["resting"]),
    ), said  # fmt: skip
    waits = [at for at, number in enumerate(numbers) if world.state(number) == ("pending", None)]
    assert waits == pair["waits"], said
    if waits:
        assert said["status"] == "warning" and "still waits here" in said["message"]


# -- the same, when Upstox is slow, silent or says no ---------------------------------------------------------

#: The pairs that only close: whatever becomes of one of them, no more than is held may go.
CLOSING = [
    pair for pair in PAIRS
    if not pair.get("gone") and pair["held"] > 0
    and all(row["side"] == "SELL" and row["quantity"] <= pair["held"] for row in pair["rows"])
]  # fmt: skip


def _sound(live, held: int, said: dict) -> None:
    """Never the other way round, never more resting than is held, each for itself."""
    net = live.net()
    assert 0 <= net <= held, (said, live.upstox.sent)
    assert all(side == "SELL" and quantity <= net for side, quantity, _kind in live.resting()), said


def _went_wrong(live, how: str) -> None:
    lost = httpx.ReadTimeout("The read operation timed out")
    if how == "each is listed late":
        live.upstox.unlisted_for = 1
    elif how == "the first answer is lost":
        live.upstox.says = [lost]
    elif how == "the first answer is lost, and it is listed late":
        live.upstox.says, live.upstox.unlisted_for = [lost], 1
    elif how == "the first is refused":
        live.upstox.says = [refusal()]
    elif how == "the first fills in part, and works on":
        live.upstox.fills = [LOT // 5]
    elif how == "the order book does not answer":
        live.upstox.down.add("orders")


@pytest.mark.parametrize(
    "how",
    ["each is listed late", "the first answer is lost",
     "the first answer is lost, and it is listed late", "the first is refused",
     "the first fills in part, and works on", "the order book does not answer"],
)  # fmt: skip
@pytest.mark.parametrize("pair", CLOSING, ids=[pair["what"] for pair in CLOSING])
def test_whatever_upstox_does_with_the_first_no_more_than_is_held_goes(live, pair, how):
    numbers = _waiting(live, pair, turned_order=False)
    _went_wrong(live, how)
    said = live.approve_all()
    _sound(live, pair["held"], said)
    # And after it: Upstox answers again, everything still at work fills, he rejects an alert's order
    # that was left waiting, as he is told to, and presses once more.
    for number in numbers:
        if not live.note(number) and live.state(number)[0] == "pending":
            live.client.post(f"/action-center/reject/{number}", json={"reason": "told to"})
    live.upstox.down.clear()
    live.upstox.says, live.upstox.fills = [], []
    for order in live.upstox.orders:
        order["hidden"] = 0
        if order["order_type"] == "MARKET" and order["status"] == "open":
            order.update(status="complete", filled_quantity=order["quantity"], pending_quantity=0)
    again = live.approve_all() if live.waiting() else {}
    _sound(live, pair["held"], again)


# -- what the page says of it -----------------------------------------------------------------------------------


def test_an_alert_s_order_left_waiting_says_why_and_goes_when_it_is_approved_by_itself(world):
    world.hold(LOT)
    alert, _close = world.leave("alert", kind="LIMIT"), world.leave("app")
    said = world.approve_all()
    assert said["message"] == (
        f"1 of 2 approved orders went out. {NAME}: Nothing was sent, and this order still waits here, "
        f"because a close of the same contract was approved with it. You hold no {NAME} as NRML now, so "
        "this would open a sell position. Approve it by itself if you mean to open one, or reject it."
    )
    world.sent_now()
    assert world.approve(alert)["message"] == "Order approved and executed successfully"
    assert world.sent_now() == [("SELL", LOT, "LIMIT")]


def test_an_alert_s_limit_exit_to_a_size_is_left_waiting_without_a_guess(world):
    world.hold(LOT)
    world.leave("smart", kind="LIMIT")
    world.leave("app")
    assert world.approve_all()["message"].endswith(
        "Nothing was sent, and this order still waits here, because a close of the same contract was "
        "approved with it. Approve it by itself if you still want it, or reject it."
    )


def test_a_protect_goes_after_a_sale_of_the_same_shares(world):
    world.in_holdings(50)
    shares = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}
    protect = world.leave_protect(50)
    sale = world.leave("app", quantity=50, **shares)
    said = world.approve_all()
    assert "no SBIN left to protect" in said["message"]
    assert (world.state(sale)[0], world.state(protect)) == ("approved", ("approved", "no_action"))
    assert not [call for _end, call, _asked in world.sent if "gtt" in call]


# -- the turns ---------------------------------------------------------------------------------------------------


def _row(number: int, api_type: str = "placeorder", note: dict | None = None, **order):
    body = {"symbol": "X", "exchange": "NFO", "product": "MIS", "action": "SELL", **order}
    if note is not None:
        body[kept.KEY] = note
    return SimpleNamespace(id=number, api_type=api_type, order_data=json.dumps(body))


CLOSES, OPENS = {"decided_in": "live", "closes": True}, {"decided_in": "live", "opens": True}
SENT = (True, {"status": "success", "orderid": "1"}, 200)


def _turns(rows) -> list[int]:
    return [row.id for row in kept.Press(rows).orders]


def _beside(rows, answers: dict | None = None) -> set[int]:
    """The orders that may only close what is left when their turn comes, each order before them answered as
    ``answers`` says, or gone out."""
    press, beside = kept.Press(rows), set()
    for row in press.orders:
        if press.beside_a_close(row.id):
            beside.add(row.id)
        press.answered(row.id, (answers or {}).get(row.id, SENT))
    return beside


def test_each_goes_in_the_order_in_which_it_could_fill():
    rows = [
        _row(1, pricetype="SL", trigger_price=80, note=CLOSES),
        _row(2, pricetype="LIMIT", price=120, note=CLOSES),
        _row(3, action="BUY", note=OPENS),
        _row(4, pricetype="LIMIT", price=95),
        _row(5, note=CLOSES),
        _row(6),
        _row(7, note={"decided_in": "live"}),
        _row(8, pricetype="SL-M", trigger_price=81),
        _row(9, symbol="Y"),
        _row(10, api_type="placesmartorder", pricetype="LIMIT", price=130),
    ]
    assert _turns(rows) == [6, 5, 7, 4, 2, 10, 1, 8, 3, 9]
    assert _beside(rows) == {4, 8, 10}
    in_turn = kept.Press(rows).orders
    assert kept.Press(in_turn).orders == in_turn and _beside(in_turn) == {4, 8, 10}


def _said(why: str | None, status: int = 424) -> tuple:
    body = {
        "status": "error",
        "message": "no",
        **({"nothing_sent": True, "why": why} if why else {}),
    }
    return False, body, status


@pytest.mark.parametrize(
    ("answer", "held_back"),
    [
        (SENT, True),
        (_said("no_position"), False),
        (_said("other_way"), False),
        (_said("elsewhere"), False),
        (_said("opens"), False),
        (_said("busy"), True),
        (_said("earlier"), True),
        (_said("working"), True),
        (_said("unconfirmed"), True),
        (_said("unseen"), True),
        (
            _said(None, 400),
            True,
        ),  # refused by Upstox: it is held as it was, and what is left says so
        (_said(None, 409), True),  # another request sends this very order
        (_said(None, 500), True),
    ],
)
@pytest.mark.parametrize("note", [OPENS, None], ids=["the ticket's", "an alert's"])
@pytest.mark.parametrize("closing", ["SELL", "BUY"], ids=["a long", "a short"])
def test_a_close_that_found_its_position_gone_holds_back_nothing_of_a_new_one(
    answer, held_back, note, closing
):
    """An entry of the same contract, and its stop: held back, the new position stood without it."""
    rows = [
        _row(1, action=closing, note=CLOSES),
        _row(2, action=FLIP[closing], note=note),
        _row(3, action=closing, pricetype="SL", trigger_price=80, note=note),
    ]
    assert _beside(rows, {1: answer}) == ({3} if held_back else set())


def test_what_goes_as_placed_after_a_close_that_found_its_position_gone():
    gone = {1: _said("no_position")}
    for side in ("BUY", "SELL"):
        alone = _row(3, action=side, pricetype="SL", trigger_price=80)
        assert _beside([_row(1, action=side, note=CLOSES), alone], gone) == {3}  # as old, perhaps
    hedge = _row(3, pricetype="LIMIT", price=95, note=OPENS)
    assert _beside([_row(1, note=CLOSES), hedge], gone) == set()
    others = {"symbol": "Y"}, {"product": "NRML"}, {"exchange": "BFO"}
    for other in others:  # an entry elsewhere has nothing to do with it
        assert _beside([_row(1, note=CLOSES), _row(2, action="BUY", **other), alone], gone) == {3}
    closing_a_short = _row(2, action="BUY", note=CLOSES)
    assert _beside([_row(1, note=CLOSES), closing_a_short, alone], gone) == {3}


def test_two_closes_and_only_one_of_them_found_its_position_gone():
    stop = _row(3, pricetype="SL", trigger_price=80, note=OPENS)
    rows = [_row(1, note=CLOSES), _row(2, note=CLOSES), stop]
    assert _beside(rows, {1: _said("no_position")}) == {3}
    assert _beside(rows, {1: _said("no_position"), 2: _said("no_position")}) == set()


def _basket(number: int, *orders: dict, legs: list[int] | None = None) -> SimpleNamespace:
    note = {"decided_in": "live", **({"closing_legs": legs} if legs else {})}
    where = {"symbol": "X", "exchange": "NFO", "product": "MIS", "pricetype": "MARKET"}
    body = {"orders": [{**where, **each} for each in orders], kept.KEY: note}
    return SimpleNamespace(id=number, api_type="basketorder", order_data=json.dumps(body))


def test_the_same_beside_a_basket_that_closes():
    old = _basket(1, {"action": "SELL"}, {"symbol": "Y", "action": "BUY"}, legs=[0])
    stop = _row(3, pricetype="SL", trigger_price=80)
    new = _basket(2, {"symbol": "Z", "action": "SELL"}, {"action": "BUY"})  # its other half buys X
    assert _turns([new, stop, old]) == [1, 3, 2]
    assert _beside([new, stop, old]) == {3}
    assert _beside([new, stop, old], {1: _said("opens")}) == set()
    assert _beside([stop, old], {1: _said("opens")}) == {3}


def test_an_alert_s_market_order_may_have_closed_what_a_basket_was_for():
    """The basket then finds it gone, but it is this press that closed it."""
    rows = [
        _basket(1, {"action": "SELL"}, legs=[0]),
        _row(2),
        _row(3, pricetype="SL", trigger_price=80, note=OPENS),
    ]
    assert _turns(rows) == [2, 1, 3]
    assert _beside(rows, {1: _said("opens")}) == {3}
    assert _beside(rows, {1: _said("opens"), 2: _said("no_position")}) == set()


@pytest.mark.parametrize("who", ["app", "alert"])
def test_an_entry_and_its_stop_go_beside_an_old_close(world, who):
    """The close's position was closed by hand, and he is in again."""
    world.hold(LOT)
    old = world.leave("app")
    world.closed_by_hand("SELL", LOT)
    entry, stop = world.leave(who, "BUY"), world.leave(who, kind="SL")
    said = world.approve_all()
    assert (world.net(), world.resting()) == (LOT, [("SELL", LOT, "SL")]), said
    assert [world.state(each)[0] for each in (old, entry, stop)] == 3 * ["approved"]


def test_an_alert_s_stop_alone_waits_beside_a_close_that_found_nothing(world):
    world.hold(LOT)
    stop, _close = world.leave("alert", kind="SL"), world.leave("app")
    world.closed_by_hand("SELL", LOT)
    said = world.approve_all()["message"]
    assert (world.net(), world.resting(), world.state(stop)) == (0, [], ("pending", None))
    assert "because a close of the same contract was approved with it." in said


def test_with_no_close_of_the_app_s_own_everything_goes_newest_first_as_it_always_did():
    rows = [
        _row(1),
        _row(2, pricetype="LIMIT", price=95),
        _row(3, note=OPENS),
        _row(4, "basketorder"),
    ]
    assert kept.Press(rows).orders == rows and _beside(rows) == set()


def test_a_buy_that_closes_a_short_takes_the_higher_limit_first():
    rows = [_row(n, action="BUY", pricetype="LIMIT", price=price, note=CLOSES)
            for n, price in ((1, 80), (2, 105), (3, 90))]  # fmt: skip
    assert _turns(rows) == [2, 3, 1]


@pytest.mark.parametrize("mark", [{}, {"opens": True}], ids=["kept by v0.28.0", "by v0.29.0"])
def test_a_buy_of_shares_closes_nothing_so_it_holds_no_alert_s_back(world, mark):
    """A Buy for delivery closes nothing whatever is held, though one v0.28.0 kept does not say so: an
    alert's own Buy of the share beside it goes as it always did."""
    shares = {"symbol": SHARE, "exchange": "NSE", "product": "CNC", "side": "BUY", "kind": "LIMIT"}
    ours = world.leave("app", quantity=5, **shares)
    world.rewrite(ours, {"decided_in": world.pipe, **mark})
    alert = world.leave("alert", quantity=7, price=70, **shares)  # further off: it goes second
    assert world.approve_all()["code"] == 200
    assert [world.state(number)[0] for number in (ours, alert)] == ["approved", "approved"]
    assert sorted(world.sent_now()) == [("BUY", 5, "LIMIT"), ("BUY", 7, "LIMIT")]
