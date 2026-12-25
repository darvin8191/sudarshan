"""SUDARSHAN (M20.8, D25): the Features page's API: features on and off from the phone.

This blueprint is a SUDARSHAN addition to OpenAlgo. Owner routes (OpenAlgo session + CSRF, the
owner account only, like the System page's):

    GET  /sudarshan/switches/api/state    every switch, what runs now, and the last answers
    POST /sudarshan/switches/api/change   ask for one switch on or off; the account password with it

This process changes no setting. It leaves a note for a small program of root's, which judges it by
its own list, writes the line, restarts the services and answers in a file this page reads
(``sudarshan/switches/README.md``: the design, what may be on the list and what never is). On a
server whose owner has not installed that program, the state says so with the steps, and a change
is refused.

The password is asked for every change and not a login code: a signed-in browser can read the
code's key on the Profile page, so a code would prove nothing the session does not have already. A
wrong one is recorded in Login activity, and tries are few (``CHANGE_LIMIT``).

The state is a dozen small file reads and nothing else: no connection, no thread, no wait, under
eventlet and under gthread alike. ``WRITE_ROUTES`` lists the route that changes something, for the
family layer's test.
"""

from __future__ import annotations

from functools import wraps
from pathlib import Path

from flask import Blueprint, jsonify, request, session

from database.auth_db import log_login_attempt
from database.user_db import find_user_by_username
from limiter import limiter
from sudarshan.switches import ask, state, words
from sudarshan.switches.root import helper
from sudarshan.switches.steps import INSTALL
from utils.ip_helper import get_real_ip
from utils.logging import get_logger
from utils.session import check_session_validity

logger = get_logger(__name__)

sudarshan_switches_bp = Blueprint("sudarshan_switches", __name__, url_prefix="/sudarshan/switches")

#: Every route that changes something (method, path), for the family layer's viewer test.
WRITE_ROUTES = (("POST", "/sudarshan/switches/api/change"),)
#: Each try carries the password, so this is also how often one may be guessed.
CHANGE_LIMIT = "5 per minute; 20 per hour"
APP = Path(__file__).resolve().parents[1]
FIELDS = {"switch", "to", "password"}
MAX_PASSWORD = 1024

OWNER_ONLY = "Only the owner's account can open the Features page."
TOO_MANY = "Too many tries. Wait a minute, then try again."
TOO_MANY_HOUR = "Too many tries in an hour. Try again later."
WRONG_PASSWORD = (
    "That is not the password you sign in to SUDARSHAN with. Nothing was changed. Check it and try "
    "again."
)
WAITING = "Another change is still running. Wait until it is done, then try again."
NOT_WRITTEN = (
    "The request could not be saved on the server, and nothing was changed. Have the server looked "
    "at: its disk may be full."
)


def server() -> state.Seen:
    """What this account sees of the server now; the tests put their own in its place."""
    return state.Seen(app=APP)


def _owner_only(view):
    """The logged-in session must be OpenAlgo's owner (admin) account."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        owner = find_user_by_username()
        if owner is None or session.get("user") != owner.username:
            return _said(403, OWNER_ONLY)
        return view(*args, **kwargs)

    return wrapper


def _said(status: int, message: str):
    return jsonify({"status": "error", "message": message}), status


@sudarshan_switches_bp.errorhandler(429)
def _rate_limited(error):
    return _said(429, TOO_MANY_HOUR if "hour" in str(error.description) else TOO_MANY)


@sudarshan_switches_bp.route("/api/state", methods=["GET"])
@check_session_validity
@_owner_only
@limiter.limit("120 per minute")
def read_state():
    data = state.page(server())
    data["steps"] = [] if data["ready"] else [step._asdict() for step in INSTALL]
    response = jsonify({"status": "success", "data": data})
    response.headers["Cache-Control"] = "no-store"
    return response


def _password_is_right(password: str) -> bool:
    owner = find_user_by_username()
    if owner is not None and owner.check_password(password):
        return True
    log_login_attempt(session["user"], get_real_ip(), request.headers.get("User-Agent", ""),
                      status="failed", login_type="features",
                      failure_reason="wrong password on the Features page")  # fmt: skip
    return False


@sudarshan_switches_bp.route("/api/change", methods=["POST"])
@check_session_validity
@_owner_only
@limiter.limit(CHANGE_LIMIT)
def change():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.keys() != FIELDS:
        return _said(400, f"{words.why_not(helper.UNREADABLE)} {words.NOTHING}")
    switch, to, password = body["switch"], body["to"], body["password"]
    seen = server()
    known = isinstance(switch, str) and switch in helper.SWITCHES and state.shipped(seen, switch)
    if not known or to not in (helper.OFF, helper.ON):
        return _said(400, f"{words.why_not(helper.UNKNOWN)} {words.NOTHING}")
    if not seen.ready:
        return _said(409, f"{words.why_not(words.NOT_READY)} {words.NOTHING}")
    code, sentence = state.why_not(seen, switch, to)
    if code:
        return _said(409, f"{sentence} {words.NOTHING}")
    if not isinstance(password, str) or not 0 < len(password) <= MAX_PASSWORD:
        return _said(403, WRONG_PASSWORD)
    if not _password_is_right(password):
        return _said(403, WRONG_PASSWORD)
    try:
        ident = ask.leave(seen, switch, to)
    except OSError:
        logger.exception("Features: the request could not be written")
        return _said(500, NOT_WRITTEN)
    if ident is None:
        return _said(409, WAITING)
    logger.info(f"Features: {switch} {to} asked for")
    return jsonify({"status": "success", "data": {"id": ident}}), 202
