"""The server watch's sealed local API on 127.0.0.1:5587 (M5.20).

    GET  /health    unsealed: the service's health document (states and counts, no position)
    POST /v1/<op>   one Fernet token sealed for <op> under ``BRACKET_API_INFO`` (principal owner)

The ring's transport (``sudarshan/signals/api.py``): stdlib asyncio, bound to 127.0.0.1 only, one
request a connection, a request with an Origin header refused, only the reading time-limited, one
listener for the service (R14). A seal lives 60 s, its nonce is accepted once, and the op in the
path must be the op inside it. The browser never calls this: OpenAlgo's bridge does
(``blueprints/sudarshan_bracket.py``), after it checked the owner and read the books.

Every answer is ``{"status": "success", "data": ...}`` or ``{"status": "error", "code", "message",
"field"?}`` with the message in the owner's words. While the watch is off, or its record cannot be
opened, every op's data is ``{"enabled": false, "message": ...}``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from cryptography.fernet import Fernet

from sudarshan.autologin.handoff import (
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    open_sealed,
)
from sudarshan.bracket import contract as c
from sudarshan.bracket.engine import Refused
from sudarshan.bracket.words import REFUSALS

log = logging.getLogger("sudarshan.bracket")

OP_NAMES = frozenset(op.name for op in c.OPS)
#: The bridge lets through at most 150 requests a minute; the book holds 2 x 60 s x 4 a second and
#: answers busy past it, never forgetting a nonce that could be replayed.
NONCES = 2 * SEAL_TTL_S * 4
READ_TIMEOUT_S = 5.0
MAX_HEAD = 8 * 1024
LOCAL_PEERS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
REASONS = {
    200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
    408: "Request Timeout", 409: "Conflict", 411: "Length Required", 413: "Content Too Large",
    422: "Unprocessable Content", 500: "Internal Server Error", 503: "Service Unavailable",
}  # fmt: skip


class ApiError(Exception):
    """A refusal in the owner's words."""

    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.field = status, code, message, field

    def body(self) -> dict[str, Any]:
        out = {"status": "error", "code": self.code, "message": self.message}
        return {**out, "field": self.field} if self.field else out


class Desk(Protocol):
    """What the API serves (``service.Service``)."""

    def off_message(self) -> str | None: ...

    def health(self) -> dict[str, Any]: ...

    async def op(self, name: str, args: dict[str, Any]) -> dict[str, Any]: ...


class BracketApi:
    """The listener. ``start`` raises OSError when the port is taken: the caller says so in words
    and tries again later; it never tries another port."""

    def __init__(self, desk: Desk, fernet: Fernet, *, nonces: NonceBook | None = None,
                 clock: Callable[[], float] = time.time):  # fmt: skip
        self.desk, self.fernet, self.clock = desk, fernet, clock
        self.nonces = nonces if nonces is not None else NonceBook(NONCES)
        self.server: asyncio.Server | None = None
        self._warned_at = -1e9

    async def start(self, port: int) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", port)

    @property
    def port(self) -> int | None:
        return self.server.sockets[0].getsockname()[1] if self.server else None

    async def close(self, wait_s: float = 2.0) -> None:
        if self.server is None:
            return
        self.server.close()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.server.wait_closed(), wait_s)
        self.server = None

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One request, one answer, and the connection closed on every path."""
        try:
            status, payload = await self._answer(reader, writer)
            data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
            head = (
                f"HTTP/1.1 {status} {REASONS.get(status, 'Error')}\r\n"
                f"Content-Type: application/json; charset=utf-8\r\nContent-Length: {len(data)}"
                "\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
            )
            with contextlib.suppress(ConnectionError):
                writer.write(head.encode() + data)
                await writer.drain()
        finally:
            writer.close()
        with contextlib.suppress(ConnectionError):
            await writer.wait_closed()

    async def _answer(self, reader: Any, writer: Any) -> tuple[int, Any]:
        try:
            peer = writer.get_extra_info("peername")
            if not peer or peer[0] not in LOCAL_PEERS:  # defence in depth: bound to loopback
                raise ApiError(403, "forbidden", REFUSALS["sealed"])
            try:
                method, path, length, headers = await asyncio.wait_for(
                    _read_head(reader), READ_TIMEOUT_S
                )
                _check_head(method, length, headers)
                body = await asyncio.wait_for(
                    _read_body(reader, writer, length, headers), READ_TIMEOUT_S
                )
            except TimeoutError:
                raise ApiError(408, "unavailable", REFUSALS["failed"]) from None
            return 200, await self._route(method, path, body)
        except ApiError as exc:
            return exc.status, exc.body()
        except Refused as exc:
            refusal = ApiError(c.ERROR_STATUS[exc.code], exc.code, exc.message, exc.field)
            return refusal.status, refusal.body()
        except Exception:
            log.exception("a request to the server watch's API failed")
            return 500, ApiError(500, "unavailable", REFUSALS["failed"]).body()

    async def _route(self, method: str, path: str, body: bytes) -> Any:
        if path == c.HEALTH_PATH:
            if method != "GET":
                raise ApiError(405, "bad_request", "method not allowed")
            return self.desk.health()
        op = path[len(c.OPS_PREFIX) :] if path.startswith(c.OPS_PREFIX) else None
        if op not in OP_NAMES:
            raise ApiError(404, "not_found", "not found")
        if method != "POST":
            raise ApiError(405, "bad_request", "method not allowed")
        message = self._open(op, body)
        off = self.desk.off_message()
        if off is not None:
            return {"status": "success", "data": {"enabled": False, "message": off}}
        args = message.get("args")
        if not isinstance(args, dict):
            raise ApiError(400, "bad_request", REFUSALS["bad_request"])
        return {"status": "success", "data": await self.desk.op(op, args)}

    def _open(self, op: str, body: bytes) -> dict[str, Any]:
        try:
            message = open_sealed(self.fernet, body, op=op, seen=self.nonces, now=self.clock(),
                                  max_bytes=c.SEAL_BYTES)  # fmt: skip
        except NoncesFull:
            raise ApiError(503, "unavailable", REFUSALS["failed"]) from None
        except HandoffRejected as exc:
            self._note(op, str(exc))
            raise ApiError(403, "forbidden", REFUSALS["sealed"]) from None
        if message.get("principal") != c.API_PRINCIPAL:
            self._note(op, "principal")
            raise ApiError(403, "forbidden", REFUSALS["forbidden"])
        return message

    def _note(self, op: str, reason: str) -> None:
        now = time.monotonic()
        if now - self._warned_at >= 600:
            self._warned_at = now
            log.warning("the server watch's API refused a %s request that was not sealed for it "
                        "(%s)", op, reason)  # fmt: skip


def _check_head(method: str, length: int | None, headers: dict[str, str]) -> None:
    if "origin" in headers:  # a browser page; OpenAlgo's bridge sends none
        raise ApiError(403, "forbidden", "browser requests are not accepted")
    if method == "POST" and length is None:
        raise ApiError(411, "bad_request", "Content-Length required")
    if length is not None and not 0 <= length <= c.SEAL_BYTES:
        raise ApiError(413, "bad_request", REFUSALS["too_big"])


async def _read_head(reader: asyncio.StreamReader) -> tuple[str, str, int | None, dict[str, str]]:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.LimitOverrunError, asyncio.IncompleteReadError):
        raise ApiError(400, "bad_request", "malformed HTTP request") from None
    if len(head) > MAX_HEAD:
        raise ApiError(400, "bad_request", "HTTP head too large")
    try:
        request_line, *lines = head.decode("latin-1").split("\r\n")
        method, target, _ = request_line.split(" ", 2)
        headers = {}
        for line in lines:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        declared = headers.get("content-length")
        length = int(declared) if declared is not None else None
    except ValueError:
        raise ApiError(400, "bad_request", "malformed HTTP request") from None
    return method, target.partition("?")[0].rstrip("/") or "/", length, headers


async def _read_body(reader: Any, writer: Any, length: int | None, headers: dict) -> bytes:
    if not length:
        return b""
    if headers.get("expect", "").lower() == "100-continue":
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
    try:
        return await reader.readexactly(length)
    except asyncio.IncompleteReadError:
        raise ApiError(400, "bad_request", "body shorter than Content-Length") from None
