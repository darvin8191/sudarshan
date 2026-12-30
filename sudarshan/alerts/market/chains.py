"""The option chains behind the put-call ratio and max pain alerts (M10.2, D9).

    OpenAlgo's master contract (openalgo.db, read-only) -> the nearest expiry's options of each index
      an Active alert is on -> the window nearest the money (strikes.py) -> its keys, claimed at the
      feed with the alerts' own (Book.legs) -> once a second its figures (``table``), which the
      engine judges (Book.on_tick)

Two alerts on one index share its window and its keys. The rows are read off the loop: when the first
alert on an index is Active, each morning, and again after 09:00, once the day's login has downloaded
the master; a read that fails, finds none or comes in the middle of a download is tried again every
5 minutes, and rows of the same day read before stay in use. No price is ever asked for: every figure is
from the feed's frames.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from sudarshan.alerts.market.chain import (
    FAILED,
    NO_INDEX,
    NO_LIST,
    REFUSED,
    UNREAD,
    Reading,
    Seen,
)
from sudarshan.alerts.market.days import MASTER_AT, MasterUnavailable
from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.sessions import day_key
from sudarshan.autologin.schedule import IST

log = logging.getLogger("sudarshan.alerts.market")

#: How long after a failed or empty read of an index's options they are read again.
RETRY_S = 300.0
#: The index's own price counts for this long (screener.chains.STALE_MS): it moves every second.
FRESH_MS = 120_000
#: The most one step counts as time not judged: the clock job steps every second.
MOST_PASSED_MS = 5_000


class ChainWatch:
    #: A reading of this watch, and its codes before the first one and after a failure (ivs.IvWatch, the
    #: watch of an index's own IV, has its own).
    READING, UNREAD, FAILED = Reading, UNREAD, FAILED

    def __init__(self, read_rows: Callable[[str], Any], spawn: Callable[[Any], None]):
        #: ``read_rows(symbol)``: the index's options in the master, blocking; MasterUnavailable.
        self._read_rows, self._spawn = read_rows, spawn
        #: Index -> what its chain says (chain.Reading), or the code of why it cannot be read; what
        #: ``Market.chains`` is. The same dict for good.
        self.table: dict[str, Reading | Waiting | str] = {}
        #: The options to claim at the feed.
        self.legs: frozenset[str] = frozenset()
        #: The feed would not take the options at the last ask.
        self.refused = False
        #: Alert id -> its index; index -> its own instrument key.
        self._alerts: dict[int, str] = {}
        self._keys: dict[str, str] = {}
        #: Index -> the strikes an alert's state brought back at the start.
        self._kept: dict[str, Seen] = {}
        #: Index -> (the day, whether after 09:00; its nearest expiry's options).
        self._rows: dict[str, tuple[tuple[date, bool], tuple]] = {}
        self._reading: set[str] = set()
        self._retry: dict[str, float] = {}
        self._windows: dict[str, Any] = {}
        #: Each option followed now -> since when, without a break: one that stays in the window as it
        #: moves with the index keeps its own.
        self._followed: dict[str, int] = {}
        #: Index -> how long today its chain could not be judged, in ms of its session with the price
        #: feed up (for /health).
        self.unjudged: dict[str, int] = {}
        self._stepped = 0
        self._day: date | None = None

    # ---- the alerts ------------------------------------------------------------------------
    def put(self, alert, seen: Seen | None = None) -> None:
        """An Active alert on a chain; ``seen``: the strikes its state holds, from market.db."""
        if self._alerts.get(alert.id, alert.symbol) != alert.symbol:
            self.drop(alert.id)  # an edit set it on another index
        self._alerts[alert.id] = alert.symbol
        self._keys[alert.symbol] = alert.key
        self.table.setdefault(alert.symbol, self.UNREAD)
        if seen is not None and alert.symbol not in self._windows:
            held = self._kept.get(alert.symbol)
            if held is None or held.session <= seen.session:
                self._kept[alert.symbol] = seen

    def drop(self, alert_id: int) -> None:
        symbol = self._alerts.pop(alert_id, None)
        if symbol is None or symbol in self._alerts.values():
            return
        for kept in (self._keys, self.table, self._kept, self._windows, self._retry, self._rows):
            kept.pop(symbol, None)
        self._gather()

    @property
    def keys(self) -> list[str]:
        """The instrument key of each index with an Active alert on its chain."""
        return list(self._keys.values())

    # ---- once a second -----------------------------------------------------------------------
    def step(self, now: int, sessions: Mapping, frames: Mapping[str, Mapping], since: int) -> None:
        """The windows and their figures at ``now``, for the indices inside their session.
        ``frames``: each followed key's latest; ``since``: when the price feed last paused."""
        moment = datetime.fromtimestamp(now / 1000, IST)
        today = moment.date()
        passed, self._stepped = min(max(0, now - self._stepped), MOST_PASSED_MS), now
        if today != self._day:  # yesterday's options are let go, and nothing of them is compared
            self._day = today
            for kept in (self._windows, self._retry, self._followed, self.unjudged):
                kept.clear()
            for symbol in self.table:
                self.table[symbol] = self.UNREAD
        stamp = (today, moment.hour * 60 + moment.minute >= MASTER_AT)
        for symbol, key in self._keys.items():
            self._refresh(symbol, stamp)
            session = sessions.get(key.partition("|")[0])
            if session is not None and session.start <= now < session.end:
                found = self.table[symbol] = self._one(symbol, frames, now, since, session.start)
                if found.__class__ is not self.READING:
                    self.unjudged[symbol] = self.unjudged.get(symbol, 0) + passed
        self._gather()

    def _one(self, symbol: str, frames, now: int, since: int, opens: int):
        rows = self._rows.get(symbol)
        if rows is None:
            return NO_LIST if symbol in self._retry else UNREAD
        from sudarshan.alerts.market import strikes  # loaded with the rows, off the loop

        spot = self._spot(symbol, frames, now, opens)
        if spot is None:
            return NO_INDEX
        window = self._windows.get(symbol)
        if window is None or strikes.outgrown(window, spot):
            kept = self._kept.pop(symbol, None) if window is None else None
            if kept is not None and kept.session != day_key(self._day):
                kept = None  # another day's strikes
            placed = strikes.place(rows[1], symbol, spot, self._day, kept)
            if placed is None:
                return NO_LIST
            if window is not None:
                placed = placed._replace(moved_at=now)
                log.info("the %s options followed for alerts moved from %s-%s to %s-%s", symbol,
                         window.low // 100, window.high // 100, placed.low // 100,
                         placed.high // 100)  # fmt: skip
            window = self._windows[symbol] = placed
        if self.refused:
            return REFUSED
        for leg in window.legs:
            self._followed.setdefault(leg.key, now)
        return strikes.read(window, frames, spot, now, since, self._followed)

    def _spot(self, symbol: str, frames, now: int, opens: int) -> int | None:
        """The index's own price (paise), when it is of this session and fresh."""
        frame = frames.get(self._keys[symbol]) or {}
        spot, made, heard = paise(frame.get("ltp")), frame.get("ltt"), frame.get("ts_recv")
        if made is None or made < opens or now - (heard or 0) > FRESH_MS:
            return None
        return spot

    def _gather(self) -> None:
        self.legs = frozenset() if self.refused else frozenset(
            leg.key for window in self._windows.values() for leg in window.legs)  # fmt: skip
        self._followed = {key: at for key, at in self._followed.items() if key in self.legs}

    def unjudged_minutes(self) -> dict[str, int]:
        """Of each index followed now: the whole minutes of today's session it could not be judged."""
        return {symbol: self.unjudged.get(symbol, 0) // 60_000 for symbol in self.table}

    def fail(self) -> None:
        """The figures could not be worked out at all: the cards say so."""
        for symbol in self.table:
            self.table[symbol] = self.FAILED

    def refuse(self, refused: bool) -> None:
        """The feed would not take the options (their keys are let go, so that every other alert's are
        claimed), or they are asked for again."""
        self.refused = refused
        self._gather()

    # ---- the master contract -------------------------------------------------------------------
    def _refresh(self, symbol: str, stamp: tuple[date, bool]) -> None:
        held = self._rows.get(symbol)
        if held is not None and held[0] == stamp or symbol in self._reading:
            return
        if held is not None and held[0][0] != stamp[0]:
            del self._rows[symbol]  # another day's: its nearest expiry may be over
        if time.monotonic() < self._retry.get(symbol, 0.0):
            return
        self._reading.add(symbol)
        self._spawn(self._load(symbol, stamp))

    def _listed(self, symbol: str, today: date) -> tuple:
        """The options to follow some of, from the master contract; blocking."""
        from sudarshan.alerts.market import strikes  # the screener's modules, off the loop

        return strikes.nearest(self._read_rows(symbol), symbol, today)

    async def _load(self, symbol: str, stamp: tuple[date, bool]) -> None:
        try:
            rows = await asyncio.to_thread(self._listed, symbol, stamp[0])
        except MasterUnavailable:
            rows = ()
        except Exception:  # one index's read, tried again as the others are, never once a second
            log.exception("%s's options could not be read", symbol)
            rows = ()
        finally:
            self._reading.discard(symbol)
        if symbol not in self._keys or stamp[0] != self._day:
            return
        if not rows:
            self._retry[symbol] = time.monotonic() + RETRY_S
            log.warning("%s's options could not be read from OpenAlgo's master contract; they are "
                        "read again in 5 minutes", symbol)  # fmt: skip
            return
        self._retry.pop(symbol, None)
        self._rows[symbol] = (stamp, rows)
