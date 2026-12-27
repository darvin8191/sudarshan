"""How often a scalping stop that stays set is tried (M6.9, v0.29.0: `scalp_stops.Pace`).

Every try reads Upstox's positions and orders. Every 3 seconds for as long as the price stayed past the
stop, one stop whose close Upstox refused used about 1,800 of the 2,000 reads Upstox allows in half an hour,
and the owner's own Exit needs those reads. So: every 3 seconds for the first half minute, then every 10,
after five minutes every 30; quick again when the reason changes, and when an exit is asked for that
position.

The clock here is the watch's own, set by hand: a price comes every second of half an hour.
"""

from __future__ import annotations

import time
import types

import approvals_world
import pytest
from approvals_world import CONTRACT, LOT, refusal
from stop_watch import hold_and_watch

from sudarshan.books import exit_guard, order_flags, scalp_stops

POSITION = ("NFO", CONTRACT, "NRML")
HALF_AN_HOUR = 1800


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


class Clock:
    """The watch's clock: ``monotonic`` is what the test says, everything else is the real one."""

    def __init__(self) -> None:
        self.now = 5000.0

    def monotonic(self) -> float:
        return self.now

    def __getattr__(self, name: str):
        return getattr(time, name)


class Inline:
    """A thread that runs as it is started, so a price's try has ended before the next price."""

    def __init__(self, target, args=(), **_more) -> None:
        self._run = lambda: target(*args)

    def start(self) -> None:
        self._run()


@pytest.fixture
def paced(monkeypatch):
    """A stop on a held lot in Live and Auto, with the watch's own dispatch and its own pauses."""
    from services import scalping_risk_monitor_service as service

    live = approvals_world.Live(monkeypatch)
    monkeypatch.delenv(order_flags.SCALP_STOP_AT_ONCE, raising=False)
    watch = hold_and_watch(live, "auto")
    clock = Clock()
    monkeypatch.setattr(service, "time", clock)
    monkeypatch.setattr(service, "threading", types.SimpleNamespace(Thread=Inline))
    monkeypatch.setattr(service, "EXIT_RETRY_COOLDOWN_SEC", 3.0)
    dispatch = service.ScalpingRiskMonitor._dispatch_exit
    monkeypatch.setattr(watch.monitor, "_dispatch_exit", types.MethodType(dispatch, watch.monitor))
    watch.clock = clock
    yield watch
    assert len(exit_guard.EXITS) == 0
    live.rest()


def _seconds(watch, many: int) -> list[int]:
    """A price every second for ``many`` seconds; the seconds in which a close was tried."""
    live, tried = watch.world, []
    for second in range(many):
        before = len(live.upstox.reads)
        watch.tick()
        if len(live.upstox.reads) > before:
            tried.append(second)
        watch.clock.now += 1.0
    return tried


def test_half_an_hour_of_a_refused_stop_leaves_upstox_s_reads_to_his_exit(paced):
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * HALF_AN_HOUR
    tried = _seconds(paced, HALF_AN_HOUR)
    reads, orders = len(live.upstox.reads), len(live.upstox.sent)
    # Every 3 seconds it was 600 tries and 1,800 reads. It still tries, and the stop is still set.
    assert 80 <= len(tried) <= 90, tried
    assert reads <= 3 * len(tried) <= 270 and orders == len(tried)
    assert paced.set() and live.net() == LOT
    gaps = [later - earlier for earlier, later in zip(tried, tried[1:], strict=False)]
    assert set(gaps[:9]) == {3}  # the first half minute
    assert set(gaps[12:30]) == {10} and set(gaps[-20:]) == {30}
    assert len(paced.told) == 1  # and he was told once


def test_it_goes_as_soon_as_upstox_takes_it_however_slow_it_had_become(paced):
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * 40
    tried = _seconds(paced, 900)
    assert len(tried) == 41 and not paced.set()  # the first that is not refused closes it
    assert (live.net(), len(scalp_stops.PACE)) == (0, 0)


def test_pressed_on_that_position_the_next_price_is_tried_at_once_and_quick_again(paced):
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * HALF_AN_HOUR
    _seconds(paced, 400)  # by now a try every 30 seconds
    last = paced.clock.now
    assert _seconds(paced, 5) == []
    with exit_guard.EXITS.one("live", POSITION):  # his Exit, the terminal's Close, an alert's exit
        pass
    tried = _seconds(paced, 40)
    assert tried[:4] == [0, 3, 6, 9] and paced.clock.now - last == 45
    assert tried[-1] - tried[-2] == 10  # and slower again after half a minute of it


def test_one_refused_with_a_figure_that_moves_with_the_price_is_one_reason(paced):
    """Upstox names the margin that is missing: another sentence with every try, and the stop stayed at
    every 3 seconds for as long as the price stayed past it."""
    live = paced.world
    live.upstox.says = [
        refusal(f"You need Rs. {5234.5 + 7 * each:,.2f} more in your account")
        for each in range(HALF_AN_HOUR)
    ]
    tried = _seconds(paced, HALF_AN_HOUR)
    assert 80 <= len(tried) <= 90 and len(live.upstox.reads) <= 270, tried


def test_an_exit_asked_for_with_every_price_makes_it_no_quicker_than_3_seconds(paced):
    """A strategy's exit of the same position that is tried again and again. The stop read both of
    Upstox's books with every price."""
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * HALF_AN_HOUR
    tried = []
    for second in range(60):
        with exit_guard.EXITS.one("live", POSITION):
            pass
        tried += [second] * len(_seconds(paced, 1))
    assert tried == list(range(0, 60, 3))


def test_a_try_is_noted_before_the_next_may_begin(paced, monkeypatch):
    """Its own claim is counted as an exit asked for: noted a moment after the next try could begin, a
    price in that moment made the stop quick again."""
    monitor, noted = paced.monitor, []
    real = monitor._tried

    def tried(*of):
        noted.append(paced.key in monitor._exit_inflight)
        real(*of)

    monkeypatch.setattr(monitor, "_tried", tried)
    paced.world.upstox.says = [refusal("Insufficient funds")]
    _seconds(paced, 1)
    assert noted == [True] and paced.key not in monitor._exit_inflight


def test_exit_all_counts_for_every_position(paced):
    paced.world.upstox.says = [refusal("Insufficient funds")] * HALF_AN_HOUR
    _seconds(paced, 400)
    assert _seconds(paced, 5) == []
    with exit_guard.EXITS.every("live"):
        pass
    assert _seconds(paced, 2) == [0]


def test_another_reason_is_tried_every_3_seconds_again(paced):
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * 100
    _seconds(paced, 400)
    live.upstox.says = [refusal("The market is closed")] * 100
    tried = _seconds(
        paced, 60
    )  # the first of them comes at the slow pace, and tells the new reason
    assert [later - earlier for earlier, later in zip(tried[1:5], tried[2:6], strict=False)] == [
        3
    ] * 4


def test_a_new_stop_in_its_place_is_not_slowed_by_the_old_one(paced):
    live = paced.world
    live.upstox.says = [refusal("Insufficient funds")] * HALF_AN_HOUR
    _seconds(paced, 400)
    assert _seconds(paced, 5) == []
    paced.set_another(initial_sl=102.0, current_sl=102.0)  # he sets it again, at another price
    assert _seconds(paced, 8) == [0, 3, 6]


# -- the pace itself ---------------------------------------------------------------------------------------


def test_the_pace_by_how_long_one_reason_has_lasted():
    pace, stop = scalp_stops.Pace(), ("live", *POSITION)
    assert pace.pause(stop, 0.0, 0, 3.0) == 3.0  # nothing failed yet
    pace.tried(stop, "424: unconfirmed", 100.0, 0)
    paused = {
        after: pace.pause(stop, 100.0 + after, 0, 3.0) for after in (0, 29, 30, 299, 300, 1700)
    }
    assert paused == {0: 3.0, 29: 3.0, 30: 10.0, 299: 10.0, 300: 30.0, 1700: 3.0}  # then it is over


def test_a_hit_that_is_over_begins_quick_and_a_stop_that_is_done_is_forgotten():
    pace, stop = scalp_stops.Pace(), ("live", *POSITION)
    for at in range(0, 900, 30):
        pace.tried(stop, "400: refused", float(at), 0)
    assert pace.pause(stop, 880.0, 0, 3.0) == 30.0
    assert pace.pause(stop, 870.0 + scalp_stops.PACE_OVER_S + 1, 0, 3.0) == 3.0
    pace.tried(stop, None, 900.0, 0)
    assert len(pace) == 0
    pace.tried(stop, "400: refused", 1000.0, 0)
    pace.tried(("live", "NFO", "ANOTHER", "MIS"), None, 1000.0 + scalp_stops.PACE_OVER_S + 1, 0)
    assert len(pace) == 0  # one whose price went back is not kept either


def test_what_a_close_did_not_go_for_reads_the_same_from_try_to_try():
    held = (False, {"message": "An exit is on its way (since 10:00:01)", "why": "busy"}, 409)
    later = (False, {"message": "An exit is on its way (since 10:00:04)", "why": "busy"}, 409)
    refused = (False, {"message": "Insufficient funds"}, 400)
    assert scalp_stops.why_not(held) == scalp_stops.why_not(later) == "409: busy"
    assert scalp_stops.why_not(refused) == "400: Insufficient funds"
