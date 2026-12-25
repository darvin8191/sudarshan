"""OpenAlgo's two doors to the server watch (M5.20): who may use them, what the page is never
believed about, what reaches the books and the service, and the words for every way it can fail.

The service here is a stand-in (bracket_bridge_app.py); its own API and its engine are tested in
sudarshan/bracket/tests, and what the sender does with a request in test_bracket_sender.py there.
The names of the tests with an id are the rows of sudarshan/bracket/README.md."""

from __future__ import annotations

import asyncio
import os
import socket
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from bracket_bridge_app import (
    FACTS,
    VIEWER,
    FakeSender,
    FakeWatch,
    Listening,
    csrf_headers,
    login_session,
    make_app,
    reset_users,
)

import blueprints.sudarshan_bracket as bp_module
from database import auth_db, settings_db
from sudarshan.alerts import loopback
from sudarshan.autologin.handoff import NonceBook, seal
from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, sender
from sudarshan.bracket.gateway import Gateway
from sudarshan.bracket.record import Claim, Record
from sudarshan.bracket.words import REFUSALS
from sudarshan.tests.fdwatch import FdWatch
from sudarshan.vault import BRACKET_API_INFO, BRACKET_INTERNAL_INFO, fernet_for
from utils.thread_safe_cache import LockedTTLCache

JSON = {"Accept": "application/json"}
POSITION = {"exchange": "NFO", "symbol": "NIFTY29DEC2626000CE", "product": "NRML"}
BODY = {**POSITION, "book": "live", "stop": 90, "target": None, "trail": None}
#: Every route of the owner's: name, method, path, body.
ROUTES = [
    ("state", "GET", "/state", None),
    ("watch", "POST", "/watches", BODY),
    ("change", "PATCH", "/watches/7", {**BODY, "version": 3}),
    ("remove", "DELETE", "/watches/7?version=3", None),
]
EVERY_ROUTE = pytest.mark.parametrize(
    ("method", "path", "body"), [r[1:] for r in ROUTES], ids=[r[0] for r in ROUTES]
)


@pytest.fixture(scope="module", autouse=True)
def _users():
    reset_users()


@pytest.fixture
def watch(monkeypatch):
    with FakeWatch() as running:
        monkeypatch.setenv("SUDARSHAN_BRACKET_API_URL", running.url)
        yield running


@pytest.fixture
def books(monkeypatch):
    """OpenAlgo's side of the watch, faked: what was read, and what an exit would answer."""
    fake = FakeSender()
    for name in ("look", "instrument", "exit_position", "ready"):
        monkeypatch.setattr(sender, name, getattr(fake, name))
    return fake


@pytest.fixture
def bridge(monkeypatch, books):
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    monkeypatch.setattr(bp_module, "_warned", LockedTTLCache(maxsize=16, ttl=600))
    monkeypatch.setattr(bp_module, "_nonces", NonceBook(480))
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: False)
    monkeypatch.setenv(flag.ENV, "on")
    yield make_app().test_client()
    http.close()


def as_owner(client) -> dict:
    login_session(client)
    return {**JSON, **csrf_headers(client)}


def send(client, method: str, path: str, body=None, headers=None):
    kwargs = {} if body is None else {"json": body}
    return client.open(c.API_PREFIX + path, method=method, headers=headers or JSON, **kwargs)


def error_of(response) -> dict:
    body = response.get_json()
    assert body["status"] == "error", body
    return body["error"]


# ---- the routes and who may use them -------------------------------------------------------------
def test_every_op_of_the_contract_has_its_route():
    rules = {
        (rule.rule, tuple(sorted(rule.methods - {"HEAD", "OPTIONS"})))
        for rule in make_app().url_map.iter_rules()
        if rule.endpoint.startswith("sudarshan_bracket.")
    }
    assert rules == {(c.API_PREFIX + op.route, (op.method,)) for op in c.OPS} | {
        (f"{c.INTERNAL_PREFIX}/{name}", ("POST",)) for name in c.INTERNAL_OPS
    }


def test_app_registers_the_blueprint_with_two_marked_lines():
    text = (Path(__file__).resolve().parents[2] / "app.py").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "sudarshan_bracket" in line]
    assert len(lines) == 2 and all("SUDARSHAN" in line for line in lines)


@EVERY_ROUTE
def test_no_session_is_401_and_another_session_is_403(bridge, watch, books, method, path, body):
    anonymous = {**JSON, **csrf_headers(bridge)}
    response = send(bridge, method, path, body, anonymous)
    assert response.status_code == 401 and error_of(response)["message"] == REFUSALS["unauthorized"]
    login_session(bridge, VIEWER)  # a family viewer, or any session that is not the owner's
    response = send(bridge, method, path, body, {**JSON, **csrf_headers(bridge)})
    assert response.status_code == 403 and error_of(response)["message"] == REFUSALS["forbidden"]
    assert watch.calls == [] and books.looked == []


@pytest.mark.parametrize(("method", "path", "body"), [r[1:] for r in ROUTES[1:]])
def test_a_write_needs_the_pages_token(bridge, watch, books, method, path, body):
    login_session(bridge)
    assert send(bridge, method, path, body).status_code == 400
    assert watch.calls == [] and books.looked == []


# ---- the switch ----------------------------------------------------------------------------------
@pytest.mark.parametrize("value", [None, "off", "", "yes", "live"])
@EVERY_ROUTE
def test_s1_switched_off_nothing_is_read_and_no_request_is_made(
    bridge, watch, books, monkeypatch, value, method, path, body
):
    monkeypatch.delenv(flag.ENV) if value is None else monkeypatch.setenv(flag.ENV, value)
    got = send(bridge, method, path, body, as_owner(bridge))
    assert got.status_code == 200 and got.get_json() == {
        "status": "success", "enabled": False, "data": None, "message": REFUSALS["off"]}  # fmt: skip
    assert watch.calls == [] and books.looked == []


def test_s1_the_session_facts_carry_nothing_until_the_setting_is_on(monkeypatch):
    monkeypatch.delenv(flag.ENV, raising=False)
    assert flag.session_facts() == {}
    for value, said in (("off", {}), ("sandbox", {"server_watch": "sandbox"}),
                        ("on", {"server_watch": "on"}), ("On ", {"server_watch": "on"})):  # fmt: skip
        monkeypatch.setenv(flag.ENV, value)
        assert flag.session_facts() == said
    auth = (Path(__file__).resolve().parents[2] / "blueprints/auth.py").read_text(encoding="utf-8")
    assert "**bracket_flag.session_facts()," in auth and auth.count("SUDARSHAN M5.20") == 2


def test_s2_the_sandbox_stage_takes_no_live_position(bridge, watch, books, monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    headers = as_owner(bridge)
    got = send(bridge, "POST", "/watches", BODY, headers)
    assert got.status_code == 422 and error_of(got)["message"] == REFUSALS["live_off"]
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: True)
    got = send(bridge, "POST", "/watches", {**BODY, "book": "sandbox"}, headers)
    assert got.status_code == 200 and books.looked[0][0] == "sandbox"


@pytest.mark.parametrize(("page", "analyze"), [("live", True), ("sandbox", False)])
def test_m1_m2_a_page_of_the_other_mode_sets_nothing(bridge, watch, books, monkeypatch, page,
                                                     analyze):  # fmt: skip
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: analyze)
    got = send(bridge, "POST", "/watches", {**BODY, "book": page}, as_owner(bridge))
    assert got.status_code == 409 and error_of(got)["message"] == REFUSALS["old_copy"]
    assert watch.calls == [] and books.looked == []


# ---- setting and changing ------------------------------------------------------------------------
def test_the_books_say_what_is_held_never_the_page(bridge, watch, books):
    typed = {**BODY, "held": 9999, "average": 1.0, "key": "NSE_EQ|made up", "stop": "90"}
    got = send(bridge, "POST", "/watches", typed, as_owner(bridge))
    assert got.status_code == 200 and got.get_json()["enabled"] is True
    assert books.looked == [("live", [POSITION])]
    assert watch.calls == [("set", {"facts": {"book": "live", **POSITION, **FACTS},
                                    "asked": {"stop": "90", "target": None,
                                              "trail": None}})]  # fmt: skip


def test_a_change_carries_the_version_he_read(bridge, watch, books):
    headers = as_owner(bridge)
    trail = {"gap_value": 5, "gap_unit": "points", "start_value": 0, "start_unit": "points"}
    got = send(bridge, "PATCH", "/watches/7", {**BODY, "version": 3, "trail": trail}, headers)
    assert got.status_code == 200
    op, args = watch.calls[0]
    assert (op, args["id"], args["version"], args["asked"]["trail"]) == ("change", 7, 3, trail)
    assert args["facts"]["held"] == 65
    for version in (None, "x", 1.5, True):
        body = {**BODY, "version": version}
        assert send(bridge, "PATCH", "/watches/7", body, headers).status_code == 400
    assert len(watch.calls) == 1


def test_removing_reads_no_books_so_it_works_while_upstox_is_logged_out(bridge, watch, books):
    books.outcome = c.LOGIN
    headers = as_owner(bridge)
    assert send(bridge, "DELETE", "/watches/7?version=3", headers=headers).status_code == 200
    assert watch.calls == [("remove", {"id": 7, "version": 3})] and books.looked == []
    assert send(bridge, "DELETE", "/watches/7", headers=headers).status_code == 400


@pytest.mark.parametrize(("facts", "product", "word"), [
    ({**FACTS, "held": 0, "average": None}, "NRML", "no_position"),
    ({**FACTS, "held": None}, "NRML", "no_position"),
    ({**FACTS, "held": -10}, "CNC", "holdings"),
    ({**FACTS, "average": None}, "NRML", "unsized"),
])  # fmt: skip
def test_s4_there_must_be_a_position_to_close(bridge, watch, books, facts, product, word):
    books.facts = facts
    exchange = "NSE" if product == "CNC" else "NFO"
    body = {**BODY, "product": product, "exchange": exchange}
    for method, path, more in (("POST", "/watches", {}), ("PATCH", "/watches/7", {"version": 1})):
        got = send(bridge, method, path, {**body, **more}, as_owner(bridge))
        assert got.status_code == 422 and error_of(got)["message"] == REFUSALS[word]
    assert watch.calls == []


@pytest.mark.parametrize(("outcome", "facts", "known", "word"), [
    (c.UNSIZED, None, True, "unsized"),
    ("ok", None, True, "unsized"),
    ("ok", None, None, "contract"),
    (c.LOGIN, None, True, "no_login"),
    (c.OFF, None, True, "live_off"),
])  # fmt: skip
def test_s5_books_that_do_not_say_set_nothing(bridge, watch, books, outcome, facts, known, word):
    books.outcome, books.facts, books.known = outcome, facts, known
    got = send(bridge, "POST", "/watches", BODY, as_owner(bridge))
    assert got.status_code == 422 and error_of(got)["message"] == REFUSALS[word]
    assert watch.calls == []


@pytest.mark.parametrize("wrong", [
    {"exchange": "MCX"}, {"exchange": None}, {"product": "CNC"}, {"product": "BO"},
    {"exchange": "NSE", "symbol": "SBIN", "product": "NRML"}, {"symbol": "NIFTY; DROP"},
    {"symbol": ""}, {"symbol": "X" * 51}, {"book": "paper"}, {"book": None},
])  # fmt: skip
def test_a_position_that_is_not_one_is_refused_before_anything_is_read(bridge, watch, books, wrong):
    headers = as_owner(bridge)
    assert send(bridge, "POST", "/watches", {**BODY, **wrong}, headers).status_code == 400
    body = {**BODY, "version": 1, **wrong}
    assert send(bridge, "PATCH", "/watches/7", body, headers).status_code == 400
    assert watch.calls == [] and books.looked == []


@pytest.mark.parametrize("wrong", [{"exchange": "MCX"}, {"exchange": "NSE", "product": "MTF"}])
def test_a_position_it_cannot_watch_is_refused_in_words(bridge, watch, books, wrong):
    got = send(bridge, "POST", "/watches", {**BODY, **wrong}, as_owner(bridge))
    assert got.status_code == 400 and error_of(got)["message"] == REFUSALS["not_watchable"]
    assert books.looked == []


def test_a_body_that_is_no_object_or_far_too_big_is_refused(bridge, watch, books):
    headers = as_owner(bridge)
    assert send(bridge, "POST", "/watches", [1, 2], headers).status_code == 400
    big = send(bridge, "POST", "/watches", {**BODY, "note": "x" * c.SEAL_BYTES}, headers)
    assert big.status_code == 400 and error_of(big)["message"] == REFUSALS["too_big"]
    assert watch.calls == [] and books.looked == []


# ---- the service's answers -----------------------------------------------------------------------
@pytest.mark.parametrize(("answer", "status", "message", "field"), [
    ((409, {"status": "error", "code": "conflict", "message": REFUSALS["already"]}),
     409, REFUSALS["already"], None),
    ((422, {"status": "error", "code": "refused", "message": "The stop is on the wrong side.",
            "field": "stop"}), 422, "The stop is on the wrong side.", "stop"),
    ((404, {"status": "error", "code": "not_found", "message": REFUSALS["gone"]}),
     404, REFUSALS["gone"], None),
    ((403, {"status": "error", "code": "forbidden", "message": "Forbidden."}),
     503, REFUSALS["sealed"], None),
    ((500, {"status": "error", "code": "odd", "message": REFUSALS["failed"]}),
     503, REFUSALS["failed"], None),
    ("garbage", 504, REFUSALS["not_confirmed"], None),
])  # fmt: skip
def test_every_answer_of_the_service_in_the_pages_words(bridge, watch, books, answer, status,
                                                        message, field):  # fmt: skip
    watch.answers["set"] = answer
    got = send(bridge, "POST", "/watches", BODY, as_owner(bridge))
    error = error_of(got)
    assert (got.status_code, error["message"], error.get("field")) == (status, message, field)


def test_the_service_may_say_it_is_off_itself(bridge, watch):
    off = {"status": "success", "data": {"enabled": False, "message": REFUSALS["store_newer"]}}
    watch.answers["state"] = (200, off)
    got = send(bridge, "GET", "/state", headers=as_owner(bridge)).get_json()
    assert got == {"status": "success", "enabled": False, "data": None,
                   "message": REFUSALS["store_newer"]}  # fmt: skip


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@EVERY_ROUTE
def test_w8_a_service_that_is_down_is_said_to_watch_nothing(bridge, books, monkeypatch, method,
                                                            path, body):  # fmt: skip
    monkeypatch.setenv("SUDARSHAN_BRACKET_API_URL", f"http://127.0.0.1:{_free_port()}")
    got = send(bridge, method, path, body, as_owner(bridge))
    said = error_of(got)["message"]
    assert got.status_code == 503 and said == REFUSALS["not_answering"]
    assert "nothing is being watched" in said and "use Stop on the position" in said


def test_w8_another_program_on_the_port_is_sent_nothing(bridge, watch, monkeypatch):
    monkeypatch.setattr(bp_module.loopback, "holder", lambda url, tables=None: loopback.OTHER)
    got = send(bridge, "POST", "/watches", BODY, as_owner(bridge))
    assert got.status_code == 503 and error_of(got)["message"] == REFUSALS["held_port"]
    assert watch.calls == []


def test_a_write_left_unanswered_is_not_confirmed_and_never_sent_again(bridge, watch, monkeypatch):
    monkeypatch.setitem(bp_module.TIMEOUTS_S, "write", 0.3)
    watch.delay_s = 0.9
    got = send(bridge, "POST", "/watches", BODY, as_owner(bridge))
    assert got.status_code == 504 and error_of(got)["message"] == REFUSALS["not_confirmed"]
    watch.delay_s = 0.0
    assert send(bridge, "GET", "/state", headers=as_owner(bridge)).status_code == 200
    assert [op for op, _ in watch.calls].count("set") <= 1


def test_the_service_url_is_always_this_server(monkeypatch):
    monkeypatch.setenv("SUDARSHAN_BRACKET_API_URL", "http://example.invalid:5587")
    assert bp_module._service_url() == "http://127.0.0.1:5587"


def test_the_two_doors_have_two_keys(bridge, watch, monkeypatch):
    other = fernet_for(os.environ["API_KEY_PEPPER"], BRACKET_INTERNAL_INFO)
    monkeypatch.setattr(bp_module, "_api_fernet", type("Key", (), {"get": lambda self: other})())
    got = send(bridge, "GET", "/state", headers=as_owner(bridge))
    assert error_of(got)["message"] == REFUSALS["sealed"] and watch.refused == ["seal"]


def test_writes_are_limited_to_30_a_minute(watch, books, monkeypatch):
    http = httpx.Client(trust_env=False)
    monkeypatch.setattr(bp_module, "get_httpx_client", lambda: http)
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: False)
    monkeypatch.setenv(flag.ENV, "on")
    client = make_app(rate_limits=True).test_client()
    try:
        headers = as_owner(client)
        codes = [send(client, "DELETE", "/watches/7?version=3", headers=headers).status_code
                 for _ in range(31)]  # fmt: skip
    finally:
        http.close()
    assert codes[:30] == [200] * 30 and codes[30] == 429


# ---- the service's questions ---------------------------------------------------------------------
KEY = fernet_for(os.environ["API_KEY_PEPPER"], BRACKET_INTERNAL_INFO)
SIDED = {**POSITION, "side": "long"}
EXIT = {"book": "live", "position": SIDED, "quantity": 65, "lot": 65, "price": 89.5,
        "leg": "stop", "token": "abc"}  # fmt: skip
LOOK = {"book": "live", "positions": [SIDED]}


def asks(client, op: str, blob=None, *, headers=None, sealed_for=None, **fields):
    if blob is None:
        blob = seal(KEY, sealed_for or op, principal=c.INTERNAL_PRINCIPAL, **fields)
    return client.post(f"{c.INTERNAL_PREFIX}/{op}", data=blob, headers=headers or {})


def test_the_service_needs_no_session_and_no_token_only_its_seal(bridge, books):
    got = asks(bridge, "exit", **EXIT)
    assert got.status_code == 200 and got.get_json()["data"]["outcome"] == c.SENT
    assert books.exits == [({"book": "live", **SIDED}, 65, 65, 89.5)]
    assert asks(bridge, "look", **LOOK).get_json()["data"]["positions"] == [FACTS]
    assert asks(bridge, "ready").get_json()["data"]["logged_in"] is True


def test_r3_the_same_exit_request_delivered_twice_is_acted_on_once(bridge, books):
    blob = seal(KEY, "exit", principal=c.INTERNAL_PRINCIPAL, **EXIT)
    assert asks(bridge, "exit", blob).status_code == 200
    again = asks(bridge, "exit", blob)
    assert again.status_code == 403 and len(books.exits) == 1


def test_r3_a_request_older_than_a_minute_or_sealed_for_another_question_is_refused(bridge, books,
                                                                                    monkeypatch):  # fmt: skip
    import sudarshan.autologin.handoff as handoff

    blob = seal(KEY, "exit", principal=c.INTERNAL_PRINCIPAL, **EXIT)
    real = handoff.time.time
    monkeypatch.setattr(handoff.time, "time", lambda: real() + handoff.SEAL_TTL_S + 5)
    assert asks(bridge, "exit", blob).status_code == 403
    monkeypatch.setattr(handoff.time, "time", real)
    assert asks(bridge, "exit", sealed_for="look", **EXIT).status_code == 403
    assert books.exits == []


@pytest.mark.parametrize("header", bp_module.FOREIGN_HEADERS)
@pytest.mark.parametrize("op", c.INTERNAL_OPS)
def test_what_nginx_or_a_page_sends_finds_nothing_there(bridge, books, header, op):
    got = asks(bridge, op, headers={header: "x"}, **EXIT)
    assert got.status_code == 404 and books.exits == [] and books.looked == []


def test_only_this_services_seal_opens_the_door(bridge, books):
    wrong_key = fernet_for(os.environ["API_KEY_PEPPER"], BRACKET_API_INFO)
    for blob in (b"not a token", seal(wrong_key, "exit", principal=c.INTERNAL_PRINCIPAL, **EXIT),
                 seal(KEY, "exit", principal="owner", **EXIT)):  # fmt: skip
        assert asks(bridge, "exit", blob).status_code == 403
    assert asks(bridge, "exit", b"x" * (c.SEAL_BYTES + 1)).status_code == 413
    assert books.exits == []


@pytest.mark.parametrize("wrong", [
    {"book": "paper"}, {"position": None}, {"position": "x"}, {"position": POSITION},
    {"position": {**SIDED, "side": "flat"}}, {"position": {**SIDED, "exchange": "MCX"}},
    {"quantity": 0}, {"quantity": -65}, {"quantity": 1.5}, {"quantity": None},
    {"quantity": 10**9}, {"lot": 0}, {"lot": None}, {"price": None}, {"price": "89"},
    {"price": True}, {"leg": "all"}, {"leg": None},
])  # fmt: skip
def test_an_exit_request_that_does_not_read_is_refused_and_sends_nothing(bridge, books, wrong):
    assert asks(bridge, "exit", **{**EXIT, **wrong}).status_code == 400
    assert books.exits == []


@pytest.mark.parametrize("wrong", [
    {"positions": []}, {"positions": None}, {"positions": [SIDED] * (c.MAX_OPEN + 1)},
    {"positions": [POSITION]}, {"book": ""},
])  # fmt: skip
def test_a_look_that_does_not_read_is_refused(bridge, books, wrong):
    assert asks(bridge, "look", **{**LOOK, **wrong}).status_code == 400 and books.looked == []


def test_too_many_requests_are_refused_rather_than_a_nonce_forgotten(bridge, books, monkeypatch):
    monkeypatch.setattr(bp_module, "_nonces", NonceBook(2))
    codes = [asks(bridge, "ready").status_code for _ in range(4)]
    assert codes == [200, 200, 429, 429]


def test_the_two_halves_understand_each_other(bridge, books):
    """The service's own gateway against the real routes on a real port of this machine."""
    record = Record("live", "NFO", POSITION["symbol"], "NRML", "long", "NSE_FO|1001", 65, 0.05,
                    65, 110.0, stop=90.0)  # fmt: skip
    claim = Claim("stop", 90.0, 89.5, 65, 1, "token", held=65)

    async def talk(url: str) -> list[dict]:
        gateway = Gateway(url, KEY)
        try:
            answers = [await gateway.ready(), await gateway.look("live", [record]),
                       await gateway.exit(record, claim)]  # fmt: skip
            books.breaks = True  # the app failed after it took the request: nobody can say
            answers.append(await gateway.exit(record, claim))
            return answers
        finally:
            await gateway.aclose()

    with Listening(make_app()) as app:
        ready, looked, sent, broke = asyncio.run(talk(app.url))
        down = app.url
    assert ready["logged_in"] is True and looked["positions"][0]["held"] == 65
    assert sent["outcome"] == c.SENT and broke["outcome"] == c.UNCONFIRMED
    assert books.exits[0] == ({"book": "live", **SIDED}, 65, 65, 89.5)
    assert asyncio.run(talk(down)) == [{"outcome": c.UNREACHABLE}] * 4, "nobody listens: not sent"


@pytest.fixture
def login():
    """The rows a real login leaves (auth, api key, session), on the throwaway database."""
    from database import auth_db

    auth_db.Base.metadata.create_all(auth_db.engine)
    models = (auth_db.Auth, auth_db.ApiKeys, auth_db.ActiveSession)

    def clear():
        for model in models:
            model.query.delete()
        auth_db.db_session.commit()
        auth_db.db_session.remove()
        for cache in (auth_db.auth_cache, auth_db.verified_api_key_cache):
            cache.clear()

    def make(*, broker="upstox", hours_ago=0.0, revoked=False):
        clear()
        auth_db.upsert_api_key("owner", "a-made-up-key-" + "4" * 20)
        auth_db.db_session.add(auth_db.Auth(
            name="owner", auth=auth_db.encrypt_token("a-made-up-token"), broker=broker,
            user_id="owner", is_revoked=revoked))  # fmt: skip
        at = datetime.now(IST).replace(tzinfo=None) - timedelta(hours=hours_ago)
        auth_db.db_session.add(auth_db.ActiveSession(
            username="owner", session_id="s1", broker=broker, login_time=at, last_seen=at))  # fmt: skip
        auth_db.db_session.commit()
        auth_db.db_session.remove()

    yield make
    clear()


@pytest.mark.parametrize(("rows", "token", "fresh"), [
    ({}, "a-made-up-token", True),
    ({"hours_ago": 48}, "a-made-up-token", False),  # the token stays stored after it stopped working
    ({"revoked": True}, None, False),
    ({"broker": "zerodha"}, None, False),  # an exit goes to Upstox or nowhere
])  # fmt: skip
def test_w5_the_login_is_read_from_the_apps_own_records(login, monkeypatch, rows, token, fresh):
    monkeypatch.setenv(flag.ENV, "on")
    monkeypatch.setattr(bp_module, "_nonces", NonceBook(480))
    login(**rows)
    owner = sender.Owner()
    assert (owner.name, owner.token, owner.fresh()) == ("owner", token, fresh)
    said = asks(make_app().test_client(), "ready").get_json()["data"]
    assert said == {"outcome": "ok", "stage": "on", "logged_in": fresh}


def test_w5_a_server_nobody_set_up_yet_is_not_logged_in(login, monkeypatch):
    monkeypatch.setattr("database.user_db.find_user_by_username", lambda: None)
    owner = sender.Owner()
    assert (owner.name, owner.api_key, owner.token, owner.fresh()) == (None, None, None, False)


def test_forwards_and_questions_leave_no_descriptor_behind(bridge, watch, books):
    headers = as_owner(bridge)
    send(bridge, "GET", "/state", headers=headers)  # warm-up
    auth_db.db_session.remove()
    seen = FdWatch()
    # Once a minute a request reads again when the owner's sessions were ended: here, in the window.
    auth_db._session_revocation_cache.clear()
    for _ in range(30):
        assert send(bridge, "GET", "/state", headers=headers).status_code == 200
        assert send(bridge, "POST", "/watches", BODY, headers).status_code == 200
        assert asks(bridge, "exit", **EXIT).status_code == 200
        assert asks(bridge, "look", **LOOK).status_code == 200
    seen.assert_clean()


# ---- the review of 25 Dec ------------------------------------------------------------------------
@pytest.mark.parametrize(("page", "analyze"), [("live", True), ("sandbox", False)])
def test_s10_a_change_from_a_page_of_the_other_mode_is_refused_like_a_set(
    bridge, watch, books, monkeypatch, page, analyze
):
    """A change read the books of whatever book its body named, in whatever mode the app was."""
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: analyze)
    body = {**BODY, "book": page, "version": 3}
    got = send(bridge, "PATCH", "/watches/7", body, as_owner(bridge))
    assert got.status_code == 409 and error_of(got)["message"] == REFUSALS["old_copy"]
    assert watch.calls == [] and books.looked == []


def test_s10_a_live_change_is_refused_at_the_sandbox_stage(bridge, watch, books, monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    got = send(bridge, "PATCH", "/watches/7", {**BODY, "version": 3}, as_owner(bridge))
    assert got.status_code == 422 and error_of(got)["message"] == REFUSALS["live_off"]
    assert watch.calls == [] and books.looked == []


@pytest.mark.parametrize(("sent", "read"), [
    (["261027000001", "A-b_2"], ["261027000001", "A-b_2"]),
    (None, []), ("261027000001", []), ([1], []), (["a b"], []), (["x" * 41], []),
    (["1"] * (c.MAX_EXIT_ORDERS + 1), []),
])  # fmt: skip
def test_p7_a_look_names_the_exits_orders_and_nothing_that_is_not_an_order_id(
    bridge, books, sent, read
):
    position = SIDED if sent is None else {**SIDED, "exit_orders": sent}
    assert asks(bridge, "look", book="live", positions=[position]).status_code == 200
    assert books.looked == [("live", [{**SIDED, "exit_orders": read}])]
