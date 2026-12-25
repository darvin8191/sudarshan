"""D25: the Features page's API (blueprints/sudarshan_switches.py) with the real helper behind it.

The owner reads the switches and asks for one with the account password; everyone else, a request
without the page's token, a wrong password and anything that is not on the list is refused, and
nothing is left for root to read. What root then does is sudarshan/switches/tests.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect, generate_csrf

import blueprints.sudarshan_switches as bridge
from database import auth_db, user_db
from limiter import limiter
from sudarshan.switches import catalogue, words
from sudarshan.switches.root import helper
from sudarshan.tests.fdwatch import FdWatch
from sudarshan.tests.session_clock import login_stamp

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "sudarshan" / "switches" / "tests"))
from switches_server import MARKET, Server  # noqa: E402  (needs the line above)

OWNER, VIEWER = "owner", "family-viewer"
PASSWORD = "Fake-Pass-123!"  # pragma: allowlist secret
STATE = "/sudarshan/switches/api/state"
CHANGE = "/sudarshan/switches/api/change"
ASK = {"switch": "market_alerts", "to": "on", "password": PASSWORD}


def make_app(*, rate_limits: bool = False) -> Flask:
    app = Flask("sudarshan-switches-bridge-tests")
    app.secret_key = "test-only-secret-key-" + "1" * 32  # pragma: allowlist secret
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=True, WTF_CSRF_TIME_LIMIT=None,
                      RATELIMIT_ENABLED=rate_limits)  # fmt: skip
    app.csrf = CSRFProtect(app)
    limiter.init_app(app)
    if rate_limits:
        limiter.reset()
    app.register_blueprint(bridge.sudarshan_switches_bp)
    auth = Blueprint("auth", __name__)  # where a visitor without a session is sent
    auth.add_url_rule("/auth/login", "login", lambda: "sign in")
    app.register_blueprint(auth)

    @app.route("/csrf-token-for-tests")
    def csrf_token_for_tests():
        return {"csrf_token": generate_csrf()}

    @app.teardown_appcontext
    def remove_sessions(exception=None):
        user_db.db_session.remove()
        auth_db.db_session.remove()

    return app


@pytest.fixture(scope="module")
def accounts():
    """Made once for the file: hashing a password is slow on purpose."""
    user_db.Base.metadata.create_all(user_db.engine)
    auth_db.Base.metadata.create_all(auth_db.engine)
    user_db.User.query.delete()
    user_db.db_session.commit()
    user_db.db_session.remove()
    user_db.add_user(OWNER, "owner@example.invalid", PASSWORD, is_admin=True)
    user_db.add_user(VIEWER, "viewer@example.invalid", PASSWORD, is_admin=False)
    user_db.db_session.remove()


@pytest.fixture
def box(accounts, tmp_path, monkeypatch):
    """A server with root's part installed, and the two accounts."""
    auth_db.clear_login_attempts()
    box = Server(tmp_path)
    box.install()
    monkeypatch.setattr(bridge, "server", box.seen)
    return box


@pytest.fixture
def client(box):
    return signed_in(make_app())


def signed_in(app: Flask, who: str = OWNER):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user"] = who
        session["logged_in"] = True
        session["login_time"] = login_stamp()
    client.token = {"X-CSRFToken": client.get("/csrf-token-for-tests").get_json()["csrf_token"]}
    return client


def notes(box: Server) -> list[str]:
    return [path.name for path in box.asks.iterdir()]


def post(client, **over):
    return client.post(CHANGE, json={**ASK, **over}, headers=client.token)


# ---- the owner --------------------------------------------------------------------------------------


def test_the_owner_turns_a_feature_on_and_reads_what_came_of_it(box, client):
    answer = client.get(STATE)
    assert answer.status_code == 200 and answer.headers["Cache-Control"] == "no-store"
    data = answer.get_json()["data"]
    assert data["ready"] is True and data["change"] is None
    asked = post(client)
    assert asked.status_code == 202
    ident = asked.get_json()["data"]["id"]
    assert client.get(STATE).get_json()["data"]["change"]["id"] == ident
    box.host.run()  # systemd starts root's part
    data = client.get(STATE).get_json()["data"]
    assert data["change"] is None
    assert (data["last"][0]["id"], data["last"][0]["text"]) == (ident, "Market alerts: now on.")
    assert "SUDARSHAN_MARKET_ALERTS='on'" in box.text("alerts") and box.log == ["alerts"]


def test_a_server_without_roots_part_names_the_readme_and_takes_no_request(box, client):
    (box.root / "units/sudarshan-switches.path").unlink()
    answer = client.get(STATE)
    data = answer.get_json()["data"]
    assert (data["ready"], data["installed"]) == (False, False)
    assert data["guide"]["url"] == (
        "https://github.com/example/sudarshan/blob/v0.27.0/sudarshan/switches/README.md"
        "#installing-it-once"
    )
    refused = post(client)
    assert refused.status_code == 409 and notes(box) == []
    assert refused.get_json()["message"] == (
        "This server cannot change settings from the phone yet. Nothing was changed."
    )


def test_no_answer_holds_a_command_for_the_server(box, client):
    """The review, 6: whoever took the app over could write his own where the owner is used to one."""
    for moment in ("ready", "stopped", "not installed"):
        box.watching = moment == "ready"
        if moment == "not installed":
            (box.root / "units/sudarshan-switches.path").unlink()
        for answer in (client.get(STATE), post(client)):
            assert not re.search(rb"sudo|systemctl|curl |bash|/etc/", answer.data), moment
        box.host.run()


def test_a_watcher_that_has_stopped_is_said_and_no_request_is_left(box, client):
    box.watching = False
    data = client.get(STATE).get_json()["data"]
    assert (data["ready"], data["installed"]) == (False, True)
    refused = post(client)
    assert refused.status_code == 409 and notes(box) == []
    assert refused.get_json()["message"] == (
        "This server takes no changes from the phone now: the part of it that makes them has stopped. "
        "Have the server looked at. Nothing was changed."
    )


def test_what_cannot_be_done_now_is_refused_with_the_reason(box, client):
    refused = post(client, to="off")
    assert refused.status_code == 409
    assert refused.get_json()["message"] == "Market alerts: already off. Nothing was changed."
    (box.app / ".env").write_text("SUDARSHAN_PORTFOLIO='off'\n")
    said = post(client, switch="tax").get_json()["message"]
    assert said.startswith("Turn on Portfolio first") and said.endswith("Nothing was changed.")
    box.now = MARKET
    assert "after 15:45" in post(client).get_json()["message"]
    assert notes(box) == []


def test_one_change_at_a_time(box, client):
    assert post(client).status_code == 202
    second = post(client, switch="screener")
    assert second.status_code == 409 and second.get_json()["message"] == bridge.WAITING
    box.host.run()
    assert post(client, switch="screener").status_code == 202


# ---- everyone else ----------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["nobody", VIEWER])
def test_everyone_but_the_owner_is_refused_both_routes(box, who):
    app = make_app()
    client = signed_in(app, who) if who != "nobody" else app.test_client()
    if who == "nobody":
        client.token = {"X-CSRFToken": client.get("/csrf-token-for-tests").get_json()["csrf_token"]}
    read = client.get(STATE)
    assert read.status_code in (302, 401, 403) and b"switches" not in read.data
    assert post(client).status_code in (302, 401, 403)
    assert notes(box) == []


def test_the_page_token_is_needed(box, client):
    assert client.post(CHANGE, json=ASK).status_code == 400 and notes(box) == []
    assert client.get(CHANGE).status_code == 405


@pytest.mark.parametrize("password", ["fake-pass-123!", PASSWORD + " ", "", None, 7, ["a"], "x" * 5000])  # fmt: skip
def test_a_wrong_password_changes_nothing_and_is_never_a_401(box, client, password):
    """A 401 would send the page to the login screen (frontend/src/api/client.ts)."""
    refused = post(client, password=password)
    assert refused.status_code == 403 and notes(box) == []
    assert refused.get_json()["message"] == bridge.WRONG_PASSWORD


def test_a_wrong_password_is_in_login_activity_and_never_the_password(box, client, caplog):
    with caplog.at_level("DEBUG"):
        post(client, password="Guess-Number-1!")
        post(client)
    (attempt,) = auth_db.get_login_attempts()
    assert (attempt["username"], attempt["status"], attempt["login_type"]) == (
        OWNER, "failed", "features",
    )  # fmt: skip
    assert "Guess-Number" not in caplog.text and PASSWORD not in caplog.text
    assert "Guess-Number" not in json.dumps(auth_db.get_login_attempts())
    assert PASSWORD not in (box.asks / helper.REQUEST_NAME).read_text()


def test_the_password_is_asked_for_each_time(box, client):
    assert post(client).status_code == 202
    box.host.run()
    again = client.post(CHANGE, json={"switch": "screener", "to": "on"}, headers=client.token)
    assert again.status_code == 400 and notes(box) == []


@pytest.mark.parametrize(
    "body",
    [
        None, [], "on", {}, {"switch": "market_alerts", "to": "on"},
        {**ASK, "file": "/etc/passwd"}, {**ASK, "switch": "risk_guard"}, {**ASK, "switch": "x"},
        {**ASK, "switch": ["market_alerts"]}, {**ASK, "switch": None}, {**ASK, "to": "sandbox"},
        {**ASK, "to": True}, {**ASK, "to": ["on"]}, {**ASK, "switch": "market_alerts\nx"},
        {**ASK, "switch": "../../etc/passwd"},
    ],
)  # fmt: skip
def test_anything_but_a_switch_of_the_list_is_refused(box, client, body):
    refused = client.post(CHANGE, json=body, headers=client.token)
    assert refused.status_code == 400 and notes(box) == []
    assert refused.get_json()["message"].endswith("Nothing was changed.")
    assert auth_db.get_login_attempts() == [], "and the password is not even looked at"


@pytest.mark.parametrize("name", sorted(catalogue.FIXED))
def test_nothing_of_what_stays_on_the_server_can_be_asked_for(box, client, name):
    entry = catalogue.FIXED[name]
    for switch in (name, entry.key, entry.title):
        assert post(client, switch=switch).status_code == 400
    assert notes(box) == []


def test_tries_are_few_and_the_limit_is_said_in_words(box):
    client = signed_in(make_app(rate_limits=True))
    codes = [post(client, password="Wrong-Pass-1!").status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]
    assert post(client).get_json()["message"] == bridge.TOO_MANY, "the right one waits as well"
    assert notes(box) == []
    limiter.reset()
    hour = type("Over", (), {"description": "20 per 1 hour"})()
    with make_app().test_request_context():
        assert bridge._rate_limited(hour)[0].get_json()["message"] == bridge.TOO_MANY_HOUR


def test_the_hourly_limit_is_named_by_the_library_as_the_page_expects(box):
    from flask_limiter.util import get_remote_address  # noqa: F401  (the library is there)
    from limits import parse_many

    assert ["hour" in str(limit) for limit in parse_many(bridge.CHANGE_LIMIT)] == [False, True]


def test_the_start_limit_is_above_what_the_page_may_ask():
    """At the unit's start limit systemd stops the watcher until somebody resets it on the server,
    so an owner who only uses the page must never reach it."""
    unit = (REPO / "sudarshan/switches/root/sudarshan-switches.service").read_text()
    burst, every = (
        int(re.search(rf"^{key}=(\d+)$", unit, re.M)[1])
        for key in ("StartLimitBurst", "StartLimitIntervalSec")
    )
    asks = [
        int(n) * {"minute": every // 60, "hour": 1}[unit]
        for n, unit in re.findall(r"(\d+) per (minute|hour)", bridge.CHANGE_LIMIT)
    ]
    by_itself = every // int(re.search(r"^RestartSec=(\d+)$", unit, re.M)[1])
    assert len(asks) == 2 and by_itself + min(asks) < burst


def test_a_disk_that_is_full_is_said(box, client, monkeypatch):
    def full(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(bridge.ask, "leave", full)
    refused = post(client)
    assert refused.status_code == 500 and refused.get_json()["message"] == bridge.NOT_WRITTEN


# ---- what it is made of -------------------------------------------------------------------------------


def test_the_write_route_list_is_the_blueprints_own():
    app = make_app()
    writes = {
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        if rule.endpoint.startswith("sudarshan_switches.")
        for method in rule.methods - {"GET", "HEAD", "OPTIONS"}
    }
    assert writes == set(bridge.WRITE_ROUTES)


def test_the_real_page_asks_systemd_by_the_way_that_holds_nobody_up():
    from sudarshan.switches import watcher

    assert bridge.server.__globals__["state"].Seen(app=bridge.APP).watched is watcher.runs


def test_the_state_opens_no_connection_starts_nothing_and_leaves_no_descriptor(
    box, client, monkeypatch
):
    import socket
    import subprocess

    def refuse(*args, **kwargs):
        raise AssertionError("the state did more than read files")

    client.get(STATE)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    watch = FdWatch()
    for _ in range(50):
        assert client.get(STATE).status_code == 200
    watch.assert_clean()


def test_every_sentence_of_the_routes_is_plain():
    for text in (bridge.OWNER_ONLY, bridge.TOO_MANY, bridge.TOO_MANY_HOUR, bridge.WRONG_PASSWORD,
                 bridge.WAITING, bridge.NOT_WRITTEN, words.NOTHING):  # fmt: skip
        assert text.endswith(".") and text.isascii() and "  " not in text
