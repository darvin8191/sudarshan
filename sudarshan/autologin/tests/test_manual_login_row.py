"""A login by hand on Select Broker is on record in the same commit as its token (M2.20).

The daily expiry's teardown (``utils.session.revoke_user_tokens``, which the first request of a
cookie from before today's 03:00 runs) spares the stored broker token only when a login from after
03:00 is on record. ``utils.auth_utils.handle_auth_success`` wrote that record after the token,
once the commit guard was released and the feed teardown (network and process work) had run: a
phone or a laptop still open on yesterday's sign-in, asking for anything in between, revoked the
Upstox login just made, and orders and prices stopped until the next login. Auto-login had the
same gap and closed it in v0.19.0 (``test_autologin_row_window.py``, ``test_autologin_teardown_
race.py``); the login by hand now writes its row under the guard, right after the token.

Each competing request is landed at the write, in a thread and a context of its own, and runs to
its end or until it waits for the commit guard. Every value is invented; nothing leaves the
process.
"""

from __future__ import annotations

import contextvars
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
)
from autologin_fakes import FAKE_TOKEN, MONDAY_0835, OLD_TOKEN
from flask import session

import extensions
from database import auth_db
from utils import auth_utils, broker_keys, broker_switch
from utils import session as session_utils

#: Long enough for either request to end many times over; reached only if one is held up.
LIMIT_S = 10
STALE = "stale-cookie-request"


class _WatchedGuard:
    """The commit guard (a reentrant lock), noting which threads have to wait for it."""

    def __init__(self):
        self._lock = threading.RLock()
        self.waiting: set[str] = set()

    def __enter__(self):
        if not self._lock.acquire(blocking=False):
            name = threading.current_thread().name
            self.waiting.add(name)
            try:
                assert self._lock.acquire(timeout=LIMIT_S), "the commit guard was never released"
            finally:
                self.waiting.discard(name)
        return self

    def __exit__(self, *exc):
        self._lock.release()


class _StaleCookie:
    """Another device on yesterday's sign-in: its first request today, as
    ``check_session_validity`` handles it (``is_session_valid()`` is False)."""

    def __init__(self, app, guard: _WatchedGuard):
        self.app, self.guard, self.error = app, guard, None
        self.thread = threading.Thread(target=self._run, name=STALE, daemon=True)

    def _run(self):
        def ask():
            with self.app.test_request_context("/sudarshan/system/status"):
                boundary = session_utils._todays_rollover_boundary()
                session["user"] = OWNER
                session["logged_in"] = True
                session["login_time"] = (boundary - timedelta(hours=14)).isoformat()
                session["session_id"] = "s" * 64
                assert not session_utils.is_session_valid()
                session_utils.revoke_user_tokens()

        try:
            contextvars.Context().run(ask)
        except BaseException as exc:  # reported by the test, not lost in the thread
            self.error = exc

    def land(self):
        """Start it once, and return when it has ended or waits for the commit guard."""
        if self.thread.ident is not None:
            return
        self.thread.start()
        deadline = time.monotonic() + LIMIT_S
        while self.thread.is_alive() and STALE not in self.guard.waiting:
            assert time.monotonic() < deadline, "the request neither ended nor waited for the guard"
            time.sleep(0.005)


@pytest.fixture
def world(monkeypatch):
    """The real login commit over a throwaway database, on Monday at 08:35, with yesterday's login
    still stored. Nothing reaches a broker, the ZeroMQ bus or the master contract."""
    calls = stub_outside_world(monkeypatch)
    monkeypatch.setattr(extensions.socketio, "emit", FakeSocketIO(calls).emit)
    monkeypatch.setattr(auth_utils, "should_download_master_contract", lambda broker: (False, "test"))
    monkeypatch.setattr(auth_utils, "try_start_cached_master_contract_load", lambda broker: True)
    WallClock(monkeypatch, MONDAY_0835)
    reset_openalgo_db()
    add_owner()
    auth_db.upsert_auth(OWNER, OLD_TOKEN, "upstox")  # yesterday's login, not revoked yet
    auth_db.db_session.remove()
    guard = _WatchedGuard()
    monkeypatch.setattr(auth_db, "_commit_lock", guard)
    calls.clear()
    return make_app(), guard, calls


def _login_by_hand(app, token: str = FAKE_TOKEN, ip: str = "192.0.2.10") -> tuple[int, str | None]:
    """The callback's last step after a good code exchange: (status, the cookie's session id)."""
    with app.test_request_context("/upstox/callback", headers={"Accept": "application/json"},
                                  environ_base={"REMOTE_ADDR": ip}):  # fmt: skip
        session["user"] = OWNER
        _answer, status = auth_utils.handle_auth_success(token, OWNER, "upstox")
        return status, session.get("session_id")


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


@pytest.mark.parametrize(
    "lands",
    [
        "before_the_token",  # the control: it revokes yesterday's token, the new one comes after
        "before_the_row",  # between the token and the login's record
        "at_the_feed_teardown",  # once the guard is released, while the old feed is torn down
    ],
)
def test_another_devices_stale_cookie_never_revokes_the_login_just_made(monkeypatch, world, lands):
    app, guard, _calls = world
    stale = _StaleCookie(app, guard)
    real_upsert, real_register = auth_db.upsert_auth, auth_db.register_session
    real_teardown = auth_db._tear_down_feed

    def upsert_auth(*args, **kwargs):
        if lands == "before_the_token":
            stale.land()
        return real_upsert(*args, **kwargs)

    def register_session(**kwargs):
        if lands == "before_the_row":
            stale.land()
        return real_register(**kwargs)

    def tear_down_feed(*args):
        if lands == "at_the_feed_teardown":
            stale.land()
        return real_teardown(*args)

    monkeypatch.setattr(auth_utils, "upsert_auth", upsert_auth)
    monkeypatch.setattr(auth_db, "register_session", register_session)
    monkeypatch.setattr(auth_db, "_tear_down_feed", tear_down_feed)

    status, session_id = _login_by_hand(app)
    assert stale.thread.ident is not None, "the other device's request never landed"
    stale.thread.join(LIMIT_S)

    assert not stale.thread.is_alive() and stale.error is None, stale.error
    assert status == 200
    assert _stored() == (FAKE_TOKEN, False), "the stale cookie revoked the login just made"
    assert _rows() == [session_id]


def test_a_login_that_ends_another_brokers_session_stays_on_record(monkeypatch, world):
    """A switch clears every session row inside the same commit; the new login's comes after."""
    app, _guard, _calls = world
    monkeypatch.setattr(broker_keys, "live_broker", lambda: "zerodha")
    monkeypatch.setattr(broker_switch, "refusal_for_login", lambda broker, username=None: None)
    assert auth_db.register_session(OWNER, "z" * 64, "laptop", "192.0.2.77", "zerodha")
    status, session_id = _login_by_hand(app)
    assert status == 200 and _rows() == [session_id]
    assert session_utils._has_fresher_session(OWNER)


def test_a_login_that_could_not_be_stored_leaves_no_record(monkeypatch, world):
    app, _guard, _calls = world
    monkeypatch.setattr(auth_utils, "upsert_auth", lambda *args, **kwargs: None)
    status, session_id = _login_by_hand(app)
    assert status == 500 and session_id is None
    assert _rows() == [] and _stored() == (OLD_TOKEN, False)


def test_a_second_device_with_the_same_token_leaves_the_feed_up(world):
    """Issue #1591: the same token stored again tears nothing down, and both are on record."""
    app, _guard, calls = world
    _status, first = _login_by_hand(app)
    assert any(name == "cleanup_pools" for name, *_ in calls)  # a new token: a real login
    calls.clear()
    _status, second = _login_by_hand(app, ip="192.0.2.20")
    assert not [name for name, *_ in calls if name in ("publish_invalidation", "cleanup_pools")]
    assert sorted(_rows()) == sorted([first, second])
