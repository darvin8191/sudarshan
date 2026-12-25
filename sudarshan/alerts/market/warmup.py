"""Reading the candles before now for the kinds that need them (M10.2 types 3 and 2b): which, when
and at what pace. ``past.read_of`` turns the rows into candles; the Book's ``Past`` keeps them.

They come from OpenAlgo's own history on this server, as the daily volumes do (history.py):

    POST 127.0.0.1:5000/api/v1/history {apikey, symbol, exchange, interval: "5m" | "15m" | "1h" |
                                        "D", start_date, end_date}

One read covers every alert on an instrument and a candle size:

- each trading day from 09:05, before the market opens: the sessions before today;
- for an alert set later, or a service that started again, at once: today's closed candles too;
- after a pause in checking ends: what traded inside it was not seen.

Never on a timer: between reads the ticks make the candles. The first minute after a candle's end
is waited out, so the history holds that candle whole. Reads go one a second, the daily volumes'
pace; one that fails is tried again after a growing wait (WAITS_S), and until one succeeds the
alert waits in words and never fires. Nothing is kept on disk.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime

from sudarshan.alerts.market.book import needs
from sudarshan.alerts.market.clock import ARRIVAL_GRACE_MS, Market, candle
from sudarshan.alerts.market.history import READ_FROM, NoAnswer, Pace, Unreadable
from sudarshan.alerts.market.past import Past, Read
from sudarshan.alerts.market.past import Unreadable as NotWhole
from sudarshan.alerts.market.spec import Alert
from sudarshan.autologin.schedule import IST

log = logging.getLogger("sudarshan.alerts.market")

#: OpenAlgo's name for each candle size (minutes; 0 the day).
INTERVALS = {5: "5m", 15: "15m", 60: "1h", 0: "D"}
#: A candle that ended less than this ago may not be whole in the history yet.
SETTLE_MS = 60_000
#: The wait after each failed read in a row; the last one repeats.
WAITS_S = (60.0, 120.0, 300.0, 300.0, 300.0, 600.0, 900.0, 1800.0)

Want = tuple[Alert, int, int]


class Warmup:
    """``reader(alert, minutes, count, now)`` returns a past.Read or raises Unreadable (history's
    or past's)."""

    def __init__(self, reader: Callable[..., Awaitable[Read]], past: Past, *,
                 pace: Pace | None = None,
                 monotonic: Callable[[], float] = time.monotonic):  # fmt: skip
        self.reader, self.past, self.pace = reader, past, pace or Pace()
        self._monotonic = monotonic
        #: (key, minutes) -> (the session, failed reads in a row, when it may be tried again).
        self._failed: dict[tuple[str, int], tuple[int, int, float]] = {}
        self.calls = 0

    def due(self, alerts: Iterable[Alert], market: Market, now: int) -> list[Want]:
        """(an alert on it, minutes, how many candles) for each instrument and size to read at
        ``now`` (epoch ms), the shortest candles first."""
        moment = datetime.fromtimestamp(now / 1000, IST)
        if (moment.hour, moment.minute) < READ_FROM:
            return []
        wanted: dict[tuple[str, int], Want] = {}
        for alert in alerts:
            need = needs(alert)
            if need is None:
                continue
            held = wanted.get((alert.key, need[0]))
            if held is None or held[2] < need[1]:
                wanted[(alert.key, need[0])] = (alert, *need)
        paused = bool(market.pauses) and market.pauses[-1].end is None
        found = [want for key, want in wanted.items() if self._now(key, want, market, now, paused)]
        return sorted(found, key=lambda want: (want[1] == 0, want[1], want[0].id))

    def _now(self, key: tuple[str, int], want: Want, market: Market, now: int, paused: bool) -> bool:
        alert, minutes, count = want
        grid = market.sessions.get(alert.segment)
        if grid is None or now >= (grid.close_until or grid.end) + ARRIVAL_GRACE_MS:
            return False  # nothing more is judged on it today
        read = self.past.read(*key)
        if read is not None and read.count >= count:
            if self.past.stamp(*key, alert.segment, market) is not None:
                return False
        failed = self._failed.get(key)
        if failed is not None and failed[0] == market.today and self._monotonic() < failed[2]:
            return False
        if minutes and grid.start <= now < grid.end:
            start = candle(grid, minutes, now)[1]
            if paused or (start > grid.start and now - start < SETTLE_MS):
                return False
        return True

    async def step(self, alerts: Callable[[], Iterable[Alert]], market: Callable[[], Market],
                   now: Callable[[], int]) -> tuple[list[str], list[tuple[str, str]]]:  # fmt: skip
        """Read what is due, one call a second: (the keys read, (key, why) for each that
        failed). What no alert needs any more is forgotten."""
        held, today = list(alerts()), market().today
        wanted = {(a.key, need[0]) for a in held if (need := needs(a)) is not None}
        self.past.prune(wanted)
        self._failed = {key: item for key, item in self._failed.items()
                        if item[0] == today and key in wanted}  # fmt: skip
        done, failed = [], []
        due = self.due(held, market(), now())
        for n, (alert, minutes, count) in enumerate(due):
            await self.pace.wait()
            self.calls += 1
            try:
                read = await self.reader(alert, minutes, count, now())
            except NoAnswer as exc:  # the rest would each wait as long: all wait
                for later, size, _ in due[n:]:
                    self._later((later.key, size), today)
                failed.append((alert.key, str(exc)))
                break
            except (Unreadable, NotWhole) as exc:
                self._later((alert.key, minutes), today)
                failed.append((alert.key, str(exc)))
                continue
            except Exception:  # one instrument's failed read, never the job's end
                log.exception("the earlier candles of one instrument could not be read")
                self._later((alert.key, minutes), today)
                failed.append((alert.key, "its history could not be read"))
                continue
            self._failed.pop((alert.key, minutes), None)
            ended = [pause.end for pause in market().pauses if pause.end is not None]
            self.past.give(alert.key, minutes, read, max(ended, default=0))
            done.append(alert.key)
        return done, failed

    def _later(self, key: tuple[str, int], today: int) -> None:
        tries = self._failed.get(key, (today, 0, 0.0))[1]
        wait = WAITS_S[min(tries, len(WAITS_S) - 1)]
        self._failed[key] = (today, tries + 1, self._monotonic() + wait)
