"""The sudarshan-flow process: one event loop, flow.db, the feed and the sealed local API on
127.0.0.1:5590 (D17). A ring service of its own: nothing runs inside OpenAlgo.

* **Switched off** (``SUDARSHAN_ORDER_FLOW`` not on, the default): no store is opened, no price
  followed; the claim an earlier run held at the feed is dropped, and only ``/health`` and "switched
  off" are answered. What was kept stays in the file.
* **On**: the engine (``engine.py``) counts the feed's pictures. The jobs: pictures and health, the
  claim, a beat four times a second for what is due without a picture, the writing, the push, and
  the day's instruments looked up again (a new day, a new list, one that was not found).
* **Records that will not open** (a newer release's file, a full disk) keep order flow off with a
  sentence; the service stays up.
* **Port taken**: an ERROR in plain words, the counting carries on, and the port is tried again every
  minute; never another port. Exit status 2 is for a setting it cannot use.
* **Stop**: where every count stands is written, the forming minute included. The next start goes on
  from it, and what traded in between is a gap.
* **Logs** carry states, counts and instrument names: no key, no token.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import time
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from sudarshan.alerts.market.sessions import day_key
from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.flow import __version__, ops
from sudarshan.flow import contract as c
from sudarshan.flow.api import FlowApi
from sudarshan.flow.config import (
    ConfigError,
    Settings,
    merged_env,
    read_openalgo_env,
    read_pepper,
    setup_logging,
)
from sudarshan.flow.engine import Engine
from sudarshan.flow.feed import FeedLink, release_claim
from sudarshan.flow.master import Instrument, Master, MasterUnavailable
from sudarshan.flow.migrations import SchemaTooNew
from sudarshan.flow.push import Pusher
from sudarshan.flow.store import FlowStore, Kept, StoreError
from sudarshan.ops.release import installed_release
from sudarshan.tasks import cancel_and_wait
from sudarshan.vault import FLOW_API_INFO, FLOW_PUSH_INFO, fernet_for

log = logging.getLogger("sudarshan.flow")

PORT_RETRY_S = 60.0
BEAT_S = 0.25
#: The day's instruments are looked up again this often outside their session, and this often while
#: one is missing (the master contract is downloaded anew each morning).
LOOK_UP_S, LOOK_UP_SOON_S = 600.0, 60.0
#: A write that failed is tried again after this long.
SAVE_AGAIN_S = 5.0
SAY_AGAIN_S = 600.0


class Service:
    """The process's state, and the desk the API serves. Every part is built from the settings, so a
    test drives the whole process against fakes on this machine."""

    def __init__(self, settings: Settings, keys: dict[str, Any], *,
                 clock: Callable[[], int] | None = None, port_retry_s: float = PORT_RETRY_S,
                 beat_s: float = BEAT_S):  # fmt: skip
        self.settings, self.keys = settings, keys
        #: The clock every decision reads (epoch milliseconds); a test sets its own.
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.api = FlowApi(self, keys["api"])
        calendar = TradingCalendar(settings.holidays_file, settings.extra_days_file, logger=log)
        self.engine = Engine(calendar, clock=lambda: self.clock())
        self.master = Master(settings.openalgo_db) if settings.openalgo_db else None
        self.store: FlowStore | None = None
        self.feed: FeedLink | None = None
        self.pusher: Pusher | None = None
        self.off_reason: str | None = None
        self._retry_s, self._beat_s = port_retry_s, beat_s
        self._state = "starting"
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop = asyncio.Event()
        self._saving, self._looking = asyncio.Lock(), asyncio.Lock()
        self._looked_at = -1e18
        self._missing = True
        self._said: dict[str, float] = {}

    # ---- what the API serves -------------------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    def off_message(self) -> str | None:
        if not self.settings.enabled:
            return c.WORDS["off"]
        if self.off_reason is not None or self.engine.day is None:
            return self.off_reason or c.WORDS["failed"]
        return None

    async def op(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return await ops.run(self, name, args)

    def health(self) -> dict[str, Any]:
        """States and counts only: never an instrument, a price or a volume."""
        engine = self.engine
        counting = [t for t in engine.tracks.values() if t.count is not None]
        states = [engine.standing(ident)["state"] for ident in engine.ids()] if engine.day else []
        out: dict[str, Any] = {
            "service": c.SERVICE,
            "release": installed_release(self.settings.deployed_tag_file),
            "version": __version__,
            "state": self._state,
            "flow": "on" if self.off_message() is None else "off",
            "instruments": len(states),
            "states": {state: states.count(state) for state in sorted(set(states))},
            "feed": "connected" if engine.live else "not_connected",
            "claim_refused": engine.refused,
            "last_picture_ms": max((t.count.at for t in counting if t.count.at), default=None),
            "gaps_today": sum(len(track.gaps) for track in counting),
            "days_kept": len(engine.kept),
            "screens": len(engine.leases),
            "pushed": self.pusher.sent if self.pusher else 0,
        }
        if self.off_reason:
            out["reason"] = self.off_reason
        return out

    def say(self, kind: str, message: str, *args: Any) -> None:
        """A warning of one kind, at most once in SAY_AGAIN_S."""
        now = time.monotonic()
        if now - self._said.get(kind, -SAY_AGAIN_S - 1.0) >= SAY_AGAIN_S:
            self._said[kind] = now
            log.warning(message, *args)

    def _set_state(self, state: str) -> None:
        if state != self._state:
            log.info("state %s -> %s", self._state, state)
            self._state = state

    # ---- life cycle ------------------------------------------------------------------------------
    def stop(self, reason: str = "stop") -> None:
        log.info("stopping (%s)", reason)
        self._set_state("stopping")
        self._stop.set()

    async def run(self) -> None:
        """Start, serve until ``stop``, and close everything that was opened, on every path."""
        api_task = None
        try:
            if self.settings.enabled:
                await self._open()
            else:
                log.info(
                    "Order flow is switched off (%s): nothing is followed or read", c.SWITCH_ENV
                )
                self._start("release", release_claim(self.settings.feed_url))
            api_task = asyncio.create_task(self._serve_api(), name="flow-api")
            await self._stop.wait()
        finally:
            self._set_state("stopping")
            await self._close(api_task)
            log.info("stopped")

    def _start(self, name: str, job: Any) -> None:
        self._tasks[name] = asyncio.create_task(job, name=f"flow-{name}")

    async def _open(self) -> None:
        try:
            self.store = await asyncio.to_thread(
                FlowStore, self.settings.state_dir / c.DB_FILENAME
            )  # fmt: skip
            self.engine.version, self.engine.added = await self.store.call(self.store.added)
            self.engine.kept = await self.store.call(self.store.days)
            await self.look_up()
        except (SchemaTooNew, StoreError) as exc:
            log.error("flow.db could not be opened (%s): nothing is counted", exc.cause)
            self.off_reason = str(exc)
            return
        s = self.settings
        self.feed = FeedLink(s.feed_zmq, s.feed_url, self.engine)
        self.pusher = Pusher(self.engine, s.openalgo_url, self.keys["push"])
        for name, job in (("pictures", self.feed.run_pictures), ("claims", self.feed.run_claims),
                          ("beat", self._beats), ("saver", self._saver), ("days", self._days),
                          ("pusher", self.pusher.run)):  # fmt: skip
            self._start(name, self._forever(name, job))

    async def _forever(self, name: str, job: Callable[[], Awaitable[None]]) -> None:
        """A job that failed is started again: one odd frame must not end the count."""
        while True:
            try:
                await job()
            except Exception:
                now = time.monotonic()
                if now - self._said.get(name, -1e9) >= SAY_AGAIN_S:
                    self._said[name] = now
                    log.exception("order flow's %s job failed; it starts again", name)
            await asyncio.sleep(1.0)

    async def _close(self, api_task: asyncio.Task | None) -> None:
        """Nothing new is taken, what is counted is written, then every connection, thread and
        file is closed."""
        await cancel_and_wait(api_task, *self._tasks.values())
        await self.api.close()
        if self.store is not None and self.engine.day is not None:
            await self.save()
        for part in (self.feed, self.pusher):
            if part is not None:
                try:
                    await part.aclose()
                except Exception:
                    log.exception("a part of order flow did not close cleanly")
        store, self.store = self.store, None
        if store is not None:
            await asyncio.to_thread(store.close)

    async def _serve_api(self) -> None:
        """Bind the port; while it is taken say so and try again every minute; then hold it."""
        port, told = self.settings.http_port, False
        while True:
            try:
                await self.api.start(port)
            except OSError as exc:
                if not told:
                    log.error(
                        "Order flow cannot open its local API: port %d on this server is taken "
                        "(%s). Counting carries on, but the page cannot be used until it is free. "
                        "Free the port: this service tries again every minute.",
                        port, exc.strerror or exc,
                    )  # fmt: skip
                    told = True
                self._set_state("port_taken")
                await asyncio.sleep(self._retry_s)
                continue
            if told:
                log.info("port %d is free now; order flow's local API is open", port)
            self._set_state("running" if self.off_message() is None else "off")
            return

    # ---- jobs ------------------------------------------------------------------------------------
    async def _beats(self) -> None:
        while True:
            self.engine.beat()
            await asyncio.sleep(self._beat_s)

    async def _saver(self) -> None:
        while True:
            await self.engine.dirty.wait()
            self.engine.dirty.clear()
            if not await self.save():
                await asyncio.sleep(SAVE_AGAIN_S)
                self.engine.dirty.set()

    async def save(self) -> bool:
        """Everything not on the disk yet, in one transaction; False when it could not be written
        (it stays in memory and is tried again)."""
        async with self._saving:
            writes = self.engine.writes()
            if not writes:
                return True
            try:
                await self.store.call(self.store.put, [write for _, write in writes])
            except StoreError as exc:
                self.say("write", "order flow could not write its minutes (%s); it tries again",
                         exc.cause)  # fmt: skip
                return False
            self.engine.written(writes)
            return True

    async def _days(self) -> None:
        """The day's instruments, again: on a new day, before the open, and while one is missing."""
        while True:
            await asyncio.sleep(1.0)
            every = LOOK_UP_SOON_S if self._missing else LOOK_UP_S
            new_day = self.engine.today() != self.engine.day
            if new_day or time.monotonic() - self._looked_at >= every:
                await self.look_up()

    async def look_up(self) -> None:
        """Today's instruments from the master contract, what is kept of today for the new ones, and
        the days that are over their time let go."""
        async with self._looking:
            self._looked_at = time.monotonic()
            engine, store = self.engine, self.store
            day = engine.today()
            found = await store.call(self._found, day, list(engine.added))
            self._missing = any(found[ident] is None for ident in engine.ids())
            if engine.day is not None:
                await self.save()  # nothing counted is let go before it is written
            kept: dict[str, Kept] = {}
            for instrument in filter(None, found.values()):
                if engine.day != day or instrument.key not in engine.tracks:
                    had = await store.call(store.load, day_key(day), instrument.key)
                    if had is not None:
                        kept[instrument.key] = had
            new_day = engine.day != day
            engine.set_day(day, found, kept)
            if new_day:
                await store.call(store.prune, engine.oldest_kept())
                engine.kept = await store.call(store.days)
                names = [t.instrument.symbol for t in engine.tracks.values()]
                log.info("%s: %d instruments (%s)", day, len(names), ", ".join(names))

    def _found(self, day: date, added: list[tuple[str, str]]) -> dict[str, Instrument | None]:
        """Each id's instrument on ``day``, on the store's thread. A list that cannot be read now, or
        is being downloaded again, changes nothing that was known and has not expired."""
        known = self._known(day)
        out: dict[str, Instrument | None] = {}
        try:
            near = self.master.near_futures(day) if self.master else {}
        except MasterUnavailable:
            near = {}
        for name in c.NEAR:
            both = [each for each in (known.get(name), near.get(name)) if each is not None]
            out[name] = min(both, key=lambda each: each.expiry, default=None)
        for symbol, exchange in added:
            ident = c.id_of(symbol, exchange)
            out[ident] = self._find(symbol, exchange) or known.get(ident)
        return out

    def _known(self, day: date) -> dict[str, Instrument]:
        """What the ids meant until now: a near future only while it has not expired; an added
        contract that has expired stays known, so the page can say so."""
        engine = self.engine
        out: dict[str, Instrument] = {}
        for ident in engine.ids():
            was = engine.found.get(ident)
            if was is None and ident not in c.NEAR:
                was = next((engine.instrument_on(ident, d) for d in engine.days_of(ident)), None)
            if was is None or (ident in c.NEAR and was.expiry < day.isoformat()):
                continue
            out[ident] = was
        return out

    def _find(self, symbol: str, exchange: str) -> Instrument | None:
        try:
            return self.master.find(symbol, exchange) if self.master else None
        except MasterUnavailable:
            return None

    # ---- the owner's list ------------------------------------------------------------------------
    async def listed(self, symbol: str, exchange: str) -> bool:
        """Whether today's list of instruments has it; ``Refused`` when there is no list to ask."""
        try:
            if self.master is None:
                raise MasterUnavailable("OpenAlgo's database is not SQLite")
            return await self.store.call(self.master.find, symbol, exchange) is not None
        except MasterUnavailable:
            raise ops.Refused("unavailable", "no_master") from None

    async def save_list(self, version: int, wanted: list[tuple[str, str]]) -> None:
        engine = self.engine
        engine.version = await self.store.call(self.store.set_added, version, wanted)
        engine.added = wanted
        try:
            await self.look_up()
        except StoreError as exc:  # the list is saved; its instruments are looked up again soon
            self._missing = True
            self.say("look_up", "a new list could not be followed yet (%s)", exc.cause)


def keys_for(pepper: str) -> dict[str, Any]:
    """The two purposes' keys, derived from OpenAlgo's pepper (sudarshan/vault/keys.py)."""
    return {"api": fernet_for(pepper, FLOW_API_INFO), "push": fernet_for(pepper, FLOW_PUSH_INFO)}


async def _serve(service: Service) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, service.stop, f"signal {sig.name}")
    try:
        await service.run()
    finally:
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(sig)


def main() -> int:
    setup_logging()
    try:
        settings = Settings.from_env()
        openalgo = read_openalgo_env(settings.env_file) if settings.env_file.exists() else {}
        pepper = read_pepper(merged_env(None, openalgo))
    except ConfigError as exc:
        log.error("sudarshan-flow cannot run: %s", exc)
        return 2
    setup_logging(settings.log_level)
    try:
        asyncio.run(_serve(Service(settings, keys_for(pepper))))
    except Exception:  # a bug: systemd restarts it
        log.exception("sudarshan-flow stopped unexpectedly")
        return 1
    return 0
