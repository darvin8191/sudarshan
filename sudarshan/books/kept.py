"""What the app notes with an order it leaves waiting in the Action Center (D22, M6.9, v0.28.0).

In Semi-Auto an order that comes by API key waits there for the owner's approval, and OpenAlgo keeps
its body, a JSON text, until then. Approved, it takes the pipe the app is in at that moment. For an
order of the app's own, two things are lost on the way, and both can cost money:

- **the mode it was decided in.** A practice order placed in Analyze mode and approved after a switch
  went to Upstox. An order that named its mode (``expected_mode``) keeps it here, and an approval in
  the other mode sends nothing and leaves it waiting, with a sentence.
- **that it closes a position.** The scalping terminal's Close, Close all and stop send a plain order
  for what is held as they are pressed (``blueprints/scalping._reducing_exit``). Approved later, when
  part of it or all of it was closed another way, that order opened a position the other way round.
  Such an order is kept as a close (``a_close``), and is sized again when it is approved
  (``approved.close``). It keeps its mode whoever asked: a stop's close comes with no request.

The note is one key in the body, ``KEY``, written only for these, so an alert or a script's order is
kept byte for byte as before. It is taken off before the order is sent, and it is never shown as a
field of the order: the Action Center's page is told in words (``shown``).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from sudarshan.books import expected_mode

#: The one key of ours in a waiting order's body.
KEY = "sudarshan"
_DECIDED_IN, _CLOSES = "decided_in", "closes"
#: What makes another waiting order one that closes the same position as a close does.
_SAME_CLOSE = ("exchange", "symbol", "product", "action")

_NAMES = {expected_mode.ANALYZE: "Analyze mode", expected_mode.LIVE: "Live"}


def still_waits(decided_in: str) -> str:
    """Why an approval sent nothing: the order was placed in the other mode."""
    was = _NAMES[decided_in]
    now = _NAMES[
        expected_mode.LIVE if decided_in == expected_mode.ANALYZE else expected_mode.ANALYZE
    ]
    return (
        f"This order was placed in {was}, and the app is in {now} now, so nothing was sent. It "
        f"still waits here: switch to {was} to approve it, or reject it."
    )


#: The mode a close is being sent in, while it is on its way to be kept or placed (``a_close``).
_closing: ContextVar[str | None] = ContextVar("sudarshan_a_close", default=None)


@contextmanager
def a_close(decided_in: str) -> Iterator[None]:
    """The order placed inside closes a position its surface holds, and was sized for ``decided_in``,
    "live" or "analyze": should it have to wait for approval, it is kept as that."""
    token = _closing.set(decided_in)
    try:
        yield
    finally:
        _closing.reset(token)


def noted(order_data: dict[str, Any]) -> dict[str, Any]:
    """``order_data`` as it is kept: with the app's note when it is a close or the request named its
    mode, else as it came."""
    closing = _closing.get()
    decided_in = expected_mode.decided_in() or closing
    if decided_in is None:
        return order_data
    closes = {} if closing is None else {_CLOSES: True}
    return {**order_data, KEY: {_DECIDED_IN: decided_in, **closes}}


@dataclass
class Note:
    """The app's note on one waiting order; empty for every other order."""

    decided_in: str | None = None
    closes: bool = False  # it closes a position: approved, it is sized on what is held then
    _held: Any = field(default=None, repr=False)

    def start(self) -> Note:
        """From here to ``stop`` the order carries the mode it was decided in, so the read that
        picks its pipe refuses it in the other one. Without one, the approval's own stands."""
        if self.decided_in is not None:
            self._held = expected_mode.expecting(self.decided_in)
            self._held.__enter__()
        return self

    def stop(self) -> None:
        if self._held is not None:
            self._held.__exit__(None, None, None)
            self._held = None

    def why_waits(self, response: Any) -> str | None:
        """Why the order still waits when ``response`` refused it for the mode before anything was
        sent (``expected_mode.refusal``); None for any other answer."""
        if not isinstance(response, dict) or response.get(expected_mode.MARK) is not True:
            return None
        return str(response["message"]) if self.decided_in is None else still_waits(self.decided_in)


def taken(order_data: dict[str, Any]) -> tuple[dict[str, Any], Note]:
    """The order as its service takes it, and the note that was with it."""
    note = order_data.get(KEY)
    if not isinstance(note, dict):
        return order_data, Note()
    rest = {key: value for key, value in order_data.items() if key != KEY}
    decided_in = note.get(_DECIDED_IN)
    return rest, Note(
        decided_in if decided_in in _NAMES else None, closes=note.get(_CLOSES) is True
    )


def closes_first(rows: Iterable[Any]) -> list[Any]:
    """The waiting orders as Approve all sends them: the closes before the entries, and otherwise in
    the order they came. The newest goes first there, so an entry of a contract went before an old
    close of it, which then found the entry held and closed that. Any other order on a close's own
    contract and side (an alert's sell, the chart's half) goes before the close: the close is sized
    when its turn comes and sends what is left, and that order, sent after it, opened a position."""

    def read(row: Any) -> tuple[tuple, bool]:
        try:
            order, note = taken(json.loads(row.order_data))
            what = [str(order.get(name) or "").upper() for name in _SAME_CLOSE]
            return tuple(what), note.closes
        except (TypeError, ValueError, AttributeError):  # its own approval says why
            return (), False

    read_as = [(row, *read(row)) for row in rows]
    closed = {what for _row, what, closes in read_as if closes and all(what)}
    turn = sorted(read_as, key=lambda each: 1 if each[2] else 0 if each[1] in closed else 2)
    return [row for row, _what, _closes in turn]


def shown(order_data: dict[str, Any]) -> dict[str, Any]:
    """What the Action Center's page is told of the note, beside the order; empty without one."""
    _order, note = taken(order_data)
    told: dict[str, Any] = {"placed_in": _NAMES[note.decided_in]} if note.decided_in else {}
    return {**told, "closes": True} if note.closes else told
