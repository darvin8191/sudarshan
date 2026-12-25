"""The outbox's second channel, "On this phone" (M10.6, D13).

What a desk hands to Telegram it also names here, and one task of this process's loop puts it in the
inbox of sudarshan-push (127.0.0.1:5589, sealed under ``PUSH_INBOX_INFO``). That service decides what
goes further: the kinds the owner turned on, once each, never late, to his phones only. This service
never talks to a push service.

* **Beside Telegram, never in front of it.** ``orders``, ``notices``, ``report``, ``market``,
  ``market_pause`` and ``screener`` only write to memory: they do not wait and do not raise, and no
  desk looks at what became of it. A phone service that is off, down or stuck costs its own task a
  few seconds and nobody else anything.
* **As Telegram is told.** Each desk names a thing where Telegram's own rules let it go: a server
  notice that waits for the market's close waits here too.
* **Off costs next to nothing.** When the service answers that it is switched off, what waits is let
  go and nothing is offered for ``OFF_S``.
* **Tried again only while it is news.** A post that failed is made again after a growing pause; a
  message past its kind's life is dropped. The inbox takes each message once, so a post made again
  after a lost answer shows nothing twice. Nothing is kept across a restart: Telegram has it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import httpx
from cryptography.fernet import Fernet

from sudarshan.push.owner import contract, inbox

from . import loopback, phone_words
from .outbox import Throttle

log = logging.getLogger("sudarshan.alerts")

PRINCIPAL = "sudarshan-alerts"
#: The rest of a burst joins the first of it: one post for a basket's fills.
GATHER_S = 0.3
BATCH = 10
WAITING_MAX = 200
#: One post, connecting and answering; the service answers once the messages are queued there.
TIMEOUT_S = 3.0
RETRY_S = (2.0, 5.0, 15.0, 30.0, 60.0)
OFF_S = 15.0
IDLE, ON, SWITCHED_OFF, DOWN = "nothing sent yet", "on", "switched off", "not answering"


class PhoneOutlet:
    """The desks' side is memory only; ``run`` is the one task that posts.

    Args:
        url: The inbox (``inbox.put_url``). fernet: its seal.
        clock: Seconds since 1970. tables: The /proc tables the listener check reads.
        client: Makes the HTTP client ``run`` holds (no proxy, no redirect).
    """

    def __init__(
        self,
        url: str,
        fernet: Fernet,
        *,
        clock: Callable[[], float] = time.time,
        tables=loopback.TCP_TABLES,
        client: Callable[[], httpx.AsyncClient] | None = None,
    ):
        self.url, self.fernet, self.clock, self.tables = url, fernet, clock, tables
        self._client = client or (
            lambda: httpx.AsyncClient(trust_env=False, follow_redirects=False)
        )
        self._waiting: OrderedDict[str, dict[str, Any]] = OrderedDict()  # id -> message
        self._wake = asyncio.Event()
        self._quiet_until = 0.0  # monotonic: the service said it is switched off
        self._throttle = Throttle(600.0)
        self.state = IDLE
        self.stats = {"offered": 0, "dropped": 0, "failed": 0}

    # ---- what the desks call ---------------------------------------------------------------
    def orders(self, alerts: Iterable) -> None:
        self._say(phone_words.orders, alerts)

    def notices(self, events: Iterable, now) -> None:
        self._say(lambda: [phone_words.notice(event, now) for event in events])

    def report(self, event, report_id: int, text: str) -> None:
        self._say(phone_words.report, event, report_id, text)

    def market(self, alert, fire, said: Mapping[str, Any]) -> None:
        self._say(phone_words.market, alert, fire, said)

    def market_pause(self, text: str, at_ms: int) -> None:
        self._say(phone_words.market_pause, text, at_ms)

    def screener(self, digest: Mapping[str, Any], said: Mapping[str, Any], at_ms: int) -> None:
        self._say(phone_words.screener, digest, said, at_ms)

    def _say(self, make: Callable, *args) -> None:
        """Word it and leave it for the task. Never waits, never raises."""
        try:
            if time.monotonic() < self._quiet_until:
                return
            made = make(*args)
            for message in made if isinstance(made, list) else [made]:
                if message is not None:
                    self._waiting.setdefault(message["id"], message)
            while len(self._waiting) > WAITING_MAX:
                self._waiting.popitem(last=False)
                self.stats["dropped"] += 1
            if self._waiting:
                self._wake.set()
        except Exception:
            self._throttle.exception("words", "a message for the phone could not be worded")

    # ---- the one task ------------------------------------------------------------------------
    async def run(self) -> None:
        """Post what waits, until cancelled (``cancel_and_wait``). A failure costs one try."""
        failures = 0
        async with self._client() as client:
            while True:
                await self._wake.wait()
                await asyncio.sleep(GATHER_S)
                try:
                    done = await self._step(client)
                except Exception:  # a bug costs what waits, never the channel
                    self._throttle.exception("post", "what waits for the phone could not be posted")
                    self._waiting.clear()
                    done = True
                failures = 0 if done else failures + 1
                if failures:
                    await asyncio.sleep(RETRY_S[min(failures, len(RETRY_S)) - 1])

    async def _step(self, client: httpx.AsyncClient) -> bool:
        """One post of what waits. False: it did not arrive, so pause before the next."""
        batch = self._next()
        if not batch:
            self._wake.clear()
            return True
        outcome = await self._post(client, batch)
        if outcome == inbox.AGAIN:
            self.stats["failed"] += 1
            self.state = DOWN
            return False
        if outcome == inbox.OFF:
            self.state, self._quiet_until = SWITCHED_OFF, time.monotonic() + OFF_S
            self._waiting.clear()
            return True
        taken = outcome == inbox.TAKEN
        self.state = ON if taken else DOWN
        self.stats["offered" if taken else "dropped"] += len(batch)
        for message in batch:
            self._waiting.pop(message["id"], None)
        return True

    def _next(self) -> list[dict[str, Any]]:
        """The oldest ``BATCH`` still worth telling; the others are let go."""
        now = self.clock() * 1000
        for ident, message in list(self._waiting.items()):
            if message["at"] + contract.BY_NAME[message["kind"]].keep_s * 1000 <= now:
                del self._waiting[ident]
                self.stats["dropped"] += 1
        return list(self._waiting.values())[:BATCH]

    async def _post(self, client: httpx.AsyncClient, batch: list[dict[str, Any]]) -> str:
        """One sealed ``put``, only to a port this service's own account holds."""
        held = loopback.holder(self.url, self.tables)
        if held != loopback.OURS:
            level = logging.INFO if held == loopback.NOBODY else logging.ERROR
            self._throttle(level, f"port-{held}", "Phone notifications: %s; nothing is put there",
                           loopback.refusal(self.url, self.tables))  # fmt: skip
            return inbox.AGAIN
        try:
            async with asyncio.timeout(TIMEOUT_S):
                answer = await client.post(
                    self.url, content=inbox.sealed(self.fernet, PRINCIPAL, batch),
                    headers={"Content-Type": "application/octet-stream",
                             "Accept": "application/json"},
                    timeout=TIMEOUT_S,
                )  # fmt: skip
        except (httpx.HTTPError, TimeoutError):
            self._throttle(logging.INFO, "down", "The phone notifications service did not answer")
            return inbox.AGAIN
        body = None
        with contextlib.suppress(ValueError):
            body = answer.json()
        outcome = inbox.meaning(answer.status_code, body)
        if outcome == inbox.REFUSED:
            self._throttle(
                logging.WARNING, "refused", "The phone notifications service refused this "
                "service's messages; if OpenAlgo's .env was changed, restart both",
            )  # fmt: skip
        return outcome

    def health(self) -> dict[str, Any]:
        """The ``phone`` block of /health: a word and counts, never a message."""
        return {"state": self.state, "waiting": len(self._waiting), **self.stats}


def outlet_for(environ: Mapping[str, str]) -> PhoneOutlet | None:
    """The channel, sealed from OpenAlgo's pepper; None (logged) when it cannot be sealed. Never
    raises: a phone never stops order alerts."""
    from sudarshan.vault import PUSH_INBOX_INFO, fernet_for, pepper_from

    try:
        return PhoneOutlet(
            inbox.put_url(environ), fernet_for(pepper_from(environ), PUSH_INBOX_INFO)
        )
    except Exception:
        log.exception("Phone notifications cannot be sealed; none are offered")
        return None
