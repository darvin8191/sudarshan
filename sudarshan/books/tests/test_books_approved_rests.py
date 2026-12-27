"""What an approval does with a stop, a target or a limit order that closes, with an order nobody could
compare, and with a Protect (M6.9, v0.29.0: `approved.close`).

Through the app's own routes, in Live over a fake Upstox account and in Analyze over the real sandbox
(`approvals_world.py`): each test ends with what is held, and with what is left resting. The market
closes are in `test_books_approved_close.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, KEY, LOT, NAME, SHARE, WORLDS, refusal

from sudarshan.books import approved, exit_guard, kept, surface_exits
from sudarshan.guard import readers

CASES = json.loads((Path(__file__).parent / "vectors" / "approved_rests.json").read_text())
POSITION = ("NFO", CONTRACT, "NRML")
WAITS = "Nothing was sent, and this order still waits here. "
RESTING = ["LIMIT", "SL", "SL-M"]


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0  # no claim is left behind, whatever became of the approval
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


def _waits_on(world, number: int, answer: dict, says: str) -> None:
    """Nothing went, and the order waits as it did, with the reason."""
    assert (answer["code"], answer["status"], answer["message"]) == (424, "error", WAITS + says)
    assert world.sent_now() == []
    assert world.state(number) == ("pending", None)


def _change_to(world, was: int, now: int) -> None:
    if was != now:
        world.closed_by_hand("BUY" if now > was else "SELL", abs(now - was))


# -- a stop, a target, a limit order --------------------------------------------------------------------


@pytest.mark.parametrize("kind", RESTING)
@pytest.mark.parametrize("case", CASES, ids=[case["what"] for case in CASES])
def test_a_resting_close_is_placed_for_what_is_still_held(world, case, kind):
    side, asked = case["side"], case["asked"]
    was = asked if side == "SELL" else -asked
    world.hold(was)
    number = world.leave("app", side, asked, kind)
    _change_to(world, was, case["held"])
    answer = world.approve(number)
    if case["rests"]:
        assert world.sent_now() == world.resting() == [(side, case["rests"], kind)]
        assert answer["code"] == 200
        assert answer["message"] == case.get("says", "Order approved and executed successfully")
        assert world.state(number)[0] == "approved" and world.state(number)[1] != "no_action"
    else:
        assert world.sent_now() == world.resting() == []
        assert (answer["code"], answer["message"]) == (424, case["says"])
        assert world.state(number) == ("approved", "no_action")
    assert world.net() == case["held"]


def test_it_is_no_exit_on_its_way_and_exit_goes_at_once(live):
    """A hold for it would refuse Exit, Exit all and the server's own stop until Upstox's order book
    shows it ended, which a resting order does not."""
    live.hold(2 * LOT)
    live.approve(live.leave("app", quantity=2 * LOT, kind="SL"))
    assert exit_guard.EXITS.placed_lately("live") == set()
    live.sent_now()
    out = live.client.post("/close_position", json={
        "symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "expected_mode": "live",
    })  # fmt: skip
    assert (out.status_code, live.sent_now()) == (200, [("SELL", 2 * LOT, "MARKET")])


def test_a_stop_and_a_target_each_stand_for_the_whole(world):
    """As when they are placed in Auto: his other resting orders do not make one smaller."""
    world.hold(LOT)
    stop, target = world.leave("app", kind="SL"), world.leave("app", kind="LIMIT")
    assert [world.approve(number)["code"] for number in (stop, target)] == [200, 200]
    assert sorted(world.resting()) == [("SELL", LOT, "LIMIT"), ("SELL", LOT, "SL")]


def test_one_the_price_has_reached_fills_and_the_next_finds_nothing(world):
    world.hold(LOT)
    target, stop = world.leave("app", kind="LIMIT", price=95), world.leave("app", kind="SL")
    assert world.approve(target)["code"] == 200
    assert world.net() == 0 and world.approve(stop)["code"] == 424
    assert (world.net(), world.resting()) == (0, [])


@pytest.mark.parametrize(
    ("held", "rests", "says"),
    [
        (100, 65, "Approved. Only 100 of the 130 was still held, so it is placed for 65, in whole "
                  "lots."),
        (40, 0, "Approved, but nothing was sent. You hold 40 of NIFTY 25900 CE as NRML now, less "
                "than one lot of 65."),
    ],
)  # fmt: skip
def test_made_smaller_it_stays_in_whole_lots(live, held, rests, says):
    live.hold(2 * LOT)
    number = live.leave("app", quantity=2 * LOT, kind="SL")
    live.closed_by_hand("SELL", 2 * LOT - held)
    assert live.approve(number)["message"] == says
    assert live.resting() == ([("SELL", rests, "SL")] if rests else [])


def test_a_lot_size_that_is_not_known_makes_none_smaller(live, monkeypatch):
    live.hold(2 * LOT)
    number = live.leave("app", quantity=2 * LOT, kind="SL")
    live.closed_by_hand("SELL", LOT)
    monkeypatch.setattr("database.token_db.get_symbol_info", lambda *_: None)
    assert live.approve(number)["message"] == (
        "Approved, but nothing was sent. You hold 65 of NIFTY 25900 CE as NRML now, and its lot size "
        "is not known just now."
    )
    assert live.sent_now() == []


@pytest.mark.parametrize("book", ["positions", "orders"])
def test_when_what_is_held_cannot_be_read_a_stop_waits_on(live, book):
    """A slow Upstox costs him one more tap, not his stop."""
    live.hold(LOT)
    number = live.leave("app", kind="SL")
    live.upstox.down.add(book)
    says = f"How much you hold in {NAME} could not be read just now. Approve it again in a moment."
    _waits_on(live, number, live.approve(number), says)
    assert live.upstox.timeouts["positions"] == readers.READ_LIMIT_S  # the claim is not kept long
    live.upstox.down.clear()
    assert live.approve(number)["code"] == 200
    assert live.resting() == [("SELL", LOT, "SL")]


def test_a_part_that_fills_between_the_two_reads_is_counted(live):
    live.hold(2 * LOT)
    number = live.leave("app", quantity=2 * LOT, kind="SL")
    live.upstox.on["orders"] = [lambda: live.upstox.fill("SELL", LOT)]
    live.approve(number)
    assert (live.net(), live.resting()) == (LOT, [("SELL", LOT, "SL")])


def test_beside_an_exit_that_is_placed_or_not_seen_ended_it_waits_on_and_says_what_it_is(live):
    """Nothing is left resting beside an exit, and the stop is not lost either: it waits, to be
    approved again when the exit has ended, and the words are about the stop, not about an exit."""
    live.hold(LOT)
    first, second, third = (live.leave("app", kind=kind) for kind in ("SL", "SL-M", "LIMIT"))
    not_yet = "is not placed yet: "
    with exit_guard.EXITS.one("live", POSITION) as busy:
        assert busy is None
        said = f"Your stop on {NAME} {not_yet}another order for it was being placed at that moment."
        _waits_on(live, first, live.approve(first), f"{said} Approve this one again.")
    working = live.upstox._order("SELL", LOT, CONTRACT, "D", "MARKET", 0)
    exit_guard.EXITS.placed("live", POSITION, (working["order_id"],))
    answer = live.approve(second)  # an exit the app sent, still working
    assert answer["message"].startswith(
        f"{WAITS}Your stop on {NAME} {not_yet}an exit of it that went out a moment ago has not ended"
    )
    exit_guard.EXITS.__init__()
    answer = live.approve(third)  # a market order placed in the Upstox app
    assert answer["message"].startswith(
        f"{WAITS}Your target or limit order on {NAME} {not_yet}a market order that closes it is "
        "still working."
    )
    assert live.sent_now() == []
    assert [live.state(n) for n in (first, second, third)] == [("pending", None)] * 3
    # The exit ends without a fill: approved again, each is placed for what is still held.
    working.update(status="cancelled")
    assert [live.approve(n)["code"] for n in (first, second, third)] == [200] * 3
    assert sorted(live.resting()) == [
        ("SELL", LOT, "LIMIT"), ("SELL", LOT, "SL"), ("SELL", LOT, "SL-M"),
    ]  # fmt: skip


@pytest.mark.parametrize("late", ["it is listed a read late", "it still works"])
def test_a_stop_for_the_rest_outlives_a_part_close_that_upstox_is_late_with(live, late):
    """Approve all on a part close at market and a stop for the rest (v0.29.0 review, 1): with the
    first a moment late at Upstox the stop's row ended with nothing placed, and one lot was held
    with no stop and none waiting."""
    live.hold(2 * LOT)
    part, stop = live.leave("app"), live.leave("app", kind="SL-M")
    if late == "it still works":
        live.upstox.fills = [0]
    else:
        live.upstox.unlisted_for = 1
    said = live.approve_all()
    assert f"Your stop on {NAME} is not placed yet" in said["message"], said
    assert "exit it again" not in said["message"]
    assert (live.state(part)[0], live.state(stop)) == ("approved", ("pending", None))
    assert live.resting() == ([("SELL", LOT, "MARKET")] if late == "it still works" else [])
    for order in live.upstox.orders:  # the part close is seen filled
        order["hidden"] = 0
        if order["status"] == "open":
            order.update(status="complete", filled_quantity=LOT, pending_quantity=0)
    assert live.approve(stop)["code"] == 200
    assert (live.net(), live.resting()) == (LOT, [("SELL", LOT, "SL-M")])


def test_beside_a_conversion_of_the_position_it_says_that_and_what_to_do_when_it_lasts(live):
    """The hold of a conversion can last a minute, or for as long as Upstox's figures do not add up. He
    read "another order for it was being placed at that moment. Approve this one again" every time."""
    live.hold(LOT)
    stop = live.leave("app", kind="SL")
    kept_as = ("NFO", CONTRACT, "MIS")
    with exit_guard.EXITS.converting("live", POSITION):
        exit_guard.EXITS.conversion_unseen("live", POSITION, lambda: False, also=kept_as)
    said = (
        f"Your stop on {NAME} is not placed yet: the position was converted to another product, and "
        "Upstox's positions do not show that yet, or do not add up with today's orders. Look at "
        "Positions in a minute, then approve this one again. If it still says this, place it in the "
        "Upstox app and reject this one."
    )
    _waits_on(live, stop, live.approve(stop), said)
    exit_guard.EXITS.conversion_settled("live", POSITION)
    exit_guard.EXITS.__init__()
    assert (live.approve(stop)["code"], live.resting()) == (200, [("SELL", LOT, "SL")])


def test_while_it_is_being_placed_an_exit_reads_what_is_going_on(live):
    live.hold(LOT)
    number, beside = live.leave("app", kind="SL"), []

    def look():
        beside.append(exit_guard.EXITS.why_busy("live", POSITION))
        beside.append(exit_guard.EXITS.busy("live")[POSITION])
        with exit_guard.EXITS.one("live", POSITION, order=True) as why:
            beside.append(why)
        with exit_guard.EXITS.converting("live", POSITION) as why:
            beside.append(why)

    live.upstox.on["place"] = [look]
    assert live.approve(number)["code"] == 200
    said, listed, an_order, a_conversion = beside
    start = f"A stop, a target or a limit order for {NAME} is just being placed (since "
    assert all(each.startswith(start) for each in beside)
    assert said == listed == a_conversion
    assert said.endswith("so no exit was sent. Press again in a moment.")
    assert an_order.endswith("so this order was not sent. Press again in a moment.")
    with exit_guard.EXITS.one("live", POSITION) as why:  # and the next claim is an exit's again
        assert why is None
        assert "An exit for" in exit_guard.EXITS.why_busy("live", POSITION)


@pytest.mark.parametrize("lost", [httpx.ReadTimeout("The read operation timed out")])
def test_one_whose_answer_never_came_is_not_confirmed_and_holds_nothing(live, lost):
    live.hold(LOT)
    number = live.leave("app", kind="SL")
    live.upstox.says = [lost]
    answer = live.approve(number)
    assert answer["code"] >= 500 and answer["message"] == approved.NOT_CONFIRMED
    assert exit_guard.EXITS.placed_lately("live") == set()
    assert live.resting() == [("SELL", LOT, "SL")]  # it may have gone, and here it had


def test_one_upstox_refuses_says_its_reason_and_ends(live):
    live.hold(LOT)
    number = live.leave("app", kind="LIMIT")
    live.upstox.says = [refusal()]
    answer = live.approve(number)
    assert answer["message"] == (  # Upstox's own words, without its error code
        "The order was approved, but it was not placed. Your order price is out of range."
    )
    assert (live.resting(), live.state(number)) == ([], ("approved", "rejected"))


def test_an_order_approved_a_moment_ago_that_is_not_listed_yet_holds_the_next_back(live):
    """An alert's sell, approved by itself, and then the stop, before Upstox's order book shows the
    sell: sized without it, the stop would rest on for a position that is gone."""
    live.hold(LOT)
    sell, stop = live.leave("alert"), live.leave("app", kind="SL")
    live.upstox.unlisted_for = 1
    assert live.approve(sell)["code"] == 200
    live.sent_now()
    says = (
        f"Upstox's order list does not show an order for {NAME} that you approved a moment ago yet, "
        "so how much you still hold is not known. Approve this one again in a moment."
    )
    _waits_on(live, stop, live.approve(stop), says)
    assert live.approve(stop)["message"].endswith("is no longer held as NRML.")
    assert (live.net(), live.resting()) == (0, [])


def test_no_other_close_is_sized_either_while_an_approved_order_is_not_listed(live):
    """A limit close that fills as it is placed leaves no hold (v0.29.0 review, 3): the terminal's
    Close, a strategy's exit or a stop sized in that moment sold the position a second time."""
    live.hold(LOT)
    target = live.leave("app", kind="LIMIT", price=95)  # under the price: it fills as it is placed
    live.upstox.unlisted_for = 1
    assert live.approve(target)["code"] == 200
    assert (live.sent_now(), live.net(), exit_guard.EXITS.placed_lately("live")) == (
        [("SELL", LOT, "LIMIT")], 0, set(),
    )  # fmt: skip
    sent = []

    def close():
        return surface_exits.exit_once(
            "live", "NFO", CONTRACT, "NRML",
            lambda: sent.append("an order") or (True, {"status": "success", "orderid": "1"}, 200),
            side="SELL", quantity=LOT, read_book=surface_exits.book_reader(KEY),
            resize=lambda _quantity: None, fresh=True,
        )  # fmt: skip

    ok, body, status = close()
    assert (ok, status, body["why"], sent) == (False, 424, surface_exits.UNCONFIRMED, [])
    assert body["message"] == surface_exits.APPROVED_NOT_LISTED.format(NAME)
    ok, body, status = close()  # listed now, with its fill: nothing is held
    assert (ok, status, body["why"], sent) == (False, 409, surface_exits.NO_POSITION, [])


def test_a_market_close_waits_on_too_until_the_order_before_it_is_listed(live):
    live.hold(LOT)
    sell, close = live.leave("alert"), live.leave("app")
    live.upstox.unlisted_for = 1
    live.approve(sell)
    assert live.approve(close)["message"].startswith(WAITS)
    assert live.approve(close)["message"].endswith("is no longer held as NRML.")
    assert live.net() == 0


# -- not compared: it may only close --------------------------------------------------------------------------

OPENS = (
    f"You hold no {NAME} as NRML now, so this would open a sell position. Reject it, or place it again "
    "if you mean to open one."
)
WOULD = [
    ("nothing is held", 0, LOT, OPENS),
    ("it is held the other way", -LOT, LOT,
     f"{NAME} is short 65 as NRML already, so this would add to it. Reject it, or place it again if "
     "you mean to add to it."),
    ("less is held", LOT, 2 * LOT,
     f"{NAME} is long only 65 as NRML now, so this order for 130 would close that and open a sell "
     "position. Reject it, or place it again if you mean to do that."),
]  # fmt: skip


def _not_compared(world, quantity: int = LOT, kind: str = "MARKET", **more) -> int:
    """One left waiting while the books could not be read, or by v0.28.0, which looked at none."""
    number = world.leave("app", quantity=quantity, kind=kind, **more)
    world.rewrite(number, {"decided_in": world.pipe})
    return number


@pytest.mark.parametrize("kind", ["MARKET", "SL"])
def test_not_compared_it_goes_when_it_only_closes_what_is_held(world, kind):
    world.hold(2 * LOT)
    number = _not_compared(world, kind=kind)
    assert world.approve(number)["message"] == "Order approved and executed successfully"
    assert world.sent_now() == [("SELL", LOT, kind)]
    assert world.net() == (LOT if kind == "MARKET" else 2 * LOT)
    if world.pipe == "live":  # and as a close: one at market is an exit on its way
        assert exit_guard.EXITS.placed_lately("live") == ({POSITION} if kind == "MARKET" else set())


@pytest.mark.parametrize("kind", ["MARKET", "LIMIT"])
@pytest.mark.parametrize(("what", "held", "asked", "says"), WOULD, ids=[case[0] for case in WOULD])
def test_not_compared_it_never_opens_adds_or_turns(world, what, held, asked, says, kind):
    world.hold(held)
    number = _not_compared(world, asked, kind)
    for _ in range(2):  # however often it is approved
        _waits_on(world, number, world.approve(number), says)
    assert (world.net(), world.resting()) == (held, [])


@pytest.mark.parametrize("book", ["positions", "orders"])
def test_not_compared_and_still_not_read_it_waits_on(live, book):
    live.hold(LOT)
    number = _not_compared(live)
    live.upstox.down.add(book)
    says = f"How much you hold in {NAME} could not be read just now. Approve it again in a moment."
    _waits_on(live, number, live.approve(number), says)
    assert live.upstox.timeouts["positions"] == readers.READ_LIMIT_S
    live.upstox.down.clear()
    assert live.approve(number)["code"] == 200 and live.net() == 0


def test_not_compared_beside_another_exit_it_waits_on(live):
    live.hold(LOT)
    number = _not_compared(live)
    with exit_guard.EXITS.one("live", POSITION):
        answer = live.approve(number)
    assert answer["message"].startswith(f"{WAITS}An exit for {NAME} is already on its way")
    assert (live.sent_now(), live.state(number)) == ([], ("pending", None))


def test_not_compared_a_contract_with_no_row_waits_on_and_names_the_upstox_app(live):
    live.upstox.fill("SELL", LOT)["exchange_timestamp"] = "2026-12-01 09:16:03"
    number = _not_compared(live)
    says = (
        f"Upstox's positions do not list {NAME} just now, so how much you hold of it is not known. "
        "Look in the Upstox app, then approve this order again or reject it."
    )
    _waits_on(live, number, live.approve(number), says)


def test_not_compared_one_bought_and_sold_again_this_morning_reads_as_none_held(live):
    """So he is told to place an entry again, which then goes: never sent to and fro for good."""
    for side in ("BUY", "SELL"):
        live.upstox.fill(side, LOT)["exchange_timestamp"] = "2026-12-01 09:16:03"
    number = _not_compared(live)
    _waits_on(live, number, live.approve(number), OPENS)
    assert live.approve(live.leave("app"))["code"] == 200


def test_not_compared_a_buy_of_shares_goes_as_it_always_did(live):
    """It closes nothing whatever is held, so there is nothing to compare."""
    shares = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}
    number = _not_compared(live, 10, side="BUY", **shares)
    live.upstox.reads.clear()
    assert live.approve(number)["code"] == 200 and live.sent_now() == [("BUY", 10, "MARKET")]


@pytest.mark.parametrize(
    ("asked", "says"),
    [(40, None), (60, f"You hold only 40 of {SHARE} now, and this sells 60. Reject it, or place it "
                      "again for what you hold.")],
)  # fmt: skip
def test_not_compared_a_sell_of_shares_is_held_to_what_stands_in_holdings(live, asked, says):
    live.upstox.shares[SHARE] = 50
    live.hold(-10, symbol=SHARE, product="CNC")  # sold from Holdings today
    shares = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}
    number = _not_compared(live, asked, **shares)
    answer = live.approve(number)
    if says is None:
        assert live.sent_now() == [("SELL", asked, "MARKET")]
    else:
        _waits_on(live, number, answer, says)


def test_today_s_shares_sold_another_way_are_not_taken_from_holdings(live):
    """He placed a stop on what he bought today. What he holds for longer is not what it was for."""
    shares = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}
    live.upstox.shares[SHARE] = 100
    live.hold(10, symbol=SHARE, product="CNC")
    number = live.leave("app", quantity=10, kind="SL", **shares)
    live.closed_by_hand("SELL", 10, symbol=SHARE, product="CNC")
    assert live.approve(number)["message"] == (
        f"Approved, but nothing was sent. {SHARE} is no longer in today's positions. Shares you hold "
        "for longer stand in Holdings: sell them from there."
    )
    assert live.sent_now() == []


# -- Protect ------------------------------------------------------------------------------------------------


def _set_for(world) -> list[int]:
    """The quantity of each GTT that reached either end."""
    return [int(asked["quantity"]) for _end, call, asked in world.sent if "gtt" in call]


GONE = (
    f"Approved, but nothing was sent. Your Holdings, less what you sold today, show no {SHARE} left to "
    "protect. Check Holdings, and set Protect again there if you still hold it."
)


@pytest.mark.parametrize(
    ("sold", "goes", "says"),
    [
        (0, [50], "Order approved and executed successfully"),
        (20, [30], "Approved. Only 30 of the 50 was still held, so Protect is set for 30."),
        (50, [], GONE),
    ],
    ids=["all held", "part of it sold today", "all of it sold today"],
)
def test_a_protect_is_set_for_what_is_still_held(world, sold, goes, says):
    world.in_holdings(50)
    number = world.leave_protect(50)
    if sold:
        world.closed_by_hand("SELL", sold, symbol=SHARE, product="CNC")
    answer = world.approve(number)
    assert (_set_for(world), answer["message"]) == (goes, says)
    assert world.state(number) == ("approved", "open" if goes else "no_action")


def test_a_protect_of_shares_that_left_holdings_is_not_set(live):
    live.in_holdings(50)
    number = live.leave_protect(50)
    live.upstox.shares.clear()
    assert (live.approve(number)["message"], _set_for(live)) == (GONE, [])


@pytest.mark.parametrize("book", ["holdings", "positions", "orders"])
def test_a_protect_waits_on_when_what_is_held_cannot_be_read(live, book):
    live.in_holdings(50)
    number = live.leave_protect(50)
    live.upstox.down.add(book)
    says = f"How much you hold in {SHARE} could not be read just now. Approve it again in a moment."
    _waits_on(live, number, live.approve(number), says)
    assert _set_for(live) == []
    live.upstox.down.clear()
    live.approve(number)
    assert _set_for(live) == [50]


@pytest.mark.parametrize("label", ["Protect", "TradingView"])
def test_an_outside_gtt_goes_as_it_always_did_whatever_it_calls_itself(live, label):
    live.switch("live", "semi_auto")
    number = live.post("/api/v1/placegttorder", strategy=label).get_json()["pending_order_id"]
    live.sent.clear()
    assert live.approve(number)["code"] == 200
    assert (len(_set_for(live)), live.upstox.reads) == (1, [])


# -- the mode, switched in the middle ----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["MARKET", "SL"])
@pytest.mark.parametrize("make", [None, _not_compared], ids=["a close", "not compared"])
def test_switched_between_the_books_and_the_send_it_goes_nowhere_and_waits(world, make, kind):
    """What was read is one book's, so the order may not take the other pipe."""
    import services.place_order_service as service

    world.hold(LOT)
    number = make(world, kind=kind) if make else world.leave("app", kind=kind)
    real, other = service.get_analyze_mode, {"live": "analyze", "analyze": "live"}[world.pipe]
    world.monkeypatch.setattr(service, "get_analyze_mode", lambda: world.switch(other) or real())
    answer = world.approve(number)
    assert (answer["code"], answer["message"]) == (412, kept.still_waits(world.pipe))
    assert (world.net(), world.resting(), world.state(number)) == (LOT, [], ("pending", None))


def test_an_alert_s_order_judged_by_one_book_does_not_take_the_other_pipe(world):
    """Neither the alert nor this request names a mode, so the order is held to the one whose book was
    read for it (``approved.close``)."""
    import services.place_order_service as service

    world.hold(2 * LOT)
    close = world.leave("app")
    alert = world.leave("alert", kind="SL")
    real, other = service.get_analyze_mode, {"live": "analyze", "analyze": "live"}[world.pipe]
    asked = []

    def read():
        asked.append(True)
        if len(asked) == 2:  # the close went; now the alert's, whose book has just been read
            world.switch(other)
        return real()

    world.monkeypatch.setattr(service, "get_analyze_mode", read)
    world.client.post("/action-center/approve-all", json={})
    assert world.state(close)[0] == "approved"
    assert (len(asked), world.state(alert)) == (2, ("pending", None))
    assert (world.net(), world.resting()) == (LOT, [])
