"""One read of a SUDARSHAN service on this server, for a part of the family view (v0.27.0).

Some of what the owner can share lives in a ring service (the screener, the journal, the portfolio,
TRINETRA's view). OpenAlgo's bridges ask those services for the owner's pages, each request sealed
under the service's own purpose; this asks the same way, as the owner, in OpenAlgo's process. The
family service never gets such a key and never reaches those ports: it learns what the publisher
cut out of the answer.

Only the reads in ``READS`` can be asked: no op that writes, sends or orders is there, and an op
that is not there raises before anything is sent. Who listens on the port is looked up first
(``sudarshan.alerts.loopback``), as every bridge does. A read waits 3 s, is never repeated, and
ends in one of three ways: its data, ``Off`` (the service, or that feature of it, is switched off on
the server) or ``Down``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any, NamedTuple

import httpx

from sudarshan.alerts import loopback
from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import seal
from sudarshan.vault import (
    JOURNAL_API_INFO,
    PORTFOLIO_API_INFO,
    SCREENER_API_INFO,
    SIGNALS_API_INFO,
    fernet_for,
    pepper_from,
)
from utils.httpx_client import get_httpx_client
from utils.lazy import LazyInit
from utils.logging import get_logger

logger = get_logger(__name__)

PRINCIPAL = "owner"
TIMEOUT = httpx.Timeout(3.0, connect=1.0)
MAX_BODY = 4 << 20


class Service(NamedTuple):
    port: int
    seal: LazyInit
    #: The settings its own bridge reads: ``SUDARSHAN_<name>_HTTP_PORT`` and ``_API_URL``.
    setting: str


def _seal(info: bytes, name: str) -> LazyInit:
    return LazyInit(lambda: fernet_for(pepper_from(os.environ), info), f"family-ring-{name}")


SERVICES = {
    "screener": Service(5584, _seal(SCREENER_API_INFO, "screener"), "SCREENER"),
    "journal": Service(5586, _seal(JOURNAL_API_INFO, "journal"), "JOURNAL"),
    "portfolio": Service(5583, _seal(PORTFOLIO_API_INFO, "portfolio"), "PORTFOLIO"),
    "signals": Service(5588, _seal(SIGNALS_API_INFO, "signals"), "SIGNALS"),
}
#: Every op a part may ask, by service. Reads only, each named here: a new one is a decision.
READS: dict[str, frozenset[str]] = {
    "screener": frozenset({"state", "results", "runs"}),
    "journal": frozenset({"analytics"}),
    "portfolio": frozenset({"goals_list", "networth_close"}),
    "signals": frozenset({"state"}),
}


class Off(Exception):
    """The service is switched off on this server."""


class Down(Exception):
    """The service gave no usable answer just now."""


def url_of(name: str) -> str:
    """The service's address on this server, as its own bridge finds it; never another host."""
    service = SERVICES[name]
    port = (os.environ.get(f"SUDARSHAN_{service.setting}_HTTP_PORT") or "").strip()
    known = int(port) if port.isdecimal() and 0 < int(port) < 65536 else service.port
    fallback = f"http://127.0.0.1:{known}"
    url = (os.environ.get(f"SUDARSHAN_{service.setting}_API_URL") or fallback).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else fallback


def ask(name: str, op: str, args: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The data of one read, or ``Off`` or ``Down``."""
    if op not in READS.get(name, frozenset()):
        raise ValueError(f"the family's publisher does not ask {name} for {op}")
    url = url_of(name)
    if loopback.holder(url) != loopback.OURS:
        raise Down(name)
    blob = seal(SERVICES[name].seal.get(), op, principal=PRINCIPAL, args=dict(args or {}))
    try:
        with get_httpx_client().stream(
            "POST", f"{url}/v1/{op}", content=blob, timeout=TIMEOUT, follow_redirects=False,
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
        ) as answer:  # fmt: skip
            raw = bytearray()
            for chunk in answer.iter_bytes():
                raw += chunk
                if len(raw) > MAX_BODY:
                    raise Down(name)
        body = json.loads(raw)
    except (httpx.HTTPError, ValueError) as exc:
        raise Down(name) from exc
    body = body if isinstance(body, dict) else {}
    if isinstance(body.get("error"), dict) and body["error"].get("code") == "not_ready":
        raise Off(name)  # one feature of the service, switched off (the portfolio's goals)
    data = body.get("data") if body.get("status") == "success" else None
    if not isinstance(data, dict):
        raise Down(name)
    if data.get("enabled") is False:
        raise Off(name)
    return data
