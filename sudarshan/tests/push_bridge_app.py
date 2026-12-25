"""A minimal OpenAlgo app for the Phone notifications bridge (D13), and a stand-in for its service.

The app has the real blueprint, CSRF, the limiter and OpenAlgo's user table (the owner check reads
it; the users are journal_bridge_app's). The service is signals_bridge_app's fake on 127.0.0.1 with
this service's own key: it opens every request with the real ``PUSH_API_INFO`` key and
``open_sealed`` (60 s, once, the op in the path must be the op inside), records it, and answers as
the test says. Every name and key is a fake.
"""

from __future__ import annotations

import os

from flask import Flask
from flask_wtf.csrf import CSRFProtect, generate_csrf
from journal_bridge_app import OWNER, VIEWER, csrf_headers, login_session, reset_users
from signals_bridge_app import FakeSignals

import blueprints.sudarshan_push as bp_module
from database import auth_db, user_db
from limiter import limiter
from sudarshan.push.owner import contract
from sudarshan.vault import PUSH_API_INFO, fernet_for

__all__ = ["OWNER", "VIEWER", "FakePush", "csrf_headers", "login_session", "make_app",
           "reset_users"]  # fmt: skip


def make_app(*, rate_limits: bool = False) -> Flask:
    app = Flask("sudarshan-push-bridge-tests")
    app.secret_key = "test-only-secret-key-" + "3" * 32  # pragma: allowlist secret
    app.config.update(
        TESTING=True, WTF_CSRF_ENABLED=True, WTF_CSRF_TIME_LIMIT=None, RATELIMIT_ENABLED=rate_limits
    )
    app.csrf = CSRFProtect(app)
    limiter.init_app(app)
    if rate_limits:
        limiter.reset()
    app.register_blueprint(bp_module.sudarshan_push_bp)

    @app.route("/csrf-token-for-tests")
    def csrf_token_for_tests():
        return {"csrf_token": generate_csrf()}

    @app.teardown_appcontext
    def remove_sessions(exception=None):
        user_db.db_session.remove()
        auth_db.db_session.remove()  # read once a minute: when were the sessions ended

    return app


class FakePush(FakeSignals):
    """sudarshan-push's local API as the bridge meets it (FakeSignals with this service's key)."""

    def __init__(self):
        super().__init__()
        self.fernet = fernet_for(os.environ["API_KEY_PEPPER"], PUSH_API_INFO)
        self.health = (200, {"service": contract.SERVICE, "state": "running", "push": "on"})
