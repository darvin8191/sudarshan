"""Local HTTP API on 127.0.0.1:5580: stdlib asyncio, JSON in and out, one request per connection.

GET  /health                        service state (also published on ZMQ topic __health__)
GET  /snapshot?keys=K1,K2           last tick per key (null when none yet); keys URL-encoded
                                    ``current``: false for a tick kept from before (E71)
GET  /snapshot/all                  every key the service has a tick for
GET  /subscriptions                 desired subscription set by mode
GET  /upstox/<path>                 Upstox market-data GETs through the REST governor (rest.py)
POST /subscribe   {"mode": M, "keys": [...]}    400 bad request, 409 over an Upstox cap
POST /unsubscribe {"keys": [...]}
GET    /claims                      every client's claims (M18.1)
PUT    /claims/<client> {"keys": {KEY: MODE}}   replace and renew; 400 bad request, 409 over a cap
DELETE /claims/<client>

FL1: every write above and every /upstox/ call carries ``Authorization: Bearer <token>`` of the
client it names (the path for /claims/<client>, X-Sudarshan-Client for the rest); 401 otherwise.
While no client has a token at all, writes stay open (client_auth.py).

The reads that say what the feed follows (/snapshot, /snapshot/all, /subscriptions) carry a
client's token too, the two lists any but the family view's (v0.26.0). /health and GET /claims
are open: states and counts, no instrument.
"""

from __future__ import annotations

import asyncio
import json
import logging
from functools import partial
from urllib.parse import SplitResult, parse_qs, urlsplit

from .subscriptions import CapError

log = logging.getLogger("sudarshan.feed.http")

MAX_BODY = 1 << 20
READ_TIMEOUT_S = 10.0
WRITE_TIMEOUT_S = 30.0  # M18.9: to hand an answer (up to 8 MiB from the governor) to its client
LOCAL_PEERS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
PATHS = {"/health", "/snapshot", "/snapshot/all", "/subscriptions", "/subscribe", "/unsubscribe",
         "/claims"}  # fmt: skip
CLAIMS = "/claims/"
CLIENT_HEADER = "x-sudarshan-client"
#: Reads that name what the owner holds and watches, and whether each is a whole list.
PRIVATE_READS = {"/snapshot": False, "/snapshot/all": True, "/subscriptions": True}
REFUSED_KEY = (
    "The price feed did not accept this request because the part of SUDARSHAN sending it did "
    "not show its key. This is a fault in SUDARSHAN itself; nothing in your settings needs "
    "changing."
)
REST = "/upstox/"  # M18.9: below it the REST governor answers, with Upstox's status and bytes
REASONS = {
    200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
    408: "Request Timeout", 409: "Conflict", 413: "Content Too Large", 500: "Internal Server Error",
    401: "Unauthorized", 429: "Too Many Requests", 502: "Bad Gateway", 503: "Service Unavailable",
    504: "Gateway Timeout",
}  # fmt: skip


class HTTPError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def is_local(peer) -> bool:
    return bool(peer) and peer[0] in LOCAL_PEERS


async def start_http(service, port: int) -> asyncio.Server:
    """Bind 127.0.0.1 only; a taken port raises OSError (a startup error, never a new port)."""
    return await asyncio.start_server(lambda r, w: _serve(service, r, w), "127.0.0.1", port)


async def _serve(service, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        if not is_local(writer.get_extra_info("peername")):  # defence in depth: bound to loopback
            raise HTTPError(403, "local clients only")
        # Only reading is time-limited: a subscribe that has started sending must finish.
        method, url, body, headers = await asyncio.wait_for(_read(reader, writer), READ_TIMEOUT_S)
        writer_name = _writer(method, url, headers)  # FL1: who is writing, None for a read
        if writer_name is not None and not service.client_tokens.allows(
            writer_name, headers.get("authorization")
        ):
            service.client_tokens.refuse(writer_name)
            raise HTTPError(401, REFUSED_KEY)
        lists = PRIVATE_READS.get(url.path.rstrip("/")) if method == "GET" else None
        if lists is not None and not service.client_tokens.reads(
            headers.get("authorization"), lists=lists
        ):
            service.client_tokens.refuse(headers.get(CLIENT_HEADER, ""), "read")
            raise HTTPError(401, REFUSED_KEY)
        if url.path.startswith(REST):  # M18.9: the governor answers, Upstox's bytes or its own
            work = service.rest.serve(method, url, headers, partial(_answer, writer))
            await _unless_gone(reader, work)
            if not writer.is_closing():  # the caller hung up before its answer: nothing to send
                writer.transport.abort()
            return
        status, payload = 200, await _route(service, method, url, body)
    except HTTPError as exc:
        status, payload = exc.status, {"error": str(exc)}
    except CapError as exc:
        status, payload = 409, {"error": str(exc)}
    except ValueError as exc:  # request validation from the service
        status, payload = 400, {"error": str(exc)}
    except TimeoutError:
        status, payload = 408, {"error": "request not received in time"}
    except Exception:
        log.exception("HTTP request failed")
        status, payload = 500, {"error": "internal error"}
    await _answer(writer, status, payload)


async def _answer(writer: asyncio.StreamWriter, status: int, payload, more=None) -> None:
    """Hand one answer to the client and close: JSON, or (M18.9) Upstox's bytes as they came,
    with the governor's headers in ``more``. M18.9: a client that has not taken it within
    WRITE_TIMEOUT_S, or has gone, is cut off, and neither its socket nor the body stays."""
    if writer.is_closing():  # answered already
        return
    if isinstance(payload, bytes):
        data = payload
    else:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    fields = {"Content-Type": "application/json"} | (more or {})
    head = (
        f"HTTP/1.1 {status} {REASONS.get(status, 'Error')}\r\n"
        + "".join(f"{name}: {value}\r\n" for name, value in fields.items())
        + f"Content-Length: {len(data)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
    )
    handed = False
    try:
        writer.write(head.encode())
        writer.write(data)  # a body of up to 8 MiB is never copied into one with the head
        async with asyncio.timeout(WRITE_TIMEOUT_S):
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        handed = True
    except (ConnectionError, TimeoutError):
        pass
    finally:
        if not handed:  # timed out, the client went, or the request was cancelled
            writer.transport.abort()


async def _unless_gone(reader: asyncio.StreamReader, work) -> None:
    """M18.9: run ``work`` (one governor request) unless its client hangs up first. A request
    whose caller has gone stops there: it neither waits for a place nor holds one, and does not
    reach Upstox if it has not yet. Any byte after the request ends the watch (one request per
    connection: nothing more is read)."""
    task, gone = asyncio.ensure_future(work), asyncio.ensure_future(_hang_up(reader))
    try:
        await asyncio.wait((task, gone), return_when=asyncio.FIRST_COMPLETED)
        if gone.done() and gone.result():
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():  # this request itself is being cancelled
                raise
    finally:
        gone.cancel()
        task.cancel()  # done by now, unless this request itself was cancelled


async def _hang_up(reader: asyncio.StreamReader) -> bool:
    """True once the client has closed its side of the connection."""
    try:
        return await reader.read(1) == b""
    except ConnectionError:
        return True


async def _read(reader, writer) -> tuple[str, SplitResult, bytes, dict[str, str]]:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
        request_line, *lines = head.decode("latin-1").split("\r\n")
        method, target, _ = request_line.split(" ", 2)
        headers = {}
        for line in lines:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        length = int(headers.get("content-length") or 0)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError):
        raise HTTPError(400, "malformed HTTP request") from None
    if "origin" in headers:  # a browser page (CSRF / DNS rebinding); local services send none
        raise HTTPError(403, "browser requests are not accepted")
    if not 0 <= length <= MAX_BODY:
        raise HTTPError(413, f"body larger than {MAX_BODY} bytes")
    if length and headers.get("expect", "").lower() == "100-continue":
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
    try:
        body = await reader.readexactly(length) if length else b""
    except asyncio.IncompleteReadError:
        raise HTTPError(400, "body shorter than Content-Length") from None
    return method, urlsplit(target), body, headers  # header names in lower case


def _writer(method: str, url: SplitResult, headers: dict[str, str]) -> str | None:
    """The client a request that needs a token says it is from; None for one that is open. A
    name the path or header does not give is "" (no token can match it once tokens exist)."""
    path = url.path.rstrip("/") or "/"
    if url.path.startswith(REST):
        return headers.get(CLIENT_HEADER, "").strip()
    if method == "POST" and path in ("/subscribe", "/unsubscribe"):
        return headers.get(CLIENT_HEADER, "").strip()
    if method in ("PUT", "DELETE") and path.startswith(CLAIMS):
        return path[len(CLAIMS) :]
    return None


def _json_object(body: bytes, example: str) -> dict:
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise HTTPError(400, "body must be JSON") from None
    if not isinstance(payload, dict):
        raise HTTPError(400, f"body must be a JSON object like {example}")
    return payload


async def _route(service, method: str, url: SplitResult, body: bytes) -> dict:
    path = url.path.rstrip("/") or "/"
    if method == "GET" and path == "/health":
        return service.health()
    if method == "GET" and path == "/snapshot/all":
        return {"ticks": service.snapshot(None)}
    if method == "GET" and path == "/snapshot":
        raw = ",".join(parse_qs(url.query).get("keys", []))
        keys = [k.strip() for k in raw.split(",") if k.strip()]
        if not keys:
            raise HTTPError(400, "give ?keys=KEY1,KEY2 (URL-encoded) or use /snapshot/all")
        return {"ticks": service.snapshot(keys)}
    if method == "GET" and path == "/subscriptions":
        return service.subscriptions()
    if method == "POST" and path in ("/subscribe", "/unsubscribe"):
        payload = _json_object(body, '{"mode": "ltpc", "keys": [...]}')
        if path == "/subscribe":
            return await service.subscribe(payload.get("mode"), payload.get("keys"))
        return await service.unsubscribe(payload.get("keys"))
    if method == "GET" and path == "/claims":
        return service.claims_view()
    if path.startswith(CLAIMS) and method in ("PUT", "DELETE"):
        client = path[len(CLAIMS) :]
        if method == "DELETE":
            return await service.drop_claims(client)
        payload = _json_object(body, '{"keys": {"NSE_EQ|INE002A01018": "full"}}')
        return await service.put_claims(client, payload.get("keys"))
    if path in PATHS or path.startswith(CLAIMS):
        raise HTTPError(405, "method not allowed")
    raise HTTPError(404, "not found")
