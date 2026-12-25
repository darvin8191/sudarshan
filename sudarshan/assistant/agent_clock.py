"""OpenAlgo's agent clock runs only once the Agent page is set up (M17.9).

``services/agent/clock.py`` (OpenAlgo 2.0.4) is a loop for the life of the process: every 15 seconds
it reads the agent's tables for price watches, check-backs and routines that have come due, and it
looks on the server for coding-agent programs it could run. SUDARSHAN does not use the page, and an
owner who never set it up owes the clock nothing, so there it is not started. It starts:

- with the app, when the agent is set up (``set_up``);
- after the first request of the agent's own pages that finds it set up, so adding a model or
  bringing an agent file needs no restart.

Once started it runs as upstream's does. When the tables cannot be read it starts too: a routine
the owner made must not stay silent because of one failed read.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from flask import request

from utils.logging import get_logger

logger = get_logger(__name__)

#: Starts the clock with what app.py gave it. None once it was started, and before the app was.
_held: Callable[[], Any] | None = None


def set_up() -> bool:
    """Whether the agent has a model or an engine saved, or anything the clock would start."""
    from database import agent_db as db

    marks = (
        db.AgProviderModel.id,
        db.AgEngine.kind,
        db.AgRoutine.id,
        db.AgRoutineRun.id,
        db.AgWatch.id,
        db.AgCheckBack.id,
    )
    try:
        return any(db.db_session.query(mark).first() is not None for mark in marks)
    except Exception:
        db.db_session.rollback()
        logger.exception("Could not read whether the agent is set up, so its clock starts")
        return True


def start_once_set_up(app: Any, start_turn: Any, engine_of: Any) -> bool:
    """``app.py``'s call: start the clock now, or hold its start until the agent is set up."""
    global _held
    from services.agent import clock
    from utils.db_sessions import session_cleanup

    _held = lambda: clock.start(app, start_turn, engine_of)  # noqa: E731
    with app.app_context(), session_cleanup():
        if set_up():
            return _begin()
    logger.info("The agent is not set up, so its clock is not running")
    return False


def _begin() -> bool:
    """Start a held clock. ``clock.start`` itself runs once in a process, whoever asks."""
    global _held
    begin, _held = _held, None
    return begin is not None and bool(begin())


def after_request(response: Any) -> Any:
    """After a request of the agent's own pages: start a held clock if the agent is now set up."""
    if _held is None or not (request.blueprint or "").startswith("agent_"):
        return response
    # A chat's answer is still being written: its turn needs no clock, the next request asks.
    if response.is_streamed:
        return response
    try:
        if set_up():
            _begin()
    except Exception:
        logger.exception("Could not start the agent clock")
    return response
