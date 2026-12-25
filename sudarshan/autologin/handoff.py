"""The worker's two loopback calls into OpenAlgo, sealed with a key only the two of them derive.

Why the worker calls OpenAlgo at all instead of writing the token to ``openalgo.db`` itself: the
running gunicorn worker keeps the broker token in process memory (``auth_cache`` holds even a
cached "no session" answer), loads the symbol cache in memory after the master contract download,
and runs the order-update adapter. ``upsert_auth`` and the master contract hook refresh all of
that only in the process that calls them. So the token is applied *inside* OpenAlgo, through the
same calls a manual Upstox login makes, and the worker only fetches it.

Sealing: each request body is one Fernet token (AES-CBC + HMAC-SHA256) under a key derived with
HKDF from ``API_KEY_PEPPER`` (``sudarshan.vault.keys.HANDOFF_INFO``). Only a process that can read
OpenAlgo's ``.env`` can produce one, it expires after ``SEAL_TTL_S``, and its nonce is accepted
once. The access token therefore never crosses even the loopback interface in clear, and never
lands in a request log.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import threading
import time
from collections.abc import Iterator, MutableMapping

import httpx
from cryptography.fernet import Fernet, InvalidToken

SEAL_TTL_S = 60
#: The default size limit of one sealed request; a route may give its own (cross-design X9).
MAX_SEALED_BYTES = 16_384
PREFLIGHT_PATH = "/sudarshan/autologin/internal/preflight"
REPORT_PATH = "/sudarshan/autologin/internal/report"
OPS = {"preflight": PREFLIGHT_PATH, "report": REPORT_PATH}
CONNECT_TIMEOUT_S = 3.0
#: Per call. The preflight reads and asks Upstox whether the stored token still works (at most
#: 8 s); the report stores the token, which can wait behind a held SQLite write lock for up to
#: OpenAlgo's 15 s retry budget (database/__init__.py).
READ_TIMEOUT_S = {"preflight": 15.0, "report": 20.0}


def call_max_s(op: str) -> float:
    """The longest one call can take when it uses up its timeouts (for the run budget)."""
    return CONNECT_TIMEOUT_S + READ_TIMEOUT_S[op]


class HandoffRejected(Exception):
    """A sealed request that is not genuine, has expired, or was already used."""


class NoncesFull(Exception):
    """A NonceBook holds as many nonces still valid as it may: the route answers 503 (busy),
    never forgets a nonce that could still be replayed."""


class NonceBook(MutableMapping):
    """The nonces of sealed requests, each kept until it can no longer be replayed.

    For ``open_sealed``'s ``seen``. A full book refuses a new nonce (NoncesFull) instead of
    dropping one still valid, as a full TTL cache would (cross-design X9). Size it at least
    ``2 * SEAL_TTL_S`` times the route's peak requests a second. ``lock`` guards it for callers
    on several threads: in OpenAlgo, a real lock from ``utils.real_threading``.
    """

    def __init__(self, maxsize: int, ttl_s: float = 2 * SEAL_TTL_S, *, lock=None,
                 clock=time.monotonic):  # fmt: skip
        if maxsize < 1:
            raise ValueError("a nonce book holds at least one nonce")
        self.maxsize, self.ttl_s, self._clock = maxsize, ttl_s, clock
        self.lock = lock if lock is not None else threading.RLock()
        self._until: dict[str, float] = {}

    def __contains__(self, nonce) -> bool:
        until = self._until.get(nonce)
        return until is not None and until > self._clock()

    def __getitem__(self, nonce) -> bool:
        if nonce not in self:
            raise KeyError(nonce)
        return True

    def __setitem__(self, nonce, _value) -> None:
        now = self._clock()
        if nonce not in self._until and len(self._until) >= self.maxsize:
            self._until = {seen: until for seen, until in self._until.items() if until > now}
            if len(self._until) >= self.maxsize:
                raise NoncesFull()
        self._until[nonce] = now + self.ttl_s

    def __delitem__(self, nonce) -> None:
        del self._until[nonce]

    def __iter__(self) -> Iterator[str]:
        now = self._clock()
        return iter([seen for seen, until in self._until.items() if until > now])

    def __len__(self) -> int:
        now = self._clock()
        return sum(1 for until in self._until.values() if until > now)


class LinkError(Exception):
    """OpenAlgo could not be asked (``unreachable``), asked us to wait (``busy``), refused the
    request (``rejected``) or failed (``error``)."""

    def __init__(self, kind: str, status: int | None = None):
        super().__init__(kind)
        self.kind = kind
        self.status = status


def seal(fernet: Fernet, op: str, *, now: float | None = None, **fields) -> bytes:
    body = {"op": op, "nonce": secrets.token_hex(16), **fields}
    data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return fernet.encrypt_at_time(data, int(now if now is not None else time.time()))


def read_sealed(
    fernet: Fernet,
    blob: bytes,
    *,
    op: str,
    now: float | None = None,
    ttl: int = SEAL_TTL_S,
    max_bytes: int = MAX_SEALED_BYTES,
) -> dict:
    """Verify and decrypt one sealed request for ``op`` without using it up.

    SUDARSHAN v0.27.0 (family review, finding 2): for a route that must count the request against
    its caller before anything is kept for it. Such a route follows this with ``use_nonce``; every
    other caller uses ``open_sealed``, which is the two together.

    Raises:
        HandoffRejected: wrong key, tampered, expired (or from the future), wrong op, or a nonce
            that is not one.
    """
    if not blob or len(blob) > max_bytes:
        raise HandoffRejected("size")
    try:
        plain = fernet.decrypt_at_time(blob, ttl, int(now if now is not None else time.time()))
        message = json.loads(plain.decode("utf-8"))
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise HandoffRejected("seal") from exc
    if not isinstance(message, dict) or message.get("op") != op:
        raise HandoffRejected("op")
    nonce = message.get("nonce")
    if not isinstance(nonce, str) or len(nonce) != 32:
        raise HandoffRejected("nonce")
    return message


def use_nonce(seen: MutableMapping, message: dict) -> None:
    """Record the nonce of a message ``read_sealed`` returned, so it cannot be used again.

    Raises:
        HandoffRejected: replayed.
        NoncesFull: ``seen`` is a full NonceBook: answer busy, the request was not used.
    """
    nonce = message["nonce"]
    lock = getattr(seen, "lock", None)
    with lock if lock is not None else contextlib.nullcontext():
        if nonce in seen:
            raise HandoffRejected("replay")
        seen[nonce] = True


def open_sealed(
    fernet: Fernet,
    blob: bytes,
    *,
    op: str,
    seen: MutableMapping,
    now: float | None = None,
    ttl: int = SEAL_TTL_S,
    max_bytes: int = MAX_SEALED_BYTES,
) -> dict:
    """Verify and decrypt one sealed request for ``op``; record its nonce in ``seen``.

    ``max_bytes`` is the route's limit on the sealed request (cross-design X9).

    Raises:
        HandoffRejected: wrong key, tampered, expired (or from the future), wrong op, or replayed.
        NoncesFull: ``seen`` is a full NonceBook: answer busy, the request was not used.
    """
    message = read_sealed(fernet, blob, op=op, now=now, ttl=ttl, max_bytes=max_bytes)
    use_nonce(seen, message)
    return message


class OpenAlgoLink:
    """The worker's side: one sealed POST per call, JSON back."""

    def __init__(self, base_url: str, fernet: Fernet, client: httpx.Client):
        self.base_url = base_url.rstrip("/")
        self._fernet = fernet
        self._client = client

    def call(self, op: str, **fields) -> dict:
        blob = seal(self._fernet, op, **fields)
        try:
            response = self._client.post(
                self.base_url + OPS[op],
                content=blob,
                headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
                timeout=httpx.Timeout(READ_TIMEOUT_S[op], connect=CONNECT_TIMEOUT_S),
            )
        except httpx.HTTPError as exc:
            raise LinkError("unreachable") from exc
        if response.status_code == 429:
            raise LinkError("busy", 429)  # retry shortly
        if response.status_code in (401, 403, 404):
            raise LinkError("rejected", response.status_code)
        try:
            payload = response.json()
        except ValueError as exc:
            raise LinkError("error", response.status_code) from exc
        if not isinstance(payload, dict):
            raise LinkError("error", response.status_code)
        if response.status_code >= 400 and "applied" not in payload:
            raise LinkError("error", response.status_code)
        return payload

    def preflight(self) -> dict:
        return self.call("preflight")

    def report(self, **fields) -> dict:
        return self.call("report", **fields)
