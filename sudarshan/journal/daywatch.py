"""The day's P&L kept by the minute (N12.2, M16.6, M14.3), inside the journal service.

    Excursions.on_tick  -> DayWatch.on_tick   the last price of each live trade's instrument, and
                                              its previous close the first time the feed gives it
    capture's hook      -> DayWatch.sync      the live trades that have a part in today
    every minute's end  -> DayWatch.minute_end  one row in ``day_minute`` when the figure changed

No new socket, client, thread or claim: the ticks are the ones the journal already follows for
MAE and MFE (``feedlink.py``), and every store call runs off the loop. The figure and its rules
are ``core/daywatch.py``; this module only gathers what the rule is given.

* **Live only.** Sandbox trades are never read here.
* **A day starts with its market.** A trade carried from an earlier day has no part in today
  until its exchange's session has started (before that the feed still shows yesterday's move),
  so nothing is recorded or judged between midnight and the open.
* **The previous close** of a carried trade is the feed's own (``cp`` on a tick), kept in
  ``day_base`` the first time it is seen on a tick received today at or after the session's
  start, so a restart or a trade closed since reads the same figure. A tick the feed kept from
  an earlier session gives a price only: its ``cp`` is the close before that session (v0.23.0
  review H2). Without a previous close an open carried trade waits while its session is open:
  the figure measured from its entry average is marked approximate and is never judged or
  recorded as the day's best or worst (review H1).
* **How old a price is.** A price counts from the last time the feed sent it, or from the feed's
  last health message that says its market data connection is delivering, while the key is in
  the claim the feed accepted and was heard from since the feed last started: a contract that
  has not traded for two minutes still has its last price, a feed that went quiet does not.
  Only a price received in today's session is vouched for, or counts at all: at the open the
  last session's price is not the price (review H1), and after the close a price the feed last
  sent on an earlier day is not either (review L1).
* **A key with no price** (a restart, a trade opened a second ago) is asked of the feed's
  snapshot once: a first snapshot, never a poll. While its market is open the tick counts as
  today's price only when the feed says that it stands now (``current``): a contract traded a
  second time today has a tick kept from the first trade. What was heard of it then is let go
  too when the second trade is seen (E71).
* **Rows.** A minute is written only when its figure, its count of open trades or its complete
  mark changed, or a fresh figure was seen in it: at most one small row a minute while a
  position is open in market hours, none overnight. ``KEEP_DAYS`` days are kept, and the levels'
  ``day_level`` rows in the report archive go with them.

* **Levels** (N12.3). The owner's loss, profit and gave-back levels (his settings; none is set
  until he types one) are judged on every fresh figure once the day has started. A level
  reached is kept in the report archive as a ``day_level`` row for that day, name and level,
  and announced to the alerts' report desk through the reports' own ``announce_once``: the
  row's claim is what makes it speak once, across a restart too. Nothing else is ever sent.

``/health`` carries counts and words only (``day_watch``), never money.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sudarshan.alerts.market import sessions
from sudarshan.tasks import cancel_and_wait

from .core import daywatch as rule
from .core import words
from .core.money import day_start_ms, ist_clock, ist_day, to_date, to_day
from .feedlink import excursions_for, price_u
from .schedule import schedule_for
from .store import Scope

log = logging.getLogger("sudarshan.journal")

OWNER = Scope.owner()
MODE = "live"
KEEP_DAYS = 400
#: A health message vouches for the prices when the feed's own connection heard from Upstox
#: within this many seconds.
FEED_QUIET_S = 60.0
#: An instrument of a segment whose hours are not known here starts its day at this hour.
UNKNOWN_START_HOUR = 9
MINUTE_S = 60.0
#: After a level could not be kept or announced, none is tried again for this long.
SPEAK_RETRY_MS = 60_000
NOTICE_KIND = "day_level"
#: The rule's name of each level and the settings key that holds it.
LEVEL_KEYS = {
    "loss_paise": "day_loss_paise",
    "profit_paise": "day_profit_paise",
    "giveback_pct": "day_giveback_pct",
    "giveback_floor_paise": "day_giveback_floor_paise",
}


def _thread(fn):
    return asyncio.get_running_loop().run_in_executor(None, fn)


class DayWatch:
    """The service's day record (a part: ``daywatch_for``)."""

    def __init__(self, service: Any):
        self.service = service
        self.day: int | None = None
        self.state: dict[str, Any] = rule.new_day(0)
        self.trades: list[dict[str, Any]] = []
        self.keys: frozenset[str] = frozenset()
        self.held: frozenset[str] = frozenset()  # of these, the ones with a trade still open
        #: key -> (price_u, the instant it was received)
        self.prices: dict[str, tuple[int, int]] = {}
        self.bases: dict[str, int] = {}
        self._unsaved: dict[str, int] = {}
        self._asked: set[str] = set()
        self._sessions: tuple[int, dict[str, Any], bool] | None = None
        self.feed_ok_ms: int | None = None
        self.feed_started: str | None = None
        self.feed_since_ms = 0
        self.figure: dict[str, Any] | None = None
        self.written: tuple[int, int, bool] | None = None
        self._lock = asyncio.Lock()
        #: N12.3: the owner's levels, what each was when it last spoke today, and the
        #: messages on their way.
        self.levels: dict[str, Any] = {}
        self.spoken: dict[str, int] = {}
        self._speaking: set[asyncio.Task] = set()
        self._hold_until = 0

    # ---- sessions ------------------------------------------------------------------------------
    def _span(self, key: str, day: int) -> tuple[int, int] | None | bool:
        """The key's session today as (start, end); False when its segment does not trade
        today; None when its hours are not known here."""
        if self._sessions is None or self._sessions[0] != day:
            plan = schedule_for(self.service)
            d = to_date(day)
            trading = plan.trading(d)
            found = sessions.sessions_of(d, trading_day=trading,
                                         window=plan.calendar.day_window(d))  # fmt: skip
            self._sessions = (day, found, trading)
        _, found, _ = self._sessions
        segment = sessions.segment_of(key)
        if segment not in sessions.SEGMENTS:
            return None
        span = found.get(segment)
        if span is None:
            return False
        end = max(span.end, span.auction_until or 0, span.close_until or 0)
        return span.start, end

    def _started(self, key: str, now: int) -> bool:
        span = self._span(key, ist_day(now))
        if span is None:
            return ist_clock(now)[0] >= UNKNOWN_START_HOUR
        return span is not False and now >= span[0]

    def _today(self, key: str, at: int, now: int) -> bool:
        """Whether ``at`` is in the key's session of today or after it: the instant a price or a
        previous close must have been received at to say anything about today."""
        return at > 0 and ist_day(at) == ist_day(now) and self._started(key, at)

    def _open(self, key: str, now: int) -> bool:
        span = self._span(key, ist_day(now))
        if span is None:
            return True  # hours not known: a price must be fresh to be judged
        return span is not False and span[0] <= now < span[1]

    # ---- ticks ---------------------------------------------------------------------------------
    def _take(self, key: str, tick: Any, at: int, now: int | None = None) -> bool:
        """One tick's price and previous close; True when something was taken. ``at`` is when
        the tick was received: a previous close is taken only from one received today at or
        after the session's start (review H2)."""
        if not isinstance(tick, dict):
            return False
        price = price_u(tick.get("ltp"))
        if price is None:
            return False
        self.prices[key] = (price, at)
        close = price_u(tick.get("cp"))
        today = self._today(key, at, at if now is None else now)
        if close is not None and key not in self.bases and today:
            self.bases[key] = close
            self._unsaved[key] = close
        return True

    def on_tick(self, key: str, payload: bytes) -> None:
        if key not in self.keys:
            return
        try:
            tick = json.loads(payload)
        except ValueError:
            return
        now = self.service.clock()
        if self._take(key, tick, now):
            self.refresh(now)

    def on_health(self, doc: Any) -> None:
        if not isinstance(doc, dict):
            return
        now = self.service.clock()
        started = doc.get("started_at")
        if isinstance(started, str) and started != self.feed_started:
            # a feed that started again holds no claim of ours until it is put again
            self.feed_started, self.feed_since_ms, self.feed_ok_ms = started, now, None
        quiet = doc.get("last_message_age_s")
        delivering = (
            doc.get("subscriptions_live") is True
            and isinstance(quiet, int | float)
            and not isinstance(quiet, bool)
            and quiet <= FEED_QUIET_S
        )
        self.feed_ok_ms = now if delivering else None

    def _price_at(self, key: str, now: int) -> tuple[int | None, int | None, bool]:
        """The key's price, the instant it counts from, and whether it was received in today's
        session. The feed's health message vouches only for one that was (review H1)."""
        held = self.prices.get(key)
        if held is None:
            return None, None, False
        price, at = held
        today = self._today(key, at, now)
        tracker = self.service.parts.get("excursions")
        claimed = getattr(tracker, "claimed", None) or ()
        if today and self.feed_ok_ms is not None and key in claimed and at >= self.feed_since_ms:
            at = max(at, self.feed_ok_ms)
        return price, at, today

    # ---- the figure ----------------------------------------------------------------------------
    def _inputs(self, now: int) -> list[dict[str, Any]]:
        today = ist_day(now)
        out = []
        for trip in self.trades:
            key = trip.get("instrument_key") or ""
            if not any(leg["day"] == today for leg in trip["legs"]) and not self._started(key, now):
                continue  # carried, and its market has not opened today
            price, at, heard_today = self._price_at(key, now)
            out.append({
                "mode": MODE, "side": trip["side"], "legs": trip["legs"], "last_u": price,
                "tick_ms": at, "base_u": self.bases.get(key),
                "session_open": self._open(key, now), "price_today": heard_today,
            })  # fmt: skip
        return out

    def refresh(self, now: int) -> dict[str, Any] | None:
        """Work the figure out again and note it in the record; None when today has none yet."""
        if self.day != ist_day(now):
            return None
        inputs = self._inputs(now)
        if not inputs:
            return None
        figure = rule.day_figure(inputs, self.day, now)
        self.figure = figure
        self.state = rule.observe(self.state, figure, now)
        self._say(figure)
        self._judge(figure, now)
        return figure

    # ---- levels (N12.3) ------------------------------------------------------------------------
    def _judge(self, figure: dict[str, Any], now: int) -> None:
        """Start one message for each level this figure reached and that may speak. The level is
        noted as spoken here, before anything is awaited, so the next tick cannot start a
        second one."""
        if not any(self.levels.values()) or now < self._hold_until:
            return
        best = self.state.get("best")
        hits = rule.judge(self.levels, figure, best[0] if best else None, self.spoken)
        for hit in hits:
            before = self.spoken.get(hit["name"])
            self.spoken[hit["name"]] = hit["level"]
            task = asyncio.get_running_loop().create_task(
                self._speak(hit["name"], hit["level"], before, dict(figure),
                            list(best) if best else None, now, self.day)  # fmt: skip
            )
            self._speaking.add(task)
            task.add_done_callback(self._speaking.discard)

    async def _speak(self, name: str, level: int, before: int | None, figure: dict[str, Any],
                     best: list[int] | None, at_ms: int, day: int) -> None:  # fmt: skip
        """Keep the level's message in the archive and announce it once (the row's claim). A
        failure gives the level back, to be tried on a later figure."""
        from .jobs.day import day_charges
        from .reports import announce_once, archive

        store = self.service.store
        try:
            def read(tx):
                fills = [f for f in tx.fills_of(MODE, day=day) if f["source"] != "withdrawn"]
                refs = tx.order_refs(MODE, {f["order_id"] for f in fills})
                return day_charges(fills, refs, tx.settings()["charges_plan"])

            try:
                charges = await _thread(lambda: store.read(OWNER, read))
            except Exception:
                log.exception("the day's charges estimate could not be worked out")
                charges = None
            text = words.day_level(
                name, level, day, figure["pnl_paise"], at_ms, figure["open_trades"],
                figure["closed_trades"], charges, best, figure["approximate"],
            )  # fmt: skip
            rows = {"name": name, "level": level, "at_ms": at_ms}
            now = self.service.clock()
            report_id, _ = await archive(self.service, NOTICE_KIND, f"{day}-{name}-{level}",
                                         text, rows, now, announce=False)  # fmt: skip
            # Kept is not told (review M3): the row's ``announced_ms`` is the claim, so a row
            # already kept is announced on this try, and one already announced is left alone.
            told = report_id is not None and (
                await announce_once(self.service, report_id, NOTICE_KIND, None, False, now)
                or await _thread(lambda: store.read(OWNER, lambda tx: (
                    tx.get("report", report_id) or {}).get("announced_ms") is not None))
            )  # fmt: skip
            if not told:
                raise RuntimeError("the level's announcement could not be written")
            log.info("day record: the %s level was reached and its message announced", name)
        except Exception:
            log.exception("a day's P&L level could not be told; it is tried again in a minute")
            if self.spoken.get(name) == level and self.day == day:
                if before is None:
                    self.spoken.pop(name, None)
                else:
                    self.spoken[name] = before
            self._hold_until = self.service.clock() + SPEAK_RETRY_MS

    async def aclose(self) -> None:
        await cancel_and_wait(*self._speaking)

    def _say(self, figure: dict[str, Any] | None) -> None:
        counts = self.service.counts
        if figure is None:
            counts["day_watch"] = "no live trade today"
        elif figure["waiting"]:
            n = figure["waiting"]
            counts["day_watch"] = (
                f"waiting for a price on {n} open {'trade' if n == 1 else 'trades'}"
            )
        else:
            counts["day_watch"] = "recording"
        counts["day_waiting"] = 0 if figure is None else figure["waiting"]

    # ---- the trades ----------------------------------------------------------------------------
    async def sync(self, mode: str | None = None, days: set[int] | None = None) -> None:
        """Read today's live trades again (also the capture's hook), ask the feed once for a key
        that has no price, and work the figure out."""
        if mode not in (None, MODE):
            return
        if await self._reread() and self.refresh(self.service.clock()) is None:
            self._say(None)

    async def _reread(self) -> bool:
        """The reading half of ``sync``; False when there is no store to read."""
        async with self._lock:
            store, now = self.service.store, self.service.clock()
            if store is None:
                return False
            today = ist_day(now)
            if self.day != today:
                await self._roll(today, now)

            def read(tx):
                return tx.day_trades(MODE, today), tx.settings()

            self.trades, settings = await _thread(lambda: store.read(OWNER, read))
            self.levels = {name: settings.get(key) for name, key in LEVEL_KEYS.items()}
            self.keys = frozenset(t["instrument_key"] for t in self.trades if t["instrument_key"])
            held = frozenset(t["instrument_key"] for t in self.trades
                             if t["instrument_key"] and t["status"] == "open")  # fmt: skip
            for key in held - self.held:  # E71: opened, or opened again, since the last look
                self.prices.pop(key, None)
                self._asked.discard(key)
            self.held = held
            for key in [k for k in self.prices if k not in self.keys]:
                del self.prices[key]
            missing = [k for k in self.keys if k not in self.prices and k not in self._asked]
            if missing:
                self._asked.update(missing)
                ticks = await excursions_for(self.service).link.snapshot(missing)
                for key in missing:
                    tick = ticks.get(key)
                    if key not in self.prices and isinstance(tick, dict):
                        at = tick.get("ts_recv")
                        # a kept tick of an earlier session gives a price only (review H2), and
                        # so does one of today kept from before the feed followed the key again
                        stands = tick.get("current") is True or not self._open(key, now)  # E71
                        heard = at if isinstance(at, int) and 0 < at <= now and stands else 0
                        self._take(key, tick, heard, now)
            return True

    async def _roll(self, today: int, now: int) -> None:
        """A new day (or the first look): read back what today already holds, so a restart
        keeps the day's best and worst and its previous closes; forget what is past keeping."""
        store = self.service.store
        edge = to_day(to_date(today).fromordinal(to_date(today).toordinal() - KEEP_DAYS))

        def read(tx):
            return (tx.day_minutes(MODE, today), tx.day_bases(MODE, today),
                    tx.day_levels_spoken(today))  # fmt: skip

        rows, bases, spoken = await _thread(lambda: store.read(OWNER, read))
        self.spoken = dict(spoken)
        gone = await _thread(lambda: store.write(OWNER, lambda tx: tx.day_minutes_forget(edge)))
        if gone:
            log.info("day record: %d rows older than %d days removed", gone, KEEP_DAYS)
        best, worst = rule.extremes(rows)
        self.day = today
        self.state = {**rule.new_day(today), "best": best, "worst": worst}
        self.bases, self._unsaved, self._asked = dict(bases), {}, set()
        self.figure = None
        last = rows[-1] if rows else None
        self.written = (
            None if last is None
            else (int(last["pnl_paise"]), int(last["open_trades"]), bool(last["complete"]))
        )  # fmt: skip

    # ---- the minute's row ----------------------------------------------------------------------
    async def minute_end(self) -> dict[str, Any] | None:
        """Called just after a minute ended: its row is written when it says something new.
        Returns the row written, or None."""
        ended_ms = self.service.clock() - 60_000
        day, minute = ist_day(ended_ms), rule.minute_of(ended_ms)
        # read again without a new figure: one taken now would belong to the next minute and
        # take this minute's high and low with it
        if not await self._reread() or self.day != day:
            return None  # the day turned: the new day starts with its market
        store, now = self.service.store, self.service.clock()
        inputs = self._inputs(now)
        if not inputs:
            self._say(None)
            return None
        figure = rule.day_figure(inputs, day, now)
        if self.state.get("last") is None:
            end_ms = day_start_ms(day) + (minute + 1) * 60_000 - 1
            self.state = rule.observe(self.state, figure, end_ms)
        row = rule.minute_row(self.state, minute)
        if row is None:
            return None
        row["complete"], row["open_trades"] = bool(figure["fresh"]), int(figure["open_trades"])
        self._say(figure)
        # a figure can turn fresh with no tick (the feed vouching for a quiet contract's price):
        # the levels are judged here too, so one reached meanwhile waits a minute at most
        self._judge(figure, now)
        said = (row["pnl_paise"], row["open_trades"], row["complete"])
        if said == self.written and row["high_paise"] is None:
            return None
        unsaved, self._unsaved = self._unsaved, {}

        def write(tx):
            tx.day_minute_put(MODE, day, row, now)
            if unsaved:
                tx.day_bases_put(MODE, day, unsaved, now)

        try:
            await _thread(lambda: store.write(OWNER, write))
        except Exception:
            self._unsaved = {**unsaved, **self._unsaved}
            raise
        self.written = said
        return row

    async def run(self) -> None:
        """The minute's loop: a row at each minute's end, whatever went wrong the minute
        before. A first read that fails ends nothing (v0.23.0 audit c): ``minute_end`` reads
        the day again at the next minute's end, so it is tried once a minute, never in a loop."""
        try:
            await self.sync()
        except Exception:
            log.exception("the day's P&L could not be read when the job started; it is read "
                          "again at the next minute's end")  # fmt: skip
        while True:
            seconds = (self.service.clock() / 1000) % MINUTE_S
            await asyncio.sleep(MINUTE_S - seconds + 0.05)
            try:
                await self.minute_end()
            except Exception:
                log.exception("the day's P&L could not be recorded for a minute")


def daywatch_for(service: Any) -> DayWatch:
    """The service's one day record: fed by the feed link's ticks and health, and by the
    capture's hook after the day was paired again."""

    def make(svc: Any) -> DayWatch:
        from .capture import capture_for

        made = DayWatch(svc)
        tracker = excursions_for(svc)
        tracker.tick_taps.append(made.on_tick)
        tracker.health_taps.append(made.on_health)
        capture_for(svc).hooks.append(made.sync)
        return made

    return service.part("daywatch", make)


def register_jobs() -> None:
    from .service import job

    @job("daywatch")
    async def daywatch(service) -> None:
        await daywatch_for(service).run()
