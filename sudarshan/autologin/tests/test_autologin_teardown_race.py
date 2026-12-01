"""A stale cookie's 03:00 teardown and the morning auto-login never leave the new token unguarded.

v0.19.0 verifier V1. The teardown (``utils.session.revoke_user_tokens``, run by the first request
of a cookie from before today's rollover) checks for a login after the rollover, revokes the
stored token and clears every session row. Auto-login writes its row, then its token. Before the
fix the teardown did its three steps with no guard, so:

* the teardown first: auto-login's row and token landing between its revoke and its clear had
  the new row cleared after the token was stored, and the next stale cookie revoked the token;
* auto-login first: its row and token landing between the teardown's check and its revoke had
  the new token revoked.

Each competing auto-login is landed at the teardown's revoke write (``upsert_auth`` with
``revoke=True``), right before it or right after it, and once just after the teardown's first
check, in a thread and a context of its own as the worker's report request runs. It runs to its
end, or until it waits for the commit guard. Every value is invented; nothing leaves the process.
"""

from __future__ import annotations

import contextvars
import socket
import threading
import time
from datetime import timedelta

import pytest
from autologin_app import (
    OWNER,
    FakeSocketIO,
    WallClock,
    add_owner,
    make_app,
    reset_openalgo_db,
    stub_outside_world,
    use_app_state,
)
from autologin_fakes import FAKE_TOKEN, MONDAY_0835, OLD_TOKEN
from flask import session

import blueprints.sudarshan_autologin as bp_module
import extensions
from database import auth_db
from utils import session as session_utils

#: Long enough for either request to end many times over; reached only if one is held up.
LIMIT_S = 10
LOGIN_THREAD = "morning-login"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Every connection but a Unix socket refused, and no name looked up; checked first."""
    real_connect = socket.socket.connect

    def connect(sock, address):
        if sock.family != getattr(socket, "AF_UNIX", None):
            raise OSError("network refused in this test")
        return real_connect(sock, address)

    def getaddrinfo(*args, **kwargs):
        raise OSError("name lookup refused in this test")

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(OSError):
        socket.create_connection(("192.0.2.1", 443), timeout=1)


class _WatchedGuard:
    """The commit guard (a reentrant lock), noting which threads have to wait for it."""

    def __init__(self):
        self._lock = threading.RLock()
        self.waiting: set[str] = set()

    def acquire(self, blocking=True, timeout=-1):
        if self._lock.acquire(blocking=False):
            return True
        if not blocking:
            return False
        name = threading.current_thread().name
        self.waiting.add(name)
        try:
            return self._lock.acquire(timeout=timeout)
        finally:
            self.waiting.discard(name)

    def release(self):
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


def _stored() -> tuple[str, bool]:
    """(token, revoked) as the database holds them now."""
    auth_db.db_session.remove()
    row = auth_db.Auth.query.filter_by(name=OWNER).one()
    token = auth_db.decrypt_token(row.auth) if row.auth else ""
    revoked = bool(row.is_revoked)
    auth_db.db_session.remove()
    return token, revoked


def _rows() -> list[str]:
    auth_db.db_session.remove()
    ids = [r.session_id for r in auth_db.ActiveSession.query.filter_by(username=OWNER).all()]
    auth_db.db_session.remove()
    return ids


def _stale_cookie_teardown(app, session_id: str) -> None:
    """Yesterday's cookie on its first request today, as ``check_session_validity`` handles it."""
    with app.test_request_context("/sudarshan/system/status"):
        boundary = session_utils._todays_rollover_boundary()
        session["user"] = OWNER
        session["logged_in"] = True
        session["login_time"] = (boundary - timedelta(hours=14)).isoformat()
        session["session_id"] = session_id
        assert not session_utils.is_session_valid()
        session_utils.revoke_user_tokens()


class _MorningLogin:
    """Auto-login's store, in a thread and a context of its own, as the worker's report runs."""

    def __init__(self, app, guard: _WatchedGuard):
        self.app, self.guard, self.error = app, guard, None
        self.thread = threading.Thread(target=self._run, name=LOGIN_THREAD, daemon=True)

    def _run(self):
        def store():
            with self.app.test_request_context(
                "/sudarshan/autologin/internal/report", method="POST"
            ):
                bp_module._apply_token(OWNER, FAKE_TOKEN)

        try:
            contextvars.Context().run(store)
        except BaseException as exc:  # reported by the test, not lost in the thread
            self.error = exc

    def land(self):
        """Start it, and return once it has ended or waits for the commit guard."""
        self.thread.start()
        deadline = time.monotonic() + LIMIT_S
        while self.thread.is_alive() and LOGIN_THREAD not in self.guard.waiting:
            assert time.monotonic() < deadline, "auto-login neither ended nor waited for the guard"
            time.sleep(0.005)


@pytest.mark.parametrize(
    "lands",
    [
        "before_the_revoke",  # auto-login first: its row and token, then the teardown's revoke
        "after_the_revoke",  # the teardown first: its revoke, then auto-login, then its clear
        "after_the_first_check",  # auto-login ends before the teardown asks again under the guard
    ],
)
def test_the_new_token_keeps_its_row_whichever_lands_first(
    monkeypatch, vault, holidays_file, pepper, lands
):
    calls = stub_outside_world(monkeypatch)
    # The teardown's notices, recorded on the real object (modules register handlers on it).
    monkeypatch.setattr(extensions.socketio, "emit", FakeSocketIO(calls).emit)
    WallClock(monkeypatch, MONDAY_0835)
    reset_openalgo_db()
    add_owner()
    auth_db.upsert_auth(OWNER, OLD_TOKEN, "upstox")  # yesterday's login, not revoked yet
    auth_db.db_session.remove()
    use_app_state(monkeypatch, vault=vault, holidays_file=holidays_file, pepper=pepper)
    guard = _WatchedGuard()
    monkeypatch.setattr(auth_db, "_commit_lock", guard)
    app = make_app()
    login = _MorningLogin(app, guard)

    real_upsert = auth_db.upsert_auth
    real_fresher = session_utils._has_fresher_session

    def upsert_auth(*args, **kwargs):
        if not kwargs.get("revoke") or login.thread.ident is not None:
            return real_upsert(*args, **kwargs)
        if lands == "before_the_revoke":
            login.land()
            return real_upsert(*args, **kwargs)
        stored = real_upsert(*args, **kwargs)
        if lands == "after_the_revoke":
            login.land()
        return stored

    def has_fresher_session(*args, **kwargs):
        found = real_fresher(*args, **kwargs)
        if lands == "after_the_first_check" and login.thread.ident is None:
            login.land()
        return found

    monkeypatch.setattr(auth_db, "upsert_auth", upsert_auth)
    monkeypatch.setattr(session_utils, "_has_fresher_session", has_fresher_session)

    _stale_cookie_teardown(app, "p" * 64)  # the phone, on yesterday's sign-in
    login.thread.join(LIMIT_S)

    assert login.thread.ident is not None, "the competing auto-login never landed"
    assert not login.thread.is_alive(), "auto-login could not finish after the teardown"
    assert login.error is None, login.error
    new_row = vault.state().active_session_id
    assert _stored() == (FAKE_TOKEN, False), "the stale cookie's teardown revoked the new login"
    assert _rows() == [new_row], (
        "the stale cookie's teardown cleared the new login's row after its token was stored: "
        "the next stale cookie revokes the new token"
    )
    if lands == "after_the_first_check":
        # Spared under the guard: only the phone's own row went, and no device was signed out.
        assert not any(c[0] == "socketio.emit" and c[1][0] == "force_logout" for c in calls)

    # The laptop, also on yesterday's sign-in, opened later: the new login is on record.
    monkeypatch.setattr(auth_db, "upsert_auth", real_upsert)
    monkeypatch.setattr(session_utils, "_has_fresher_session", real_fresher)
    _stale_cookie_teardown(app, "l" * 64)
    assert _stored() == (FAKE_TOKEN, False), "the laptop's stale cookie revoked the new login"
    assert _rows() == [new_row]
