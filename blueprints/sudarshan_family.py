"""SUDARSHAN (M20.6, M8.15): OpenAlgo's two doors to the family view's service (P6 B1).

The family view is the sudarshan-family service (``sudarshan/family/``) on 127.0.0.1:5585, run as
its own account ``sudarshan-family``. This blueprint keeps no state but a nonce book, and nothing
in it is reachable by a family member: a family phone carries only the family cookie, which
OpenAlgo never reads, so every route below answers it as it answers a stranger.

1. **The owner bridge**, ``/sudarshan/family/api/<op>``, for the owner's Family page. One route per
   admin op of the family contract (``ADMIN_OPS`` in ``sudarshan/family/contract.py``), named as
   the op: a read (``READS``) is a GET with its fields in the query string, every other op a POST
   with its fields as a JSON object, a look at what a member sees (``LOOK``) included. Checked in
   this order: an OpenAlgo session (401 ``signed_out``), the owner himself (403 ``forbidden`` for
   any other session, reading included), CSRF on a POST (403 ``csrf``), then the limiter of the
   op's class (reads and looks 120 a minute each, writes 30), which counts only what passed the
   checks, so nobody else can spend the owner's budget. The
   fields are read against the contract (``invalid`` and the field otherwise) and only the op's
   own fields go on. Then the op is forwarded once, never retried:

   - who listens on 5585 is looked up first (``sudarshan.alerts.loopback``): only the account
     ``sudarshan-family`` may hold it (cross-design Y14). No such account, nobody listening,
     another account's program, or a table that cannot be read: nothing is sent;
   - the body is one Fernet token under ``FAMILY_ADMIN_INFO`` (60 s, once), ``{"op", "nonce",
     "principal": "owner", <the op's fields>}`` (the contract's admin door), posted to
     ``/v1/admin/<op>`` through the shared httpx client: 3 s for a read (13 s for ``preview``, a
     look at what a member sees, which waits for the portfolio as their phone does), 6 s for a
     write, 1 s to connect, no redirect followed, the answer read up to 2 MiB within that time. Under eventlet it
     is a green socket wait that yields to the hub; under gthread it holds one pool thread for at
     most that. No thread, timer or event loop is added to the app;
   - the answer is the contract's envelope, ``{"status": "success", "data"}`` (the ``Off`` record
     when the family view is switched off) or ``{"status": "error", "code", "message", "field"?}``
     in the service's own sentence, the bridge's words when it gave none fit to show; never a
     status code, an exception or an endpoint. Two codes are the bridge's own: ``unavailable``
     (the service could not be reached, or could not confirm the request came from here) and
     ``not_confirmed`` (a write sent and not answered: read the page again before repeating it).

2. **The internal route**, ``POST /sudarshan/family/internal/watchlists`` (M8.15): the family
   service reads the lists the owner shares. The contract gives no shape for it, so it is this:
   the body is one Fernet token under ``FAMILY_INTERNAL_INFO`` (60 s, once), ``{"op":
   "watchlists", "nonce", "principal": "sudarshan-family", "list_ids": [1 to 50 distinct ids],
   "member_id", "role"}``, at most 4 KiB. No session and no CSRF (the service has no browser to
   forge; the seal is its proof). A request carrying any header nginx sets is 404 before anything
   else; then the length (411), the size (413), the seal, op and principal (403), the fields
   (400), the member's own pace (429: 120 a minute for each member, counted apart, so one
   member's phone never spends what another's needs; only a request this server's family service
   sealed is counted, never a stranger's), and last the nonce (403 for one used before; a full
   nonce book 503 ``busy``). The pace comes before the nonce is kept, and the book has room for
   every member at full pace, so one member cannot fill it either.
   The answer is ``{"status": "success", "data": {"lists": [{"id", "name", "created_at", "rows":
   [{"symbol", "exchange", "instrument_key", "name", "tick_size", "lot_size"}]}], "gone": [id]}}``:
   the lists asked for that OpenAlgo's own note (3.) says the owner shared with that member or
   their role, in that order, rows in the list's order, each resolved through OpenAlgo's master
   (``get_symbol_info``; null where the master lacks it), and every other id as gone. OpenAlgo's
   own list rows only: never a flag, a note, a section or a follow row of Watchlists v2, nor
   anything else of the owner's. ``created_at`` tells a list from a later one OpenAlgo gave the
   same id: the note keeps the one the list had when it was shared, and a list that differs is
   gone.

3. **The note of shared lists** (review M3, feat/family-c): which member sees which list is decided
   in the family service, the internet-facing process, so OpenAlgo keeps its own note of every
   watchlist share the owner makes through 1. and serves no list it does not name. It is one entry
   of the owner vault (mode 600; sudarshan-family cannot read it), written as the owner's ops pass:
   a ``share_set`` of kind ``book`` is refused here, unsent (v0.12.0 review H1: nothing enforces
   one); a ``share_set`` of one of his lists that the service confirmed is noted with the list's
   ``created_at``; a ``share_remove`` is forgotten before it is sent, and noted again only when the
   service answered that it still has the share; a removed member's shares are forgotten; and a
   ``share_list`` forgets every entry whose share the service no longer has (v0.12.0 review L7:
   the vault is not rolled back with family.db).

4. **The parts switched on for one member** (v0.27.0), ``POST /sudarshan/family/internal/<part>``,
   one route for each of the contract's ``INTERNAL_PARTS``. The door is the internal route's own:
   the same key, principal, checks and order, the fields read against the contract, and each
   member's own pace (``MEMBER_PACE``: the parts together, and the symbol search apart from
   them). What a part answers is ``sudarshan/family/publish/``: only while the note
   (3.) holds the owner's switch for that member (a ``share_set`` of a kind of ``MEMBER_KINDS``
   that the service confirmed is noted with its ref, its level and its end), at that level, and
   with the fields of the contract's record alone. A member without the switch is answered 403
   ``not_shared``, whatever the family service says it has. The part ``noted`` answers only that:
   whether the note holds one switch, for the parts that read nothing else of OpenAlgo's.

5. **The note of each member's privacy** (v0.27.0). A part's figures are masked by the member's own
   P&L and Orders choices in the family service; OpenAlgo's publisher masks them first, on a note
   of its own (``family_member_privacy`` in the owner vault): the choices the owner sent in a
   ``member_create`` or ``member_update`` that the service confirmed with the same choices. A
   member the note does not name is treated as shown nothing (less, never more) until the owner
   saves their privacy once more; a removed member's entry is forgotten.

6. **What the owner's page is told beside the service's answer** (v0.27.0), so that it says what a
   member really gets after a reload: each row of ``share_list`` carries ``noted`` (false when
   the note does not hold that share as the service has it, so the family sees none of it, or
   less), and each card of ``member_list``, ``member_create`` and ``member_update`` carries
   ``privacy_noted`` (false when the note of their privacy is not what the card says).
"""

import json
import math
import os
import re
import threading
import time
from collections import deque
from datetime import datetime

import httpx
from flask import Blueprint, current_app, jsonify, request, session
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from database.token_db_enhanced import get_symbol_info
from database.user_db import find_user_by_username
from extensions import is_owner_session
from limiter import limiter
from sudarshan.alerts import loopback
from sudarshan.autologin.config import is_loopback_url
from sudarshan.autologin.handoff import (
    SEAL_TTL_S,
    HandoffRejected,
    NonceBook,
    NoncesFull,
    read_sealed,
    seal,
    use_nonce,
)
from sudarshan.family import contract, publish
from sudarshan.family import privacy as member_privacy
from sudarshan.family.words import BOOK_SHARE_REFUSED
from sudarshan.vault import (
    FAMILY_ADMIN_INFO,
    FAMILY_INTERNAL_INFO,
    SecretUnreadable,
    Vault,
    fernet_for,
    pepper_from,
)
from utils import real_threading
from utils.httpx_client import get_httpx_client
from utils.lazy import LazyInit
from utils.logging import get_logger
from utils.session import is_session_valid, revoke_user_tokens
from utils.thread_safe_cache import MISSING, LockedTTLCache

logger = get_logger(__name__)

sudarshan_family_bp = Blueprint("sudarshan_family", __name__, url_prefix="/sudarshan/family")
API_PREFIX = "/sudarshan/family/api"
INTERNAL_PATH = "/sudarshan/family/internal/watchlists"

SERVICE_URL = f"http://127.0.0.1:{contract.PORT}"
READS = frozenset({"state", "member_list", "device_list", "audit_list", "share_list"})
#: SUDARSHAN D33: a look at what a member sees changes nothing of theirs, but its first one writes a
#: line of the audit, so it is asked as a write is (a POST with the app's own CSRF token: no other
#: site can write such a line). It is paced as the reads are, its page asks several at once, and one
#: that is not answered was simply not seen.
LOOK = "preview"
ADMIN_MAX_BYTES = contract.LIMITS["admin_bytes"]
ANSWER_MAX_BYTES = 2 * 1024 * 1024
CONNECT_TIMEOUT_S = 1.0
#: A look waits as the member's own phone does, for a read of the portfolio that may take 12 s;
#: every other op is the service's own.
TIMEOUTS_S = {"read": 3.0, "write": 6.0, "look": 13.0}
LIMITS = {"read": "120 per minute", "write": "30 per minute", "look": "120 per minute"}
#: One scope for a class, so the class is what is limited, not each route of it.
SCOPES = {cls: f"sudarshan-family-{cls}" for cls in LIMITS}
MAX_INT = 2**53 - 1
INTERNAL_OP, INTERNAL_PRINCIPAL = "watchlists", contract.SERVICE
INTERNAL_MAX_BYTES = 4 * 1024
MAX_LIST_IDS = 50
#: What one member's screens may ask of the sealed doors in a minute, each member counted apart
#: (v0.27.0): the shared lists, the parts together (each is kept by the family service between
#: reads), and the symbol search apart from them, so that typing never holds back a screen. The
#: family service's own paces are lower, so a member meets its sentence first.
MEMBER_PACE = {"lists": 120, "parts": 120, "symbols": 60}
#: The members whose pace is kept at once: a few more than a family has, for one just removed.
PACED_MEMBERS = contract.LIMITS["max_members"] + 2
#: Set by nginx on every proxied location: the family service calls 127.0.0.1:5000 directly. L7
#: (feat/family-c): the contract's list, so the family service's sealed doors refuse the same five.
PROXY_HEADERS = contract.FORWARDED_HEADERS
#: A browser page names its origin on every cross-origin POST; the family service never does
#: (security review v0.21.0, F1): refused like a request nginx forwarded, before the body is read,
#: as the other sealed routes refuse it.
BROWSER_HEADERS = ("Origin",)
#: Where the listener check looks (a test points it at tables of its own).
TCP_TABLES = loopback.TCP_TABLES
#: The contract's codes, and the bridge's own two.
STATUS = {**contract.ERROR_STATUS, "unavailable": 503, "not_confirmed": 504}
#: What gives a message away as written for a developer: never shown to the owner.
_TECHNICAL = re.compile(r"Traceback|\w+(?:Error|Exception)\b|HTTP/?[\d\s]|://")
#: Codes of the viewer door: from the admin door they are a fault, never passed on (one of them
#: would send the owner to the login page).
_VIEWER_CODES = frozenset({"signin_failed", "signed_out", "csrf", "locked", "code_mismatch"})
WORDS = {
    "signed_out": "Your session has ended. Log in again.",
    "forbidden": "Only the account owner can manage the family view.",
    "csrf": "This page is out of date. Reload it and try again.",
    "busy": "Too many requests. Wait a minute, then try again.",
    "invalid": "That request could not be read. Open the page again, then repeat it.",
    "too_large": "That is too large to send to the family view.",
    "not_ready": "This part of the family view is not ready yet.",
    "not_set_up": "The family view is not set up on this server yet. Run its one-time set-up "
    "first (the family view's set-up in sudarshan/README.md).",
    "not_answering": "The family service is not answering. Nothing was changed; try again in a "
    "minute.",
    "held": "Another program on this server holds the family service's port, so nothing was sent "
    "to it. Stop that program, then restart sudarshan-family.",
    "unchecked": "It cannot be checked which program holds the family service's port, so nothing "
    "was sent to it.",
    "sealed": "The family service could not confirm that this request came from OpenAlgo. The "
    "deploy makes the family's keys again at its next run; try again after it.",
    "not_confirmed": "Not confirmed: open the Family page again to see whether it was done.",
    "failed": "The family view could not do that just now. Try again in a minute.",
}

_warned = LockedTTLCache(maxsize=16, ttl=600)
_admin_lazy = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), FAMILY_ADMIN_INFO), "sudarshan-family-admin-seal"
)
_internal_lazy = LazyInit(
    lambda: fernet_for(pepper_from(os.environ), FAMILY_INTERNAL_INFO),
    "sudarshan-family-internal-seal",
)
#: A nonce is kept 2 x 60 s. The book has room for every paced member asking at full pace for
#: that long, and a request is counted against its member before its nonce is kept, so no member
#: can fill it; past that it answers busy rather than forget a live nonce.
_nonces = NonceBook(PACED_MEMBERS * sum(MEMBER_PACE.values()) * (2 * SEAL_TTL_S // 60),
                    lock=real_threading.RLock())  # fmt: skip


class _MemberPace:
    """Each member's own count of what was asked for them in the last minute, by scope
    (``MEMBER_PACE``). ``take`` counts one and says whether it may go on: check and count are one
    hold of a real lock (in-memory bookkeeping only), so two requests cannot both take the last
    place under either worker. At most ``members`` are kept; a member idle for a minute makes
    room, and with none idle a new one is refused rather than another's count dropped."""

    def __init__(self, limits: dict[str, int], members: int, clock=time.monotonic):
        self.limits, self.members, self._clock = limits, members, clock
        self._lock = real_threading.Lock()
        self._asked: dict[int, dict[str, deque]] = {}

    def take(self, scope: str, member_id: int) -> bool:
        now = self._clock()
        with self._lock:
            if member_id not in self._asked and len(self._asked) >= self.members:
                for idle in [m for m, scopes in self._asked.items()
                             if all(not d or now - d[-1] >= 60.0 for d in scopes.values())]:  # fmt: skip
                    del self._asked[idle]
                if len(self._asked) >= self.members:
                    return False
            asked = self._asked.setdefault(member_id, {}).setdefault(scope, deque())
            while asked and now - asked[0] >= 60.0:
                asked.popleft()
            if len(asked) >= self.limits[scope]:
                return False
            asked.append(now)
            return True

    def clear(self) -> None:
        with self._lock:
            self._asked.clear()


_pace = _MemberPace(MEMBER_PACE, PACED_MEMBERS)


def _warn_once(kind: str, message: str, *args) -> None:
    with _warned.lock:
        first = _warned.get(kind, MISSING) is MISSING
        if first:
            _warned[kind] = True
    if first:
        logger.warning(message, *args)


def _service_url() -> str:
    """The family service: 127.0.0.1:5585, or a test's loopback stand-in, never another host."""
    url = (os.environ.get("SUDARSHAN_FAMILY_API_URL") or SERVICE_URL).rstrip("/")
    return url if url.startswith("http://") and is_loopback_url(url) else SERVICE_URL


def _family_uid() -> int | None:
    """The uid of the account ``sudarshan-family``; None where it does not exist."""
    try:
        import pwd
    except ImportError:  # not a Unix server: the family view runs only on one
        return None
    try:
        return pwd.getpwnam(contract.ACCOUNT).pw_uid
    except KeyError:
        return None


def _sentence(value) -> str | None:
    """A sentence the service wrote for a person, or None when it is not a plain one."""
    if not isinstance(value, str) or not 0 < len(value) <= 300 or not value.endswith("."):
        return None
    return value if value.isprintable() and not _TECHNICAL.search(value) else None


# -- answers -------------------------------------------------------------------------------------


def _answer(body: dict, status: int = 200):
    response = jsonify(body)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"  # members, invite links: never kept
    return response


def _error(code: str, message: str | None = None, field=None, status: int | None = None):
    body = {"status": "error", "code": code, "message": message or WORDS.get(code, WORDS["failed"])}
    if isinstance(field, str) and field:
        body["field"] = field
    return _answer(body, status or STATUS[code])


def _relay(status: int, body: dict):
    """The service's answer as the page's envelope."""
    if body.get("status") == "success":
        return _answer({"status": "success", "data": body.get("data")})
    code, message = body.get("code"), _sentence(body.get("message"))
    bare = body.get("message") in (None, "") or str(body.get("message")).lower() == "not found"
    if status == 501 or code == "not_ready" or (status == 404 and bare):
        return _error("not_ready", message)  # an op this service does not have yet
    if code == "forbidden":
        logger.error("Family: sudarshan-family could not open OpenAlgo's seal; peppers differ?")
        return _error("unavailable", message or WORDS["sealed"])
    if code in contract.ERROR_STATUS and code not in _VIEWER_CODES:
        return _error(code, message, body.get("field"))
    return _error("unavailable", message or WORDS["failed"])


# -- reading the request against the contract ----------------------------------------------------


class _Bad(Exception):
    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


def _clean(value, typ: str, name: str):
    """``value`` as a ``typ`` of the contract, a record cut to its own fields; else ``_Bad``."""
    if typ.endswith("|null"):
        return None if value is None else _clean(value, typ[:-5], name)
    if typ.endswith("[]"):
        if not isinstance(value, list):
            raise _Bad(name)
        return [_clean(item, typ[:-2], name) for item in value]
    if typ in contract.RECORDS:
        if not isinstance(value, dict):
            raise _Bad(name)
        return _clean_fields(value, contract.record(typ), name)
    if typ == "string":
        ok = isinstance(value, str)
    elif typ == "bool":
        ok = isinstance(value, bool)
    elif typ in ("int", "number"):
        ok = type(value) is int or (typ == "number" and type(value) is float)
        ok = ok and math.isfinite(value) and abs(value) <= MAX_INT
    else:
        ok = typ == "json" or value in contract.ENUMS.get(typ, ())
    if not ok:
        raise _Bad(name)
    return value


def _clean_fields(source: dict, fields, name: str | None = None) -> dict:
    out = {}
    for field in fields:
        where = name or field.name
        if field.name in source:
            out[field.name] = _clean(source[field.name], field.type, where)
        elif not field.optional:
            raise _Bad(where)
    return out


def _from_query(raw: str, typ: str, name: str):
    base = contract.base_type(typ)
    if base == "int":
        if not re.fullmatch(r"-?[0-9]{1,15}", raw):
            raise _Bad(name)
        return int(raw)
    return raw  # a string or an enum, checked by _clean


def _class_of(name: str) -> str:
    return "read" if name in READS else "look" if name == LOOK else "write"


def _fields(op: contract.SealedOp) -> dict:
    """The op's own fields from the query string (a read) or the JSON body (a write)."""
    fields = contract.parse_fields(op.req)
    if op.name in READS:
        source = {f.name: _from_query(request.args[f.name], f.type, f.name)
                  for f in fields if request.args.get(f.name, "") != ""}  # fmt: skip
        return _clean_fields(source, fields)
    if (request.content_length or 0) > ADMIN_MAX_BYTES:
        raise RequestEntityTooLarge()
    request.max_content_length = ADMIN_MAX_BYTES  # a body with no length is cut here too
    source = request.get_json(silent=True) if request.get_data(cache=True) else {}
    if not isinstance(source, dict):
        raise _Bad("body")
    return _clean_fields(source, fields)


# -- the forward -----------------------------------------------------------------------------------


class _Unsent(Exception):
    """The service took no request: nothing was done."""


class _Unanswered(Exception):
    """The request went out and no usable answer came back."""


def _listener(url: str):
    """None when the request may go to the family service's port; else the answer to give."""
    uid = _family_uid()
    if uid is None:
        _warn_once("account", "Family: there is no account sudarshan-family; nothing was sent")
        return _error("unavailable", WORDS["not_set_up"])
    held = loopback.holder(url, TCP_TABLES, expected_uid=uid)
    if held == loopback.OURS:
        return None
    reason = loopback.refusal(url, TCP_TABLES, expected_uid=uid)
    _warn_once(held, "Family: %s; nothing was sent", reason)
    words = {loopback.NOBODY: "not_answering", loopback.OTHER: "held"}.get(held, "unchecked")
    return _error("unavailable", WORDS[words])


def _post(url: str, blob: bytes, cls: str) -> tuple[int, bytes]:
    """One sealed POST: the status and the body read within the time and size allowed."""
    deadline = time.monotonic() + CONNECT_TIMEOUT_S + TIMEOUTS_S[cls]
    try:
        with get_httpx_client().stream(
            "POST", url, content=blob, follow_redirects=False,
            headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
            timeout=httpx.Timeout(TIMEOUTS_S[cls], connect=CONNECT_TIMEOUT_S),
        ) as answer:  # fmt: skip
            raw = bytearray()
            for chunk in answer.iter_bytes():
                raw += chunk
                if len(raw) > ANSWER_MAX_BYTES or time.monotonic() > deadline:
                    raise _Unanswered()
            return answer.status_code, bytes(raw)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise _Unsent() from exc
    except httpx.HTTPError as exc:
        raise _Unanswered() from exc


def _send(op: contract.SealedOp, fields: dict):
    """The op once at the family service; its answer in the page's envelope."""
    url = _service_url()
    refused = _listener(url)
    if refused is not None:
        return refused
    cls = _class_of(op.name)
    blob = seal(_admin_lazy.get(), op.name, principal=contract.ADMIN_PRINCIPAL, **fields)
    if len(blob) > ADMIN_MAX_BYTES:
        return _error("too_large")
    status, body = 0, None
    try:
        status, raw = _post(f"{url}{contract.ADMIN_PREFIX}{op.name}", blob, cls)
        body = json.loads(raw)
    except _Unsent:
        _warn_once("unsent", "Family: sudarshan-family did not take a %s request", op.name)
        return _error("unavailable", WORDS["not_answering"])
    except (_Unanswered, ValueError):
        pass
    if not isinstance(body, dict) or body.get("status") not in ("success", "error"):
        _warn_once("unanswered", "Family: sudarshan-family gave no answer to %s", op.name)
        if cls == "write":  # it may have been done: never say it was not
            return _error("not_confirmed")
        return _error("unavailable", WORDS["not_answering"])
    return _relay(status, body)


# -- who may call ----------------------------------------------------------------------------------


def _checked(op: contract.SealedOp, limited):
    """An OpenAlgo session, the owner, CSRF on a write; only then ``limited`` (the op, counted)."""

    def view():
        try:
            if not is_session_valid():
                revoke_user_tokens()
                session.clear()
                return _error("signed_out")
            if not is_owner_session():
                return _error("forbidden")
        except Exception:
            logger.exception("Family: the session could not be checked")
            return _error("failed")
        if op.name not in READS and current_app.config.get("WTF_CSRF_ENABLED", True):
            csrf = current_app.extensions.get("csrf")
            try:
                if csrf is None:
                    raise CSRFError()
                csrf.protect()
            except CSRFError:
                return _error("csrf")
        return limited()

    return view


#: Every view of this blueprint: the app's own CSRF check is let go for each (see the end).
_VIEWS = []


def _register(op: contract.SealedOp) -> None:
    def served():
        try:
            fields = _fields(op)
        except _Bad as bad:
            return _error("invalid", field=bad.field)
        noted = _NOTED.get(op.name)  # SUDARSHAN M3 (feat/family-c): the note of shared lists
        return noted(op, fields) if noted is not None else _send(op, fields)

    served.__name__ = f"family_{op.name}"  # one name per op for the limiter
    cls = _class_of(op.name)
    limited = limiter.shared_limit(LIMITS[cls], scope=SCOPES[cls])(served)
    view = _checked(op, limited)
    view.__name__ = op.name
    method = "GET" if cls == "read" else "POST"
    sudarshan_family_bp.add_url_rule(f"/api/{op.name}", endpoint=op.name, view_func=view,
                                     methods=[method])  # fmt: skip
    _VIEWS.append(view)


for _op in contract.ADMIN_OPS:
    _register(_op)


@sudarshan_family_bp.errorhandler(429)
def _rate_limited(error):
    return _error("busy", status=429)


@sudarshan_family_bp.errorhandler(RequestEntityTooLarge)
def _too_large(error):
    return _error("too_large")


@sudarshan_family_bp.errorhandler(Exception)
def _failed(error):
    """Nothing here ends in OpenAlgo's HTML error page: the page gets the envelope."""
    if isinstance(error, HTTPException):
        return error
    logger.exception("Family: the bridge failed on a request")
    return _error("failed")


# -- the internal route (M8.15) ------------------------------------------------------------------

INTERNAL_WORDS = {
    "not_found": "Not found.",
    "invalid": "The request did not name between 1 and 50 list ids and the member they are for.",
    "too_large": "The request is too large.",
    "forbidden": "The request was not sealed by this server's family service.",
    "busy": "Too many requests in the last two minutes.",
    "paced": "Too many requests for this member in the last minute.",
    "failed": "The lists could not be read just now.",
    # v0.27.0, the parts: read by the family service, which has its own words for the member
    "not_shared": "The owner has not switched this on for that member.",
    "unreadable": "The request did not carry the fields this part takes.",
}


def _refused(status: int, code: str):
    return _answer({"status": "error", "code": code, "message": INTERNAL_WORDS[code]}, status)


def _list_ids(value) -> list[int] | None:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_LIST_IDS:
        return None
    ids = [i for i in value if type(i) is int and 0 < i <= 2**31 - 1]
    return ids if len(ids) == len(value) == len(set(ids)) else None


def _row(symbol: str, exchange: str) -> dict:
    info = get_symbol_info(symbol, exchange)
    return {"symbol": symbol, "exchange": exchange,
            "instrument_key": getattr(info, "token", None) or None,
            "name": getattr(info, "name", None) or None,
            "tick_size": getattr(info, "tick_size", None),
            "lot_size": getattr(info, "lotsize", None)}  # fmt: skip


def _made_text(value) -> str | None:
    """A list's ``created_at`` as the route answers it and the note keeps it."""
    made = value.isoformat(sep=" ") if isinstance(value, datetime) else value
    return made or None


def shared_lists(ids: list[int], member_id: int, role: str) -> dict:
    """The owner's lists ``ids`` that the note shares with the member or their role, as the route
    answers them (see the module's note)."""
    from database import watchlist_db as oa

    noted = _noted_for(member_id, role)
    asked = [i for i in ids if i in noted]
    found = {}
    if asked:
        owner = find_user_by_username()
        if owner is None:
            raise LookupError("this instance has no owner account")
        try:
            found = {
                w.id: (w.name, w.created_at, [(i.symbol, i.exchange) for i in w.items])
                for w in oa.db_session.query(oa.Watchlist)
                .filter(oa.Watchlist.user_id == owner.username, oa.Watchlist.id.in_(asked))
                .all()
            }
        finally:
            oa.db_session.remove()  # a read: the connection goes back at once
    lists = []
    for lid in (i for i in asked if i in found):
        name, made, items = found[lid]
        if _made_text(made) not in noted[lid]:
            continue  # a later list OpenAlgo gave the same id: it was never shared
        lists.append({"id": lid, "name": name, "created_at": _made_text(made),
                      "rows": [_row(symbol, exchange) for symbol, exchange in items]})  # fmt: skip
    shown = {lst["id"] for lst in lists}
    return {"lists": lists, "gone": [i for i in ids if i not in shown]}


def _internal_lists(ids: list[int], member_id: int, role: str):
    try:
        return _answer({"status": "success", "data": shared_lists(ids, member_id, role)})
    except Exception:
        logger.exception("Family: the shared lists could not be read")
        return _refused(500, "failed")


def _unsealed(op: str):
    """The message of a request sealed for ``op`` by this server's family service, not yet used
    up, or the answer to give instead: ``(message, None)`` or ``(None, refusal)``. Every internal
    route asks this first, in this order: a header nginx or a browser sets, the length, the size,
    the seal, the principal. ``_admitted`` follows it once the fields name the member."""
    if any(header in request.headers for header in (*PROXY_HEADERS, *BROWSER_HEADERS)):
        return None, _refused(404, "not_found")
    length = request.content_length
    if length is None:
        refusal = {"status": "error", "code": "invalid", "message": "Length required."}
        return None, _answer(refusal, 411)
    if length > INTERNAL_MAX_BYTES:
        return None, _refused(413, "too_large")
    try:
        message = read_sealed(
            _internal_lazy.get(), request.get_data(cache=False), op=op,
            max_bytes=INTERNAL_MAX_BYTES,
        )  # fmt: skip
    except HandoffRejected as exc:
        _warn_once("refused", "Family: refused an internal request not sealed here (%s)", exc)
        return None, _refused(403, "forbidden")
    if message.get("principal") != INTERNAL_PRINCIPAL:
        _warn_once("principal", "Family: refused an internal request from another principal")
        return None, _refused(403, "forbidden")
    return message, None


def _admitted(scope: str, member_id: int, message: dict):
    """None when the request may be answered; else the refusal. Counted against its member's own
    pace first (SUDARSHAN v0.12.0 review M1: only a request that carried this server's seal is
    counted; v0.27.0: each member apart), and only then is its nonce kept, so a member past their
    pace keeps nothing here and can hold back nobody else."""
    if not _pace.take(scope, member_id):
        _warn_once("paced", "Family: a member's requests passed their pace at the internal routes")
        return _answer({"status": "error", "code": "busy", "message": INTERNAL_WORDS["paced"]}, 429)
    try:
        use_nonce(_nonces, message)
    except NoncesFull:
        _warn_once("busy", "Family: too many internal requests in the last two minutes")
        return _refused(503, "busy")
    except HandoffRejected as exc:
        _warn_once("refused", "Family: refused an internal request used before (%s)", exc)
        return _refused(403, "forbidden")
    return None


def _member_ok(member_id, role) -> bool:
    return type(member_id) is int and 0 < member_id <= 2**31 - 1 and role in contract.ROLES


@sudarshan_family_bp.route("/internal/watchlists", methods=["POST"])
def internal_watchlists():
    message, refusal = _unsealed(INTERNAL_OP)
    if refusal is not None:
        return refusal
    ids = _list_ids(message.get("list_ids"))
    member_id, role = message.get("member_id"), message.get("role")  # M3 (feat/family-c)
    if ids is None or not _member_ok(member_id, role):
        return _refused(400, "invalid")
    return _admitted("lists", member_id, message) or _internal_lists(ids, member_id, role)


# -- the parts switched on for one member (v0.27.0) -----------------------------------------------


def _granted(member_id: int, role: str) -> publish.Grant:
    """What the note gives the member, unexpired: the owner's switches for them."""
    now = int(time.time() * 1000)
    kinds: dict[str, dict[str, str]] = {}
    for entry in _note().values():
        kind, ref, level = entry.get("kind"), entry.get("ref"), entry.get("level")
        levels = contract.MEMBER_KINDS.get(kind, ((), ()))[1]
        until = entry.get("until")
        live = until is None or (type(until) is int and until > now)
        given = level in levels and contract.switch_ref_ok(kind, ref)
        if entry.get("member") == member_id and live and given:
            kinds.setdefault(kind, {})[ref] = level
    hidden = member_privacy.hidden_categories(_privacy_note().get(str(member_id)))
    return publish.Grant(member_id, role, kinds, frozenset(hidden))


def _part_view(op: contract.SealedOp):
    """The sealed route of one part: opened, read against the contract, counted, answered."""
    fields_of = contract.parse_fields(op.req)

    def served(fields: dict):
        try:
            part = publish.parts()[op.name]
            data = part(fields, _granted(fields["member_id"], fields["role"]))
        except publish.NotShared:
            return _refused(403, "not_shared")
        except publish.Unreadable:
            return _refused(400, "unreadable")
        except Exception:
            logger.exception("Family: the part %s could not be answered", op.name)
            return _refused(500, "failed")
        return _answer({"status": "success", "data": data})

    scope = op.name if op.name in MEMBER_PACE else "parts"

    def view():
        message, refusal = _unsealed(op.name)
        if refusal is not None:
            return refusal
        try:
            fields = _clean_fields(message, fields_of)
        except _Bad:
            return _refused(400, "unreadable")
        if not _member_ok(fields["member_id"], fields["role"]):
            return _refused(400, "unreadable")
        return _admitted(scope, fields["member_id"], message) or served(fields)

    view.__name__ = f"internal_{op.name}"
    return view


_PART_VIEWS = {op.name: _part_view(op) for op in contract.INTERNAL_PARTS}
for _name, _part in _PART_VIEWS.items():
    sudarshan_family_bp.add_url_rule(f"/internal/{_name}", endpoint=f"internal_{_name}",
                                     view_func=_part, methods=["POST"])  # fmt: skip


# -- the note of shared lists (review M3; SUDARSHAN feat/family-c) --------------------------------

NOTE_NAME = "family_list_shares"
NOTE_WORDS = {
    "not_mine": "That list is not among your watchlists any more. Open the Family page again.",
    "unread": "Your watchlists could not be read just now, so nothing was shared. Try again in a "
    "minute.",
    "unnoted": "The list was shared, but OpenAlgo could not keep its note of it, so the family "
    "cannot see it yet. Remove that share, then share the list again.",
    "unforgotten": "The share could not be removed just now. Nothing was changed; try again in a "
    "minute.",
    "switch_unnoted": "It was switched on, but OpenAlgo could not keep its note of it, so the "
    "member cannot see it yet. Switch it off, then on again.",
}
#: The note of each member's privacy (5. in the module's note): member id -> the four choices.
PRIVACY_NOTE_NAME = "family_member_privacy"
_vault_lazy = LazyInit(lambda: Vault(pepper=pepper_from(os.environ)), "sudarshan-family-vault")
#: One change of the note at a time. Plain on purpose: it is held across the vault's file I/O, so
#: under eventlet it is the hub's lock, as every request here runs on the hub (no real thread takes
#: it); under gthread it is a real one, and the read, change and write are one step.
_note_lock = threading.Lock()
#: How many times a share was added to the note (changed under ``_note_lock``): ``_share_list``
#: tidies the note only when none was added while the service answered its list.
_note_adds = [0]


def _note() -> dict:
    """The note's shares by share id; empty when there is none or it cannot be opened (then no list
    is served until the owner shares again)."""
    try:
        raw = _vault_lazy.get().get_secret(NOTE_NAME)
        found = json.loads(raw) if raw else {}
    except (SecretUnreadable, ValueError):
        _warn_once("note", "Family: the note of shared lists cannot be opened (saved under other "
                   "keys, or damaged); the owner shares the lists again to show them")  # fmt: skip
        return {}
    shares = found.get("shares") if isinstance(found, dict) and found.get("v") == 1 else None
    return {k: v for k, v in shares.items() if isinstance(v, dict)} if isinstance(shares, dict) \
        else {}  # fmt: skip


def _note_change(change) -> None:
    """``change(shares)`` under the lock, written when it says it changed something; raises when
    the vault cannot be read or written (the caller decides what that means)."""
    with _note_lock:
        shares = _note()
        if not change(shares):
            return
        if shares:
            text = json.dumps({"v": 1, "shares": shares}, separators=(",", ":"))
            _vault_lazy.get().set_secret(NOTE_NAME, text)
        else:
            _vault_lazy.get().clear_secret(NOTE_NAME)


def _privacy_note() -> dict:
    """Each member's privacy as the owner last saved it through the bridge, by member id; empty
    when there is none or it cannot be opened (then every member is shown no figure of a part)."""
    try:
        raw = _vault_lazy.get().get_secret(PRIVACY_NOTE_NAME)
        found = json.loads(raw) if raw else {}
    except (SecretUnreadable, ValueError):
        _warn_once("privacy", "Family: the note of the members' privacy cannot be opened; the "
                   "owner saves each member's privacy again to show them a part's figures")  # fmt: skip
        return {}
    members = found.get("members") if isinstance(found, dict) and found.get("v") == 1 else None
    return {k: v for k, v in members.items() if isinstance(v, dict)} if isinstance(members, dict) \
        else {}  # fmt: skip


def _privacy_change(change) -> None:
    """``change(members)`` under the note's lock, written when it says it changed something."""
    with _note_lock:
        members = _privacy_note()
        if not change(members):
            return
        if members:
            text = json.dumps({"v": 1, "members": members}, separators=(",", ":"))
            _vault_lazy.get().set_secret(PRIVACY_NOTE_NAME, text)
        else:
            _vault_lazy.get().clear_secret(PRIVACY_NOTE_NAME)


def _privacy_noted(card: dict, noted: dict) -> bool:
    """Whether the note of the member's privacy is what their card says."""
    return type(card.get("id")) is int and noted.get(str(card["id"])) == card.get("privacy")


def _noted_for(member_id: int, role: str) -> dict:
    """List id -> the ``created_at`` texts it was shared at with the member, their role or every
    member (a share with neither a member nor a role), unexpired."""
    now = int(time.time() * 1000)
    found: dict = {}
    for entry in _note().values():
        if entry.get("member") is not None:
            mine = entry.get("member") == member_id
        else:
            mine = entry.get("role") is None or entry.get("role") == role
        until = entry.get("until")
        live = until is None or (type(until) is int and until > now)
        if mine and live and type(entry.get("list")) is int:
            found.setdefault(entry["list"], set()).add(entry.get("made"))
    return found


def _list_made(ref: str) -> tuple[bool, str | None]:
    """Whether list ``ref`` is the owner's, and its ``created_at`` as the note keeps it."""
    from database import watchlist_db as oa

    owner = find_user_by_username()
    if owner is None:
        return False, None
    try:
        found = (
            oa.db_session.query(oa.Watchlist.created_at)
            .filter(oa.Watchlist.user_id == owner.username, oa.Watchlist.id == int(ref))
            .first()
        )
    finally:
        oa.db_session.remove()
    return (True, _made_text(found[0])) if found is not None else (False, None)


def _data_of(response):
    """The data of a success envelope, else None (the Off record is a success too)."""
    body = response.get_json(silent=True)
    return body.get("data") if isinstance(body, dict) and body.get("status") == "success" else None


def _done(response) -> bool:
    data = _data_of(response)
    return isinstance(data, dict) and data.get("ok") is True


def _share_set(op, fields):
    """A list shared: checked to be the owner's, sent, and noted once the service confirms it."""
    ref = fields.get("ref")
    if fields.get("kind") in contract.MEMBER_KINDS:
        return _switch_set(op, fields)
    if fields.get("kind") == "book":
        # SUDARSHAN v0.12.0 review H1: nothing enforces a share of a part of the books, so the
        # owner's side refuses it before anything is sent, in the family service's own sentence.
        return _error("invalid", BOOK_SHARE_REFUSED, "kind")
    if not (isinstance(ref, str) and ref.isascii() and ref.isdigit() and len(ref) <= 10):
        return _send(op, fields)  # a ref the service refuses in its words
    try:
        mine, made = _list_made(ref)
    except Exception:
        logger.exception("Family: a list to share could not be read")
        return _error("failed", NOTE_WORDS["unread"])
    if not mine:
        return _error("not_found", NOTE_WORDS["not_mine"])
    response = _send(op, fields)
    share = _data_of(response)
    if not (isinstance(share, dict) and type(share.get("id")) is int
            and share.get("kind") == "watchlist" and share.get("ref") == ref):  # fmt: skip
        return response  # refused, switched off or not confirmed: nothing to note
    entry = {"list": int(ref), "made": made, "member": fields.get("member_id"),
             "role": fields.get("role"), "until": fields.get("expires_at")}  # fmt: skip

    def note(shares: dict) -> bool:
        shares[str(share["id"])] = entry
        _note_adds[0] += 1
        return True

    try:
        _note_change(note)
    except Exception:
        logger.exception("Family: a shared list could not be noted")
        return _error("failed", NOTE_WORDS["unnoted"])
    return response


def _switch_set(op, fields):
    """A part switched on for one member, or its level changed (v0.27.0): sent, and noted once the
    service confirms it, exactly as it confirmed it. A change that is refused or not confirmed
    leaves the note as it was: with the level lowered at the service alone, the member sees the
    lower one, since the family service applies its own row again."""
    response = _send(op, fields)
    share = _data_of(response)
    kind, ref, level = fields.get("kind"), fields.get("ref"), fields.get("level")
    member = fields.get("member_id")
    if not (isinstance(share, dict) and type(share.get("id")) is int and share.get("kind") == kind
            and share.get("ref") == ref and share.get("level") == level
            and type(member) is int and share.get("member_id") == member):  # fmt: skip
        return response  # refused, switched off or not confirmed: nothing to note
    entry = {"kind": kind, "ref": ref, "level": level, "member": member,
             "until": share.get("expires_at")}  # fmt: skip

    def note(shares: dict) -> bool:
        shares[str(share["id"])] = entry
        _note_adds[0] += 1
        return True

    try:
        _note_change(note)
    except Exception:
        logger.exception("Family: a part switched on for a member could not be noted")
        return _error("failed", NOTE_WORDS["switch_unnoted"])
    return response


def _share_remove(op, fields):
    """A share removed: forgotten first (a failure leaves it shown nowhere), then sent; noted again
    only when the service answered that it still has the share."""
    key, kept = str(fields.get("id")), []

    def forget(shares: dict) -> bool:
        kept.append(shares.pop(key, None))
        return kept[0] is not None

    try:
        _note_change(forget)
    except Exception:
        logger.exception("Family: a shared list could not be forgotten")
        return _error("failed", NOTE_WORDS["unforgotten"])
    response = _send(op, fields)
    body = response.get_json(silent=True) or {}
    gone = _done(response) or body.get("code") in ("not_found", "not_confirmed")
    if kept[0] is not None and not gone:

        def again(shares: dict) -> bool:
            _note_adds[0] += 1
            return shares.setdefault(key, kept[0]) is kept[0]

        try:
            _note_change(again)
        except Exception:
            logger.exception("Family: a share still in place could not be noted again")
    return response


def _share_noted(row: dict, shares: dict) -> bool:
    """Whether the note holds the share ``row`` as the service has it: a list by its id, a switch
    by its kind, ref, member and level."""
    entry = shares.get(str(row.get("id")))
    if entry is None:
        return False
    if row.get("kind") == "watchlist":
        return str(entry.get("list")) == row.get("ref")
    return (entry.get("kind"), entry.get("ref"), entry.get("level"), entry.get("member")) == (
        row.get("kind"), row.get("ref"), row.get("level"), row.get("member_id"))  # fmt: skip


def _share_list(op, fields):
    """The shares read: note entries the service no longer has are forgotten (v0.12.0 review L7).
    The note lives in the owner vault, which a restore of family.db never rolls back, so after
    one it could still name shares of the lost timeline; a family process that was broken into
    could then ask for those lists. Nothing is forgotten when the answer is not the list itself
    (switched off, refused), or when a share was noted while the service answered."""
    adds = _note_adds[0]
    response = _send(op, fields)
    data = _data_of(response)
    if not isinstance(data, list):
        return response
    have = {str(row.get("id")) for row in data if isinstance(row, dict)}

    def tidy(shares: dict) -> bool:
        gone = [] if _note_adds[0] != adds else [k for k in shares if k not in have]
        for k in gone:
            del shares[k]
        return bool(gone)

    try:
        _note_change(tidy)
    except Exception:
        logger.exception("Family: the note of shared lists could not be tidied")
    # What the page shows as shared must be what the family is really given (6.).
    shares = _note()
    told = [{**row, "noted": _share_noted(row, shares)} if isinstance(row, dict) else row
            for row in data]  # fmt: skip
    return _answer({"status": "success", "data": told})


def _member_saved(op, fields):
    """A member made or changed: the privacy the owner sent is noted once the service confirms the
    member with those same choices, and the card says whether the note has them (5., 6.)."""
    response = _send(op, fields)
    card, sent = _data_of(response), fields.get("privacy")
    if not (isinstance(card, dict) and type(card.get("id")) is int):
        return response  # refused, switched off or not confirmed
    if isinstance(sent, dict) and card.get("privacy") == sent:

        def note(members: dict) -> bool:
            before = members.get(str(card["id"]))
            members[str(card["id"])] = dict(sent)
            return before != sent

        try:
            _privacy_change(note)
        except Exception:
            logger.exception("Family: a member's privacy could not be noted")
    return _answer({"status": "success",
                    "data": {**card, "privacy_noted": _privacy_noted(card, _privacy_note())}})  # fmt: skip


def _member_list(op, fields):
    """The members read: each card says whether the note of their privacy is what it shows, and
    the note forgets a member the service no longer has."""
    response = _send(op, fields)
    data = _data_of(response)
    if not isinstance(data, list):
        return response
    have = {str(card.get("id")) for card in data if isinstance(card, dict)}

    def tidy(members: dict) -> bool:
        gone = [k for k in members if k not in have]
        for k in gone:
            del members[k]
        return bool(gone)

    try:
        _privacy_change(tidy)
    except Exception:
        logger.exception("Family: the note of the members' privacy could not be tidied")
    noted = _privacy_note()
    told = [{**card, "privacy_noted": _privacy_noted(card, noted)} if isinstance(card, dict)
            else card for card in data]  # fmt: skip
    return _answer({"status": "success", "data": told})


def _member_remove(op, fields):
    """A member removed: their own shares and the note of their privacy are forgotten once the
    service confirms it."""
    response = _send(op, fields)
    if _done(response):
        member = fields.get("id")
        try:
            _privacy_change(lambda members: members.pop(str(member), None) is not None)
        except Exception:
            logger.exception("Family: a removed member's privacy could not be forgotten")

        def forget(shares: dict) -> bool:
            theirs = [k for k, entry in shares.items() if entry.get("member") == member]
            for k in theirs:
                del shares[k]
            return bool(theirs)

        try:
            _note_change(forget)
        except Exception:
            logger.exception("Family: a removed member's shared lists could not be forgotten")
    return response


#: The owner's ops that change what is shared, each with its step in the note.
_NOTED = {"share_set": _share_set, "share_remove": _share_remove, "member_remove": _member_remove,
          "share_list": _share_list, "member_create": _member_saved,
          "member_update": _member_saved, "member_list": _member_list}  # fmt: skip


@sudarshan_family_bp.record_once
def _csrf_in_the_view(state):
    """CSRF is checked in each owner view after the session and the owner; the internal routes are
    sealed. So the app's own check, which runs first, is let go for these views only."""
    csrf = state.app.extensions.get("csrf") or getattr(state.app, "csrf", None)
    if csrf is not None:
        for view in (*_VIEWS, internal_watchlists, *_PART_VIEWS.values()):
            csrf.exempt(view)
