"""The picked legs placed from one confirmation (M11.7): the order they go in, where a set stops,
and what must never happen (a sold leg without its hedge, a second order for one tap, a leg in the
other book). Every order goes through the app's real order call; only Upstox's HTTP client is faked
(legs_world.py)."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import legs_world as world
import pytest
from leftover_world import USER
from legs_world import (
    CONDOR,
    LONG_CE,
    LONG_PE,
    LOT,
    SHORT_CE,
    SHORT_PE,
    SPREAD,
    asked,
    leg,
)

from sudarshan.books import exit_guard, leftover_books, legs, order_flags


@pytest.fixture
def listed():
    """The contracts in the instrument list, for the sandbox's own checks."""
    world.list_contracts()
    yield
    world.drop_contracts()


def states(answer: dict) -> dict[str, str]:
    return {row["symbol"]: row["state"] for row in answer["legs"]}


def row_of(answer: dict, symbol: str) -> dict:
    return next(row for row in answer["legs"] if row["symbol"] == symbol)


# ---- the order they go in ------------------------------------------------------------------------


def test_bought_legs_go_first_however_they_were_picked_and_each_says_what_it_came_to(monkeypatch):
    upstox = world.live(monkeypatch)
    answer, status = legs.place(USER, asked(CONDOR))
    assert status == 200 and answer["status"] == "success"
    assert upstox.sent == [
        ("BUY", LONG_CE), ("BUY", LONG_PE), ("SELL", SHORT_CE), ("SELL", SHORT_PE)]  # fmt: skip
    assert set(states(answer).values()) == {"filled"}
    assert answer["done"] and answer["stopped"] == "" and answer["stopped_at"] is None
    first = answer["legs"][0]
    assert (first["symbol"], first["filled"], first["average"]) == (LONG_CE, LOT, 102.4)
    assert first["orderid"]


def test_each_leg_is_sent_as_the_ticket_sends_it(monkeypatch):
    upstox = world.live(monkeypatch)
    legs.place(USER, asked([
        leg(LONG_CE, "BUY", quantity=2 * LOT, product="MIS"),
        leg(SHORT_CE, "SELL", pricetype="LIMIT", price=58.2),
    ]))  # fmt: skip
    bought, sold = upstox.posts
    assert (bought["quantity"], bought["product"], bought["order_type"]) == (130, "I", "MARKET")
    assert bought["price"] == "0" and bought["trigger_price"] == "0"
    assert (sold["quantity"], sold["product"], sold["order_type"]) == (65, "D", "LIMIT")
    assert sold["price"] == 58.2


def test_the_orders_are_known_as_the_owner_s_own():
    """A stop left behind by one of them must not read as a strategy's (N10.4)."""
    assert legs.STRATEGY in leftover_books.OWN_SCREENS


def test_no_sold_leg_goes_before_every_bought_one_is_seen_filled(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fills_after = {LONG_CE: 6.0, LONG_PE: 1.0}
    filled_at_the_sale = []

    def look(sent):
        if sent["transaction_type"] == "SELL":
            filled_at_the_sale.append(
                [upstox._row(row)["status"] for row in upstox.rows if row["sent"] != sent]
            )

    upstox.on_post = look
    answer, _status = legs.place(USER, asked(CONDOR))
    assert set(states(answer).values()) == {"filled"}
    assert filled_at_the_sale[0] == ["complete", "complete"]


def test_a_set_with_nothing_bought_goes_in_the_order_picked(monkeypatch):
    upstox = world.live(monkeypatch)
    answer, _status = legs.place(USER, asked([leg(SHORT_PE, "SELL"), leg(SHORT_CE, "SELL")]))
    assert upstox.sent == [("SELL", SHORT_PE), ("SELL", SHORT_CE)]
    assert set(states(answer).values()) == {"filled"}


# ---- where it stops ------------------------------------------------------------------------------

STOPS = [
    # name, fates, what is sent, the states, why, at which leg
    ("the first bought leg is refused", {LONG_CE: world.REFUSED}, 1,
     {LONG_CE: "refused", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "refused", 0),
    ("the second bought leg is refused", {LONG_PE: world.REFUSED}, 2,
     {LONG_CE: "filled", LONG_PE: "refused", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "refused", 1),
    ("a bought leg is taken, then rejected for margin", {LONG_CE: world.REJECTED}, 1,
     {LONG_CE: "refused", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "refused", 0),
    ("the first sold leg is refused", {SHORT_CE: world.REFUSED}, 3,
     {LONG_CE: "filled", LONG_PE: "filled", SHORT_CE: "refused", SHORT_PE: "not_sent"},
     "refused", 2),
    ("the first sold leg is taken, then rejected for margin", {SHORT_CE: world.REJECTED}, 3,
     {LONG_CE: "filled", LONG_PE: "filled", SHORT_CE: "refused", SHORT_PE: "not_sent"},
     "refused", 2),
    ("the last leg is refused", {SHORT_PE: world.REFUSED}, 4,
     {LONG_CE: "filled", LONG_PE: "filled", SHORT_CE: "filled", SHORT_PE: "refused"},
     "refused", 3),
    ("no answer comes for a leg", {LONG_CE: world.TIMES_OUT}, 1,
     {LONG_CE: "unconfirmed", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "unconfirmed", 0),
    ("the answer names no order", {SHORT_CE: world.NO_ID}, 3,
     {LONG_CE: "filled", LONG_PE: "filled", SHORT_CE: "unconfirmed", SHORT_PE: "not_sent"},
     "unconfirmed", 2),
    ("a bought leg waits for its price", {LONG_PE: world.RESTS}, 2,
     {LONG_CE: "filled", LONG_PE: "working", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "not_filled", 1),
    ("a bought leg fills in part", {LONG_CE: world.PART}, 2,
     {LONG_CE: "part", LONG_PE: "filled", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "not_filled", 0),
    ("the rest of a bought leg is cancelled", {LONG_CE: world.CUT}, 1,
     {LONG_CE: "part", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "cancelled", 0),
    ("a bought leg ends as complete with less than asked", {LONG_CE: world.LESS}, 1,
     {LONG_CE: "part", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "cancelled", 0),
    ("the order book does not show a leg", {LONG_CE: world.UNSEEN}, 1,
     {LONG_CE: "sent", LONG_PE: "not_sent", SHORT_CE: "not_sent", SHORT_PE: "not_sent"},
     "not_read", 0),
    ("a sold leg waits for its price: the hedge is there, the next one goes",
     {SHORT_CE: world.RESTS}, 4,
     {LONG_CE: "filled", LONG_PE: "filled", SHORT_CE: "working", SHORT_PE: "filled"},
     "", None),
]  # fmt: skip


@pytest.mark.parametrize("name, fates, sent, expected, why, at", STOPS, ids=[s[0] for s in STOPS])
def test_a_set_stops_at_the_first_leg_that_does_not_go_as_asked(
    monkeypatch, name, fates, sent, expected, why, at
):
    upstox = world.live(monkeypatch)
    upstox.fate = fates
    answer, status = legs.place(USER, asked(CONDOR))
    assert status == 200
    assert len(upstox.posts) == sent
    assert states(answer) == expected
    assert (answer["stopped"], answer["stopped_at"], answer["done"]) == (why, at, True)


def test_nothing_is_undone_when_a_set_stops(monkeypatch):
    """Only orders for the legs asked, each once: no exit, no cancel (the fake refuses a DELETE and
    a PUT) and no second try."""
    upstox = world.live(monkeypatch)
    upstox.fate = {SHORT_CE: world.REJECTED}
    legs.place(USER, asked(CONDOR))
    assert upstox.sent == [("BUY", LONG_CE), ("BUY", LONG_PE), ("SELL", SHORT_CE)]


def test_a_refusal_keeps_the_broker_s_reason(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fate = {SHORT_CE: world.REJECTED}
    answer, _status = legs.place(USER, asked(SPREAD))
    assert row_of(answer, SHORT_CE)["said"] == world.MARGIN
    upstox.fate = {LONG_CE: world.REFUSED}
    answer, _status = legs.place(USER, asked(SPREAD, "request-0002", again=True))
    assert "The order was refused by Upstox" in row_of(answer, LONG_CE)["said"]


def test_an_order_book_that_does_not_answer_sends_nothing_after_the_first_leg(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.book_fails = True
    answer, _status = legs.place(USER, asked(SPREAD))
    assert upstox.sent == [("BUY", LONG_CE)]
    assert answer["stopped"] == "not_read" and states(answer)[SHORT_CE] == "not_sent"


def test_a_set_that_takes_too_long_sends_no_more_legs(monkeypatch):
    upstox = world.live(monkeypatch)
    clock = upstox.clock

    def slow(sent):
        clock.now += 50

    upstox.on_post = slow
    answer, _status = legs.place(USER, asked(CONDOR))
    assert len(upstox.posts) == 1 and answer["stopped"] == "too_slow"
    assert answer["stopped_at"] == 1


@pytest.mark.parametrize("how", ["an exit of the bought leg", "an Exit all", "one still going"])
def test_an_exit_sent_meanwhile_stops_the_set_before_the_sold_leg(monkeypatch, how):
    """From another screen, once the bought leg's order has gone and filled, before the sold
    leg's turn: the bought leg reads filled in the order book, and what it bought may be gone.
    The sold one is never sent alone. (While the leg itself is on its way an exit of its position
    is refused: the tests of the claim, below.)"""
    upstox = world.live(monkeypatch)
    going, real, bought = [], upstox.get, ("NFO", LONG_CE, "NRML")

    def exits(url, **more):
        book = real(url, **more)
        filled = url.endswith("/retrieve-all") and any(
            row["status"] == "complete" for row in book.json()["data"]
        )
        if not filled or going:
            return book
        with exit_guard.EXITS.one("live", bought) as busy:  # the leg's own claim is let go
            assert busy is None
            statuses = {row["order_id"]: row["status"] for row in book.json()["data"]}
            assert exit_guard.EXITS.hold_verdict("live", bought, statuses) is None  # it ended
            going.append(None)
            if how == "an exit of the bought leg":
                exit_guard.exit_placed("live", *bought, ("X1",))
        if how != "an exit of the bought leg":
            claim = (exit_guard.EXITS.every("live") if how == "an Exit all"
                     else exit_guard.EXITS.one("live", bought))  # fmt: skip
            going[0] = claim
            assert claim.__enter__() is None
        return book

    monkeypatch.setattr(upstox, "get", exits)
    answer, _status = legs.place(USER, asked(SPREAD))
    going = [claim for claim in going if claim is not None]
    for claim in going:
        claim.__exit__(None, None, None)
    assert upstox.sent == [("BUY", LONG_CE)]
    assert (answer["stopped"], answer["stopped_at"]) == ("exiting", 1)
    assert states(answer) == {LONG_CE: "filled", SHORT_CE: "not_sent"}


def an_earlier_exit(upstox, fate: str) -> None:
    """An exit of the bought leg's contract placed before the set, as the order book shows it."""
    sent = {"quantity": LOT, "product": "D", "transaction_type": "SELL",
            "instrument_token": world.TOKENS[LONG_CE]}  # fmt: skip
    upstox.rows.append({"id": "X1", "sent": sent, "fate": fate, "at": 0.0, "symbol": LONG_CE})
    exit_guard.exit_placed("live", "NFO", LONG_CE, "NRML", ("X1",))


def test_an_exit_placed_before_the_set_and_ended_does_not_stop_it(monkeypatch):
    upstox = world.live(monkeypatch)
    an_earlier_exit(upstox, world.FILLS)
    monkeypatch.setattr(legs, "_now", lambda: legs.time.time() + 1)
    assert legs.place(USER, asked(SPREAD))[0]["stopped"] == "" and len(upstox.posts) == 2


# ---- a leg claims its position, as every exit does (v0.27.0 review, the suspicion) ---------------


@pytest.mark.parametrize("shown", ["working", "not in the book"])
def test_an_earlier_exit_whose_order_has_not_ended_holds_the_whole_set(monkeypatch, shown):
    upstox = world.live(monkeypatch)
    if shown == "working":
        an_earlier_exit(upstox, world.RESTS)
    else:
        exit_guard.exit_placed("live", "NFO", LONG_CE, "NRML", ("X1",))
    answer, status = legs.place(USER, asked(SPREAD))
    assert status == 409 and answer["nothing_sent"] is True and upstox.posts == []
    assert "this order was not sent" in answer["message"]


def test_an_exit_tapped_while_a_leg_is_on_its_way_is_refused_and_held_after(monkeypatch):
    """65 of the sold leg's contract are held, and the set sells them. An Exit of that position
    in the same instant would be sized from books that do not show the leg: it is refused while
    the leg is being sent, and after it until the order book shows the leg's order ended."""
    upstox = world.live(monkeypatch)
    upstox.held[SHORT_CE] = LOT
    place, seen = ("NFO", SHORT_CE, "NRML"), []

    def exit_tapped(sent):
        if world.SYMBOLS[sent["instrument_token"]] == SHORT_CE:
            with exit_guard.EXITS.one("live", place) as busy:
                seen.append(busy)
            seen.append(exit_guard.why_busy("live", *place))

    upstox.on_post = exit_tapped
    upstox.fate[SHORT_CE] = world.RESTS  # a limit that waits: its order has not ended
    answer, _status = legs.place(USER, asked(SPREAD))
    assert upstox.sent == [("BUY", LONG_CE), ("SELL", SHORT_CE)] and answer["stopped"] == ""
    assert all(busy and "is already on its way" in busy for busy in seen) and len(seen) == 2
    resting = row_of(answer, SHORT_CE)["orderid"]
    said = exit_guard.hold_verdict("live", *place, {resting: "open"})
    assert said and "Orders" in said  # the working order is named, to cancel or change
    assert exit_guard.hold_verdict("live", *place, {resting: "complete"}) is None
    assert exit_guard.hold_verdict("live", *place, {resting: "complete"}) is None  # and ended


def test_a_closing_leg_whose_answer_never_came_is_held_as_a_close_is(monkeypatch):
    """65 of the bought leg's contract are held short: its buy closes them."""
    upstox = world.live(monkeypatch)
    upstox.held[LONG_CE] = -LOT
    upstox.fate[LONG_CE] = world.TIMES_OUT
    answer, _status = legs.place(USER, asked(SPREAD))
    assert states(answer)[LONG_CE] == "unconfirmed" and len(upstox.posts) == 1
    assert ("NFO", LONG_CE, "NRML") in exit_guard.EXITS.placed_lately("live")
    said = exit_guard.hold_verdict("live", "NFO", LONG_CE, "NRML", {})
    assert said and "not confirmed" in said


# ---- only a leg on the closing side notes a hold (the review of v0.27.0, finding 4) --------------


def test_a_leg_that_adds_notes_no_hold_so_no_exit_waits_for_it(monkeypatch):
    """Nothing is held of either contract: both legs open. Each noted a hold all the same, and
    while its order rested every exit of that contract, the server watch's stop included, was
    refused for "the earlier exit", which a buy that adds is not."""
    upstox = world.live(monkeypatch)
    upstox.fate[SHORT_CE] = world.RESTS  # a limit that waits: its order has not ended
    answer, _status = legs.place(USER, asked(SPREAD))
    assert upstox.sent == [("BUY", LONG_CE), ("SELL", SHORT_CE)] and answer["stopped"] == ""
    assert exit_guard.EXITS.placed_lately("live") == set() and len(exit_guard.EXITS) == 0
    resting = row_of(answer, SHORT_CE)["orderid"]
    assert exit_guard.hold_verdict("live", "NFO", SHORT_CE, "NRML", {resting: "open"}) is None


def test_a_leg_further_the_way_already_held_adds_and_one_the_other_way_closes(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.held = {LONG_CE: LOT, SHORT_CE: LOT}  # long both: the buy adds, the sell closes
    legs.place(USER, asked(SPREAD))
    assert exit_guard.EXITS.placed_lately("live") == {("NFO", SHORT_CE, "NRML")}


def test_an_adding_leg_whose_answer_never_came_notes_no_hold(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fate[LONG_CE] = world.TIMES_OUT
    answer, _status = legs.place(USER, asked(SPREAD))
    assert states(answer)[LONG_CE] == "unconfirmed" and len(upstox.posts) == 1
    assert exit_guard.EXITS.placed_lately("live") == set()


@pytest.mark.parametrize("why", ["the positions were not read", "its row is missing"])
def test_a_leg_the_books_cannot_place_is_held_as_one_that_closes(monkeypatch, why):
    """Unknown is never "it adds": a row Upstox does not list ten minutes after a fill of the
    contract may hide what was carried from yesterday (fills.row_overdue)."""
    upstox = world.live(monkeypatch)
    if why == "its row is missing":
        sent = {"quantity": LOT, "product": "D", "transaction_type": "SELL",
                "instrument_token": world.TOKENS[LONG_CE]}  # fmt: skip
        upstox.rows.append({"id": "OLD1", "sent": sent, "fate": world.FILLS, "at": 0.0,
                            "symbol": LONG_CE, "ago": 600})  # fmt: skip
        legs.place(USER, asked(SPREAD))
        assert exit_guard.EXITS.placed_lately("live") == {("NFO", LONG_CE, "NRML")}
    else:
        real = legs._may_close
        monkeypatch.setattr(upstox, "positions_fail", True)
        seen = []
        monkeypatch.setattr(legs, "_may_close", lambda leg, pipe: seen.append(real(leg, pipe))
                            or seen[-1])  # fmt: skip
        legs.place(USER, asked(SPREAD))
        assert seen and all(seen)


def test_the_books_are_read_before_the_claim_never_under_it(monkeypatch):
    """No request waits on Upstox inside a position's claim that was not there before."""
    upstox = world.live(monkeypatch)
    real, under = legs.surface_exits.upstox_book, []

    def read(token, broker, exchange, symbol, product, side):
        under.append(len(exit_guard.EXITS))
        return real(token, broker, exchange, symbol, product, side)

    monkeypatch.setattr(legs.surface_exits, "upstox_book", read)
    legs.place(USER, asked(SPREAD))
    assert under == [0, 0] and len(upstox.posts) == 2


def test_the_sandbox_reads_no_book_to_place_a_leg(monkeypatch, listed):
    """Control: the sandbox notes no hold, so nothing is read to tell which way a leg trades."""
    world.sandbox(monkeypatch, {LONG_CE: 120.0, SHORT_CE: 80.0})
    monkeypatch.setattr(legs.surface_exits, "upstox_book", lambda *a: 1 / 0)
    answer, _status = legs.place(USER, asked(SPREAD, mode="sandbox"))
    assert set(states(answer).values()) == {"filled"}


def test_a_refused_leg_leaves_no_hold_and_the_sandbox_none_at_all(monkeypatch, listed):
    upstox = world.live(monkeypatch)
    upstox.fate[LONG_CE] = world.REFUSED
    legs.place(USER, asked(SPREAD))
    assert exit_guard.EXITS.placed_lately("live") == set() and len(exit_guard.EXITS) == 0
    world.sandbox(monkeypatch, {LONG_CE: 120.0, SHORT_CE: 80.0})
    answer, _status = legs.place(USER, asked(SPREAD, "request-0002", mode="sandbox"))
    assert set(states(answer).values()) == {"filled"}
    assert exit_guard.EXITS.placed_lately("sandbox") == set() and len(exit_guard.EXITS) == 0


def test_a_leg_and_an_exit_released_together_never_both_go(monkeypatch):
    """Barrier-synchronised, real threads: the set's sold leg reaches its send as an Exit of the
    same position reaches its own. Whichever claims first goes; the other is refused or not sent.
    On the code before v0.27.0 the leg took no claim, and both went every time."""
    from sudarshan.books import surface_exits

    place = ("NFO", SHORT_CE, "NRML")
    for run in range(12):
        upstox = world.live(monkeypatch)
        upstox.held[SHORT_CE] = LOT  # the position the Exit is for: the sold leg closes it
        monkeypatch.setattr(exit_guard, "EXITS", exit_guard.ExitsInFlight())
        meet, exits_sent, out = threading.Barrier(2), [], {}
        real_one = exit_guard.EXITS.one

        def one(book, position, order=False, rests=False, meet=meet, real_one=real_one):
            if position == place:  # both reach the claim of this position together
                try:
                    meet.wait(2)
                except threading.BrokenBarrierError:
                    pass
            return real_one(book, position, order, rests=rests)

        monkeypatch.setattr(exit_guard.EXITS, "one", one)

        def exit_send(exits_sent=exits_sent):
            exits_sent.append(1)
            return True, {"status": "success", "orderid": "X9"}, 200

        def tap(out=out, exit_send=exit_send):
            out["exit"] = surface_exits.exit_once("live", *place, exit_send)

        def set_of_legs(out=out, run=run):
            out["set"] = legs.place(USER, asked(SPREAD, f"request-{run:04d}"))[0]

        threads = [threading.Thread(target=tap), threading.Thread(target=set_of_legs)]
        for each in threads:
            each.start()
        for each in threads:
            each.join(20)
        leg_sent = ("SELL", SHORT_CE) in upstox.sent
        assert len(exits_sent) + leg_sent == 1, (run, exits_sent, upstox.sent, out)
        if leg_sent:  # the exit met the leg's claim, or the hold noted after it
            assert out["exit"][0] is False and out["exit"][2] in (409, 424)
            assert "NIFTY 26000 CE" in out["exit"][1]["message"]
        else:  # the leg met the exit's claim, or its hold
            assert out["set"]["stopped"] == "exiting" and out["set"]["stopped_at"] == 1
            assert states(out["set"]) == {LONG_CE: "filled", SHORT_CE: "not_sent"}
            assert "this order was not sent" in row_of(out["set"], SHORT_CE)["said"]


def test_the_waits_are_bounded(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fate = {LONG_CE: world.RESTS, LONG_PE: world.RESTS}
    start = upstox.clock.now
    legs.place(USER, asked(CONDOR))
    assert upstox.clock.now - start <= 2 * legs.SETTLE_S + legs.FILL_S
    assert upstox.reads < 30


# ---- one tap, one set ----------------------------------------------------------------------------


def test_the_same_request_twice_places_one_set_and_says_what_it_came_to(monkeypatch):
    upstox = world.live(monkeypatch)
    first, _status = legs.place(USER, asked(SPREAD))
    again, status = legs.place(USER, asked(SPREAD))
    assert status == 200 and again == first and len(upstox.posts) == 2


def test_two_taps_at_once_place_one_set(monkeypatch):
    """The second request lands while the first one's order is on its way to Upstox."""
    upstox = world.live(monkeypatch)
    seen = []

    def second(sent):
        if not seen:
            seen.append(legs.place(USER, asked(SPREAD, "request-0002")))
            seen.append(legs.place(USER, asked(SPREAD)))  # the same request, sent twice

    upstox.on_post = second
    answer, _status = legs.place(USER, asked(SPREAD))
    assert len(upstox.posts) == 2 and answer["stopped"] == ""
    (other, other_status), (same, same_status) = seen
    assert other_status == 409 and "still being placed" in other["message"]
    assert same_status == 200 and same["done"] is False
    assert states(same) == {LONG_CE: "sending", SHORT_CE: "waiting"}


def test_the_same_request_landing_at_the_claim_places_one_set(monkeypatch):
    """The same request, sent twice by the phone's network, runs whole between the second one's
    first look and its claim: the second places nothing, even where he said "place them again"."""
    upstox = world.live(monkeypatch)
    real, inside = legs._legs, []

    def landing(raw):
        if not inside:
            inside.append(None)
            inside[0] = legs.place(USER, asked(SPREAD, again=True))
        return real(raw)

    monkeypatch.setattr(legs, "_legs", landing)
    answer, status = legs.place(USER, asked(SPREAD, again=True))
    assert status == 200 and len(upstox.posts) == 2
    assert answer == inside[0][0] and answer["done"]


def test_forty_requests_at_once_claim_one_set(monkeypatch):
    world.live(monkeypatch)
    ready, won, refused = threading.Barrier(40), [], []

    def take(n):
        run = legs.Run(f"request-{n:04d}", "live", legs._legs(SPREAD), at=1.0)
        ready.wait()
        try:
            if legs.RUNS.begin(run, again=False) is None:
                won.append(run)
        except legs.Refused as no:
            refused.append(no.status)

    threads = [threading.Thread(target=take, args=(n,)) for n in range(40)]
    for each in threads:
        each.start()
    for each in threads:
        each.join()
    assert len(won) == 1 and refused == [409] * 39


def test_the_same_legs_a_moment_later_are_asked_about_first(monkeypatch):
    upstox = world.live(monkeypatch)
    legs.place(USER, asked(SPREAD))
    upstox.clock.now += 60
    answer, status = legs.place(USER, asked(SPREAD, "request-0002"))
    assert status == 409 and answer["nothing_sent"] is True and len(upstox.posts) == 2
    assert re.search(r"were sent at \d\d:\d\d:\d\d", answer["message"])
    assert states(answer["earlier"]) == {LONG_CE: "filled", SHORT_CE: "filled"}
    # he says so: they go
    legs.place(USER, asked(SPREAD, "request-0003", again=True))
    assert len(upstox.posts) == 4


def test_the_same_legs_after_a_set_that_sent_nothing_go_at_once(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fate = {LONG_CE: world.REFUSED}
    legs.place(USER, asked(SPREAD))
    upstox.fate = {}
    answer, status = legs.place(USER, asked(SPREAD, "request-0002"))
    assert status == 200 and set(states(answer).values()) == {"filled"}


def test_the_same_legs_two_minutes_later_go_without_asking(monkeypatch):
    upstox = world.live(monkeypatch)
    legs.place(USER, asked(SPREAD))
    upstox.clock.now += legs.SAME_LEGS_S
    assert legs.place(USER, asked(SPREAD, "request-0002"))[1] == 200


def test_the_record_is_bounded():
    runs = legs.Runs()
    for n in range(3 * legs.RUNS_KEPT):
        run = legs.Run(f"request-{n:04d}", "live", [], at=float(n))
        assert runs.begin(run, again=True) is None
        runs.end(run)
    assert len(runs._runs) == legs.RUNS_KEPT and runs._placing == {}


def test_a_set_that_breaks_lets_the_next_one_go(monkeypatch):
    world.live(monkeypatch)

    def broken(run, pipe):
        raise RuntimeError("test only")

    monkeypatch.setattr(legs, "_place_all", broken)
    with pytest.raises(RuntimeError):
        legs.place(USER, asked(SPREAD))
    told = legs.RUNS.told("request-0001")
    assert told["done"] and told["stopped"] == "unconfirmed"
    monkeypatch.undo()
    assert legs.RUNS._placing == {}


# ---- the pipe, decided once ----------------------------------------------------------------------


def test_switching_to_analyze_mode_in_the_middle_changes_nothing_for_a_live_set(monkeypatch):
    upstox = world.live(monkeypatch)
    from services import place_order_service

    def switched(sent):
        monkeypatch.setattr(place_order_service, "get_analyze_mode", lambda: True)

    upstox.on_post = switched
    answer, _status = legs.place(USER, asked(CONDOR))
    assert len(upstox.posts) == 4 and set(states(answer).values()) == {"filled"}


def test_a_sandbox_set_never_reaches_upstox_even_when_the_app_goes_live_in_the_middle(monkeypatch):
    """The switch lands at the write: after the mode was checked, before the order call."""
    world.sandbox(monkeypatch, {LONG_CE: 102.4, SHORT_CE: 58.2})
    from services import place_order_service

    def reached(name):
        raise AssertionError("a sandbox leg looked for a broker")

    real = place_order_service.import_broker_module
    looked = []

    def looking(name):
        looked.append(name)
        return real(name) if not name else reached(name)

    monkeypatch.setattr(place_order_service, "import_broker_module", looking)
    monkeypatch.setattr(place_order_service, "get_analyze_mode", lambda: False)
    answer, status = legs.place(USER, asked(SPREAD, mode="sandbox"))
    assert status == 200 and looked == [""]
    assert states(answer) == {LONG_CE: "refused", SHORT_CE: "not_sent"}


@pytest.mark.parametrize("value", [None, "", "off", "yes", "1", "ON please"])
def test_off_sends_nothing(monkeypatch, value):
    upstox = world.live(monkeypatch)
    if value is None:
        monkeypatch.delenv(order_flags.LEGS_TOGETHER)
    else:
        monkeypatch.setenv(order_flags.LEGS_TOGETHER, value)
    for mode in ("live", "sandbox"):
        answer, status = legs.place(USER, asked(SPREAD, mode=mode))
        assert (
            status == 403
            and answer["nothing_sent"] is True
            and "off on this server" in answer["message"]
        )
    assert upstox.posts == [] and upstox.reads == 0


def test_the_sandbox_stage_never_places_in_live(monkeypatch):
    upstox = world.live(monkeypatch)
    monkeypatch.setenv(order_flags.LEGS_TOGETHER, "sandbox")
    assert legs.place(USER, asked(SPREAD))[1] == 403 and upstox.posts == []


@pytest.mark.parametrize("shown, analyze", [("live", True), ("sandbox", False)])
def test_a_screen_opened_in_the_other_mode_places_nothing(monkeypatch, shown, analyze):
    upstox = world.live(monkeypatch)
    world.owner(monkeypatch, analyze=analyze)
    answer, status = legs.place(USER, asked(SPREAD, mode=shown))
    assert status == 409 and "Nothing was sent" in answer["message"] and upstox.posts == []


def test_semi_auto_mode_and_no_login_send_nothing(monkeypatch):
    upstox = world.live(monkeypatch)
    world.owner(monkeypatch, analyze=False, mode="semi_auto")
    answer, status = legs.place(USER, asked(SPREAD))
    assert status == 409 and "Semi-Auto" in answer["message"]
    world.owner(monkeypatch, analyze=False, mode="unknown")
    answer, status = legs.place(USER, asked(SPREAD))
    assert (status, answer["message"]) == (409, legs.MODE_UNREAD_SAID)
    world.owner(monkeypatch, analyze=False, token=None)
    answer, status = legs.place(USER, asked(SPREAD))
    assert status == 403 and "Log in to Upstox" in answer["message"]
    assert upstox.posts == []


# ---- what may be asked ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"exchange": "NSE"}, {"exchange": "MCX"}, {"symbol": ""}, {"symbol": 5},
        {"symbol": "NIFTY29DEC2699900CE"}, {"action": "buy"}, {"product": "CNC"},
        {"pricetype": "SL"}, {"pricetype": "SL-M"}, {"quantity": 0}, {"quantity": -65},
        {"quantity": 66}, {"quantity": 6 * LOT}, {"quantity": "65"}, {"quantity": 65.0},
        {"quantity": True}, {"pricetype": "LIMIT", "price": 0},
        {"pricetype": "LIMIT", "price": 58.22}, {"pricetype": "LIMIT", "price": "58.2"},
        {"pricetype": "LIMIT", "price": float("nan")}, {"pricetype": "LIMIT", "price": -58.2},
    ],
)  # fmt: skip
def test_a_leg_that_is_not_one_refuses_the_whole_set(monkeypatch, change):
    upstox = world.live(monkeypatch)
    answer, status = legs.place(
        USER, asked([leg(LONG_CE, "BUY"), {**leg(SHORT_CE, "SELL"), **change}])
    )
    assert status == 400 and "Nothing was sent" in answer["message"] and upstox.posts == []


@pytest.mark.parametrize(
    "change",
    [
        {"legs": None}, {"legs": []}, {"legs": [leg(LONG_CE, "BUY")]}, {"legs": [*CONDOR, SPREAD[0]]},
        {"legs": [leg(LONG_CE, "BUY"), leg(LONG_CE, "SELL")]}, {"legs": [leg(LONG_CE, "BUY"), "x"]},
        {"request": None}, {"request": "short"}, {"request": "a" * 65}, {"request": "request 0001"},
        {"mode": "both"}, {"mode": None},
    ],
)  # fmt: skip
def test_a_request_that_is_not_one_is_refused(monkeypatch, change):
    upstox = world.live(monkeypatch)
    answer, status = legs.place(USER, {**asked(SPREAD), **change})
    assert status == 400 and answer["nothing_sent"] is True and upstox.posts == []


def test_an_exit_on_its_way_for_a_leg_s_position_holds_the_set(monkeypatch):
    upstox = world.live(monkeypatch)
    with exit_guard.EXITS.one("live", ("NFO", SHORT_CE, "NRML")) as busy:
        assert busy is None
        answer, status = legs.place(USER, asked(SPREAD))
    assert status == 409 and "NIFTY 26000 CE is already on its way" in answer["message"]
    assert upstox.posts == []


# ---- the owner's limits --------------------------------------------------------------------------


def test_a_set_over_a_limit_sends_nothing_and_says_which_leg(monkeypatch):
    """The basket's own check (``sudarshan.guard.batch.basket``), asked once for the whole set
    before any leg is sent, with every leg in the order it would go."""
    upstox = world.live(monkeypatch)
    seen = []

    def over(basket, token, original):
        seen.append((basket, token, original, len(upstox.posts)))
        return False, {"status": "error", "message": "Nothing in this basket was sent."}, 403

    monkeypatch.setattr(legs.risk_batch, "basket", over)
    answer, status = legs.place(USER, asked(CONDOR))
    assert status == 403 and answer == {
        "status": "error", "message": "Nothing in this basket was sent.", "nothing_sent": True}  # fmt: skip
    ((basket, token, original, sent_before),) = seen
    assert [each["action"] for each in basket["orders"]] == ["BUY", "BUY", "SELL", "SELL"]
    assert token == world.TOKEN and original["apikey"] == world.API_KEY and sent_before == 0
    assert upstox.posts == []
    told = legs.RUNS.told("request-0001")
    assert told["stopped"] == "limits" and set(states(told).values()) == {"not_sent"}


def test_the_kill_switch_refuses_the_whole_set(monkeypatch, tmp_path):
    """Through the real gate, one store and one Upstox: nothing is half placed under it."""
    from datetime import UTC, datetime

    from sudarshan.guard import flag, gate, store

    upstox = world.live(monkeypatch)
    kept = store.RiskStore(tmp_path / "risk.db")
    guard = gate.Gate(store=kept)
    guard.set_state(
        store.KillSwitchState(on=True, since=datetime(2026, 12, 23, 5, tzinfo=UTC), surface="app")
    )
    monkeypatch.setattr(gate, "GATE", guard)
    monkeypatch.setenv(flag.ENV, "on")
    answer, status = legs.place(USER, asked(SPREAD))
    assert status == 403 and upstox.posts == [], answer
    assert "the kill switch is on" in answer["message"] and "Nothing" in answer["message"]
    kept.dispose()


# ---- the sandbox, through its own order manager ---------------------------------------------------


def test_a_set_in_the_sandbox_fills_and_leaves_both_positions(monkeypatch, listed):
    from database.sandbox_db import SandboxOrders, SandboxPositions

    world.sandbox(monkeypatch, {LONG_CE: 102.4, SHORT_CE: 58.2})
    answer, status = legs.place(USER, asked(SPREAD, mode="sandbox"))
    assert status == 200, answer
    assert [row["symbol"] for row in answer["legs"]] == [LONG_CE, SHORT_CE]
    assert states(answer) == {LONG_CE: "filled", SHORT_CE: "filled"}, answer
    held = {row.symbol: row.quantity for row in SandboxPositions.query.filter_by(user_id=USER)}
    assert held == {LONG_CE: LOT, SHORT_CE: -LOT}
    assert {row.strategy for row in SandboxOrders.query.filter_by(user_id=USER)} == {"Payoff"}


def test_a_sandbox_buy_left_waiting_stops_the_sale(monkeypatch, listed):
    from database.sandbox_db import SandboxOrders

    world.sandbox(monkeypatch, {LONG_CE: 102.4, SHORT_CE: 58.2})
    waits = [leg(LONG_CE, "BUY", pricetype="LIMIT", price=90.0), leg(SHORT_CE, "SELL")]
    answer, _status = legs.place(USER, asked(waits, mode="sandbox"))
    assert states(answer) == {LONG_CE: "working", SHORT_CE: "not_sent"}
    assert answer["stopped"] == "not_filled"
    assert SandboxOrders.query.filter_by(user_id=USER).count() == 1


# ---- how it is written ---------------------------------------------------------------------------


def test_there_is_no_second_way_to_place_an_order():
    code = Path(legs.__file__).read_text(encoding="utf-8")
    assert not re.search(r"httpx|\.post\(|place_order_api|import_broker_module", code)
    assert code.count("place_order_with_auth(") == 2  # Live's and the sandbox's
    assert code.count("force_live=True") == 1


def test_nothing_waits_under_the_lock():
    code = Path(legs.__file__).read_text(encoding="utf-8")
    runs = code[code.index("class Runs:") : code.index("RUNS = Runs()")]
    assert not re.search(r"sleep|look\(|send\(|logger", runs)
