"""OpenAlgo's real app in a throwaway instance, for test_assistant_instance.py (A5).

gunicorn loads this module as the server loads ``app:app``, under eventlet or gthread. The network
guard is up and proven before anything of the app is imported (``instance_guard.py``); every
database and folder is inside the instance's own temporary folder, or the G5 probe's loader, which
builds the app from app.py's own ``create_app``, refuses to go on. It is in Analyze mode with a
broker session that is a made-up word, so an order could reach the sandbox's tables at the most;
the test counts them. The order-update stream and every start-up thread stay off.

Three routes of its own, for the test only: a signed-in session, what the instance holds, and a
sign-in for an app with the right to trade, which no route of the real app gives.
"""

from __future__ import annotations

from sudarshan.assistant.tests import instance_guard

instance_guard.start()  # before any other import

import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *args, **kwargs: False  # never an operator's .env
dotenv.main.load_dotenv = dotenv.load_dotenv

from sudarshan.family.tests import g5_probe  # noqa: E402

HERE = Path.cwd().resolve()
g5_probe.refuse_unless_isolated(HERE)
if not os.environ.get("SUDARSHAN_RISK_DB", "").startswith(f"{HERE}/"):
    raise SystemExit("SUDARSHAN_RISK_DB does not point into this folder: refusing to run")

OWNER, STRANGER = g5_probe.OWNER, g5_probe.NOT_THE_OWNER
API_KEY = "throwaway-openalgo-key-0123456789"  # pragma: allowlist secret


def _build():
    from flask import jsonify, request, session

    module = g5_probe.load_app_module()
    g5_probe.stub_start_up(module)
    app = g5_probe.build_app(module, react=False)
    g5_probe.create_tables(module, app)

    @app.route("/__test__/session/<who>")
    def test_session(who):
        """The session OpenAlgo's login leaves."""
        session.clear()
        session.update(user=OWNER if who == "owner" else STRANGER, logged_in=True,
                       login_time=g5_probe.ist_now(), broker="upstox")  # fmt: skip
        return jsonify(ok=True)

    @app.route("/__test__/holds")
    def test_holds():
        """The instance as it stands: files it holds open, every order it has kept, what
        OpenAlgo's log of API calls names (it is called ``order_logs`` and keeps some reads too),
        and who sees a request first. The log of requests writes its lines one after another on a
        thread of its own, behind the answers: it is waited for, or its open database is counted."""
        from sqlalchemy import create_engine, inspect, text

        from utils.traffic_logger import _traffic_log_executor

        _traffic_log_executor.submit(int).result(60)
        orders, called = {}, []
        for name in ("DATABASE_URL", "SANDBOX_DATABASE_URL", "LOGS_DATABASE_URL"):
            engine = create_engine(os.environ[name])
            with engine.connect() as link:
                for table in inspect(engine).get_table_names():
                    if table == "order_logs":
                        rows = link.execute(text("SELECT DISTINCT api_type FROM order_logs"))
                        called = sorted(rows.scalars())
                    elif "order" in table or "trade" in table or "analyzer_logs" in table:
                        count = link.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar()  # noqa: S608
                        orders[table] = count
            engine.dispose()
        return jsonify(orders=orders, called=called, fds=len(os.listdir("/proc/self/fd")),
                       outermost=type(app.wsgi_app).__name__)  # fmt: skip

    @app.route("/__test__/token")
    def test_token():
        """An access token signed with the server's own key for any scope asked: what somebody
        would hold if every lock before the list had failed."""
        from utils.oauth_tokens import issue_access_token

        token, _ttl, _jti = issue_access_token(
            user_id=1, client_id="forged", scope=request.args["scope"]
        )
        return jsonify(token=token)

    with app.app_context():
        import database.cache_invalidation as bus
        from database import auth_db, settings_db

        bus.publish_all_cache_invalidation = lambda *args, **kwargs: True
        g5_probe.add_owner()
        auth_db.upsert_api_key(OWNER, API_KEY)
        auth_db.upsert_auth(OWNER, "throwaway-broker-token", "upstox")
        settings_db.set_analyze_mode(True)
        for held in (auth_db, settings_db):
            held.db_session.remove()
    app.db_ready.set()
    return app


app = _build()
(HERE / "ready.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
