"""The view-only chart of one symbol (M4.17): a day of candles or six months of daily ones, for a
member the owner switched charts on for. Prices only: no order, no position, no line of the
owner's is on it, and there is nothing on it to tap but the span and the candle size.

* **Both halves**: the switch is asked of this service's own rows and then of OpenAlgo's note
  (``partread.Noted``), though the chart reads nothing else of OpenAlgo's: a row in family.db
  alone opens no chart.
* **Which symbols**: one the member already sees (an index, a row of their books, of a list shared
  with them, of their own list), exactly what the socket lets them follow (``Dialect.visible``).
  Any other is "Not shared with you", known here or not.
* **History** comes through the price feed's request governor on this server (``GET
  127.0.0.1:5580/upstox/v3/historical-candle/...``): the address and the token this service already
  claims prices with, and the read-only Analytics Token behind them. Nothing here can reach the
  owner's daily token. While the governor is off (it ships off), or does not answer, the answer
  says so (``note``) and the phone says in words what is not shown.
* **Here**: this service makes one-minute candles of its own from the ticks of every symbol a phone
  follows, in memory, for the day. They are the whole chart while there is no history (from
  ``since``), and carry a history forward: while a symbol has been followed without a break since
  its last read candle, a phone that opens it again costs no new request.
* **Live**: the phone draws the last candle from the socket's own ticks. Nothing is polled.

A read is kept, one at a time for each symbol and span: the day's for ``DAY_KEEP_MS`` (or while the
ticks carry it on), the months' for an hour. A member opens at most ``CHARTS_A_MINUTE``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from array import array
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from sudarshan.autologin.schedule import IST
from sudarshan.feed.client_auth import auth_headers

from .contract import CHART_SPANS
from .errors import FamilyError, Invalid
from .feedlink import CLIENT, TOKEN_FILE
from .listener import Response
from .partread import Noted, Pace
from .switches import Switches

log = logging.getLogger("sudarshan.family")

KIND, REF = "chart", "prices"
MINUTE_MS, DAY_MS = 60_000, 86_400_000
#: A day of one-minute candles on the longest session (commodities, 09:00 to 23:55).
KEEP_MINUTES = 900
#: Six months of daily candles.
MONTHS_DAYS = 183
DAY_KEEP_MS, MONTHS_KEEP_MS = 30_000, 3_600_000
#: A read that failed is not made again for this long.
RETRY_MS = 15_000
READS_KEPT = 64
CHARTS_A_MINUTE = 20
#: The governor may hold a request while its share is in use; a phone waits 15 s in all.
TIMEOUT = httpx.Timeout(10.0, connect=1.0)
TOTAL_S = 12.0
MAX_BODY = 1 << 20
WARN_EVERY_S = 600.0
FIELDS = 5  # t, o, h, l, c
Columns = dict[str, list[Any]]


def ist_day(ms: int) -> date:
    return datetime.fromtimestamp(ms / 1000, UTC).astimezone(IST).date()


def _price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return round(float(value), 4) if math.isfinite(value) and value > 0 else None


def columns(rows: Iterable[tuple[int, float, float, float, float]]) -> Columns:
    """Candles as the contract's columns, oldest first (``t`` in epoch seconds)."""
    out: Columns = {"t": [], "o": [], "h": [], "l": [], "c": []}
    for at, o, h, low, c in rows:
        for name, value in zip("tohlc", (at // 1000, o, h, low, c), strict=True):
            out[name].append(value)
    return out


def candles_of(body: Any) -> list[tuple[int, float, float, float, float]]:
    """Upstox's candles (``[time, open, high, low, close, volume, open interest]``, newest first)
    as rows oldest first, one a start time; anything that is not a price is left out."""
    data = body.get("data") if isinstance(body, dict) else None
    found: dict[int, tuple[int, float, float, float, float]] = {}
    for row in (data.get("candles") if isinstance(data, dict) else None) or ():
        if not isinstance(row, list) or len(row) < FIELDS or not isinstance(row[0], str):
            continue
        try:
            at = datetime.fromisoformat(row[0])
        except ValueError:
            continue
        prices = [_price(value) for value in row[1:FIELDS]]
        if at.tzinfo is None or None in prices:
            continue
        ms = round(at.timestamp() * 1000)
        found[ms] = (ms, *prices)  # type: ignore[assignment]
    return [found[ms] for ms in sorted(found)]


class Bars:
    """One-minute candles of the symbols the service follows, made from its own ticks: today's
    only, in memory only, at most ``KEEP_MINUTES`` a symbol (40 bytes a candle)."""

    def __init__(self) -> None:
        self._bars: dict[str, array] = {}
        #: Since when each symbol has been followed without a break (epoch ms of its first tick).
        self._since: dict[str, int] = {}

    def tick(self, key: str, price: float, at: int) -> None:
        minute = at - at % MINUTE_MS
        bars = self._bars.get(key)
        if bars and ist_day(int(bars[-FIELDS])) != ist_day(at):
            if at < bars[-FIELDS]:
                return  # a tick of an earlier day, late: today's candles stay
            bars = None
            self._since.pop(key, None)
        if bars is None:
            bars = self._bars[key] = array("d")
        self._since.setdefault(key, at)
        if not bars or minute > bars[-FIELDS]:
            bars.extend((minute, price, price, price, price))
            if len(bars) > KEEP_MINUTES * FIELDS:
                del bars[:FIELDS]
        elif minute == bars[-FIELDS]:
            bars[-3] = max(bars[-3], price)
            bars[-2] = min(bars[-2], price)
            bars[-1] = price

    def followed(self, keys: frozenset[str]) -> None:
        """The feed's claim changed: a symbol it no longer has is no longer without a break."""
        for key in [k for k in self._since if k not in keys]:
            del self._since[key]

    def broken(self) -> None:
        """The feed lost its connection: ticks may be missing, so nothing is without a break."""
        self._since.clear()

    def since(self, key: str) -> int | None:
        return self._since.get(key)

    def rows(
        self, key: str, day: date, after: int = -1
    ) -> list[tuple[int, float, float, float, float]]:
        """The symbol's candles of ``day`` that start after ``after`` (epoch ms)."""
        bars = self._bars.get(key)
        if not bars or ist_day(int(bars[-FIELDS])) != day:
            return []
        return [(int(bars[i]), *bars[i + 1 : i + FIELDS]) for i in range(0, len(bars), FIELDS)
                if bars[i] > after]  # type: ignore[misc]  # fmt: skip

    def drop_before(self, day: date) -> None:
        for key in [k for k, b in self._bars.items() if b and ist_day(int(b[-FIELDS])) < day]:
            del self._bars[key]
            self._since.pop(key, None)

    def __len__(self) -> int:
        return len(self._bars)


@dataclass(frozen=True)
class Read:
    """One read of history: when, its candles, or why there are none (a ``CHART_NOTES``)."""

    at: int
    rows: tuple[tuple[int, float, float, float, float], ...] = ()
    note: str | None = None


class Charts:
    """The charts of the members: one per service, used from its one event loop."""

    def __init__(self, *, http: httpx.AsyncClient, feed_url: str, etc_dir: Path, symbols: Any,
                 dialect: Any, market: Any, switches: Switches, clock: Callable[[], int],
                 client: Any, pace: Pace | None = None,
                 monotonic: Callable[[], float] = time.monotonic):  # fmt: skip
        self.noted = Noted(client, words="chart_down", clock=clock, pace=pace)
        self.http, self.url, self.etc_dir = http, feed_url.rstrip("/"), etc_dir
        self.symbols, self.dialect, self.market = symbols, dialect, market
        self.switches, self.clock, self.mono = switches, clock, monotonic
        self.bars = Bars()
        self.counts = {"opened": 0, "reads": 0, "failed": 0}
        self._kept: dict[tuple[str, str, date], Read] = {}
        self._flights: dict[tuple[str, str, date], asyncio.Task] = {}
        self._asked: dict[int, deque[float]] = {}
        self._warned: dict[str, float] = {}
        self._day_ends = 0  # epoch ms: when the day the candles were last cleared for ends

    # ---- the feed link tells it ----
    def tick(self, key: str, data: Mapping[str, Any]) -> None:
        price, at = data.get("ltp"), data.get("timestamp")
        if isinstance(price, int | float) and type(at) is int:
            now = self.clock()
            if now >= self._day_ends:
                # A new day by the service's own clock: the candles of earlier days go now,
                # whether or not anybody opens a chart (a symbol nobody follows any more never
                # ticks again, so its own next tick would never clear it).
                today = ist_day(now)
                self.bars.drop_before(today)
                midnight = datetime(today.year, today.month, today.day, tzinfo=IST)
                self._day_ends = round((midnight + timedelta(days=1)).timestamp() * 1000)
            self.bars.tick(key, float(price), at)

    def forget(self, member_id: int) -> None:
        """The member's switches changed: OpenAlgo's note is asked again."""
        self.noted.forget(member_id)

    # ---- the day on the chart ----
    def _day(self, now: int) -> date | None:
        """The day a day's chart shows: today once its session has begun, else the last one."""
        span = self.market.span("positions", self.market.day_of(now))
        if span is not None and now >= span[0]:
            return self.market.day_of(now)
        ended = self.market.last_end("positions", now)
        return self.market.day_of(ended) if ended is not None else None

    # ---- history ----
    async def history(self, key: str, span: str, day: date) -> Read:
        """The symbol's history for ``span`` as kept, or read now; one read at a time."""
        which, now = (key, span, day), self.clock()
        kept = self._kept.get(which)
        if kept is not None and self._good(kept, which, now):
            return kept
        task = self._flights.get(which)
        if task is None or task.done():
            task = asyncio.ensure_future(self._read(which))
            self._flights[which] = task
            task.add_done_callback(lambda done, w=which: self._landed(w, done))
        return await asyncio.shield(task)

    def _good(self, kept: Read, which: tuple[str, str, date], now: int) -> bool:
        key, span, day = which
        age = now - kept.at
        if age < 0:
            return False
        if kept.note is not None:
            return age < RETRY_MS
        if span == "months":
            return age < MONTHS_KEEP_MS
        if age < DAY_KEEP_MS or day != ist_day(now):
            return True  # a day that is over does not change
        since = self.bars.since(key)
        last = kept.rows[-1][0] if kept.rows else None
        return since is not None and last is not None and since <= last + MINUTE_MS

    def _landed(self, which: tuple[str, str, date], task: asyncio.Task) -> None:
        if self._flights.get(which) is task:
            del self._flights[which]
        if not task.cancelled():
            task.exception()  # whoever waited has it

    async def _read(self, which: tuple[str, str, date]) -> Read:
        key, span, day = which
        name = quote(key, safe="")
        if span == "months":
            first = day - timedelta(days=MONTHS_DAYS)
            path = f"/v3/historical-candle/{name}/days/1/{day}/{first}"
        elif day == ist_day(self.clock()):
            path = f"/v3/historical-candle/intraday/{name}/minutes/1"
        else:
            path = f"/v3/historical-candle/{name}/minutes/1/{day}/{day}"
        body, note = await self.ask(path)
        rows = candles_of(body)
        if span == "day":
            rows = [row for row in rows if ist_day(row[0]) == day]
        made = Read(self.clock(), tuple(rows), note)
        self.counts["reads" if note is None else "failed"] += 1
        self._kept.pop(which, None)
        self._kept[which] = made
        while len(self._kept) > READS_KEPT:
            del self._kept[next(iter(self._kept))]
        return made

    async def ask(self, path: str) -> tuple[Any, str | None]:
        """One read through the governor: Upstox's answer, or why there is none."""
        headers = {"X-Sudarshan-Client": CLIENT, "X-Sudarshan-Priority": "interactive",
                   **auth_headers(TOKEN_FILE, self.etc_dir)}  # fmt: skip
        try:
            async with asyncio.timeout(TOTAL_S):
                async with self.http.stream("GET", f"{self.url}/upstox{path}", headers=headers,
                                            timeout=TIMEOUT) as answer:  # fmt: skip
                    if answer.status_code == 503 and answer.headers.get("X-Sudarshan-Reason") == "off":  # fmt: skip
                        return None, "history_off"
                    raw = bytearray()
                    async for chunk in answer.aiter_bytes():
                        raw += chunk
                        if len(raw) > MAX_BODY:
                            raise ValueError("a body past the limit")
                    if answer.status_code != 200:
                        self._warn("status", "price history for a family chart was refused (%d, %s)",
                                   answer.status_code, answer.headers.get("X-Sudarshan-Reason"))  # fmt: skip
                        return None, "history_down"
                    return json.loads(raw), None
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            self._warn("down", "price history for a family chart could not be read (%s)",
                       type(exc).__name__)  # fmt: skip
            return None, "history_down"

    def _warn(self, kind: str, text: str, *args: Any) -> None:
        now = self.mono()
        if now - self._warned.get(kind, -1e9) >= WARN_EVERY_S:
            self._warned[kind] = now
            log.warning(text, *args)

    # ---- the viewer route ----
    def _pace(self, member_id: int) -> None:
        now, asked = self.mono(), self._asked.setdefault(member_id, deque())
        while asked and now - asked[0] >= 60.0:
            asked.popleft()
        if len(asked) >= CHARTS_A_MINUTE:
            raise FamilyError("busy", "chart_busy")
        asked.append(now)

    async def _visible(self, member: Mapping[str, Any]) -> set[str]:
        member_id = int(member["id"])
        waiting = [s.ensure(member) for s in self.dialect.sources if not s.known(member_id)]
        if waiting:
            await asyncio.gather(*waiting, return_exceptions=True)
        return self.dialect.visible(member_id)

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member = session.member
        await self.switches.need(int(member["id"]), KIND, REF)
        span = args.get("span")
        if span not in CHART_SPANS:
            raise Invalid(field="span")
        self._pace(int(member["id"]))
        await self.noted.need(member, KIND, REF)
        visible = await self._visible(member)
        listing = self.symbols.get(args.get("symbol"), args.get("exchange"))
        if listing is None or listing.instrument_key not in visible:
            raise FamilyError("not_shared")  # one answer, whether the symbol is known here or not
        self.counts["opened"] += 1
        return Response.ok(await self.view(listing, span))

    async def view(self, listing: Any, span: str) -> dict[str, Any]:
        key, now = listing.instrument_key, self.clock()
        today = self.market.day_of(now)
        day = self._day(now) if span == "day" else today
        self.bars.drop_before(today)
        read = await self.history(key, span, day) if day is not None else Read(now)
        if span == "day" and day == today and not read.rows and read.note is None:
            # history answers and today has no candle yet (the pre-open): the last session's day
            before = self.market.last_end("positions", now)
            if before is not None and not self.bars.rows(key, today):
                day = self.market.day_of(before)
                read = await self.history(key, span, day)
        rows, since = list(read.rows), None
        if span == "day" and day is not None:
            # the ticks carry the history on, and are the whole chart where there is none
            more = self.bars.rows(key, day, after=rows[-1][0] if rows else -1)
            if more and not rows:
                since = more[0][0]
            rows += more
        source = "none" if not rows else "here" if since is not None else "history"
        return {"symbol": listing.symbol, "exchange": listing.exchange, "name": listing.name,
                "span": span, "minutes": 1 if span == "day" else 1440, "candles": columns(rows),
                "source": source, "since": since, "note": read.note, "at": now}  # fmt: skip

    async def close(self) -> None:
        from sudarshan.tasks import cancel_and_wait

        flights, self._flights = list(self._flights.values()), {}
        await cancel_and_wait(*flights)

    def health(self) -> dict[str, int]:
        return {**self.counts, "symbols": len(self.bars)}
