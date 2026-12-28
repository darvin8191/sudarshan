"""SUDARSHAN (M2.1): the key of the login codes: shown for the password, and changed for a new one.

An authenticator app makes the six-digit codes from a key that this account and the app both hold.
OpenAlgo makes that key once, with the account. This blueprint is a SUDARSHAN addition to its Profile
page (TOTP), for the owner's account alone (OpenAlgo session + CSRF):

    GET  /sudarshan/login-key/api/state     whether 2FA is on, and whether a new key waits
    POST /sudarshan/login-key/api/show      the key in use, for the account password
    POST /sudarshan/login-key/api/new       a new key to add to the app: the password and, while 2FA
                                            is on, the code the app shows now
    POST /sudarshan/login-key/api/confirm   a code made from the new key: it takes the old one's place
    POST /sudarshan/login-key/api/drop      keep the old key: the one that waits is forgotten

A new key counts only once a code made from it was right, by the same check that signs in: nobody
is locked out by a key his app does not have, and until then the old one works as it did. It waits
in this process's memory, sealed as the account's is, for ``WAITS_S``; a restart forgets it. A page
the phone closed while the authenticator app was open finds by ``state`` that it still waits, and a
confirm whose answer was lost can be sent again. With the change a password reset that a code of the
old key had approved ends, and the owner is told on Telegram.

Whoever holds the key can make the codes, so it goes nowhere else: not in the page's own data
(``/auth/profile-data`` names it no more), not in the session cookie, which a browser can read, and
never in a log. A wrong password or code is noted in Login activity, and tries are few.

No thread and no wait: one password check a try, as at sign-in.
"""

from __future__ import annotations

import base64
import io
from functools import wraps

import pyotp
from flask import Blueprint, jsonify, request, session

from database.auth_db import decrypt_token, encrypt_token, log_login_attempt
from database.user_db import User, clear_password_reset_grants, db_session, find_user_by_username
from limiter import limiter
from sudarshan.guard import gate
from utils.ip_helper import get_real_ip
from utils.logging import get_logger
from utils.session import check_signed_in
from utils.thread_safe_cache import LockedTTLCache

logger = get_logger(__name__)

sudarshan_login_key_bp = Blueprint(
    "sudarshan_login_key", __name__, url_prefix="/sudarshan/login-key"
)

#: Every route that changes something (method, path), for the family layer's viewer test.
WRITE_ROUTES = tuple(
    ("POST", f"/sudarshan/login-key/api/{what}") for what in ("new", "confirm", "drop")
)
#: Each try carries the password or a code, so this is also how often one may be guessed.
TRIES = "5 per minute; 20 per hour"
MAX_PASSWORD = 1024
#: How long a new key waits for its first code.
WAITS_S = 600
#: The entry's name in the authenticator app.
ISSUER = "SUDARSHAN"

#: ``users.id`` to the new key that waits, sealed.
_waiting = LockedTTLCache(maxsize=8, ttl=WAITS_S)

OWNER_ONLY = "Only the owner's account has a key for login codes here."
NOTHING = "Nothing was changed."
TOO_MANY = "Too many tries. Wait a minute, then try again."
TOO_MANY_HOUR = "Too many tries in an hour. Try again later."
WRONG_PASSWORD = (
    f"That is not the password you sign in to SUDARSHAN with. {NOTHING} Check it and try again."
)
NEEDS_CODE = "Type the 6 digits your authenticator app shows now, too: 2FA is on for this account."
CLOCK = (
    "If the next one is refused too, set the phone's date and time to automatic: a code is made "
    "from the time."
)
WRONG_CODE = f"That is not the code your app shows now. {NOTHING} Wait for its next code. {CLOCK}"
WRONG_NEW_CODE = (
    "That code is not from the new key, so the old key still works. Add the new key to your app, "
    f"then type the code its new entry shows. {CLOCK}"
)
OLD_KEYS_CODE = (
    "That code is from the old key. Type the one that the new entry in your app shows. The old key "
    "still works until then."
)
NOT_WAITING = (
    "The new key was kept for 10 minutes, and it is no longer there. The old key still works. Make "
    "a new key again."
)
NOT_SAVED = "The new key could not be saved, so the old one still works. Try again in a minute."
TOLD = (
    "The key for your SUDARSHAN login codes was changed just now, on the Profile page. If that was "
    "not you, change your password at once: Profile, Account."
)


def _said(status: int, message: str):
    return jsonify({"status": "error", "message": message}), status


@sudarshan_login_key_bp.errorhandler(429)
def _rate_limited(error):
    return _said(429, TOO_MANY_HOUR if "hour" in str(error.description) else TOO_MANY)


@sudarshan_login_key_bp.after_request
def _never_kept(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def _owners(view):
    """Hand the view OpenAlgo's owner (admin) account when it is the one signed in; refuse others."""

    @wraps(view)
    @check_signed_in
    def wrapper():
        owner = find_user_by_username()
        if owner is None or session.get("user") != owner.username:
            return _said(403, OWNER_ONLY)
        return view(owner)

    return wrapper


def _asked() -> dict:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _password_is_right(user: User, password: object) -> bool:
    if isinstance(password, str) and 0 < len(password) <= MAX_PASSWORD:
        if user.check_password(password):
            return True
    _note("wrong password")
    return False


def _note(why: str) -> None:
    log_login_attempt(session.get("user"), get_real_ip(), request.headers.get("User-Agent", ""),
                      status="failed", login_type="login key", failure_reason=why)  # fmt: skip


def _code(asked: dict) -> str:
    """The six digits typed, or "" for anything else."""
    typed = asked.get("code")
    code = typed.replace(" ", "") if isinstance(typed, str) else ""
    return code if len(code) == 6 and code.isascii() and code.isdigit() else ""


def _shown(user: User, key: str):
    """The key as the page needs it: text to paste, a link an authenticator app opens, a picture
    for another device's camera."""
    import qrcode

    link = pyotp.TOTP(key).provisioning_uri(name=user.email, issuer_name=ISSUER)
    picture = io.BytesIO()
    qrcode.make(link, box_size=8, border=4).save(picture, format="PNG")
    data = {"key": key, "link": link, "qr": base64.b64encode(picture.getvalue()).decode()}
    return jsonify({"status": "success", "data": data})


@sudarshan_login_key_bp.route("/api/state", methods=["GET"])
@_owners
def state(user: User):
    sealed = _waiting.get(user.id)
    waits = sealed is not None and sealed != user.totp_secret
    data = {"two_factor": bool(user.totp_enabled), "waiting": waits}
    return jsonify({"status": "success", "data": data})


@sudarshan_login_key_bp.route("/api/show", methods=["POST"])
@limiter.limit(TRIES)
@_owners
def show(user: User):
    if not _password_is_right(user, _asked().get("password")):
        return _said(403, WRONG_PASSWORD)
    return _shown(user, user.get_totp_secret())


@sudarshan_login_key_bp.route("/api/new", methods=["POST"])
@limiter.limit(TRIES)
@_owners
def new(user: User):
    asked = _asked()
    if not _password_is_right(user, asked.get("password")):
        return _said(403, WRONG_PASSWORD)
    if user.totp_enabled:
        code = _code(asked)
        if not code:
            return _said(400, NEEDS_CODE)
        if not user.verify_totp(code):
            _note("wrong code")
            return _said(403, WRONG_CODE)
    key = pyotp.random_base32()
    _waiting[user.id] = encrypt_token(key)
    logger.info("Login key: a new one was made and waits for its first code")
    return _shown(user, key)


@sudarshan_login_key_bp.route("/api/confirm", methods=["POST"])
@limiter.limit(TRIES)
@_owners
def confirm(user: User):
    sealed = _waiting.get(user.id)
    if sealed is None:
        return _said(409, NOT_WAITING)
    code = _code(_asked())
    if not (code and pyotp.TOTP(decrypt_token(sealed)).verify(code)):
        _note("wrong code")
        return _said(403, OLD_KEYS_CODE if code and user.verify_totp(code) else WRONG_NEW_CODE)
    if user.totp_secret != sealed:  # else it is in use already, and that answer was lost
        user_id = user.id
        try:
            user.totp_secret = sealed
            db_session.commit()
        except Exception:
            db_session.rollback()
            logger.exception("Login key: the new one could not be saved")
            return _said(500, NOT_SAVED)
        # A reset approved by a code of the old key would still set another password.
        clear_password_reset_grants(user_id)
        logger.info("Login key: the new one is in use")
        gate._tell_owner(TOLD)  # queued, and never fails the change
    return jsonify({"status": "success", "data": {}})


@sudarshan_login_key_bp.route("/api/drop", methods=["POST"])
@_owners
def drop(user: User):
    _waiting.pop(user.id, None)
    return jsonify({"status": "success", "data": {}})
