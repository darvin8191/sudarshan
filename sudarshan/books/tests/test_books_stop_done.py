"""In Live a stop is let go of when its close is seen done, not when Upstox takes it (M6.9, E23, v0.30.0:
`stop_done.py`).

Upstox answers an order with its number and can refuse it a moment later: the stop was gone by then, and
the position open with nothing looking after it. Through the server's own watch, over a fake Upstox account
whose orders end as each test says (`approvals_world.py`, `stop_watch.py`).
"""

from __future__ import annotations

import re
import threading
import types
from types import SimpleNamespace

import approvals_world
import pytest
from approvals_world import CONTRACT, LOT, NAME, WORLDS
from stop_watch import KINDS, Watch, hold_and_watch, waiting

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
STAYS = r"The stop stays set and tries again\."
EXIT = r"To be out now, use Exit in Positions\."
KEEP = r"To keep the position, remove the stop\."
AFTER_ALL = rf"The close of your stop on {NAME} as NRML has gone out after all: sell {{}} {NOW}\."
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


def _taken_then(live, *what, fills: int = 0) -> Watch:
    """A stop on one lot whose close is taken by Upstox, and before each look what ``what`` does."""
    watch = hold_and_watch(live, "auto")
    live.upstox.fills = [fills]
    watch.looks.between = list(what)
    return watch


def _hit(watch) -> None:
    """The price that hits it, with the looks a new close has."""
    watch.looks.left = 3
    watch.tick()


# -- done ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_done_at_the_first_look_the_stop_ends_and_nothing_is_said(live, kind):
    watch = hold_and_watch(live, "auto", kind)
    watch.tick()
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, 0, False, [])
    assert watch.looks.waited == [pytest.approx(1.0, abs=0.5)]
    # what the watch read, what the close was sized by, and the one look
    assert live.upstox.reads == ["positions", "orders", "orders", "orders"]


def test_it_is_still_set_until_it_is_seen_done(live):
    seen = []
    watch = _taken_then(
        live,
        lambda: seen.append(watch.set()),
        lambda: seen.append(watch.set()) or _ends(live, "complete", filled=LOT),
    )
    _hit(watch)
    assert (seen, watch.set(), live.net(), watch.told) == ([True, True], False, 0, [])


def test_what_he_opens_meanwhile_does_not_keep_the_old_stop(live):
    """Out at the stop, and in again at once: the close is done, so what is held now is not the stop's."""
    watch = hold_and_watch(live, "auto")
    watch.looks.between = [lambda: live.upstox.fill("BUY", LOT)]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, False, [])


def test_one_he_sets_meanwhile_is_his_new_position_s_and_stays(live):
    watch = hold_and_watch(live, "auto")
    watch.looks.between = [lambda: (live.upstox.fill("BUY", LOT), watch.set_another())]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, True, [])
    assert watch.monitor._states[watch.key]["initial_sl"] == 97.0
    _hit(watch)  # 100 is no price of it
    assert (live.sent_now(), watch.set()) == ([], True)


# -- taken, and refused after that ------------------------------------------------------------------------------


def test_rejected_after_it_was_taken_he_is_told_and_the_next_price_closes_it(live):
    watch = _taken_then(live, lambda: _ends(live, "rejected", OUT_OF_RANGE))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    [told] = watch.told
    refused = (
        rf"{LEAD}\. Upstox took its close, sell {LOT}, but it was then rejected: "
        rf"{re.escape(OUT_OF_RANGE)}\. The position is still open\. {STAYS} {EXIT}"
    )
    assert re.fullmatch(refused, told), told
    [(_event, more)] = watch.events
    assert (more["says"], more["tone"], more["cleared"]) == (told, "error", False)
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)
    assert re.fullmatch(AFTER_ALL.format(LOT), watch.told[1]) and len(watch.told) == 2


def test_rejected_without_a_word_is_said_as_that(live):
    watch = _taken_then(live, lambda: _ends(live, "rejected"))
    _hit(watch)
    assert "but it was then rejected, and no reason was given. The position" in watch.told[0]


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
    assert len(set(why)) == 1 and "rejected" in why[0]  # one reason, so ``Pace`` slows down


def test_cancelled_with_a_part_filled_the_rest_goes_with_the_next_price(live):
    watch = hold_and_watch(live, "auto", held=2 * LOT)
    live.upstox.fills = [LOT]
    watch.looks.between = [lambda: _ends(live, "cancelled", filled=LOT)]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == ([("SELL", 2 * LOT, "MARKET")], LOT, True)
    said = (
        rf"{LEAD}\. Upstox took its close, sell {2 * LOT}, but part of it was then cancelled\. {LOT} are "
        rf"still open\. {STAYS} {EXIT} {KEEP}"
    )
    assert re.fullmatch(said, watch.told[0]), watch.told
    _hit(watch)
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


def test_rejected_and_turned_meanwhile_the_stop_ends_and_he_is_told(live):
    watch = _taken_then(
        live, lambda: (_ends(live, "rejected", OUT_OF_RANGE), live.upstox.fill("SELL", 2 * LOT))
    )
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, -LOT, False)
    assert "it was set for a long position and you are short 65 as NRML now" in watch.told[0]


def test_rejected_and_what_is_held_cannot_be_read(live):
    def ends() -> None:
        _ends(live, "rejected", OUT_OF_RANGE)
        live.fresh()  # the positions are kept for a second
        live.upstox.down = {"positions"}

    watch = _taken_then(live, ends)
    _hit(watch)
    assert (live.sent_now(), watch.set()) == (SOLD, True)
    assert (
        "How much you still hold is not known, and the position may still be open." in watch.told[0]
    )
    live.upstox.down = set()
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)


# -- it works still, or cannot be seen ----------------------------------------------------------------------------


def test_one_that_rests_is_waited_for_and_told_once_when_it_lasts(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    nothing = lambda: None  # noqa: E731
    watch = _taken_then(live, nothing, nothing, lambda: _ends(live, "complete", filled=LOT))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)
    works, after_all = watch.told
    said = (
        rf"{LEAD}, and its close is not done after \d+ seconds: Upstox has it, sell {LOT}, and it is still "
        r"working\. The position may still be open\. Nothing more is sent while it works\. To be out "
        r"another way, cancel it in Orders first\."
    )
    assert re.fullmatch(said, works), works
    assert re.fullmatch(AFTER_ALL.format(LOT), after_all)


def test_in_the_first_seconds_one_that_rests_is_no_news(live):
    watch = _taken_then(live, lambda: None, lambda: _ends(live, "complete", filled=LOT))
    _hit(watch)
    assert (watch.set(), watch.told) == (False, [])


def test_he_cancels_the_one_that_rests_and_the_stop_tries_again(live):
    watch = _taken_then(live, lambda: None, lambda: _ends(live, "cancelled"))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, LOT, True)
    said = (
        rf"{LEAD}\. Upstox took its close, sell {LOT}, but it was then cancelled\. The position is still "
        rf"open\. {STAYS} {EXIT} {KEEP}"
    )
    assert re.fullmatch(said, watch.told[0]), watch.told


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
    assert (
        f"Upstox took its close, sell {LOT}, but its order list does not show it. The position is still "
        "open. The stop stays set" in watch.told[0]
    )


def test_an_order_list_that_cannot_be_read_ends_nothing(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
    watch = _taken_then(live, lambda: setattr(live.upstox, "down", {"orders"}), fills=LOT)
    watch.looks.between += [lambda: None, lambda: setattr(live.upstox, "down", set())]
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set()) == (SOLD, 0, False)
    assert (
        f"Upstox has it, sell {LOT}, and its order list does not say yet what became of it. The position "
        "may still be open. The stop stays set until that is known. Look at Orders."
        in watch.told[0]
    )


# -- the looks themselves ------------------------------------------------------------------------------------------


def test_when_it_is_looked_at(live, monkeypatch):
    """A second after the answer, after 2, 5 and 10, then every ten."""
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(stop_done, "time", SimpleNamespace(monotonic=lambda: clock.now))
    looked, waits = [], []

    def stops(seconds: float) -> bool:
        waits.append(seconds)
        clock.now += seconds
        return len(waits) > 7

    def read():
        looked.append(clock.now - 100.0)
        clock.now += 0.5  # what the read takes comes off the next wait
        return {"1": "open"}

    monkeypatch.setattr(surface_exits, "statuses_reader", lambda _key: read)
    hit = SimpleNamespace(not_done_yet=lambda *_args: None)
    close = stop_done.Close(("1",), "SELL", LOT)
    assert stop_done.until_done({}, close, "k", hit, lambda: True, stops) == "the app stopped"
    assert looked == [1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 40.0]


@pytest.mark.parametrize(
    ("statuses", "says"),
    [
        (None, stop_done.NOT_SEEN),
        ({}, stop_done.NOT_SEEN),
        ({"1": "complete"}, stop_done.NOT_SEEN),
        ({"1": "complete", "2": "complete"}, stop_done.DONE),
        ({"1": "complete", "2": "open"}, stop_done.WORKS),
        ({"1": "trigger pending"}, stop_done.WORKS),
        ({"1": "complete", "2": "rejected"}, stop_done.UNDONE),
        ({"1": "cancelled", "2": "complete"}, stop_done.UNDONE),
        ({"1": "rejected"}, stop_done.NOT_SEEN),
        ({"1": "rejected", "2": ""}, stop_done.WORKS),  # a word nobody knows is not an end
    ],
)
def test_what_the_order_list_says_of_a_close_of_two_orders(statuses, says):
    assert stop_done.became(("1", "2"), statuses) == says


def test_he_removes_the_stop_while_it_is_looked_after(live):
    watch = _taken_then(live, lambda: (watch.remove(), _ends(live, "rejected", OUT_OF_RANGE)))
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == (SOLD, LOT, False, [])


def test_when_the_app_stops_meanwhile_the_stop_is_still_set_at_the_next_start(live):
    watch = _taken_then(live)
    watch.looks.left = 1
    watch.tick()
    assert (live.sent_now(), watch.set(), watch.told) == (SOLD, True, [])
    _ends(live, "complete", filled=LOT)
    watch.monitor._states = {}
    watch.monitor.sync()  # as at a start
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.told) == ([], 0, False, [])


def test_what_goes_wrong_while_it_is_looked_after_leaves_the_stop_set(live, monkeypatch):
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    watch = hold_and_watch(live, "auto")

    def broken(*_args):
        raise RuntimeError("no such column")

    monkeypatch.setattr(stop_done, "became", broken)
    _hit(watch)
    assert (live.sent_now(), watch.set()) == (SOLD, True)
    assert "something went wrong in the app. The position may still be open." in watch.told[0]
    assert watch.monitor._looked_after == set()


# -- where nothing is looked after -----------------------------------------------------------------------------------


def test_in_the_sandbox_the_stop_ends_with_the_answer(monkeypatch):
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
    monkeypatch.setattr(surface_exits, "_session", lambda *_args: ("token", "zerodha"))
    assert stop_done.looked_after(state, answer, "SELL", LOT, "k") is None
    monkeypatch.setattr(
        surface_exits, "_session", lambda *_args: (None, None)
    )  # it cannot tell now
    assert stop_done.looked_after(state, answer, "SELL", LOT, "k") == stop_done.Close(
        ("1",), "SELL", LOT
    )


def test_more_filled_as_it_was_sized_the_stop_stays_without_a_look(live):
    watch = hold_and_watch(live, "auto")
    live.upstox.on = {"orders": [None, lambda: live.upstox.fill("BUY", LOT)]}
    _hit(watch)
    assert (live.sent_now(), live.net(), watch.set(), watch.looks.waited) == (SOLD, LOT, True, [])


# -- the prices that come meanwhile -----------------------------------------------------------------------------------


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


def test_the_prices_that_come_meanwhile_send_nothing_and_say_nothing_wrong(
    live, dispatched, monkeypatch
):
    """No second close beside it, and never "Upstox has not answered" of one that Upstox has answered."""
    watch = dispatched.watch
    reached, goes_on = threading.Event(), threading.Event()
    live.upstox.fills = [0]

    def waits() -> None:
        reached.set()
        assert goes_on.wait(60)
        _ends(live, "complete", filled=LOT)

    watch.looks.between = [waits]
    watch.tick()
    assert reached.wait(60)
    monkeypatch.setattr(stop_told, "WAIT_S", 0.0)
    for _each in range(5):
        watch.tick()
    assert (live.sent_now(), watch.told, watch.set()) == (SOLD, [], True)
    goes_on.set()
    dispatched.joined()
    assert (live.net(), watch.set(), watch.told) == (0, False, [])
    assert watch.monitor._exit_inflight == set() == watch.monitor._looked_after


def test_a_live_close_that_ends_after_a_switch_leaves_the_sandbox_s_stop_alone(live):
    """The same stop is set in both modes. He switches while the live one's close is looked after."""
    from database.scalping_db import delete_sl_state, get_active_sl_states, upsert_sl_state

    watch = hold_and_watch(live, "auto")
    assert upsert_sl_state({**watch.stop, "mode": "analyze"})

    def switches() -> None:
        [sandbox] = get_active_sl_states(mode="analyze")
        watch.monitor._states = {watch.key: sandbox}

    watch.looks.between = [switches]
    try:
        _hit(watch)
        assert (live.sent_now(), live.net()) == (SOLD, 0)
        assert get_active_sl_states(mode="live") == []
        assert watch.monitor._states[watch.key]["mode"] == "analyze"
    finally:
        delete_sl_state(CONTRACT, "NFO", "NRML", mode="analyze")
