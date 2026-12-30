"""The Order flow page's bridge in OpenAlgo (D17): every route of the contract, who may call it, the
seal, the envelope, and the words for every way the service can answer or fail (README section 6).

The service here is the stand-in in flow_bridge_app.py, which opens each request with the real
FLOW_API_INFO key; the service's own API is tested in sudarshan/flow/tests."""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path

import httpx
import pytest
from flow_bridge_app import (
    VIEWER,
    FakeFlow,
    csrf_headers,
    login_session,
    make_app,
    reset_users,
)

import blueprints.sudarshan_flow as bp_module
from sudarshan.autologin.handoff import NonceBook, seal
from sudarshan.flow import contract
from sudarshan.tests.fdwatch import FdWatch
from sudarshan.vault import FLOW_PUSH_INFO, fernet_for
from utils.thread_safe_cache import LockedTTLCache

JSON = {"Accept": "application/json"}
PREFIX = contract.API_PREFIX
WORDS = contract.WORDS
LIST = {"version": 1, "items": [{"symbol": "SBIN", "exchange": "NSE"}]}
SCREEN = {"screen": "phone-1234", "id": "NIFTY"}
BODIES = {"instruments_set": LIST, "watch": SCREEN}


@pytest.fixture(scope="module", autouse=True)
def _users():
    reset_users()


@pytest.fixture
def flow(monkeypatch):
    with FakeFlow() as running:
        monkeypatch.setenv("SUDARSHAN_FLOW_API_URL", running.url)
        yield running


@pytest.fixture
def bridge(monkeypatch):
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    monkeypatch.setattr(bp_module, "_warned", LockedTTLCache(maxsize=8, ttl=600))
    yield make_app().test_client()
    http.close()


def send(client, spec, headers=None, **kwargs):
    if spec.method != "GET" and "json" not in kwargs:
        kwargs["json"] = BODIES[spec.name]
    return client.open(PREFIX + spec.route, method=spec.method,
                       headers={**JSON, **(headers or {})}, **kwargs)  # fmt: skip


def as_owner(client) -> dict:
    login_session(client)
    return csrf_headers(client)


def error_of(response) -> dict:
    body = response.get_json()
    assert body["status"] == "error", body
    return body["error"]


def test_every_op_of_the_contract_has_its_route():
    app = make_app()
    rules = {
        (rule.endpoint.rpartition(".")[2], rule.rule,
         tuple(sorted(rule.methods - {"HEAD", "OPTIONS"})))
        for rule in app.url_map.iter_rules()
        if rule.endpoint.startswith("sudarshan_flow.")
    }  # fmt: skip
    expected = {(s.name, PREFIX + s.route, (s.method,)) for s in contract.OPS}
    assert rules == expected | {("internal_push", contract.PUSH_PATH, ("POST",))}


def test_app_registers_the_blueprint_with_two_marked_lines():
    text = (Path(__file__).resolve().parents[2] / "app.py").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "sudarshan_flow" in line]
    assert len(lines) == 2 and all("SUDARSHAN" in line for line in lines)


def test_the_service_url_is_always_this_server(monkeypatch):
    monkeypatch.setenv("SUDARSHAN_FLOW_API_URL", "http://example.invalid:5590")
    assert bp_module._service_url() == "http://127.0.0.1:5590"
    monkeypatch.delenv("SUDARSHAN_FLOW_API_URL")
    monkeypatch.setenv("SUDARSHAN_FLOW_HTTP_PORT", "6590")
    assert bp_module._service_url() == "http://127.0.0.1:6590"
    monkeypatch.setenv("SUDARSHAN_FLOW_HTTP_PORT", "70000")
    assert bp_module._service_url() == "http://127.0.0.1:5590"


@pytest.mark.parametrize("spec", contract.OPS, ids=lambda s: s.name)
def test_no_session_is_401_and_another_session_is_403_on_every_route(bridge, flow, spec):
    response = send(bridge, spec, headers=csrf_headers(bridge))  # an anonymous page has a token
    assert response.status_code == 401 and error_of(response) == {
        "code": "unauthorized", "message": WORDS["unauthorized"]}  # fmt: skip
    login_session(bridge, VIEWER)  # a family viewer, or any session that is not the owner's
    response = send(bridge, spec, headers=csrf_headers(bridge))
    assert response.status_code == 403 and error_of(response)["code"] == "forbidden"
    assert error_of(response)["message"] == WORDS["forbidden"]
    assert flow.calls == [], "nothing reached the service"


def test_the_owner_reads_with_typed_arguments(bridge, flow):
    as_owner(bridge)
    got = bridge.get(f"{PREFIX}/bars", query_string={"id": "NSE:M&M", "day": "2026-12-23",
                                                     "after": "1798000000"}, headers=JSON)  # fmt: skip
    assert got.get_json() == {
        "status": "success", "enabled": True,
        "data": {"op": "bars", "args": {"id": "NSE:M&M", "day": "2026-12-23", "after": 1798000000}},
    }  # fmt: skip
    bridge.get(f"{PREFIX}/bars?id=NIFTY&day=&after=", headers=JSON)  # an empty field is not sent
    assert flow.calls[-1] == ("bars", {"id": "NIFTY"})
    for query in ("id=NIFTY&after=ten", "id=NIFTY&after=1.5", "id=" + "N" * 201):
        bad = bridge.get(f"{PREFIX}/bars?{query}", headers=JSON)
        assert bad.status_code == 400 and error_of(bad)["message"] == WORDS["bad_request"]
    assert len(flow.calls) == 2


@pytest.mark.parametrize("name", ["instruments_set", "watch"])
def test_what_is_not_a_read_needs_csrf_and_sends_its_body(bridge, flow, name):
    spec = next(s for s in contract.OPS if s.name == name)
    login_session(bridge)
    refused = send(bridge, spec)
    assert refused.status_code == 400 and flow.calls == []
    done = send(bridge, spec, headers=csrf_headers(bridge))
    assert done.status_code == 200 and flow.calls == [(name, BODIES[name])]


@pytest.mark.parametrize("body", [[1, 2], "text", 7])
def test_a_body_that_is_not_an_object_is_refused_here(bridge, flow, body):
    headers = as_owner(bridge)
    got = bridge.post(f"{PREFIX}/watch", json=body, headers={**JSON, **headers})
    assert got.status_code == 400 and error_of(got)["message"] == WORDS["bad_request"]
    assert flow.calls == []


def test_a_body_past_the_seals_size_is_refused_here(bridge, flow):
    headers = as_owner(bridge)
    big = {"version": 1, "items": ["x" * contract.SEAL_LIMITS["api"]]}
    got = bridge.put(f"{PREFIX}/instruments", json=big, headers={**JSON, **headers})
    assert error_of(got) == {"code": "bad_request", "message": WORDS["too_big"]}
    just_under = {"version": 1, "items": ["x" * (contract.SEAL_LIMITS["api"] * 9 // 10)]}
    got = bridge.put(f"{PREFIX}/instruments", json=just_under, headers={**JSON, **headers})
    assert error_of(got)["message"] == WORDS["too_big"], "its seal would be past the limit"
    assert flow.calls == []


def test_switched_off_is_a_success_that_says_so(bridge, flow):
    as_owner(bridge)
    flow.answers["instruments_get"] = (
        200, {"status": "success", "data": {"enabled": False, "message": WORDS["store_newer"]}},
    )  # fmt: skip
    got = bridge.get(f"{PREFIX}/instruments", headers=JSON)
    assert got.status_code == 200 and got.get_json() == {
        "status": "success", "enabled": False, "data": None, "message": WORDS["store_newer"],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "status", "code", "message", "field"),
    [
        ((409, {"status": "error", "code": "version_conflict", "message": WORDS["version_conflict"]}),
         409, "version_conflict", WORDS["version_conflict"], None),
        ((400, {"status": "error", "code": "bad_request", "message": WORDS["bad_request"],
                "field": "items"}), 400, "bad_request", WORDS["bad_request"], "items"),
        ((422, {"status": "error", "code": "refused", "message": WORDS["index"], "field": "items"}),
         422, "refused", WORDS["index"], "items"),
        ((404, {"status": "error", "code": "not_found", "message": WORDS["not_followed"],
                "field": "id"}), 404, "not_found", WORDS["not_followed"], "id"),
        ((404, {"status": "error", "code": "not_found", "message": "not found"}),
         404, "not_found", WORDS["failed"], None),
        ((403, {"status": "error", "code": "forbidden", "message": WORDS["sealed"]}),
         503, "unavailable", WORDS["sealed"], None),
        ((503, {"status": "error", "code": "unavailable", "message": WORDS["busy"]}),
         503, "unavailable", WORDS["busy"], None),
        ((500, {"status": "error", "code": "failed", "message": "Traceback <b>"}),
         503, "unavailable", WORDS["failed"], None),
        ((401, {"status": "error", "code": "unauthorized", "message": "x"}),
         503, "unavailable", WORDS["failed"], None),
    ],
)  # fmt: skip
def test_every_answer_of_the_service_in_the_pages_words(bridge, flow, answer, status, code,
                                                        message, field):  # fmt: skip
    headers = as_owner(bridge)
    flow.answers["instruments_set"] = answer
    got = bridge.put(f"{PREFIX}/instruments", json=LIST, headers={**JSON, **headers})
    assert got.status_code == status
    error = error_of(got)
    assert (error["code"], error["message"], error.get("field")) == (code, message, field)


def test_nobody_on_the_port_is_not_answering(bridge, monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setenv("SUDARSHAN_FLOW_API_URL", f"http://127.0.0.1:{port}")
    as_owner(bridge)
    got = bridge.get(f"{PREFIX}/instruments", headers=JSON)
    assert got.status_code == 503 and error_of(got)["message"] == WORDS["not_answering"]


def test_a_port_held_by_another_users_program_is_sent_nothing(bridge, flow, monkeypatch):
    as_owner(bridge)
    monkeypatch.setattr(bp_module.loopback, "holder", lambda *_: bp_module.loopback.OTHER)
    got = bridge.get(f"{PREFIX}/instruments", headers=JSON)
    assert got.status_code == 503 and error_of(got)["message"] == WORDS["held"]
    assert flow.calls == []


def test_an_unusable_answer_asks_health_which_may_say_off(bridge, flow):
    headers = as_owner(bridge)
    flow.answers["instruments_get"] = "garbage"
    flow.health = (
        200,
        {"service": "sudarshan-flow", "flow": "off", "reason": WORDS["store_failed"]},
    )
    got = bridge.get(f"{PREFIX}/instruments", headers=JSON)
    assert got.get_json() == {"status": "success", "enabled": False, "data": None,
                              "message": WORDS["store_failed"]}  # fmt: skip
    flow.health = (200, {"service": "sudarshan-flow", "flow": "off"})
    assert bridge.get(f"{PREFIX}/instruments", headers=JSON).get_json()["message"] == WORDS["off"]
    flow.health = (200, {"service": "sudarshan-flow", "flow": "on"})
    assert error_of(bridge.get(f"{PREFIX}/instruments", headers=JSON))["code"] == "unavailable"
    flow.answers["instruments_set"] = "garbage"
    write = bridge.put(f"{PREFIX}/instruments", json=LIST, headers={**JSON, **headers})
    assert write.status_code == 504 and error_of(write)["message"] == WORDS["not_confirmed"]
    flow.answers["watch"] = "garbage"
    held = bridge.post(f"{PREFIX}/watch", json=SCREEN, headers={**JSON, **headers})
    assert held.status_code == 503 and error_of(held)["message"] == WORDS["not_answering"]


def test_a_write_left_unanswered_is_not_confirmed(bridge, flow, monkeypatch):
    headers = as_owner(bridge)
    monkeypatch.setitem(contract.TIMEOUTS_S, "write", 0.3)
    flow.delay_s = 1.0
    got = bridge.put(f"{PREFIX}/instruments", json=LIST, headers={**JSON, **headers})
    assert got.status_code == 504 and error_of(got)["code"] == "not_confirmed"


def test_the_seal_is_the_api_purpose_and_never_the_others(bridge, flow, monkeypatch):
    as_owner(bridge)
    assert bridge.get(f"{PREFIX}/instruments", headers=JSON).status_code == 200
    other = fernet_for(os.environ["API_KEY_PEPPER"], FLOW_PUSH_INFO)
    monkeypatch.setattr(bp_module, "_fernet", lambda: other)
    got = bridge.get(f"{PREFIX}/instruments", headers=JSON)
    assert error_of(got)["message"] == WORDS["sealed"] and flow.refused == ["seal"]


def test_each_class_of_request_has_its_own_limit(flow, monkeypatch):
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    client = make_app(rate_limits=True).test_client()
    try:
        headers = as_owner(client)
        for name in ("instruments_set", "watch"):
            spec = next(s for s in contract.OPS if s.name == name)
            most = contract.LIMITS_PER_MIN[spec.cls]
            codes = [send(client, spec, headers=headers).status_code for _ in range(most + 1)]
            assert codes[:most] == [200] * most and codes[most] == 429
        assert client.get(f"{PREFIX}/instruments", headers=JSON).status_code == 200
    finally:
        http.close()


def test_forwards_and_pushes_leave_no_descriptor_behind(bridge, flow, monkeypatch):
    """Reads, the write, the page's hold, the service's push and a read that times out, over and over:
    every socket closes (the fd-audit's measure: a flat count after many runs)."""
    monkeypatch.setattr(bp_module, "_push_nonces", NonceBook(256))
    push_key = fernet_for(os.environ["API_KEY_PEPPER"], FLOW_PUSH_INFO)
    headers = as_owner(bridge)
    bridge.get(f"{PREFIX}/instruments", headers=JSON)  # warm-up
    watch = FdWatch()
    for _ in range(30):
        assert bridge.get(f"{PREFIX}/bars?id=NIFTY", headers=JSON).status_code == 200
        for method, path, body in (("PUT", "instruments", LIST), ("POST", "watch", SCREEN)):
            assert bridge.open(f"{PREFIX}/{path}", method=method, json=body,
                               headers={**JSON, **headers}).status_code == 200  # fmt: skip
        pushed = bridge.post(
            contract.PUSH_PATH, data=seal(push_key, "push", principal="sudarshan-flow", items=[])
        )
        assert pushed.status_code == 200
    monkeypatch.setitem(contract.TIMEOUTS_S, "read", 0.1)
    flow.delay_s = 0.4
    before = len(flow.calls)
    for _ in range(5):  # a read that times out, then the health check that words it
        assert bridge.get(f"{PREFIX}/instruments", headers=JSON).status_code == 503
    end = time.monotonic() + 5
    while len(flow.calls) < before + 5 and time.monotonic() < end:  # the slow answers end there too
        time.sleep(0.01)
    assert len(flow.calls) == before + 5
    watch.assert_clean()
