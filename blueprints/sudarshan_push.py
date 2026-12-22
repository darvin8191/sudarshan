"""SUDARSHAN (M10.6, D13): the Phone notifications page's bridge to the sudarshan-push service.

This blueprint is a SUDARSHAN addition to OpenAlgo; the notifications themselves live in the
sudarshan-push service (``sudarshan/push/owner/``). It keeps no state of its own and never talks to
a push service: every request is checked here and forwarded, sealed, to the service's local API on
127.0.0.1:5589, whose answer comes back in the page's envelope. The contract is
``sudarshan/push/owner/contract.py``; every route comes from its ``OPS`` table:

    GET  /sudarshan/push/api/state             state: the public key, the switches, the phones
    PUT  /sudarshan/push/api/settings          settings_set
    POST /sudarshan/push/api/devices           device_put: this phone's subscription
    POST /sudarshan/push/api/devices/remove    device_remove
    POST /sudarshan/push/api/test              test: one message to one phone, and what came of it

Each route is checked in this order: an OpenAlgo session (401 ``unauthorized``), the owner himself
(403 ``forbidden`` for any other session, reading included: a family member can neither see nor add
a phone here; theirs are in the family view), CSRF on the writes (the app's CSRFProtect), and a
limiter on the class of the op.

How it forwards is the TRINETRA bridge's way (``blueprints/sudarshan_signals.py``): who listens on
the port is looked up first (``sudarshan.alerts.loopback``), the body is one Fernet token under
``PUSH_API_INFO`` (60 s, once) of at most 16 KiB, sent with the shared httpx client under an explicit
timeout (3 s for a read, 6 s for a write, 23 s for a test, which waits for the push service's own
answer), no redirect is followed and nothing is retried. Under eventlet that is a green socket wait;
under gthread it holds one pool thread for at most that. No thread, scheduler or event loop is added.

The page's envelope: ``{"status": "success", "enabled": true, "data": ...}``; switched off, ``{...
"enabled": false, "data": null, "message"}`` with the service's sentence; refused or failed,
``{"status": "error", "error": {"code", "message"}}`` with the HTTP status of the code.
"""

import os
from functools import wraps
from typing import NamedTuple

import httpx
from flask import Blueprint, jsonify, request, session
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from database.user_db import find_user_by_username
from limiter import limiter
from sudarshan.alerts import loopback
from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import seal
from sudarshan.push.owner import contract
from sudarshan.vault import PUSH_API_INFO, fernet_for, pepper_from
from utils.httpx_client import get_httpx_client
from utils.lazy import LazyInit
from utils.logging import get_logger
from utils.session import is_session_valid, revoke_user_tokens
from utils.thread_safe_cache import MISSING, LockedTTLCache

logger = get_logger(__name__)

sudarshan_push_bp = Blueprint("sudarshan_push", __name__, url_prefix=contract.API_PREFIX)

(PRINCIPAL,) = contract.PRINCIPALS["api"]
LOCAL_HOST = "127.0.0.1"
API_MAX_BYTES = contract.SEAL_LIMITS["api"]
CONNECT_TIMEOUT_S = 1.0
HEALTH_TIMEOUT_S = 1.0
LIMITS = {cls: f"{count} per minute" for cls, count in contract.LIMITS_PER_MIN.items()}
SCOPES = {cls: f"sudarshan-push-{cls}" for cls in LIMITS}
ERROR_STATUS = contract.ERROR_STATUS
#: The bridge's own codes: the service's answer of one of them is a fault.
_BRIDGE_ONLY = frozenset({"unauthorized", "forbidden", "rate_limited", "not_confirmed"})
WORDS = contract.WORDS

_warned = LockedTTLCache(maxsize=8, ttl=600)
_fernet_lazy = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), PUSH_API_INFO), "sudarshan-push-seal"
)


def _fernet():
    return _fernet_lazy.get()


def _service_url() -> str:
    """The service's local API: the setting when it is plain http on this server, else 5589."""
    port = (os.environ.get("SUDARSHAN_PUSH_HTTP_PORT") or "").strip()
    held = int(port) if port.isdecimal() and 0 < int(port) < 65536 else contract.PORT
    fallback = f"http://{LOCAL_HOST}:{held}"
    url = (os.environ.get("SUDARSHAN_PUSH_API_URL") or fallback).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else fallback


def _warn_once(kind: str, message: str, *args) -> None:
    with _warned.lock:
        first = _warned.get(kind, MISSING) is MISSING
        if first:
            _warned[kind] = True
    if first:
        logger.warning(message, *args)


def _sentence(value) -> str | None:
    """A sentence the service sent for the owner, or None when it is not a plain one."""
    if not isinstance(value, str) or not 0 < len(value) <= 300 or not value.endswith("."):
        return None
    return value if all(ch.isprintable() for ch in value) else None


# -- answers -----------------------------------------------------------------------------------


def _error(code: str, message: str | None = None):
    """The page's error envelope: the code it acts on and a sentence for the owner."""
    error = {"code": code, "message": message or WORDS.get(code) or WORDS["failed"]}
    return jsonify({"status": "error", "error": error}), ERROR_STATUS[code]


def _off(message=None):
    """Switched off is not an error: the page shows the sentence and how to switch it on."""
    words = _sentence(message) or WORDS["off"]
    return jsonify({"status": "success", "enabled": False, "data": None, "message": words}), 200


def _answer(status: int, body: dict):
    """The service's answer as the page's envelope, with the HTTP status of its code."""
    if body.get("status") == "success":
        data = body.get("data")
        if isinstance(data, dict) and data.get("enabled") is False:
            return _off(data.get("message"))
        return jsonify({"status": "success", "enabled": True, "data": data}), 200
    code, message = body.get("code"), body.get("message")
    if status in (404, 501):  # an op this release's service does not have
        return _error("not_ready")
    if code == "forbidden":
        logger.error("Phone notifications: sudarshan-push refused OpenAlgo's sealed request; the "
                     "two may hold different peppers")  # fmt: skip
        return _error("unavailable", WORDS["sealed"])
    if code in ERROR_STATUS and code not in _BRIDGE_ONLY:
        return _error(code, _sentence(message))
    return _error("unavailable", _sentence(message) or WORDS["failed"])


# -- who may call ------------------------------------------------------------------------------


def _session_required(view):
    """No OpenAlgo session is 401 in the page's envelope, never a redirect to the login page."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not is_session_valid():
            revoke_user_tokens()
            session.clear()
            return _error("unauthorized")
        return view(*args, **kwargs)

    return wrapper


def _owner_only(view):
    """The logged-in session must be OpenAlgo's owner (admin) account; anyone else is refused
    on every route, reading included."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        owner = find_user_by_username()
        if owner is None or session.get("user") != owner.username:
            return _error("forbidden")
        return view(*args, **kwargs)

    return wrapper


@sudarshan_push_bp.errorhandler(429)
def _rate_limited(error):
    return _error("rate_limited")


@sudarshan_push_bp.errorhandler(RequestEntityTooLarge)
def _too_large(error):
    return _error("bad_request", WORDS["too_big"])


@sudarshan_push_bp.errorhandler(Exception)
def _failed(error):
    """Nothing here ends in OpenAlgo's HTML error page: the page gets the envelope."""
    if isinstance(error, HTTPException):
        return error
    logger.exception("Phone notifications: the bridge failed on a request")
    return _error("unavailable", WORDS["failed"])


def _json_body() -> dict | None:
    """The request's JSON object, {} for no body, None for anything else."""
    if (request.content_length or 0) > API_MAX_BYTES:
        raise RequestEntityTooLarge()
    request.max_content_length = API_MAX_BYTES
    if not request.get_data(cache=True):
        return {}
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


# -- the service -------------------------------------------------------------------------------


class _Reply(NamedTuple):
    status: int
    body: dict


def _listener():
    """None when a request may go to the service's port; else the answer to give instead."""
    held = loopback.holder(_service_url())
    if held == loopback.NOBODY:
        _warn_once("nobody", "Phone notifications: nothing listens on sudarshan-push's port")
        return _error("unavailable", WORDS["not_answering"])
    if held == loopback.OTHER:
        _warn_once("other", "Phone notifications: %s; nothing was sent",
                   loopback.refusal(_service_url()))  # fmt: skip
        return _error("unavailable", WORDS["held"])
    return None


def _health_off() -> bool:
    """Whether the service's own /health says phone notifications are switched off."""
    try:
        answer = get_httpx_client().get(
            f"{_service_url()}{contract.HEALTH_PATH}",
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(HEALTH_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
        )
        health = answer.json()
    except (httpx.HTTPError, ValueError):
        return False
    return (
        answer.status_code == 200
        and isinstance(health, dict)
        and contract.health_shape(health)
        and health.get("push") == "off"
    )


def _not_answered(spec: contract.OpSpec, sent: bool):
    if sent and _health_off():
        return _off()
    if sent and spec.cls == "write":  # it may have been done: never say it was not
        return _error("not_confirmed")
    return _error("unavailable", WORDS["not_answering"])


def _send(spec: contract.OpSpec, args: dict):
    """One sealed op at the service: its _Reply, or the bridge's own answer (a response)."""
    refused = _listener()
    if refused is not None:
        return refused
    blob = seal(_fernet(), spec.name, principal=PRINCIPAL, args=args)
    if len(blob) > API_MAX_BYTES:
        return _error("bad_request", WORDS["too_big"])
    wait = contract.TIMEOUTS_S.get(spec.name, contract.TIMEOUTS_S[spec.cls])
    try:
        answer = get_httpx_client().post(
            f"{_service_url()}{contract.OPS_PREFIX}{spec.name}",
            content=blob,
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            timeout=httpx.Timeout(wait, connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
        )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        _warn_once("call", "Phone notifications: sudarshan-push did not take a %s request",
                   spec.name)  # fmt: skip
        return _not_answered(spec, sent=False)
    except httpx.HTTPError:
        _warn_once("call", "Phone notifications: sudarshan-push did not answer a %s request",
                   spec.name)  # fmt: skip
        return _not_answered(spec, sent=True)
    try:
        body = answer.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or body.get("status") not in ("success", "error"):
        logger.error("Phone notifications: sudarshan-push answered %s without its envelope",
                     spec.name)  # fmt: skip
        return _not_answered(spec, sent=True)
    return _Reply(answer.status_code, body)


def _register(spec: contract.OpSpec) -> None:
    def view():
        args = {} if spec.method == "GET" else _json_body()
        if args is None:
            return _error("bad_request")
        reply = _send(spec, args)
        return _answer(reply.status, reply.body) if isinstance(reply, _Reply) else reply

    view.__name__ = spec.name
    guarded = limiter.shared_limit(LIMITS[spec.cls], scope=SCOPES[spec.cls])(view)
    guarded = _owner_only(guarded)
    guarded = _session_required(guarded)
    sudarshan_push_bp.add_url_rule(spec.route, endpoint=spec.name, view_func=guarded,
                                   methods=[spec.method])  # fmt: skip


for _spec in contract.OPS:
    _register(_spec)
