"""Time alerts (M10.2 type 9): at a clock time, the instrument's last price, its change on the day
and today's high and low. Pure, like the rest of the engine.

A time alert has no condition on the price (owner's decision A1). At its time it says the last
trade the gate let through, with that trade's own time, so nothing reads as newer than it is: the
price, the change from the previous close and today's high and low from the day candle (full mode).

    days       "trading": every day the segment trades; "expiry": the days the underlying's
               futures or options expire in the master contract (``Market.expiry_days``), or a
               contract's own expiry day (A2)
    judged     at its time plus CLOSE_CHECK_MS (5 s, the gate's arrival grace), on the last trade
               made before the time: the Book keeps the reading as it stood when the first trade
               at or after the time arrives, so a 09:20 range never holds a 09:20:01 trade
    special    the clock time is kept; a time outside that day's session is not sent, and the
    day        card says so (OUTSIDE_SESSION, A3)
    late       a time missed while market alerts were not running is sent up to 5 minutes late,
               marked late; after that it is not sent, and the card says so (TIME_MISSED, A4).
               After a start it waits, inside those 5 minutes, for the feed's first health and
               the instrument's first price
    set after  an alert set or edited after today's time (``Alert.since``) is due the next day
    withheld   ``Fire.blind``: the feed down (no figures), no trade today, a stock in its closing
               auction or a segment the exchange has not opened or has closed (its last trade
               only, with its time)

Its state is the engine's State: ``session`` and ``ref`` are the day and the moment last judged,
so a restart never sends a day twice; the fire's claim carries the version, so an edited time
may be sent again that day.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from sudarshan.alerts.market import clock
from sudarshan.alerts.market.clock import Market, Pause
from sudarshan.alerts.market.conditions import todays
from sudarshan.alerts.market.engine import CLOSE_CHECK_MS, Fire, Outcome, Reason, State, claim
from sudarshan.alerts.market.grain import PER_RUPEE, paise
from sudarshan.alerts.market.sessions import AUCTION, day_key, epoch_ms, key_day
from sudarshan.alerts.market.spec import ONCE, Alert

#: The card's notes: its time outside today's session (A3); not sent, market alerts were not
#: running then (A4); not sent within 5 minutes for another reason (no price after a start).
OUTSIDE_SESSION = "outside_session"
TIME_MISSED = "time_missed"
TIME_UNSENT = "time_unsent"
NOTES = frozenset({OUTSIDE_SESSION, TIME_MISSED, TIME_UNSENT})
#: Why figures are withheld (Fire.blind).
FEED_DOWN = clock.FEED_DOWN
NO_TRADE = "no_trade"
AUCTION_WINDOW = "auction"
HALTED = frozenset({clock.CLOSED_BY_EXCHANGE, clock.NOT_OPEN_YET})
#: Sent later than this after its time is late; later than MISSED_MS, not sent.
LATE_MS = 60_000
MISSED_MS = 5 * 60_000


class Reading(NamedTuple):
    """A key's last trade the gate let through, in paise, as a time alert says it."""

    session: int
    ltp: int
    ltt: int
    cp: int | None = None
    high: int | None = None
    low: int | None = None
    #: The closing auction's print.
    auction: bool = False


def reading_of(
    frame: Mapping, market: Market, segment: str, value: int, at: int, auction: bool = False,
    per: int = PER_RUPEE,
) -> Reading:  # fmt: skip
    """A frame's trade as a reading: its price and time, the previous close and today's high and
    low, from today's day candle only, widened to hold the trade itself."""
    ohlc = todays(frame, market, segment)
    high = low = None
    if ohlc is not None:
        high, low = paise(ohlc.get("high"), per), paise(ohlc.get("low"), per)
        high = None if high is None else max(high, value)
        low = None if low is None else min(low, value)
    return Reading(market.today, value, at, paise(frame.get("cp"), per), high, low, auction)


def planned(alert: Alert, market: Market) -> int | None:
    """Today's moment of the alert's time (epoch ms) when today is one of its days, whether or
    not it falls inside today's session; None when today is not one of its days."""
    if alert.grid not in market.sessions:
        return None
    if alert.params.get("days") == "expiry":
        if alert.expiry is not None:  # a contract: its own expiry day
            if day_key(alert.expiry) != market.today:
                return None
        elif market.today not in market.expiry_days.get(alert.symbol, ()):
            return None
    return epoch_ms(key_day(market.today), alert.cond.extra[0])


def judged(state: State, today: int, at: int) -> bool:
    return state.session == today and state.ref == at


def due(
    alert: Alert,
    state: State,
    now: int,
    market: Market,
    reading: Reading | None,
    *,
    heard: bool = True,
    printed: bool = False,
) -> Outcome | None:
    """What the clock decides for one Active time alert at ``now``; None: nothing yet.

    ``reading`` is the key's last trade before the time (or since, when none came after it),
    ``heard`` whether the Book has had a frame of the key since the alert came into it, and
    ``printed`` whether a closing-auction stock's print has come today."""
    at = planned(alert, market)
    if at is None or now < at + CLOSE_CHECK_MS or judged(state, market.today, at):
        return None
    done = _judged(state, market.today, at, now)
    if alert.since is not None and alert.since > at:
        return Outcome(alert.id, done)  # set or changed after today's time
    session = market.sessions[alert.grid]
    if not session.start <= at < session.end:
        return Outcome(alert.id, done, note=Reason(OUTSIDE_SESSION, at))
    cause = _cause(market.pauses, at)
    if now > at + MISSED_MS:
        return Outcome(alert.id, done, note=Reason(
            TIME_MISSED if cause == "service" else TIME_UNSENT, at))  # fmt: skip
    if reading is not None and reading.session != market.today:
        reading = None
    cls = alert.segment + AUCTION if alert.key in market.auction else alert.grid
    code = clock.status(market, cls, now, printed=printed)
    if code == clock.FEED_DOWN:
        if market.feed.heard_at is None:
            return None  # the feed not heard since a start: its first health comes in a moment
        blind = FEED_DOWN
    elif reading is None:
        if not heard:
            return None  # the instrument's first price after a start
        blind = NO_TRADE
    elif code == clock.CLOSING_AUCTION:
        blind = AUCTION_WINDOW
    else:
        blind = code if code in HALTED else None
    n = done.fires_session + 1
    more = {"due_at": at, "blind": blind, "version": alert.version,
            "late": (cause or "") if now > at + LATE_MS else None}  # fmt: skip
    value, when = 0, None
    if blind is None:
        value, when = reading.ltp, reading.ltt
        more |= {"base": reading.cp, "high": reading.high, "low": reading.low,
                 "auction": reading.auction}  # fmt: skip
    elif blind not in (FEED_DOWN, NO_TRADE):  # its last trade only, with its time
        when, more["price"] = reading.ltt, reading.ltp
    fire = Fire(alert.id, claim(alert, market.today, 0, n), market.today, 0, now, when, value, 0,
                0, n, **more)  # fmt: skip
    after = done._replace(last_fired_at=now, last_fired_candle=0, fires=done.fires + 1,
                          fires_session=n)  # fmt: skip
    if alert.frequency == ONCE:
        return Outcome(alert.id, after, fire, "stopped", Reason("fired_once", now))
    return Outcome(alert.id, after, fire)


def _judged(state: State, today: int, at: int, now: int) -> State:
    """Today's time judged: a new day's counts start at 0."""
    s = state
    if s.session != today:
        s = State(today, None, None, None, s.last_fired_at, None, s.fires, 0, 0)
    return s._replace(ref=at, seen_at=now)


def _cause(pauses: tuple[Pause, ...], at: int) -> str | None:
    """The cause of the pause in checking that held ``at``, if any."""
    for pause in pauses:
        if pause.start <= at and (pause.end is None or at < pause.end):
            return pause.cause
    return None
