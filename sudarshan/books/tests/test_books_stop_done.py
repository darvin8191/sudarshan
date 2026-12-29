"""In Live the close of a scalping stop is looked after once Upstox has taken it (M6.9, E23, v0.30.0:
`stop_done.py`).

Upstox answers an order with its number and can reject it a moment later: the stop was gone by then, and
the position open with nothing looking after it. Through the server's own watch, over a fake Upstox account
whose orders end as each test says (`approvals_world.py`, `stop_watch.py`).
"""

from __future__ import annotations

import re
import threading
import time
import types
from types import SimpleNamespace

import approvals_world
import pytest
from approvals_world import CONTRACT, LOT, NAME, WORLDS
from sqlalchemy import insert
from sqlalchemy.exc import OperationalError
from stop_watch import KINDS, Watch, hold_and_watch, waiting

from database import scalping_db
from sudarshan.books import (
    exit_guard,
    order_flags,
    scalp_stops,
    stop_done,
    stop_told,
    surface_exits,
)

SOLD = [("SELL", LOT, "MARKET")]
FREEZE = 1755  # NIFTY's freeze quantity in whole lots, as `route_world` gives it
NOW = r"\(\d\d:\d\d:\d\d\)"
LEAD = rf"Your stop on {NAME} as NRML was hit at 100\.00 {NOW}"
TOOK = rf"{LEAD}\. Upstox took its close, sell {LOT}, but it"
OPEN = r"The position is still open\."
AGAIN = r"The stop is set again and tries again\."
EXIT = r"To be out now, use Exit in Positions\."
UNSET = (
    r"No stop or target looks after it now{}\. Set one in the scalping terminal, or use Exit in "
    r"Positions to be out\."
)
WITH_IT = UNSET.format(": this one ended with that order")
FILLED = rf"The close of your stop on {NAME} as NRML has filled after all: sell {LOT} {NOW}\."
OUT_OF_RANGE = "RMS: Order price is out of the day's range"


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    monkeypatch.delenv(order_flags.SCALP_STOP_AT_ONCE, raising=False)
    yield made
    assert len(exit_guard.EXITS) == 0
    made.rest()


def _ends(live, status: str, said: str = "", filled: int = 0, order: int = -1) -> None:
    """What becomes of an order that Upstox has taken."""
    live.upstox.orders[order].update(
        status=status, status_message=said, filled_quantity=filled, pending_quantity=0
    )


def _taken_then(live, *what, fills: int = 0, kind: str = "a stop") -> Watch:
    """A stop on one lot whose close is taken by Upstox, and before each look what ``what`` does."""
    watch = hold_and_watch(live, "auto", kind)
    live.upstox.fills = [fills]
    watch.looks.between = list(what)
    return watch


def _hit(watch) -> None:
    """The price that hits it, with the looks a new close has."""
    watch.looks.left = 3
    watch.tick()


def _nothing() -> None: ...


# -- filled ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_filled_the_stop_is_done_and_nothing_is_said(live, kind):
    watch = hold_and_watch(live, "auto", kind)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, 0, False, [])
    assert watch.looks.waited == [pytest.approx(1.0, abs=0.5)]
    # what the watch read, what the close was sized by, and the one look
    assert live.upstox.reads == ["positions", "orders", "orders", "orders"]


def test_the_stop_is_let_go_of_with_upstox_s_answer(live):
    seen = []
    watch = _taken_then(
        live,
        lambda: seen.append(watch.set()),
        lambda: seen.append(watch.set()) or _ends(live, "complete", filled=LOT),
    )
    _hit(watch)
    assert (seen, watch.set(), live.net(), watch.told) == ([False, False], False, 0, [])


def test_what_he_opens_meanwhile_is_left_alone(live):
    watch = hold_and_watch(live, "auto")
    watch.looks.between = [lambda: live.upstox.fill("BUY", LOT)]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, False, [])


@pytest.mark.parametrize("more", [{}, {"initial_sl": 101.0, "current_sl": 101.0}])
def test_one_he_sets_meanwhile_is_his_new_position_s_and_stays(live, more):
    """The second is the very same stop as the one that was hit."""
    watch = hold_and_watch(live, "auto")
    watch.looks.between = [lambda: (live.upstox.fill("BUY", LOT), watch.set_another(**more))]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, True, [])
    assert watch.monitor._states[watch.key]["initial_sl"] == more.get("initial_sl", 97.0)


# -- taken, and rejected after that -------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_rejected_after_it_was_taken_the_stop_is_set_again_as_it_was(live, kind):
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE), kind=kind)
    [before] = watch.saved()
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    assert watch.saved() == [before]  # where a trail stood, too
    assert f"The {KINDS[kind][1]} is set again and tries again." in watch.told[0]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_rejected_he_is_told_at_once_and_once_more_when_it_has_filled(live):
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE))
    _hit(watch)
    [told] = watch.told
    said = rf"{TOOK} was then rejected: {re.escape(OUT_OF_RANGE)}\. {OPEN} {AGAIN} {EXIT}"
    assert re.fullmatch(said, told), told
    [(_event, more)] = watch.events
    assert (more["says"], more["tone"], more["cleared"]) == (told, "error", False)
    _hit(watch)
    assert re.fullmatch(FILLED, watch.told[1]) and len(watch.told) == 2


def test_rejected_without_a_word_is_said_as_that(live):
    watch = _taken_then(live, lambda: _ends(live, "rejected"))
    _hit(watch)
    assert "but it was then rejected, and no reason was given. The position" in watch.told[0]


def test_the_terminal_hears_of_each_time_it_is_set_again(live, monkeypatch):
    """He is told once a hit; the page reads its stops again on every word of a stop."""
    watch = hold_and_watch(live, "auto")
    heard = []
    monkeypatch.setattr(
        watch.monitor,
        "_emit_update",
        lambda _key, state, cleared=False, **_more: heard.append((cleared, watch.set())),
    )
    for _each in range(2):
        live.upstox.fills = [0]
        watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
        _hit(watch)
    assert heard == 2 * [(True, False), (False, True)] and len(watch.told) == 1


def test_rejected_every_time_he_is_told_once_and_the_tries_get_further_apart(live, monkeypatch):
    watch = hold_and_watch(live, "auto")
    why = []
    tried = scalp_stops.PACE.tried
    monkeypatch.setattr(
        scalp_stops.PACE, "tried", lambda *args: (why.append(args[1]), tried(*args))
    )
    for each in range(4):
        live.upstox.fills = [0]
        said = f"RMS: margin short by {each + 1},{each}00.50"
        watch.looks.between = [lambda said=said: _ends(live, "rejected", said)]
        _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (4 * SOLD, LOT, True)
    assert len(watch.told) == 1
    assert len(why) == 4 and len(set(why)) == 1 and "rejected" in why[0]  # so ``Pace`` slows down


def test_its_next_try_is_as_far_from_the_last_as_any(live, dispatched, monkeypatch):
    from services import scalping_risk_monitor_service as service

    watch = dispatched.watch
    live.upstox.fills = [0]
    watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
    watch.looks.left = 3
    watch.tick()
    dispatched.joined()
    assert (live.sent_now(), watch.set()) == (SOLD, True)
    monkeypatch.setattr(service, "EXIT_RETRY_COOLDOWN_SEC", 3.0)
    watch.tick()
    dispatched.joined()
    assert live.sent_now() == []
    watch.monitor._last_exit_attempt[watch.key] -= 3.0
    watch.looks.left = 3
    watch.tick()
    dispatched.joined()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


@pytest.mark.parametrize("which", [0, 1])
def test_above_the_freeze_quantity_one_of_its_orders_is_rejected_after_it_was_taken(live, which):
    watch = hold_and_watch(live, "auto", held=FREEZE + LOT)
    size = [FREEZE, LOT][which]
    live.upstox.fills = [FREEZE, LOT]
    live.upstox.fills[which] = 0
    watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE, order=which - 2)]
    _hit(watch)
    assert (live.net(), watch.set(), len(live.sent_now())) == (size, True, 2)
    assert f"part of it was then rejected: {OUT_OF_RANGE}. {size} are still open." in watch.told[0]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == ([("SELL", size, "MARKET")], 0, False)


def test_rejected_and_closed_by_hand_meanwhile_nothing_more_goes_and_nothing_is_said(live):
    watch = _taken_then(
        live, lambda: (_ends(live, "rejected", OUT_OF_RANGE), live.upstox.fill("SELL", LOT))
    )
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, 0, False, [])


def test_rejected_and_turned_meanwhile_the_stop_is_not_set_again_and_he_is_told(live):
    watch = _taken_then(
        live, lambda: (_ends(live, "rejected", OUT_OF_RANGE), live.upstox.fill("SELL", 2 * LOT))
    )
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, -LOT, False)
    assert (
        f"it was set for a long position and you are short {LOT} as NRML now. Its close was not filled, "
        "and this stop is done" in watch.told[0]
    )


def test_rejected_and_held_in_another_product_by_now(live):
    def converted() -> None:
        _ends(live, "rejected", OUT_OF_RANGE)
        live.fresh()
        for row in (*live.upstox.rows, live.upstox.orders[0]):
            row["product"] = approvals_world.LETTER["MIS"]

    watch = _taken_then(live, converted)
    _hit(watch)
    assert (live.sent_now(), watch.set()) == (SOLD, False)
    assert (
        f"nothing is held as NRML any more: you hold {LOT} as MIS. Its close was not filled, and this "
        "stop is done" in watch.told[0]
    )


def test_rejected_and_what_is_held_cannot_be_read_the_stop_is_set_again(live):
    def ends() -> None:
        _ends(live, "rejected", OUT_OF_RANGE)
        live.fresh()  # the positions are kept for a second
        live.upstox.down = {"positions"}

    watch = _taken_then(live, ends)
    _hit(watch)
    assert (live.sent_now(), watch.set()) == (SOLD, True)
    assert (
        "How much you still hold is not known. The position may still be open. The stop is set again and "
        f"tries again. {exit_guard.CLOSE_BY_HAND}" in watch.told[0]
    )
    live.upstox.down = set()
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_rejected_and_another_is_set_there_by_now_his_stays(live):
    watch = _taken_then(live, lambda: (watch.set_another(), _ends(live, "rejected", OUT_OF_RANGE)))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    assert watch.monitor._states[watch.key]["initial_sl"] == 97.0
    assert watch.key not in watch.monitor._last_exit_attempt  # and it may act at once
    said = rf"What you have set there since then looks after it\. {EXIT}"
    assert re.search(f"{OPEN} {said}$", watch.told[0]), watch.told
    assert watch.events[0][1]["cleared"] is True


def test_rejected_and_it_cannot_be_saved_he_is_told_that_nothing_is_set(live, monkeypatch):
    def locked(*_args, **_kwargs):
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    def ends() -> None:
        _ends(live, "rejected", OUT_OF_RANGE)
        monkeypatch.setattr(scalping_db.db_session, "commit", locked)

    watch = _taken_then(live, ends)
    with monkeypatch.context():
        _hit(watch)
    monkeypatch.undo()
    [told] = watch.told
    assert re.search(f"{OPEN} {UNSET.format('')}$", told), told


# -- rejected, and he has gone on himself meanwhile -----------------------------------------------------------------


def _removes(live) -> dict:
    """The terminal's Clear, by its own route."""
    leg = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML"}
    answer = live.client.delete("/scalping/api/sl", json=leg).get_json()
    assert answer["status"] == "success"
    return answer


def _saves(live, **more) -> dict:
    """The terminal's Save, by its own route."""
    leg = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "side": "BUY", "quantity": LOT,
           "entry_price": 99.0, "initial_sl": 95.0, "current_sl": 95.0, "target": 0, **more}  # fmt: skip
    return live.client.post("/scalping/api/sl", json=leg).get_json()


@pytest.mark.parametrize("when", ["not answered yet", "taken"])
def test_a_stop_he_has_removed_meanwhile_stays_removed(live, when):
    """Told that Upstox does not answer he removes it; or his page still shows it when it has gone."""
    watch = hold_and_watch(live, "auto")
    live.upstox.fills, answers = [0], []
    ends = lambda: _ends(live, "rejected", OUT_OF_RANGE)  # noqa: E731
    watch.looks.between = [ends]
    if when == "not answered yet":
        live.upstox.on = {"place": [lambda: answers.append(_removes(live)["deleted"])]}
    else:
        watch.looks.between = [lambda: (answers.append(_removes(live)["deleted"]), ends())]
    _hit(watch)
    assert answers == [when != "taken"]
    [told] = watch.told
    assert re.search(f"{OPEN} {UNSET.format('')}$", told), told
    assert watch.key not in watch.monitor._last_exit_attempt
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)


@pytest.mark.parametrize("when", ["not answered yet", "taken"])
def test_the_very_same_stop_saved_again_meanwhile_is_the_one_he_wants(live, when):
    """He presses Save on it unchanged. Saved before the watch lets go of it, it goes with it and comes back
    with it; after that it is a stop of its own."""
    watch = hold_and_watch(live, "auto", target=0.0, trailing_step=0.0)
    [before] = watch.saved()
    live.upstox.fills, answers = [0], []
    ends = lambda: _ends(live, "rejected", OUT_OF_RANGE)  # noqa: E731
    saves = lambda: answers.append(_saves(live, **SAME)["status"])  # noqa: E731
    watch.looks.between = [ends]
    if when == "not answered yet":
        live.upstox.on = {"place": [saves]}
    else:
        watch.looks.between = [lambda: (saves(), ends())]
    _hit(watch)
    assert (answers, watch.saved()) == (["success"], [before])
    looks_after_it = {
        "taken": "What you have set there since then looks after it.",
        "not answered yet": "The stop is set again and tries again.",
    }
    assert looks_after_it[when] in watch.told[0]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (2 * SOLD, 0, False)


#: The stop of these tests as the page saves it.
SAME = {"entry_price": 98.0, "initial_sl": 101.0, "current_sl": 101.0, "trailing_step": 0}


def test_the_page_s_routes_note_what_he_did(live):
    watch = hold_and_watch(live, "auto", target=0.0, trailing_step=0.0)
    before = scalp_stops.ACTS.last(watch.stop)
    _saves(live)
    [saved] = watch.saved()
    act = scalp_stops.ACTS.last(watch.stop)
    assert act.stop == scalp_stops.identity(saved) and act != before
    assert _saves(live, quantity="many")["status"] == "error"
    assert scalp_stops.ACTS.last(watch.stop) == act  # nothing was saved
    _removes(live)
    assert scalp_stops.ACTS.last(watch.stop) == scalp_stops.Act(act.number + 1, None)


@pytest.mark.parametrize(
    ("act", "left"),
    [
        (lambda live: _removes(live), []),
        (lambda live: _saves(live), [95.0]),
        (lambda live: _saves(live, **SAME), [101.0]),
    ],
    ids=["removes it", "saves another", "saves the very same"],
)
def test_what_he_does_as_the_old_stop_is_set_again_comes_after_it_and_stands(
    live, monkeypatch, act, left
):
    """At the very moment the watch looks what he did last and writes."""
    watch = hold_and_watch(live, "auto", target=0.0, trailing_step=0.0)
    live.upstox.fills = [0]
    watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
    again, his, waits_for_the_watch = scalping_db.set_sl_state_again, [], []

    def on_a_thread_of_its_own() -> None:
        try:
            act(live)
        finally:
            scalping_db.db_session.remove()

    def at_that_moment(state):
        his.append(threading.Thread(target=on_a_thread_of_its_own))
        his[0].start()
        his[0].join(0.5)
        waits_for_the_watch.append(his[0].is_alive())
        return again(state)

    monkeypatch.setattr(scalping_db, "set_sl_state_again", at_that_moment)
    _hit(watch)
    his[0].join(60)
    assert (his[0].is_alive(), waits_for_the_watch) == (False, [True])
    assert [each["initial_sl"] for each in watch.saved()] == left
    watch.monitor.sync()  # what the page's route asks for
    assert watch.set() == bool(left)


def test_a_stop_saved_as_the_old_one_is_let_go_of_is_saved_and_watched(live, monkeypatch):
    """The very same one, by the page's route, between the table and what is watched."""
    watch = hold_and_watch(live, "auto", target=0.0, trailing_step=0.0)
    monitor, [old], his = watch.monitor, watch.saved(), []
    remove, session = scalping_db.delete_sl_state, monitor._remove_session

    def saves_and_it_is_taken_up() -> None:
        try:
            _saves(live, **SAME)
            monitor.sync()
        finally:
            scalping_db.db_session.remove()

    def removed(*args, **kwargs):
        his.append(threading.Thread(target=saves_and_it_is_taken_up))
        return remove(*args, **kwargs)

    def between(name: str) -> None:
        session(name)
        if his and his[0].ident is None:
            his[0].start()
            his[0].join(0.5)

    with monkeypatch.context() as patch:
        patch.setattr(scalping_db, "delete_sl_state", removed)
        patch.setattr(monitor, "_remove_session", between)
        monitor._clear_state(watch.key, CONTRACT, "NFO", "NRML", "live", only=old)
        his[0].join(60)
    assert not his[0].is_alive()
    assert [each["initial_sl"] for each in watch.saved()] == [101.0] and watch.set()
    assert watch.key in monitor._states


def test_he_is_told_each_time_that_nothing_looks_after_it(live):
    """Told to set one, he sets the same stop again, and its close is cancelled too."""
    watch = hold_and_watch(live, "auto")
    for each in (1, 2):
        live.upstox.fills = [0]
        watch.looks.between = [lambda: _ends(live, "cancelled")]
        _hit(watch)
        assert (watch.set(), len(watch.told)) == (False, each)
        watch.set_another(initial_sl=101.0, current_sl=101.0, target=watch.stop.get("target"))
    assert watch.told[0] == watch.told[1]


@pytest.mark.parametrize("seen_first", [0, 1], ids=["the older one", "the later one"])
def test_two_closes_rejected_at_once_the_later_stop_is_the_one_set_again(
    live, dispatched, seen_first
):
    """The order list does not answer. He sets a tighter stop, that is hit too, and both closes were
    rejected."""
    *workers, goes_on = _two_closes(live, dispatched, ("rejected", "rejected"), 104.0)
    goes_on[seen_first].set()
    workers[seen_first].join(60)
    goes_on[1 - seen_first].set()
    dispatched.joined()
    assert (live.sent_now(), live.net()) == (2 * SOLD, LOT)
    assert [each["initial_sl"] for each in dispatched.watch.saved()] == [104.0]


def _two_closes(live, dispatched, ends: tuple[str, str], then: float) -> tuple:
    """A stop is hit, and the one he sets at ``then`` before the app has looked at the first one's close.
    The two workers, each before its first look, their closes ended as ``ends``; and what lets each go on."""
    watch = dispatched.watch
    live.upstox.fills = [0, 0]
    reached, goes_on = [threading.Event() for _ in "ab"], [threading.Event() for _ in "ab"]

    def waits(at: int) -> None:
        reached[at].set()
        assert goes_on[at].wait(60)

    watch.looks.between, watch.looks.left = [lambda: waits(0), lambda: waits(1)], 8
    before, workers = set(threading.enumerate()), []
    for at, price in enumerate((100.0, then - 1.0)):
        watch.tick(price)
        assert reached[at].wait(60)
        _ends(live, ends[at], OUT_OF_RANGE)
        workers += set(threading.enumerate()) - before - set(workers)
        if not at:
            watch.set_another(initial_sl=then, current_sl=then, target=watch.stop.get("target"))
    return *workers, goes_on


def test_of_two_closes_of_the_same_stop_the_later_one_says_what_becomes_of_it(live, dispatched):
    """The first was rejected. Its order's own message told him, he set the very same stop, and it was hit
    too. He cancels that order, to be out another way, and nothing goes beside his."""
    older, later, goes_on = _two_closes(live, dispatched, ("rejected", "cancelled"), 101.0)
    goes_on[1].set()
    later.join(60)
    goes_on[0].set()
    dispatched.joined()
    watch = dispatched.watch
    assert (live.sent_now(), live.net(), watch.saved()) == (2 * SOLD, LOT, [])
    [told] = watch.told
    assert re.fullmatch(rf"{TOOK} was then cancelled\. {OPEN} {WITH_IT}", told), told


@pytest.mark.parametrize("seen", ["late", "never"])
def test_a_rejection_seen_late_leaves_his_next_position_alone(live, monkeypatch, seen):
    """The order's own message has said that it was rejected. Before the app sees it he is out in the
    Upstox app and in again, with no stop."""
    watch = hold_and_watch(live, "auto")
    live.upstox.fills = [0]

    def rejected() -> None:
        _ends(live, "rejected", OUT_OF_RANGE)
        live.upstox.down = {"orders"}

    def out_and_in_again() -> None:
        live.upstox.fill("SELL", LOT)
        live.upstox.fill("BUY", LOT)
        live.fresh()
        live.upstox.down = set()
        if seen == "never":
            live.upstox.orders = [row for row in live.upstox.orders if row["status"] != "rejected"]
            monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)

    watch.looks.between, watch.looks.left = [rejected, _nothing, out_and_in_again], 4
    watch.tick()
    assert re.search(f"{OPEN} {UNSET.format('')}$", watch.told[0]), watch.told
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)


def test_in_again_as_it_is_looked_at_his_new_position_is_left_alone(live):
    """Between the look that sees it rejected and the read of what is held."""
    watch = hold_and_watch(live, "auto")
    live.upstox.fills = [0]

    def out_and_in_again() -> None:
        live.upstox.fill("SELL", LOT)
        live.upstox.fill("BUY", LOT)

    watch.looks.between = [
        lambda: (_ends(live, "rejected", OUT_OF_RANGE), live.fresh()),
    ]
    # the watch's own look, the close's, the one that sees it rejected
    live.upstox.on = {"orders": [None, None, None, out_and_in_again]}
    _hit(watch)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)


def test_rejected_and_he_has_sold_a_part_himself_the_stop_looks_after_the_rest(live):
    watch = hold_and_watch(live, "auto", held=2 * LOT)
    live.upstox.fills = [0]
    watch.looks.between = [
        lambda: (_ends(live, "rejected", OUT_OF_RANGE), live.upstox.fill("SELL", LOT))
    ]
    _hit(watch)
    assert f"{LOT} are still open. The stop is set again" in watch.told[0]
    _hit(watch)
    assert (live.sent_now()[1:], live.net(), watch.set()) == (SOLD, 0, False)


@pytest.mark.parametrize("ended", ["rejected", "never listed", "never listed, and not read"])
def test_a_position_from_yesterday_has_its_stop_set_again(live, monkeypatch, ended):
    """No order of today opened it. Its close is the only one in the book, or there is none."""
    live.hold(LOT)
    live.upstox.orders.clear()
    live.upstox.rows[-1].update(day_buy_quantity=0, day_sell_quantity=0)
    live.fresh()
    live.sent_now()
    live.switch("live", "auto")
    watch = Watch(live)
    live.upstox.fills = [0]
    if ended == "rejected":
        watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
    else:
        live.upstox.unlisted_for = 1000
        monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
        if ended.endswith("not read"):
            watch.looks.between = [lambda: (live.fresh(), live.upstox.down.add("positions"))]
    _hit(watch)
    live.upstox.down.clear()
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)


def test_an_order_list_that_does_not_say_what_has_filled_sets_nothing_again(live, monkeypatch):
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE))
    monkeypatch.setattr(exit_guard.OrderBook, "filled", lambda *_args: None)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)
    assert re.search(f"{OPEN} {UNSET.format('')}$", watch.told[0]), watch.told


@pytest.mark.parametrize("ended", ["rejected", "cancelled"])
def test_a_stop_for_the_other_side_is_not_said_to_look_after_what_is_left(live, ended):
    """Two lots. He turns while the stop's close is with Upstox: sells one, and the terminal sets the stop
    of a short. The close ends undone, and one lot long is left."""
    watch = hold_and_watch(live, "auto", held=2 * LOT)
    live.upstox.fills = [0]

    def turns() -> None:
        _ends(live, ended, OUT_OF_RANGE)
        live.upstox.fill("SELL", LOT)
        live.fresh()
        watch.set_another(side="SELL", initial_sl=103.0, current_sl=103.0, entry_price=100.0)

    watch.looks.between = [turns]
    _hit(watch)
    assert (live.net(), [each["side"] for each in watch.saved()]) == (LOT, ["SELL"])
    assert f"{LOT} are still open. No stop or target looks after it now" in watch.told[0]


def test_nor_is_one_on_another_product_of_the_same_contract(live):
    watch = _taken_then(live, lambda: _ends(live, "cancelled"))
    assert scalping_db.upsert_sl_state({**watch.stop, "product": "MIS"})
    try:
        _hit(watch)
        assert "No stop or target looks after it now" in watch.told[0]
    finally:
        assert scalping_db.delete_sl_state(CONTRACT, "NFO", "MIS", mode="live")


def test_a_trail_is_set_again_where_it_stood_as_upstox_answered(live, dispatched):
    """Upstox is slow. The price is back up meanwhile, and the trail has gone up with it."""
    watch = dispatched.watch
    watch.set_another(**KINDS["a trail"][0])  # set at 90, stands at 102, three behind the highest
    live.upstox.fills = [0]
    reached, answers = threading.Event(), threading.Event()
    live.upstox.on = {"place": [lambda: (reached.set(), answers.wait(60))]}
    watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
    watch.looks.left = 3
    watch.tick(100.0)
    assert reached.wait(60)
    watch.tick(120.0)
    answers.set()
    dispatched.joined()
    [saved] = watch.saved()
    assert (saved["current_sl"], saved["highest_price"]) == (117.0, 120.0)


def test_after_a_switch_the_trail_of_the_sandbox_s_stop_is_not_its_own(live, monkeypatch):
    """The same trail is set in both modes and stands elsewhere there. He switches while the live one's
    close is with Upstox."""
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE), kind="a trail")
    close = scalp_stops.close

    def switches(*args):
        answer = close(*args)
        [stop] = watch.monitor._states.values()
        watch.monitor._states = {watch.key: {**stop, "mode": "analyze", "current_sl": 110.0}}
        return answer

    monkeypatch.setattr(scalp_stops, "close", switches)
    _hit(watch)
    assert [each["current_sl"] for each in watch.saved()] == [102.0]


def test_his_last_act_is_another_one_each_time():
    acts = scalp_stops.Acts(kept_at_most=2)
    here = {**STOP, "symbol": "A", "exchange": "NFO", "product": "NRML", "mode": "live"}
    seen = [acts.last(here)]
    acts.note(here)
    seen.append(acts.last(here))
    acts.note(here)
    seen.append(acts.last(here))
    acts.note(here, removed=True)
    seen.append(acts.last(here))
    acts.note({**here, "is_active": False})
    seen.append(acts.last(here))
    same = scalp_stops.identity(here)
    assert [each.stop for each in seen] == [None, same, same, None, None]
    assert len({each.number for each in seen}) == 5
    for other in ({"mode": "analyze"}, {"product": "MIS"}):
        assert acts.last({**here, **other}) == scalp_stops.Act()
        acts.note({**here, **other})
    assert acts.last(here) == scalp_stops.Act()  # forgotten, and so another than it was


# -- taken, and cancelled after that -----------------------------------------------------------------------------


def test_cancelled_it_is_not_sent_again_and_he_is_told_that_nothing_is_set(live):
    watch = _taken_then(live, _nothing, lambda: _ends(live, "cancelled"))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)
    [told] = watch.told
    assert re.fullmatch(rf"{TOOK} was then cancelled\. {OPEN} {WITH_IT}", told), told
    assert watch.events[0][1]["cleared"] is True
    _hit(watch)
    assert (live.sent_now(), live.net(), len(watch.told)) == ([], LOT, 1)


def test_cancelled_with_a_part_filled_the_rest_is_his(live):
    watch = hold_and_watch(live, "auto", held=2 * LOT)
    live.upstox.fills = [LOT]
    watch.looks.between = [lambda: _ends(live, "cancelled", filled=LOT)]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == ([("SELL", 2 * LOT, "MARKET")], LOT, False)
    said = rf"but part of it was then cancelled\. {LOT} are still open\. {WITH_IT}"
    assert re.search(f"{said}$", watch.told[0]), watch.told


def test_he_does_what_the_words_say_and_is_not_turned(live, monkeypatch):
    """The close rests. He cancels it and leaves a limit order in the Upstox app: that one closes the
    position, and no other order goes beside it."""
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    limit = {}

    def his_own_way() -> None:
        _ends(live, "cancelled")
        limit["row"] = live.upstox._order("SELL", LOT, CONTRACT, "D", "LIMIT", 0, price=101.0)

    watch = _taken_then(live, _nothing, his_own_way)
    _hit(watch)
    assert "To be out another way, cancel that order in Orders, then use Exit" in watch.told[0]
    _hit(watch)  # the next price
    assert live.sent_now() == SOLD
    limit["row"].update(status="complete", filled_quantity=LOT, pending_quantity=0)
    assert live.net() == 0


def test_out_and_in_again_after_he_cancelled_it_the_old_stop_closes_nothing(live):
    """All of it between two looks, and the new position has no stop of its own."""

    def out_and_in_again() -> None:
        _ends(live, "cancelled")
        live.upstox.fill("SELL", LOT)
        live.upstox.fill("BUY", LOT)

    watch = _taken_then(live, _nothing, out_and_in_again)
    _hit(watch)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, False)


def test_rejected_and_the_next_one_cancelled_he_is_told_of_both(live):
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE))
    _hit(watch)
    live.upstox.fills = [0]
    watch.looks.between = [lambda: _ends(live, "cancelled")]
    _hit(watch)
    rejected, cancelled = watch.told
    assert "it was then rejected" in rejected and "it was then cancelled" in cancelled
    assert (live.sent_now(), watch.set(), len(stop_told.HITS)) == (2 * SOLD, False, 1)
    live.upstox.fill("SELL", LOT)
    assert stop_told.HITS.ended(stop_told.Hit(watch.stop, "sl", 100.0, _nothing)._stop) is False


def test_cancelled_and_another_is_set_there_by_now(live):
    watch = _taken_then(live, lambda: (watch.set_another(), _ends(live, "cancelled")))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    assert "What you have set there since then looks after it." in watch.told[0]


def test_cancelled_and_what_is_held_cannot_be_read(live):
    def ends() -> None:
        _ends(live, "cancelled")
        live.fresh()
        live.upstox.down = {"positions"}

    watch = _taken_then(live, ends)
    _hit(watch)
    live.upstox.down = set()
    assert (live.sent_now(), watch.set()) == (SOLD, False)
    assert watch.told[0].endswith(
        "How much you still hold is not known. The position may still be open. No stop or target looks "
        "after it now: this one ended with that order. Close it in the Upstox app if you want out."
    )


def test_one_part_cancelled_and_the_other_rejected_is_not_sent_again(live):
    watch = hold_and_watch(live, "auto", held=FREEZE + LOT)
    live.upstox.fills = [0, 0]
    watch.looks.between = [
        lambda: (_ends(live, "rejected", OUT_OF_RANGE, order=-2), _ends(live, "cancelled"))
    ]
    _hit(watch)
    assert (live.net(), watch.set(), len(live.sent_now())) == (FREEZE + LOT, False, 2)


# -- it works still, or cannot be seen ----------------------------------------------------------------------------


def test_one_that_rests_is_told_once_when_it_lasts_and_once_more_when_it_has_filled(
    live, monkeypatch
):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    watch = _taken_then(live, _nothing, _nothing, lambda: _ends(live, "complete", filled=LOT))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)
    works, filled = watch.told
    said = (
        rf"{LEAD}, and its close is not done after \d+ seconds: Upstox has it, sell {LOT}, and it is still "
        r"working\. The position may still be open\. Nothing more is sent\. To be out another way, cancel "
        r"that order in Orders, then use Exit in Positions\. The app does not send it again after that\."
    )
    assert re.fullmatch(said, works), works
    assert re.fullmatch(FILLED, filled)


def test_in_the_first_seconds_one_that_rests_is_no_news(live):
    watch = _taken_then(live, _nothing, lambda: _ends(live, "complete", filled=LOT))
    _hit(watch)
    assert (watch.set(), watch.told) == (False, [])


def test_one_part_rejected_while_the_other_rests_is_said_as_that(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    watch = hold_and_watch(live, "auto", held=FREEZE + LOT)
    live.upstox.fills = [0, 0]
    watch.looks.between = [
        lambda: _ends(live, "rejected", OUT_OF_RANGE, order=-2),
        lambda: _ends(live, "complete", filled=LOT),
    ]
    _hit(watch)
    assert (
        f"Upstox has it, sell {FREEZE + LOT}: a part of it was rejected, and the rest is still working."
        in watch.told[0]
    )
    assert (
        f"part of it was then rejected: {OUT_OF_RANGE}. {FREEZE} are still open." in watch.told[1]
    )
    assert (live.net(), watch.set()) == (FREEZE, True)


def test_one_the_order_list_does_not_show_yet_is_looked_at_again(live):
    watch = hold_and_watch(live, "auto")
    live.upstox.unlisted_for = 1
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, 0, False, [])
    assert len(watch.looks.waited) == 2


def test_one_the_order_list_never_shows_is_taken_as_never_arrived(live, monkeypatch):
    watch = hold_and_watch(live, "auto")
    live.upstox.fills, live.upstox.unlisted_for = [0], 1000
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    said = rf"{TOOK}s order list does not show it\. {OPEN} {AGAIN} {EXIT}"
    assert re.fullmatch(said, watch.told[0]), watch.told


@pytest.mark.parametrize("logged_in", [True, False])
def test_an_order_list_that_cannot_be_read_ends_nothing(live, monkeypatch, logged_in):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
    session = surface_exits._session

    def cannot() -> None:
        if logged_in:
            live.upstox.down = {"orders"}
        else:
            monkeypatch.setattr(surface_exits, "_session", lambda *_args: (None, None))

    def can() -> None:
        live.upstox.down = set()
        monkeypatch.setattr(surface_exits, "_session", session)

    watch = _taken_then(live, cannot, _nothing, can, fills=LOT)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)
    why = (
        "but Upstox's orders could not be read, so what became of it is not known. The position may still "
        "be open. Look in the Upstox app."
        if logged_in
        else "but the app is not logged in to Upstox, so it cannot see what became of it. The position may "
        "still be open. Log in again, or look in the Upstox app."
    )
    assert watch.told[0].endswith(f"Upstox has it, sell {LOT}, {why}"), watch.told
    assert re.fullmatch(FILLED, watch.told[1])


def test_one_not_listed_for_a_while_is_said_as_that(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    watch = hold_and_watch(live, "auto")
    live.upstox.unlisted_for = 1
    _hit(watch)
    assert (
        "but its order list does not show it yet. The position may still be open." in watch.told[0]
    )


# -- the looks themselves ------------------------------------------------------------------------------------------


def test_when_it_is_looked_at(monkeypatch):
    """A second after the answer, after 2, 5 and 10, then every ten."""
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(stop_done, "time", SimpleNamespace(monotonic=lambda: clock.now))
    looked, waits = [], []

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        clock.now += seconds
        return len(waits) > 7

    def read():
        looked.append(clock.now - 100.0)
        clock.now += 0.5  # what the read takes comes off the next wait
        return {"1": "open"}

    monkeypatch.setattr(surface_exits, "statuses_reader", lambda _key: read)
    hit = SimpleNamespace(not_done_yet=lambda *_args: None)
    close = stop_done.Close(("1",), "SELL", LOT, 0)
    assert stop_done.look_after({}, close, "k", hit, wait, lambda _why: False) is False
    assert looked == [1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 40.0]


def test_no_order_outlives_its_day_so_it_is_not_looked_at_for_ever(live, monkeypatch):
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_KEPT_AT_MOST_S", -1.0)
    watch = _taken_then(live)
    _hit(watch)
    assert (len(watch.looks.waited), watch.told) == (1, [])
    _ends(live, "complete", filled=LOT)


@pytest.mark.parametrize(
    ("statuses", "says"),
    [
        (None, stop_done.NOT_READ),
        ({}, stop_done.NOT_LISTED),
        ({"1": "complete"}, stop_done.NOT_LISTED),
        ({"1": "complete", "2": "complete"}, stop_done.DONE),
        ({"1": "complete", "2": "open"}, stop_done.WORKS),
        ({"1": "trigger pending"}, stop_done.WORKS),
        ({"1": "rejected", "2": "open"}, stop_done.WORKS_IN_PART),
        ({"1": "complete", "2": "rejected"}, stop_done.REJECTED),
        ({"1": "cancelled", "2": "complete"}, stop_done.CANCELLED),
        ({"1": "rejected", "2": "cancelled"}, stop_done.CANCELLED),
        ({"1": "rejected"}, stop_done.NOT_LISTED),
        ({"1": "complete", "2": ""}, stop_done.WORKS),  # a word nobody knows is no end
    ],
)
def test_what_the_order_list_says_of_a_close_of_two_orders(statuses, says):
    assert stop_done.became(("1", "2"), statuses) == says


def test_when_the_app_stops_meanwhile_nothing_of_the_stop_is_left(live):
    """It fills after that. In again after the start with no stop, nothing closes the new position."""
    watch = _taken_then(live)
    watch.looks.left = 1
    watch.tick()
    assert (live.sent_now(), watch.set(), watch.told) == (SOLD, False, [])
    _ends(live, "complete", filled=LOT)
    live.upstox.fill("BUY", LOT)
    watch.monitor.sync()  # as at a start
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.told) == ([], LOT, [])


def test_the_wait_ends_when_the_app_stops_and_a_start_begins_anew(live, monkeypatch):
    from services import scalping_risk_monitor_service as service

    watch = hold_and_watch(live, "auto")
    monitor = watch.monitor
    monkeypatch.setattr(monitor, "_stopping", service._real_threading.Event())
    monkeypatch.setattr(monitor, "request_sync", _nothing)
    close = stop_done.Close(("1",), "SELL", LOT, 0)
    ended = []
    monkeypatch.setattr(stop_done, "look_after", lambda *args: ended.append(args[4](60.0)) or False)
    began = time.monotonic()
    threading.Timer(0.2, monitor.stop).start()
    monitor._look_after(watch.stop, close, "k", SimpleNamespace(), lambda _why: False)
    assert ended == [True] and time.monotonic() - began < 30
    monitor.start()
    assert not monitor._stopping.is_set()
    monitor.stop()


def test_what_goes_wrong_while_it_is_looked_after_is_told(live, monkeypatch):
    watch = hold_and_watch(live, "auto")

    def broken(*_args):
        raise RuntimeError("no such column")

    monkeypatch.setattr(stop_done, "became", broken)
    _hit(watch)
    assert (live.sent_now(), watch.set()) == (SOLD, False)
    assert (
        f"Upstox took its close, sell {LOT}, but something went wrong in the app, so what became of it is "
        "not known. The position may still be open. Look in the Upstox app." in watch.told[0]
    )


def test_no_session_is_open_while_it_waits(live):
    from database import auth_db, settings_db, user_db

    seen = []

    def looks() -> None:
        mine = (auth_db, scalping_db, settings_db, user_db)
        seen.append([each.__name__ for each in mine if each.db_session.registry.has()])

    watch = _taken_then(live, looks, looks, looks)
    _hit(watch)
    _ends(live, "complete", filled=LOT)
    assert seen == [[], [], []]


# -- where nothing is looked after -----------------------------------------------------------------------------------


def test_in_the_sandbox_the_answer_is_all_there_is(monkeypatch):
    world = WORLDS["analyze"](monkeypatch)
    monkeypatch.delenv(order_flags.SCALP_STOP_AT_ONCE, raising=False)
    watch = hold_and_watch(world, "auto")
    watch.tick()
    assert (world.sent_now(), world.net(), watch.set()) == (SOLD, 0, False)
    assert (watch.looks.waited, watch.told) == ([], [])
    world.rest()


def test_one_that_waits_for_approval_is_not_looked_after(live):
    watch = hold_and_watch(live, "semi_auto")
    watch.tick()
    assert (live.sent_now(), len(waiting(live)), watch.set()) == ([], 1, False)
    assert watch.looks.waited == []


def test_at_once_in_semi_auto_it_is_looked_after_too(live):
    live.monkeypatch.setenv(order_flags.SCALP_STOP_AT_ONCE, "on")
    watch = hold_and_watch(live, "semi_auto")
    live.upstox.fills = [0]
    watch.looks.between = [lambda: _ends(live, "rejected", OUT_OF_RANGE)]
    _hit(watch)
    assert (live.sent_now(), live.net(), waiting(live), watch.set()) == (SOLD, LOT, [], True)


def test_another_broker_s_order_list_is_not_read_here(live, monkeypatch):
    answer = (True, {"status": "success", "orderid": "1"}, 200)
    state = {"mode": "live", "symbol": CONTRACT, "exchange": "NFO", "product": "NRML"}
    book = surface_exits.Book(held=LOT)
    monkeypatch.setattr(surface_exits, "_session", lambda *_args: ("token", "zerodha"))
    assert stop_done.looked_after(state, book, answer, "SELL", LOT, "k") is None
    monkeypatch.setattr(
        surface_exits, "_session", lambda *_args: (None, None)
    )  # it cannot tell now
    assert stop_done.looked_after(state, book, answer, "SELL", LOT, "k") == stop_done.Close(
        ("1",), "SELL", LOT, None
    )


def test_more_filled_as_it_was_sized_the_stop_stays_without_a_look(live):
    watch = hold_and_watch(live, "auto")
    live.upstox.on = {"orders": [None, lambda: live.upstox.fill("BUY", LOT)]}
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.looks.waited) == (SOLD, LOT, True, [])


# -- the prices that come meanwhile, and the other mode ----------------------------------------------------------------


@pytest.fixture
def dispatched(live, monkeypatch):
    """A stop whose tries run on a worker of their own, as in the app."""
    from services import scalping_risk_monitor_service as service

    watch = hold_and_watch(live, "auto")
    dispatch = types.MethodType(service.ScalpingRiskMonitor._dispatch_exit, watch.monitor)
    monkeypatch.setattr(watch.monitor, "_dispatch_exit", dispatch)
    mine = set(threading.enumerate())

    def joined() -> None:
        for thread in set(threading.enumerate()) - mine:
            thread.join(60)
            assert not thread.is_alive()

    yield SimpleNamespace(watch=watch, joined=joined)
    joined()


def _looked_after_now(watch, then=_nothing) -> threading.Event:
    """The price that hits it; answers once its worker is between two looks, which goes on when the
    event is set."""
    reached, goes_on = threading.Event(), threading.Event()

    def waits() -> None:
        reached.set()
        assert goes_on.wait(60)
        then()

    watch.looks.between, watch.looks.left = [waits], 6
    watch.tick()
    assert reached.wait(60)
    return goes_on


def test_the_prices_that_come_meanwhile_send_nothing_and_say_nothing(live, dispatched, monkeypatch):
    watch = dispatched.watch
    live.upstox.fills = [0]
    goes_on = _looked_after_now(watch, lambda: _ends(live, "complete", filled=LOT))
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    for _each in range(5):
        watch.tick()
    assert (live.sent_now(), watch.told, watch.set()) == (SOLD, [], False)
    goes_on.set()
    dispatched.joined()
    assert (live.net(), watch.set(), watch.told) == (0, False, [])


def test_the_stop_of_a_position_opened_meanwhile_acts_at_once(live, dispatched):
    """The old close has filled and is not looked at yet. He is in again, with a stop, and that is hit."""
    watch = dispatched.watch
    goes_on = _looked_after_now(watch)
    assert (live.sent_now(), live.net()) == (SOLD, 0)
    live.upstox.fill("BUY", LOT)
    watch.set_another(initial_sl=100.5, current_sl=100.5, entry_price=101.0)
    watch.tick()
    until = time.monotonic() + 30
    while live.net() and time.monotonic() < until:
        time.sleep(0.01)
    sent = live.sent_now()
    goes_on.set()
    dispatched.joined()
    assert (sent, live.net(), watch.set()) == (SOLD, 0, False)


def _in_analyze(live, watch) -> None:
    live.switch("analyze")
    watch.monitor.sync()  # as `scalp_stops.mode_switched` asks for


def test_rejected_after_a_switch_to_analyze_he_is_told_where_the_position_is(live):
    watch = _taken_then(
        live, lambda: (_in_analyze(live, watch), _ends(live, "rejected", OUT_OF_RANGE))
    )
    _hit(watch)
    [told] = watch.told
    assert told.endswith(
        "The position is still open. The stop is set again, but the app is in Analyze mode now, and acts on "
        f"it only in Live. {exit_guard.CLOSE_BY_HAND}"
    ), told
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.monitor._states) == (SOLD, LOT, {})
    live.switch("live")
    watch.monitor.sync()
    assert watch.set()
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


def test_the_words_after_a_switch_send_him_to_the_upstox_app(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    watch = _taken_then(live, lambda: _in_analyze(live, watch), lambda: _ends(live, "cancelled"))
    _hit(watch)
    live.switch("live")
    works, cancelled = watch.told
    assert "cancel that order and close the position in the Upstox app." in works
    assert cancelled.endswith("Close it in the Upstox app if you want out.")
    assert "Positions" not in works + cancelled


def test_after_a_switch_the_sandbox_s_stop_of_the_same_leg_acts(live, dispatched, monkeypatch):
    """A Live close rests at its price. He goes on in Analyze: the stop of the same contract there."""
    watch = dispatched.watch
    live.upstox.fills = [0]
    goes_on = _looked_after_now(watch, lambda: _ends(live, "complete", filled=LOT))
    tried = []
    monkeypatch.setattr(
        scalp_stops,
        "held_now",
        lambda state, *_args: tried.append(state["mode"]) or scalp_stops.Book(held=None),
    )
    try:
        assert scalping_db.upsert_sl_state({**watch.stop, "mode": "analyze"})
        _in_analyze(live, watch)
        watch.tick()
        until = time.monotonic() + 30
        while not tried and time.monotonic() < until:
            time.sleep(0.01)
        assert tried == ["analyze"]
    finally:
        live.switch("live")
        goes_on.set()
        dispatched.joined()
        scalping_db.delete_sl_state(CONTRACT, "NFO", "NRML", mode="analyze")


def test_a_live_stop_let_go_of_after_a_switch_leaves_the_sandbox_s_alone(live, monkeypatch):
    """The same stop is set in both modes. He switches while the live one's close is with Upstox."""
    watch = hold_and_watch(live, "auto")
    assert scalping_db.upsert_sl_state({**watch.stop, "mode": "analyze"})
    close = scalp_stops.close

    def switches(*args):
        answer = close(*args)
        [sandbox] = scalping_db.get_active_sl_states(mode="analyze")
        watch.monitor._states = {watch.key: sandbox}
        return answer

    monkeypatch.setattr(scalp_stops, "close", switches)
    try:
        _hit(watch)
        assert (live.sent_now(), live.net()) == (SOLD, 0)
        assert scalping_db.get_active_sl_states(mode="live") == []
        assert watch.monitor._states[watch.key]["mode"] == "analyze"
    finally:
        scalping_db.delete_sl_state(CONTRACT, "NFO", "NRML", mode="analyze")


# -- setting it again in the table -------------------------------------------------------------------------------------


@pytest.fixture
def table():
    leg = {"symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "mode": "live"}
    scalping_db.init_db()
    yield leg
    scalping_db.delete_sl_state(CONTRACT, "NFO", "NRML", mode="live")
    scalping_db.db_session.remove()


STOP = {
    "side": "BUY", "entry_price": 98.0, "quantity": LOT, "initial_sl": 90.0, "trailing_enabled": True,
    "trailing_step": 3.0, "highest_price": 105.0, "lowest_price": 97.0, "current_sl": 102.0,
    "target": None, "is_active": True,
}  # fmt: skip


def test_a_stop_is_set_again_as_it_was_let_go_of(table):
    assert scalping_db.set_sl_state_again({**table, **STOP, "seen_at": 5.0}) is True
    assert scalping_db.get_active_sl_states(mode="live") == [{**table, **STOP}]


def test_one_that_is_still_set_stays_where_its_trail_stands_now(table):
    assert scalping_db.upsert_sl_state({**table, **STOP, "current_sl": 104.0})
    assert scalping_db.set_sl_state_again({**table, **STOP}) is True
    assert scalping_db.get_active_sl_states(mode="live")[0]["current_sl"] == 104.0


def test_another_that_is_set_there_stays(table):
    assert scalping_db.upsert_sl_state({**table, **STOP, "initial_sl": 95.0})
    assert scalping_db.set_sl_state_again({**table, **STOP}) is False
    assert scalping_db.get_active_sl_states(mode="live")[0]["initial_sl"] == 95.0


def test_a_row_that_is_not_in_use_is_no_stop(table):
    assert scalping_db.upsert_sl_state({**table, **STOP, "initial_sl": 95.0, "is_active": False})
    assert scalping_db.set_sl_state_again({**table, **STOP}) is True
    assert scalping_db.get_active_sl_states(mode="live") == [{**table, **STOP}]


def test_of_two_at_the_same_moment_the_one_he_saves_stands(table, monkeypatch):
    """He saves another between the look at the table and the write."""
    add = scalping_db.db_session.add
    values = {**STOP, "initial_sl": 95.0}

    def he_is_first(row) -> None:
        with scalping_db.engine.begin() as connection:
            connection.execute(insert(scalping_db.ScalpingSLState).values(**table, **values))
        add(row)

    monkeypatch.setattr(scalping_db.db_session, "add", he_is_first)
    assert scalping_db.set_sl_state_again({**table, **STOP}) is False
    assert scalping_db.get_active_sl_states(mode="live")[0]["initial_sl"] == 95.0
