"""The one listener of sudarshan-push, on 127.0.0.1:5589 (D13).

    GET  /health      unsealed: states and counts
    POST /v1/<op>     the body one Fernet token sealed for <op> under one of two purposes

    api    principal ``owner``                       16 KiB  the page's ops, through OpenAlgo's bridge
    inbox  principals ``sudarshan-alerts``, ``openalgo``  32 KiB  ``put``: messages to send

Which purpose a seal belongs to is which key opens it, so the side that writes messages can read or
change nothing of the owner's phones, and the page's side cannot write a message. A seal lives 60 s,
its nonce is accepted once, and the op in the path must be the op inside it. The size limit of the
path's op is checked from Content-Length before a byte of the body is read.

The ring's transport (``sudarshan/signals/api.py``): stdlib asyncio, bound to 127.0.0.1 only, one
request per connection, a request with an Origin header refused, only the reading time-limited.
Every answer is ``{"status": "success", "data": ...}`` or ``{"status": "error", "code", "message"}``
with the message in the owner's words.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, NamedTuple, Protocol

from cryptography.fernet import Fernet

from sudarshan.autologin.handoff import (
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    open_sealed,
)

from . import contract as c

log = logging.getLogger("sudarshan.push.owner")

#: The bridge lets through 90 requests a minute, and the alerts post at most four times a second:
#: the book holds 2 x 60 s x 8 a second and answers 503 past it.
NONCES = 2 * SEAL_TTL_S * 8
READ_TIMEOUT_S = 5.0
MAX_HEAD = 8 * 1024
LOCAL_PEERS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
REASONS = {
    200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
    408: "Request Timeout", 409: "Conflict", 411: "Length Required", 413: "Content Too Large",
    500: "Internal Server Error", 503: "Service Unavailable",
}  # fmt: skip
#: The largest sealed request each op takes.
LIMITS = {op: c.SEAL_LIMITS[purpose] for purpose, ops in c.PURPOSE_OPS.items() for op in ops}

Handler = Callable[[dict[str, Any], str], Awaitable[Any]]


class ApiError(Exception):
    """A refusal in the owner's words."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message

    def body(self) -> dict[str, Any]:
        return {"status": "error", "code": self.code, "message": self.message}


class Purpose(NamedTuple):
    kind: str
    fernet: Fernet
    principals: frozenset[str]
    ops: frozenset[str]
    max_bytes: int


class Desk(Protocol):
    """What the API serves."""

    handlers: Mapping[str, Handler]

    def off_message(self) -> str | None: ...

    def health(self) -> dict[str, Any]: ...


class PushApi:
    """The listener. ``start`` binds 127.0.0.1:<port> and raises OSError when it is taken: the
    caller says so in words and tries again later; it never tries another port."""

    def __init__(self, desk: Desk, keys: Mapping[str, Fernet], *,
                 clock: Callable[[], float] = time.time):  # fmt: skip
        self.desk, self.clock = desk, clock
        self.purposes = [
            Purpose(kind, keys[kind], c.PRINCIPALS[kind], c.PURPOSE_OPS[kind], c.SEAL_LIMITS[kind])
            for kind in c.PURPOSES
        ]
        self.nonces = NonceBook(NONCES)
        self.server: asyncio.Server | None = None
        self._warned = -1e9

    async def start(self, port: int) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", port)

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

    async def _answer(self, reader, writer) -> tuple[int, Any]:
        try:
            peer = writer.get_extra_info("peername")
            if not peer or peer[0] not in LOCAL_PEERS:  # defence in depth: bound to loopback
                raise ApiError(403, "forbidden", c.WORDS["sealed"])
            try:
                method, path, length, headers = await asyncio.wait_for(
                    _read_head(reader), READ_TIMEOUT_S
                )
                self._check_head(method, path, length, headers)
                sealed = await asyncio.wait_for(
                    _read_body(reader, writer, length, headers), READ_TIMEOUT_S
                )
            except TimeoutError:
                raise ApiError(408, "timeout", c.WORDS["failed"]) from None
            return 200, await self._route(method, path, sealed)
        except ApiError as exc:
            return exc.status, exc.body()
        except Exception as exc:  # its text could hold a phone's address: only its kind is logged
            log.error("A request to the phone notifications service failed (%s)", type(exc))
            return 500, ApiError(500, "failed", c.WORDS["failed"]).body()

    def _check_head(self, method: str, path: str, length: int | None, headers: dict) -> None:
        if "origin" in headers:  # a browser page; OpenAlgo's bridge sends none
            raise ApiError(403, "forbidden", "browser requests are not accepted")
        if method == "POST" and length is None:
            raise ApiError(411, "length", "Content-Length required")
        limit = LIMITS.get(_op_of(path) or "", c.SEAL_LIMITS["api"])
        if length is not None and not 0 <= length <= limit:
            raise ApiError(413, "size", c.WORDS["too_big"])

    async def _route(self, method: str, path: str, sealed: bytes) -> Any:
        if path == c.HEALTH_PATH:
            if method != "GET":
                raise ApiError(405, "method", "method not allowed")
            return self.desk.health()
        op = _op_of(path)
        if op not in LIMITS:
            raise ApiError(404, "not_found", "not found")
        if method != "POST":
            raise ApiError(405, "method", "method not allowed")
        purpose, message = self._open(op, sealed)
        principal = message.get("principal")
        if principal not in purpose.principals or op not in purpose.ops:
            self._note(op, f"principal or op under {purpose.kind}")
            raise ApiError(403, "forbidden", c.WORDS["forbidden"])
        off = self.desk.off_message()
        if off is not None:
            return {"status": "success", "data": {"enabled": False, "message": off}}
        args = message.get("args")
        if not isinstance(args, dict):
            raise ApiError(400, "bad_request", c.WORDS["bad_request"])
        return {"status": "success", "data": await self.desk.handlers[op](args, principal)}

    def _open(self, op: str, sealed: bytes) -> tuple[Purpose, dict[str, Any]]:
        """The purpose whose key opens the seal, and the message. A seal no key opens is refused;
        any other reason (expiry, the wrong op, a replayed nonce) ends the search at once."""
        reason = "seal"
        for purpose in self.purposes:
            try:
                return purpose, open_sealed(
                    purpose.fernet, sealed, op=op, seen=self.nonces, now=self.clock(),
                    max_bytes=purpose.max_bytes,
                )  # fmt: skip
            except NoncesFull:
                log.warning("Phone notifications: too many requests in two minutes; some refused")
                raise ApiError(503, "busy", c.WORDS["busy"]) from None
            except HandoffRejected as exc:
                reason = exc.args[0] if exc.args else "seal"
                if reason not in ("seal", "size"):
                    break
        self._note(op, reason)
        raise ApiError(403, "forbidden", c.WORDS["sealed"])

    def _note(self, op: str, reason: str) -> None:
        """A refused request: a warning at most once in 10 minutes."""
        now = time.monotonic()
        if now - self._warned >= 600:
            self._warned = now
            log.warning("Phone notifications: refused a %s request that was not sealed for it (%s)",
                        op, reason)  # fmt: skip


def _op_of(path: str) -> str | None:
    return path[len(c.OPS_PREFIX) :] if path.startswith(c.OPS_PREFIX) else None


async def _read_head(reader: asyncio.StreamReader) -> tuple[str, str, int | None, dict[str, str]]:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.LimitOverrunError, asyncio.IncompleteReadError):
        raise ApiError(400, "malformed", "malformed HTTP request") from None
    if len(head) > MAX_HEAD:
        raise ApiError(400, "malformed", "HTTP head too large")
    try:
        request_line, *lines = head.decode("latin-1").split("\r\n")
        method, target, _ = request_line.split(" ", 2)
        headers = {}
        for line in lines:
            field, sep, value = line.partition(":")
            if sep:
                headers[field.strip().lower()] = value.strip()
        length = headers.get("content-length")
        length = int(length) if length is not None else None
    except ValueError:
        raise ApiError(400, "malformed", "malformed HTTP request") from None
    return method, target.partition("?")[0].rstrip("/") or "/", length, headers


async def _read_body(reader, writer, length: int | None, headers: dict) -> bytes:
    if not length:
        return b""
    if headers.get("expect", "").lower() == "100-continue":
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
    try:
        return await reader.readexactly(length)
    except asyncio.IncompleteReadError:
        raise ApiError(400, "malformed", "body shorter than Content-Length") from None
