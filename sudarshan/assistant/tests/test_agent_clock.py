"""OpenAlgo's agent clock runs only once the Agent page is set up (M17.9, v0.26.0)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from flask import Blueprint, Flask, Response
from sqlalchemy.orm import scoped_session, sessionmaker

from sudarshan.assistant import agent_clock

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """An app with one of the agent's pages and one other, an empty agent store, and a clock
    that only counts its starts."""
    from database import agent_db
    from database.engine_factory import create_db_engine
    from services.agent import clock

    engine = create_db_engine(f"sqlite:///{tmp_path / 'agent.db'}")
    session = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
    monkeypatch.setattr(agent_db, "engine", engine)
    monkeypatch.setattr(agent_db, "db_session", session)
    agent_db.Base.metadata.create_all(engine)

    started: list[tuple] = []

    def start(app, start_turn, engine_of):
        started.append((app, start_turn, engine_of))
        return True

    monkeypatch.setattr(clock, "start", start)
    monkeypatch.setattr(agent_clock, "_held", None)

    app = Flask("agent-clock")
    agent, other = Blueprint("agent_bp", __name__), Blueprint("orders_bp", __name__)
    agent.add_url_rule("/agent/api/status", view_func=lambda: "{}", endpoint="status")
    agent.add_url_rule(
        "/agent/api/chat", view_func=lambda: Response(iter(["data: x\n\n"])), endpoint="chat"
    )
    other.add_url_rule("/orders", view_func=lambda: "{}", endpoint="orders")
    app.register_blueprint(agent)
    app.register_blueprint(other)
    app.after_request(agent_clock.after_request)
    app.teardown_appcontext(lambda exc: session.remove())
    desk = type("Desk", (), {})()
    desk.app, desk.client, desk.db, desk.started = app, app.test_client(), agent_db, started
    yield desk
    session.remove()
    engine.dispose()


#: A value for each kind of column a row cannot do without.
SAMPLE = {
    str: "x",
    int: 1,
    float: 1.0,
    bool: True,
    dict: {},
    datetime: datetime(2026, 12, 23, 9, 0),
}


def _add(desk, table: str) -> None:
    """One row of an agent table, with only the columns it cannot do without."""
    model = getattr(desk.db, table)
    needed = {
        column.name: SAMPLE[column.type.python_type]
        for column in model.__table__.columns
        if not (column.nullable or column.default is not None)
        and not (column.primary_key and column.type.python_type is int)
    }
    desk.db.db_session.add(model(**needed))
    desk.db.db_session.commit()
    desk.db.db_session.remove()


def test_it_does_not_run_on_an_install_that_never_set_the_agent_up(desk):
    assert agent_clock.start_once_set_up(desk.app, "turn", "engine") is False
    for path in ("/agent/api/status", "/orders", "/agent/api/chat"):
        assert desk.client.get(path).status_code == 200
    assert desk.started == []


def test_it_runs_from_the_start_when_the_agent_is_set_up(desk):
    _add(desk, "AgProviderModel")
    assert agent_clock.start_once_set_up(desk.app, "turn", "engine") is True
    desk.client.get("/agent/api/status")
    assert desk.started == [(desk.app, "turn", "engine")]


def test_adding_a_model_starts_it_without_a_restart(desk):
    agent_clock.start_once_set_up(desk.app, "turn", "engine")
    _add(desk, "AgProviderModel")
    desk.client.get("/orders")  # not one of the agent's pages: it is not asked there
    desk.client.get("/agent/api/chat").get_data()  # an answer still being written
    assert desk.started == []
    for _ in range(3):
        desk.client.get("/agent/api/status")
    assert desk.started == [(desk.app, "turn", "engine")]


@pytest.mark.parametrize(
    "table", ["AgEngine", "AgRoutine", "AgRoutineRun", "AgWatch", "AgCheckBack"]
)
def test_anything_the_clock_would_start_counts_as_set_up(desk, table):
    """A routine on a server whose last model was taken away still runs: its code needs none."""
    assert agent_clock.start_once_set_up(desk.app, "turn", "engine") is False
    _add(desk, table)
    desk.client.get("/agent/api/status")
    assert len(desk.started) == 1


def test_tables_that_cannot_be_read_start_it(desk):
    """One failed read must not silence a routine the owner made."""
    desk.db.Base.metadata.drop_all(desk.db.engine)
    assert agent_clock.start_once_set_up(desk.app, "turn", "engine") is True
    assert len(desk.started) == 1


def test_a_clock_that_cannot_start_does_not_spoil_the_page(desk, monkeypatch):
    from services.agent import clock

    def broken(*args):
        raise RuntimeError("no thread (simulated)")

    agent_clock.start_once_set_up(desk.app, "turn", "engine")
    _add(desk, "AgProviderModel")
    monkeypatch.setattr(clock, "start", broken)
    assert desk.client.get("/agent/api/status").status_code == 200


def test_the_app_starts_the_clock_only_through_this():
    source = (REPO / "app.py").read_text(encoding="utf-8")
    assert "app.after_request(sudarshan_agent_clock.after_request)" in source
    assert "agent_clock.start_once_set_up(app, start_unattended_turn, background_engine)" in source
    assert "agent_clock.start(" not in source and "import clock as agent_clock" not in source
