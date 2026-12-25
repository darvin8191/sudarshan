"""The mode an order was decided in, checked where it takes its pipe (D22, v0.27.0).

Live and Analyze can be switched from another device, or another tab, between the moment the
app looked and the moment the order goes. An order request from the app may therefore carry
``expected_mode``, "analyze" or "live": the mode on the screen that sent it. The server compares
it with the platform's mode in the very statement that chooses the sandbox or the broker, and
refuses when they differ, with a sentence. Nothing is sent, nowhere.

- A request without the field behaves exactly as before. Outside platforms (TradingView,
  Amibroker, the SDK) never send it, and nothing here reads the toggle for them.
- The field is taken off the request body by ``from_request`` on the route, before any schema
  sees it, and kept for the length of that request only: a context variable, which is one
  request's own under eventlet (a green thread), under gthread (a pool thread that outlives the
  request, so it is reset when the view returns) and on the development server.
- ``refusal(analyze)`` is called with the value the caller is about to branch on, never with a
  read of its own: no second read can disagree with the check.
- A value that is neither word is refused too: an order that says it was decided somewhere, and
  not where, is not sent on a guess.

Where it is asked (v0.28.0: everywhere an order, a cancel or a change of the app's own pages takes
its pipe): in each order service, on the read that picks the sandbox or the broker (place, smart,
basket, split, modify, cancel, Cancel all, Exit all, a GTT's place, change and cancel), and in
``blueprints/orders.close_position`` (the app's Exit). Options orders in slices and legs are refused
whole before the first (``refused_now``), and each slice and leg is asked again on its own read.
Which routes take the field off the body is held to one list by a test
(``tests/test_books_named_routes.py``); on any other route it is a field like any it does not know.

An order that has to wait for approval (Semi-Auto) is asked at the door, before it is kept: one
decided in the other mode is not left waiting in this one. Approving it is a press of its own, on
the Action Center's page, which names the mode on that page.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Any

FIELD = "expected_mode"
ANALYZE = "analyze"
LIVE = "live"

SWITCHED_TO_LIVE = "The app was switched to Live meanwhile. Nothing was sent."
SWITCHED_TO_ANALYZE = "The app was switched to Analyze mode meanwhile. Nothing was sent."
NOT_UNDERSTOOD = (
    "This order did not say clearly whether it was meant for Live or for Analyze mode. "
    "Nothing was sent. Reload the app, then press again."
)

#: Marks an answer of ``refusal``, for the app: it takes the server's mode from ``platform_mode``
#: (not ``mode``, which the phone reads as "this answer is the sandbox's").
MARK = "mode_changed"
#: Not 409: the phone reads a 409 on an exit as "an earlier exit for it is still being placed" and
#: holds the row (`frontend/src/sudarshan/books/sendOutcome.ts`, stillPlacing). Nothing was placed
#: here, so the row must be free at once: 412, the condition the order was sent on no longer holds.
STATUS = 412

Answer = tuple[bool, dict[str, Any], int]

_UNSAID = object()
_expected: ContextVar[Any] = ContextVar("sudarshan_expected_mode", default=None)


def _word(value: object) -> object:
    """The word a request named, None when it named none, or ``_UNSAID`` for anything else."""
    if value is None:
        return None
    return value if isinstance(value, str) and value in (ANALYZE, LIVE) else _UNSAID


@contextmanager
def expecting(value: object) -> Iterator[None]:
    """Hold ``value`` as the mode the orders placed inside were decided in."""
    token = _expected.set(_word(value))
    try:
        yield
    finally:
        _expected.reset(token)


def from_request(view: Callable[..., Any]) -> Callable[..., Any]:
    """A route whose JSON body may carry ``expected_mode``: taken off the body and held while the
    view runs. A body that is not an object, or has no such field, changes nothing."""

    @wraps(view)
    def held(*args: Any, **kwargs: Any) -> Any:
        from flask import request

        body = request.get_json(silent=True)
        value = body.pop(FIELD, None) if isinstance(body, dict) else None
        with expecting(value):
            return view(*args, **kwargs)

    return held


def named() -> bool:
    """Whether this request named the mode it was decided in: only the app's own screens do
    (``from_request``), so it also tells an order of theirs from the scalping terminal's."""
    return _expected.get() is not None


def decided_in() -> str | None:
    """The mode this request named, when it is one of the two words; else None."""
    expected = _expected.get()
    return expected if expected in (ANALYZE, LIVE) else None


def refused_now() -> Answer | None:
    """``refusal`` before there is a pipe to pick: for an order about to be kept for approval, or one
    sent in several parts. Reads the toggle only for a request that named its mode; the read that
    picks the pipe still asks for itself."""
    if not named():
        return None
    from database.settings_db import get_analyze_mode

    return refusal(get_analyze_mode())


def marks(response: object) -> dict[str, Any]:
    """What a refusal of this module's tells the app beside its sentence, for an answer that sums up
    several orders; empty for any other response."""
    if not isinstance(response, dict) or response.get(MARK) is not True:
        return {}
    return {MARK: True, "platform_mode": response.get("platform_mode")}


def refusal(analyze: object) -> Answer | None:
    """Why the order of this request may not take the pipe ``analyze`` names, or None when it may.

    Args:
        analyze: The value the caller branches on next: truthy for the sandbox, falsy for the
            broker.

    Returns:
        None for a request that carried no ``expected_mode`` or whose mode is the pipe's;
        otherwise ``(False, {"status": "error", "message": <sentence>, "mode_changed": True,
        "platform_mode": <the platform's>}, 412)``.
    """
    expected = _expected.get()
    if expected is None:
        return None
    now = ANALYZE if analyze else LIVE
    if expected == now:
        return None
    if expected is _UNSAID:
        message = NOT_UNDERSTOOD
    else:
        message = SWITCHED_TO_ANALYZE if analyze else SWITCHED_TO_LIVE
    return False, {"status": "error", "message": message, MARK: True, "platform_mode": now}, STATUS
