"""Every switch of mode is told to the open pages (E53, ``sudarshan/books/mode_told.py``).

The three ways to switch outside Telegram are pressed for real (the app's own switch, the REST
call, upstream's settings route), with the sandbox's engine stood in for.
"""

import threading
from unittest.mock import Mock

import pytest
from flask import Flask

from services import analyzer_service
from sudarshan.books import mode_told


@pytest.fixture
def world(monkeypatch):
    """The mode, kept here, and what the pages were told."""
    import extensions

    state = {"mode": False}
    told: list[tuple] = []
    monkeypatch.setattr(analyzer_service, "get_analyze_mode", lambda: state["mode"])
    monkeypatch.setattr(analyzer_service, "set_analyze_mode", lambda mode: state.update(mode=mode))
    monkeypatch.setattr(analyzer_service, "_reconcile_sandbox", lambda mode, **kwargs: None)
    monkeypatch.setattr(extensions, "emit_from_any_thread", lambda *said: told.append(said))
    return state, told


def _said(told):
    assert all(
        event == "app_mode_changed" and set(data) == {"analyze_mode"} for event, data in told
    )
    return [data["analyze_mode"] for _event, data in told]


def _routes(monkeypatch):
    """The app's own two routes, without the sign-in in front of them."""
    from blueprints import auth, settings

    app = Flask(__name__)
    app.secret_key = "test-only"
    app.add_url_rule(
        "/toggle", view_func=auth.toggle_analyzer_mode_session.__wrapped__, methods=["POST"]
    )
    app.add_url_rule("/set/<int:mode>", view_func=settings.set_mode.__wrapped__, methods=["POST"])
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(user="owner", logged_in=True)
    return client


def test_the_apps_own_switch_and_the_settings_route(world, monkeypatch):
    state, told = world
    client = _routes(monkeypatch)
    assert client.post("/toggle", json={"analyze_mode": True}).status_code == 200
    assert client.post("/toggle", json={"analyze_mode": False}).status_code == 200
    assert client.post("/set/1").status_code == 200
    assert _said(told) == [True, False, True]
    assert state["mode"] is True


def test_the_rest_call(world, monkeypatch):
    _state, told = world
    monkeypatch.setattr(analyzer_service, "async_log_order", lambda *said: None)
    monkeypatch.setattr(analyzer_service, "db_session", Mock())
    analyzer_service.db_session.query.return_value.count.return_value = 0
    ok, _answer, status = analyzer_service.toggle_analyzer_mode_with_auth(
        {"mode": True}, "token", "upstox", {"apikey": "k", "mode": True}
    )
    assert (ok, status) == (True, 200)
    assert _said(told) == [True]


def test_a_refused_switch_tells_nobody(world, monkeypatch):
    from utils.keyed_locks import LockBusy

    state, told = world
    client = _routes(monkeypatch)
    assert client.post("/toggle", json={"analyze_mode": "maybe"}).status_code == 400

    def busy(*_args, **_kwargs):
        raise LockBusy("analyze_mode", name="analyzer-mode", timeout=30)

    from blueprints import settings

    monkeypatch.setattr(analyzer_service, "apply_analyze_mode", busy)
    monkeypatch.setattr(settings, "apply_analyze_mode", busy)
    monkeypatch.setattr(analyzer_service, "async_log_order", lambda *said: None)
    assert client.post("/toggle", json={"analyze_mode": True}).status_code == 409
    assert client.post("/set/1").status_code == 409
    assert (
        analyzer_service.toggle_analyzer_mode_with_auth({"mode": True}, "t", "upstox", {})[2] == 409
    )
    assert (told, state["mode"]) == ([], False)


def test_pages_that_cannot_be_told_do_not_undo_the_switch(world, monkeypatch):
    import extensions

    state, _told = world

    def broken(*_said):
        raise RuntimeError("no Socket.IO here")

    monkeypatch.setattr(extensions, "emit_from_any_thread", broken)
    client = _routes(monkeypatch)
    answer = client.post("/toggle", json={"analyze_mode": True})
    assert (answer.status_code, answer.get_json()["data"]["analyze_mode"]) == (200, True)
    assert state["mode"] is True


def test_of_two_switches_at_once_the_later_one_is_told_last(world, monkeypatch):
    """The telling reads the mode and speaks under the switch's own lock, so whatever the order the
    two switches end in, the last word is the mode the app is in."""
    import extensions

    state, told = world
    for turn in range(40):
        told.clear()
        gate = threading.Barrier(2)
        monkeypatch.setattr(extensions, "emit_from_any_thread", lambda *said: told.append(said))

        def switch(to, gate=gate):
            gate.wait(5)
            analyzer_service.apply_analyze_mode(to)
            mode_told.tell_pages()

        both = [threading.Thread(target=switch, args=(to,)) for to in (True, False)]
        for thread in both[:: 1 if turn % 2 else -1]:
            thread.start()
        for thread in both:
            thread.join(10)
        assert _said(told)[-1] is state["mode"]
