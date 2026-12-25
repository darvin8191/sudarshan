"""The assistant's sealed client to SUDARSHAN's services, which can only read (M17.3, A0).

The tools run inside OpenAlgo's process and ask the services on 127.0.0.1 the way OpenAlgo's own
bridges do: one request, one Fernet token under the service's key (60 s, once), principal
``owner``, posted to ``/v1/<op>``. What is different is what it will send. ``SERVICES`` names, per
service, the few ops the tools need, and ``ask`` refuses any other before a byte leaves, so no
tool, whatever it is written to do, can create, change or delete anything. A test holds every op
here to the service's own contract: it is one of its reads and not a write.

Before each request the port's holder is looked up (``sudarshan.alerts.loopback``): nothing is
sent to a port another account's program holds. The client never reads a proxy from the
environment and follows no redirect. Every wait is bounded (1 s to connect, then the op's own
time). Under eventlet it is a green socket wait; under gthread it holds the tool call's thread, of
which ``blueprints/mcp_http.py`` allows only a few at once. No thread, timer or loop is added.

What comes back is the service's data, or ``NotNow`` with one plain sentence: the service's own
when it sent one fit to show (switched off, a trade that is not there), else the words below.
"""

from __future__ import annotations

import os
import pwd
from collections.abc import Mapping
from typing import Any, NamedTuple

import httpx

from sudarshan import vault
from sudarshan.alerts import loopback
from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import seal
from utils.lazy import LazyInit
from utils.logging import get_logger
from utils.thread_safe_cache import MISSING, LockedTTLCache

from .answer import NotNow

logger = get_logger(__name__)

PRINCIPAL = "owner"
CONNECT_TIMEOUT_S = 1.0
READ_S, SLOW_S = 3.0, 12.0
#: One sealed request: a read's few arguments, never a document.
MAX_SEALED = 16 * 1024
#: An answer past this is not one of the reads these tools make.
MAX_ANSWER = 8 * 1024 * 1024


class Service(NamedTuple):
    """One service: how it is called to the owner, where it listens, and the ops that may be
    asked, each with how long it may take."""

    said: str
    port: int
    env: str
    info: bytes
    reads: Mapping[str, float]
    #: The alerts' and the family's doors take an op's fields beside the op, not under "args".
    flat: bool = False
    path: str = "/v1/"
    #: The account that holds the port, when it is not this process's own.
    account: str | None = None
    #: What "switched off" says, where it is less than the whole service.
    off: str | None = None


class Off(NotNow):
    """The service is switched off, or was never set up here: it has nothing to tell. Every other
    ``NotNow`` leaves open what it would have said."""


SERVICES = {
    "journal": Service(
        "The journal", 5586, "JOURNAL", vault.JOURNAL_API_INFO,
        {"trips": READ_S, "trip_get": READ_S, "analytics": READ_S, "day_curve": READ_S,
         "reports_list": READ_S, "tags_list": READ_S, "playbooks_list": READ_S},
    ),
    "portfolio": Service(
        "The portfolio", 5583, "PORTFOLIO", vault.PORTFOLIO_API_INFO,
        {"state": READ_S, "summary": SLOW_S, "tab_get": READ_S, "performance": READ_S,
         "risk": READ_S, "upstox_book": SLOW_S, "upstox_performance": SLOW_S},
    ),
    "alerts": Service(
        "The alert service", 5582, "ALERTS", vault.ALERTS_API_INFO,
        {"state": READ_S, "events": READ_S}, flat=True,
        off="Market alerts are switched off on the server.",
    ),
    "screener": Service(
        "The screener", 5584, "SCREENER", vault.SCREENER_API_INFO,
        {"state": READ_S, "today": READ_S, "results": READ_S, "runs": READ_S, "run": READ_S},
    ),
    "signals": Service(
        "SUDARSHAN's TRINETRA reader", 5588, "SIGNALS", vault.SIGNALS_API_INFO,
        {"state": READ_S, "timeline": READ_S},
    ),
    # Asked for one thing only: the family members' names, so that they are never told.
    "family": Service(
        "The family view", 5585, "FAMILY", vault.FAMILY_ADMIN_INFO, {"member_list": READ_S},
        flat=True, path="/v1/admin/", account="sudarshan-family",
    ),
}  # fmt: skip

NOT_ANSWERING = "{said} is not answering just now. Nothing is lost; try again in a minute."
HELD = (
    "Another program on the server holds the port {lower} uses, so nothing was asked. Stop that "
    "program, then restart {lower}."
)
SEALED = (
    "{said} could not confirm that this request came from SUDARSHAN. If OpenAlgo's settings file "
    "was changed, restart {lower}."
)
OFF = "{said} is switched off on the server."
NOT_SET_UP = "{said} was never set up on this server."
FAILED = "{said} could not answer that just now. Try again in a minute."

#: The service is on this server: no proxy the environment names, no redirect, few connections.
_client = LazyInit(
    lambda: httpx.Client(
        trust_env=False,
        follow_redirects=False,
        limits=httpx.Limits(max_connections=8, max_keepalive_connections=2),
    ),
    "sudarshan-assistant-ring",
)
_keys = LockedTTLCache(maxsize=len(SERVICES), ttl=3600)
_warned = LockedTTLCache(maxsize=32, ttl=600)


def _words(template: str, service: Service) -> str:
    said = service.said
    lower = "the " + said[4:] if said.startswith("The ") else said
    return template.format(said=said, lower=lower)


def _warn_once(kind: str, message: str) -> None:
    with _warned.lock:
        first = _warned.get(kind, MISSING) is MISSING
        if first:
            _warned[kind] = True
    if first:
        logger.warning(message)


def address(service: Service) -> str:
    """The service's local API, found as its bridge finds it: the settings when they name plain
    http on this server, else its own port."""
    port = (os.environ.get(f"SUDARSHAN_{service.env}_HTTP_PORT") or "").strip()
    number = int(port) if port.isdecimal() and 0 < int(port) < 65536 else service.port
    fallback = f"http://127.0.0.1:{number}"
    url = (os.environ.get(f"SUDARSHAN_{service.env}_API_URL") or fallback).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else fallback


def _key(service: Service):
    return _keys.get_or_load(
        service.info, lambda: vault.fernet_for(vault.pepper_from(os.environ), service.info)
    )


def sentence(value: object) -> str | None:
    """A sentence a service sent for the owner, or None when it is not a plain one."""
    if not isinstance(value, str) or not 0 < len(value) <= 300 or not value.endswith("."):
        return None
    return value if value.isprintable() else None


def _holder(service: Service, url: str) -> str:
    if service.account is None:
        return loopback.holder(url)
    try:
        uid = pwd.getpwnam(service.account).pw_uid
    except KeyError:
        raise Off(_words(NOT_SET_UP, service)) from None
    return loopback.holder(url, expected_uid=uid)


def ask(name: str, op: str, args: Mapping[str, Any] | None = None) -> Any:
    """One read at the service ``name``; its data, or ``NotNow`` with the sentence to say.

    Raises:
        ValueError: the op is not one this client may send (a fault in a tool, never sent).
        NotNow: the service has nothing to give, and why.
    """
    service = SERVICES[name]
    if op not in service.reads:
        raise ValueError(f"the assistant may not ask {name} for {op}")
    url = address(service)
    held = _holder(service, url)
    if held == loopback.NOBODY:
        _warn_once(f"{name}-nobody", f"The assistant: nothing listens on {name}'s port")
        raise NotNow(_words(NOT_ANSWERING, service))
    if held == loopback.OTHER:
        _warn_once(f"{name}-other", f"The assistant: another program holds {name}'s port")
        raise NotNow(_words(HELD, service))
    given = {k: v for k, v in (args or {}).items() if v is not None}
    blob = (
        seal(_key(service), op, principal=PRINCIPAL, **given)
        if service.flat
        else seal(_key(service), op, principal=PRINCIPAL, args=given)
    )
    if len(blob) > MAX_SEALED:
        raise NotNow("That is too long to look up. Ask with fewer words.")
    try:
        answer = _client.get().post(
            f"{url}{service.path}{op}",
            content=blob,
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            timeout=httpx.Timeout(service.reads[op], connect=CONNECT_TIMEOUT_S),
        )
        body = answer.json() if len(answer.content) <= MAX_ANSWER else None
    except (httpx.HTTPError, ValueError):
        _warn_once(f"{name}-silent", f"The assistant: {name} did not answer a {op} request")
        raise NotNow(_words(NOT_ANSWERING, service)) from None
    return _data(name, service, op, body)


def _data(name: str, service: Service, op: str, body: Any) -> Any:
    if not isinstance(body, dict) or body.get("status") not in ("success", "error"):
        logger.error(f"The assistant: {name} answered {op} without its envelope")
        raise NotNow(_words(NOT_ANSWERING, service))
    if body["status"] == "success":
        data = body.get("data")
        if isinstance(data, dict) and data.get("enabled") is False:
            raise Off(sentence(data.get("message")) or service.off or _words(OFF, service))
        return data
    error = body.get("error") if isinstance(body.get("error"), dict) else body
    if error.get("code") in ("forbidden", "principal"):
        logger.error(f"The assistant: {name} refused OpenAlgo's sealed request")
        raise NotNow(_words(SEALED, service))
    raise NotNow(sentence(error.get("message")) or _words(FAILED, service))
