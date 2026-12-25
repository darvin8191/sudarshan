"""सुदर्शन / SUDARSHAN additions to the WebSocket proxy (M18.2).

Kept out of server.py so the upstream file carries only short, marked hooks:

- the broker linger: WEBSOCKET_BROKER_LINGER_SECONDS keeps a user's idle broker
  connection open for a while after their last screen closes, so a phone that
  turns its screen off and on again reuses it instead of opening a new one;
- client outboxes: each client's messages go through its own queue and sender
  task, so one slow client never holds back another;
- depth levels: Upstox streams a symbol at 5 or 30 levels, one of the two for
  every screen, so the key is held at 30 while any screen asks for 30, and a
  screen that asked for 5 is sent 5.

WebSocketProxy inherits SudarshanProxyMixin. Everything here runs on the proxy's
event loop, except _on_user_pools_cleaned, which may be called from any thread
and hands its work to the loop.
"""

from __future__ import annotations

import asyncio as aio
import json
import math
import os
import time
import weakref
from collections import deque
from typing import Any, NamedTuple

from websockets.exceptions import ConnectionClosed

from utils.logging import get_logger

from .broker_factory import add_pool_cleanup_listener, remove_pool_cleanup_listener

# The proxy's own logger, so these lines read exactly as they did in server.py.
logger = get_logger("websocket_proxy")

# How long a user's broker connection stays open after their last client leaves.
# A phone closes its live connection 5 s after the screen turns off, and without
# this every screen-on opened a new broker socket.
BROKER_LINGER_ENV = "WEBSOCKET_BROKER_LINGER_SECONDS"


def broker_linger_seconds() -> float:
    """WEBSOCKET_BROKER_LINGER_SECONDS in seconds; 0 (close at once) unless set."""
    raw = os.getenv(BROKER_LINGER_ENV, "0").strip().strip("'\"")
    try:
        seconds = float(raw or "0")
    except ValueError:
        seconds = math.nan
    if not math.isfinite(seconds) or seconds < 0:
        logger.warning(
            f"{BROKER_LINGER_ENV}={raw!r} in .env is not a number of seconds, so the "
            f"broker connection closes as soon as the last screen does. Set it to a "
            f"number such as 300, or to 0."
        )
        return 0.0
    return seconds


def holds_no_symbol(adapter) -> bool:
    """True only when the adapter provably holds no subscription at the broker.

    A pooled adapter's own map is the pool's view. The broker adapters behind it
    keep records of their own, and a record the pool has lost track of still
    streams its symbol, so each of them must be empty too.
    """
    held = getattr(adapter, "subscriptions", None)
    if held is None or len(held) > 0:
        return False
    pool = getattr(adapter, "_pool", None)
    for inner in list(getattr(pool, "adapters", None) or ()):
        inner_held = getattr(inner, "subscriptions", None)
        if inner_held is None or len(inner_held) > 0:
            return False
    return True


class BrokerLinger(NamedTuple):
    """An idle adapter kept connected, and the task ending it."""

    adapter: Any
    task: aio.Task
    loop: aio.AbstractEventLoop


def merge_ticks(older: dict, newer: dict) -> dict:
    """The newer tick of a stream, carrying what only the older one said.

    A payload leaves out the values its frame did not carry (oi, iv, greeks, the
    average price, the book totals, depth), so a newer tick replacing a waiting
    one whole would lose them: the client would keep showing old open interest
    as current. Merged, the client holds what a consumer applying both ticks in
    order holds (MarketDataManager merges each tick into the last): newer values
    win, and a nested value such as `depth` or `greeks` is replaced whole.
    """
    old_data, new_data = older.get("data"), newer.get("data")
    if not (isinstance(old_data, dict) and isinstance(new_data, dict)):
        return newer
    return {**newer, "data": {**old_data, **new_data}}


#: Levels a side of the ordinary book; Depth asked for at more is `full_d30` at Upstox.
ORDINARY_LEVELS = 5


def five_levels(data: dict) -> dict:
    """The payload with an ordinary book: itself, or a copy whose deeper book is cut."""
    book = data.get("depth")
    if not isinstance(book, dict):
        return data
    cut = {
        side: levels[:ORDINARY_LEVELS]
        for side in ("buy", "sell")
        if isinstance(levels := book.get(side), list) and len(levels) > ORDINARY_LEVELS
    }
    return {**data, "depth": {**book, **cut}} if cut else data


class LoopClock:
    """How long the proxy's event loop has been unable to run its tasks.

    The loop sometimes blocks: rebuilding a broker adapter runs Upstox's authorize
    request (a 10 s timeout) on it, twice on the retry path. While it is frozen no
    outbox can send, so that time is the server's, not the client's, and must not
    count toward a client's stall limit.

    A heartbeat task wakes every INTERVAL. How late it wakes, beyond SLACK, is time
    the loop was frozen; frozen() also counts a freeze still going on. On each beat
    the heartbeat also checks every outbox's stall (ClientOutbox.check_stall), so a
    send that never completes is caught without a timeout of its own. The task runs
    only while at least one outbox holds the clock.
    """

    INTERVAL = 0.25
    SLACK = 0.05

    def __init__(self) -> None:
        self._frozen = 0.0
        self._due: float | None = None
        self._outboxes: set[ClientOutbox] = set()
        self._task: aio.Task | None = None

    def frozen(self) -> float:
        """Seconds the loop has been frozen so far, including a freeze still going on."""
        late = 0.0
        if self._due is not None:
            late = max(0.0, time.monotonic() - self._due - self.SLACK)
        return self._frozen + late

    def hold(self, outbox: ClientOutbox) -> None:
        self._outboxes.add(outbox)
        if self._task is None:
            self._due = time.monotonic() + self.INTERVAL
            self._task = aio.get_running_loop().create_task(self._beat(), name="ws-loop-clock")

    def release(self, outbox: ClientOutbox) -> None:
        self._outboxes.discard(outbox)
        if not self._outboxes and self._task is not None:
            self._frozen = self.frozen()
            self._due = None
            self._task.cancel()
            self._task = None

    async def _beat(self) -> None:
        while True:
            await aio.sleep(max(0.0, self._due - time.monotonic()))
            now = time.monotonic()
            self._frozen += max(0.0, now - self._due - self.SLACK)
            self._due = now + self.INTERVAL
            for outbox in list(self._outboxes):
                outbox.check_stall()


_LOOP_CLOCKS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def loop_clock() -> LoopClock:
    """The LoopClock of the running event loop (one per loop, made on first use)."""
    loop = aio.get_running_loop()
    clock = _LOOP_CLOCKS.get(loop)
    if clock is None:
        clock = _LOOP_CLOCKS[loop] = LoopClock()
    return clock


class ClientOutbox:
    """One client's outgoing messages, sent in order by its own task.

    The fan-out and send_message only queue, so they never wait for a client: one
    slow phone no longer holds back another screen's ticks.

    A client that falls behind gets the newest tick, not a backlog. While a tick
    for one stream (topic and the client's mode) still waits, a newer one for that
    stream is merged into it in its place (merge_ticks), which is the
    trailing-edge coalescing server.py's fan-out comment asks for. A client that
    keeps up has nothing waiting and so gets every tick. Ticks wait as dicts and
    become JSON when sent. Replies, errors and order updates are never merged or
    dropped, and keep their order relative to ticks: a tick is merged only into
    one queued after the last of them.

    The one drop is the stall backstop: a message that has waited `stall_seconds`
    unsent, which a socket taking nothing, or so little that the oldest news it
    has not been given is that old, both come to. It is measured in time, not in
    messages, so a local consumer that pauses for a second or two loses nothing
    but merged ticks, and time the proxy's own loop was frozen does not count
    (LoopClock). The connection is then aborted without a closing handshake; the
    browser reconnects, resubscribes and starts again from fresh prices.

    Memory: one waiting tick per stream between two replies, plus the replies,
    and nothing older than the stall limit. A closed connection queues nothing.
    """

    def __init__(self, client_id, websocket, stall_seconds: float, clock: LoopClock | None = None):
        self.client_id = client_id
        self.websocket = websocket
        self.stall_seconds = stall_seconds
        self.dropped = False
        # Waiting messages, oldest first:
        # [stream or None, message, queued at, replies so far, loop frozen so far].
        self._queue: deque[list] = deque()
        self._waiting_ticks: dict[Any, list] = {}  # stream -> its tick still in _queue
        self._replies = 0  # replies (anything not a tick) queued so far
        self._sending: list | None = None  # the entry being sent
        self._wake = aio.Event()
        self._clock = clock if clock is not None else loop_clock()
        self._clock.hold(self)
        self.task = aio.get_running_loop().create_task(
            self._run(), name=f"ws-client-outbox-{client_id}"
        )

    def offer(self, message: dict | str, stream: Any = None) -> None:
        """Queue one message; never waits. `stream` marks a tick a newer one merges into."""
        if self.dropped:
            return
        if stream is not None:
            waiting = self._waiting_ticks.get(stream)
            if waiting is not None and waiting[3] == self._replies:
                older = waiting[1]
                both = isinstance(older, dict) and isinstance(message, dict)
                waiting[1] = merge_ticks(older, message) if both else message
                return
            entry = [stream, message, time.monotonic(), self._replies, self._clock.frozen()]
            self._waiting_ticks[stream] = entry
        else:
            self._replies += 1
            frame = message if isinstance(message, str) else json.dumps(message)
            entry = [None, frame, time.monotonic(), self._replies, self._clock.frozen()]
        self._queue.append(entry)
        self._wake.set()

    def _waited(self, entry: list) -> float:
        """How long the entry has waited unsent, less the time the loop was frozen."""
        return (time.monotonic() - entry[2]) - (self._clock.frozen() - entry[4])

    def check_stall(self) -> None:
        """From the loop clock: drop the client once its oldest unsent message is too old."""
        if self.dropped:
            return
        oldest = self._sending or (self._queue[0] if self._queue else None)
        if oldest is not None and self._waited(oldest) >= self.stall_seconds:
            self.drop(f"a message to it waited {self.stall_seconds:g}s unsent")

    async def _run(self) -> None:
        while True:
            if not self._queue:
                self._wake.clear()
                await self._wake.wait()
                continue
            entry = self._queue.popleft()
            stream, message = entry[0], entry[1]
            if stream is not None and self._waiting_ticks.get(stream) is entry:
                del self._waiting_ticks[stream]
            if self._waited(entry) >= self.stall_seconds:
                self.drop(f"a message to it waited {self.stall_seconds:g}s unsent")
                return
            try:
                frame = message if isinstance(message, str) else json.dumps(message)
            except (TypeError, ValueError):
                logger.exception(f"Could not encode a message for client {self.client_id}")
                continue
            self._sending = entry
            try:
                await self.websocket.send(frame)
            except ConnectionClosed:
                self._forget()  # nothing more can be sent; stop queueing
                return
            except Exception:
                logger.exception(f"Sending to client {self.client_id} failed")
                self.drop("a send to it failed")
                return
            finally:
                self._sending = None

    def drop(self, reason: str) -> None:
        """Abort the connection, with no closing handshake, so the browser reconnects."""
        if self.dropped:
            return
        self._forget()
        logger.warning(
            f"Disconnecting client {self.client_id} because {reason}. Its screen "
            f"reconnects and resubscribes by itself."
        )
        transport = getattr(self.websocket, "transport", None)
        if transport is None:
            return
        try:
            transport.abort()
        except Exception:
            logger.exception(f"Could not drop client {self.client_id}")

    def close(self) -> None:
        """The client has gone: stop the sender and forget what is queued."""
        self._forget()
        self.task.cancel()

    def _forget(self) -> None:
        self.dropped = True
        self._queue.clear()
        self._waiting_ticks.clear()
        self._clock.release(self)


class SudarshanProxyMixin:
    """The broker linger and the client outboxes, for WebSocketProxy."""

    # Class-level defaults, so a proxy built without __init__ (as the tests build
    # one) keeps upstream's behaviour: no linger at all.
    broker_linger_seconds: float = 0.0
    _linger_sleep = staticmethod(aio.sleep)

    # Per-client outboxes (see ClientOutbox): a client is dropped once a message to
    # it has waited this long, well inside the 40 s keepalive would otherwise need.
    CLIENT_SEND_STALL_SECONDS = 10.0

    # ------------------------------------------------------------------------
    # Hooks called from server.py
    # ------------------------------------------------------------------------

    def _sudarshan_init(self) -> None:
        """From __init__: read the linger setting and listen for pool teardowns.

        A pool teardown from anywhere (a login, the daily token change) also ends
        a pending linger at once, through the listener.
        """
        self.broker_linger_seconds = broker_linger_seconds()
        self._broker_lingers: dict[str, BrokerLinger] = {}
        add_pool_cleanup_listener(self._on_user_pools_cleaned)
        if self.broker_linger_seconds > 0:
            logger.info(
                f"Broker connections stay open {self.broker_linger_seconds:g}s after a "
                f"user's last screen closes ({BROKER_LINGER_ENV})"
            )

    def _close_all_outboxes(self) -> None:
        """From stop(): the client outboxes' sender tasks end with the server."""
        for client_id in list(self._outboxes()):
            self._close_outbox(client_id)

    def _end_all_lingers(self) -> None:
        """From stop(): no linger outlives the server.

        Its adapters are still in broker_adapters, and stop() disconnects them.
        """
        self._cancel_all_broker_lingers()
        remove_pool_cleanup_listener(self._on_user_pools_cleaned)

    def _keep_adapter_lingering(self, user_id, adapter, broker_name, release_failed) -> bool:
        """From cleanup_client, for the user's last client: True keeps the adapter.

        With WEBSOCKET_BROKER_LINGER_SECONDS above 0, an idle adapter (every
        subscription released) stays connected for that long, so a screen that
        comes back reuses it. Anything not provably idle is torn down at once,
        exactly as before. Flattrade and Shoonya keep their own handling.
        """
        if release_failed or broker_name in ("flattrade", "shoonya"):
            return False
        return self._begin_broker_linger(user_id, adapter, broker_name)

    def _offer_to_outbox(self, client_id, message, stream=None) -> bool:
        """From send_message and the fan-out: queue in the client's outbox.

        A reply goes in order with the client's ticks. A tick names its `stream`
        (the topic and the client's mode), so a newer tick merges into one still
        waiting. Returns False for a client without an outbox (a proxy driven
        without handle_client, as the tests do), which is then sent to directly.
        """
        outbox = self._outboxes().get(client_id)
        if outbox is None:
            return False
        outbox.offer(message, stream)
        return True

    # ------------------------------------------------------------------------
    # Depth levels: one key at Upstox, each screen its own book
    # ------------------------------------------------------------------------

    def _deep_screens(self) -> dict:
        """(symbol, exchange) -> {client_id: levels}, of the clients that asked for more than five."""
        deep = self.__dict__.get("_depth_levels")
        if deep is None:
            deep = self._depth_levels = {}
        return deep

    def _levels_wanted(self, client_id, sub_key, asked):
        """From subscribe_client: how many levels to hold the key at, this client's wish included.

        What a client asks for last is its wish: 30 when its sheet opens, 5 when it closes.
        """
        symbol, exchange, mode = sub_key
        others = {**self._deep_screens().get((symbol, exchange), {}), client_id: 0}
        return max([asked, *others.values()]) if mode == 3 and isinstance(asked, int) else asked

    def _note_levels(self, client_id, sub_key, asked) -> None:
        """The client holds the key in Depth at `asked` levels now; None when it let go of it."""
        symbol, exchange, mode = sub_key
        if mode != 3:
            return
        deep = self._deep_screens()
        if isinstance(asked, int) and asked > ORDINARY_LEVELS:
            deep.setdefault((symbol, exchange), {})[client_id] = asked
            return
        screens = deep.get((symbol, exchange))
        if screens is not None:
            screens.pop(client_id, None)
            if not screens:
                del deep[(symbol, exchange)]

    def _leave_levels(self, client_id, adapter, sub_key) -> None:
        """From a release while other clients keep the key in Depth: back to what they asked for.

        Best effort: the client is leaving whatever the broker says, and a key left deeper than
        needed is set right by the next subscribe or reconnect.
        """
        symbol, exchange, mode = sub_key
        if mode != 3 or client_id not in self._deep_screens().get((symbol, exchange), {}):
            return
        self._note_levels(client_id, sub_key, None)
        try:
            adapter.subscribe(
                symbol, exchange, mode, self._levels_wanted(client_id, sub_key, ORDINARY_LEVELS)
            )
        except Exception:
            logger.exception(f"Could not put {symbol}.{exchange} back to fewer depth levels")

    def _forget_levels(self, client_id) -> None:
        """From a client's last clean-up, and from a login change at once: its socket can close long
        after the other screens are back, and it must not hold their new feed at 30 levels."""
        for symbol, exchange in list(self._deep_screens()):
            self._note_levels(client_id, (symbol, exchange, 3), None)

    @staticmethod
    def _levels_told(asked, response):
        """The levels a subscribe answers: a client that asked for five gets five, whatever the key
        is held at; one that asked for more is told what the broker granted."""
        if isinstance(asked, int) and asked <= ORDINARY_LEVELS:
            return asked
        return response.get("actual_depth", asked)

    def _own_book(self, client_id, sub_key, data: dict) -> dict:
        """The payload as this client asked for it: the deeper book only to one that asked."""
        return data if client_id in self._deep_screens().get(sub_key[:2], {}) else five_levels(data)

    # ------------------------------------------------------------------------
    # Broker linger
    # ------------------------------------------------------------------------

    def _lingers(self) -> dict:
        """The pending lingers, user_id -> BrokerLinger (made on first use)."""
        lingers = self.__dict__.get("_broker_lingers")
        if lingers is None:
            lingers = self._broker_lingers = {}
        return lingers

    def _user_has_live_client(self, user_id) -> bool:
        return any(
            client_id in self.clients and mapped == user_id
            for client_id, mapped in self.user_mapping.items()
        )

    def _begin_broker_linger(self, user_id, adapter, broker_name) -> bool:
        """Keep an idle adapter connected for broker_linger_seconds.

        Returns True when it does; False (disconnect at once, as before) when
        the setting is 0 or the adapter cannot be shown to hold no symbols.
        """
        seconds = self.broker_linger_seconds
        if seconds <= 0 or not holds_no_symbol(adapter):
            return False
        self._cancel_broker_linger(user_id)
        loop = aio.get_running_loop()
        task = loop.create_task(
            self._broker_linger(user_id, adapter, seconds), name=f"ws-broker-linger-{user_id}"
        )
        self._lingers()[user_id] = BrokerLinger(adapter, task, loop)
        logger.info(
            "Last client for user %s disconnected. Keeping the %s connection open "
            "for %gs, with no symbols, in case a screen comes back.",
            user_id,
            broker_name or "broker",
            seconds,
        )
        return True

    async def _broker_linger(self, user_id, adapter, seconds) -> None:
        await self._linger_sleep(seconds)  # a cancel ends the task here
        entry = self._lingers().get(user_id)
        if entry is None or entry.adapter is not adapter:
            return
        del self._lingers()[user_id]
        self._close_lingering_adapter(user_id, adapter, f"no screen came back within {seconds:g}s")

    def _close_lingering_adapter(self, user_id, adapter, reason) -> None:
        """Disconnect exactly as the last client's departure did before the linger."""
        if self.broker_adapters.get(user_id) is not adapter or self._user_has_live_client(user_id):
            return  # already replaced or torn down, or a screen is back
        broker_name = self.user_broker_mapping.get(user_id)
        logger.info(
            "Disconnecting %s adapter for user %s: %s.",
            broker_name or "unknown broker",
            user_id,
            reason,
        )
        try:
            adapter.disconnect()
        except Exception:
            logger.exception(
                "Error disconnecting %s adapter for user %s",
                broker_name or "unknown broker",
                user_id,
            )
        finally:
            self.broker_adapters.pop(user_id, None)
            self.user_broker_mapping.pop(user_id, None)

    def _cancel_broker_linger(self, user_id):
        """Stop a pending linger without disconnecting; returns its adapter or None."""
        entry = self._lingers().pop(user_id, None)
        if entry is None:
            return None
        entry.task.cancel()
        return entry.adapter

    def _cancel_all_broker_lingers(self) -> None:
        for user_id in list(self._lingers()):
            self._cancel_broker_linger(user_id)

    def _end_broker_linger(self, user_id, reason) -> None:
        """A teardown elsewhere: stop the linger and close its adapter now."""
        adapter = self._cancel_broker_linger(user_id)
        if adapter is not None:
            self._close_lingering_adapter(user_id, adapter, reason)

    def _on_user_pools_cleaned(self, user_id) -> None:
        """broker_factory.cleanup_pools_for_user tore this user's pools down.

        Called from whichever thread ran the cleanup: the proxy's loop in the
        proxy process, a request thread on the development server.
        """
        entry = (self.__dict__.get("_broker_lingers") or {}).get(user_id)
        if entry is None:
            return
        reason = "its broker connections were reset (new login or token change)"
        try:
            on_loop = aio.get_running_loop() is entry.loop
        except RuntimeError:
            on_loop = False
        if on_loop:
            self._end_broker_linger(user_id, reason)
        elif not entry.loop.is_closed():
            entry.loop.call_soon_threadsafe(self._end_broker_linger, user_id, reason)

    # ------------------------------------------------------------------------
    # Client outboxes
    # ------------------------------------------------------------------------

    def _outboxes(self) -> dict:
        """client_id -> ClientOutbox (made on first use)."""
        outboxes = self.__dict__.get("_client_outboxes")
        if outboxes is None:
            outboxes = self._client_outboxes = {}
        return outboxes

    def _open_outbox(self, client_id, websocket) -> None:
        """From handle_client: everything this client is sent goes through its outbox."""
        self._close_outbox(client_id)
        self._outboxes()[client_id] = ClientOutbox(
            client_id, websocket, self.CLIENT_SEND_STALL_SECONDS
        )

    def _close_outbox(self, client_id) -> None:
        """From cleanup_client: the client has gone."""
        outbox = self._outboxes().pop(client_id, None)
        if outbox is not None:
            outbox.close()
