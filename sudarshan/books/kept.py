"""What the app notes with an order it leaves waiting in the Action Center (D22, M6.9, v0.28.0).

In Semi-Auto an order that comes by API key waits there for the owner's approval, and OpenAlgo keeps
its body, a JSON text, until then. Approved, it takes the pipe the app is in at that moment. For an
order the app's own pages sent, two things are lost on the way, and both can cost money:

- **the mode it was decided in.** A practice order placed in Analyze mode and approved after a switch
  went to Upstox. An order that named its mode (``expected_mode``) keeps it here, and an approval in
  the other mode sends nothing and leaves it waiting, with a sentence.

The note is one key in the body, ``KEY``, written only for a request that named its mode, so an alert
or a script's order is kept byte for byte as before. It is taken off before the order is sent, and
it is never shown as a field of the order: the Action Center's page is told in words (``shown``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sudarshan.books import expected_mode

#: The one key of ours in a waiting order's body.
KEY = "sudarshan"
_DECIDED_IN = "decided_in"

_NAMES = {expected_mode.ANALYZE: "Analyze mode", expected_mode.LIVE: "Live"}


def still_waits(decided_in: str) -> str:
    """Why an approval sent nothing: the order was placed in the other mode."""
    was = _NAMES[decided_in]
    now = _NAMES[expected_mode.LIVE if decided_in == expected_mode.ANALYZE else expected_mode.ANALYZE]
    return (
        f"This order was placed in {was}, and the app is in {now} now, so nothing was sent. It "
        f"still waits here: switch to {was} to approve it, or reject it."
    )


def noted(order_data: dict[str, Any]) -> dict[str, Any]:
    """``order_data`` as it is kept: with the app's note when the request named its mode, else as
    it came."""
    decided_in = expected_mode.decided_in()
    if decided_in is None:
        return order_data
    return {**order_data, KEY: {_DECIDED_IN: decided_in}}


@dataclass
class Note:
    """The app's note on one waiting order; empty for every other order."""

    decided_in: str | None = None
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
    return rest, Note(decided_in if decided_in in _NAMES else None)


def shown(order_data: dict[str, Any]) -> dict[str, Any]:
    """What the Action Center's page is told of the note, beside the order; empty without one."""
    _order, note = taken(order_data)
    return {"placed_in": _NAMES[note.decided_in]} if note.decided_in else {}
