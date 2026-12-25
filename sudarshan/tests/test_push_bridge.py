"""The Phone notifications page's bridge in OpenAlgo (D13): every route of the contract, who may
call it (the owner only: a family member is refused on every route, reading included), the seal, and
the words for every way the service can answer or fail. The service here is the stand-in in
push_bridge_app.py; its own API is tested in sudarshan/push/owner/tests, and the two together in
test_push_page_answers.py."""

from __future__ import annotations

import ast
import os
import socket
import time
from pathlib import Path

import httpx
import pytest
from push_bridge_app import (
    VIEWER,
    FakePush,
    csrf_headers,
    login_session,
    make_app,
    reset_users,
)

import blueprints.sudarshan_push as bp_module
from sudarshan.push.owner import contract
from sudarshan.tests.fdwatch import FdWatch
from sudarshan.vault import PUSH_INBOX_INFO, fernet_for
from utils.thread_safe_cache import LockedTTLCache

REPO = Path(__file__).resolve().parents[2]
JSON = {"Accept": "application/json"}
PREFIX = contract.API_PREFIX
WORDS = contract.WORDS
SPECS = {spec.name: spec for spec in contract.OPS}


@pytest.fixture(scope="module", autouse=True)
def _users():
    reset_users()


@pytest.fixture
def push(monkeypatch):
    with FakePush() as running:
        monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", running.url)
        yield running


@pytest.fixture
def http(monkeypatch):
    client = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: client)
    monkeypatch.setattr(bp_module, "_warned", LockedTTLCache(maxsize=8, ttl=600))
    yield client
    client.close()


@pytest.fixture
def bridge(http):
    return make_app().test_client()


def send(client, name, args=None, headers=None):
    spec = SPECS[name]
    body = {} if spec.method == "GET" else {"json": {"mark": "0" * 16} if args is None else args}
    return client.open(PREFIX + spec.route, method=spec.method,
                       headers={**JSON, **(headers or {})}, **body)  # fmt: skip


def as_owner(client) -> dict:
    login_session(client)
    return csrf_headers(client)


def error_of(response) -> dict:
    body = response.get_json()
    assert body["status"] == "error", body
    return body["error"]


def test_every_op_of_the_contract_has_its_route_and_the_inbox_has_none():
    rules = {
        (rule.endpoint.rpartition(".")[2], rule.rule,
         tuple(sorted(rule.methods - {"HEAD", "OPTIONS"})))
        for rule in make_app().url_map.iter_rules()
        if rule.endpoint.startswith("sudarshan_push.")
    }  # fmt: skip
    assert rules == {(s.name, PREFIX + s.route, (s.method,)) for s in contract.OPS}
    assert contract.PUT not in {name for name, _, _ in rules}, "a browser never writes a message"


def test_app_registers_the_blueprint_with_two_marked_lines():
    text = (REPO / "app.py").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "sudarshan_push" in line]
    assert len(lines) == 2 and all("SUDARSHAN" in line for line in lines)


def test_openalgo_talks_to_this_server_only_and_never_to_a_push_service(monkeypatch):
    """Point 6 of D13: the app writes to the service's port and nothing else. The bridge names no
    push service, imports no sender, and a setting that points off this server is not followed."""
    source = (REPO / "blueprints/sudarshan_push.py").read_text(encoding="utf-8")
    named = {
        alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ImportFrom | ast.Import)
        for alias in node.names
    }
    assert not named & {"PushSender", "make_http", "webpush", "Vapid", "Subscription"}
    assert "googleapis" not in source and "https://" not in source
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", "http://example.invalid:5589")
    assert bp_module._service_url() == "http://127.0.0.1:5589"
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", "https://127.0.0.1:5589")
    assert bp_module._service_url() == "http://127.0.0.1:5589"
    monkeypatch.delenv("SUDARSHAN_PUSH_API_URL")
    monkeypatch.setenv("SUDARSHAN_PUSH_HTTP_PORT", "6589")
    assert bp_module._service_url() == "http://127.0.0.1:6589"


@pytest.mark.parametrize("name", list(SPECS))
def test_no_session_is_401_and_a_family_member_is_403_on_every_route(bridge, push, name):
    response = send(bridge, name, headers=csrf_headers(bridge))  # an anonymous page has a token
    assert response.status_code == 401 and error_of(response) == {
        "code": "unauthorized", "message": WORDS["unauthorized"]}  # fmt: skip
    login_session(bridge, VIEWER)  # a session that is not the owner's
    response = send(bridge, name, headers=csrf_headers(bridge))
    assert response.status_code == 403 and error_of(response) == {
        "code": "forbidden", "message": WORDS["forbidden"]}  # fmt: skip
    assert push.calls == [], "nothing reached the service"


def test_the_owner_reads_and_writes_with_his_body_as_it_is(bridge, push):
    headers = as_owner(bridge)
    got = send(bridge, "state").get_json()
    assert got == {"status": "success", "enabled": True, "data": {"op": "state", "args": {}}}
    body = {"version": 1, "kinds": {"orders": True}}
    assert send(bridge, "settings_set", body, headers).status_code == 200
    assert push.calls == [("state", {}), ("settings_set", body)]


@pytest.mark.parametrize("name", [name for name, spec in SPECS.items() if spec.method != "GET"])
def test_every_write_needs_csrf(bridge, push, name):
    login_session(bridge)
    assert send(bridge, name).status_code == 400 and push.calls == []


def test_a_body_that_is_not_an_object_or_too_large_goes_nowhere(bridge, push):
    headers = as_owner(bridge)
    path = PREFIX + SPECS["device_put"].route
    odd = bridge.post(
        path, data="[1]", headers={**JSON, **headers}, content_type="application/json"
    )
    assert odd.status_code == 400 and error_of(odd)["message"] == WORDS["bad_request"]
    large = bridge.post(path, json={"endpoint": "x" * 20_000}, headers={**JSON, **headers})
    assert large.status_code == 400 and error_of(large)["message"] == WORDS["too_big"]
    assert push.calls == []


def test_switched_off_is_a_success_that_says_so(bridge, push):
    as_owner(bridge)
    push.answers["state"] = (
        200, {"status": "success", "data": {"enabled": False, "message": WORDS["key_failed"]}})  # fmt: skip
    got = send(bridge, "state")
    assert got.status_code == 200 and got.get_json() == {
        "status": "success", "enabled": False, "data": None, "message": WORDS["key_failed"]}  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "status", "code", "message"),
    [
        ((409, {"status": "error", "code": "version_conflict",
                "message": WORDS["version_conflict"]}), 409, "version_conflict",
         WORDS["version_conflict"]),
        ((400, {"status": "error", "code": "bad_request", "message": WORDS["too_many"]}), 400,
         "bad_request", WORDS["too_many"]),
        ((404, {"status": "error", "code": "not_found", "message": "not found"}), 501, "not_ready",
         WORDS["not_ready"]),
        ((403, {"status": "error", "code": "forbidden", "message": WORDS["sealed"]}), 503,
         "unavailable", WORDS["sealed"]),
        ((503, {"status": "error", "code": "busy", "message": WORDS["busy"]}), 503, "unavailable",
         WORDS["busy"]),
        ((500, {"status": "error", "code": "failed", "message": "Traceback <b>"}), 503,
         "unavailable", WORDS["failed"]),
        ((401, {"status": "error", "code": "unauthorized", "message": "x"}), 503, "unavailable",
         WORDS["failed"]),
    ],
)  # fmt: skip
def test_every_answer_of_the_service_in_the_pages_words(bridge, push, answer, status, code,
                                                        message):  # fmt: skip
    headers = as_owner(bridge)
    push.answers["settings_set"] = answer
    got = send(bridge, "settings_set", {"version": 1}, headers)
    assert got.status_code == status and error_of(got) == {"code": code, "message": message}


def test_nobody_or_another_program_on_the_port_gets_nothing(bridge, push, monkeypatch):
    as_owner(bridge)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", f"http://127.0.0.1:{port}")
    got = send(bridge, "state")
    assert got.status_code == 503 and error_of(got)["message"] == WORDS["not_answering"]
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", push.url)
    monkeypatch.setattr(bp_module.loopback, "holder", lambda url: bp_module.loopback.OTHER)
    monkeypatch.setattr(bp_module.loopback, "refusal", lambda url: "held by another program")
    assert error_of(send(bridge, "state"))["message"] == WORDS["held"]
    assert push.calls == []


def test_an_unusable_answer_asks_health_which_may_say_off(bridge, push):
    headers = as_owner(bridge)
    push.answers.update(state="garbage", settings_set="garbage")
    push.health = (200, {"service": contract.SERVICE, "push": "off"})
    assert send(bridge, "state").get_json() == {
        "status": "success", "enabled": False, "data": None, "message": WORDS["off"]}  # fmt: skip
    push.health = (200, {"service": "another", "push": "off"})  # not this service's answer
    assert error_of(send(bridge, "state"))["code"] == "unavailable"
    push.health = (200, {"service": contract.SERVICE, "push": "on"})
    write = send(bridge, "settings_set", {"version": 1}, headers)
    assert write.status_code == 504 and error_of(write)["message"] == WORDS["not_confirmed"]


def test_a_write_left_unanswered_is_not_confirmed_and_a_test_is_given_longer(
    bridge, push, monkeypatch
):
    headers = as_owner(bridge)
    monkeypatch.setitem(contract.TIMEOUTS_S, "write", 0.2)
    monkeypatch.setitem(contract.TIMEOUTS_S, "test", 5.0)
    push.delay_s = 0.6
    got = send(bridge, "settings_set", {"version": 1}, headers)
    assert got.status_code == 504 and error_of(got)["code"] == "not_confirmed"
    assert send(bridge, "test", {"mark": "0" * 16}, headers).status_code == 200
    # longer than the library's own wait for a push service, so its answer is not cut off
    from sudarshan.push import webpush

    waits = [v for k, v in vars(webpush).items() if k.isupper() and "TIMEOUT" in k
             and isinstance(v, int | float)]  # fmt: skip
    assert all(wait < 23.0 for wait in waits)


def test_the_seal_is_the_pages_purpose_and_never_the_inboxs(bridge, push, monkeypatch):
    as_owner(bridge)
    assert send(bridge, "state").status_code == 200
    other = fernet_for(os.environ["API_KEY_PEPPER"], PUSH_INBOX_INFO)
    monkeypatch.setattr(bp_module, "_fernet", lambda: other)
    got = send(bridge, "state")
    assert error_of(got)["message"] == WORDS["sealed"] and push.refused == ["seal"]


def test_writes_are_limited_to_30_a_minute(http, push):
    client = make_app(rate_limits=True).test_client()
    headers = as_owner(client)
    got = [send(client, "device_remove", None, headers) for _ in range(31)]
    assert [answer.status_code for answer in got] == [200] * 30 + [429]
    assert error_of(got[-1])["message"] == WORDS["rate_limited"]


def test_forwards_leave_no_descriptor_behind(bridge, push, monkeypatch):
    """Reads, writes and a read that times out, over and over: every socket closes (the fd-audit's
    measure: a flat count after many runs)."""
    headers = as_owner(bridge)
    send(bridge, "state")  # warm-up
    watch = FdWatch()
    for n in range(40):
        assert send(bridge, "state").status_code == 200
        assert send(bridge, "settings_set", {"version": n}, headers).status_code == 200
    monkeypatch.setitem(contract.TIMEOUTS_S, "read", 0.1)
    push.delay_s = 0.4
    for _ in range(5):
        assert send(bridge, "state").status_code == 503
    push.delay_s = 0.0
    time.sleep(0.5)  # the slow answers finish on the service's side
    watch.assert_clean()
