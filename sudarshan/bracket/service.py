"""The sudarshan-bracket process: one event loop, bracket.db, the feed, the order stream and the
sealed local API on 127.0.0.1:5587 (M5.20). A ring service of its own: nothing runs in OpenAlgo.

* **Switched off** (``SUDARSHAN_BRACKET`` absent, off or unknown, the default): no store is opened,
  no price followed, no key read; the claim an earlier run held at the feed is dropped, and only
  ``/health`` and "switched off" are answered. Positions an earlier stage left under watch are let
  go once, in the file and in one message (M4): old levels never come back with the setting.
* **On**: the engine (``engine.py``) judges the feed's prices. Four jobs feed it: ticks and health,
  the claim, the order stream, and a beat twice a second for what is due without a price.
* **A record that will not open** (a newer release's file, a full disk) keeps the watch off with a
  sentence, on the sheet and once on Telegram (R8); the service stays up.
* **Port taken**: an ERROR in plain words, the watching carries on, and the port is tried again
  every minute; never another port. Exit status 2 is for a setting it cannot use.
* **Stop**: no new exit is started, one on its way gets a few seconds for its answer, and what the
  trails moved is written. A request cut off leaves its claim in the file: the next start treats
  it as "may have gone" (R5).
* **Logs** carry states, counts and record numbers: no key, no token, no price.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import httpx

from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c
from sudarshan.bracket import words
from sudarshan.bracket.api import BracketApi
from sudarshan.bracket.config import (
    ConfigError,
    Settings,
    merged_env,
    read_openalgo_env,
    read_pepper,
    setup_logging,
)
from sudarshan.bracket.engine import Engine, Refused
from sudarshan.bracket.feed import FeedLink, release_claim
from sudarshan.bracket.gateway import Gateway
from sudarshan.bracket.migrations import SchemaTooNew
from sudarshan.bracket.orders import OrderStream
from sudarshan.bracket.store import StoreError, WatchStore
from sudarshan.bracket.telling import Teller
from sudarshan.ops.release import installed_release
from sudarshan.tasks import cancel_and_wait
from sudarshan.vault import BRACKET_API_INFO, BRACKET_INTERNAL_INFO, fernet_for

log = logging.getLogger("sudarshan.bracket")

VERSION = "1"
PORT_RETRY_S = 60.0
BEAT_S = 0.5
#: A beat or a job that keeps failing is logged whole once in this time, not each time.
SAY_AGAIN_S = 60.0
PRUNE_EVERY_S = 6 * 3600.0
STOP_GRACE_S = 5.0


class Service:
    """The process's state, and the desk the API serves. Every part is passed in or built once,
    so a test drives the whole process against fakes on this machine."""

    def __init__(
        self,
        settings: Settings,
        keys: dict[str, Any],
        *,
        send: Callable[[str], Awaitable[str]] | None = None,
        read_owner: Callable[[], Any] | None = None,
        port_retry_s: float = PORT_RETRY_S,
    ):
        self.settings, self.keys = settings, keys
        self.api = BracketApi(self, keys["api"])
        self.store: WatchStore | None = None
        self.engine: Engine | None = None
        self.gateway: Gateway | None = None
        self.feed: FeedLink | None = None
        self.orders: OrderStream | None = None
        self.teller = Teller(send) if send is not None else None
        self.off_reason: str | None = None
        self._read_owner, self._retry_s = read_owner, port_retry_s
        self._state = "starting"
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop = asyncio.Event()
        self._failed_at: dict[str, float] = {}

    # ---- what the API serves -------------------------------------------------------------------
    @property
    def state(self) -> str:
        return self._state

    def off_message(self) -> str | None:
        if not self.settings.enabled:
            return words.REFUSALS["off"]
        return self.off_reason

    async def op(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """One of the page's ops, on the engine; ``Refused`` carries the refusal."""
        engine = self.engine
        if engine is None:  # answered as switched off before it comes here (``off_message``)
            raise Refused("unavailable", words.REFUSALS["failed"])
        if name == "state":
            return engine.state()
        if name == "set":
            return await engine.set(args.get("facts") or {}, args.get("asked") or {})
        if name == "change":
            return await engine.change(
                args.get("id"), args.get("version"), args.get("facts") or {},
                args.get("asked") or {},
            )  # fmt: skip
        return await engine.remove(args.get("id"), args.get("version"))

    def health(self) -> dict[str, Any]:
        """States and counts only: never a position, a price or a level."""
        engine, teller = self.engine, self.teller
        watch: dict[str, Any] = {"stage": engine.stage if engine else self.settings.stage}
        if self.off_reason:
            watch["reason"] = self.off_reason
        if engine is not None:
            codes = [engine.code(w) for w in engine.open.values()]
            watch |= {
                "open": len(codes),
                "watching": codes.count("watching"),
                "codes": {code: codes.count(code) for code in sorted(set(codes))},
                "claimed_keys": len(engine.claimed),
                "order_stream": "connected" if engine.orders_up else "not_connected",
                "record_failed": engine.record_failed,
                **engine.stats,
            }
        if teller is not None:
            watch["telegram"] = {"waiting": len(teller.waiting), **teller.stats}
        return {
            "service": c.SERVICE,
            "release": installed_release(self.settings.deployed_tag_file),
            "version": VERSION,
            "state": "running" if self._state != "stopping" else "stopping",
            "watch": "on" if self.off_message() is None else "off",
            "watch_state": watch,
        }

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
            if self.teller is not None:
                self._start("telling", self.teller.run())
            if self.settings.enabled:
                await self._open()
            else:
                log.info("The server watch is switched off: nothing is followed or read")
                self._start("release", release_claim(self.settings.feed_url))
                await self._let_go_of_what_was_left()
            api_task = asyncio.create_task(self._serve_api(), name="bracket-api")
            await self._stop.wait()
        finally:
            self._set_state("stopping")
            await self._close(api_task)
            log.info("stopped")

    def _start(self, name: str, job: Any) -> None:
        self._tasks[name] = asyncio.create_task(job, name=f"bracket-{name}")

    def _to_log(self, what: str) -> bool:
        """Whether a failure of ``what`` is logged now: whole, at most once in SAY_AGAIN_S."""
        now = asyncio.get_running_loop().time()
        if now - self._failed_at.get(what, -SAY_AGAIN_S - 1.0) < SAY_AGAIN_S:
            return False
        self._failed_at[what] = now
        return True

    async def _open_store(self) -> WatchStore | None:
        try:
            self.store = await asyncio.to_thread(
                WatchStore, self.settings.state_dir / c.DB_FILENAME
            )
        except (SchemaTooNew, StoreError) as exc:
            log.error("bracket.db could not be opened (%s): nothing is watched", exc.cause)
            self.off_reason = str(exc)
            if self.teller is not None:
                self.teller.tell(f"{words.TITLE}: NOT watching\n{exc}")
            return None
        return self.store

    def _tell(self, text: str) -> None:
        if self.teller is not None:
            self.teller.tell(text)

    async def _open(self) -> None:
        store = await self._open_store()
        if store is None:
            return
        s = self.settings
        self.gateway = Gateway(s.openalgo_url, self.keys["internal"])
        engine = Engine(store, self.gateway, self._tell, stage=s.stage)
        try:
            await engine.load()
        except StoreError as exc:
            log.error("the watched positions could not be read (%s): nothing is watched", exc.cause)
            self.off_reason = words.REFUSALS["store_failed"]
            self._tell(f"{words.TITLE}: NOT watching\n{self.off_reason}")
            return
        self.engine = engine
        self.feed = FeedLink(s.feed_zmq, s.feed_url, engine)
        self._start("ticks", self._forever("ticks", self.feed.run_ticks))
        self._start("claims", self._forever("claims", self.feed.run_claims))
        if self._read_owner is not None:
            self.orders = OrderStream(s.proxy_url, engine, self._read_owner)
            self._start("orders", self._forever("orders", self.orders.run))
        self._start("beat", self._beat(engine, store))
        log.info("watching %d position(s) at stage %s", len(engine.open), s.stage)

    async def _forever(self, name: str, job: Callable[[], Awaitable[None]]) -> None:
        """A job that failed is started again: a stop must not end because a frame was odd."""
        while True:
            try:
                await job()
            except Exception:
                if self._to_log(name):
                    log.exception("the server watch's %s job failed; it starts again", name)
            await asyncio.sleep(1.0)

    async def _beat(self, engine: Engine, store: WatchStore) -> None:
        pruned = 0.0
        loop = asyncio.get_running_loop()
        while True:
            try:
                engine.beat()
            except Exception:
                if self._to_log("beat"):
                    log.exception("a beat of the server watch failed; the next ones go on")
            if loop.time() - pruned >= PRUNE_EVERY_S:
                pruned = loop.time()
                try:
                    await store.call(store.prune, engine.clock())
                except StoreError as exc:
                    log.warning("old records could not be removed (%s)", exc.cause)
            await asyncio.sleep(BEAT_S)

    async def _let_go_of_what_was_left(self) -> None:
        """Switched off with positions still under watch (M4): they end in the file, told once. A
        server that never had the watch on has no file, and none is made."""
        if not (self.settings.state_dir / c.DB_FILENAME).exists():
            return
        store = await self._open_store()
        if store is None:
            return
        try:
            engine = Engine(store, None, self._tell, stage=self.settings.stage)
            await engine.load()
            await store.call(lambda: None)  # what was handed over is written
        except StoreError as exc:
            log.error("the positions left under watch could not be read (%s)", exc.cause)
        finally:
            self.store = None
            store.close()
        self.off_reason = None

    async def _close(self, api_task: asyncio.Task | None) -> None:
        """In order: nothing new starts, exits on their way are answered or left in the file, what
        waits for Telegram gets a moment, then every connection, thread and file."""
        telling = self._tasks.pop("telling", None)
        await cancel_and_wait(api_task, *self._tasks.values())
        await self.api.close()
        if self.engine is not None:
            await self.engine.finish(STOP_GRACE_S)
        if self.teller is not None:
            await self.teller.flush(2.0)
        await cancel_and_wait(telling)
        for part in (self.feed, self.gateway):
            if part is not None:
                try:
                    await part.aclose()
                except Exception:
                    log.exception("a part of the server watch did not close cleanly")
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
                        "The server watch cannot open its local API: port %d on this server is "
                        "taken (%s). Watched positions are still watched, but none can be set or "
                        "changed until it is free. Free the port: this service tries again every "
                        "minute.", port, exc.strerror or exc,
                    )  # fmt: skip
                    told = True
                self._set_state("port_taken")
                await asyncio.sleep(self._retry_s)
                continue
            if told:
                log.info("port %d is free now; the server watch's local API is open", port)
            self._set_state("running" if self.off_message() is None else "off")
            return


def keys_for(pepper: str) -> dict[str, Any]:
    """The two purposes' keys, derived from OpenAlgo's pepper (sudarshan/vault/keys.py)."""
    return {
        "api": fernet_for(pepper, BRACKET_API_INFO),
        "internal": fernet_for(pepper, BRACKET_INTERNAL_INFO),
    }


async def _serve(settings: Settings, keys: dict[str, Any], db_path: Any) -> None:
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        service = Service(settings, keys, **_owner_parts(settings, db_path, client))
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, service.stop, f"signal {sig.name}")
        try:
            await service.run()
        finally:
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.remove_signal_handler(sig)


def _owner_parts(settings: Settings, db_path: Any, client: httpx.AsyncClient) -> dict[str, Any]:
    """Telegram and the order stream need the owner's API key, read from openalgo.db the way the
    order alerts read it (sudarshan/alerts/owner.py). None of it while the watch is off and
    nothing was ever watched."""
    if db_path is None:
        return {}
    from sudarshan.alerts.outbox import OpenAlgoTelegram
    from sudarshan.alerts.owner import OwnerError, read_owner

    held: dict[str, Any] = {"owner": None}

    def read() -> Any:
        held["owner"] = read_owner(db_path)
        return held["owner"]

    def owner() -> Any:
        try:
            return held["owner"] or read()
        except OwnerError as exc:
            log.debug("the owner's key is not readable now (%s)", exc.kind)
            return None

    def reload() -> Any:
        try:
            return read()
        except OwnerError:
            return None

    telegram = OpenAlgoTelegram(settings.openalgo_url, client, owner, reload)
    # SUDARSHAN D25: each message has a button that opens Positions (sudarshan/alerts/app_link.py)
    return {"send": telegram.opening("positions").send, "read_owner": read}


def _openalgo_db(settings: Settings) -> Any:
    """openalgo.db's path, with OpenAlgo's two database modules loaded read-only; None while the
    watch is off and there is no record an earlier run left."""
    if not settings.enabled and not (settings.state_dir / c.DB_FILENAME).exists():
        return None
    from sudarshan.alerts.config import ConfigError as AlertsConfigError
    from sudarshan.alerts.owner import load_openalgo_modules, prepare_openalgo_env

    try:
        path = prepare_openalgo_env(settings.env_file, settings.app_dir)
        load_openalgo_modules()
    except AlertsConfigError as exc:
        raise ConfigError(str(exc)) from exc
    finally:
        setup_logging(settings.log_level)  # OpenAlgo's logging module replaced the handlers
    return path


def main() -> int:
    setup_logging()
    try:
        settings = Settings.from_env()
        openalgo = read_openalgo_env(settings.env_file) if settings.env_file.exists() else {}
        pepper = read_pepper(merged_env(None, openalgo))
        setup_logging(settings.log_level)
        db_path = _openalgo_db(settings)
    except ConfigError as exc:
        log.error("sudarshan-bracket cannot run: %s", exc)
        return 2
    log.info("sudarshan-bracket %s: stage %s, %s", VERSION, settings.stage,
             datetime.now(IST).strftime("%d %b %H:%M"))  # fmt: skip
    try:
        asyncio.run(_serve(settings, keys_for(pepper), db_path))
    except Exception:  # a bug: systemd restarts it
        log.exception("sudarshan-bracket stopped unexpectedly")
        return 1
    return 0
