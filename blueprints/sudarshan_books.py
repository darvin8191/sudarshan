"""SUDARSHAN (M5.20, N10.4): the routes of the order features in ``sudarshan/books``.

One route for ``sudarshan-alerts``, which has no session (its body is sealed under
``BOOKS_LEFTOVER_INFO``, a key only a process that can read OpenAlgo's .env can make; 404 to
anything that came through nginx or from a browser page):

    POST /sudarshan/books/internal/leftover   {"book", "exchange", "symbol", "orders"} sealed

"This contract's position has closed and these orders still work": the answer says what became
of each (``sudarshan/books/leftover_cancel.py``, which reads the books itself, decides, claims
and cancels). With ``SUDARSHAN_LEFTOVER_CANCEL`` off, the default, it answers "off" and reads
nothing. No thread, timer, scheduler or event loop is added to the app; the request holds one
green thread (eventlet) or one pool thread (gthread) while Upstox answers.
"""

from __future__ import annotations

import os

from flask import Blueprint, jsonify, request

from sudarshan.autologin.handoff import (
    MAX_SEALED_BYTES,
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    open_sealed,
)
from sudarshan.books import leftover_cancel, order_flags
from sudarshan.vault import BOOKS_LEFTOVER_INFO, fernet_for, pepper_from
from utils import real_threading
from utils.lazy import LazyInit
from utils.logging import get_logger

logger = get_logger(__name__)

sudarshan_books_bp = Blueprint("sudarshan_books", __name__, url_prefix="/sudarshan/books")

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


def _refused(status: int, message: str):
    return jsonify({"status": "error", "message": message}), status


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
