"""The push to the owner's open screens (D17): the forming minute, and each closed one once.

    a picture moves an instrument a page holds -> Engine.changed
      -> the pusher: one push at most every PUSH_EVERY_S, with everything that changed
      -> POST 127.0.0.1:5000/sudarshan/flow/internal/push, one token sealed for op ``push`` under
         ``FLOW_PUSH_INFO``, principal ``sudarshan-flow``
      -> OpenAlgo emits ``sudarshan_flow_update`` to the room ``sudarshan:flow:owner`` only

Nothing is pushed while no page holds an instrument. A push is never sent again: each names the last
closed minute before its own (``prev``), and a page that has another one reads the day again. A push too
large for its seal is not sent, and the pages find that out the same way. The token goes only to a
port this service's own user listens on (``sudarshan.alerts.loopback``). A failure is logged once an
hour in plain words.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx
from cryptography.fernet import Fernet

from sudarshan.alerts import loopback
from sudarshan.autologin.handoff import seal
from sudarshan.flow import contract as c
from sudarshan.flow.engine import Engine

log = logging.getLogger("sudarshan.flow")

MAX_BYTES = c.SEAL_LIMITS["push"]
TIMEOUT = httpx.Timeout(3.0, connect=1.0)
SAY_EVERY_S = 3600.0


class Pusher:
    """One HTTP client to OpenAlgo and the job that uses it."""

    def __init__(self, engine: Engine, openalgo_url: str, key: Fernet,
                 every_s: float = c.PUSH_EVERY_S):  # fmt: skip
        self.engine, self.key, self.every_s = engine, key, every_s
        self.url = openalgo_url.rstrip("/") + c.PUSH_PATH
        self.client = httpx.AsyncClient(timeout=TIMEOUT, trust_env=False, follow_redirects=False)
        self.sent = 0
        self._said: dict[str, float] = {}

    async def aclose(self) -> None:
        await self.client.aclose()

    async def run(self) -> None:
        while True:
            await self.engine.changed.wait()
            self.engine.changed.clear()
            items = self.engine.updates()
            if items:
                await self.push(items)
                await asyncio.sleep(self.every_s)

    async def push(self, items: list[dict[str, Any]]) -> bool:
        """One push of these updates; False when it was not sent or not taken."""
        refused = loopback.refusal(self.url)
        if refused:
            self._say("listener", "Order flow was not pushed to the open screens: %s", refused)
            return False
        sealed = seal(self.key, c.PUSH_OP, principal=c.PRINCIPALS["push"],
                      items=[{"event": c.EVENT_UPDATE, "data": item} for item in items])  # fmt: skip
        if len(sealed) > MAX_BYTES:
            self._say(
                "size", "an update of order flow was too large to push (%d bytes)", len(sealed)
            )
            return False
        try:
            answer = await self.client.post(
                self.url, content=sealed,
                headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            )  # fmt: skip
        except httpx.HTTPError:
            self._say("down", "OpenAlgo did not take order flow's update for the open screens; a "
                      "page reads the day again when it notices")  # fmt: skip
            return False
        if answer.status_code != 200:
            self._say("refused", "OpenAlgo refused order flow's update for the open screens (it "
                      "answered %d)", answer.status_code)  # fmt: skip
            return False
        self.sent += 1
        return True

    def _say(self, kind: str, message: str, *args: Any) -> None:
        now = time.monotonic()
        if now - self._said.get(kind, -SAY_EVERY_S - 1.0) >= SAY_EVERY_S:
            self._said[kind] = now
            log.warning(message, *args)
