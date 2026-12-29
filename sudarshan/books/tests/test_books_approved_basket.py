"""A basket of the app's own that waited for approval goes only while what it closes is still held (M6.9,
E24, v0.30.0: `approved_basket.py`).

Through the app's own routes and the Action Center's, in Live over a fake Upstox account and in Analyze over
the real sandbox (`approvals_world.py`). What an outside program leaves waiting is held to v0.27.0, byte for
byte, in `test_books_route_matrix.py`.
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import datetime, timedelta

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, LOT, NAME, PRICES, SHARE, WORLDS, Reply, refusal

import broker.upstox.api.order_api as order_api
from sudarshan.books import (
    approved_basket,
    compared,
    exit_guard,
    expected_mode,
    kept,
    surface_exits,
)
from sudarshan.guard import readers
from utils import httpx_client

OPTION = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML"}
SHARES = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}  # taken at any hour, unlike MIS
WHERE = ("NFO", CONTRACT, "NRML")
NOT_KEPT = (
    "What you hold could not be read just now, so the app cannot tell which of these orders close a "
    "position. Nothing was sent, and nothing waits for your approval. Place the basket again in a moment."
)
WAITS = "Nothing was sent, and this basket still waits here."
THEN = "Reject it, or place a new one for what you hold."
LOST = httpx.ReadTimeout("The read operation timed out")


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0  # no claim is left behind, whatever became of the basket
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


def order(side: str, quantity: int, where: dict = OPTION, kind: str = "MARKET") -> dict:
    return {**where, "action": side, "quantity": quantity, "pricetype": kind, **PRICES[kind, side]}


def leave(world, *orders: dict, named: bool = True) -> int:
    """Leave a basket of these orders waiting, as the app's own page places it."""
    world.switch(world.pipe, "semi_auto")
    more = {"expected_mode": world.pipe} if named else {}
    answer = world.post("/api/v1/basketorder", orders=list(orders), **more).get_json()
    assert answer.get("pending_order_id"), answer
    world.fresh()
    world.answer = answer
    return answer["pending_order_id"]


def shown(world, number: int) -> dict:
    """The row as the Action Center's page is told of it."""
    rows = world.client.get("/action-center/api/data").get_json()["data"]["orders"]
    [row] = [each for each in rows if each["id"] == number]
    return row


# -- as it is kept ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("held", "orders", "legs"),
    [
        (LOT, [order("SELL", LOT)], [0]),
        (2 * LOT, [order("SELL", LOT)], [0]),
        (LOT, [order("BUY", 5, SHARES), order("SELL", LOT)], [1]),
        (2 * LOT, [order("SELL", LOT), order("BUY", 5, SHARES), order("SELL", LOT)], [0, 2]),
        (-LOT, [order("BUY", LOT, kind="LIMIT")], [0]),
        (LOT, [order("SELL", LOT, kind="SL")], [0]),
        (LOT, [order("SELL", LOT), order("SELL", LOT)], None),  # together they would turn it
        (LOT, [order("SELL", 2 * LOT)], None),
        (LOT, [order("BUY", LOT)], None),
        (0, [order("SELL", LOT), order("BUY", 5, SHARES)], None),
    ],
)
def test_which_of_its_orders_close_is_noted(world, held, orders, legs):
    world.hold(held)
    world.sent_now()
    note = world.note(leave(world, *orders))
    assert note == {"decided_in": world.pipe, **({"closing_legs": legs} if legs else {})}
    assert world.sent_now() == []
    assert set(world.answer) == {"status", "message", "mode", "pending_order_id"}


def test_what_an_outside_program_sends_is_kept_as_it_came_and_nothing_is_read(live):
    live.hold(LOT)
    live.upstox.reads.clear()
    number = leave(live, order("SELL", LOT), named=False)
    assert live.note(number) == {} and live.upstox.reads == []
    live.closed_by_hand("SELL", LOT)
    live.sent_now()
    live.approve(number)
    assert live.sent_now() == [("SELL", LOT, "MARKET")]  # as OpenAlgo sends it


def _refused(world, *orders: dict) -> None:
    """He places it, and is asked to place it again: nothing waits."""
    world.switch(world.pipe, "semi_auto")
    reply = world.post("/api/v1/basketorder", orders=list(orders), expected_mode=world.pipe)
    assert (reply.status_code, reply.get_json()) == (
        424, {"status": "error", "message": NOT_KEPT, "nothing_sent": True},
    )  # fmt: skip
    assert (world.waiting(), world.sent_now()) == ([], [])


@pytest.mark.parametrize("book", ["positions", "orders"])
def test_with_books_that_cannot_be_read_it_is_not_kept(live, book):
    live.hold(LOT)
    live.upstox.down.add(book)
    _refused(live, order("SELL", LOT))
    assert set(live.upstox.timeouts.values()) == {readers.READ_LIMIT_S}


def test_with_a_book_that_breaks_it_is_not_kept(world, monkeypatch):
    def broken(*_args):
        raise RuntimeError("no such column")

    where = surface_exits if world.pipe == "live" else compared
    monkeypatch.setattr(where, "upstox_books" if world.pipe == "live" else "sandbox_book", broken)
    world.hold(LOT)
    world.sent_now()
    _refused(world, order("SELL", LOT))


def test_an_order_approved_a_moment_ago_and_not_listed_yet_it_is_not_kept(live):
    live.hold(LOT)
    compared.SENT.note(CONTRACT, "never listed")
    _refused(live, order("SELL", LOT))


def test_both_books_are_read_once_for_all_of_its_orders(live):
    live.hold(LOT)
    live.upstox.hold(5, symbol=SHARE, product="MIS")
    live.fresh()
    live.upstox.reads.clear()
    orders = order("SELL", LOT), order("SELL", 5, {**SHARES, "product": "MIS"})
    number = leave(live, *orders)
    assert live.note(number)["closing_legs"] == [0, 1]
    assert live.upstox.reads == ["positions", "orders"]
    live.upstox.reads.clear()
    live.upstox.timeouts.clear()
    live.approve(number)
    assert live.upstox.reads[:2] == ["positions", "orders"] and len(live.sent_now()) == 2
    assert live.upstox.timeouts["positions"] == readers.READ_LIMIT_S


def test_with_nothing_that_can_close_no_book_is_read(live):
    live.upstox.reads.clear()
    assert live.note(leave(live, order("BUY", 5, SHARES))) == {"decided_in": "live"}
    assert live.upstox.reads == []


def test_another_broker_s_books_are_not_read_and_the_basket_is_kept(live, monkeypatch):
    live.hold(LOT)
    monkeypatch.setattr(surface_exits, "_session", lambda *_args: ("token", "zerodha"))
    assert live.note(leave(live, order("SELL", LOT))) == {"decided_in": "live"}


def test_switched_while_the_books_are_read_it_is_refused_and_not_kept(live):
    live.hold(LOT)
    live.switch("live", "semi_auto")
    live.upstox.on["orders"] = [lambda: live.switch("analyze")]
    reply = live.post("/api/v1/basketorder", expected_mode="live", orders=[order("SELL", LOT)])
    assert (reply.status_code, reply.get_json()["message"]) == (
        412, expected_mode.SWITCHED_TO_ANALYZE,
    )  # fmt: skip
    assert live.waiting() == []


# -- as it is approved --------------------------------------------------------------------------------------------


def test_still_held_it_goes_whole(world):
    world.hold(LOT)
    world.sent_now()
    number = leave(world, order("SELL", LOT), order("BUY", 5, SHARES))
    answer = world.approve(number)
    assert answer["status"] == "success"
    assert sorted(world.sent_now()) == [("BUY", 5, "MARKET"), ("SELL", LOT, "MARKET")]
    assert world.net() == 0 and world.waiting() == []


@pytest.mark.parametrize(
    ("first", "says"),
    [
        (
            [("SELL", LOT)],
            f"{NAME} is no longer held as NRML, so sell {LOT} would open a short position. {THEN}",
        ),
        (
            [("SELL", 2 * LOT)],
            f"{NAME} is held the other way as NRML now, so sell {LOT} would add to it. {THEN}",
        ),
    ],
    ids=["closed", "turned"],
)
def test_closed_another_way_first_nothing_of_it_goes_and_it_waits(world, first, says):
    world.hold(LOT)
    number = leave(world, order("SELL", LOT), order("BUY", 5, SHARES))
    for side, quantity in first:
        world.closed_by_hand(side, quantity)
    world.sent_now()
    held = world.net()
    answer = world.approve(number)
    assert (world.sent_now(), world.net(), len(world.waiting())) == ([], held, 1)
    assert answer["message"] == f"{WAITS} {says}"
    assert world.state(number)[0] == "pending"


def test_with_less_held_than_it_closes_it_waits_too(world):
    """A basket is not made smaller: a spread with one side less is another trade."""
    world.hold(2 * LOT)
    number = leave(world, order("SELL", 2 * LOT), order("BUY", 5, SHARES))
    world.closed_by_hand("SELL", LOT)
    world.sent_now()
    answer = world.approve(number)
    says = (
        f"You hold only {LOT} of {NAME} as NRML now, and this basket would sell {2 * LOT}. {THEN}"
    )
    assert (world.sent_now(), answer["message"]) == ([], f"{WAITS} {says}")


def test_held_again_it_goes_when_it_is_approved_again(world):
    world.hold(LOT)
    number = leave(world, order("SELL", LOT))
    world.closed_by_hand("SELL", LOT)
    world.approve(number)
    world.closed_by_hand("BUY", LOT)
    world.sent_now()
    world.approve(number)
    assert (world.sent_now(), world.net(), world.waiting()) == ([("SELL", LOT, "MARKET")], 0, [])


def test_closed_and_gone_from_the_positions_it_reads_as_closed(live):
    """Bought and sold today, minutes ago, and Upstox has no row for it any more."""
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.closed_by_hand("SELL", LOT)
    live.upstox.rows = []
    for row in live.upstox.orders:
        row["order_timestamp"] = row["exchange_timestamp"] = approvals_world._stamp(600.0)
    assert f"{NAME} is no longer held as NRML" in live.approve(number)["message"]
    assert live.sent_now() == []


def test_switched_while_the_books_are_read_nothing_of_it_goes(live):
    """What was read was the Live book, so it may not go to the sandbox."""
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.upstox.on = {"orders": [lambda: live.switch("analyze")]}
    answer = live.approve(number)
    live.switch("live")
    assert (live.sent_now(), len(live.waiting())) == ([], 1)
    assert "This order was placed in Live, and the app is in Analyze mode now" in answer["message"]


@pytest.mark.parametrize("book", ["positions", "orders"])
def test_what_is_held_cannot_be_read_it_waits_and_says_so(live, book):
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.upstox.down.add(book)
    answer = live.approve(number)
    says = f"How much you hold in {NAME} could not be read just now. Approve it again in a moment."
    assert (live.sent_now(), answer["message"]) == ([], f"{WAITS} {says}")
    live.upstox.down.clear()
    live.approve(number)
    assert (live.sent_now(), live.net()) == ([("SELL", LOT, "MARKET")], 0)


def test_an_order_approved_a_moment_ago_that_upstox_does_not_list_yet_is_not_known(live):
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    compared.SENT.note(CONTRACT, "never listed")
    assert "could not be read just now" in live.approve(number)["message"]
    assert live.sent_now() == []


def _being_placed(_live):
    return exit_guard.EXITS.one("live", WHERE)


def _being_converted(_live):
    return exit_guard.EXITS.converting("live", WHERE)


def _works_still(live):
    row = live.upstox._order("SELL", LOT, CONTRACT, "D", "LIMIT", 0, price=101.0)
    exit_guard.exit_placed("live", *WHERE, (row["order_id"],))


def _not_seen_ended(_live):
    exit_guard.exit_placed("live", *WHERE, ("never listed",))


def _of_another_app(live):
    live.upstox._order("SELL", LOT, CONTRACT, "D", "MARKET", 0)


@pytest.mark.parametrize(
    ("happens", "says"),
    [
        (_being_placed, f"An exit for {NAME} is already on its way"),
        (_being_converted, f"{NAME} was being converted from NRML"),
        (_works_still, f"The earlier exit for {NAME} (order ending "),
        (_not_seen_ended, f"The earlier exit for {NAME} (sent "),
        (_of_another_app, f"{NAME} has a SELL {LOT} MARKET order (order ending "),
    ],
)
def test_beside_an_exit_that_is_on_its_way_it_waits(live, happens, says):
    """And says so in the words of whatever is in its way."""
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    with happens(live) or nullcontext() as busy:
        assert not busy
        answer = live.approve(number)["message"]
    assert answer.startswith(f"{WAITS} {says}") and "this order was not sent" in answer, answer
    assert (live.sent_now(), len(live.waiting())) == ([], 1)
    live.upstox.orders[1:] = []


def test_an_exit_pressed_while_it_goes_is_held_back_and_after_it_until_it_is_seen_ended(live):
    live.hold(LOT)
    number, said = leave(live, order("SELL", LOT)), []
    where = "live", WHERE

    def pressed() -> None:
        with exit_guard.EXITS.one(*where) as busy:
            said.append(busy)

    live.upstox.on = {"place": [pressed]}
    live.approve(number)
    assert said and "already on its way" in said[0]
    assert where[1] in exit_guard.EXITS.placed_lately("live")
    [row] = [each for each in live.upstox.orders if each["transaction_type"] == "SELL"]
    assert exit_guard.EXITS.hold_verdict(*where, {row["order_id"]: "open"})
    assert exit_guard.EXITS.hold_verdict(*where, {row["order_id"]: "complete"}) is None


@pytest.mark.parametrize("lost", [False, True], ids=["refused", "not answered"])
def test_what_holds_an_exit_back_after_it(live, lost):
    """One that may have gone does; one that Upstox refused does not, or he could not get out."""
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.upstox.says = [LOST if lost else refusal()]
    if lost:  # as the shared client notes a write that was sent and not answered
        live.upstox.on = {"place": [lambda: httpx_client._watch.lost.append("POST upstox")]}
    live.approve(number)
    assert (WHERE in exit_guard.EXITS.placed_lately("live")) is lost


def test_one_that_upstox_took_without_a_number_holds_an_exit_back(live, monkeypatch):
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.upstox.says = [Reply(200, {"status": "success", "data": {"order_ids": []}})]
    live.approve(number)
    live.upstox._order("SELL", LOT, CONTRACT, "D", "MARKET", 0)  # it is there, and it works
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
    statuses = order_api._order_statuses(live.upstox.orders)
    assert exit_guard.EXITS.hold_verdict("live", WHERE, statuses)


def test_one_that_only_rests_leaves_no_hold(live):
    live.hold(LOT)
    live.approve(leave(live, order("SELL", LOT, kind="LIMIT")))
    assert live.sent_now() == [("SELL", LOT, "LIMIT")]
    assert exit_guard.EXITS.placed_lately("live") == set()


def test_two_of_its_orders_close_one_position(world):
    world.hold(2 * LOT)
    number = leave(world, order("SELL", LOT), order("SELL", LOT, kind="LIMIT"))
    world.sent_now()
    world.approve(number)
    assert sorted(world.sent_now()) == [("SELL", LOT, "LIMIT"), ("SELL", LOT, "MARKET")]


def test_beside_one_that_rests_the_hold_ends_though_that_one_rests_on(live, monkeypatch):
    """The basket's answer does not say which of the two is which."""
    live.hold(2 * LOT)
    number = leave(live, order("SELL", LOT), order("SELL", LOT, kind="LIMIT"))
    live.approve(number)
    assert live.resting() == [("SELL", LOT, "LIMIT")]
    statuses = order_api._order_statuses(live.upstox.orders)
    assert exit_guard.EXITS.hold_verdict("live", WHERE, statuses)
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
    assert exit_guard.EXITS.hold_verdict("live", WHERE, statuses) is None


def test_an_entry_goes_as_it_was_placed_whatever_is_held_then(world):
    number = leave(world, order("SELL", LOT), order("BUY", 5, SHARES))
    world.hold(-LOT)
    world.sent_now()
    world.approve(number)
    assert sorted(world.sent_now()) == [("BUY", 5, "MARKET"), ("SELL", LOT, "MARKET")]


def test_approved_in_the_other_mode_nothing_goes(live):
    live.hold(LOT)
    number = leave(live, order("SELL", LOT))
    live.upstox.reads.clear()
    live.switch("analyze")
    live.pipe = "analyze"
    answer = live.approve(number)
    live.pipe = "live"
    assert live.sent_now() == [] and live.upstox.reads == []
    assert "This order was placed in Live, and the app is in Analyze mode now" in answer["message"]


def test_in_one_approve_all_a_close_goes_before_the_basket_that_closes_the_same(world):
    world.hold(LOT)
    basket = leave(world, order("SELL", LOT))
    world.leave("close")
    world.sent_now()
    answer = world.approve_all()
    assert (world.sent_now(), world.net()) == ([("SELL", LOT, "MARKET")], 0)
    assert world.state(basket)[0] == "pending"
    assert f"{NAME} is no longer held as NRML" in answer["message"]


@pytest.mark.parametrize(
    ("happens", "closed_nothing"),
    [
        (lambda live: live.closed_by_hand("SELL", LOT), True),
        (lambda live: live.closed_by_hand("SELL", LOT // 5), True),
        (lambda live: live.closed_by_hand("SELL", 2 * LOT), False),
        (lambda live: live.upstox.down.add("orders"), False),
        (_being_placed, False),
        (_being_converted, False),
        (_not_seen_ended, False),
        (_of_another_app, False),
        (lambda live: live.upstox.says.append(refusal()), False),
    ],
    ids=["gone", "less", "the other way", "not read", "an exit is being placed", "converted",
         "an exit is not seen ended", "an exit works", "refused by Upstox"],
)  # fmt: skip
def test_whether_it_is_known_to_have_closed_nothing(live, monkeypatch, happens, closed_nothing):
    """By its answer. Approve all asks it for the orders after it (`kept.Press`)."""
    live.hold(LOT)
    number, answers = leave(live, order("SELL", LOT)), []
    send = approved_basket.send
    monkeypatch.setattr(
        approved_basket, "send", lambda *args: answers.append(send(*args)) or answers[-1]
    )
    live.sent_now()
    with happens(live) or nullcontext():
        live.approve(number)
    live.upstox.down.clear()
    [answer] = answers
    assert approved_basket.closed_nothing(answer) is closed_nothing, answer
    live.upstox.orders[1:] = []


def _older(number: int, minutes: int) -> None:
    """Give a waiting row an age: two of one test are of the same second."""
    from database.action_center_db import PendingOrder, db_session

    at = datetime(2026, 12, 1, 4, 0) - timedelta(minutes=minutes)
    PendingOrder.query.filter_by(id=number).update({"created_at": at})
    db_session.commit()


def test_in_one_approve_all_an_old_basket_does_not_sell_the_new_entry(world):
    world.hold(LOT)
    basket = leave(world, order("SELL", LOT))
    world.closed_by_hand("SELL", LOT)
    entry = world.leave("app", "BUY", LOT)
    _older(basket, 5)
    world.sent_now()
    world.approve_all()
    assert (world.sent_now(), world.net()) == ([("BUY", LOT, "MARKET")], LOT)
    assert (world.state(basket)[0], world.state(entry)[0]) == ("pending", "approved")


def test_in_one_approve_all_an_old_basket_goes_before_the_one_that_opens_its_contract_again(world):
    """The newer closes something too, so both are baskets that close."""
    world.hold(LOT)
    old = leave(world, order("SELL", LOT))
    world.closed_by_hand("SELL", LOT)
    world.hold(5, symbol=SHARE, product="CNC")
    new = leave(world, order("SELL", 5, SHARES), order("BUY", LOT))
    _older(old, 5)
    world.sent_now()
    world.approve_all()
    assert world.net() == LOT
    assert (world.state(old)[0], world.state(new)[0]) == ("pending", "approved")


def test_an_alert_s_order_beside_the_basket_s_close(world):
    """One that would rest for the position the basket closed waits on, as beside a single close."""
    world.hold(LOT)
    leave(world, order("SELL", LOT))
    alert = world.leave("alert", "SELL", LOT, "LIMIT")
    world.sent_now()
    world.approve_all()
    assert (world.net(), world.resting(), world.state(alert)[0]) == (0, [], "pending")


@pytest.mark.parametrize("who", ["app", "alert"])
def test_a_basket_that_found_its_position_gone_holds_back_nothing_of_a_new_one(world, who):
    """He buys the contract again with a target and a stop. They were held back for a close that sent
    nothing, and the new position stood without them."""
    world.hold(LOT)
    old = leave(world, order("SELL", LOT))
    world.closed_by_hand("SELL", LOT)
    new = [world.leave(who, "BUY"), world.leave(who, kind="LIMIT"), world.leave(who, kind="SL")]
    _older(old, 5)
    world.approve_all()
    assert (world.net(), sorted(world.resting())) == (
        LOT, [("SELL", LOT, "LIMIT"), ("SELL", LOT, "SL")],
    )  # fmt: skip
    assert [world.state(each)[0] for each in (old, *new)] == ["pending", *3 * ["approved"]]


@pytest.mark.parametrize("beside_it", ["nothing", "an alert's exit"])
def test_an_alert_s_stop_of_that_old_position_does_not_go_then(world, beside_it):
    """He closed both by hand. The stop went to Upstox and rested there with nothing held."""
    world.hold(LOT)
    stop = world.leave("alert", kind="SL")
    old = leave(world, order("SELL", LOT))
    world.closed_by_hand("SELL", LOT)
    if beside_it != "nothing":
        world.leave("smart", "BUY")
    _older(old, 5)
    said = world.approve_all()["message"]
    assert (world.net(), world.resting()) == (0, []), said
    assert [world.state(each)[0] for each in (old, stop)] == ["pending", "pending"]
    assert "because a close of the same contract was approved with it." in said


def test_nor_when_another_of_its_positions_is_the_one_that_is_gone(live):
    """Both of an old spread are closed by hand. The words name one of them."""
    live.hold(LOT)
    live.hold(5, symbol=SHARE, product="CNC")
    old = leave(live, order("SELL", 5, SHARES), order("SELL", LOT))
    live.closed_by_hand("SELL", LOT)
    live.closed_by_hand("SELL", 5, symbol=SHARE, product="CNC")
    stop, _entry = live.leave("app", kind="SL"), live.leave("app", "BUY")
    _older(old, 5)
    live.approve_all()
    assert (live.net(), live.resting(), live.state(stop)[0]) == (
        LOT,
        [("SELL", LOT, "SL")],
        "approved",
    )


def test_an_alert_s_market_order_goes_before_the_basket_that_closes_the_same(world):
    world.hold(LOT)
    basket = leave(world, order("SELL", LOT))
    world.leave("alert", "SELL", LOT)
    world.sent_now()
    world.approve_all()
    assert (world.sent_now(), world.net()) == ([("SELL", LOT, "MARKET")], 0)
    assert world.state(basket)[0] == "pending"


# -- the page and the note ---------------------------------------------------------------------------------------------


def test_the_page_is_told_how_many_of_its_orders_close(world):
    world.hold(LOT)
    row = shown(world, leave(world, order("BUY", 5, SHARES), order("SELL", LOT)))
    assert (row["closing_legs"], row["api_type"]) == (1, "basketorder")
    assert row["placed_in"] == ("Live" if world.pipe == "live" else "Analyze mode")
    assert kept.KEY not in json.dumps(row["raw_order_data"])


@pytest.mark.parametrize("legs", [None, "0", [True], [-1], ["1"], {}, [[0]]])
def test_a_note_nobody_wrote_names_no_order(legs):
    _order, note = kept.taken(
        {"orders": [], kept.KEY: {"decided_in": "live", "closing_legs": legs}}
    )
    assert note.closing_legs == ()
