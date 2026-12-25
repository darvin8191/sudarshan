"""Ending the assistant's access at once (M17.9).

Revoking refresh tokens (upstream's ``revoke_all_tokens``) stops a client from getting a new
access token, but the one it holds stays good until it expires, up to 15 minutes later.
``end_all_access`` also records a moment, "valid after", in the risk store
(``risk_state.mcp_valid_after``), and ``blueprints/mcp_http.py`` checks every access token against
it through ``checked``: a token issued at or before that moment is refused at its next call, with
the answer that sends the client back to sign in.

One app: the Revoke button beside an app on the remote MCP admin page marks that app's row
(upstream's ``revoke_client``: ``oauth_clients.revoked_at``) and ends its refresh tokens. ``checked``
reads that row for the app the token names (``app_revoked``), so the pass the app still holds is
refused at its next call and no other app is touched. The row is read at each call, one indexed
read on the request's own session and never cached, so it is the same under eventlet and gthread.
A new registration under the same name is another app with another id: the old pass names the
old one and stays refused.

A consent code not yet exchanged is held to the same moment (``checked_code``, put around the
token route's read of the code in ``blueprints/mcp_oauth.py``).

Who calls ``end_all_access``: the kill switch (``sudarshan/guard/killswitch.py``), the "revoke
every token" button of the remote MCP admin page, and every ending of the owner's sessions (a
logout, a password change or reset: ``utils/session.end_every_session``), because the consent was
given by a session that has now ended. Turning the kill switch off brings nothing back: the owner
connects and consents again.

The moment is read through a one-second cache (a call a second at most reads the file) and its
writer drops the entry after its commit. A moment that cannot be read refuses every token. Tokens
carry their issue time in whole seconds, so a token issued in the same second as the moment is
refused too. No thread, no loop; the cache's lock is a real one (``utils.thread_safe_cache``).
"""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable

from utils.logging import get_logger
from utils.thread_safe_cache import LockedTTLCache

logger = get_logger(__name__)

CACHE_TTL_S = 1.0
_KEY = "mcp_valid_after"
_cache = LockedTTLCache(maxsize=1, ttl=CACHE_TTL_S)
#: Moves each time access is ended in this process, so an open stream can see it without a read.
_ended = 0
_ended_numbers = itertools.count(1)  # next() is one step, so two enders never share a number


def _store():
    from sudarshan.guard import store

    return store.STORE


def valid_after_ms() -> int | None:
    """The moment (milliseconds since 1970) before which no access token is good, or None when
    access was never ended. Cached for a second. Raises when the risk store cannot be read."""
    return _cache.get_or_load(_KEY, lambda: _store().mcp_valid_after())


def refuses(claims: dict) -> bool:
    """Whether an access token with these claims was issued before access was last ended.

    True too when the moment cannot be read, or when one is set and the token does not say when
    it was issued: a doubt refuses.
    """
    try:
        after = valid_after_ms()
    except Exception:
        logger.exception("The assistant's cutoff could not be read; its token is refused")
        return True
    if after is None:
        return False
    issued = claims.get("iat") if isinstance(claims, dict) else None
    if isinstance(issued, bool) or not isinstance(issued, int | float):
        return True
    return issued * 1000 <= after


def _revoked_at(client_id: str):
    """``(revoked_at,)`` of the app's row, or None when no row has that id."""
    from database.oauth_db import OAuthClient, db_session

    return (
        db_session.query(OAuthClient.revoked_at).filter(OAuthClient.client_id == client_id).first()
    )


def app_revoked(claims: dict) -> bool:
    """Whether the owner revoked the app this access token was given to.

    True too when the row cannot be read: a doubt refuses. A token that names no app, or one
    with no row (OpenAlgo's own device sign-in has none), was not revoked by anybody: the
    cutoff above is what ends those.
    """
    client_id = claims.get("client_id") if isinstance(claims, dict) else None
    if not isinstance(client_id, str) or not client_id:
        return False
    try:
        row = _revoked_at(client_id)
    except Exception:
        logger.exception("Whether the assistant's app was revoked could not be read; refused")
        return True
    return row is not None and row[0] is not None


def close_streams() -> None:
    """Close every open stream, as an ending does. Called when one app is revoked: an open
    stream does not know whose it is, so each closes, and an app that still has its access opens
    its stream again with the pass it holds. No moment is recorded and no pass is refused."""
    global _ended
    _ended = next(_ended_numbers)


def checked(verify: Callable[[str], dict], error: type[Exception]) -> Callable[[str], dict]:
    """``verify`` (upstream's access-token check) followed by the cutoff and the app's own
    revocation: a token from before the cutoff, or one given to an app the owner has revoked,
    raises ``error("invalid_token")``, as an expired one does."""

    def verify_then_cutoff(token_str: str) -> dict:
        claims = verify(token_str)
        if refuses(claims) or app_revoked(claims):
            raise error("invalid_token")
        return claims

    return verify_then_cutoff


def checked_code(consume: Callable[[str], object]) -> Callable[[str], object]:
    """``consume`` (upstream's one-time read of a consent code, ``utils.oauth_codes.consume``)
    followed by the cutoff: a code issued at or before the moment access was ended is answered
    as an unknown one. Without this a consent given in the minute before the kill switch, a
    logout or a password change could still be exchanged afterwards for a token with a later
    issue time. The code is spent either way. The moment is the risk store's, so the ending may
    have happened in another process than the one that holds the code."""

    def consume_then_cutoff(code: str):
        entry = consume(code)
        if entry is not None and refuses({"iat": getattr(entry, "issued_at", None)}):
            logger.info("A consent code from before the assistant's access was ended is refused")
            return None
        return entry

    return consume_then_cutoff


def ended_count() -> int:
    """How many times access was ended in this process. An open stream compares it with the
    count at its start and closes when it has moved; no file is read."""
    return _ended


def set_now(now: Callable[[], float] = time.time) -> int:
    """Record that every access token issued up to now is no longer good; returns the moment."""
    global _ended
    try:
        moment = _store().set_mcp_valid_after(int(now() * 1000))
    finally:
        _cache.invalidate(_KEY)  # after the commit, never before
    _ended = next(_ended_numbers)
    return moment


def end_all_access(reason: str, *, revoke: bool = True) -> dict:
    """End every AI connection now: the cutoff first (the record each call reads), then every
    refresh token. Each half is tried whatever the other did.

    Returns ``{"cutoff": bool, "revoked": int | None}``; ``revoked`` is None when the tokens could
    not be revoked, or ``revoke`` is False (the caller has just revoked them). Never raises.
    """
    done: dict = {"cutoff": False, "revoked": None}
    try:
        set_now()
        done["cutoff"] = True
    except Exception:
        logger.exception("The assistant's cutoff could not be recorded")
    if revoke:
        try:
            done["revoked"] = _revoke(reason)
        except Exception:
            logger.exception("The assistant's sign-ins could not be revoked")
    return done


def _revoke(reason: str) -> int:
    """Revoke every refresh token (upstream's own function). 0 where remote MCP was never
    switched on, so its tables were never made: there is nothing to revoke."""
    from sqlalchemy.exc import OperationalError

    from database import oauth_db

    try:
        return int(oauth_db.revoke_all_tokens(reason))
    except OperationalError as exc:
        if "no such table" in str(exc).lower():
            return 0
        raise
    finally:
        # Its own session, which no teardown of this caller's request may know: ended here on
        # every path, so a failed statement leaves nothing open.
        oauth_db.db_session.remove()
