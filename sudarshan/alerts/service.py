"""sudarshan-alerts: the owner's order updates to his Telegram, as they happen (M6.8).

    Upstox Portfolio Stream Feed -> OpenAlgo's order adapter (in gunicorn) -> event bus -> ZMQ
      -> OpenAlgo's WebSocket proxy, ws://127.0.0.1:8765
      -> this service: authenticate (the owner's API key), subscribe_orders, order_update frames
      -> OrderTracker (orders.py): is this change worth a message? claimed once in alerts.db
      -> LeftoverDesk (leftover.py, M5.20): after a fill, is a closing order left working? And
         (N17.1) what the fill left of the position, on a line after the fill's own
      -> Outbox (outbox.py): merged and paced -> POST 127.0.0.1:5000/api/v1/telegram/notify
      -> OpenAlgo's Telegram bot -> the owner's linked chat

A standalone asyncio process, never inside the OpenAlgo app (no thread, scheduler or event loop is
added to gunicorn). It holds the proxy connection only on trading days inside the alert window
(08:45-16:00 IST), and through MCX's or the currency market's session while a market alert there is
Active (window.py). While any client of the owner is signed in, the proxy keeps one pooled Upstox
market-data connection for him open, so this service keeps it open through the window.

The proxy replays nothing on connect. So after every subscription the order book is read
(resync.py) and what changed while nothing was listening is told, marked as found later; a pause
longer than GAP_S inside the window is told too when anything was found, or when the book could
still not be read after the tries in RESYNC_RETRY_S, unless the pause ended before the market's
start (nothing trades before the pre-open). The last moment the stream was up is kept in
alerts.db, so a restart knows its pause.

Reconnects: a fresh read of the API key from openalgo.db for every attempt (a regenerated key is
picked up), then backoff with jitter (2 s doubling to 60 s), reset only after a connection stayed
up STABLE_AFTER_S, so an accept-then-drop loop can never become a tight storm. The key goes only
to a port this service's own user listens on (loopback.py), and the WebSocket client follows no
redirect.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import signal
import time
from collections.abc import Callable
from datetime import datetime

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI

from sudarshan.autologin.schedule import IST, TradingCalendar, hhmm
from sudarshan.tasks import cancel_and_wait

from . import __version__, loopback, messages
from .config import ConfigError, Settings, setup_logging, switched_off
from .health import health_document  # M18.1: the health document (served by the market API)
from .leftover import HELD, LeftoverDesk  # M5.20: a closing order left working, told once
from .leftover_cancel import LeftoverCanceller, canceller_for  # N10.4: cancelled, if switched on
from .market.config import MarketSettings, feed_url_of, http_port_of, market_on  # M10.1
from .notices import LanePace, NoticeDesk  # M18.x: the server's own notices (deploy, backup)
from .nudge import NudgeSender, is_sandbox, nudge_kind, receivers_for
from .orders import Alert, OrderTracker
from .outbox import OpenAlgoTelegram, Outbox, Pacer, PositionLane, Throttle
from .owner import Owner, OwnerError, load_openalgo_modules, prepare_openalgo_env, read_owner
from .phone import PhoneOutlet, outlet_for  # D13: the outbox's channel "On this phone"
from .reports_desk import (  # M15.7: the journal's reports
    ORDER_ALERTS_OFF,
    ReportDesk,
    off_reason,
    report_desk_for,
)
from .resync import Books, BookUnavailable, HeldBooks, read_books, read_held
from .signals_desk import OFF as SIGNALS_OFF  # M13.10 (AL2): TRINETRA's changes
from .signals_desk import STARTING as SIGNALS_STARTING
from .signals_desk import SignalsDesk
from .store import DB_FILENAME, Store
from .window import AlertWindow

log = logging.getLogger("sudarshan.alerts")

# Timings are module constants so the tests can shrink them.
BACKOFF_BASE_S, BACKOFF_CAP_S = 2.0, 60.0
STABLE_AFTER_S = 60.0  # a connection that lived this long resets the backoff ladder
KEY_REFUSED_S = 60.0  # the proxy refused the key: read it again after this
NOT_SUBSCRIBED_S = 30.0  # also after a refused listener
NO_OWNER_S = 60.0  # no user or no API key yet: look again after this
CLOSED_POLL_S = 30.0
#: E83: after a start, how often and how long at most a window that looks closed waits for the market
#: alerts to say whether one of theirs, on MCX or a currency, keeps it open.
OTHERS_POLL_S, OTHERS_WAIT_S = 0.2, 20.0
WATCH_EVERY_S = 1.0
TICK_S = 0.25  # how often stop orders waiting out the settle time are checked
AUTH_TIMEOUT_S = 30.0  # the proxy connects its broker adapter before it answers
ACK_TIMEOUT_S = 10.0
STOP_FLUSH_S = 5.0
SEEN_EVERY_S = 10.0  # how often the moment the stream was last up is written down
GAP_S = 10.0  # a pause longer than this inside the window is told (see the module docstring)
#: Waits before reading the order book again after a failed read, while the stream stays up:
#: about three minutes in all, as OpenAlgo can take that long to answer after a restart.
RESYNC_RETRY_S = (5.0, 10.0, 20.0, 40.0, 60.0, 60.0)
REQUEST_ID = "sudarshan-alerts"
SEEN = "stream_seen"
WS_OPTIONS = {
    "proxy": None, "open_timeout": 10, "close_timeout": 5, "ping_interval": 20,
    "ping_timeout": 20, "max_size": 1 << 20, "max_queue": 64,
}  # fmt: skip
STOPPING, WINDOW_CLOSED = "service stopping", "alert window closed"

OWNER_PROBLEMS = {
    "no_user": "OpenAlgo has no user account yet. Order alerts wait for one.",
    "no_key": (
        "No OpenAlgo API key yet. Order alerts start once one is generated in OpenAlgo "
        "(profile menu, API Key); nothing is sent until then."
    ),
    "unreadable_key": (
        "The OpenAlgo API key cannot be decrypted with the pepper and salt in OpenAlgo's .env. "
        "If they were changed, restart sudarshan-alerts."
    ),
    "database": "OpenAlgo's database could not be read. Trying again.",
}


class _Connect(connect):
    """The WebSocket client without redirects: the key must not follow one anywhere."""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


class AlertService:
    """Dependencies are passed in so the tests drive it against fakes."""

    def __init__(
        self,
        settings: Settings,
        *,
        owner_reader: Callable[[], Owner],
        clock: Callable[[], datetime] | None = None,
        pacer: Pacer | None = None,  # M10.5: one pace for every Telegram lane
        phone: PhoneOutlet | None = None,  # D13: what Telegram is told, offered to his phone too
    ):
        self.settings = settings
        self.read_owner = owner_reader
        self.clock = clock or (lambda: datetime.now(IST))
        self.pacer = pacer
        self.phone = phone
        calendar = TradingCalendar(settings.holidays_file, settings.extra_days_file)
        self.window = AlertWindow(
            calendar, settings.window, settings.always_on, settings.extra_days_file
        )
        self.owner: Owner | None = None
        self.store: Store | None = None
        self.tracker: OrderTracker | None = None
        self.outbox: Outbox | None = None
        self.positions: PositionLane | None = None  # N17.1: what a fill left, its own lane (M2)
        self.notices: NoticeDesk | None = None  # M18.x
        self.nudges: NudgeSender | None = None  # Y17: "orders changed" to the family and journal
        self.reports: ReportDesk | None = None  # M15.7: the journal's reports, as the journal says
        self.reports_off: str | None = None  # M15.7: why no report desk runs (health.py)
        self.signals: SignalsDesk | None = None  # M13.10 (AL2): TRINETRA's changes on Telegram
        self.leftovers: LeftoverDesk | None = None  # M5.20: orders left with no position behind
        self.cancels: LeftoverCanceller | None = None  # N10.4: OpenAlgo asked to cancel them
        self.client: httpx.AsyncClient | None = None
        self._stop = asyncio.Event()
        self._state, self._detail = "starting", ""
        self._owner_problem: str | None = None
        self._close_reason: str | None = None
        self._last_session_s = 0.0
        self._unchecked: datetime | None = None  # the start of a pause whose book read was cut off
        self._shut = False  # the window is closed, as this run last saw it
        self._opened: datetime | None = None  # E83: when this run saw the window open again
        self._after_close: set[asyncio.Task] = set()  # book reads the window's close let finish
        self._throttle = Throttle(300.0)
        self.stats = {"connects": 0, "updates": 0, "alerts": 0}
        #: M10.2, D9: told every order update of the owner's as it comes (market/positions.py):
        #: a note in memory, never I/O. ``state`` says whether the stream is up.
        self.on_order: Callable[[dict], None] | None = None

    # ---- lifecycle -------------------------------------------------------------------------
    async def run(self) -> None:
        if not self.settings.enabled:
            log.info("Order alerts are off (SUDARSHAN_ORDER_ALERTS=off): nothing is sent")
            self.reports_off = ORDER_ALERTS_OFF  # M15.7: reports take the same Telegram path
            self._set_state("off")
            return
        self.store = Store(self.settings.state_dir / DB_FILENAME)
        if removed := self.store.prune(self.clock()):
            log.info("forgot %d alert records older than a week", removed)
        self.tracker = OrderTracker(
            self.store, cancelled=self.settings.cancelled, sandbox=self.settings.sandbox
        )
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            self.client = client
            telegram = OpenAlgoTelegram(
                self.settings.openalgo_url, client, lambda: self.owner, self._reload_owner
            )
            # D25: each lane's messages carry a button that opens the app on its page (app_link.py)
            self.outbox = Outbox(telegram.opening("orders").send, self.clock, self.pacer)
            # N17.1 (review M2): what a fill left of its position goes in a lane of its own, so
            # it never spends the order lane's minute (outbox.POSITIONS_PER_MINUTE)
            self.positions = PositionLane(telegram.opening("positions").send, self.outbox.pacer)
            log.info(
                "sudarshan-alerts %s: window %s, cancellations %s, sandbox %s",
                __version__, self._window_text(), self.settings.cancelled,
                "on" if self.settings.sandbox else "off",
            )  # fmt: skip
            sender = asyncio.create_task(self.outbox.run(), name="order alerts: Telegram")
            ticker = asyncio.create_task(self._tick(), name="order alerts: clock")
            positions = asyncio.create_task(self.positions.run(), name="order alerts: positions")
            # M5.20: after a fill, one look at the books on a task of its own (leftover.py); the
            # fill is queued before it starts, and its notice goes after any order alert.
            self.leftovers = LeftoverDesk(self.store, self._read_held, self._queue, self.clock)
            leftovers = asyncio.create_task(self.leftovers.run(), name="order alerts: leftovers")
            # N10.4: while its setting is on, OpenAlgo is asked to cancel what the desk names,
            # on a task of its own (leftover_cancel.py); off, the default, asks nothing.
            self.cancels = self.leftovers.cancel = canceller_for(self.settings, client, self._queue,
                                                                 self.clock)  # fmt: skip
            cancels = asyncio.create_task(self.cancels.run(), name="order alerts: leftover cancel")
            # M18.x: tells what the deploy tool and the backup job recorded (notices.py). It does
            # not depend on the alert window or the order stream.
            self.notices = NoticeDesk(
                self.settings.notice_spools,
                self.store,
                telegram.send,
                self._owner_ready,
                self.clock,
                # Quiet while the market trades (failures excepted). A notice takes a slot of the
                # process's one Pacer, after the order alerts (R8, Y18).
                market_open=self.window.calendar.in_market_hours,
                pace=LanePace(self.outbox.pacer),
                phone=self.phone,  # D13
                opening=telegram.opening,  # D25
            )
            notices = asyncio.create_task(self.notices.run(), name="order alerts: server notices")
            # M13.10 (AL2): TRINETRA's changes, relayed by sudarshan-signals to the one listener
            # (market/api.py), each claimed once in alerts.db and sent in the Pacer's signals lane
            # (M10.9, M20.4: through the owner's night hours, only what TRINETRA lets wait waits)
            self.signals = SignalsDesk(
                self.store, telegram.opening("trinetra").send, self._owner_ready, self.clock,
                self.outbox.pacer,
                night_hours=self.settings.night_hours,
            )  # fmt: skip
            signals = asyncio.create_task(self.signals.run(), name="order alerts: TRINETRA")
            # M15.7: delivers while the journal says it is on; None when switched off in
            # alerts.env or unsealable (off_reason says which, on /health)
            self.reports = report_desk_for(self, telegram.opening("reports"), client)
            self.reports_off = off_reason(self.settings) if self.reports is None else None
            reports = self.reports and asyncio.create_task(self.reports.run(), name="reports")
            # Y17: after each order update, one sealed nudge to each receiver switched on (the
            # family's off by default, the journal's on unless alerts.env says off). Beside the
            # Telegram path, never in front of it (nudge.py).
            receivers = receivers_for(self.settings.nudge_family, self.settings.journal, os.environ)
            self.nudges = NudgeSender(receivers, client)
            nudger = (
                asyncio.create_task(self.nudges.run(), name="order alerts: nudges")
                if self.nudges
                else None
            )
            try:
                await self._supervise()
            finally:
                ticker.cancel()
                unfinished = list(self._after_close)
                for task in unfinished:  # a pause still unread is told as such (_resync)
                    task.cancel()
                await asyncio.gather(*unfinished, return_exceptions=True)
                # v0.25.0 review L2: a look already reading the books can still queue its lines (an
                # "Order left working" notice, a Position line). No look starts from now, the two
                # lanes' flushes wait for that one within the grace, the desk is stopped after
                # them, and what the lanes hold is counted only then: a line queued late is said.
                self.leftovers.close()
                self.cancels.close()  # N10.4: what waits is told as with the setting off

                def looking() -> bool:
                    return self.leftovers.busy() or self.cancels.busy()

                await asyncio.gather(  # M18.x: notices get the same grace
                    self.outbox.flush(STOP_FLUSH_S, looking),
                    self.positions.flush(STOP_FLUSH_S, looking),  # N17.1: after the order alerts
                    self.notices.close(STOP_FLUSH_S),
                    self.signals.close(STOP_FLUSH_S),  # M13.10: what waits goes after a restart
                    *([self.reports.close(STOP_FLUSH_S)] if self.reports else []),  # M15.7
                )
                # cancel-safe: no await from a claim to the queue in either
                await cancel_and_wait(leftovers, cancels)
                if nudger is not None:
                    await self.nudges.close()
                left, lines_left = self.outbox.left(), self.positions.left()
                if left:
                    log.warning("%s not sent before stopping",
                                messages.count(left, "order alert was", "order alerts were"))  # fmt: skip
                if lines_left:
                    log.warning("%s not sent before stopping", messages.count(
                        lines_left, "line saying what a fill left of its position was",
                        "lines saying what fills left of their positions were"))  # fmt: skip
                # A cancel lost in httpx is sent again (M15.7: the report desk's task too).
                await cancel_and_wait(sender, ticker, notices, nudger, reports, signals, positions)
                self.store.close()
                self._set_state("stopped")

    def stop(self, reason: str = "stop requested") -> None:
        if not self._stop.is_set():
            log.info("stopping: %s", reason)
            self._stop.set()

    async def signals_relay(self, message) -> dict:
        """M13.10 (AL2): the one listener's ``signals_relay`` op, answered by the signals desk.
        With order alerts switched off there is no Telegram path (409); before the desk is built
        the relay is asked to come again (503), and sudarshan-signals does."""
        from .market.api import ApiError

        if self.signals is None:
            if self._state == "off":
                raise ApiError(409, "off", SIGNALS_OFF)
            raise ApiError(503, "busy", SIGNALS_STARTING)
        return await self.signals.relay(message)

    async def _sleep(self, seconds: float) -> None:
        """Sleep, returning early when stop() is called."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), max(0.0, seconds))

    # ---- the connection supervisor -----------------------------------------------------------
    async def _supervise(self) -> None:
        failures = 0
        read_by = time.monotonic() + OTHERS_WAIT_S
        while not self._stop.is_set():
            now = self.clock()
            is_open, why = self.window.status(now)
            if not is_open and self.window.unread(now) and time.monotonic() < read_by:
                await self._sleep(OTHERS_POLL_S)  # a restart in MCX's evening: open in a moment
                continue
            if not is_open:
                if self._state != "closed":
                    self._window_closed()
                self._set_state("closed", why)
                self._shut = True
                opens = self.window.next_open(now)
                wait = CLOSED_POLL_S if opens is None else (opens - now).total_seconds()
                await self._sleep(min(CLOSED_POLL_S, max(1.0, wait)))
                failures = 0
                continue
            if self._shut:
                self._shut, self._opened = False, now
            owner = self._load_owner()
            if owner is None:
                self._set_state("waiting", self._owner_problem or "")
                await self._sleep(NO_OWNER_S)
                continue
            try:
                outcome = await self._session(owner)
            except Exception:  # a bug must cost one connection, never the service
                log.exception("the order stream failed unexpectedly")
                outcome = "error"
            if self._stop.is_set():
                break
            if outcome == "window":
                continue
            failures = failures_after(failures, self._last_session_s)
            delay = self._retry_delay(outcome, failures)
            self._set_state("backoff", f"next attempt in {delay:.0f}s")
            await self._sleep(delay)

    def _retry_delay(self, outcome: str, failures: int) -> float:
        if outcome == "key_refused":
            return KEY_REFUSED_S
        ceiling = min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** min(failures - 1, 16))
        delay = ceiling / 2 + random.uniform(0, ceiling / 2)  # "equal jitter"
        if outcome in ("not_subscribed", "refused"):
            delay = max(delay, NOT_SUBSCRIBED_S)
        return delay

    def _load_owner(self) -> Owner | None:
        """The owner and his key, read again for every connection attempt."""
        try:
            owner = self.read_owner()
        except OwnerError as exc:
            problem = exc.kind
        except Exception:
            log.exception("reading the OpenAlgo API key failed unexpectedly")
            problem = "database"
        else:
            self._use(owner)
            return owner
        if problem in ("database", "unreadable_key") and self.owner is not None:
            return self.owner  # a failed read: the key in use is the best one known
        if problem != self._owner_problem:
            log.warning(OWNER_PROBLEMS[problem])
        self.owner, self._owner_problem = None, problem
        return None

    def _owner_ready(self) -> bool:
        """M18.x: True when the owner's key is loaded, read from OpenAlgo first when it is not (the
        notices go out when the alert window is closed, when no connection has read it)."""
        return self.owner is not None or self._load_owner() is not None

    def _use(self, owner: Owner) -> None:
        if self._owner_problem is not None or self.owner is None:
            log.info("OpenAlgo API key found")
        elif owner.api_key != self.owner.api_key:
            log.info("OpenAlgo has a new API key; using it")
        self.owner, self._owner_problem = owner, None

    def _reload_owner(self) -> Owner | None:
        """After OpenAlgo refused the key: read it again. A failed read keeps the key in use."""
        try:
            owner = self.read_owner()
        except Exception:  # OwnerError or worse: the session keeps what it has
            log.debug("reading the API key again failed", exc_info=True)
            return None
        self._use(owner)
        return owner

    async def _session(self, owner: Owner) -> str:
        """One connect -> authenticate -> subscribe -> read cycle; returns how it ended."""
        self._close_reason, self._last_session_s = None, 0.0
        holder = loopback.holder(self.settings.proxy_url)
        if holder == loopback.NOBODY:
            self._throttle(
                logging.WARNING, "unreachable",
                "OpenAlgo's WebSocket proxy is not reachable; retrying",
            )  # fmt: skip
            return "unreachable"
        if holder != loopback.OURS:
            self._throttle(
                logging.ERROR, "listener", "The API key is not sent to the WebSocket proxy: %s",
                loopback.refusal(self.settings.proxy_url),
            )  # fmt: skip
            return "refused"
        started: float | None = None
        resync: asyncio.Task | None = None
        self._set_state("connecting")
        try:
            async with _Connect(self.settings.proxy_url, **WS_OPTIONS) as ws:
                # From the first moment: a stop during the sign-in must not wait for its answer.
                watchdog = asyncio.create_task(self._watchdog(ws))
                try:
                    answer = await self._handshake(ws, owner)
                    if answer != "ok":
                        self._close_reason = answer
                        await ws.close(1000, "not subscribed")
                        return answer
                    started = time.monotonic()
                    self.stats["connects"] += 1
                    self._set_state("connected", "receiving order updates")
                    pause = self._pause(self.clock())
                    self._unchecked = pause[0] if pause is not None else None
                    self._mark_seen()
                    resync = asyncio.create_task(self._resync(owner, pause))
                    async for raw in ws:
                        self._on_message(raw, owner)
                finally:
                    tasks = [watchdog]
                    if resync is not None:
                        if self._close_reason == WINDOW_CLOSED and not resync.done():
                            self._finish_after_close(resync)
                        else:
                            tasks.append(resync)
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                return self._ended("closed by OpenAlgo")
        except ConnectionClosed:
            return self._ended("dropped")
        except (OSError, TimeoutError, InvalidHandshake, InvalidURI):
            self._throttle(
                logging.WARNING, "unreachable",
                "OpenAlgo's WebSocket proxy is not reachable; retrying",
            )  # fmt: skip
            log.debug("connecting to the proxy failed", exc_info=True)
            return "unreachable"
        finally:
            if started is not None:
                self._last_session_s = time.monotonic() - started
                self._mark_seen()

    def _ended(self, how: str) -> str:
        reason = self._close_reason
        if reason in (STOPPING, WINDOW_CLOSED):
            log.info("order stream closed: %s", reason)
            return "window" if reason == WINDOW_CLOSED else "stopped"
        log.warning("The order stream was %s; reconnecting", how)
        return "dropped"

    async def _handshake(self, ws, owner: Owner) -> str:
        await ws.send(json.dumps({"action": "authenticate", "api_key": owner.api_key}))
        answer = await self._answer(ws, AUTH_TIMEOUT_S, owner, ("auth",))
        if answer is None:
            log.warning("OpenAlgo's WebSocket proxy did not answer the sign-in; retrying")
            return "no_answer"
        if answer.get("status") != "success":
            if answer.get("code") == "AUTHENTICATION_ERROR":
                self._throttle(
                    logging.WARNING, "key", "OpenAlgo's WebSocket proxy refused the API key; "
                    "reading it again in %.0f s", KEY_REFUSED_S,
                )  # fmt: skip
                return "key_refused"
            # The key was accepted (the proxy maps this connection to the owner first) but its
            # market-data broker connection is not up: no Upstox login yet today, or an expired
            # one. Order updates do not need it; they start with the next login.
            self._throttle(
                logging.INFO, "broker",
                "OpenAlgo has no working Upstox connection yet; order alerts start with the login",
            )  # fmt: skip
        await ws.send(json.dumps({"action": "subscribe_orders", "request_id": REQUEST_ID}))
        ack = await self._answer(ws, ACK_TIMEOUT_S, owner, ("subscribe_orders",))
        if ack is None or ack.get("status") != "success":
            log.warning("OpenAlgo's WebSocket proxy did not subscribe this service to orders")
            return "not_subscribed"
        return "ok"

    async def _answer(self, ws, timeout: float, owner: Owner, types: tuple[str, ...]):
        """The first reply of one of ``types`` (or an error), handling anything else meanwhile."""
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                raw = await asyncio.wait_for(ws.recv(), left)
            except TimeoutError:
                return None
            message = _json(raw)
            if message is None:
                continue
            if message.get("type") in types or message.get("status") == "error":
                return message
            self._on_message(raw, owner)
        return None

    async def _watchdog(self, ws) -> None:
        """Closes the stream cleanly on stop and when the window ends; notes it is still up."""
        seen_at = time.monotonic()
        while True:
            await self._sleep(WATCH_EVERY_S)
            if self._stop.is_set():
                self._close_reason = STOPPING
            elif not self.window.status(self.clock())[0]:
                self._close_reason = WINDOW_CLOSED
            else:
                if self._state == "connected" and time.monotonic() - seen_at >= SEEN_EVERY_S:
                    self._mark_seen()
                    seen_at = time.monotonic()
                continue
            await ws.close(1000, self._close_reason)
            return

    # ---- after a pause: the order book -------------------------------------------------------
    def _pause(self, now: datetime) -> tuple[datetime, datetime] | None:
        """From when the stream was last known up, or from the start of a pause whose book read a
        drop cut off, but not before today's window opened, to now."""
        seen = self.store.get_meta(SEEN)
        known = [datetime.fromtimestamp(seen, IST)] if seen is not None else []
        if self._unchecked is not None:
            known.append(self._unchecked)
        starts = [min(known)] if known else []
        opened = self.window.opened_at(now)
        if opened is not None:
            starts.append(opened)
        if not starts:
            return None
        start = max(starts)
        return (start, now) if start < now else None

    def _mark_seen(self) -> None:
        self.store.set_meta(SEEN, self.clock().timestamp())

    def _finish_after_close(self, resync: asyncio.Task) -> None:
        """The window closed while the book was still being read after a pause. The tries go on
        without the stream (they only read OpenAlgo's REST books): nothing after the close would
        look for that pause again, the next day's catch-up included."""
        self._after_close.add(resync)
        resync.add_done_callback(self._after_close.discard)

    async def _resync(self, owner: Owner, pause: tuple[datetime, datetime] | None) -> None:
        """Tell what changed while nothing was listening. A book that cannot be read is tried
        again (RESYNC_RETRY_S) while the stream stays up, and on past the window's close; a drop
        ends the tries, and the pause then carries into the next connection's."""
        try:
            books = await self._read_books_after_pause(owner)
        except asyncio.CancelledError:
            if self._stop.is_set() and asyncio.current_task() in self._after_close:
                self._tell_pause(pause, None)  # stopping after the close: none will look again
            raise
        self._tell_pause(pause, books)

    async def _read_books_after_pause(self, owner: Owner) -> Books | None:
        """The order book, tried RESYNC_RETRY_S times more; None when every try failed."""
        tries = 1 + len(RESYNC_RETRY_S)
        for attempt, delay in enumerate((0.0, *RESYNC_RETRY_S), 1):
            if delay:
                await asyncio.sleep(delay)
            try:
                return await read_books(self.client, self.settings.openalgo_url, owner.api_key)
            except BookUnavailable as exc:
                log.info(
                    "The order book could not be read after the pause (try %d of %d): %s",
                    attempt, tries, exc,
                )  # fmt: skip
            except Exception:
                log.exception("reading the order book after the pause failed unexpectedly")
        return None

    def _tell_pause(self, pause: tuple[datetime, datetime] | None, books: Books | None) -> None:
        """What the book showed, and the pause itself when it is worth a line. No await from here
        to the queue: a cancelled session must not leave alerts claimed in the store but never
        queued."""
        found: list[Alert] = []
        if books is not None:
            now = self.clock()
            for message in books.messages:
                alerts = self.tracker.on_update(message, now, found_later=True)
                found += alerts
                if books.live:  # M5.20: a fill found later may have left an order working
                    self._note_fill(message, alerts, heard=False)
                    # N17.1: after the note, so a new fill counts as told
                    self._learn(message, books.fills_read)
        if books is None:
            book = "unreadable"
        elif books.live:
            book = "checked"
        else:
            book = "sandbox"
            log.info("OpenAlgo is in Analyze mode, so its order book is the sandbox's")
        told = found
        since = pause and pause[0]
        if pause is not None and not found and self._opened and since < self._opened <= pause[1]:
            # E83: order alerts rest from 16:05, and an alert set on MCX at 19:29 opens them again. The
            # hours between are a pause only for what is found of them.
            pause = (self._opened, pause[1])
        if pause is not None and (pause[1] - pause[0]).total_seconds() > GAP_S:
            text = messages.gap_line(pause[0], pause[1], book)
            opens = self.window.market_opens(pause[1])
            early = opens is not None and pause[1] <= opens  # nothing trades before the pre-open
            if found or (book != "checked" and not early):
                key = f"gap:{pause[1].timestamp():.0f}"
                told = [Alert(key, "gap", 0, text, pause[1]), *found]
                if book == "unreadable":
                    log.warning("Told the owner: %s", text)
            elif book == "checked":
                log.info("%s Nothing had changed.", text)
            else:
                log.info(
                    "%s Not sent: it ended before the market's start at %s.", text, hhmm(opens)
                )
        if pause is not None and self._unchecked == since:
            self._unchecked = None  # its pause is told; one a later connection began stays
        self._queue(told)

    # ---- the data path -----------------------------------------------------------------------
    def _on_message(self, raw, owner: Owner) -> None:
        message = _json(raw)
        if message is None:
            self._throttle(logging.WARNING, "junk", "OpenAlgo sent a message that is not JSON")
            return
        if message.get("type") != "order_update":
            if message.get("status") == "error":
                self._throttle(
                    logging.WARNING, "proxy-error", "OpenAlgo's WebSocket proxy reported: %s",
                    str(message.get("message", ""))[:160],
                )  # fmt: skip
            return
        if message.get("user_id") not in (None, "", owner.username):
            return  # not the owner's account (the proxy sends only his; this is a second check)
        self.stats["updates"] += 1
        self._pass_on(message)
        try:
            alerts = self.tracker.on_update(message, self.clock())
        except Exception:  # one bad update must cost one message, never the stream
            self._throttle.exception("update", "an order update could not be handled")
            self._nudge(message)
            return
        self._queue(alerts)
        self._note_fill(message, alerts)
        self._note_sandbox(message)
        self._nudge(message)

    def _pass_on(self, message: dict) -> None:
        """M10.2, D9: a fill changes what an alert on a position counts. It must never cost an
        order alert."""
        if self.on_order is None:
            return
        try:
            self.on_order(message)
        except Exception:
            self._throttle.exception("position", "an order update could not reach market alerts")

    def _note_fill(self, message: dict, alerts: list[Alert], *, heard: bool = True) -> None:
        """M5.20: a fill asks for one look at what its instrument's working orders now mean.
        Only a note in memory here; the books are read by the desk's own task, after the alert."""
        if not alerts or self.leftovers is None:
            return
        try:
            self.leftovers.note(message, alerts, heard=heard)
        except Exception:  # the notice is an extra; it must never cost an alert
            self._throttle.exception("leftover", "a fill could not be noted for a check")

    def _note_sandbox(self, message: dict) -> None:
        """N10.4: a sandbox fill, which the desk never looks at, may have left an order the
        setting cancels. Only a note in memory; it must never cost an alert."""
        if self.cancels is None:
            return
        try:
            self.cancels.sandbox_fill(message)
        except Exception:
            self._throttle.exception("sandbox-leftover", "a sandbox fill could not be noted")

    def _learn(self, message: dict, fills_read: bool = True) -> None:
        """N17.1: what the order book showed filled after a pause, so a fill told later can say
        what it left (``fills_read`` False: the trade book was not read, review M1). Only a note
        in memory; it must never cost an alert either."""
        if self.leftovers is None:
            return
        try:
            self.leftovers.learn(message, fills_read)
        except Exception:
            self._throttle.exception("learn", "the order book's fills could not be noted")

    async def _read_held(self) -> HeldBooks:
        """M5.20: positions, then orders and trades, with the key in use (resync.read_held)."""
        if self.owner is None:
            raise BookUnavailable("no OpenAlgo API key")
        return await read_held(self.client, self.settings.openalgo_url, self.owner.api_key)

    def _nudge(self, message: dict) -> None:
        """Y17: tell the receivers switched on that an order changed (no order data goes). Only
        a note in memory here: the posts are made by tasks of their own, after the alert."""
        if not self.nudges:
            return
        try:
            self.nudges.note(nudge_kind(message), is_sandbox(message))
        except Exception:  # a nudge is only a hint; it must never cost an alert
            self._throttle.exception("nudge", "an order update could not be passed on")

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            try:
                self._queue(self.tracker.due(self.clock()))
            except Exception:
                self._throttle.exception("tick", "checking stop-order triggers failed")

    def _queue(self, alerts) -> None:
        for alert in alerts:
            log.info("order %s: %s", alert.key, alert.kind)
        if alerts:
            apart = ("gap", *messages.AFTER_ORDER_ALERTS)  # counted by their own desks
            self.stats["alerts"] += sum(1 for alert in alerts if alert.kind not in apart)
            if self.positions is not None and all(alert.kind == HELD for alert in alerts):
                # N17.1 (review M2): what fills left goes in its own lane, never the order lane's
                # minute. Beside a notice of the same look it rides in the notice's message, as
                # before, and takes no slot of its own.
                self.positions.add(alerts)
                return
            self.outbox.add(alerts)
            if self.phone is not None:  # D13: after Telegram's own, to memory only
                self.phone.orders(alerts)

    # ---- state ---------------------------------------------------------------------------------
    def _window_closed(self) -> None:
        """The day's summary (its own counts, then they start again), and the pruning."""
        if self._state not in ("starting", "off"):
            sent = self.outbox.stats if self.outbox else {}
            log.info(
                "alert window closed: %d updates, %d alerts, %d messages, %d not sent",
                self.stats["updates"], self.stats["alerts"], sent.get("messages", 0),
                sent.get("failed", 0) + sent.get("dropped", 0),
            )  # fmt: skip
            self.stats = dict.fromkeys(self.stats, 0)
            if self.outbox:
                self.outbox.stats = dict.fromkeys(self.outbox.stats, 0)
        with contextlib.suppress(Exception):
            self.store.prune(self.clock())

    def _set_state(self, state: str, detail: str = "") -> None:
        if (state, detail) != (self._state, self._detail):
            log.info("state %s -> %s%s", self._state, state, f" ({detail})" if detail else "")
            self._state, self._detail = state, detail

    @property
    def state(self) -> str:
        return self._state

    def _window_text(self) -> str:
        if self.settings.always_on:
            return "always on"
        start, end = self.settings.window
        return f"{start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d} IST"


def failures_after(failures: int, lived_s: float) -> int:
    """The backoff ladder's step after a connection that lived ``lived_s`` seconds."""
    return 1 if lived_s >= STABLE_AFTER_S else failures + 1


def _json(raw) -> dict | None:
    try:
        message = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return message if isinstance(message, dict) else None


async def _serve(service: AlertService, market=None, api=None, port: int = 0) -> None:
    loop = asyncio.get_running_loop()
    if api is not None:  # M10.1: the market alerts' sealed local API, before anything else
        api.base_health = lambda: health_document(service)  # M18.1: the one /health
        api.relay = service.signals_relay  # M13.10 (AL2): TRINETRA's changes, the signals desk
        market, api = await _open_api(api, port, market)
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _stop, service, market, f"signal {sig.name}")
    # D13: a task of its own, so a phone service that is down or stuck holds nothing else back
    phone = service.phone and asyncio.create_task(service.phone.run(), name="phone notifications")
    try:
        await asyncio.gather(service.run(), *([market.run()] if market else []))  # M10.1
    finally:
        await cancel_and_wait(phone)  # D13: what still waits there, Telegram has
        if api is not None:
            await api.close()


async def _open_api(api, port: int, market):
    """M10.1: the API on 127.0.0.1:<port>. A port that is taken keeps market alerts off (their
    claims are dropped at the feed) and order alerts carry on; no other port is tried."""
    from .market.runtime import MarketRuntime, ReleasedClaims

    try:
        await api.start(port)
    except OSError as exc:
        log.error(
            "Market alerts cannot open their local API: port %d on this server is taken (%s). "
            "Market alerts stay off; order alerts carry on. Free the port, then restart "
            "sudarshan-alerts.", port, exc.strerror or exc,
        )  # fmt: skip
        if isinstance(market, MarketRuntime):
            market = ReleasedClaims(market.config.feed_url)
        return market, None
    return market, api


def _stop(service: AlertService, market, reason: str) -> None:
    service.stop(reason)
    if market is not None:  # M10.1
        market.stop(reason)


#: Where the owner corrects a market setting: the unit's environment file (M10.1).
ALERTS_ENV = "/etc/sudarshan/alerts.env"
#: The Alerts page's line when market alerts could not start for a reason no setting explains.
NOT_STARTED = (
    "Market alerts could not start on the server; order alerts carry on. Restart "
    "sudarshan-alerts; if this stays, its journal says why."
)


def _market_settings() -> tuple[bool, MarketSettings | None, str | None]:
    """M10.1: whether market alerts are wanted, their settings, and why they are off when one
    cannot be used. Never raises: a market setting never stops order alerts (review H2), and
    a mistyped switch counts as wanted, so the Alerts page can say what to correct."""
    try:
        if not market_on():
            return False, None, None
        return True, MarketSettings.from_env(), None
    except ConfigError as exc:
        reason = (
            f"Market alerts are off: {exc}. Correct it in {ALERTS_ENV}, then restart "
            "sudarshan-alerts."
        )
        log.error("%s Order alerts carry on.", reason)
        return True, None, reason


def _market(
    settings: Settings,
    market: MarketSettings | None,
    db_path,
    pacer: Pacer,
    off: str | None = None,
):
    """M10.1: market alerts and their local API, or, off, the API saying so (``off``: why) while
    the feed drops the keys an earlier run claimed. Never raises: a failure here keeps market
    alerts off with the page saying so, and order alerts carry on (review H2)."""
    try:
        return _market_parts(settings, market, db_path, pacer, off)
    except Exception:
        log.exception("Market alerts could not start; order alerts carry on")
    try:
        return _market_parts(settings, None, db_path, pacer, NOT_STARTED)
    except Exception:
        log.exception("Market alerts' local API could not start either")
        return None, None, 0


def _market_parts(settings, market, db_path, pacer, off):
    from sudarshan.vault import (
        ALERTS_API_INFO,
        ALERTS_PUSH_INFO,
        ALERTS_SCREENER_DIGEST_INFO,
        ALERTS_SIGNALS_INFO,
        PORTFOLIO_ALERTS_API_INFO,
        SCREENER_ALERTS_API_INFO,
        WATCHLISTS_INTERNAL_INFO,
        fernet_for,
        pepper_from,
    )

    from .market.api import MarketApi, OffDesk
    from .market.desk import OwnerDesk
    from .market.runtime import MarketRuntime, ReleasedClaims

    pepper = pepper_from(os.environ)
    fernet = fernet_for(pepper, ALERTS_API_INFO)
    relay = fernet_for(pepper, ALERTS_SIGNALS_INFO)  # M13.10 (AL2): market alerts on or off
    if market is None:
        api = MarketApi(OffDesk(off), fernet, relay_fernet=relay)
        return ReleasedClaims(feed_url_of()), api, http_port_of()
    runtime = MarketRuntime(settings, market, owner_reader=lambda: read_owner(db_path),
                            pacer=pacer, openalgo_db=db_path,
                            push_fernet=fernet_for(pepper, ALERTS_PUSH_INFO),
                            members_fernet=fernet_for(pepper, WATCHLISTS_INTERNAL_INFO),
                            splits_fernet=fernet_for(pepper, PORTFOLIO_ALERTS_API_INFO),
                            years_fernet=fernet_for(pepper, SCREENER_ALERTS_API_INFO))  # fmt: skip
    digest_fernet = fernet_for(pepper, ALERTS_SCREENER_DIGEST_INFO)
    return (
        runtime,
        MarketApi(OwnerDesk(runtime), fernet, digest_fernet=digest_fernet, relay_fernet=relay),
        market.http_port,
    )


def main() -> int:
    setup_logging()
    market_wanted, market, market_off = _market_settings()  # M10.1: never stops order alerts
    try:
        if switched_off() and not market_wanted:
            log.info("Order alerts are off (SUDARSHAN_ORDER_ALERTS=off): nothing is sent")
            return 0  # the unit restarts on failure only, so it stays stopped
        settings = Settings.from_env()
        db_path = prepare_openalgo_env(settings.env_file, settings.app_dir)
        load_openalgo_modules()
        setup_logging()  # OpenAlgo's logging module replaced the handlers on import
    except ConfigError as exc:
        log.error("sudarshan-alerts cannot run: %s", exc)
        return 2
    except Exception:  # OpenAlgo's modules refused their settings at import
        log.exception("sudarshan-alerts cannot load OpenAlgo's database modules")
        return 2
    pacer = Pacer()  # M10.5: fills first, market alerts in what is left
    phone = outlet_for(os.environ)  # D13: off unless sudarshan-push says it is on
    service = AlertService(
        settings, owner_reader=lambda: read_owner(db_path), pacer=pacer, phone=phone
    )
    runtime, api, port = _market(settings, market, db_path, pacer, market_off)  # M10.1
    if hasattr(runtime, "phone"):  # D13: market alerts and the screener's results
        runtime.phone = phone
        runtime.follow_orders(service)  # M10.2, D9: a fill changes what a position alert counts
        service.window.others = runtime.other_hours  # M10.2: connected as long as such an alert is
    try:
        asyncio.run(_serve(service, runtime, api, port))
    except Exception:  # a bug: systemd restarts it
        log.exception("sudarshan-alerts stopped unexpectedly")
        return 1
    return 0
