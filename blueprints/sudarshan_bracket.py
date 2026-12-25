"""SUDARSHAN (M5.20): OpenAlgo's two doors to the server watch (``sudarshan/bracket/README.md``).

The server watch is the service ``sudarshan-bracket`` on 127.0.0.1:5587: it judges prices for the
positions the owner put under watch. This blueprint keeps no state but a nonce book. With
``SUDARSHAN_BRACKET`` absent every route here answers as switched off and reads nothing.

1. **The owner's routes**, for the position's sheet:

       GET    /sudarshan/bracket/api/state               what is watched, and how it is doing
       POST   /sudarshan/bracket/api/watches             watch a position
       PATCH  /sudarshan/bracket/api/watches/<id>        new levels, on the version shown
       DELETE /sudarshan/bracket/api/watches/<id>?version=  stop watching

   Checked in this order: an OpenAlgo session (401), the owner's own (403 for any other session,
   reading included), CSRF on a write (the app's CSRFProtect), a limiter (reads 120 a minute, writes
   30). A write that sets or changes levels reads the position from the books **here, now**
   (``sender.look``), and what the books say goes to the service beside what was typed, sealed: the
   page is never believed about what is held. ``book`` in the body is the mode the page shows, and
   must be the mode the app is in. The forward is the ring's (``blueprints/sudarshan_signals.py``):
   the port's holder is looked up first, one Fernet token under ``BRACKET_API_INFO``, an explicit
   timeout, no redirect, never retried; a write sent and not answered is "Not confirmed".

2. **The internal routes**, ``POST /sudarshan/bracket/internal/{look,exit,ready}``: the service's
   questions, each one Fernet token under ``BRACKET_INTERNAL_INFO`` (60 s, one use). No session and
   no CSRF (the seal is the proof); a request nginx forwarded, or one a browser page sent, is 404
   before its body is read. ``exit`` is the one route of the ring that can lead to an order, and
   the most it can do is close a position the owner's own books show held: ``sender`` reads them
   again, under the claim every other exit takes. A refusal here (4xx) means nothing was sent; a
   failure (5xx) means nobody can say, and the service then waits for the books.
"""

import os
import re
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

import httpx
from flask import Blueprint, Response, jsonify, request, session
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from database.user_db import find_user_by_username
from limiter import limiter
from sudarshan.alerts import loopback
from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import (
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    open_sealed,
    seal,
)
from sudarshan.bracket import contract, flag
from sudarshan.bracket.words import REFUSALS
from sudarshan.vault import BRACKET_API_INFO, BRACKET_INTERNAL_INFO, fernet_for, pepper_from
from utils import real_threading
from utils.httpx_client import get_httpx_client
from utils.lazy import LazyInit
from utils.logging import get_logger
from utils.session import is_session_valid, revoke_user_tokens
from utils.thread_safe_cache import MISSING, LockedTTLCache

logger = get_logger(__name__)

Answer = tuple[Response, int]
View = Callable[..., Any]

sudarshan_bracket_bp = Blueprint("sudarshan_bracket", __name__)

SERVICE_URL = f"http://127.0.0.1:{contract.PORT}"
CONNECT_TIMEOUT_S = 1.0
TIMEOUTS_S = {"read": 3.0, "write": 6.0}
LIMITS = {cls: f"{count} per minute" for cls, count in contract.LIMITS_PER_MIN.items()}
SCOPES = {cls: f"sudarshan-bracket-{cls}" for cls in LIMITS}
#: Set by nginx on every proxied location, and by a browser page on every cross-origin POST: the
#: service calls 127.0.0.1:5000 directly and sends neither.
FOREIGN_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded", "X-Forwarded-Proto",
                   "X-Forwarded-Host", "Origin")  # fmt: skip
SYMBOL = re.compile(r"[A-Z0-9&._-]{1,50}")
#: More than any position of the owner's, less than a number that means nothing.
MOST_QUANTITY = 10_000_000
#: What each kind of exchange can hold.
PRODUCTS_OF = {
    **dict.fromkeys(contract.CASH, frozenset({"MIS", "CNC"})),
    **dict.fromkeys(contract.DERIVATIVES, frozenset({"MIS", "NRML"})),
}

_warned = LockedTTLCache(maxsize=16, ttl=600)
_api_fernet = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), BRACKET_API_INFO), "sudarshan-bracket-seal"
)
_internal_fernet = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), BRACKET_INTERNAL_INFO),
    "sudarshan-bracket-internal-seal",
)
#: The service asks a few times a minute, and on an order event; the book holds 2 x 60 s of 4 a
#: second and answers busy past it rather than forget a nonce that could be replayed.
_nonces = NonceBook(2 * SEAL_TTL_S * 4, lock=real_threading.RLock())


def _warn_once(kind: str, message: str, *args: Any) -> None:
    with _warned.lock:
        first = _warned.get(kind, MISSING) is MISSING
        if first:
            _warned[kind] = True
    if first:
        logger.warning(message, *args)


# -- the owner's envelope ------------------------------------------------------------------------
def _error(code: str, message: str | None = None, field: Any = None) -> Answer:
    error = {"code": code, "message": message or REFUSALS.get(code) or REFUSALS["failed"]}
    if isinstance(field, str) and field:
        error["field"] = field
    return jsonify({"status": "error", "error": error}), contract.ERROR_STATUS[code]


def _refused(word: str, code: str = "refused") -> Answer:
    return _error(code, REFUSALS[word])


def _off(message: str | None = None) -> Answer:
    """Switched off is not an error: the page shows nothing, or the sentence."""
    said = message or REFUSALS["off"]
    return jsonify({"status": "success", "enabled": False, "data": None, "message": said}), 200


def _session_required(view: View) -> View:
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not is_session_valid():
            revoke_user_tokens()
            session.clear()
            return _error("unauthorized")
        return view(*args, **kwargs)

    return wrapper


def _owner_only(view: View) -> View:
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        owner = find_user_by_username()
        if owner is None or session.get("user") != owner.username:
            return _error("forbidden")
        return view(*args, **kwargs)

    return wrapper


def _switched_on(view: View) -> View:
    """Off, nothing is read and no request is made: the answer is the setting's alone."""

    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if flag.stage() == flag.OFF:
            return _off()
        return view(*args, **kwargs)

    return wrapper


def _owner_route(rule: str, method: str, cls: str) -> Callable[[View], View]:
    """Register one of the owner's routes behind the four checks."""

    def register(view: View) -> View:
        guarded = _switched_on(view)
        guarded = limiter.shared_limit(LIMITS[cls], scope=SCOPES[cls])(guarded)
        guarded = _session_required(_owner_only(guarded))
        sudarshan_bracket_bp.add_url_rule(
            contract.API_PREFIX + rule, endpoint=view.__name__, view_func=guarded, methods=[method]
        )
        return view

    return register


@sudarshan_bracket_bp.errorhandler(429)
def _rate_limited(_error_raised: Any) -> Answer:
    return _error("rate_limited")


@sudarshan_bracket_bp.errorhandler(RequestEntityTooLarge)
def _too_large(_error_raised: Any) -> Answer:
    return _error("bad_request", REFUSALS["too_big"])


@sudarshan_bracket_bp.errorhandler(Exception)
def _failed(error: Exception) -> Any:
    """Nothing here ends in OpenAlgo's HTML error page. A 5xx tells the service "nobody can say"."""
    if isinstance(error, HTTPException):
        return error
    logger.exception("The server watch: a request failed inside OpenAlgo")
    return _error("unavailable", REFUSALS["failed"])


# -- the service -----------------------------------------------------------------------------------
def _service_url() -> str:
    """127.0.0.1:5587, or a test's loopback stand-in; never another host."""
    url = (os.environ.get("SUDARSHAN_BRACKET_API_URL") or SERVICE_URL).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else SERVICE_URL


def _forward(op: str, cls: str, **args: Any) -> Answer:
    """One sealed op at the service, and its answer in the page's envelope."""
    held = loopback.holder(_service_url())
    if held != loopback.OURS:
        _warn_once("port", "The server watch: %s; nothing was sent",
                   loopback.refusal(_service_url()))  # fmt: skip
        word = "held_port" if held == loopback.OTHER else "not_answering"
        return _error("unavailable", REFUSALS[word])
    blob = seal(_api_fernet.get(), op, principal=contract.API_PRINCIPAL, args=args)
    if len(blob) > contract.SEAL_BYTES:
        return _error("bad_request", REFUSALS["too_big"])
    try:
        answer = get_httpx_client().post(
            f"{_service_url()}{contract.OPS_PREFIX}{op}",
            content=blob,
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            timeout=httpx.Timeout(TIMEOUTS_S[cls], connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
        )
        body = answer.json()
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        return _error("unavailable", REFUSALS["not_answering"])
    except (httpx.HTTPError, ValueError):
        _warn_once("call", "The server watch did not answer a %s request", op)
        if cls == "write":  # it may have been done: never say it was not
            return _error("not_confirmed")
        return _error("unavailable", REFUSALS["not_answering"])
    if not isinstance(body, dict):
        return _error("unavailable", REFUSALS["failed"])
    if body.get("status") == "success":
        data = body.get("data")
        if isinstance(data, dict) and data.get("enabled") is False:
            return _off(data.get("message"))
        return jsonify({"status": "success", "enabled": True, "data": data}), 200
    code = body.get("code")
    if code == "forbidden":
        logger.error("The server watch could not open OpenAlgo's seal; do the peppers differ?")
        return _error("unavailable", REFUSALS["sealed"])
    if code not in contract.ERROR_STATUS:
        code = "unavailable"
    return _error(code, body.get("message"), body.get("field"))


# -- reading what the owner sent -------------------------------------------------------------------
class _Unreadable(Exception):
    """What was sent cannot be read; ``word`` is the sentence for the owner (words.REFUSALS)."""

    def __init__(self, word: str = "bad_request"):
        super().__init__(word)
        self.word = word


def _json_body() -> dict:
    if (request.content_length or 0) > contract.SEAL_BYTES:
        raise RequestEntityTooLarge()
    request.max_content_length = contract.SEAL_BYTES
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise _Unreadable()
    return body


def _position_in(body: dict, *, side: bool = False) -> dict:
    """The position a request names, checked word by word; ``_Unreadable`` otherwise."""
    exchange, symbol, product = (
        str(body.get(name) or "").strip().upper() for name in ("exchange", "symbol", "product")
    )
    if not SYMBOL.fullmatch(symbol):
        raise _Unreadable()
    if product not in PRODUCTS_OF.get(exchange, ()):
        raise _Unreadable("not_watchable")  # a commodity, currency, or margin funded position
    found = {"exchange": exchange, "symbol": symbol, "product": product}
    if side:
        if body.get("side") not in (contract.LONG, contract.SHORT):
            raise _Unreadable()
        found["side"] = body["side"]
    return found


def _asked(body: dict) -> dict:
    return {name: body.get(name) for name in ("stop", "target", "trail")}


def _app_book() -> str:
    from database.settings_db import get_analyze_mode

    return contract.SANDBOX if get_analyze_mode() else contract.LIVE


def _facts(book: str, position: dict) -> tuple[dict | None, Answer | None]:
    """What the books say of the position now, or the answer to give instead."""
    from sudarshan.bracket import sender

    answer = sender.look(book, [position])
    outcome = answer.get("outcome")
    if outcome == contract.LOGIN:
        return None, _refused("no_login")
    if outcome == contract.OFF:
        return None, _refused("live_off" if book == contract.LIVE else "off")
    facts = (answer.get("positions") or [None])[0] if outcome == "ok" else None
    if facts is None:
        known = sender.instrument(position["exchange"], position["symbol"], int(time.time() * 1000))
        return None, _refused("unsized" if known else "contract")
    held = facts.get("held") or 0
    if held < 0 and position["product"] == "CNC":
        return None, _refused("holdings")
    if not held or facts.get("average") is None:
        return None, _refused("unsized" if held else "no_position")
    return {"book": book, **position, **facts}, None


# -- the owner's routes ----------------------------------------------------------------------------
@_owner_route("/state", "GET", "read")
def state() -> Answer:
    return _forward("state", "read")


@_owner_route("/watches", "POST", "write")
def watch() -> Answer:
    try:
        body = _json_body()
        position = _position_in(body)
    except _Unreadable as unread:
        return _error("bad_request", REFUSALS[unread.word])
    book = body.get("book")
    if book not in contract.BOOKS:
        return _error("bad_request")
    if not flag.covers(flag.stage(), book):
        return _refused("live_off" if book == contract.LIVE else "off")
    if book != _app_book():
        return _refused("old_copy", "conflict")  # the mode changed under the page
    facts, refusal = _facts(book, position)
    if refusal is not None:
        return refusal
    return _forward("set", "write", facts=facts, asked=_asked(body))


@_owner_route("/watches/<int:ident>", "PATCH", "write")
def change(ident: int) -> Answer:
    try:
        body = _json_body()
        position = _position_in(body)
    except _Unreadable as unread:
        return _error("bad_request", REFUSALS[unread.word])
    book = body.get("book")
    if book not in contract.BOOKS or contract.whole(body.get("version")) is None:
        return _error("bad_request")
    if not flag.covers(flag.stage(), book):
        return _refused("live_off" if book == contract.LIVE else "off")
    if book != _app_book():
        return _refused("old_copy", "conflict")  # the mode changed under the page, as for a set
    facts, refusal = _facts(book, position)
    if refusal is not None:
        return refusal
    return _forward("change", "write", id=ident, version=body["version"], facts=facts,
                    asked=_asked(body))  # fmt: skip


@_owner_route("/watches/<int:ident>", "DELETE", "write")
def remove(ident: int) -> Answer:
    version = contract.whole(request.args.get("version"))
    if version is None:
        return _error("bad_request")
    return _forward("remove", "write", id=ident, version=version)


# -- the service's questions -----------------------------------------------------------------------
def _closed(status: int, message: str) -> Answer:
    return jsonify({"status": "error", "message": message}), status


def _open(op: str) -> tuple[dict[str, Any] | None, Answer | None]:
    """The sealed message, or the refusal to give: nothing was read or sent for one refused."""
    if any(header in request.headers for header in FOREIGN_HEADERS):
        return None, _closed(404, "Not found")
    length = request.content_length
    if length is None:
        return None, _closed(411, "Length required")
    if length > contract.SEAL_BYTES:
        return None, _closed(413, "Too large")
    try:
        message = open_sealed(_internal_fernet.get(), request.get_data(cache=False), op=op,
                              seen=_nonces, max_bytes=contract.SEAL_BYTES)  # fmt: skip
    except NoncesFull:
        _warn_once("busy", "The server watch asked too often in the last two minutes")
        return None, _closed(429, "Busy")
    except HandoffRejected as exc:
        _warn_once("seal", "The server watch: refused a %s request not sealed by this server's "
                   "sudarshan-bracket (%s)", op, exc)  # fmt: skip
        return None, _closed(403, "Forbidden")
    if message.get("principal") != contract.INTERNAL_PRINCIPAL:
        return None, _closed(403, "Forbidden")
    return message, None


def _said(answer: dict) -> Answer:
    return jsonify({"status": "success", "data": answer}), 200


@sudarshan_bracket_bp.route(f"{contract.INTERNAL_PREFIX}/look", methods=["POST"])
def internal_look() -> Answer:
    message, refusal = _open("look")
    if message is None:
        return refusal or _closed(403, "Forbidden")
    asked = message.get("positions")
    if (
        message.get("book") not in contract.BOOKS
        or not isinstance(asked, list)
        or not 0 < len(asked) <= contract.MAX_OPEN
    ):
        return _closed(400, "Bad request")
    try:
        positions = [
            {
                **_position_in(each, side=True),
                "exit_orders": contract.order_ids(each.get("exit_orders")),
            }
            for each in asked
            if isinstance(each, dict)
        ]
    except _Unreadable:
        return _closed(400, "Bad request")
    from sudarshan.bracket import sender

    return _said(sender.look(message["book"], positions))


@sudarshan_bracket_bp.route(f"{contract.INTERNAL_PREFIX}/exit", methods=["POST"])
def internal_exit() -> Answer:
    message, refusal = _open("exit")
    if message is None:
        return refusal or _closed(403, "Forbidden")
    quantity, lot = contract.whole(message.get("quantity")), contract.whole(message.get("lot"))
    price = message.get("price")
    try:
        position = _position_in(message.get("position") or {}, side=True)
    except (_Unreadable, AttributeError):
        return _closed(400, "Bad request")
    if (
        message.get("book") not in contract.BOOKS
        or message.get("leg") not in contract.LEGS
        or quantity is None
        or not 0 < quantity <= MOST_QUANTITY
        or lot is None
        or lot < 1
        or isinstance(price, bool)
        or not isinstance(price, int | float)
    ):
        return _closed(400, "Bad request")
    from sudarshan.bracket import sender

    logger.info(
        f"Server watch: exit asked for {position['symbol']} ({message['leg']}, "
        f"{quantity}, {message['book']}, {str(message.get('token') or '')[:16]})"
    )
    ask = {"book": message["book"], **position}
    return _said(sender.exit_position(ask, quantity, lot, float(price)))


@sudarshan_bracket_bp.route(f"{contract.INTERNAL_PREFIX}/ready", methods=["POST"])
def internal_ready() -> Answer:
    message, refusal = _open("ready")
    if message is None:
        return refusal or _closed(403, "Forbidden")
    from sudarshan.bracket import sender

    return _said(sender.ready())


@sudarshan_bracket_bp.record_once
def _exempt_the_service_from_csrf(state: Any) -> None:
    """The service has no browser session to forge; the seal is its proof."""
    csrf = state.app.extensions.get("csrf") or getattr(state.app, "csrf", None)
    if csrf is not None:
        for view in (internal_look, internal_exit, internal_ready):
            csrf.exempt(view)
