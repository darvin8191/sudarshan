"""NIFTY's and BANKNIFTY's at-the-money IV on a day the closing record was not there for, worked out
from that day's closing prices (M9.25, D9). Pure.

The record (record.py) measures ``atm_iv`` at 15:25 from the feed: the mean of the ATM call's and put's
IV, of the nearest month-end expiry at least two sessions away. A day before the record was switched on is
worked out by the same rule from what Upstox still gives of it:

- **which expiry**: ``series_of``: ``record.monthly`` over the last expiry of each month. Upstox's list of
  expired expiries can begin, or end, in the middle, and a weekly expiry that only looks like its month's
  last would give another series: an expiry counts as its month's last when it falls in the month's last
  seven days, when it is listed today, or when its contracts say they are not weekly (``month_ends``).
- **which strike**: the one nearest the index's close, the lower of two as near (``options.atm``). One
  neither option of which traded that day is no strike of that day: the nearest of the strikes beside
  it stands in, as in the record, which follows the ATM strike and one on each side.
- **which IV**: OpenAlgo's own solver (``opengreeks.black76``, as services/option_greeks_service.py calls
  it) on the two closes, the forward by put-call parity at rate 0 (services/parity_forward.py's rule: a
  pair whose forward is more than 2% off the index, and what the time left can carry above it, is two
  prices of different moments, and gives nothing), the time whole days to the expiry over 365.

What comes out is no measurement: another moment (each option's close, not 15:25) and another way of
working it out than Upstox's. So its row says so (``record.CLOSE`` in ``iv_daily.source``), it never
takes the place of a measured one, and everything that shows a place in the year says how many of its
days are such.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import NamedTuple

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.screener import options, record
from sudarshan.screener.types import Why

DAYS_A_YEAR = 365
#: services/parity_forward.py's AGREEMENT and CARRY_PER_YEAR (a test holds the two together).
AGREEMENT, CARRY_PER_YEAR = 0.02, 0.10
#: An index's IV is never over 300%: a price that gives more is no price of that day (opengreeks answers
#: 5.0 for one past what it searches). It also keeps a fraction told from a figure in per cent, as the
#: Options page tells them (useRecordedIv.ts).
MOST_IV = 3.0


class Need(NamedTuple):
    """A day to work out: its session, the index's close (paise) and the expiry it is ranked on."""

    session: int
    spot: int
    expiry: date


# ---- which expiry -------------------------------------------------------------------------------
def last_week(expiry: date) -> bool:
    """Whether no later expiry of its month can be missing: a week on is the next month."""
    return (expiry + timedelta(days=7)).month != expiry.month


def month_ends(
    expired: Iterable[date], live: Iterable[date], weekly: Mapping[date, bool] | None = None
) -> tuple[dict[tuple[int, int], date], list[date]]:
    """Each month's last expiry, and those that only their contracts can say it of (``weekly``: what
    they said, True for a weekly one)."""
    listed, said = set(live), weekly or {}
    last: dict[tuple[int, int], date] = {}
    for expiry in sorted(listed | set(expired)):
        last[expiry.year, expiry.month] = expiry
    unsure = [e for e in last.values() if e not in listed and not last_week(e) and e not in said]
    known = {
        month: e for month, e in last.items()
        if e in listed or last_week(e) or said.get(e) is False
    }  # fmt: skip
    return known, unsure


def series_of(
    day: date, ends: Mapping[tuple[int, int], date], sessions_to: Callable[[date], int]
) -> date | None:
    """The expiry the record would have ranked ``day`` on; None when Upstox's list does not reach it
    (its own month's last expiry is not known, or the next month's when that is the one)."""
    if (day.year, day.month) not in ends:
        return None
    found = record.monthly(ends.values(), day, sessions_to)
    if found is None:
        return None
    months = (found.year - day.year) * 12 + found.month - day.month
    return found if months <= 1 else None


def counter(
    sessions: Sequence[int], is_trading_day: Callable[[date], bool], day: date
) -> Callable[[date], int]:
    """``sessions_to`` of a past day, as far as the monthly rule counts: the index's own sessions
    (YYYYMMDD, ascending), whose holidays no calendar file may hold any more, and the calendar after
    the last of them."""
    last = key_day(sessions[-1])
    own = day_key(day)

    def to(expiry: date) -> int:
        end = day_key(expiry)
        found = sum(1 for s in sessions if own < s <= end)
        cursor = max(last, day)
        while cursor < expiry and found < record.MONTHLY_MIN_SESSIONS:
            cursor += timedelta(days=1)
            found += bool(is_trading_day(cursor))
        return found

    return to


# ---- which strikes ------------------------------------------------------------------------------
def nearest(levels: Sequence[int], spot: int) -> list[int]:
    """The ATM strike of ``levels`` (paise, ascending; the lower of two as near), then the strikes
    beside it, the nearer first: the order they are asked for in."""
    if not levels:
        return []
    at = min(range(len(levels)), key=lambda i: (abs(levels[i] - spot), i))
    beside = [levels[i] for i in (at - 1, at + 1) if 0 <= i < len(levels)]
    return [levels[at], *sorted(beside, key=lambda k: (abs(k - spot), k))]


# ---- the IV -------------------------------------------------------------------------------------
def forward(strike: int, call: int, put: int, spot: int, years: float) -> float | None:
    """The forward in rupees a strike's call and put (paise) imply at rate 0; None when the index's
    close does not vouch for it."""
    implied = (strike + call - put) / 100
    premium, index = implied - spot / 100, spot / 100
    ceiling = (AGREEMENT + CARRY_PER_YEAR * max(years, 0.0)) * index
    return implied if -AGREEMENT * index <= premium <= ceiling else None


def implied(price: int, ahead: float, strike: int, years: float, flag: str) -> float | None:
    """One option's IV as a fraction (0.134), or None: a price under its intrinsic value, or one no
    volatility of an index gives."""
    from opengreeks import black76  # loaded by the first day worked out

    try:
        found = black76.implied_volatility(price / 100, ahead, strike / 100, 0.0, years, flag)
    except ValueError:
        return None
    return found if math.isfinite(found) and 0 < found <= MOST_IV else None


def closes_iv(
    underlying: str, need: Need, closes: Mapping[int, tuple[int | None, int | None]]
) -> float | Why:
    """The day's ATM IV as a fraction from ``closes``: strike (paise) to its call's and put's close
    that day (paise; None for one that did not trade), of the ATM strike and those beside it."""
    years = (need.expiry - key_day(need.session)).days / DAYS_A_YEAR
    strikes = []
    for strike, (call, put) in sorted(closes.items()):
        if call is None and put is None:
            continue
        ahead = None
        if call is not None and put is not None and years > 0:
            ahead = forward(strike, call, put, need.spot, years)
        ce, pe = (
            (None, None) if ahead is None
            else (implied(call, ahead, strike, years, "c"), implied(put, ahead, strike, years, "p"))
        )  # fmt: skip
        strikes.append(options.Strike(strike, ce_iv=ce, pe_iv=pe))
    return options.atm_iv(options.Chain(underlying, need.spot, tuple(strikes)))


def row_of(underlying: str, need: Need, iv: float | Why) -> dict:
    """The ``iv_daily`` row: the ATM IV alone, or why it has none, marked as worked out. The day's
    other figures (the nearest expiry's, PCR, max pain, India VIX) are not worked out."""
    known = not isinstance(iv, Why)
    return {
        "underlying": underlying, "session": need.session,
        "atm_iv": repr(float(iv)) if known else None, "expiry": day_key(need.expiry),
        "missed": None if known else f'{{"atm_iv": "{record.NO_PRICE}"}}', "source": record.CLOSE,
    }  # fmt: skip


__all__ = [
    "Need", "closes_iv", "counter", "forward", "implied", "last_week", "month_ends", "nearest",
    "row_of", "series_of",
]  # fmt: skip
