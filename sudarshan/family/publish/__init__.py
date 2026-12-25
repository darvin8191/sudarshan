"""What OpenAlgo publishes for the family view beyond the shared lists (v0.27.0): the publisher's
half of every part the owner switches on for one member.

OpenAlgo's bridge (``blueprints/sudarshan_family.py``) runs this, in the owner's own process; the
family service never imports it (a test holds that), and learns only what a part answers. One
function a part (``PARTS``), called with the request's own fields and a ``Grant``: what OpenAlgo's
note says the owner switched on for that member, and at what level. The rules every part keeps:

* **the note decides**, not the request: a part begins with ``Grant.need``, and one that is not
  switched on for the member raises ``NotShared``, whatever the family service says;
* **named fields only**: an answer is built field by field from what the contract's record names.
  Nothing is passed through whole, so a field added at the source reaches nobody by itself;
* **the money comes off here first**: at the level ``restricted`` a part leaves out its amounts
  before the answer is sealed for the family service, which then masks what it gets again;
* **the member's own privacy too**: a part's figures are cut by what OpenAlgo's own note says the
  member's P&L and Orders choices are (``Grant.hidden``; a member the note does not name is shown
  no figure), by the rule the family service applies again on its own row (``partmask.py``);
* **no broker call and no order**: a part reads OpenAlgo's own records, or asks a SUDARSHAN
  service on this server as the owner's pages do (``ring.py``). The family's data runs on the
  read-only Analytics Token, so none of these ever uses the owner's daily token.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..contract import CATEGORIES


class NotShared(Exception):
    """OpenAlgo's note does not give this part to the member asked about."""


class Unreadable(Exception):
    """The request's fields are not ones the part takes (a fault of the caller)."""


@dataclass(frozen=True)
class Grant:
    """What the note gives one member, unexpired: kind -> {ref: level} (``MEMBER_KINDS``), and
    the privacy categories the note says they are not shown (every one, unless it says otherwise)."""

    member_id: int
    role: str
    kinds: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    hidden: frozenset[str] = frozenset(CATEGORIES)

    def shows(self, category: str) -> bool:
        return category not in self.hidden

    def refs(self, kind: str) -> tuple[str, ...]:
        return tuple(self.kinds.get(kind, {}))

    def need(self, kind: str, ref: str | None = None) -> str:
        """The level the member has ``kind`` at (its ``ref``, or its first); ``NotShared``."""
        found = self.kinds.get(kind, {})
        level = found.get(ref) if ref is not None else next(iter(found.values()), None)
        if level is None:
            raise NotShared(kind)
        return level


Part = Callable[[Mapping[str, Any], Grant], dict[str, Any]]


def parts() -> dict[str, Part]:
    """The contract's ``INTERNAL_PARTS``, each with its function (imported when first asked:
    OpenAlgo's bridge loads no part before one is read)."""
    from . import chain, goals, household, journal, noted, regime, scans, symbols

    return {"symbols": symbols.answer, "chain": chain.answer, "scans": scans.listed,
            "scan": scans.one, "journal": journal.answer, "goals": goals.answer,
            "regime": regime.answer, "household": household.answer,
            "noted": noted.answer}  # fmt: skip
