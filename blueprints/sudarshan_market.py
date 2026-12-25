"""SUDARSHAN (D24, M3.12): what the Market today page reads that no tick carries.

    GET /sudarshan/market/api/flows?part=cash

answers ``{"status": "success", "data": {"state", "words", "awaited", "figures"}}``: FII and DII
figures from Upstox's market-information API, read with the owner's daily token and kept by their
own day (``sudarshan/market/flows.py``; never retried). ``part`` is ``cash`` (each day's bought and
sold, and the month so far), ``fo`` (FII's open contracts in futures and options) or ``months`` (the
cash months before). ``figures`` holds the last good ones in every state, each with its day.

    GET /sudarshan/market/api/index?name=NIFTY

answers the shares NIFTY 50 (``NIFTY``) or NIFTY Bank (``BANKNIFTY``) holds and what each was last
published to weigh, with both dates (``sudarshan/market/index_shares.py``, typed files; nothing is
fetched).

Read-only: it places, changes and cancels nothing, and writes nothing. Each request is checked in
this order: an OpenAlgo session (401), the owner himself (403; a family phone has no OpenAlgo
session at all and is refused at the first), then the limit, counted per owner so a refused caller
never spends it. No thread, timer, scheduler or event loop here.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request, session

from extensions import is_owner_session
from limiter import limiter
from sudarshan.market import flows, index_shares, words
from utils.logging import get_logger
from utils.session import is_session_valid

logger = get_logger(__name__)

sudarshan_market_bp = Blueprint("sudarshan_market", __name__, url_prefix="/sudarshan/market/api")

LIMIT = "60 per minute"


def _answer(body: dict, status: int = 200):
    response = jsonify(body)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _refuse(message: str, status: int):
    return _answer({"status": "error", "message": message}, status)


def _owner_key() -> str:
    """The limiter's key: only a request that passed the session and owner checks reaches it."""
    return f"owner:{session.get('user') or ''}"


@limiter.limit(LIMIT, key_func=_owner_key)
def _flows():
    part = (request.args.get("part") or "").strip().lower()
    if part not in flows.PARTS:
        return _refuse(words.PICK_AGAIN, 400)
    try:
        data = flows.answer(part, session.get("user") or "", session.get("broker"))
    except Exception:
        logger.exception("Market: the %s figures could not be read", part)
        data = {"state": "unavailable", "words": words.FAILED, "awaited": None, "figures": None}
    return _answer({"status": "success", "data": data})


@limiter.limit(LIMIT, key_func=_owner_key)
def _index():
    name = (request.args.get("name") or "").strip().upper()
    if name not in index_shares.INDICES:
        return _refuse(words.PICK_AGAIN, 400)
    try:
        found = index_shares.of(name)
    except Exception:
        logger.exception("Market: the shares of %s could not be read", name)
        found = None
    if found is None:
        return _refuse(words.LIST_FAILED, 503)
    return _answer({"status": "success", "data": found})


def _owner_only(view):
    """The checks every route meets first: an OpenAlgo session, then the owner himself."""
    try:
        if not is_session_valid():
            return _refuse(words.SESSION, 401)
        if not is_owner_session():
            return _refuse(words.OWNER_ONLY, 403)
    except Exception:
        logger.exception("Market: the session could not be checked")
        return _refuse(words.SESSION, 401)
    return view()


@sudarshan_market_bp.route("/flows", methods=["GET"])
def flow_figures():
    return _owner_only(_flows)


@sudarshan_market_bp.route("/index", methods=["GET"])
def index_list():
    return _owner_only(_index)


@sudarshan_market_bp.errorhandler(429)
def busy(error):
    return _refuse(words.BUSY, 429)
