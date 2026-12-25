"""OpenAlgo's order stream, for one thing: an order of a watched position changed (M5.20).

    OpenAlgo's WebSocket proxy, ws://127.0.0.1:8765
      -> authenticate (the owner's API key), subscribe_orders, order_update frames

The handshake is ``sudarshan-alerts``' (``sudarshan/alerts/service.py``). Nothing is decided from a
frame: a fill, a cancel or a rejection asks the engine to have the books read once, a moment later.
A working order that changed nothing held (a new stop, a trigger moved) asks for nothing. The
proxy replays nothing, so after every connect the books are read once (W6).

The connection is held only while a position is watched and its hours are near. The key goes only
to a port this service's own user listens on, and the client follows no redirect.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import Callable
from typing import Any

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidURI

from sudarshan.alerts import loopback
from sudarshan.alerts.orders import FINAL_STATES, state_of
from sudarshan.alerts.owner import Owner, OwnerError
from sudarshan.bracket import contract as c
from sudarshan.bracket.engine import Engine

log = logging.getLogger("sudarshan.bracket")

REQUEST_ID = c.SERVICE
WS_OPTIONS: dict[str, Any] = {
    "proxy": None, "open_timeout": 10, "close_timeout": 5, "ping_interval": 20,
    "ping_timeout": 20, "max_size": 1 << 20, "max_queue": 64,
}  # fmt: skip
AUTH_TIMEOUT_S = 30.0
ACK_TIMEOUT_S = 10.0
IDLE_S = 2.0
RETRY_S = (2.0, 4.0, 8.0, 16.0, 30.0, 60.0)
STABLE_AFTER_S = 60.0


class _Connect(connect):
    """The WebSocket client without redirects: the key must not follow one anywhere."""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


def matters(message: dict[str, Any]) -> bool:
    """Whether this update can have changed what is held, or ended an order."""
    try:
        filled = float(message.get("filled_quantity") or 0) > 0
    except (TypeError, ValueError):
        filled = True
    return filled or state_of(message.get("order_status")) in FINAL_STATES


class OrderStream:
    """The one connection; ``run`` until cancelled."""

    def __init__(self, url: str, engine: Engine, read_owner: Callable[[], Owner]):
        self.url, self.engine, self.read_owner = url, engine, read_owner
        self.up = False
        self._said: dict[str, float] = {}

    async def run(self) -> None:
        tries = 0
        while True:
            if not self.engine.wants_orders():
                tries = 0
                await asyncio.sleep(IDLE_S)
                continue
            began = time.monotonic()
            try:
                await self._session()
            except (OSError, TimeoutError, ConnectionClosed, InvalidHandshake, InvalidURI):
                self._say("down", "OpenAlgo's order stream is not reachable; trying again")
            except OwnerError as exc:
                self._say("owner", "OpenAlgo's API key could not be read (%s); trying again",
                          exc.kind)  # fmt: skip
            except Exception:
                log.exception("the order stream failed unexpectedly")
            finally:
                self.up = self.engine.orders_up = False
            tries = 1 if time.monotonic() - began >= STABLE_AFTER_S else tries + 1
            wait = RETRY_S[min(tries, len(RETRY_S)) - 1]
            await asyncio.sleep(wait / 2 + random.uniform(0, wait / 2))

    async def _session(self) -> None:
        """Connect, sign in, listen; returns when nothing is watched any more."""
        refused = loopback.refusal(self.url)
        if refused:
            self._say("listener", "OpenAlgo's order stream was not asked: %s", refused)
            return
        owner = await asyncio.to_thread(self.read_owner)
        async with _Connect(self.url, **WS_OPTIONS) as ws:
            await ws.send(json.dumps({"action": "authenticate", "api_key": owner.api_key}))
            answer = await self._answer(ws, AUTH_TIMEOUT_S, "auth")
            if answer is None or answer.get("code") == "AUTHENTICATION_ERROR":
                self._say("key", "OpenAlgo's order stream did not take the sign-in")
                return
            # Any other refusal is its market-data connection's, which orders do not need.
            await ws.send(json.dumps({"action": "subscribe_orders", "request_id": REQUEST_ID}))
            ack = await self._answer(ws, ACK_TIMEOUT_S, "subscribe_orders")
            if ack is None or ack.get("status") != "success":
                self._say("subscribe", "OpenAlgo did not subscribe the server watch to orders")
                return
            self.up = self.engine.orders_up = True
            self.engine.on_orders_back()
            while self.engine.wants_orders():
                try:
                    raw = await asyncio.wait_for(ws.recv(), IDLE_S)
                except TimeoutError:
                    continue
                self.on_message(raw)

    async def _answer(self, ws: Any, timeout_s: float, kind: str) -> dict[str, Any] | None:
        """The first reply of this kind (or an error), handling an update that comes before it."""
        deadline = time.monotonic() + timeout_s
        while (left := deadline - time.monotonic()) > 0:
            try:
                message = _json(await asyncio.wait_for(ws.recv(), left))
            except TimeoutError:
                return None
            if message is None:
                continue
            if message.get("type") == kind or message.get("status") == "error":
                return message
            self._update(message)
        return None

    def on_message(self, raw: Any) -> None:
        message = _json(raw)
        if message is not None:
            self._update(message)

    def _update(self, message: dict[str, Any]) -> None:
        if message.get("type") != "order_update" or not matters(message):
            return
        book = c.SANDBOX if str(message.get("mode") or "").lower() == "analyze" else c.LIVE
        self.engine.on_order(book, message.get("exchange"), message.get("symbol"))

    def _say(self, kind: str, message: str, *args: Any) -> None:
        now = time.monotonic()
        if now - self._said.get(kind, -601.0) >= 600.0:
            self._said[kind] = now
            log.warning(message, *args)


def _json(raw: Any) -> dict[str, Any] | None:
    try:
        message = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return message if isinstance(message, dict) else None
