"""Today's day candle of the shares no screen follows tick by tick (M9.2 D4).

A screen on NIFTY 100, 200 or 500 checks once a day, after the close, on day and week candles. So
its shares are not claimed at the feed: 500 of them would take most of the instruments this service
may follow on the one Upstox connection, and all day their ticks would be made into candles nobody
reads. Their day is over when the screen checks: one call of the feed's REST governor, after the
hours in which history downloads wait, says what it was, for up to 500 shares at once
(``/v3/market-quote/quotes``). A share another screen follows is judged on its ticks, as ever.

``read`` is pure. What it uses of each share, as OpenAlgo's Upstox plugin and the portfolio read
the same answer (``broker/upstox/api/data.py``, ``sudarshan/portfolio/prices.py``):

    ohlc.open, high, low     the day's
    last_price               the close: after the closing auction, its price
    volume                   the day's running total
    prev_close_price         yesterday's close, unless the stored closes show that it is not
                             (``hold_against``: by the evening it may be today's own)
    last_trade_time          whether that day is today; else ``ohlc.ts``. A share that did not
                             trade today still shows its last day. When neither is given, a share
                             with volume counts as traded today (to confirm on the first live read)

``Closes`` keeps the answer for the session. When it does not come, the screens that need it wait
(``waits``): asked again every minute for PATIENCE_MS, then they are checked with "not checked" on
these shares and the reason. Switched off, nothing waits.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple

from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import day_key
from sudarshan.autologin.schedule import IST

from .history import basis
from .history import governor as gov
from .types import DAY, NO_CLOSE, Candle, Series, Why

log = logging.getLogger("sudarshan.screener")

#: Upstox's quote calls take at most 500 instruments.
MOST = 500
RETRY_MS = 60_000
#: How long the check after the close waits for these prices: from 16:05 to about 16:30.
PATIENCE_MS = 25 * 60_000
#: A split, a bonus or rights moves the previous close of a share or two of 500 on one day. When
#: more than one in ONE_IN differ from the stored close, and at least FEW, it is another day's.
FEW, ONE_IN = 3, 50
UNTRADED, LACKING, UNREAD, OFF, FAILED = "untraded", "lacking", "unread", "off", "failed"


class Close(NamedTuple):
    """One share's finished day, prices in paise."""

    o: int
    h: int
    low: int
    c: int
    v: int
    cp: int | None


def _session_of(value: Any) -> int | None:
    """The day (YYYYMMDD in India) of an epoch-ms time, a number or its digits; None for any
    other."""
    text = str(value) if value.__class__ in (int, str) else ""
    if not (text.isascii() and text.isdecimal() and len(text) == 13):
        return None
    return day_key(datetime.fromtimestamp(int(text) / 1000, IST).date())


def _volume(value: Any) -> int | None:
    kind = value.__class__
    whole = kind is int or (kind is float and value.is_integer())
    return int(value) if whole and value >= 0 else None


def _close(item: Mapping[str, Any], session: int) -> Close | None:
    """The share's day, or None when it did not trade in ``session``; ``ValueError`` when the
    answer lacks what a day candle needs."""
    ohlc = item.get("ohlc")
    if not isinstance(ohlc, dict):
        raise ValueError("no ohlc")
    day = _session_of(item.get("last_trade_time")) or _session_of(ohlc.get("ts"))
    volume = _volume(item.get("volume"))
    if day is not None and day != session:
        return None
    if volume is None:
        raise ValueError("no volume")
    if volume == 0:
        return None
    found = [paise(ohlc.get(name)) for name in ("open", "high", "low")]
    last = paise(item.get("last_price"))
    if last is None or None in found:
        raise ValueError("no price")
    opened, high, low = found
    if not low <= opened <= high:
        raise ValueError("not a candle")
    return Close(
        opened, max(high, last), min(low, last), last, volume, paise(item.get("prev_close_price"))
    )


def read(payload: Any, asked: Iterable[str], session: int) -> dict[str, Close | None]:
    """Each share asked for that the answer has: its day, or None when it did not trade today. A
    share with an unusable entry is left out, as one the answer lacks. ``ValueError``: the answer
    is not a quote answer at all."""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError("no data")
    wanted, out = set(asked), {}
    for item in data.values():
        key = item.get("instrument_token") if isinstance(item, dict) else None
        if key.__class__ is not str or key not in wanted:
            continue
        try:
            out[key] = _close(item, session)
        except ValueError:
            continue
    return out


def candle(close: Close, start: int, end: int, session: int) -> Series:
    """The finished day as the engine reads it."""
    row = Candle(start, end, session, close.o, close.h, close.low, close.c, close.v)
    return Series.of(DAY, [row])


class Closes:
    """The closing candles read today."""

    def __init__(self, ask: Callable[[Sequence[str]], Awaitable[Any]] | None = None):
        self._ask = ask
        self.session = 0
        self.found: dict[str, Close | None] = {}
        #: The shares an answer came for, whatever it held of them.
        self.answered: set[str] = set()
        #: Why there is no answer, for a share that has none.
        self.why = UNREAD
        self.requests = 0
        self._began = self._next = 0
        #: How many previous closes were not the stored ones, and whether that is too many.
        self.differ, self._another_day = 0, False

    def _day(self, session: int) -> None:
        if session != self.session:
            self.session, self.found, self.answered = session, {}, set()
            self.why, self._began, self._next = UNREAD, 0, 0
            self.differ, self._another_day = 0, False

    async def read(self, keys: Iterable[str], session: int, clock: Callable[[], int]) -> None:
        """Ask for the shares of ``keys`` nothing came for yet, unless one was just refused."""
        self._day(session)
        lacking = [k for k in dict.fromkeys(keys) if k not in self.answered]
        if not lacking or clock() < self._next:
            return
        self._began = self._began or clock()
        if self._ask is None:
            self.why = OFF
            return
        for at in range(0, len(lacking), MOST):
            asked = lacking[at : at + MOST]
            self.requests += 1
            try:
                got = read(await self._ask(asked), asked, session)
            except (gov.NoAnswer, ValueError) as exc:
                kind = getattr(exc, "kind", gov.BROKEN)
                self.why = OFF if kind == gov.OFF else FAILED
                self._next = clock() + max(RETRY_MS, getattr(exc, "retry_ms", 0))
                log.warning("today's closing prices of %d shares did not come: %s", len(asked), exc)
                return
            self.found |= got
            self.answered |= set(asked)
            log.info("today's closing prices came for %d of %d shares", len(got), len(asked))

    def hold_against(self, stored: Mapping[str, int]) -> None:
        """The previous closes of the answer against ``stored``, the closes held of the session
        before. When one share's differs it has split, and its earlier days are not used today
        (basis.py). When many differ at once they are another day's, today's own perhaps: the
        stored close takes their place, or every share that moved would be "Not checked", and one
        that opened away from its close would lose its earlier days for good."""
        both = [
            (close.cp, stored[key])
            for key, close in self.found.items()
            if close is not None and close.cp and key in stored
        ]
        differ = sum(not basis.same_close(cp, was) for cp, was in both)
        self.differ = max(self.differ, differ)
        if not self._another_day and differ >= FEW and differ * ONE_IN > len(both):
            self._another_day = True
            log.warning(
                "the previous close Upstox gives of %d of %d shares is not the stored one: it is "
                "another day's, and the stored close is used", differ, len(both),
            )  # fmt: skip
        if self._another_day:
            self.found = {
                key: close and close._replace(cp=stored.get(key))
                for key, close in self.found.items()
            }

    def waits(self, keys: Iterable[str], session: int, now: int) -> bool:
        """Whether a check that needs these shares should wait for a next try."""
        if session != self.session or not self._began or self.why == OFF:
            return False
        if now - self._began >= PATIENCE_MS:
            return False
        return any(key not in self.answered for key in keys)

    def of(self, key: str, session: int) -> Close | Why:
        """The share's day, or why there is none."""
        if session != self.session:
            return Why(NO_CLOSE, (UNREAD,))
        if key in self.found:
            close = self.found[key]
            return Why(NO_CLOSE, (UNTRADED,)) if close is None else close
        return Why(NO_CLOSE, (LACKING if key in self.answered else self.why,))

    def status(self) -> dict[str, Any]:
        """/health: how many shares' closing candles are here today, and how many of their
        previous closes were not the stored ones."""
        return {
            "session": self.session or None,
            "shares": len(self.answered),
            "candles": sum(close is not None for close in self.found.values()),
            "requests": self.requests,
            "previous_differs": self.differ,
        }


__all__ = ["Close", "Closes", "candle", "read"]
