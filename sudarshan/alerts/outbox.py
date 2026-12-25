"""Alerts waiting for Telegram, and the one path they take there: OpenAlgo's /notify.

Telegram: OpenAlgo's ``POST /api/v1/telegram/notify`` (restx_api/telegram_bot.py) with the
owner's API key and OpenAlgo username. OpenAlgo looks up the Telegram chat linked to that username
and sends with its own bot, so this service never sees the bot token or a chat id and cannot
message anyone else. ``wait_for_delivery`` makes OpenAlgo answer only after Telegram did. A
success that says "queued for delivery" means Telegram did not take it (nothing in OpenAlgo sends
that queue later), so it is tried again here a few times; any other success is a delivery.
OpenAlgo refuses while its bot is stopped (409): those messages are dropped, never held back for
later, because the owner stopped the bot. Before the key leaves, the port's listener must be this
service's own user (loopback.py).

Pace: Telegram asks for about one message per second per chat, and OpenAlgo allows /notify 30
times a minute per address. So: at least MIN_GAP_S between two messages and at most PER_MINUTE a
minute, counted across every lane of the process by one Pacer (M10.5; the class is
``sudarshan/common/pacer.py``, this module keeps the owner bot's lanes: orders, positions, market,
signals, notices and reports, in that order of service). What a fill left of its position (N17.1)
goes in the positions lane (PositionLane), never in the order lane's minute. The market alerts lane
(market/lane.py) takes at most MARKET_PER_MINUTE of those and no slot while order alerts wait,
so the order lane always keeps at least PER_MINUTE - MARKET_PER_MINUTE a minute, and a fill
during a market storm waits at most the burst pause plus one gap. Each lane sends from its own
task: a market message waiting on Telegram never holds a fill back. A burst is merged: a message
waits COALESCE_S after the first alert for the rest of the burst, then lists every order waiting
(one line per order, its newest state, and after them any notice about an order left working; up to MAX_LINES lines and MAX_CHARS characters, the rest
in the next message).

Bounded: at most MAX_PENDING orders wait. Beyond that the oldest are dropped, and the next message
says how many could not be listed. Messages OpenAlgo could not take are tried again with a growing
pause for up to MAX_AGE, then dropped with a line in the journal.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

import httpx

from sudarshan.common.pacer import Lane
from sudarshan.common.pacer import Pacer as _Pacer

from . import loopback, messages
from .orders import Alert

log = logging.getLogger("sudarshan.alerts")

NOTIFY_PATH = "/api/v1/telegram/notify"
#: OpenAlgo itself waits up to 30 s for Telegram when asked to wait for the delivery.
NOTIFY_TIMEOUT_S = 40.0
COALESCE_S = 0.3
MIN_GAP_S = 1.1
PER_MINUTE = 20
#: The market alerts lane's share of PER_MINUTE (M10.5).
MARKET_PER_MINUTE = 12
MINUTE_S = 60.0
#: How often the order lane looks again while it waits for a slot.
SLOT_POLL_S = 0.2
MAX_LINES = 15
MAX_CHARS = 3500
MAX_PENDING = 300
MAX_AGE = timedelta(minutes=30)
#: Pauses after a message OpenAlgo could not take, growing to the last one.
RETRY_S = (2.0, 5.0, 10.0, 30.0, 60.0)
#: Tries of a message Telegram did not confirm (OpenAlgo answered "queued").
UNCONFIRMED_TRIES = 3
#: The one success answer that is not a delivery (restx_api/telegram_bot.py; a test reads it).
QUEUED = "queued for delivery"
FLUSH_S = 5.0

# What one attempt came to.
SENT = "sent"  # Telegram took it
RETRY = "retry"  # OpenAlgo or Telegram could not take it now
UNCONFIRMED = "unconfirmed"  # OpenAlgo answered, Telegram did not confirm
KEY = "key"  # OpenAlgo refused the API key: read it again, then retry
DROP = "drop"  # retrying will not help (bot stopped, chat not linked)

DROP_REASONS = {
    404: "the owner's OpenAlgo account is not linked to a Telegram chat (OpenAlgo, Telegram Bot)",
    409: "OpenAlgo's Telegram bot is stopped (OpenAlgo, Telegram Bot, Start)",
}
#: A refusal that is neither of the above, in the owner's words.
REFUSED = "OpenAlgo refused the message"

# Lanes of the Pacer, in their order of service.
ORDERS, MARKET, SIGNALS, NOTICES, REPORTS = "orders", "market", "signals", "notices", "reports"
POSITIONS = "positions"
#: N17.1 (v0.24.0 review M2): what a fill left of its position ("Position closed: ...") goes in a
#: lane of its own (PositionLane), never the order lane: at most POSITIONS_PER_MINUTE messages a
#: minute (the lines waiting together go in one), none while order alerts wait, and out of the 12
#: the lanes other than orders share, so it never spends the order lane's minute and a fill's own
#: line waits at most one gap behind it. A line not sent within POSITIONS_MAX_WAIT_S is dropped.
POSITIONS_PER_MINUTE = 4
POSITIONS_MAX_WAIT_S = 60.0
#: Server notices (notices.py) and the journal's reports (a later change) share the 12 a minute
#: that are left after the order lane's 8: a notice is at most 1 a minute, a report at most 4
#: (two slots each: its text, then its file).
NOTICES_PER_MINUTE = 1
REPORTS_PER_MINUTE = 4
#: TRINETRA's changes and its watch and act alerts (signals_desk.py, AL1/AL2, design 5.2) share
#: the same 12: at most 4 a minute. The lane takes no slot while order alerts wait, so a fill
#: waits at most one gap behind a signal, and none while a market message has waited longer than
#: SIGNALS_YIELD_MARKET_S for one, so it never holds the market lane back past that.
SIGNALS_PER_MINUTE = 4
SIGNALS_YIELD_MARKET_S = 20.0
#: A server notice ready to go that has waited this long for a slot takes the next one before a
#: market alert (review L2): through a steady market storm the two would otherwise race for every
#: slot of the shared twelve, with no bound on the notice's wait. It costs the market lane at most
#: one slot a minute (the notice lane's cap).
NOTICE_WAIT_S = 60.0


def _notices_cap() -> int:
    """The notice lane's cap is ``notices.NOTICES_PER_MINUTE``, read when asked (its tests and the
    desk's own NoticePace read the same constant). Imported here, not at the top: notices.py
    imports this module."""
    from . import notices

    return notices.NOTICES_PER_MINUTE


class Pacer(_Pacer):
    """The owner bot's send slots: the lanes orders, positions, market, signals, notices and
    reports (Y18; positions: N17.1, review M2).

    A ``sudarshan.common.pacer.Pacer`` with the owner bot's numbers, read from this module when
    asked so tests can shrink them. The order lane is served first and always keeps at least
    PER_MINUTE - MARKET_PER_MINUTE a minute of its own: the other lanes together get the rest, and
    the market lane takes at most MARKET_PER_MINUTE of it. The positions lane takes at most
    POSITIONS_PER_MINUTE and none while order alerts wait. The market lane and the notices lane
    take no slot while order alerts wait; the reports lane takes none while order alerts wait or
    the market lane has messages waiting. The market lane also takes none while a notice ready to
    go has waited NOTICE_WAIT_S for a slot (the notice desk's LanePace says since when). The
    signals lane takes at most SIGNALS_PER_MINUTE, none while order alerts wait, and none while a
    market message has waited SIGNALS_YIELD_MARKET_S for a slot (the market lane says since when).
    """

    def __init__(self) -> None:
        super().__init__(
            (
                Lane(ORDERS),
                Lane(POSITIONS, lambda: POSITIONS_PER_MINUTE, yields_to=(ORDERS,)),
                Lane(
                    MARKET,
                    lambda: MARKET_PER_MINUTE,
                    yields_to=(ORDERS,),
                    yields_after=((NOTICES, lambda: NOTICE_WAIT_S),),
                ),
                Lane(
                    SIGNALS,
                    lambda: SIGNALS_PER_MINUTE,
                    yields_to=(ORDERS,),
                    yields_after=((MARKET, lambda: SIGNALS_YIELD_MARKET_S),),
                ),
                Lane(NOTICES, _notices_cap, yields_to=(ORDERS,)),
                Lane(REPORTS, lambda: REPORTS_PER_MINUTE, yields_to=(ORDERS, MARKET)),
            ),
            gap_s=lambda: MIN_GAP_S,
            per_minute=lambda: PER_MINUTE,
            minute_s=lambda: MINUTE_S,
            reserved={ORDERS: lambda: PER_MINUTE - MARKET_PER_MINUTE},
        )

    @property
    def orders_waiting(self) -> Callable[[], bool]:
        """Whether order alerts wait (the Outbox sets it; a test may set a stand-in)."""
        return lambda: self.waiting(ORDERS)

    @orders_waiting.setter
    def orders_waiting(self, waiting: Callable[[], bool]) -> None:
        self.set_waiting(ORDERS, waiting)

    @property
    def flushing_orders(self) -> bool:
        """Set while order alerts are flushed at a stop: what the other lanes sent in the last
        minute no longer counts against them, so they never lose to its share (review L10)."""
        return self.flushing_reserved

    @flushing_orders.setter
    def flushing_orders(self, value: bool) -> None:
        self.flushing_reserved = value


class Throttle:
    """Logs the first occurrence of each kind, then at most once per ``every`` seconds."""

    def __init__(self, every: float = 600.0):
        self.every, self._seen = every, {}

    def __call__(self, level: int, kind: str, message: str, *args, exc_info: bool = False) -> None:
        now = time.monotonic()
        last, quiet = self._seen.get(kind, (None, 0))
        if last is not None and now - last < self.every:
            self._seen[kind] = (last, quiet + 1)
            return
        suffix = f" ({quiet} similar suppressed)" if quiet else ""
        log.log(level, message + suffix, *args, exc_info=exc_info)
        self._seen[kind] = (now, 0)

    def exception(self, kind: str, message: str, *args) -> None:
        """A failure of this service's own code, logged as ``logger.exception`` logs one (at
        ERROR, with the traceback of the exception being handled) and throttled like the rest
        (v0.24.0 review L4: the traceback had gone only to debug, which the service never logs)."""
        self(logging.ERROR, kind, message, *args, exc_info=True)


class OpenAlgoTelegram:
    """One message to the owner's linked Telegram chat, through OpenAlgo on this server.

    Args:
        base_url: OpenAlgo on this server, ``http://127.0.0.1:5000``.
        client: The service's HTTP client (no proxies, no redirects).
        owner: Returns the Owner (username and key) in use, or None.
        reload_owner: Reads the owner from openalgo.db again (after a refused key).
    """

    def __init__(self, base_url: str, client: httpx.AsyncClient, owner, reload_owner):
        self.url = base_url.rstrip("/") + NOTIFY_PATH
        self.client = client
        self.owner = owner
        self.reload_owner = reload_owner
        self.throttle = Throttle()
        self.page = ""  # D25: the page its messages' button opens (app_link.PAGES); "" for none

    def opening(self, page: str) -> OpenAlgoTelegram:
        """This same sender, with a button under each message that opens the app on ``page`` (D25).
        OpenAlgo makes it, and only where the server's own address is set."""
        other = copy.copy(self)
        other.page = page
        return other

    async def send(self, text: str) -> str:
        return (await self.send_with_reason(text))[0]

    async def send_with_reason(self, text: str) -> tuple[str, str]:
        """The outcome, and for DROP the reason in the owner's words (else "")."""
        owner = self.owner()
        if owner is None:
            return RETRY, ""
        refused = loopback.refusal(self.url)
        if refused:
            self.throttle(logging.ERROR, "listener", "The API key is not sent to OpenAlgo: %s",
                          refused)  # fmt: skip
            return RETRY, ""
        outcome, why = await self._post(owner, text)
        if outcome == KEY:
            fresh = self.reload_owner()
            if fresh is not None and fresh.api_key != owner.api_key:
                log.info("OpenAlgo has a new API key; using it")
                outcome, why = await self._post(fresh, text)
            if outcome == KEY:
                self.throttle(logging.ERROR, "key", "OpenAlgo refused the stored API key")
                outcome = RETRY
        return outcome, why

    async def _post(self, owner, text: str) -> tuple[str, str]:
        body = {
            "apikey": owner.api_key,
            "username": owner.username,
            "message": text,
            "wait_for_delivery": True,
        }
        if self.page:
            body["open"] = self.page
        try:
            answer = await self.client.post(self.url, json=body, timeout=NOTIFY_TIMEOUT_S)
        except httpx.HTTPError:
            self.throttle(logging.WARNING, "down", "OpenAlgo did not answer; the message waits")
            return RETRY, ""
        status = answer.status_code
        if status == 200:
            try:
                said = str(answer.json().get("message", ""))
            except (ValueError, AttributeError):
                said = ""
            if QUEUED not in said.lower():
                return SENT, ""
            self.throttle(logging.WARNING, "unconfirmed", "Telegram did not confirm a message")
            return UNCONFIRMED, ""
        if status in (401, 403):
            return KEY, ""
        if status in DROP_REASONS:
            reason = DROP_REASONS[status]
            self.throttle(logging.WARNING, f"drop-{status}", "No Telegram message: %s", reason)
            return DROP, reason
        if status == 429 or status >= 500:
            self.throttle(logging.WARNING, "busy", "OpenAlgo is busy or failing; the message waits")
            return RETRY, ""
        self.throttle(logging.ERROR, "refused", "OpenAlgo refused a message; it is not sent again")
        log.debug("OpenAlgo answered %d to a message", status)
        return DROP, REFUSED


class Outbox:
    """Pending alerts, one per order (the newest state), sent in merged, paced messages.

    Args:
        send: Sends one text; returns SENT, RETRY, UNCONFIRMED or DROP.
        clock: The service clock (aware datetimes), for the age limit.
        pacer: The process's shared send slots (a private one when not given).
    """

    def __init__(
        self,
        send: Callable[[str], Awaitable[str]],
        clock: Callable[[], datetime],
        pacer: Pacer | None = None,
    ):
        self.send = send
        self.clock = clock
        self._pending: OrderedDict[str, Alert] = OrderedDict()
        self._since: float | None = None  # monotonic time the oldest pending alert arrived
        self._dropped = 0
        self.pacer = pacer or Pacer()
        self.pacer.orders_waiting = lambda: bool(self._pending)  # the market lane gives way
        self._wake = asyncio.Event()
        self._hurry = False
        self._in_flight = 0  # lines in the message being sent now
        self.throttle = Throttle()
        self.stats = {"messages": 0, "lines": 0, "dropped": 0, "failed": 0}

    def __len__(self) -> int:
        return len(self._pending)

    def add(self, alerts: list[Alert]) -> None:
        for alert in alerts:
            if alert.key in self._pending:
                self._pending[alert.key] = alert  # same place, newest state
                continue
            if len(self._pending) >= MAX_PENDING:
                self._pending.popitem(last=False)
                self._dropped += 1
                self.stats["dropped"] += 1
            self._pending[alert.key] = alert
        if self._pending:
            if self._since is None:
                self._since = time.monotonic()
            self._wake.set()

    async def run(self) -> None:
        """Send until cancelled."""
        failures = unconfirmed = 0
        while True:
            if not self._pending:
                self._wake.clear()
                await self._wake.wait()
                continue
            if not self._hurry:
                await self._sleep_until(self._since + COALESCE_S)
            await self._slot()
            batch, dropped = self._take()
            self.pacer.took(ORDERS)
            self._in_flight = len(batch)
            try:
                outcome = await self.send(self._compose(batch, dropped))
            finally:
                self._in_flight = 0
            if outcome == SENT:
                failures = unconfirmed = 0
                self.stats["messages"] += 1
                self.stats["lines"] += len(batch)
                continue
            if outcome == DROP:
                self.stats["failed"] += len(batch)
                continue
            if outcome == UNCONFIRMED:
                unconfirmed += 1
                if unconfirmed >= UNCONFIRMED_TRIES:
                    unconfirmed = 0
                    self.stats["failed"] += len(batch)
                    self.throttle(
                        logging.ERROR, "gave-up",
                        "Telegram did not confirm a message after %d tries; it is not sent again",
                        UNCONFIRMED_TRIES,
                    )  # fmt: skip
                    continue
            self._put_back(batch, dropped)
            delay = RETRY_S[min(failures, len(RETRY_S) - 1)]
            failures += 1
            await asyncio.sleep(delay)

    def left(self) -> int:
        """What a stop of the sender now would cut off: the alerts waiting, and the lines of the
        message on its way (its answer has not come)."""
        return len(self._pending) + self._in_flight

    async def flush(self, timeout: float = FLUSH_S, more: Callable[[], bool] | None = None) -> int:
        """Send what waits without the burst pause, for at most ``timeout``; returns what is left.
        Order alerts go first, and the market lane's share of the minute does not hold them.
        ``more``: while it says an alert may still be queued (at a stop, a look at the books under
        way), the flush waits for it too, within ``timeout`` (v0.25.0 review L2).

        A message on its way counts as left until its answer: the caller cancels the sender next,
        and that would cut it off."""
        self._hurry = True
        self.pacer.flushing_orders = True
        self._wake.set()
        deadline = time.monotonic() + timeout
        try:
            while (self.left() or (more is not None and more())) and time.monotonic() < deadline:
                await asyncio.sleep(0.05)
        finally:
            self.pacer.flushing_orders = False
        return self.left()

    # -- internals ------------------------------------------------------------------------------

    async def _slot(self) -> None:
        """Until the pacer gives the order lane a slot, looking again often enough to take one a
        stop's flush frees (Pacer.flushing_orders)."""
        while (wait := self.pacer.allowed_at(ORDERS) - time.monotonic()) > 0:
            await asyncio.sleep(min(wait, SLOT_POLL_S))

    @staticmethod
    async def _sleep_until(when: float) -> None:
        delay = when - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)

    def _take(self) -> tuple[list[Alert], int]:
        batch: list[Alert] = []
        dropped, self._dropped = self._dropped, 0
        # Order alerts first: a notice about an order left working (leftover.py) never takes a
        # line, or a message, ahead of a fill that waits with it.
        after = messages.AFTER_ORDER_ALERTS
        for key in sorted(self._pending, key=lambda key: self._pending[key].kind in after):
            alert = self._pending[key]
            full = len(batch) >= MAX_LINES
            if batch and (full or len(self._compose([*batch, alert], dropped)) > MAX_CHARS):
                break
            batch.append(alert)
            del self._pending[key]
        self._since = time.monotonic() if self._pending else None
        return batch, dropped

    def _put_back(self, batch: list[Alert], dropped: int) -> None:
        """Back to the front, unless a newer state of that order arrived meanwhile or it is old."""
        oldest_kept = self.clock() - MAX_AGE
        for alert in reversed(batch):
            if alert.key in self._pending:
                continue
            if alert.at < oldest_kept:
                self.stats["failed"] += 1
                age = int(MAX_AGE.total_seconds() // 60)
                self.throttle(
                    logging.ERROR, "too-old",
                    "An order alert could not be sent for %d minutes and is dropped", age,
                )  # fmt: skip
                continue
            self._pending[alert.key] = alert
            self._pending.move_to_end(alert.key, last=False)
        self._dropped += dropped
        if self._pending and self._since is None:
            self._since = time.monotonic()

    @staticmethod
    def _compose(batch: list[Alert], dropped: int) -> str:
        first = min(alert.at for alert in batch)
        last = max(alert.at for alert in batch)
        return messages.compose([alert.line for alert in batch], first, last, dropped)


class PositionLane:
    """N17.1: the lines saying what fills left of their positions, in the Pacer's positions lane
    (v0.24.0 review M2: they had spent the order lane's minute, so a later fill's own line could
    wait up to 10 s behind them). One line waits per instrument, its newest; the lines waiting
    together go in one message. Tried again while OpenAlgo cannot take them, and dropped once
    POSITIONS_MAX_WAIT_S has passed since the line was made. At a stop the lines waiting get the
    order lane's grace (``flush``), after the order alerts, and what is still left is said in the
    log; its counts are on /health beside the order lane's (``telegram_positions``).

    Args:
        send: Sends one text; returns SENT, RETRY, UNCONFIRMED or DROP.
        pacer: The process's shared send slots (the order lane's Outbox.pacer).
    """

    def __init__(self, send: Callable[[str], Awaitable[str]], pacer: Pacer):
        self.send, self.pacer = send, pacer
        self._pending: OrderedDict[str, tuple[Alert, float]] = OrderedDict()  # key: (line, until)
        self._wake = asyncio.Event()
        self._in_flight = 0  # lines in the message being sent now
        self.throttle = Throttle()
        self.stats = {"messages": 0, "lines": 0, "dropped": 0, "failed": 0}
        pacer.set_waiting(POSITIONS, lambda: bool(self._pending))

    def __len__(self) -> int:
        return len(self._pending)

    def add(self, alerts: list[Alert]) -> None:
        until = time.monotonic() + POSITIONS_MAX_WAIT_S
        for alert in alerts:
            self._pending.pop(alert.key, None)  # the instrument's newest line, in its new place
            self._pending[alert.key] = (alert, until)
        dropped = 0
        while len(self._pending) > MAX_PENDING:
            self._pending.popitem(last=False)
            dropped += 1
        if dropped:  # never quietly (review M1's left part): counted on /health and logged
            self.stats["dropped"] += dropped
            self.throttle(
                logging.WARNING, "full",
                "%s not sent: more than %d contracts' lines waited at once",
                messages.count(dropped, "line saying what a fill left of its position is",
                               "lines saying what fills left of their positions are"),
                MAX_PENDING,
            )  # fmt: skip
        if self._pending:
            self._wake.set()

    async def run(self) -> None:
        """Send until cancelled: never while order alerts wait, never over the lane's budget."""
        failures = 0
        while True:
            self._expire()
            if not self._pending:
                self._wake.clear()
                await self._wake.wait()
                continue
            wait = self.pacer.allowed_at(POSITIONS) - time.monotonic()
            if self.pacer.blocked(POSITIONS) or wait > 0:
                await asyncio.sleep(SLOT_POLL_S if wait <= 0 else min(wait, SLOT_POLL_S))
                continue
            batch = self._take()
            self.pacer.took(POSITIONS)  # no await since the slot was asked: it is still ours
            self._in_flight = len(batch)
            try:
                outcome = await self.send(Outbox._compose([alert for alert, _ in batch], 0))
            finally:
                self._in_flight = 0
            if outcome == SENT:
                failures = 0
                self.stats["messages"] += 1
                self.stats["lines"] += len(batch)
            elif outcome == DROP:
                self.stats["failed"] += len(batch)
            else:  # back to the front, unless the instrument has a newer line by now
                for alert, until in reversed(batch):
                    if alert.key not in self._pending:
                        self._pending[alert.key] = (alert, until)
                        self._pending.move_to_end(alert.key, last=False)
                await asyncio.sleep(RETRY_S[min(failures, len(RETRY_S) - 1)])
                failures += 1

    def left(self) -> int:
        """What a stop of the lane now would cut off: the lines waiting and those on their way."""
        return len(self._pending) + self._in_flight

    async def flush(self, timeout: float = FLUSH_S, more: Callable[[], bool] | None = None) -> int:
        """At a stop: the lines waiting go as the lane's rules allow (after the order alerts,
        within its pace), for at most ``timeout``; returns how many are left. It goes on while
        ``more`` says a line may still come (a look at the books under way) and while the order
        alerts flush, so a line queued during the grace gets its turn after them (v0.25.0 review
        L2: it had returned at once when nothing waited, and a line a look queued a moment later
        was neither sent nor said). A message on its way counts as left until its answer: the
        caller cancels the sender next, which would cut it off."""
        self._wake.set()
        deadline = time.monotonic() + timeout
        while (
            self.left() or self.pacer.flushing_orders or (more is not None and more())
        ) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        return self.left()

    def health(self) -> dict:
        """The lane's counts and the lines waiting now, for /health (a copy)."""
        return {**self.stats, "waiting": len(self._pending)}

    def _take(self) -> list[tuple[Alert, float]]:
        batch: list[tuple[Alert, float]] = []
        for key in list(self._pending):
            lines = [alert for alert, _ in batch] + [self._pending[key][0]]
            if batch and (len(lines) > MAX_LINES or len(Outbox._compose(lines, 0)) > MAX_CHARS):
                break
            batch.append(self._pending.pop(key))
        return batch

    def _expire(self) -> None:
        now = time.monotonic()
        late = [key for key, (_alert, until) in self._pending.items() if until <= now]
        for key in late:
            del self._pending[key]
        if late:
            self.stats["dropped"] += len(late)
            self.throttle(
                logging.INFO, "late",
                "A line saying what a fill left of its position found no Telegram slot within "
                "%.0f s and is not sent", POSITIONS_MAX_WAIT_S,
            )  # fmt: skip
