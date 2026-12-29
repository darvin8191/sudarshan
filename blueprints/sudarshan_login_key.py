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
    POST /sudarshan/login-key/api/check     whether a code is from the key in use (E33, v0.29.2)

A new key counts only once a code made from it was right, by the same check that signs in: nobody
is locked out by a key his app does not have, and until then the old one works as it did. It waits
in this process's memory, sealed as the account's is, for ``WAITS_S``; a restart forgets it. A page
the phone closed while the authenticator app was open finds by ``state`` that it still waits, and a
confirm whose answer was lost can be sent again. Nothing here says that the old key works, or that
an entry can be deleted, unless it was checked: a refusal names its ``kind``, and once nothing waits
a code typed is told whether it is from the key in use. Each new entry has its day and time in its
name, so two of them are told apart in the app. With the change a password reset that a code of the
old key had approved ends.

``check`` answers the same at any later time, for a page whose "The new key is in use" is long gone:
the owner, with two entries in his app, had no way to see which was right (28 Dec 2026).

``show`` asks for the password alone, also while 2FA is on: it is the way back for an owner who lost
his authenticator app and is still signed in here. The owner is told on Telegram of a key that was
shown, and of a change.

Whoever holds the key can make the codes, so it goes nowhere else: not in the page's own data
(``/auth/profile-data`` names it no more), not in the session cookie, which a browser can read, and
never in a log. A wrong password or code is noted in Login activity, and the owner's tries are few;
a visitor who is not signed in uses up none of them.

No thread and no wait: one password check a try, as at sign-in.
"""

from __future__ import annotations

import base64
import io
from datetime import datetime
from functools import wraps
from typing import NamedTuple
from zoneinfo import ZoneInfo

import pyotp
from flask import Blueprint, jsonify, request, session

from database.auth_db import decrypt_token, encrypt_token, log_login_attempt
from database.user_db import PasswordResetGrant, User, db_session, find_user_by_username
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
IST = ZoneInfo("Asia/Kolkata")


class Waiting(NamedTuple):
    """A new key, sealed; when it was made, as its entry in the app names it; and the sealed key it
    was made over. It can take the place of that one only."""

    sealed: str
    made: str
    over: str


#: ``users.id`` to the new key that waits for its first code.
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
RAN_OUT = f"That code has just run out. Type the next one that the same entry shows. {CLOCK}"
OLD_KEYS_CODE = (
    "That code is from the old key. Type the one that the new entry in your app shows. The old key "
    "still works until then."
)
NOT_WAITING = (
    "No new key waits here any more: it is kept for 10 minutes. To see which entry in your app is "
    "the right one, type its code here. Or close this and make a new key again."
)
NOT_THIS_ONE = (
    "That code is not from the key in use, and no new key waits here any more: it is kept for 10 "
    "minutes. Type the code of the other entry in your app, or close this and make a new key again."
)
THIS_ONE = (
    "That code is from the key in use: keep this entry in your authenticator app. Any other one for "
    "your own sign-in here does not work and can be deleted. One named Family view belongs to a "
    "family member: keep it."
)
NOT_IN_USE = (
    "That code is not from the key in use. Type the code of another SUDARSHAN entry in your app. If "
    "none of them is right, set the phone's date and time to automatic and try again: a code is made "
    "from the time. Then press Get the key and add it to your app while you are signed in here."
)
WAITS_YET = (
    "That code is from the new key, which is not in use yet. Close this page and open it again to "
    "finish the change."
)
#: ``{made}`` is when the key was made, as its entry's name ends.
IN_USE = (
    "The new key is in use already: only the answer that said so was lost. Keep the entry with "
    "{made} in its name in your authenticator app, and delete the old one: its codes no longer work."
)
NOT_SAVED = "The new key could not be saved, so the old one still works. Try again in a minute."
IF_NOT_YOU = "If that was not you, change your password at once: Profile, Account."
TOLD = (
    "The key for your SUDARSHAN login codes was changed just now, on the Profile page. "
    f"{IF_NOT_YOU}"
)
TOLD_SHOWN = (
    "The key for your SUDARSHAN login codes was shown just now, on the Profile page. "
    f"{IF_NOT_YOU} Then make a new key: Profile, TOTP."
)


def _said(status: int, message: str, kind: str = ""):
    """A refusal in words; ``kind`` tells the page which one it is where it goes on differently."""
    more = {"kind": kind} if kind else {}
    return jsonify({"status": "error", "message": message, **more}), status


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


def _held(user: User) -> Waiting | None:
    """The new key that waits, or that has just taken its place. One whose place another key has
    taken meanwhile is forgotten: the kit on the laptop makes keys too."""
    held = _waiting.get(user.id)
    if held is not None and user.totp_secret not in (held.over, held.sealed):
        _waiting.pop(user.id, None)
        return None
    return held


def _ran_out(key: str, code: str) -> bool:
    """Whether a refused code is this key's of a moment ago. Typing one takes seconds of its 30, and
    to be told that it is another key's would have the owner delete the entry that is right."""
    return bool(code) and pyotp.TOTP(key).verify(code, valid_window=1)


def _code(asked: dict) -> str:
    """The six digits typed, or "" for anything else."""
    typed = asked.get("code")
    code = typed.replace(" ", "") if isinstance(typed, str) else ""
    return code if len(code) == 6 and code.isascii() and code.isdigit() else ""


def _shown(user: User, key: str, made: str = ""):
    """The key as the page needs it: text to paste, a link an authenticator app opens, a picture
    for another device's camera. ``made`` ends the entry's name: no colon, which the link's form
    keeps for itself."""
    import qrcode

    name = f"{user.email} {made}".strip()
    link = pyotp.TOTP(key).provisioning_uri(name=name, issuer_name=ISSUER)
    picture = io.BytesIO()
    qrcode.make(link, box_size=8, border=4).save(picture, format="PNG")
    qr = base64.b64encode(picture.getvalue()).decode()
    return jsonify(
        {"status": "success", "data": {"key": key, "link": link, "qr": qr, "made": made}}
    )


# ``_owners`` stands over the limit: behind nginx every visitor has one address, and the tries of
# one who is not signed in must not use up the owner's.


@sudarshan_login_key_bp.route("/api/state", methods=["GET"])
@_owners
def state(user: User):
    held = _held(user)
    waits = held is not None and held.sealed != user.totp_secret
    data = {"two_factor": bool(user.totp_enabled), "waiting": waits}
    return jsonify({"status": "success", "data": {**data, "made": held.made if waits else ""}})


@sudarshan_login_key_bp.route("/api/show", methods=["POST"])
@_owners
@limiter.limit(TRIES)
def show(user: User):
    if not _password_is_right(user, _asked().get("password")):
        return _said(403, WRONG_PASSWORD)
    logger.info("Login key: the one in use was shown")
    gate._tell_owner(TOLD_SHOWN)  # queued, and never fails the answer
    return _shown(user, user.get_totp_secret())


@sudarshan_login_key_bp.route("/api/new", methods=["POST"])
@_owners
@limiter.limit(TRIES)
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
    now = datetime.now(IST)
    made = f"{now.day} {now:%b %H.%M}"
    _waiting[user.id] = Waiting(encrypt_token(key), made, user.totp_secret)
    logger.info("Login key: a new one was made and waits for its first code")
    return _shown(user, key, made)


@sudarshan_login_key_bp.route("/api/confirm", methods=["POST"])
@_owners
@limiter.limit(TRIES)
def confirm(user: User):
    held = _held(user)
    code = _code(_asked())
    if held is None:
        if code and user.verify_totp(code):
            return _said(409, THIS_ONE, "in_use")
        _note("wrong code")
        late = _ran_out(user.get_totp_secret(), code)
        return _said(409, RAN_OUT if late else NOT_THIS_ONE, "nothing_waits")
    in_use = held.sealed == user.totp_secret  # its answer was lost, and it was sent again
    new_key = decrypt_token(held.sealed)
    if not (code and pyotp.TOTP(new_key).verify(code)):
        _note("wrong code")
        if in_use:
            return _said(409, IN_USE.format(made=held.made), "in_use")
        if _ran_out(new_key, code):
            return _said(403, RAN_OUT)
        old = _ran_out(user.get_totp_secret(), code)
        return _said(403, OLD_KEYS_CODE if old else WRONG_NEW_CODE)
    if not in_use:
        try:
            user.totp_secret = held.sealed
            # With it: a reset approved by a code of the old key could still set another password.
            PasswordResetGrant.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            db_session.commit()
        except Exception as error:
            db_session.rollback()
            # Its type only: the text and the traceback hold the statement's values, the key in it.
            logger.error("Login key: the new one could not be saved (%s)", type(error).__name__)
            return _said(500, NOT_SAVED)
        logger.info("Login key: the new one is in use")
        gate._tell_owner(TOLD)  # queued, and never fails the change
    return jsonify({"status": "success", "data": {"made": held.made}})


@sudarshan_login_key_bp.route("/api/drop", methods=["POST"])
@_owners
def drop(user: User):
    held = _held(user)
    if held is None:
        return _said(409, NOT_WAITING, "nothing_waits")
    if held.sealed == user.totp_secret:
        return _said(409, IN_USE.format(made=held.made), "in_use")
    _waiting.pop(user.id, None)
    return jsonify({"status": "success", "data": {}})


@sudarshan_login_key_bp.route("/api/check", methods=["POST"])
@_owners
@limiter.limit(TRIES)
def check(user: User):
    """Whether a code typed is from the key in use (E33): it changes nothing, whatever the code."""
    code = _code(_asked())
    if code and user.verify_totp(code):
        return jsonify({"status": "success", "data": {"words": THIS_ONE}})
    _note("wrong code")
    if _ran_out(user.get_totp_secret(), code):
        return _said(403, RAN_OUT)
    held = _held(user)
    if held is not None and _ran_out(decrypt_token(held.sealed), code):
        return _said(403, WAITS_YET)
    return _said(403, NOT_IN_USE)
