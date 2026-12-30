"""What the System page is told of the connection (M17.9, U8): which app holds a sign-in that is
still good, since when, and the last question it was answered. On OpenAlgo's own tables and its
own log format, both throwaway."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from sudarshan.assistant import cutoff, link, policy

NOW = datetime(2026, 12, 23, 5, 0, 0)  # UTC, as OpenAlgo keeps it


@pytest.fixture
def sign_ins(tmp_path, monkeypatch, risk_store):
    """OpenAlgo's OAuth tables in a file of the test's own, with a way to add a sign-in."""
    from sqlalchemy.orm import scoped_session, sessionmaker

    from database import oauth_db
    from database.engine_factory import create_db_engine

    engine = create_db_engine(f"sqlite:///{tmp_path}/oauth.db")
    session = scoped_session(sessionmaker(bind=engine))
    monkeypatch.setattr(oauth_db, "db_session", session)
    # OpenAlgo's own reads go through Base.query (not monkeypatch: it reads what it replaces, and
    # the property cannot be read on a class that is no table)
    theirs = vars(oauth_db.Base)["query"]
    oauth_db.Base.query = session.query_property()
    oauth_db.Base.metadata.create_all(engine)

    def add(name, *, client=None, family="f1", days_ago=0, expires_in=14, **over):
        client = client or f"client-{name}-{family}"
        if session.query(oauth_db.OAuthClient).filter_by(client_id=client).first() is None:
            session.add(oauth_db.OAuthClient(client_id=client, client_name=name, approved=True,
                                             redirect_uris="[]"))  # fmt: skip
        made = datetime.utcnow() - timedelta(days=days_ago)
        session.add(oauth_db.OAuthRefreshToken(
            client_id=client, token_hash=f"{client}{family}{days_ago}", scopes="read:account",
            family_id=family, created_at=made,
            expires_at=datetime.utcnow() + timedelta(days=expires_in), **over))  # fmt: skip
        session.commit()
        session.remove()
        return made

    yield add
    oauth_db.Base.query = theirs
    session.remove()
    engine.dispose()


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_DIR", str(tmp_path))

    def write(*entries):
        with (tmp_path / "mcp.jsonl").open("a", encoding="utf-8") as sink:
            for entry in entries:
                sink.write(entry if isinstance(entry, str) else json.dumps(entry) + "\n")

    return write


def call(tool, minute, outcome="success"):
    return {"ts": f"2026-12-23 05:{minute:02d}:00", "tool": tool, "outcome": outcome,
            "jti": "secret-jti", "client_id": "secret-client", "request_ip": "203.0.113.9"}  # fmt: skip


def test_an_app_with_a_good_sign_in_is_connected_since_its_first_one(sign_ins, log):
    first = sign_ins("Claude", days_ago=3, revoked_at=NOW)  # refreshed since: the family goes on
    sign_ins("Claude", client="client-Claude-f1", days_ago=1)
    log(call("journal_trades", 11), call("get_order_book", 12))
    said = link.state()
    assert said["connected"] is True
    assert said["apps"] == [{"name": "Claude", "since_ms": link._ms(first)}]
    assert said["last_read"] == {
        "at_ms": link._ms(datetime(2026, 12, 23, 5, 12)), "what": "order book",
    }  # fmt: skip
    assert said["reads"] == list(policy.AREAS.values())
    whole = json.dumps(said)
    assert "secret" not in whole and "203.0.113.9" not in whole and "client-" not in whole


@pytest.mark.parametrize(
    "over", [{"revoked_at": NOW}, {"expires_in": -1}], ids=["revoked", "expired"]
)
def test_a_sign_in_that_is_no_longer_good_is_not_connected(sign_ins, log, over):
    sign_ins("Claude", **over)
    said = link.state()
    assert (said["connected"], said["apps"], said["last_read"]) == (False, [], None)


def test_disconnect_leaves_nothing_connected(sign_ins, log):
    sign_ins("Claude")
    sign_ins("Another app", family="f2")
    assert {app["name"] for app in link.state()["apps"]} == {"Claude", "Another app"}
    assert cutoff.end_all_access("test") == {"cutoff": True, "revoked": 2}
    assert link.state()["connected"] is False


def test_a_server_where_it_was_never_switched_on_has_no_table_and_no_log(tmp_path, monkeypatch):
    from sqlalchemy.orm import scoped_session, sessionmaker

    from database import oauth_db
    from database.engine_factory import create_db_engine

    monkeypatch.setenv("LOG_DIR", str(tmp_path / "none"))
    engine = create_db_engine(f"sqlite:///{tmp_path}/empty.db")
    monkeypatch.setattr(oauth_db, "db_session", scoped_session(sessionmaker(bind=engine)))
    said = link.state()
    assert (said["connected"], said["last_read"]) == (False, None)
    engine.dispose()


def test_a_table_that_cannot_be_read_is_not_known_and_never_not_connected(monkeypatch, caplog):
    def broken():
        raise RuntimeError("disk I/O error")

    monkeypatch.setattr(link, "_apps", broken)
    assert link.state()["connected"] is None
    assert "could not be read for the System page" in caplog.text


def test_the_last_read_is_the_last_answered_one_whatever_ends_the_log(log):
    log(
        call("alert_get", 1),
        call("journal_day", 2, "error"),
        call("get_quote", 3, "busy"),
        '{"ts": "2026-12-23 05:0',
    )  # fmt: skip -- a line cut off by a stop
    assert link.last_read()["what"] == "Alerts: explain one alert"


def test_only_the_end_of_a_long_log_is_read(log):
    log(call("alert_get", 1), *[call("get_quote", 2, "error") for _ in range(2_000)])
    assert link.last_read() is None


def test_the_admin_pages_times_say_that_they_are_utc():
    """E75: the page showed an app added at 00:29 IST as added at 6:59 pm the day before."""
    from datetime import datetime
    from types import SimpleNamespace

    from blueprints.admin import _serialize_oauth_client

    at = datetime(2026, 12, 30, 18, 59, 10)
    row = SimpleNamespace(
        client_id="c", client_name="Claude", redirect_uris="[]", scopes_requested="read:market",
        client_secret_hash=None, approved=False, approved_at=None, revoked_at=None, created_at=at,
        last_used_at=at,
    )  # fmt: skip
    said = _serialize_oauth_client(row)
    assert said["created_at"] == said["last_used_at"] == "2026-12-30T18:59:10Z"
    assert said["approved_at"] is said["revoked_at"] is None
