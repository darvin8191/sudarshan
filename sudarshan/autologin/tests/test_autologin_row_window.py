"""A stale cookie's 03:00 teardown never revokes the Upstox login auto-login has just stored.

v0.19.0 server review L1. The teardown (``utils.session.revoke_user_tokens``, which the first
request of a cookie from before today's rollover runs) spares the stored token only when an
active-session row from after the rollover is on record (``_has_fresher_session``), and it reads
the rows without the commit guard. So auto-login puts its row on record before it stores the
token: at no moment is the new token stored without it.

The competing request is landed at the row write (a race test lands the competing writer at the
write), in a thread and a request of its own, as the phone's request would run, and runs to its
end before the row is written (the window) or after it (the control). Every value is invented;
nothing leaves the process.
"""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest
from autologin_app import (
    OWNER,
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
from database import auth_db
from utils import session as session_utils

STALE_SID = "s" * 64
#: Long enough for the teardown to end many times over; reached only if it is held up.
TEARDOWN_LIMIT_S = 10


def _stored() -> tuple[str, bool]:
    """(token, revoked) as the database holds them now."""
    auth_db.db_session.remove()
    row = auth_db.Auth.query.filter_by(name=OWNER).one()
    token = auth_db.decrypt_token(row.auth) if row.auth else ""
    revoked = bool(row.is_revoked)
    auth_db.db_session.remove()
    return token, revoked


def _stale_cookie_request(app, seen: dict) -> threading.Thread:
    """Yesterday's cookie on its first request today, as ``check_session_validity`` handles it:
    ``is_session_valid()`` is False, so ``revoke_user_tokens()`` runs. Records what the database
    held when the teardown ended."""

    def run():
        try:
            with app.test_request_context("/sudarshan/system/status"):
                boundary = session_utils._todays_rollover_boundary()
                session["user"] = OWNER
                session["logged_in"] = True
                session["login_time"] = (boundary - timedelta(hours=14)).isoformat()
                session["session_id"] = STALE_SID
                assert not session_utils.is_session_valid()
                session_utils.revoke_user_tokens()
            seen["after"] = _stored()
        except BaseException as exc:  # reported by the test, not lost in the thread
            seen["error"] = exc

    request = threading.Thread(target=run, name="stale-cookie-request", daemon=True)
    request.start()
    request.join(TEARDOWN_LIMIT_S)
    return request


@pytest.mark.parametrize("lands", ["before_row", "after_row"])
def test_a_stale_teardown_at_the_row_write_spares_the_new_token(
    monkeypatch, vault, holidays_file, pepper, lands
):
    stub_outside_world(monkeypatch)
    WallClock(monkeypatch, MONDAY_0835)
    reset_openalgo_db()
    add_owner()
    auth_db.upsert_auth(OWNER, OLD_TOKEN, "upstox")  # yesterday's login, not revoked yet
    auth_db.db_session.remove()
    use_app_state(monkeypatch, vault=vault, holidays_file=holidays_file, pepper=pepper)
    app = make_app()
    real_register = bp_module.register_session
    seen: dict = {}
    requests: list[threading.Thread] = []

    def register_session(**kwargs):
        if lands == "before_row":
            requests.append(_stale_cookie_request(app, seen))
            return real_register(**kwargs)
        written = real_register(**kwargs)
        requests.append(_stale_cookie_request(app, seen))
        return written

    monkeypatch.setattr(bp_module, "register_session", register_session)
    with app.test_request_context("/sudarshan/autologin/internal/report", method="POST"):
        bp_module._apply_token(OWNER, FAKE_TOKEN)
    for request in requests:
        request.join(TEARDOWN_LIMIT_S)

    assert len(requests) == 1
    assert "error" not in seen, seen.get("error")
    assert "after" in seen, (
        "The stale cookie's teardown could not finish while auto-login wrote its session row: "
        "the row is written under a lock the teardown waits for, so a teardown that read the "
        "rows before the row was written revokes the new token once the lock is released."
    )
    if lands == "before_row":
        # The window: the teardown found no login after 03:00 and revoked what was stored then,
        # yesterday's token. The new one is stored after it, with its row before it.
        assert seen["after"] == ("", True)
    else:
        # The control: the row was on record, so the teardown spared whatever token was stored.
        token, revoked = seen["after"]
        assert token in (OLD_TOKEN, FAKE_TOKEN) and not revoked

    assert _stored() == (FAKE_TOKEN, False), "the stale cookie's teardown revoked the new login"
    rows = auth_db.ActiveSession.query.filter_by(username=OWNER).all()
    assert [r.session_id for r in rows] == [vault.state().active_session_id]
    assert rows[0].device_info == bp_module.AUTOLOGIN_DEVICE
    auth_db.db_session.remove()
