"""The nightly job that fills NIFTY's and BANKNIFTY's past in the closing record (M9.25, D9).

    the switch   the feed's request governor (SUDARSHAN_FEED_REST), asked before each pass. It works
                 with the screener on, and with the day's record alone (service.py): what it fills is
                 the record's table, ``iv_daily``.
    when         slots.py: the evening, the morning and closed days. In the evening up to the session
                 before today, so Upstox has had a night to publish each day; today's own IV is the
                 record's to measure.
    what         each of the last YEAR sessions the table holds no row of, by iv_past.py's rule. A day
                 with a row is left alone, measured or not: a day whose IV could not be measured at
                 15:25 keeps its reason.
    how          the index's day candles, the expired expiries, then the newest expiry first: its
                 contracts, and for each strike that was at the money the call's and the put's day
                 candles, once for all the days they are needed for. One request at a time, PACE_S
                 apart, HALF_HOUR_MOST in any half hour, all ``bulk``.
    a restart    each strike's days are in the store before the next strike is asked for: the pass
                 begins again and finds them held.
    failures     the way there closed (governor.WHOLE): the pass rests and goes on. One request that
                 gave nothing: its days wait for the next pass, half an hour later, and are never
                 written as "no IV"; MISSES_MAX in a row end the pass. PASSES_MOST passes a slot, and
                 what is left waits for the next one.

How far back it reaches is Upstox's to say: a session whose month's expiries are not on its list is out of
reach, and is counted so in /health.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.autologin.schedule import IST
from sudarshan.feed.rest import MarketHours
from sudarshan.screener import record, universe
from sudarshan.screener.store import OWNER, StoreError
from sudarshan.screener.types import Why

from . import days as past_days
from . import expired as gone
from . import governor as gov
from . import iv_past, iv_rows
from .slots import previous_session, slot_at

log = logging.getLogger("sudarshan.screener.history")

#: Sessions a rank is worked on (kinds/vix_rank.py), and the calendar days that hold them.
YEAR, SPAN_DAYS = 252, 400
PACE_S = 0.6
#: Of the 600 the governor gives this service for each Upstox API in half an hour.
HALF_HOUR_MS, HALF_HOUR_MOST = 30 * 60_000, 500
IDLE_S = 20.0
#: How long until a pass that could not do everything begins again.
AGAIN_MS = 30 * 60_000
#: Passes for one session that ended with something left; what is still left waits for the next one.
PASSES_MOST = 4
MISSES_MAX = 4
REST_MS = 10 * 60_000
QUIET_MAX_MS = 30 * 60_000
#: Where the options of the recorded indices are listed.
EXCHANGE = "NFO"


def listed_of(rows: Iterable[Any], today: date) -> dict[str, dict[date, gone.Contracts]]:
    """The recorded indices' options listed today, by underlying and expiry."""
    found: dict[str, dict[date, dict[int, list[str | None]]]] = {}
    for row in rows:
        if row.underlying not in record.UNDERLYINGS or not row.strike or row.expiry is None:
            continue
        if row.expiry >= today:
            strikes = found.setdefault(row.underlying, {}).setdefault(row.expiry, {})
            strikes.setdefault(row.strike, [None, None])[gone.KINDS.index(row.kind)] = row.key
    return {
        name: {day: gone.Contracts({k: (call, put) for k, (call, put) in legs.items()})
               for day, legs in days.items()}
        for name, days in found.items()
    }  # fmt: skip


#: A strike's days: session to its call's and its put's close (paise; None: that one did not trade).
Traded = dict[int, tuple[int | None, int | None]]


class Pass(NamedTuple):
    """One index in one pass."""

    underlying: str
    key: str
    #: When the slot ends (epoch ms).
    ends: int
    #: The index's closes (paise) by session, and the sessions in order.
    index: Mapping[int, int]
    sessions: Sequence[int]
    #: Its options listed today, by expiry.
    live: Mapping[date, gone.Contracts]
    #: Its counts for /health.
    found: dict[str, int]


class Over(Exception):
    """The slot ended in the middle of a pass; the next one goes on."""


class Missed(Exception):
    """One request gave nothing to use: its days wait for the next pass."""


class Unwell(Exception):
    """So many requests in a row gave nothing that this pass asks for no more."""


class PastIv:
    """The job's state: the pass, its pace and its rests."""

    def __init__(
        self,
        store: Any,
        governor: gov.Governor,
        *,
        calendar: Any,
        hours: Any,
        clock: Callable[[], int],
        master: Any = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.store, self.governor = store, governor
        self.calendar, self.hours, self.clock = calendar, hours, clock
        self.master, self._sleep = master, sleep
        self.requests = 0
        #: What a pass has read already, kept while it is for the same session.
        self._read: dict[tuple, Any] = {}
        self._target: int | None = None
        self._done: int | None = None
        self._passes = 0
        self._quiet_until = 0
        self._misses = 0
        self._sent: deque[int] = deque()
        self._said: str | None = None
        self._state, self._first = "waiting", True
        #: Underlying -> its counts after the last pass (/health).
        self.facts: dict[str, dict[str, int]] = {}

    async def aclose(self) -> None:
        await self.governor.aclose()

    @property
    def filling(self) -> bool:
        """Whether more days are to be had: false once a pass has read what Upstox gives, or while the
        governor is off."""
        return self._state in ("waiting", "reading", "resting")

    # ---- one step --------------------------------------------------------------------------------
    async def step(self) -> float:
        """A pass when one is due; the seconds until the next look."""
        now = self.clock()
        if self._first:  # what is said before the first slot: whether there will be a pass at all
            self._first = False
            if await self.governor.switched_on() is False:
                self._state = "off"
        slot = slot_at(now, self.calendar, self.hours)
        if slot is None or now < self._quiet_until:
            return IDLE_S
        today = datetime.fromtimestamp(now / 1000, IST).date()
        target = slot.target if slot.final else previous_session(self.calendar, today)
        if target is None or target == self._done:
            return IDLE_S
        if target != self._target:
            self._target, self._read, self._passes = target, {}, 0
        if self._passes >= PASSES_MOST:  # what is left waits for the next session's
            self._done, self._read, self._state = target, {}, "part"
            return IDLE_S
        if not await self.governor.switched_on():
            self._state, self._quiet_until = "off", now + gov.RETRY_MS
            return IDLE_S
        self._state, whole = "reading", True
        self._passes += 1
        try:
            for underlying in record.UNDERLYINGS:
                whole &= await self._fill(underlying, target, slot.ends)
        except Over:
            self._state = "waiting"
            return IDLE_S
        except gov.NoAnswer as exc:
            self._passes -= 1  # it goes on where it stopped
            self._rest(exc)
            return IDLE_S
        except Unwell:
            whole = False
        self._state = "done" if whole else "waiting"
        if whole:
            self._done, self._read = target, {}
        else:
            self._quiet_until = self.clock() + AGAIN_MS
        return IDLE_S

    async def _fill(self, underlying: str, target: int, ends: int) -> bool:
        """One index's missing days; whether everything Upstox gives of them is in the store."""
        key = await self._index_key(underlying)
        if key is None:
            return False
        try:
            index = await self._once(("index", underlying), ends, lambda: self._index(key, target))
        except Missed:
            return False
        sessions = sorted(index)
        whole = sessions[-1] == target
        if not whole:  # Upstox had not published the last one: read again in the next pass
            del self._read["index", underlying]
        held = await self.store.aread(OWNER, lambda tx: iv_rows.held(tx, underlying))
        year = sessions[-YEAR:]
        missing = [session for session in year if session not in held]
        found = {"held": len(year) - len(missing), "out_of_reach": 0, "failed": 0}
        self.facts[underlying] = found
        if not missing:
            return whole
        try:
            expired = await self._once(("expiries", underlying), ends, lambda: self._expiries(key))
        except Missed:
            expired, whole = [], False
        listed = await self._listed()
        whole = whole and listed is not None
        of = Pass(underlying, key, ends, index, sessions, (listed or {}).get(underlying, {}), found)
        needs, unsure = await self._needs(of, missing, expired)
        found["out_of_reach"] = len(missing) - sum(map(len, needs.values()))
        for expiry in sorted(needs, reverse=True):
            try:
                await self._expiry(of, expiry, needs[expiry])
            except Missed:
                found["failed"] += len(needs[expiry])
        return whole and not found["failed"] and not unsure

    # ---- what is needed ----------------------------------------------------------------------------
    async def _needs(
        self, of: Pass, missing: Sequence[int], expired: Sequence[date]
    ) -> tuple[dict[date, list[iv_past.Need]], bool]:
        """The missing days by the expiry each is worked out on; and whether an expiry could not be
        told for certain to be its month's last."""
        first = key_day(missing[0]).replace(day=1)
        expired = [expiry for expiry in expired if expiry >= first]
        ends, unsure = iv_past.month_ends(expired, of.live)
        if unsure:
            # moved ahead of a holiday, or a weekly one while the last is not listed yet: they say which
            weekly: dict[date, bool] = {}
            for expiry in unsure:
                with contextlib.suppress(Missed):
                    said = (await self._contracts(of, expiry)).weekly
                    if said is not None:
                        weekly[expiry] = said
            ends, unsure = iv_past.month_ends(expired, of.live, weekly)
        needs: dict[date, list[iv_past.Need]] = {}
        for session in missing:
            day = key_day(session)
            away = iv_past.counter(of.sessions, self.calendar.is_trading_day, day)
            expiry = iv_past.series_of(day, ends, away)
            if expiry is not None:
                needs.setdefault(expiry, []).append(
                    iv_past.Need(session, of.index[session], expiry)
                )
        return needs, bool(unsure)

    # ---- one expiry ----------------------------------------------------------------------------------
    async def _expiry(self, of: Pass, expiry: date, needs: Sequence[iv_past.Need]) -> None:
        """The days of one expiry, strike by strike; each strike's are written before the next is
        asked for."""
        over = expiry not in of.live
        listed = await self._contracts(of, expiry) if over else of.live[expiry]
        span = (key_day(min(n.session for n in needs)), key_day(max(n.session for n in needs)))
        order = {need: iv_past.nearest(listed.levels, need.spot) for need in needs}
        tried: dict[iv_past.Need, int] = dict.fromkeys(needs, 0)
        traded: dict[int, Traded] = {}
        wanted: dict[int, list[iv_past.Need]] = {}
        for need in needs:
            wanted.setdefault(order[need][0], []).append(need)
        while wanted:
            strike = min(wanted)
            asking = wanted.pop(strike)
            if strike not in traded:
                try:
                    traded[strike] = await self._pair(of, listed.legs[strike], over, span)
                except Missed:
                    of.found["failed"] += len(asking)
                    continue
            rows = []
            for need in asking:
                tried[need] += 1
                if need.session not in traded[strike] and tried[need] < len(order[need]):
                    # neither option traded that day: the strike beside it stands in
                    wanted.setdefault(order[need][tried[need]], []).append(need)
                    continue
                closes = {
                    k: traded[k][need.session]
                    for k in order[need][: tried[need]]
                    if need.session in traded[k]
                }
                iv = iv_past.closes_iv(of.underlying, need, closes)
                if isinstance(iv, Why):
                    log.info("%s on %d: its closes give no IV", of.underlying, need.session)
                rows.append(iv_past.row_of(of.underlying, need, iv))
            if rows:
                of.found["held"] += await self.store.awrite(
                    OWNER, lambda tx, rows=rows: iv_rows.fill(tx, rows)
                )

    async def _pair(
        self, of: Pass, keys: tuple[str | None, str | None], over: bool, span: tuple[date, date]
    ) -> Traded:
        """A strike's days; one that neither option traded in is not there."""
        closes: list[dict[int, int]] = []
        for key in keys:
            if key is None:
                closes.append({})
                continue
            ask = self.governor.expired_days if over else self.governor.days

            async def read(key=key, ask=ask) -> dict[int, int]:
                days = self._days(await ask(key, *span), False, day_key(span[1]))
                return {day.session: day.c for day in days}

            closes.append(await self._request(of.ends, read))
        call, put = closes
        return {session: (call.get(session), put.get(session)) for session in {*call, *put}}

    # ---- what a pass reads once -----------------------------------------------------------------------
    async def _once(self, what: tuple, ends: int, read: Callable[[], Awaitable[Any]]) -> Any:
        if what not in self._read:
            self._read[what] = await self._request(ends, read)
        return self._read[what]

    async def _index(self, key: str, target: int) -> dict[int, int]:
        """The index's closes (paise) by session, up to ``target``."""
        last = key_day(target)
        payload = await self.governor.days(key, last - timedelta(days=SPAN_DAYS), last)
        found = {day.session: day.c for day in self._days(payload, True, target)}
        if not found:
            raise past_days.Unusable("the index has no candle")
        return found

    async def _expiries(self, key: str) -> list[date]:
        return gone.expiries(await self.governor.expired_expiries(key))

    async def _contracts(self, of: Pass, expiry: date) -> gone.Contracts:
        async def read() -> gone.Contracts:
            return gone.contracts(await self.governor.expired_contracts(of.key, expiry), expiry)

        return await self._once(("contracts", of.underlying, expiry), of.ends, read)

    @staticmethod
    def _days(payload: Any, index: bool, through: int) -> tuple[past_days.Day, ...]:
        return past_days.read(payload, index=index, through=through, keep=past_days.KEEP_SESSIONS)

    async def _index_key(self, underlying: str) -> str | None:
        rows = await self._master(lambda master: master.rows("NSE_INDEX"))
        return next((row.key for row in rows or () if row.symbol == underlying), None)

    async def _listed(self) -> Mapping[str, Mapping[date, gone.Contracts]] | None:
        """Underlying -> its options listed today by expiry, from the master contract; None while that
        is not whole. Read once a pass's session: it is the largest table there is."""
        if ("listed",) not in self._read:
            today = datetime.fromtimestamp(self.clock() / 1000, IST).date()
            found = await self._master(
                lambda master: listed_of(master.rows(EXCHANGE, ["CE", "PE"]), today)
            )
            if not found:
                return None
            self._read["listed",] = found
        return self._read["listed",]

    async def _master(self, read: Callable[[Any], Any]) -> Any:
        """OpenAlgo's master contract, off the loop; None while it cannot be had or is downloading."""
        if self.master is None:
            return None

        def whole():
            said = self.master.download()
            if said is not None and said[0] != "success":
                raise universe.MasterUnavailable
            return read(self.master)

        try:
            return await asyncio.to_thread(whole)
        except universe.MasterUnavailable:
            return None

    # ---- one request ------------------------------------------------------------------------------------
    async def _request(self, ends: int, read: Callable[[], Awaitable[Any]]) -> Any:
        """``read`` in its turn. ``Missed``: it gave nothing for what it asked; ``NoAnswer``: the way
        there is closed; ``Over``: the slot is."""
        while (full := self._full_ms()) > 0:
            if self.clock() + full >= ends:
                raise Over
            await self._sleep(min(full / 1000, IDLE_S))
        if self.clock() >= ends:
            raise Over
        self.requests += 1
        self._sent.append(self.clock())
        try:
            found = await read()
        except gov.NoAnswer as exc:
            if exc.whole:
                raise
            await self._miss(exc)
            raise Missed from None
        except past_days.Unusable as exc:
            await self._miss(gov.NoAnswer(gov.BROKEN, str(exc)))
            raise Missed from None
        self._misses, self._said = 0, None
        await self._sleep(PACE_S)
        return found

    def _full_ms(self) -> int:
        now = self.clock()
        while self._sent and now - self._sent[0] >= HALF_HOUR_MS:
            self._sent.popleft()
        return 0 if len(self._sent) < HALF_HOUR_MOST else self._sent[0] + HALF_HOUR_MS - now

    async def _miss(self, exc: gov.NoAnswer) -> None:
        self._misses += 1
        log.info("a request for past days' IV gave nothing: %s", exc)
        if self._misses >= MISSES_MAX:
            self._misses = 0
            raise Unwell
        await self._sleep(PACE_S)

    def _rest(self, exc: gov.NoAnswer) -> None:
        least = {gov.TOKEN: REST_MS, gov.FAULT: QUIET_MAX_MS}.get(exc.kind, gov.RETRY_MS)
        self._quiet_until = self.clock() + min(max(exc.retry_ms, least), QUIET_MAX_MS)
        self._state = "off" if exc.kind == gov.OFF else "resting"
        if self._said != exc.kind:
            self._said = exc.kind
            level = logging.ERROR if exc.kind == gov.FAULT else logging.INFO
            log.log(level, "working out past days' IV rests: %s", exc)

    # ---- words for /health ---------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        return {"state": self._state, "up_to": self._done, "requests": self.requests, **self.facts}


def _made(service: Any) -> PastIv:
    settings, calendar = service.settings, service.ensure_calendar()
    return PastIv(
        service.store,
        gov.Governor(settings.feed_url),
        calendar=calendar,
        hours=MarketHours(calendar),
        clock=lambda: service.clock(),
        master=universe.Master(settings.openalgo_db) if settings.openalgo_db else None,
    )


async def run_past_iv(service: Any) -> None:
    """The job "past_iv": see the module's words. ``/health`` shows it as ``parts.past_iv``."""
    if service.store is None:
        return
    filler = service.parts["past_iv"] = _made(service)
    while True:
        try:
            wait = await filler.step()
        except StoreError:
            log.exception("past days' IV could not be kept; trying again in five minutes")
            wait = 300.0
        except Exception:
            log.exception("working out past days' IV failed at a step; it goes on in a minute")
            wait = 60.0
        await asyncio.sleep(wait)


__all__ = ["PastIv", "run_past_iv"]
