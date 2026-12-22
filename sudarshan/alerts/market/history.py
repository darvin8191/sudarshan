"""The earlier sessions' daily volumes for a day's-volume alert (M10.2 type 4, volume.py).

No tick carries them, so the runtime reads them from OpenAlgo's own history on this server, with
the owner's API key as OpenAlgo's own functions read it (owner.py; never kept anywhere else):

    POST 127.0.0.1:5000/api/v1/history {apikey, symbol, exchange, interval: "D", start_date,
                                        end_date}
      -> {status: "success", data: [{timestamp (epoch s), open, high, low, close, volume}, ...]}

Only complete sessions count: a row dated today (its timestamp's IST date) is left out, so the
day's own volume so far is never in its own average. ``Daily`` decides which instruments need a
read now: from 09:05 on a trading day, each instrument with such an alert once a session, at most
one call a second; an alert set later in the day on an instrument not read yet is read then. A
read that fails is tried again after five minutes, and until one succeeds the alert waits in
words and never fires. Nothing is kept on disk: a service that starts again reads again.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, datetime, timedelta

import httpx

from sudarshan.alerts import loopback
from sudarshan.alerts.market import volume
from sudarshan.alerts.market.spec import Alert
from sudarshan.autologin.schedule import IST

log = logging.getLogger(__name__)

PATH = "/api/v1/history"
TIMEOUT_S = 20.0
#: At most one call a second.
PACE_S = 1.0
#: A read that failed is tried again after this long.
RETRY_S = 300.0
#: Nothing is read before this time of day (hour, minute, IST).
READ_FROM = (9, 5)
#: Calendar days asked for: enough for the longest average over holidays and weekends.
SPAN_DAYS = volume.DAYS_RANGE[1] * 2 + 20


class Unreadable(Exception):
    """The history could not be read; ``str()`` says why, in words for the journal."""


class NoAnswer(Unreadable):
    """OpenAlgo did not answer at all: the round ends there (the next would wait as long)."""


def volumes(rows, today: date) -> tuple[int, ...]:
    """The daily volumes of the complete sessions before ``today``, oldest first, from the
    route's rows. Unreadable when the rows are not what the route sends."""
    if not isinstance(rows, list):
        raise Unreadable("OpenAlgo's history came back in an unexpected shape")
    found: dict[date, int] = {}
    for row in rows:
        stamp = row.get("timestamp") if isinstance(row, dict) else None
        traded = row.get("volume") if isinstance(row, dict) else None
        if isinstance(stamp, bool) or not isinstance(stamp, int | float) or stamp != stamp:
            raise Unreadable("a history row has no date")
        if (isinstance(traded, bool) or not isinstance(traded, int | float)
                or not 0 <= traded < math.inf):  # fmt: skip
            raise Unreadable("a history row has no volume")
        try:
            day = datetime.fromtimestamp(stamp, IST).date()
        except (OverflowError, ValueError, OSError):  # not a time in seconds (review M1)
            raise Unreadable("a history row has a date that cannot be read") from None
        if day < today:
            found[day] = round(traded)
    if not found:  # a success with no earlier session is a failed read, tried again (L1)
        raise Unreadable("OpenAlgo's history has no earlier session")
    return tuple(found[day] for day in sorted(found))


async def read(client: httpx.AsyncClient, base_url: str, api_key: str, symbol: str, exchange: str,
               today: date) -> tuple[int, ...]:  # fmt: skip
    """One instrument's earlier daily volumes. Raises Unreadable."""
    found = await rows(client, base_url, api_key, symbol, exchange, "D",
                       today - timedelta(days=SPAN_DAYS), today - timedelta(days=1))  # fmt: skip
    return volumes(found, today)


async def rows(client: httpx.AsyncClient, base_url: str, api_key: str, symbol: str, exchange: str,
               interval: str, start: date, end: date):  # fmt: skip
    """The route's rows as they came, both days included. Raises Unreadable."""
    url = base_url.rstrip("/") + PATH
    refused = loopback.refusal(url)
    if refused:
        raise Unreadable(f"the API key is not sent: {refused}")
    body = {"apikey": api_key, "symbol": symbol, "exchange": exchange, "interval": interval,
            "start_date": start.isoformat(), "end_date": end.isoformat()}  # fmt: skip
    try:
        answer = await client.post(url, json=body, timeout=TIMEOUT_S)
        payload = answer.json()
    except httpx.HTTPError:
        raise NoAnswer("OpenAlgo did not answer") from None
    except ValueError:
        raise Unreadable("OpenAlgo answered without the history") from None
    if answer.status_code != 200 or not isinstance(payload, dict) or payload.get(
            "status") != "success":  # fmt: skip
        raise Unreadable("OpenAlgo answered without the history")
    return payload.get("data")


class Pace:
    """At most one call per ``gap_s``: ``wait`` returns when the next one may start."""

    def __init__(self, gap_s: float = PACE_S, *, monotonic: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable] = asyncio.sleep):  # fmt: skip
        self.gap_s, self._monotonic, self._sleep = gap_s, monotonic, sleep
        self._free_at = 0.0

    async def wait(self) -> None:
        delay = self._free_at - self._monotonic()
        if delay > 0:
            await self._sleep(delay)
        self._free_at = max(self._monotonic(), self._free_at) + self.gap_s


class Daily:
    """Which instruments are read, when, and what was read: one read per instrument and session.

    ``reader(alert, today)`` returns the volumes or raises Unreadable; ``have(key, session)``
    says whether the Book holds them and ``give(key, session, volumes)`` hands them over.
    """

    def __init__(self, reader, have, give, *, pace: Pace | None = None,
                 monotonic: Callable[[], float] = time.monotonic):  # fmt: skip
        self.reader, self.have, self.give = reader, have, give
        self.pace = pace or Pace()
        self._monotonic = monotonic
        #: Instrument key -> (the session, when it may be tried again) after a failed read.
        self._failed: dict[str, tuple[int, float]] = {}
        self.calls = 0

    def due(self, alerts: Iterable[Alert], session: int, now: datetime) -> list[Alert]:
        """One Active day's-volume alert per instrument still to read for ``session``
        (YYYYMMDD) at ``now`` (IST); none before 09:05."""
        if (now.hour, now.minute) < READ_FROM:
            return []
        found: dict[str, Alert] = {}
        for alert in alerts:
            if alert.kind != "volume" or alert.cond.extra[0] != volume.DAY or alert.key in found:
                continue
            failed = self._failed.get(alert.key)
            waiting = failed is not None and failed[0] == session and self._monotonic() < failed[1]
            if not waiting and not self.have(alert.key, session):
                found[alert.key] = alert
        return list(found.values())

    async def step(self, alerts: Iterable[Alert], today: date, session: int,
                   now: datetime) -> tuple[list[str], list[tuple[str, str]]]:  # fmt: skip
        """Read what is due, one call a second: (the keys read, (key, why) for each that
        failed)."""
        read_keys, failed = [], []
        alerts = list(alerts)
        held = {alert.key for alert in alerts}  # an instrument no alert is on, or an earlier
        self._failed = {key: item for key, item in self._failed.items()  # session, is forgotten
                        if item[0] == session and key in held}  # fmt: skip
        due = self.due(alerts, session, now)
        for at, alert in enumerate(due):
            await self.pace.wait()
            self.calls += 1
            try:
                found = await self.reader(alert, today)
            except NoAnswer as exc:  # the rest would each wait as long: all wait 5 minutes (L2)
                again = self._monotonic() + RETRY_S
                self._failed.update((later.key, (session, again)) for later in due[at:])
                failed.append((alert.key, str(exc)))
                break
            except Unreadable as exc:
                self._failed[alert.key] = (session, self._monotonic() + RETRY_S)
                failed.append((alert.key, str(exc)))
                continue
            except Exception:  # one instrument's failed read, never the job's end (review M1)
                log.exception("the earlier sessions' volume of one instrument could not be read")
                self._failed[alert.key] = (session, self._monotonic() + RETRY_S)
                failed.append((alert.key, "its history could not be read"))
                continue
            self._failed.pop(alert.key, None)
            self.give(alert.key, session, found)
            read_keys.append(alert.key)
        return read_keys, failed
