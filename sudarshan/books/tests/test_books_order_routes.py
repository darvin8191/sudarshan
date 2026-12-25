"""The owner's own routes for the order features (M11.7, M6.9): who may ask, what a broken answer
says, and that the page learns each feature's stage with the session facts."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

import blueprints.sudarshan_books as routes
from sudarshan.books import convert, legs, order_flags

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "books_guard_world", ROOT / "sudarshan" / "guard" / "tests" / "guard_world.py"
)
guard_world = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = guard_world
_spec.loader.exec_module(guard_world)

LEGS = "/sudarshan/books/api/legs"
CONVERT = "/sudarshan/books/api/convert"
PLACED = {"status": "success", "request": "request-0001", "done": True, "legs": []}


@pytest.fixture
def client(monkeypatch):
    """The real blueprint on an app with OpenAlgo's CSRF and limiter, one owner in the database."""
    app = guard_world.make_app()
    app.register_blueprint(routes.sudarshan_books_bp)
    guard_world.reset_openalgo_db()
    guard_world.add_owner()
    yield app.test_client()
    guard_world.reset_openalgo_db()


@pytest.fixture
def placed(monkeypatch):
    calls = []

    def place(user, body):
        calls.append((user, body))
        return PLACED, 200

    monkeypatch.setattr(legs, "place", place)
    monkeypatch.setattr(convert, "convert", place)
    monkeypatch.setattr(legs, "RUNS", legs.Runs())
    return calls


def ask(client, method: str, path: str, *, user: str | None = guard_world.OWNER, csrf=True):
    if user is not None:
        guard_world.login_session(client, user)
    headers = {"Accept": "application/json", **(guard_world.csrf_headers(client) if csrf else {})}
    return client.open(path, method=method, json={"legs": []}, headers=headers)


OWNED = [*routes.WRITE_ROUTES, ("GET", f"{LEGS}/request-0001")]


@pytest.mark.parametrize("method, path", OWNED)
def test_a_visitor_and_any_other_account_are_refused(client, placed, method, path):
    assert ask(client, method, path, user=None).status_code == 401
    viewer = ask(client, method, path, user="family-viewer")
    assert viewer.status_code == 403 and viewer.get_json()["message"] == routes.OWNER_ONLY
    assert placed == []


@pytest.mark.parametrize("method, path", routes.WRITE_ROUTES)
def test_a_write_needs_the_page_s_own_token(client, placed, method, path):
    assert ask(client, method, path, csrf=False).status_code == 400
    assert placed == []


def test_every_route_that_changes_something_is_listed():
    app = guard_world.make_app()
    app.register_blueprint(routes.sudarshan_books_bp)
    found = {
        (method, rule.rule)
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/sudarshan/books/api/")
        for method in rule.methods - {"GET", "HEAD", "OPTIONS"}
    }
    assert found == set(routes.WRITE_ROUTES)


def test_the_owner_places_a_set_and_asks_what_became_of_it(client, placed):
    answer = ask(client, "POST", LEGS)
    assert answer.status_code == 200 and answer.get_json() == PLACED
    assert placed == [(guard_world.OWNER, {"legs": []})]
    unknown = ask(client, "GET", f"{LEGS}/request-0001")
    assert unknown.status_code == 404 and "Check Orders" in unknown.get_json()["message"]
    run = legs.Run("request-0001", "live", [], at=1.0)
    legs.RUNS.begin(run, again=False)
    known = ask(client, "GET", f"{LEGS}/request-0001").get_json()
    assert known["request"] == "request-0001" and known["done"] is False


def test_the_owner_converts_a_position(client, placed):
    answer = ask(client, "POST", CONVERT)
    assert answer.status_code == 200 and answer.get_json() == PLACED
    assert placed == [(guard_world.OWNER, {"legs": []})]


@pytest.mark.parametrize(
    "path, module, name, look", [(LEGS, legs, "place", "Check Orders"),
                                 (CONVERT, convert, "convert", "Check Positions")],
)  # fmt: skip
def test_one_that_broke_is_not_confirmed_never_failed(
    client, monkeypatch, path, module, name, look
):
    def broken(user, body):
        raise RuntimeError("a detail no trader should read")

    monkeypatch.setattr(module, name, broken)
    answer = ask(client, "POST", path)
    body = answer.get_json()
    assert answer.status_code == 500 and body["not_confirmed"] is True
    assert look in body["message"] and "detail" not in body["message"]


def test_too_many_tries_are_told_in_words(monkeypatch, placed):
    app = guard_world.make_app(rate_limits=True)
    app.register_blueprint(routes.sudarshan_books_bp)
    guard_world.reset_openalgo_db()
    guard_world.add_owner()
    client = app.test_client()
    guard_world.login_session(client)
    headers = {"Accept": "application/json", **guard_world.csrf_headers(client)}
    codes = [client.post(LEGS, json={}, headers=headers) for _ in range(11)]
    assert [each.status_code for each in codes] == [200] * 10 + [429]
    assert codes[-1].get_json()["message"] == routes.TOO_MANY and len(placed) == 10
    guard_world.reset_openalgo_db()


def test_the_page_learns_the_stages_with_the_session_facts(monkeypatch):
    for name in order_flags.FEATURES:
        monkeypatch.delenv(name, raising=False)
    assert order_flags.for_page() == {"legs_together": "off", "convert_position": "off"}
    monkeypatch.setenv(order_flags.LEGS_TOGETHER, "sandbox")
    monkeypatch.setenv(order_flags.CONVERT_POSITION, " ON ")
    assert order_flags.for_page() == {"legs_together": "sandbox", "convert_position": "on"}
    auth = (ROOT / "blueprints" / "auth.py").read_text(encoding="utf-8")
    assert auth.count('"order_features": order_flags.for_page()') == 1
