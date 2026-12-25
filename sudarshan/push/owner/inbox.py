"""The writers' side of the inbox (D13): what a message looks like, the sealed ``put`` that carries
some of them to sudarshan-push on 127.0.0.1:5589, and what its answer means. No I/O here.

Two processes write: ``sudarshan-alerts`` (``sudarshan/alerts/phone.py``) and OpenAlgo
(``tell.py``). Both hand over what they have just told Telegram, or are about to, and neither ever
talks to a push service or waits for a phone. A message names its subject once (``key``): the
inbox takes each subject once in seven days, so a post made again after a lost answer, or after a
restart, shows nothing twice.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from cryptography.fernet import Fernet

from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import seal

from . import contract as c

LOCAL_HOST = "127.0.0.1"
#: What a ``put`` came to: taken; switched off on the server; to be tried again; never to be.
TAKEN, OFF, AGAIN, REFUSED = "taken", "off", "again", "refused"


def service_url(environ: Mapping[str, str]) -> str:
    """The service's local API: the setting when it is plain http on this server, else 5589."""
    port = (environ.get("SUDARSHAN_PUSH_HTTP_PORT") or "").strip()
    held = int(port) if port.isdecimal() and 0 < int(port) < 65536 else c.PORT
    fallback = f"http://{LOCAL_HOST}:{held}"
    url = (environ.get("SUDARSHAN_PUSH_API_URL") or fallback).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else fallback


def put_url(environ: Mapping[str, str]) -> str:
    return f"{service_url(environ)}{c.OPS_PREFIX}{c.PUT}"


def message(
    kind: str,
    title: str,
    line: str,
    *,
    key: str,
    at_ms: int,
    url: str | None = None,
    tag: str | None = None,
    urgent: bool = False,
    renotify: bool = True,
) -> dict[str, Any] | None:
    """One message for the inbox, or None when it has nothing to say. ``key`` names the event for
    good (an order and its state, an alert and its firing); ``tag`` the thing it is about, whose
    newest message takes the place of the one before."""
    made = {
        "id": f"{kind}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:40]}",
        "kind": kind,
        "title": c.text(title, c.TITLE_MAX),
        "line": c.text(line, c.LINE_MAX),
        "at": at_ms,
        "url": url,
        "tag": hashlib.sha256(f"{kind}:{tag or key}".encode()).hexdigest()[:40],
        "urgent": urgent,
        "renotify": renotify,
    }
    return made if c.Item.read(made) is not None else None


def sealed(fernet: Fernet, principal: str, messages: Sequence[Mapping[str, Any]]) -> bytes:
    """One ``put``: at most ``contract.PUT_MAX`` messages, for 60 seconds and one use."""
    items = list(messages[: c.PUT_MAX])
    return seal(fernet, c.PUT, principal=principal, args={"items": items})


def meaning(status: int, body: object) -> str:
    """TAKEN, OFF, AGAIN (busy, or an answer that is not this service's) or REFUSED (a seal that
    does not open, or a request it calls wrong: the same one would be refused again)."""
    if isinstance(body, Mapping) and body.get("status") == "success":
        data = body.get("data")
        off = isinstance(data, Mapping) and data.get("enabled") is False
        return OFF if off else TAKEN
    return REFUSED if status in (400, 403, 404, 405, 411, 413) else AGAIN
