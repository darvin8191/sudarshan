"""SUDARSHAN (M5.20 N10.4, M11.7, M6.9): the routes of the order features in ``sudarshan/books``.

One route for ``sudarshan-alerts``, which has no session (its body is sealed under
``BOOKS_LEFTOVER_INFO``, a key only a process that can read OpenAlgo's .env can make; 404 to
anything that came through nginx or from a browser page):

    POST /sudarshan/books/internal/leftover   {"book", "exchange", "symbol", "orders"} sealed

"This contract's position has closed and these orders still work": the answer says what became
of each (``sudarshan/books/leftover_cancel.py``, which reads the books itself, decides, claims
and cancels). With ``SUDARSHAN_LEFTOVER_CANCEL`` off, the default, it answers "off" and reads
nothing.

The owner's own routes (OpenAlgo session + CSRF, the owner account only; a family session never):

    POST /sudarshan/books/api/legs             {"request", "mode", "legs", "again"}
    GET  /sudarshan/books/api/legs/<request>   what became of each leg so far
    POST /sudarshan/books/api/convert          {"request", "mode", "exchange", "symbol", "side",
                                                "quantity"}

The legs picked on the option chain, placed one after another from one confirmation
(``sudarshan/books/legs.py``, ``SUDARSHAN_LEGS_TOGETHER``), and a position converted from Intraday
to a product that is kept (``sudarshan/books/convert.py``, ``SUDARSHAN_CONVERT_POSITION``). With its
setting off, the default, each is refused and nothing is sent. ``WRITE_ROUTES`` lists every route
here that can change anything, for the test that a session which is not the owner's is refused
each one.

No thread, timer, scheduler or event loop is added to the app; a request holds one green thread
(eventlet) or one pool thread (gthread) while Upstox answers.
"""

from __future__ import annotations

import os
from functools import wraps

from flask import Blueprint, jsonify, request, session

from database.user_db import find_user_by_username
from limiter import limiter
from sudarshan.autologin.handoff import (
    MAX_SEALED_BYTES,
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    open_sealed,
)
from sudarshan.books import convert, leftover_cancel, legs, order_flags, own_names
from sudarshan.books.rate_limit import TOO_MANY
from sudarshan.vault import BOOKS_LEFTOVER_INFO, fernet_for, pepper_from
from utils import real_threading
from utils.lazy import LazyInit
from utils.logging import get_logger
from utils.session import check_session_validity

logger = get_logger(__name__)

sudarshan_books_bp = Blueprint("sudarshan_books", __name__, url_prefix="/sudarshan/books")

#: Every owner route that can place, change or cancel anything (method, path).
WRITE_ROUTES = (
    ("POST", "/sudarshan/books/api/legs"),
    ("POST", "/sudarshan/books/api/convert"),
)

OWNER_ONLY = "Only the owner of this account can do this."
#: The app broke after it may have sent something: never called a failure.
NOT_CONFIRMED = (
    "This is not confirmed: some of it may have gone through. Check Orders before doing it again."
)

CONVERSION_NOT_CONFIRMED = (
    "This conversion is not confirmed: it may have gone through. Check Positions, here and in the "
    "Upstox app, before converting it again."
)

#: Set by nginx on every proxied location, or by a browser on every cross-origin POST: a request
#: with any of them did not come from this server's sudarshan-alerts (blueprints/sudarshan_alerts).
FOREIGN_HEADERS = (
    "X-Forwarded-For",
    "X-Real-IP",
    "Forwarded",
    "X-Forwarded-Proto",
    "X-Forwarded-Host",
    "Origin",
)
#: The most orders one question names, and the longest name it carries.
MAX_ORDERS = 50
MAX_NAME = 64

_leftover_key = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), BOOKS_LEFTOVER_INFO), "sudarshan-books-leftover"
)
#: One question a contract whose position closed; five a second is far more than a day has.
_nonces = NonceBook(2 * SEAL_TTL_S * 5, lock=real_threading.RLock())


def _owner_session() -> bool:
    """Whether this request comes with the owner's own logged-in session."""
    from utils.session import is_session_valid

    owner = find_user_by_username()
    return owner is not None and session.get("user") == owner.username and is_session_valid()


@sudarshan_books_bp.before_app_request
def _names_kept_for_the_app():
    """v0.27.0 review 4: an order sent to the API under a name of the app's own screens, without
    the owner's session, is renamed before any view reads it (``sudarshan/books/own_names.py``).
    The view reads the same parsed body (Flask keeps one per request), nothing is refused and
    nothing else of the request is touched; the session is looked at only for such a name."""
    if request.method != "POST" or not request.path.startswith("/api/v1/"):
        return None
    try:
        body = request.get_json(silent=True)
        if own_names.keep_for_the_app(body, _owner_session):
            logger.warning(
                "An order came from outside the app under a name kept for the app's own screens: "
                "it goes as asked, and is recorded as an outside sender's"
            )
    except Exception:
        logger.exception("An order's sender name could not be checked")
    return None


def _refused(status: int, message: str):
    return jsonify({"status": "error", "message": message}), status


def _owner_only(view):
    """The logged-in session must be OpenAlgo's owner (admin) account."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        owner = find_user_by_username()
        if owner is None or session.get("user") != owner.username:
            return jsonify({"status": "error", "message": OWNER_ONLY}), 403
        return view(*args, **kwargs)

    return wrapper


@sudarshan_books_bp.errorhandler(429)
def _rate_limited(error):
    return jsonify({"status": "error", "message": TOO_MANY}), 429


def _body() -> dict:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _answered(asked, not_confirmed: str):
    """The answer of ``asked(user, body)``. One that breaks may have broken after something went:
    the screen says where to look, never "failed"."""
    try:
        answer, status = asked(session["user"], _body())
    except Exception:
        logger.exception("A request of the order features could not be answered")
        said = {"status": "error", "message": not_confirmed, "not_confirmed": True}
        return jsonify(said), 500
    return jsonify(answer), status


@sudarshan_books_bp.route("/api/legs", methods=["POST"])
@check_session_validity
@_owner_only
@limiter.limit("10 per minute")
def place_legs():
    """Place one confirmed set of picked legs, and answer what became of each."""
    return _answered(legs.place, NOT_CONFIRMED)


@sudarshan_books_bp.route("/api/legs/<request_id>", methods=["GET"])
@check_session_validity
@_owner_only
@limiter.limit("120 per minute")
def legs_so_far(request_id: str):
    """What a set has come to, for a screen that got no answer or is still waiting for one."""
    told = legs.RUNS.told(request_id)
    if told is None:
        message = "The server has no record of these legs. Check Orders before placing any again."
        return jsonify({"status": "error", "message": message}), 404
    return jsonify(told)


@sudarshan_books_bp.route("/api/convert", methods=["POST"])
@check_session_validity
@_owner_only
@limiter.limit("10 per minute")
def convert_position():
    """Convert one position from Intraday to a product that is kept, and say what became of it."""
    return _answered(convert.convert, CONVERSION_NOT_CONFIRMED)


@sudarshan_books_bp.route("/internal/leftover", methods=["POST"])
def internal_leftover():
    """An order left working when its position closed: cancel it, if the setting and the rule say
    so, and answer what became of it. Never retried by the service."""
    if any(header in request.headers for header in FOREIGN_HEADERS):
        return _refused(404, "Not found")
    length = request.content_length
    if length is None:
        return _refused(411, "Length required")
    if length > MAX_SEALED_BYTES:
        return _refused(413, "Too large")
    try:
        asked = open_sealed(
            _leftover_key.get(), request.get_data(cache=False), op="leftover", seen=_nonces
        )
    except NoncesFull:
        return _refused(429, "Busy")
    except HandoffRejected as exc:
        logger.warning(f"Refused a question about an order left working: not sealed here ({exc})")
        return _refused(403, "Forbidden")
    question = _question(asked)
    if question is None:
        return _refused(400, "Bad request")
    try:
        return jsonify(leftover_cancel.handle(*question))
    except Exception:
        # It may have broken after a cancel went: no answer is "may have gone" to the service.
        logger.exception("A question about an order left working could not be answered")
        return _refused(500, "Failed")


def _question(asked: dict) -> tuple[str, str, str, list[str] | None] | None:
    book, exchange, symbol = (asked.get(name) for name in ("book", "exchange", "symbol"))
    if book not in (order_flags.LIVE_BOOK, order_flags.SANDBOX_BOOK):
        return None
    for name in (exchange, symbol):
        if not isinstance(name, str) or not 0 < len(name) <= MAX_NAME:
            return None
    orders = asked.get("orders")
    if orders is None:
        # Every order of the contract may be meant only in the sandbox: a Live question names
        # the orders the desk saw, and only those are ever touched.
        return (book, exchange, symbol, None) if book == order_flags.SANDBOX_BOOK else None
    if not isinstance(orders, list) or not 0 < len(orders) <= MAX_ORDERS:
        return None
    if not all(isinstance(each, str) and 0 < len(each) <= MAX_NAME for each in orders):
        return None
    return book, exchange, symbol, orders


@sudarshan_books_bp.record_once
def _exempt_the_question_from_csrf(state):
    """The service has no browser session to forge; its question is authenticated by the seal."""
    csrf = state.app.extensions.get("csrf") or getattr(state.app, "csrf", None)
    if csrf is not None:
        csrf.exempt(internal_leftover)
