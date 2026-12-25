"""The sealed route sudarshan-alerts asks (M5.20, N10.4): who may ask, what a question may hold,
and that no page, no nginx request and no viewer reaches it (blueprints/sudarshan_books.py)."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from flask import Flask

import blueprints.sudarshan_books as bridge
from sudarshan.autologin.handoff import NonceBook, seal
from sudarshan.books import leftover_cancel
from sudarshan.vault import ALERTS_API_INFO, BOOKS_LEFTOVER_INFO, fernet_for

PEPPER = "p" * 48
KEY = fernet_for(PEPPER, BOOKS_LEFTOVER_INFO)
URL = "/sudarshan/books/internal/leftover"
QUESTION = {"book": "live", "exchange": "NFO", "symbol": "NIFTY29DEC2625900CE", "orders": ["S"]}


@pytest.fixture
def asked(monkeypatch):
    calls = []

    def handle(*question):
        calls.append(question)
        return {"status": "success", "state": "ready", "results": []}

    monkeypatch.setattr(leftover_cancel, "handle", handle)
    return calls


@pytest.fixture
def client(monkeypatch):
    class _Key:
        @staticmethod
        def get():
            return KEY

    monkeypatch.setattr(bridge, "_leftover_key", _Key)
    monkeypatch.setattr(bridge, "_nonces", NonceBook(100))
    app = Flask(__name__)
    app.register_blueprint(bridge.sudarshan_books_bp)
    return app.test_client()


def test_a_sealed_question_is_answered_once(client, asked):
    blob = seal(KEY, "leftover", **QUESTION)
    answer = client.post(URL, data=blob)
    assert answer.status_code == 200 and answer.get_json()["state"] == "ready"
    assert asked == [("live", "NFO", "NIFTY29DEC2625900CE", ["S"])]
    assert client.post(URL, data=blob).status_code == 403  # the same request a second time
    assert len(asked) == 1


def test_a_sandbox_question_may_name_no_order_a_live_one_never(client, asked):
    sandbox = {**QUESTION, "book": "sandbox", "orders": None}
    assert client.post(URL, data=seal(KEY, "leftover", **sandbox)).status_code == 200
    assert asked[-1] == ("sandbox", "NFO", "NIFTY29DEC2625900CE", None)
    live = {**QUESTION, "orders": None}
    assert client.post(URL, data=seal(KEY, "leftover", **live)).status_code == 400
    assert len(asked) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"book": "both"}, {"book": None}, {"exchange": ""}, {"symbol": 5}, {"symbol": "x" * 65},
        {"orders": []}, {"orders": ["S"] * 51}, {"orders": [1]}, {"orders": "S"}, {"orders": [""]},
    ],
)  # fmt: skip
def test_a_question_that_is_not_one_is_refused(client, asked, change):
    assert client.post(URL, data=seal(KEY, "leftover", **{**QUESTION, **change})).status_code == 400
    assert asked == []


def test_another_key_another_op_or_no_seal_is_refused(client, asked):
    other = fernet_for(PEPPER, ALERTS_API_INFO)
    for blob in (
        seal(other, "leftover", **QUESTION),
        seal(Fernet(Fernet.generate_key()), "leftover", **QUESTION),
        seal(KEY, "push", **QUESTION),
        seal(KEY, "leftover", now=1_000_000, **QUESTION),
        b"{}",
    ):
        assert client.post(URL, data=blob).status_code == 403
    assert asked == []


@pytest.mark.parametrize("header", bridge.FOREIGN_HEADERS)
def test_nothing_from_nginx_or_a_page_is_answered(client, asked, header):
    blob = seal(KEY, "leftover", **QUESTION)
    assert client.post(URL, data=blob, headers={header: "x"}).status_code == 404
    assert asked == []


def test_a_large_body_is_refused_unread_and_a_full_book_is_busy(client, asked, monkeypatch):
    assert client.post(URL, data=b"x" * 17_000).status_code == 413
    monkeypatch.setattr(bridge, "_nonces", NonceBook(1))
    assert client.post(URL, data=seal(KEY, "leftover", **QUESTION)).status_code == 200
    assert client.post(URL, data=seal(KEY, "leftover", **QUESTION)).status_code == 429
    assert len(asked) == 1


def test_a_failure_is_no_answer_never_a_refusal(client, monkeypatch):
    """The service reads a 4xx as "nothing was judged": a break may have come after a cancel."""

    def broke(*question):
        raise RuntimeError("the disk")

    monkeypatch.setattr(leftover_cancel, "handle", broke)
    answer = client.post(URL, data=seal(KEY, "leftover", **QUESTION))
    assert answer.status_code == 500 and "disk" not in answer.get_data(as_text=True)


def test_the_app_registers_it_and_exempts_only_the_sealed_route():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[3] / "app.py").read_text(encoding="utf-8")
    assert "app.register_blueprint(sudarshan_books_bp)" in source
    app = Flask(__name__)
    exempted = []
    app.extensions["csrf"] = type("Csrf", (), {"exempt": staticmethod(exempted.append)})()
    app.register_blueprint(bridge.sudarshan_books_bp)
    assert exempted == [bridge.internal_leftover]
