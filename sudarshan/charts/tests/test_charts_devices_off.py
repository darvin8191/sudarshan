"""OpenAlgo's chart sync keeps nothing while no device can sign in to read it (M4.18, v0.26.0).

OpenAlgo 2.0.4 saves the chart's setup and every drawing for its phone and TV apps. Device sign-in
ships off, so that copy would be made for nobody. The page asks first (the web half is
``frontend/src/sudarshan/charts/deviceSync.ts``); the server refuses too, for a page that was open
when device sign-in was turned off.
"""

from __future__ import annotations

from datetime import datetime

import pytest
import pytz
from flask import Flask

OWNER = "owner"
SAVE = {"data": b"{}", "headers": {"Content-Type": "application/json"}}


@pytest.fixture
def chart_page(monkeypatch):
    """A signed-in browser on an app with the chart sync routes, their store recorded."""
    import blueprints.chart_sync as routes
    import utils.session as session_utils
    from database import auth_db
    from limiter import limiter
    from services import chart_sync_service

    monkeypatch.setattr(session_utils, "is_session_expiry_disabled", lambda: True)
    monkeypatch.setattr(auth_db, "get_sessions_revoked_at", lambda username: None)
    monkeypatch.setattr(auth_db, "get_pre_broker_revoked_at", lambda username: None)
    monkeypatch.setattr(
        chart_sync_service,
        "summary",
        lambda username: {"store_id": None, "revision": 0, "devices_reading": False},
    )
    stored: list[str] = []
    monkeypatch.setattr(chart_sync_service, "save", lambda user, *a, **k: stored.append(user))
    monkeypatch.setattr(routes, "account_credentials", lambda user: stored.append("read the keys"))

    app = Flask("chart-sync-off")
    app.secret_key = "test-only"  # pragma: allowlist secret
    app.config.update(WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    limiter.init_app(app)
    app.register_blueprint(routes.chart_sync_bp)
    client = app.test_client()
    now = datetime.now(pytz.timezone("Asia/Kolkata")).isoformat()
    with client.session_transaction() as cookie:
        cookie.update(user=OWNER, logged_in=True, login_time=now, auth_at=now)
    return client, stored


def _switch(monkeypatch, on: bool) -> None:
    monkeypatch.setattr("blueprints.chart_sync.device_auth_enabled", lambda: on)


def test_a_save_is_refused_and_nothing_is_kept(chart_page, monkeypatch):
    client, stored = chart_page
    _switch(monkeypatch, False)
    answer = client.put("/chart-sync/api/state", **SAVE)
    body = answer.get_json()
    assert (answer.status_code, body["reason"]) == (503, "devices_off")
    assert body["message"].startswith("Device sign-in is off")
    assert stored == []  # not the setup, and not the owner's keys it is checked against


def test_the_page_is_told_before_it_sends(chart_page, monkeypatch):
    client, _stored = chart_page
    for on in (False, True):
        _switch(monkeypatch, on)
        answer = client.get("/chart-sync/api/summary").get_json()
        assert answer["data"]["device_sign_in"] is on


def test_it_follows_the_admins_own_switch():
    """The one the Admin page saves: off on this install until the owner turns it on."""
    import blueprints.chart_sync as routes
    from utils import device_auth
    from utils.device_auth import settings

    assert routes.device_auth_enabled is device_auth.device_auth_enabled
    assert (settings.DEFAULTS.enabled, settings.DEFAULTS.write_enabled) == (False, False)
