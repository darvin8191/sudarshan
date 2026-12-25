"""A minimal OpenAlgo app for the server watch's bridge (M5.20), a stand-in for sudarshan-bracket,
and a stand-in for what ``sudarshan.bracket.sender`` reads and sends.

The app has the real blueprint, CSRF, the limiter and OpenAlgo's user table. The service is
``signals_bridge_app.FakeSignals`` under this service's own key: it opens every request with
``open_sealed`` (60 s, once, the op in the path must be the op inside), records it, and answers as
the test says. Every name and key is a fake.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from flask import Flask
from flask_wtf.csrf import CSRFProtect, generate_csrf
from signals_bridge_app import (
    OWNER,
    VIEWER,
    FakeSignals,
    csrf_headers,
    login_session,
    reset_users,
)
from werkzeug.serving import make_server

import blueprints.sudarshan_bracket as bp_module
from database import auth_db, user_db
from limiter import limiter
from sudarshan.bracket import contract as c
from sudarshan.vault import BRACKET_API_INFO, fernet_for

__all__ = ["OWNER", "VIEWER", "FakeSender", "FakeWatch", "Listening", "csrf_headers",
           "login_session", "make_app", "reset_users"]  # fmt: skip

SESSION = {"day": "2026-12-23", "start_ms": 1, "end_ms": 2, "next_start_ms": 3, "last": False,
           "stopped": False}  # fmt: skip
FACTS = {"held": 65, "average": 110.0, "price": 112.0, "busy": None, "elsewhere": {},
         "working": "", "key": "NSE_FO|1001", "lot": 65, "tick": 0.05,
         "session": SESSION}  # fmt: skip


def make_app(*, rate_limits: bool = False) -> Flask:
    app = Flask("sudarshan-bracket-bridge-tests")
    app.secret_key = "test-only-secret-key-" + "2" * 32  # pragma: allowlist secret
    app.config.update(
        TESTING=True, WTF_CSRF_ENABLED=True, WTF_CSRF_TIME_LIMIT=None, RATELIMIT_ENABLED=rate_limits
    )
    app.csrf = CSRFProtect(app)
    limiter.init_app(app)
    if rate_limits:
        limiter.reset()
    app.register_blueprint(bp_module.sudarshan_bracket_bp)

    @app.route("/csrf-token-for-tests")
    def csrf_token_for_tests():
        return {"csrf_token": generate_csrf()}

    @app.teardown_appcontext
    def remove_sessions(exception=None):
        user_db.db_session.remove()
        auth_db.db_session.remove()  # read once a minute: when were the sessions ended

    return app


class FakeWatch(FakeSignals):
    """sudarshan-bracket's local API as the bridge meets it."""

    def __init__(self) -> None:
        super().__init__()
        self.fernet = fernet_for(os.environ["API_KEY_PEPPER"], BRACKET_API_INFO)


class FakeSender:
    """``sudarshan.bracket.sender`` as the routes use it: what was asked, and set answers."""

    def __init__(self) -> None:
        self.facts: Any = dict(FACTS)
        self.outcome = "ok"
        self.known: Any = {"key": "NSE_FO|1001"}
        self.exit_answer: Any = {"outcome": c.SENT, "stage": "on", "quantity": 65}
        self.breaks = False
        self.looked: list[tuple[str, list[dict]]] = []
        self.exits: list[tuple[dict, int, int, float]] = []

    def look(self, book: str, asked: list[dict], now_ms: Any = None) -> dict:
        self.looked.append((book, asked))
        answer = {"outcome": self.outcome, "stage": "on"}
        return (
            answer if self.outcome != "ok" else {**answer, "positions": [self.facts] * len(asked)}
        )

    def instrument(self, exchange: str, symbol: str, now_ms: int) -> Any:
        return self.known

    def exit_position(self, ask: dict, quantity: int, lot: int, price: float) -> dict:
        self.exits.append((ask, quantity, lot, price))
        if self.breaks:
            raise RuntimeError("a failure no one planned for")
        return self.exit_answer

    def ready(self) -> dict:
        return {"outcome": "ok", "stage": "on", "logged_in": True}


class Listening:
    """The app on a real port of 127.0.0.1, for the service's half of the conversation."""

    def __init__(self, app: Flask):
        self.server = make_server("127.0.0.1", 0, app, threaded=True)
        self.thread = threading.Thread(target=self.server.serve_forever, name="openalgo-test")
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> Listening:
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.thread.join(5)
        self.server.server_close()
