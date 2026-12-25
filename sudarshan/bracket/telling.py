"""The server watch's messages to the owner's Telegram, in order (M5.20).

Through OpenAlgo's own notify API, as every ring service's messages go
(``sudarshan.alerts.outbox.OpenAlgoTelegram``: the owner's key, only to a port this user listens
on). A message waits while OpenAlgo or Telegram is not answering, at most ``KEPT_S``: "the server
is not watching" said an hour late helps nobody. One that may have arrived is never sent again.
Telling never holds up an exit: the engine only puts a text here.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable

from sudarshan.alerts.outbox import RETRY

log = logging.getLogger("sudarshan.bracket")

KEPT_S = 900.0
KEPT_AT_MOST = 60
RETRY_S = (3.0, 6.0, 12.0, 30.0, 60.0)
#: Telegram takes about one message a second to one chat.
BETWEEN_S = 1.2


class Teller:
    """A short queue and the one task that empties it."""

    def __init__(self, send: Callable[[str], Awaitable[str]]):
        self.send = send
        self.waiting: deque[tuple[float, str]] = deque()
        self.stats = {"sent": 0, "dropped": 0}
        self._wake = asyncio.Event()

    def tell(self, text: str) -> None:
        """Queue one message; never waits and never raises."""
        while len(self.waiting) >= KEPT_AT_MOST:
            self.waiting.popleft()
            self._dropped(1, "too many were waiting")
        self.waiting.append((time.monotonic(), text))
        self._wake.set()

    async def run(self) -> None:
        tries = 0
        while True:
            if not self.waiting:
                self._wake.clear()
                await self._wake.wait()
            at, text = self.waiting[0]
            if time.monotonic() - at > KEPT_S:
                self.waiting.popleft()
                self._dropped(1, "it could not be sent for 15 minutes")
                continue
            try:
                outcome = await self.send(text)
            except Exception:
                log.exception("a message of the server watch could not be sent")
                outcome = RETRY
            if outcome == RETRY:
                tries += 1
                await asyncio.sleep(RETRY_S[min(tries, len(RETRY_S)) - 1])
                continue
            tries = 0
            if self.waiting and self.waiting[0] == (at, text):
                self.waiting.popleft()
            self.stats["sent"] += 1
            await asyncio.sleep(BETWEEN_S)

    async def flush(self, grace_s: float) -> None:
        """Give what waits a moment to go before the service stops."""
        until = time.monotonic() + grace_s
        while self.waiting and time.monotonic() < until:
            await asyncio.sleep(0.1)
        if self.waiting:
            self._dropped(len(self.waiting), "the service stopped")

    def _dropped(self, count: int, why: str) -> None:
        self.stats["dropped"] += count
        log.warning("%d message(s) of the server watch not sent: %s", count, why)
