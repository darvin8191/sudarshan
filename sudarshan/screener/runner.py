"""The run loop (M9.14, design 3.6 and 3.7): every second, the runs that are due, made and recorded.

``Runner.tick(now)`` reads the active screens, asks the scheduler which boundaries are due and not
yet recorded, evaluates each (runs.evaluate, in slices that yield to the loop) and records it
(runs.record, one write transaction). A run that fails to evaluate is recorded ``failed`` so the
same boundary is not tried for ever; the next boundary is tried on its own.

The candles and facts come from a ``runs.Source`` the runtime registers as
``service.parts["source"]`` (SV5); the sessions come from ``sessions_of`` and the calendar (X11),
built at midnight and asked of the calendar files again every 30 s, as the live source's price
gate asks them (switch-on rehearsal S2: they were kept from the day's first tick, so a holiday or
an extra trading day written that day changed nothing until a restart). Without a source the job
idles: nothing is judged on no data.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sudarshan.alerts.market.sessions import day_key, sessions_of
from sudarshan.autologin.schedule import IST

from . import events, runs, scheduler, spec
from .screen_ops import sched_screen
from .store import OWNER, StoreError, Tx
from .types import RunKey

log = logging.getLogger("sudarshan.screener")

TICK_S = 1.0
PRUNE_AT_MIN = 16 * 60 + 30
#: How often today's sessions are asked of the calendar files again (runtime.CALENDAR_EVERY_MS).
CALENDAR_EVERY_MS = 30_000


class Runner:
    def __init__(
        self, store, source: runs.Source, clock, calendar, *, slice_size: int = runs.SLICE
    ):
        self.store, self.source, self.clock, self.calendar = store, source, clock, calendar
        self.slice_size = slice_size
        self._day: int | None = None
        self._sessions: Mapping = {}
        self._asked_at = 0  # when the calendar was last asked for today's sessions
        #: The run keys recorded today, read once a day and kept as runs are recorded: an idle
        #: tick asks the store nothing per boundary (release review HIGH-4).
        self._recorded: set[str] = set()
        self._recorded_day: int | None = None
        self.made = 0
        self.failed = 0
        self.last_run_key: str | None = None
        #: The day the retention last ran (6.1: at start and at 16:30).
        self.pruned_day: int | None = None
        self.keep_days = 100

    def status(self) -> dict[str, Any]:
        return {
            "runs_made": self.made,
            "runs_failed": self.failed,
            "last_run_key": self.last_run_key,
        }

    def sessions(self, now: int):
        day = datetime.fromtimestamp(now / 1000, IST).date()
        key = day_key(day)
        if key != self._day or not 0 <= now - self._asked_at < CALENDAR_EVERY_MS:
            self._asked_at = now
            self._sessions = sessions_of(
                day,
                trading_day=self.calendar.is_trading_day(day),
                window=events.day_window(self.calendar, day),
            )
            self._day = key
        return self._sessions

    def _waits(self, screen_row: Mapping[str, Any]) -> scheduler.Waits:
        """What the screen's members make its last cash candle wait for today (review N1): their
        auction prints, an index's closing value. A source that cannot say when a print came
        makes nothing wait for the prints."""
        members = self.source.members(screen_row["spec"]["universe"])
        printed_at = getattr(self.source, "printed_at", None) or (lambda member: 0)
        return scheduler.waits_of(members, printed_at, getattr(self.source, "follows", None))

    def prune(self, now: int) -> dict[str, int] | None:
        """Retention (6.1): runs 100 days (never under 90), values 7, done outbox rows 2; at
        start, then once a day at or after 16:30 IST."""
        moment = datetime.fromtimestamp(now / 1000, IST)
        today = day_key(moment.date())
        if self.pruned_day is not None and (
            self.pruned_day == today or moment.hour * 60 + moment.minute < PRUNE_AT_MIN
        ):
            return None
        try:
            counts = self.store.write(OWNER, lambda tx: tx.prune(now, self.keep_days))
        except StoreError:
            log.exception("the retention could not run")
            return None
        self.pruned_day = today
        if any(counts.values()):
            log.info("retention: removed %s", ", ".join(f"{v} {k}" for k, v in counts.items() if v))
        return counts

    async def tick(self, now: int | None = None) -> int:
        now = self.clock() if now is None else now
        self.prune(now)
        sessions = self.sessions(now)
        if not sessions:
            return 0
        try:
            active = self.store.read(
                OWNER, lambda tx: [r for r in tx.screens() if r["status"] == "active"]
            )
        except StoreError:
            return 0
        rows = {r["id"]: r for r in active}
        try:
            recorded = self._recorded_keys(self._day)
        except StoreError:
            return 0
        due = scheduler.due(
            [sched_screen(r) for r in active],
            sessions,
            now,
            recorded.__contains__,
            waits=lambda s: self._waits(rows[s.id]),
        )
        made = 0
        for item in due:
            await self._one(rows[item.screen.id], item)
            made += 1
            # the loop's turn between two screens' runs: every screen due at one close was
            # judged and recorded in one stretch, so frames, ops and pushes waited for the sum
            # of them (the readiness run: up to 0.9 s at a 5-minute close with ten screens).
            # Twice: after one yield this task is resumed ahead of the timers and sockets that
            # came due meanwhile, and would start the next run before they had run.
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        return made

    def _recorded_keys(self, day: int | None) -> set[str]:
        """Today's recorded run keys: from the store once a day, then kept here."""
        if day != self._recorded_day:
            self._recorded = set(self.store.read(OWNER, lambda tx: tx.run_keys(day or 0)))
            self._recorded_day = day
        return self._recorded

    async def _one(self, screen_row: Mapping[str, Any], due: scheduler.Due) -> None:
        now = self.clock()
        # the run is due the moment the candle's last minute is sealed, and the feed job seals on
        # its own tick: seal everything due now first, so a closed candle is judged whole
        # (release review MEDIUM-4)
        settle = getattr(self.source, "settle", None)
        if callable(settle):
            settle(now)
        # a watchlist the screen looks at is read again before the run (GA7.2); a source that
        # cannot (a replay, a test's fake) keeps the members it has
        fresh = getattr(self.source, "fresh_members", None)
        if callable(fresh):
            try:
                await fresh(screen_row["spec"]["universe"], now)
            except Exception:
                log.exception("the list of the run %s could not be read again", due.key)
        # the closing prices of a NIFTY 500's shares did not come: the run stays due, and is made
        # when they do, or without them after a while (M9.2 D4, closes.py)
        waits = getattr(self.source, "waits_for_closes", None)
        if callable(waits) and waits(screen_row["spec"]["universe"], self.clock()):
            return
        try:
            plan = spec.compile_plan(screen_row["spec"])
            members = list(self.source.members(screen_row["spec"]["universe"]))
            ctx = self.source.context(due.boundary.end, due.key.session)
            judged = await runs.evaluate(
                plan, members, self.source, ctx, slice_size=self.slice_size
            )
        except Exception:
            self.failed += 1
            log.exception("the run %s could not be evaluated; it is recorded as failed", due.key)
            self._record_failed(screen_row, due, now)
            return
        # M9.13 (v0.18.0): a run that counts days to an ex-date notes when the ex-dates it used
        # were read from Upstox, so its results say how fresh that line is.
        ex_dates = None
        if events.reads_ex_dates(plan):
            link = getattr(self.source, "ex_dates", None)
            ex_dates = {"as_of": link.as_of_in_use(now) if link is not None else None}
        level = getattr(self.source, "bench_level", None)  # M9.20 D4: NIFTY 50 at the check
        bench = level(now) if callable(level) else None
        try:
            report = self.store.write(
                OWNER,
                lambda tx: runs.record(
                    tx,
                    tx.screen(screen_row["id"]),
                    tx.state(screen_row["id"]),
                    due,
                    judged,
                    self.clock(),
                    ex_dates=ex_dates,
                    bench=bench,
                ),
            )
        except StoreError:
            log.exception("the run %s could not be recorded", due.key)
            self.failed += 1
            return
        self._recorded.add(str(due.key))
        self.made += 1
        self.last_run_key = report.run_key
        log.info(
            "run %s: %s, %d matched, %d entered, %d exited, %d not checked%s",
            report.run_key, report.status, report.matched, report.entered, report.exited,
            report.not_checked, " (late)" if due.late else "",
        )  # fmt: skip

    def _record_failed(self, screen_row: Mapping[str, Any], due: scheduler.Due, now: int) -> None:
        def write(tx: Tx) -> None:
            tx.run_insert(
                {
                    "screen_id": screen_row["id"],
                    "screen_version": due.key.version,
                    "run_key": str(due.key),
                    "session": due.key.session,
                    "candle_start": due.boundary.start,
                    "candle_end": due.boundary.end,
                    "ran_at": now,
                    "status": "failed",
                    "engine_version": runs.ENGINE_VERSION,
                }
            )

        try:
            self.store.write(OWNER, write)
        except StoreError:
            log.exception("the failed run %s could not be recorded either", due.key)
            return
        self._recorded.add(str(due.key))


async def run_runner(service, *, tick_s: float = TICK_S, wait_s: float = 30.0) -> None:
    """The job: a Runner over the service's store and the registered source. The feed job
    registers the source moments after start; this waits for it, then idles in words if none."""
    waited = 0.0
    while service.parts.get("source") is None and waited < wait_s:
        await asyncio.sleep(0.5)
        waited += 0.5
    source = service.parts.get("source")
    if source is None or service.store is None:
        log.info("no price source is registered in this process; no screen is checked")
        return
    runner = Runner(service.store, source, service.clock, service.ensure_calendar())
    runner.keep_days = service.settings.keep_days
    service.parts["runner"] = runner
    while True:
        try:
            await runner.tick()
        except Exception:
            log.exception("the run loop failed on a tick")
        await asyncio.sleep(tick_s)


__all__ = ["Runner", "RunKey", "run_runner"]
