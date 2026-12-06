"""The browser login of an Upstox account with no active trading segment.

Upstox answers the token exchange of an account whose segments are off (an account inactive for 24
months, or a segment turned off with its kill switch) with HTTP 401, ``UDAPI100058``: "No segments
for these users are active." The callback used to send Select Broker the generic ``login_failed``,
and the page said "The broker login did not complete. Try again." Upstox's plugin now returns
``account_inactive`` for that answer and the callback passes it on; every other failure keeps the
generic code. No network: Upstox is an ``httpx.MockTransport``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from flask import Flask

import broker.upstox.api.auth_api as upstox_auth
from blueprints import brlogin

#: Upstox's answer to the login of an account whose segments are off (HTTP 401).
INACTIVE = {
    "status": "error",
    "errors": [
        {
            "errorCode": "UDAPI100058",
            "message": (
                "No segments for these users are active. Manual reactivation is recommended "
                "from Upstox app/web."
            ),
            "propertyPath": None,
            "invalidValue": None,
            "error_code": "UDAPI100058",
            "property_path": None,
            "invalid_value": None,
        }
    ],
}
#: Another refusal of the exchange: a login code that is not valid (any other code stays generic).
BAD_CODE = {
    "status": "error",
    "errors": [
        {"errorCode": "UDAPI100016", "message": "Invalid Auth code", "error_code": "UDAPI100016"}
    ],
}


@pytest.fixture
def upstox(monkeypatch):
    """Upstox's token exchange answering what the test sets, and the keys the plugin reads."""
    answer = {"status": 401, "body": INACTIVE}
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(answer["status"], json=answer["body"])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(upstox_auth, "get_httpx_client", lambda: client)
    monkeypatch.setenv("BROKER_API_KEY", "upstox-app-key")
    monkeypatch.setenv("BROKER_API_SECRET", "upstox-app-secret")  # pragma: allowlist secret
    monkeypatch.setenv("REDIRECT_URL", "http://127.0.0.1:5000/upstox/callback")
    try:
        yield SimpleNamespace(answer=answer, seen=seen)
    finally:
        client.close()


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, INACTIVE, "account_inactive"),
        (400, BAD_CODE, "Upstox API Error: Invalid Auth code"),
    ],
)
def test_the_plugin_tells_the_no_active_segment_refusal_apart(upstox, status, body, expected):
    upstox.answer.update(status=status, body=body)
    token, error = upstox_auth.authenticate_broker("code-from-upstox")
    assert token is None and error == expected
    assert len(upstox.seen) == 1


def _app(monkeypatch) -> Flask:
    """Select Broker's callback with a login started from this browser (the pending login and the
    keys staging are upstream's and tested there)."""
    monkeypatch.setattr(brlogin, "has_pending_login", lambda broker, state=None: True)
    monkeypatch.setattr(brlogin, "_begin_login_request", lambda broker: SimpleNamespace())
    monkeypatch.setattr(brlogin, "_end_login_request", lambda: False)
    app = Flask(__name__)
    app.secret_key = "test-secret"  # pragma: allowlist secret
    app.config["WTF_CSRF_ENABLED"] = False
    app.register_blueprint(brlogin.brlogin_bp)
    app.add_url_rule("/dashboard", "dashboard_bp.dashboard", lambda: "dashboard")
    app.broker_auth_functions = {"upstox_auth": upstox_auth.authenticate_broker}
    return app


def _signed_in(app: Flask):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user"] = "Account owner"
        sess["auth_at"] = datetime.now(UTC).isoformat()
    return client


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (401, INACTIVE, "account_inactive"),
        (400, BAD_CODE, "login_failed"),
        (500, {}, "login_failed"),
    ],
)
def test_select_broker_is_told_why_the_upstox_login_was_refused(
    monkeypatch, upstox, status, body, code
):
    upstox.answer.update(status=status, body=body)
    response = _signed_in(_app(monkeypatch)).get("/upstox/callback?code=code-from-upstox")
    assert response.status_code == 302
    assert response.headers["Location"] == f"/broker?error={code}&broker=upstox"


def test_our_own_pages_get_the_sentence(monkeypatch, upstox):
    """A request from the app's own pages (JSON) gets the sentence, never Upstox's words."""
    client = _signed_in(_app(monkeypatch))
    response = client.get("/upstox/callback?code=c", headers={"Accept": "application/json"})
    assert response.status_code == 401
    body = response.get_json()
    assert body["code"] == "account_inactive"
    assert body["message"] == brlogin.UPSTOX_INACTIVE_MESSAGE
    assert "UDAPI" not in body["message"] and "segments for these users" not in body["message"]
