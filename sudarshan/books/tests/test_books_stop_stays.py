"""A stop, a target or a trail of the scalping terminal is let go only when its work is done (M6.9,
v0.29.0: `scalp_stops.py`), in Auto too.

What dropped one without a word before: a book that could not be read, a position the positions did not
list yet, a table that could not be read, a stop set in the place of one whose read was late, a restart
before the feed was there, a switch to the other mode and back. Through the server's own watch, over a
fake Upstox account and the real sandbox (`approvals_world.py`, `stop_watch.py`).
"""

from __future__ import annotations

import threading
import time
import types
from datetime import date, datetime, timedelta

import approvals_world
import httpx
import pytest
from approvals_world import CONTRACT, KEY, LOT, NAME, WORLDS, refusal
from stop_watch import KINDS, WHERE, Watch, hold_and_watch, together, waiting

from sudarshan.books import compared, exit_guard, order_flags, scalp_stops, surface_exits

SWITCH = order_flags.SCALP_STOP_AT_ONCE
OTHER = {"live": "analyze", "analyze": "live"}
LOST = httpx.ReadTimeout("The read operation timed out")
SOLD = [("SELL", LOT, "MARKET")]
FREEZE = 1755  # NIFTY's freeze quantity in whole lots, as `route_world` gives it
READS = pytest.mark.parametrize("read", [1, 2], ids=["as the watch reads", "as the close is sized"])


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    monkeypatch.delenv(SWITCH, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0  # no claim is left behind, whatever became of the close
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    monkeypatch.delenv(SWITCH, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


def _unread(world, patch, what: str) -> None:
    """What is held cannot be read from here on: the positions, or the order book."""
    if world.pipe == "live":
        patch.setattr(world.upstox, "down", {what})
        return
    name = {"positions": "sandbox_get_positions", "orders": "sandbox_get_orderbook"}[what]
    patch.setattr(f"services.sandbox_service.{name}", lambda *_args: (False, {}, 500))


class _Locked:
    """The stops' table while it cannot be read or written."""

    def query(self, *_what):
        raise RuntimeError("database is locked")

    def rollback(self) -> None: ...
    def remove(self) -> None: ...


# -- what is held cannot be read ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mode", ["auto", "semi_auto"])
@pytest.mark.parametrize("what", ["positions", "orders"])
def test_a_book_that_cannot_be_read_is_not_a_flat_position(world, what, mode, kind):
    watch = hold_and_watch(world, mode, kind, held=2 * LOT)
    with world.monkeypatch.context() as patch:
        _unread(world, patch, what)
        for _each in range(3):
            watch.tick()
            assert (world.sent_now(), world.net(), waiting(world)) == ([], 2 * LOT, [])
            assert watch.set()
    world.closed_by_hand("SELL", LOT)  # half of it goes by hand between two tries
    watch.tick()  # and the close is for what the book says then
    if mode == "auto":
        assert (world.sent_now(), world.net()) == (SOLD, 0)
    else:
        assert (world.sent_now(), waiting(world)[0]["quantity"]) == ([], LOT)
    assert not watch.set()


def test_nothing_held_ends_it_quietly(world):
    watch = hold_and_watch(world, "auto")
    world.closed_by_hand("SELL", LOT)
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set(), watch.told) == ([], 0, False, [])


def test_a_position_opened_a_moment_ago_is_held_before_the_positions_list_it(live):
    live.switch("live", "auto")
    live.upstox.fill("BUY", LOT)
    watch = Watch(live)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_a_share_he_no_longer_holds_by_both_books_is_not_held(live, monkeypatch):
    """Bought and sold today, and no row for it any more: the day's fills say it (`Book.closed_out`)."""
    watch = Watch(live)
    gone = surface_exits.Book(statuses={}, listed=False, closed_out=True)
    monkeypatch.setattr(surface_exits, "upstox_book", lambda *_args: gone)
    watch.tick()
    assert (live.sent_now(), watch.set()) == ([], False)


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        ((False, {"message": "Error fetching positions data"}, 500), None),
        ((True, "a page of a gateway", 200), None),
        ((True, {"status": "success"}, 200), None),
        ((True, {"data": [{**WHERE, "quantity": "?"}]}, 200), None),
        (RuntimeError("no network"), None),
        ((True, {"data": []}, 200), 0),
        ((True, {"data": [{**WHERE, "quantity": "0"}]}, 200), 0),
        ((True, {"data": [{**WHERE, "quantity": "-65.0"}]}, 200), -LOT),
    ],
)
def test_the_positions_of_another_broker_are_read_by_the_same_rule(live, answer, says):
    watch = Watch(live, side="SELL", initial_sl=99.0, current_sl=99.0)  # a short's stop

    def positions(**_session):
        if isinstance(answer, BaseException):
            raise answer
        return answer

    live.monkeypatch.setattr("services.positionbook_service.get_positionbook", positions)
    live.monkeypatch.setattr(
        surface_exits, "upstox_book", lambda *_args: surface_exits.Book(sized=False)
    )
    sent = []
    live.monkeypatch.setattr(
        "blueprints.scalping._reducing_exit",
        lambda *args: sent.append(args[3:5]) or (False, {"status": "error"}, 400),
    )
    watch.tick()
    assert (sent, watch.set()) == ([("BUY", LOT)] if says else [], says != 0)


# -- a position of the other side ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["auto", "semi_auto"])
@pytest.mark.parametrize(
    ("side", "held", "more", "says"),
    [
        ("BUY", -LOT, {}, "it was set for a long position and you are short 65 as NRML now"),
        ("SELL", LOT, {"initial_sl": 99.0, "current_sl": 99.0},
         "it was set for a short position and you are long 65 as NRML now"),
    ],
    ids=["a long's stop, and a short is held", "a short's stop, and a long is held"],
)  # fmt: skip
def test_a_stop_never_acts_on_a_position_of_the_other_side(world, mode, side, held, more, says):
    """Its row stays when the position is closed another way, and it is for one contract: a long's
    stop bought back a short he opened later (v0.29.0 review). Nothing goes, it is done, he is told."""
    world.hold(held)
    world.sent_now()
    world.switch(world.pipe, mode)
    watch = Watch(world, side=side, **more)
    watch.tick()
    assert (world.sent_now(), world.net(), waiting(world), watch.set()) == ([], held, [], False)
    [told] = watch.told
    assert says in told and "Nothing was sent, and this stop is done" in told
    assert told.startswith("Sandbox: " if world.pipe == "analyze" else "Your stop on")
    watch.tick()  # and no word comes after it
    assert (world.sent_now(), len(watch.told)) == ([], 1)


def test_turned_between_the_look_and_the_claim_it_sends_nothing_and_ends_with_the_next_price(live):
    watch = hold_and_watch(live, "auto")
    _late(live, 2, lambda: live.upstox.fill("SELL", 2 * LOT))  # he turns it as the close is sized
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], -LOT, True)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], -LOT, False)
    assert "you are short 65 as NRML now" in watch.told[-1]


@pytest.mark.parametrize("was", [0, LOT], ids=["an entry", "a long that is turned"])
def test_one_just_set_outlives_books_that_are_its_own_order_behind(live, was):
    """The terminal sets its stop for an entry as the order has gone. Hit in that second, with the fill in
    neither book yet, it was let go of, and the short then opened with no stop, without a word."""
    live.hold(was)
    live.sent_now()
    live.switch("live", "auto")
    entry = live.upstox._order("SELL", was + LOT, CONTRACT, "D", "MARKET", 0)
    watch = Watch(live, side="SELL", initial_sl=99.0, current_sl=99.0)
    live.monkeypatch.setattr(scalp_stops, "SETTLES_S", 3600.0)
    watch.monitor._states = {}
    watch.monitor.sync()  # as the page's save has it taken up
    watch.tick()
    assert (live.sent_now(), watch.set(), watch.told) == ([], True, [])
    entry.update(status="complete", filled_quantity=was + LOT, pending_quantity=0)
    assert live.net() == -LOT
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([("BUY", LOT, "MARKET")], 0, False)


@pytest.mark.parametrize("held", [0, -LOT], ids=["nothing is held", "the other side is"])
def test_one_set_a_while_ago_is_let_go_of_whatever_other_stop_was_set_since(live, held):
    watch = hold_and_watch(live, "auto", held=held)
    watch.monitor._states = {}
    watch.monitor.sync()
    seen = watch.monitor._states[watch.key]["seen_at"]
    watch.monitor.sync()  # another stop was saved: this one is no newer for it
    assert watch.monitor._states[watch.key]["seen_at"] == seen
    live.monkeypatch.setattr(scalp_stops, "SETTLES_S", 3600.0)
    watch.tick()
    assert watch.set()
    watch.monitor._states[watch.key]["seen_at"] = seen - 3600.0
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], held, False)


# -- the read answers late -----------------------------------------------------------------------------------


def _late(live, read: int, act) -> None:
    """``act`` happens while the order book is on its way, at the first or the second read of it."""
    live.upstox.on = {"orders": [None] * (read - 1) + [act]}


@READS
@pytest.mark.parametrize("mode", ["auto", "semi_auto"])
def test_removed_while_the_books_are_read_nothing_goes(live, read, mode):
    watch = hold_and_watch(live, mode)
    _late(live, read, watch.remove)
    watch.tick()
    assert (live.sent_now(), live.net(), waiting(live), watch.set()) == ([], LOT, [], False)
    assert exit_guard.EXITS.placed_lately("live") == set()  # nor is his own Exit held back for it


@READS
def test_changed_while_the_books_are_read_the_new_one_is_judged_by_its_own_price(live, read):
    watch = hold_and_watch(live, "auto")
    _late(live, read, watch.set_another)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], LOT, True)
    assert watch.monitor._states[watch.key]["initial_sl"] == 97.0
    watch.tick(98.0)
    assert live.sent_now() == []
    watch.tick(96.5)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


@READS
def test_closed_by_hand_while_the_books_are_read_nothing_more_goes(live, read):
    watch = hold_and_watch(live, "auto")
    _late(live, read, lambda: live.upstox.fill("SELL", LOT))
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], 0, False)


def test_what_fills_as_the_close_is_sized_goes_with_the_next_try(live):
    """The rest of an entry, between the watch's look and the book read under the claim. The close went
    out whole for what it asked, and what came after it was watched by nobody."""
    watch = hold_and_watch(live, "auto")
    _late(live, 2, lambda: live.upstox.fill("BUY", LOT))
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, True, [])
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_what_a_close_was_told_a_moment_ago_is_no_answer_for_a_stop(live):
    """He pressed Close on a flat position, bought, and set a stop, all within two seconds."""
    live.hold(0)
    live.switch("live", "auto")
    asked = {**WHERE, "action": "SELL", "quantity": LOT, "expected_mode": "live", "may_wait": True}
    assert live.post("/scalping/api/close_leg", **asked).get_json()["why"] == "no_position"
    live.upstox.fill("BUY", LOT)
    watch = Watch(live)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_a_new_position_and_its_stop_outlive_the_late_end_of_the_old_one(live):
    """The old one was closed by hand; while that is read he is in again, with a stop of its own."""
    watch = hold_and_watch(live, "auto")
    live.upstox.fill("SELL", LOT)
    real = scalp_stops.held_now

    def late(*args):
        book = real(*args)
        live.upstox.fill("BUY", LOT)
        watch.set_another(entry_price=104.0)
        return book

    with live.monkeypatch.context() as patch:
        patch.setattr(scalp_stops, "held_now", late)
        watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], LOT, True)
    assert watch.saved()[0]["entry_price"] == 104.0


def test_one_set_as_the_close_of_the_old_one_leaves_stays(live):
    watch = hold_and_watch(live, "auto")
    live.upstox.on = {"place": [watch.set_another]}
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, True)
    assert watch.monitor._states[watch.key]["initial_sl"] == 97.0


def test_one_a_sync_reads_as_the_old_one_is_let_go_of_is_read_again(world, monkeypatch):
    """What that sync read is older than the end of the old one, so it leaves the leg out."""
    from database import scalping_db

    world.switch(world.pipe)
    watch = Watch(world)
    old, asked, real = watch.saved()[0], [], scalping_db.get_active_sl_states
    monkeypatch.setattr(watch.monitor, "request_sync", lambda: asked.append(True))
    watch.set_another()

    def read(mode=None):
        rows = real(mode=mode)
        if not asked[1:]:
            watch.monitor._clear_state(watch.key, CONTRACT, "NFO", "NRML", world.pipe, only=old)
        return rows

    monkeypatch.setattr(scalping_db, "get_active_sl_states", read)
    watch.monitor.sync()
    assert asked == [True, True]  # by the save, and by the end of the old one
    watch.monitor.sync()  # as the worker does with what was asked meanwhile
    assert watch.monitor._states[watch.key]["initial_sl"] == 97.0


def test_every_read_of_a_live_close_is_cut_off(live):
    """His own Exit waits for the claim it is read under."""
    watch, limits, real = hold_and_watch(live, "auto"), [], live.upstox.get

    def get(url, headers=None, timeout=None, **more):
        limits.append(timeout)
        live.fresh()  # the close reads the positions again
        return real(url, headers, timeout, **more)

    live.monkeypatch.setattr(live.upstox, "get", get)
    watch.tick()
    assert live.net() == 0
    assert len(limits) >= 4 and all(each and each <= 4.0 for each in limits), limits


# -- the table of the stops ----------------------------------------------------------------------------------


def test_stops_that_cannot_be_read_stay_watched(world):
    from database import scalping_db, settings_db

    watch = hold_and_watch(world, "auto")
    with world.monkeypatch.context() as patch:
        patch.setattr(scalping_db, "db_session", _Locked())
        assert watch.monitor.sync() is False
        assert watch.key in watch.monitor._states
    with world.monkeypatch.context() as patch:
        patch.setattr(settings_db, "get_analyze_mode", _raises)  # whose stops, cannot be told
        assert watch.monitor.sync() is False
    assert watch.set()
    assert watch.monitor.sync() is True and watch.feed.on == {CONTRACT}


def _raises(*_args, **_kwargs):
    raise RuntimeError("database is locked")


def test_a_stop_that_cannot_be_taken_out_of_the_table_ends_with_the_next_price(world):
    """Its close went. Forgotten by the watch alone, it came back with the next sync."""
    from database import scalping_db

    watch = hold_and_watch(world, "auto")
    with world.monkeypatch.context() as patch:
        patch.setattr(scalping_db, "db_session", _Locked())
        watch.tick()
        assert (world.sent_now(), world.net()) == (SOLD, 0)
    assert watch.set()
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set()) == ([], 0, False)


def test_a_trail_is_not_written_on_a_stop_he_has_just_set_instead(world):
    world.switch(world.pipe)
    watch = Watch(world, "a trail")
    old = dict(watch.monitor._states[watch.key])
    watch.set_another(trailing_enabled=True)
    watch.monitor._states[watch.key] = old  # the watch has not heard of it yet
    watch.tick(110.0)
    assert watch.monitor._states[watch.key]["current_sl"] == 107.0
    assert watch.saved()[0]["current_sl"] == 97.0


def test_nor_when_he_sets_it_as_the_trail_is_written(world, monkeypatch):
    """Between the trail's read and its write his new stop got the level of the old one."""
    from database import scalping_db

    world.switch(world.pipe)
    watch, his, same = Watch(world, "a trail"), [], scalping_db.same_stop

    def saves() -> None:
        try:
            watch.set_another(trailing_enabled=True)
        finally:
            scalping_db.db_session.remove()

    def has_read(one, other):
        if not his:
            his.append(threading.Thread(target=saves))
            his[0].start()
            his[0].join(0.5)
        return same(one, other)

    monkeypatch.setattr(scalping_db, "same_stop", has_read)
    watch.tick(110.0)
    his[0].join(60)
    assert not his[0].is_alive()
    assert [each["current_sl"] for each in watch.saved()] == [97.0]


def test_a_price_does_not_wait_for_his_save(world):
    world.switch(world.pipe)
    watch = Watch(world, "a trail")
    [before] = watch.saved()
    with scalp_stops.ACTS.writing(watch.stop):
        began = time.monotonic()
        watch.tick(110.0)
        assert time.monotonic() - began < 0.9
    assert (watch.saved(), len(scalp_stops.ACTS._writes)) == ([before], 0)
    watch.monitor._last_persist.clear()
    watch.tick(111.0)
    assert [each["current_sl"] for each in watch.saved()] == [108.0]


def test_the_trail_of_a_stop_he_removed_does_not_bring_it_back(world):
    world.switch(world.pipe)
    watch = Watch(world, "a trail")
    watch.remove()
    watch.tick(110.0)  # it trails: the watch has not heard of it yet
    assert watch.monitor._states[watch.key]["current_sl"] == 107.0
    assert watch.saved() == []


def test_only_the_stop_it_is_about_is_taken_out(world):
    from database.scalping_db import SL_SET_FIELDS, delete_sl_state, same_stop

    watch = Watch(world, "a trail")
    [saved] = watch.saved()
    where = CONTRACT, "NFO", "NRML", world.pipe
    for name in SL_SET_FIELDS:
        other = {"side": "SELL", "trailing_enabled": False}.get(name, 7)
        assert delete_sl_state(*where, only={**saved, name: other}) is False
        assert not same_stop(saved, {**saved, name: other})
    moved = {**saved, "current_sl": 105.0, "highest_price": 108.0}  # its trail, not another stop
    assert same_stop(saved, moved)
    assert delete_sl_state(*where, only=moved) is True
    assert watch.saved() == []


def test_the_page_is_told_when_its_stops_cannot_be_read_or_removed(world):
    from blueprints import scalping
    from database import scalping_db

    world.monkeypatch.setattr(scalping, "_notify_risk_monitor", lambda: None)
    world.switch(world.pipe)
    watch = Watch(world)
    route = "/scalping/api/sl"
    with world.monkeypatch.context() as patch:
        patch.setattr(scalping_db, "db_session", _Locked())
        read, removed = world.client.get(route), world.client.delete(route, json=WHERE)
    said = [(each.status_code, each.get_json()["message"]) for each in (read, removed)]
    assert said == [(500, scalp_stops.NOT_READ), (500, scalp_stops.NOT_REMOVED)]
    assert len(watch.saved()) == 1
    assert world.client.delete(route, json=WHERE).get_json() == {
        "status": "success",
        "deleted": True,
    }


# -- a close that goes as several orders ------------------------------------------------------------------------


def _part_sold(quantity: int) -> tuple[str, int, str]:
    return "SELL", quantity, "MARKET"


@pytest.fixture
def split(live):
    """A stop on more than one order may carry: it goes as one of 1755 and one of 65."""
    return hold_and_watch(live, "auto", held=FREEZE + LOT)


def _never_arrived():
    raise LOST


def test_a_part_that_was_refused_is_closed_by_the_next_try(live, split):
    live.upstox.says = [None, refusal()]
    split.tick()
    assert (live.sent_now(), live.net()) == ([_part_sold(FREEZE), _part_sold(LOT)], LOT)
    assert split.set()
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


def test_the_first_part_refused_the_next_try_is_for_what_is_held_then(live, split):
    """Never for what was asked before: half of what is left went by hand meanwhile."""
    live.upstox.says = [refusal(), None]
    split.tick()
    assert (live.net(), split.set()) == (FREEZE, True)
    live.sent_now()
    live.upstox.fill("SELL", 10 * LOT)
    split.tick()
    left = FREEZE - 10 * LOT
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(left)], 0, False)


def test_closed_by_hand_after_a_part_of_it_nothing_more_goes(live, split):
    live.upstox.says = [None, refusal()]
    split.tick()
    live.sent_now()
    live.upstox.fill("SELL", LOT)
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], 0, False)


def test_the_part_that_is_out_still_works_and_nothing_goes_beside_it(live, split):
    live.upstox.says, live.upstox.fills = [None, refusal()], [0]
    split.tick()
    live.sent_now()
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], FREEZE + LOT, True)
    first = live.upstox.orders[-1]
    first.update(status="complete", filled_quantity=FREEZE, pending_quantity=0)
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


def test_a_part_whose_answer_was_lost_is_never_sent_again_while_it_may_have_gone(live, split):
    live.upstox.says = [None, LOST]
    split.tick()
    assert (live.sent_now(), live.net()) == ([_part_sold(FREEZE), _part_sold(LOT)], 0)
    live.upstox.orders[-1]["hidden"] = 4  # it filled, and two tries read an order book without it
    for _each in range(2):
        split.tick()
        assert (live.sent_now(), split.set()) == ([], True)
    split.tick()  # listed: nothing is held any more
    assert (live.sent_now(), live.net(), split.set()) == ([], 0, False)


def test_a_part_that_never_arrived_goes_once_that_can_be_told(live, split, monkeypatch):
    live.upstox.on = {"place": [None, _never_arrived]}
    split.tick()
    live.sent_now()
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], LOT, True)
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", 0.0)  # the time it may take is over
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


def test_a_lost_part_that_still_works_is_waited_for_after_that_time_too(live, split, monkeypatch):
    live.upstox.says, live.upstox.fills = [None, LOST], [FREEZE, 0]
    split.tick()
    live.sent_now()
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", 0.0)
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], LOT, True)
    live.upstox.orders[-1].update(status="complete", filled_quantity=LOT, pending_quantity=0)
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], 0, False)


def test_in_the_sandbox_what_was_refused_goes_with_the_next_try_too(monkeypatch):
    import services.sandbox_service as sandbox

    world = approvals_world.Analyze(monkeypatch)
    try:
        watch = hold_and_watch(world, "auto", held=FREEZE + LOT)
        real, answers = sandbox.sandbox_place_order, [None, (False, {"message": "No funds"}, 400)]

        def place(*args, **kwargs):
            return (answers.pop(0) if answers else None) or real(*args, **kwargs)

        monkeypatch.setattr(sandbox, "sandbox_place_order", place)
        watch.tick()
        assert (world.net(), watch.set()) == (LOT, True)
        world.sent_now()
        watch.tick()
        assert (world.sent_now(), world.net(), watch.set()) == ([_part_sold(LOT)], 0, False)
    finally:
        world.rest()


def test_after_a_restart_what_is_left_of_a_split_is_closed_once(live, split):
    live.upstox.says = [None, refusal()]
    split.tick()
    live.sent_now()
    _restarted(split)
    for _each in range(2):
        split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


def test_two_workers_close_what_is_left_of_a_split_once(live, split):
    live.upstox.says = [None, refusal()]
    split.tick()
    live.sent_now()
    live.fresh()
    state = dict(split.monitor._states[split.key])
    work = lambda: split.monitor._exit_and_after(split.key, dict(state), "sl", 100.0)  # noqa: E731
    assert together(work, work) == []
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


def test_switched_to_the_sandbox_between_two_tries_the_rest_waits_for_the_way_back(live, split):
    live.upstox.says = [None, refusal()]
    split.tick()
    live.sent_now()
    live.switch("analyze")
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([], LOT, True)
    live.switch("live")
    split.tick()
    assert (live.sent_now(), live.net(), split.set()) == ([_part_sold(LOT)], 0, False)


@pytest.mark.parametrize(
    ("answer", "done"),
    [
        ((True, {"status": "success", "orderid": "1"}, 200), True),
        ((True, {"status": "success"}, 200), False),  # it names none: it may have gone, or not
        ((True, {"status": "success", "orderid": ""}, 200), False),
        ((True, "a page of a gateway", 200), False),
        ((True, {"status": "success", "orderid": "1", "more_held": 65}, 200), False),
        ((True, {"status": "success", "mode": "semi_auto", "pending_order_id": 7}, 200), True),
        (surface_exits.held_answer("closed", 409, surface_exits.NO_POSITION), True),
        (surface_exits.held_answer("held short", 409, surface_exits.OTHER_WAY), False),
        (surface_exits.held_answer("busy", 409, surface_exits.BUSY), False),
        (surface_exits.held_answer("not read", 424, surface_exits.UNCONFIRMED), False),
        ((False, {"status": "error", "message": "No funds"}, 400), False),
        ((False, {"status": "error", "why": surface_exits.NO_POSITION}, 409), False),
    ],
)
def test_which_answer_ends_a_stop(answer, done):
    assert scalp_stops.lets_go(answer) is done


# -- a restart, and a feed that is not there yet ---------------------------------------------------------------


def _restarted(watch) -> None:
    """The app was started again: what it held in memory is gone."""
    watch.world.monkeypatch.setattr(exit_guard, "EXITS", exit_guard.ExitsInFlight())
    watch.monitor._states, watch.monitor._last_exit_attempt = {}, {}
    watch.monitor.sync()


def test_after_a_restart_a_stop_that_stayed_is_tried_again(world):
    watch = hold_and_watch(world, "auto")
    with world.monkeypatch.context() as patch:
        _unread(world, patch, "positions")
        watch.tick()
        _restarted(watch)
        watch.tick()
        assert (world.sent_now(), watch.set()) == ([], True)
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set()) == (SOLD, 0, False)


def test_after_a_restart_nothing_goes_beside_a_close_that_still_works(live):
    """Its answer was lost, and with the restart the note that it may have gone."""
    watch = hold_and_watch(live, "auto")
    live.upstox.says, live.upstox.fills = [LOST], [0]
    watch.tick()
    _restarted(watch)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    live.upstox.orders[-1].update(status="complete", filled_quantity=LOT, pending_quantity=0)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == ([], 0, False)


@pytest.fixture
def started(live):
    """The watch as the app starts it, with a sync worker of its own, over one saved stop, and a feed
    that is not there for the first ``feed.misses`` times it is asked for."""
    from services import scalping_risk_monitor_service as service

    watch = Watch(live)
    monitor, feed = watch.monitor, watch.feed
    feed.misses, feed.asked = 0, threading.Event()

    def client(_key):
        feed.misses -= 1
        feed.asked.set()
        if feed.misses >= 0:
            raise ConnectionError("Failed to connect to WebSocket server")
        return feed

    patch = live.monkeypatch.setattr
    patch("services.websocket_client.get_websocket_client", client)
    patch(service, "SYNC_AGAIN_SEC", 0.01)
    patch(monitor, "_ws", None)
    patch(monitor, "_states", {})
    patch(monitor, "_resolve_api_key", lambda: KEY)
    patch(
        monitor, "request_sync", types.MethodType(service.ScalpingRiskMonitor.request_sync, monitor)
    )
    yield watch
    monitor.stop()
    _ended(monitor)


def _ended(monitor) -> None:
    worker = monitor._sync_thread
    if worker is not None:
        worker.join(60)
        assert not worker.is_alive()


def test_after_a_restart_it_asks_until_the_feed_is_there(started):
    started.feed.misses = 4
    started.monitor.start()
    _ended(started.monitor)
    assert (started.feed.on, started.feed.misses) == ({CONTRACT}, -1)
    assert started.set()


def test_a_symbol_the_feed_did_not_take_is_asked_for_again(started):
    """The real client never raises (services/websocket_client.py): an answer that did not come in
    time, and a client that is between two connects, are answers that say "error"."""
    started.feed.says = [
        {
            "status": "error",
            "message": "Timed out waiting for proxy subscribe response",
            "mode": "LTP",
        },
        {"status": "error", "message": "Not connected or authenticated"},
    ]
    started.monitor.start()
    _ended(started.monitor)
    assert (started.feed.on, started.feed.says) == ({CONTRACT}, [])


def _taken_at(started, monkeypatch, call: int, before=lambda: None) -> list[int]:
    """The feed refuses the contract until the ``call``-th time it is asked; ``before`` runs then."""
    started.feed.refuses, calls, real = {CONTRACT}, [], started.feed.subscribe

    def subscribe(symbols, mode="LTP"):
        calls.append(1)
        if len(calls) == call:
            before()
            started.feed.refuses = set()
        return real(symbols, mode)

    monkeypatch.setattr(started.feed, "subscribe", subscribe)
    return calls


def test_a_symbol_the_feed_refuses_is_asked_for_until_it_is_taken(started, monkeypatch):
    calls = _taken_at(started, monkeypatch, 4)
    started.monitor.start()
    _ended(started.monitor)
    assert (len(calls), started.feed.on, started.monitor._subscribed) == (
        4, {CONTRACT}, {f"NFO:{CONTRACT}"},
    )  # fmt: skip


def test_after_a_reconnect_what_the_feed_did_not_take_is_asked_for_until_it_is(
    started, monkeypatch
):
    """The connection came back and the feed refused the contract just then. The worker had long
    ended: nobody asked again, he was told nothing, and the stop was shown as set."""
    from services import scalping_risk_monitor_service as service

    monitor, feed = started.monitor, started.feed
    monitor.start()
    _ended(monitor)
    assert (feed.on, started.told) == ({CONTRACT}, [])
    feed.on.clear()  # the connection is gone, and what it carried
    calls = _taken_at(started, monkeypatch, 4)
    monkeypatch.setattr(service, "UNWATCHED_TOLD_AFTER_SEC", 0.0)
    monkeypatch.setattr("database.market_calendar_db.is_market_open", lambda exchange=None: True)
    monitor._on_auth({"status": "success"})
    _ended(monitor)
    assert (len(calls), feed.on, monitor._subscribed) == (4, {CONTRACT}, {f"NFO:{CONTRACT}"})
    assert len(started.told) == 1 and "nothing watches it" in started.told[0]


def test_a_stop_set_as_the_old_one_is_let_go_of_is_asked_for_until_it_is_watched(
    started, monkeypatch
):
    """It was saved while the old one's contract was being let go of at the feed, which then refused
    to take it again."""
    monitor, feed = started.monitor, started.feed
    monitor.start()
    _ended(monitor)
    [old] = [dict(state) for state in monitor._states.values()]
    let_go = feed.unsubscribe

    def unsubscribe(symbols, mode="LTP"):
        started.set_another()  # its own sync finds the contract still subscribed
        _ended(monitor)
        let_go(symbols, mode)

    monkeypatch.setattr(feed, "unsubscribe", unsubscribe)
    calls = _taken_at(started, monkeypatch, 3)
    monitor._clear_state(started.key, CONTRACT, "NFO", "NRML", "live", only=old)
    _ended(monitor)
    assert (len(calls), feed.on, started.set()) == (3, {CONTRACT}, True)


def test_the_real_client_s_error_is_no_subscription(started, monkeypatch):
    """With the client itself: marked as subscribed, the symbol was never asked for again, and its
    stop was watched by nobody (v0.29.0 review, 2)."""
    from services.websocket_client import WebSocketClient

    class Between(WebSocketClient):
        alive = True  # between two connects: nothing reaches the proxy

    client = Between(KEY)
    monkeypatch.setattr(started.monitor, "_ws", client)
    assert started.monitor.sync() is False
    assert (started.monitor._subscribed, client.active_subscriptions) == (set(), {})


def test_its_own_next_try_asks_the_feed_and_does_not_read_the_table_again(started, monkeypatch):
    """A trail that has moved since it was last written stays where it is."""
    from database import scalping_db

    reads, real = [], scalping_db.get_active_sl_states
    monkeypatch.setattr(
        scalping_db, "get_active_sl_states", lambda mode=None: reads.append(mode) or real(mode=mode)
    )
    monitor = started.monitor

    def trailed() -> None:
        monitor._states[started.key]["current_sl"] = 123.0

    calls = _taken_at(started, monkeypatch, 3, trailed)
    monitor.start()
    _ended(monitor)
    assert (len(calls), len(reads), started.feed.on) == (3, 1, {CONTRACT})
    assert monitor._states[started.key]["current_sl"] == 123.0


@pytest.mark.parametrize("market", ["open", "closed"])
def test_a_stop_nothing_watches_is_told_once_while_its_market_is_open(started, monkeypatch, market):
    from services import scalping_risk_monitor_service as service

    monkeypatch.setattr(service, "UNWATCHED_TOLD_AFTER_SEC", 0.0)
    monkeypatch.setattr(
        "database.market_calendar_db.is_market_open", lambda exchange=None: market == "open"
    )
    calls = _taken_at(started, monkeypatch, 5)
    started.monitor.start()
    _ended(started.monitor)
    assert (len(calls), started.feed.on) == (5, {CONTRACT})
    said = (
        f"Your stop on {NAME} as NRML is set, but the app gets no prices for it just now: the price "
        "feed is not connected, or has not taken this contract. Until it does, nothing watches it "
        "and it closes nothing. The app keeps asking. Look after the position yourself, or use "
        "Exit in Positions to be out."
    )
    assert started.told == ([said] if market == "open" else [])
    assert [event[1]["says"] for event in started.events if "says" in event[1]] == started.told


def test_one_on_a_contract_that_has_expired_is_neither_watched_nor_told_of(started, monkeypatch):
    """Its row stays when the position was closed another way, and the feed takes the contract no more:
    asked for every minute for ever, and he was told to look after a position that is gone."""
    from database.scalping_db import delete_sl_state, upsert_sl_state
    from services import scalping_risk_monitor_service as service

    yesterday = datetime.now(exit_guard.IST) - timedelta(days=1)
    gone = f"NIFTY{yesterday.strftime('%d%b%y').upper()}25900CE"
    assert upsert_sl_state({**started.stop, "symbol": gone})
    monkeypatch.setattr(service, "UNWATCHED_TOLD_AFTER_SEC", 0.0)
    monkeypatch.setattr("database.market_calendar_db.is_market_open", lambda exchange=None: True)
    asked, real = [], started.feed.subscribe

    def subscribe(symbols, mode="LTP"):
        asked.append(sorted(each["symbol"] for each in symbols))
        started.feed.refuses = {gone} if len(asked) < 4 else set()
        return real(symbols, mode)

    monkeypatch.setattr(started.feed, "subscribe", subscribe)
    try:
        started.monitor.start()
        _ended(started.monitor)
    finally:
        delete_sl_state(gone, "NFO", "NRML", mode="live")
    assert (asked, started.feed.on, started.told) == ([[CONTRACT]], {CONTRACT}, [])


@pytest.mark.parametrize(
    ("symbol", "over"),
    [
        ("NIFTY24DEC2625900CE", True),
        ("NIFTY25DEC2625900CE", False),  # it trades until the end of its last day
        ("VEDL24DEC26292.5PE", True),
        ("BANKNIFTY29JAN27FUT", False),
        ("BANKNIFTY24NOV26FUT", True),
        ("SBIN", False),
        ("NIFTY31FEB2625900CE", False),  # no such day
    ],
)
def test_when_a_contract_has_expired(symbol, over):
    assert scalp_stops.expired({"symbol": symbol}, date(2026, 12, 25)) is over


def test_stops_that_cannot_be_read_are_told_once_too(started, monkeypatch):
    from services import scalping_risk_monitor_service as service
    from sudarshan.books import stop_told

    monkeypatch.setattr(service, "UNWATCHED_TOLD_AFTER_SEC", 0.0)
    monkeypatch.setattr("database.market_calendar_db.is_market_open", lambda exchange=None: True)
    real, reads = started.monitor._mode, []

    def mode():
        reads.append(1)
        return None if len(reads) < 4 else real()  # the mode cannot be read, three times

    monkeypatch.setattr(started.monitor, "_mode", mode)
    started.monitor.start()
    _ended(started.monitor)
    assert (started.told, started.feed.on) == ([stop_told._STOPS_UNREAD], {CONTRACT})


@pytest.mark.parametrize("then", ["a stop is saved", "the app stops"])
def test_while_it_waits_it_hears_what_happens(started, monkeypatch, then):
    from services import scalping_risk_monitor_service as service

    monkeypatch.setattr(service, "SYNC_AGAIN_SEC", 3600.0)
    monkeypatch.setattr(service, "SYNC_AGAIN_AT_MOST_SEC", 3600.0)
    started.feed.misses = 1
    started.monitor.start()
    assert started.feed.asked.wait(60)
    worker = started.monitor._sync_thread
    started.monitor.request_sync() if then == "a stop is saved" else started.monitor.stop()
    worker.join(60)
    assert not worker.is_alive()
    assert started.feed.on == ({CONTRACT} if then == "a stop is saved" else set())


def test_a_watch_that_does_not_run_asks_once(started):
    started.feed.misses = 1
    started.monitor.request_sync()
    _ended(started.monitor)
    assert (started.feed.misses, started.feed.on) == (0, set())


# -- two workers, and the other mode --------------------------------------------------------------------------------


@pytest.mark.parametrize("round_", range(4))
def test_two_workers_on_one_stop_send_one_close(live, round_):
    watch = hold_and_watch(live, "auto")
    state = dict(watch.monitor._states[watch.key])
    live.fresh()
    work = lambda: watch.monitor._exit_and_after(watch.key, dict(state), "sl", 100.0)  # noqa: E731
    assert together(work, work) == []
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_a_worker_whose_stop_went_meanwhile_sends_nothing(world):
    """The second of two: the first one's close went out and the sandbox shows it at once, or the
    positions still show the old quantity in Live."""
    watch = hold_and_watch(world, "auto")
    state = dict(watch.monitor._states[watch.key])
    held = surface_exits.Book(held=LOT)
    world.monkeypatch.setattr(scalp_stops, "held_now", lambda *_args: held)
    world.monkeypatch.setattr(surface_exits, "upstox_book", lambda *_args: held)
    watch.tick()
    assert world.sent_now() == SOLD
    world.monkeypatch.setattr(exit_guard, "EXITS", exit_guard.ExitsInFlight())
    watch.monitor._exit_and_after(watch.key, state, "sl", 100.0)
    assert (world.sent_now(), world.net(), watch.set()) == ([], 0, False)


@pytest.mark.parametrize("way", ["the app's switch", "the Telegram button"])
def test_switched_to_the_other_mode_and_back_it_is_watched_again(world, way):
    from services import analyzer_service, telegram_bot_service

    watch = hold_and_watch(world, "auto")
    watch.monitor.sync()
    world.monkeypatch.setattr(analyzer_service, "_reconcile_sandbox", lambda *_a, **_k: None)
    switch = (
        analyzer_service.apply_analyze_mode
        if way == "the app's switch"
        else telegram_bot_service._write_analyze_mode_only
    )
    switch(OTHER[world.pipe] == "analyze")
    assert (watch.monitor._states, watch.feed.on) == ({}, set())
    watch.tick()
    assert (world.sent_now(), world.net()) == ([], LOT)
    switch(world.pipe == "analyze")
    assert watch.set() and watch.feed.on == {CONTRACT}
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set()) == (SOLD, 0, False)


def test_a_switch_where_no_watch_runs_starts_none(monkeypatch):
    import sys

    monkeypatch.delitem(sys.modules, "services.scalping_risk_monitor_service", raising=False)
    scalp_stops.mode_switched()
    assert "services.scalping_risk_monitor_service" not in sys.modules


def test_each_stop_is_read_in_the_book_of_its_own_mode(world, monkeypatch):
    """Whatever mode the app is in as it is read."""
    asked = []
    book = surface_exits.Book(held=0)
    monkeypatch.setattr(compared, "sandbox_book", lambda *_args: asked.append("analyze") or book)
    monkeypatch.setattr(surface_exits, "upstox_book", lambda *_args: asked.append("live") or book)
    for pipe in ("live", "analyze"):
        world.switch(pipe)
        scalp_stops.held_now({**WHERE, "side": "BUY", "mode": world.pipe}, KEY, lambda: None)
    assert asked == [world.pipe] * 2
