"""The browser login of an Upstox account with no active trading segment.

Upstox answers the token exchange of an account whose segments are off (an account inactive for 24
months, or a segment turned off with its kill switch) with HTTP 401, ``UDAPI100058``: "No segments
for these users are active." The callback used to send Select Broker the generic ``login_failed``,
and the page said "The broker login did not complete. Try again." Upstox's plugin now returns
``account_inactive`` for that answer and the callback passes it on; every other refusal keeps the
generic code. No network: Upstox is an ``httpx.MockTransport``.

An Upstox that cannot be reached, or takes the request and never answers, is told apart too
(``broker_no_answer``, M2.20), and within the exchange's own limits: 5 s to connect and 15 s for the
answer, where the shared client allows 120 s, as long as the login slot lasts.
"""

from __future__ import annotations

import socket
import time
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


# ---- no answer (M2.20) -------------------------------------------------------------------------
def test_the_exchange_carries_its_own_limits(upstox):
    upstox.answer.update(status=200, body={"access_token": "fake-token"})
    assert upstox_auth.authenticate_broker("code-from-upstox") == ("fake-token", None)
    limits = upstox.seen[0].extensions["timeout"]
    assert limits["connect"] == 5.0 and limits["read"] == limits["write"] == 15.0


@pytest.mark.parametrize(
    "broken",
    [httpx.ReadTimeout("timed out"), httpx.ConnectTimeout("timed out"), httpx.ConnectError("refused")],
    ids=lambda error: type(error).__name__,
)
def test_select_broker_is_told_that_upstox_did_not_answer(monkeypatch, upstox, broken):
    def no_answer(request: httpx.Request) -> httpx.Response:
        raise broken

    client = httpx.Client(transport=httpx.MockTransport(no_answer))
    monkeypatch.setattr(upstox_auth, "get_httpx_client", lambda: client)
    browser = _signed_in(_app(monkeypatch))
    response = browser.get("/upstox/callback?code=code-from-upstox")
    assert response.status_code == 302
    assert response.headers["Location"] == "/broker?error=broker_no_answer&broker=upstox"
    # A request from the app's own pages gets the sentence, never the exception's words.
    asked = browser.get("/upstox/callback?code=c", headers={"Accept": "application/json"})
    assert asked.get_json()["message"] == brlogin.UPSTOX_NO_ANSWER_MESSAGE
    assert "timed out" not in asked.get_data(as_text=True)
    client.close()


def test_an_upstox_that_takes_the_request_and_never_answers_ends_within_the_limit(
    monkeypatch, upstox
):
    """A real socket that accepts and stays silent, behind the shared client's 120 s."""
    silent = socket.create_server(("127.0.0.1", 0))

    class ToTheSilentServer(httpx.HTTPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            port = silent.getsockname()[1]
            request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=port)
            return super().handle_request(request)

    client = httpx.Client(transport=ToTheSilentServer(), timeout=120.0)
    monkeypatch.setattr(upstox_auth, "get_httpx_client", lambda: client)
    monkeypatch.setattr(upstox_auth, "TOKEN_TIMEOUT", httpx.Timeout(0.5, connect=0.5))
    started = time.monotonic()
    try:
        assert upstox_auth.authenticate_broker("code-from-upstox") == (None, "broker_no_answer")
    finally:
        client.close()
        silent.close()
    assert time.monotonic() - started < 10
