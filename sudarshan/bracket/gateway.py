"""The watcher's questions to OpenAlgo, sealed, on this server only (M5.20).

    POST http://127.0.0.1:5000/sudarshan/bracket/internal/{look,exit,ready}

The body is one Fernet token under ``BRACKET_INTERNAL_INFO`` (60 s, one use), made by the auto-login
hand-off's ``seal``. Before each request the port's listener is looked up
(``sudarshan/alerts/loopback.py``): nothing is sent to a port another user's program holds.

**What a failed exit request means** is decided here, and it is the one thing this module must not
get wrong: only a request that surely never reached OpenAlgo (nobody listens, the connection was
refused) reads ``unreachable``, "nothing was sent". Anything after that (a timeout, a dropped
connection, an answer that cannot be read, a 5xx) reads ``unconfirmed``: it may have gone, and the
claim stays until the books settle it. An exit request is never sent twice. A 4xx of the route is
its refusal before anything was read (a seal it could not open, too many requests): nothing sent.

An exit can take as long as one Upstox call may (120 s) after two reads of its books, so its limit
is ``EXIT_TIMEOUT_S``; the engine goes on meanwhile.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

import httpx
from cryptography.fernet import Fernet

from sudarshan.alerts import loopback
from sudarshan.autologin.handoff import seal
from sudarshan.bracket import contract as c
from sudarshan.bracket.record import Claim, Record

log = logging.getLogger("sudarshan.bracket")

CONNECT_TIMEOUT_S = 2.0
#: Two reads of Upstox's books, each cut off at its own limit there.
LOOK_TIMEOUT_S = 30.0
EXIT_TIMEOUT_S = 180.0
READY_TIMEOUT_S = 5.0
#: Errors that mean the request never left: no connection was made.
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
WARN_EVERY_S = 600.0


def position_of(record: Record) -> dict[str, Any]:
    return {
        "exchange": record.exchange,
        "symbol": record.symbol,
        "product": record.product,
        "side": record.side,
    }


class Gateway:
    """One HTTP client to OpenAlgo; ``aclose`` once."""

    def __init__(self, base_url: str, fernet: Fernet, client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.fernet = fernet
        self.client = client or httpx.AsyncClient(trust_env=False, follow_redirects=False)
        self._warned: dict[str, float] = {}

    async def aclose(self) -> None:
        await self.client.aclose()

    # ---- the three questions -----------------------------------------------------------------
    async def look(self, book: str, records: list[Record]) -> dict[str, Any]:
        """What OpenAlgo's books say of these positions (``sender.look``)."""
        answer = await self._ask(
            "look", LOOK_TIMEOUT_S, book=book,
            positions=[
                # The orders of an exit that is out: the books then say what those filled.
                {**position_of(r), "exit_orders": r.claim.orders if r.claim else []}
                for r in records
            ],
        )  # fmt: skip
        return answer if answer.get("outcome") != c.UNCONFIRMED else {"outcome": c.UNREACHABLE}

    async def exit(self, record: Record, claim: Claim) -> dict[str, Any]:
        """Ask for the exit the claim names, once (``sender.exit_position``)."""
        return await self._ask(
            "exit", EXIT_TIMEOUT_S, book=record.book, position=position_of(record),
            quantity=claim.quantity, lot=record.lot, price=claim.price, leg=claim.leg,
            token=claim.token,
        )  # fmt: skip

    async def ready(self) -> dict[str, Any]:
        """Whether OpenAlgo answers and is logged in to Upstox (``sender.ready``)."""
        answer = await self._ask("ready", READY_TIMEOUT_S)
        return answer if answer.get("outcome") == "ok" else {"outcome": c.UNREACHABLE}

    # ---- the transport -------------------------------------------------------------------------
    async def _ask(self, op: str, timeout_s: float, **fields: Any) -> dict[str, Any]:
        url = f"{self.base_url}{c.INTERNAL_PREFIX}/{op}"
        refused = loopback.refusal(url)
        if refused:
            self._warn("listener", "OpenAlgo was not asked: %s", refused)
            return {"outcome": c.UNREACHABLE}
        body = seal(self.fernet, op, principal=c.INTERNAL_PRINCIPAL, **fields)
        try:
            answer = await self.client.post(
                url, content=body, headers={"Content-Type": "application/octet-stream"},
                timeout=httpx.Timeout(timeout_s, connect=CONNECT_TIMEOUT_S),
            )  # fmt: skip
        except _NEVER_SENT:
            self._warn("down", "OpenAlgo is not answering on this server")
            return {"outcome": c.UNREACHABLE}
        except httpx.HTTPError as exc:
            log.warning("no answer to a %s request (%s): it may have been acted on",
                        op, type(exc).__name__)  # fmt: skip
            return {"outcome": c.UNCONFIRMED}
        return self._read(op, answer)

    def _read(self, op: str, answer: httpx.Response) -> dict[str, Any]:
        try:
            data = answer.json()
        except ValueError:
            data = None
        if answer.status_code == 200 and isinstance(data, Mapping):
            found = data.get("data")
            if isinstance(found, Mapping) and isinstance(found.get("outcome"), str):
                return dict(found)
        if 400 <= answer.status_code < 500:
            self._warn("refused", "OpenAlgo refused a %s request (%d)", op, answer.status_code)
            return {"outcome": c.UNREACHABLE}
        log.warning("OpenAlgo answered a %s request with %d", op, answer.status_code)
        return {"outcome": c.UNCONFIRMED}

    def _warn(self, kind: str, message: str, *args: Any) -> None:
        now = time.monotonic()
        if now - self._warned.get(kind, -WARN_EVERY_S - 1.0) >= WARN_EVERY_S:
            self._warned[kind] = now
            log.warning(message, *args)
