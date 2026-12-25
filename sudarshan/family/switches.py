"""What the owner switched on for one member beyond the books (M8.15; every later part rests on it).

A part is off for a member until the owner turns it on for that member on their card (the Family
page). Each switch is one row of family.db's ``share``: its kind and refs are the contract's
``MEMBER_KINDS``, it names one member (never a role and never every member: what one member is
given never reaches another by a change of role), it may end by itself, and its level says how
much: ``restricted`` is the part without its money or its amounts, ``view`` is all of it.

**Twice, as every read is.** The owner's op passes through OpenAlgo, which keeps a note of its own
of every switch the service confirmed (``blueprints/sudarshan_family.py``) and answers a part only
on that note. This service then asks its own rows again before anything leaves for the phone. So
neither a row written here alone nor a note left behind alone shows a member anything.

``Switches`` reads the store for a page's request (always the rows of that moment) and keeps the
last answer for the socket, which asks without waiting. A kept switch still ends at its own time
(``run`` looks every few seconds, so an open screen lets its symbols go though nobody asked for
anything), and after any change of a share every kept member is read again at once.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from typing import Any

from .contract import LIMITS, MEMBER_KINDS, switch_ref_ok
from .errors import FamilyError, Invalid, StoreError

log = logging.getLogger("sudarshan.family")

#: How often the kept switches are looked at for one that has ended.
LOOK_S = 5.0
#: kind -> ref -> (level, when it ends or None)
Rows = dict[str, dict[str, tuple[str, int | None]]]


def check(kind: str, ref: Any, level: Any, member_id: Any, role: Any) -> None:
    """Refuse a switch the contract does not allow, naming the field at fault."""
    if not switch_ref_ok(kind, ref):
        raise Invalid(field="ref")
    if level not in MEMBER_KINDS[kind][1]:
        raise Invalid(field="level")
    if member_id is None or role is not None:
        raise Invalid("one_member", field="member_id")


#: The kinds with a switch for each thing the owner keeps: the most one member is given, and why not.
MOST = {"scan": ("member_scans", "scan_full"), "goal": ("member_goals", "goal_full")}


def room(tx: Any, kind: str, ref: str, member_id: int) -> None:
    """Refuse one scan or one goal more than a member may be given."""
    if kind in MOST and tx.row("share", kind=kind, ref=ref, member_id=member_id) is None:
        most, words = MOST[kind]
        if tx.count("share", kind=kind, member_id=member_id) >= LIMITS[most]:
            raise FamilyError("limit", words)


def rows_of(tx: Any, member_id: int) -> Rows:
    """The member's switches as stored, with when each ends."""
    out: Rows = {}
    for row in tx.rows("share", "id", member_id=member_id):
        if row["kind"] in MEMBER_KINDS and switch_ref_ok(row["kind"], row["ref"]):
            out.setdefault(row["kind"], {})[row["ref"]] = (row["level"], row["expires_at"])
    return out


def live(rows: Rows, now: int) -> dict[str, dict[str, str]]:
    """kind -> {ref: level} of the switches that have not ended."""
    out: dict[str, dict[str, str]] = {}
    for kind, refs in rows.items():
        found = {ref: level for ref, (level, until) in refs.items() if until is None or until > now}
        if found:
            out[kind] = found
    return out


def shows_of(found: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    """The contract's ``Shows``: which of the switched parts the phone's menu lists."""
    return {
        "own_list": "own_list" in found,
        "chart": "chart" in found,
        "chain": [ref for ref in MEMBER_KINDS["chain"][0] if ref in found.get("chain", {})],
        "scans": "scan" in found,
        "journal": {"restricted": "counts", "view": "money"}.get(
            found.get("journal", {}).get("trades", ""), "none"
        ),
        "goals": "goal" in found,
        "regime": "regime" in found,
        "household": "household" in found,
    }


class Switches:
    """The members' switches, from the service's one event loop."""

    def __init__(self, store: Any, *, clock: Callable[[], int]):
        self.store, self.clock = store, clock
        self._rows: dict[int, Rows] = {}
        self._told: dict[int, dict[str, dict[str, str]]] = {}
        #: Called with a member id when what is switched on for them is no longer what it was.
        self.on_change: list[Callable[[int], None]] = []

    async def read(self, member_id: int) -> dict[str, dict[str, str]]:
        """The member's switches as the store has them now (a page's request)."""
        self._rows[member_id] = await self.store.read(lambda tx: rows_of(tx, member_id))
        return self._look(member_id)

    async def need(self, member_id: int, kind: str, ref: str | None = None) -> str:
        """The level the member is given of ``kind`` (its ``ref``, or its first); FamilyError
        ``not_shared`` when it is not switched on for them."""
        found = (await self.read(member_id)).get(kind, {})
        level = found.get(ref) if ref is not None else next(iter(found.values()), None)
        if level is None:
            raise FamilyError("not_shared")
        return level

    def kept(self, member_id: int) -> dict[str, dict[str, str]]:
        """The switches as last read, less those that have ended since; nothing before a read."""
        rows = self._rows.get(member_id)
        return live(rows, self.clock()) if rows is not None else {}

    def on(self, member_id: int, kind: str) -> bool:
        return kind in self.kept(member_id)

    def known(self, member_id: int) -> bool:
        return member_id in self._rows

    async def changed(self) -> None:
        """A share was set or removed: every kept member's switches are read again now."""
        for member_id in list(self._rows):
            try:
                await self.read(member_id)
            except StoreError as exc:
                # Less, never more: what cannot be read again is treated as switched off.
                # Kept as "nothing on", not as unknown: a socket lets go only on an answer.
                log.error("a member's switches could not be read (%s)", exc.cause)
                self._rows[member_id] = {}
                self._told[member_id] = {}
                self._tell(member_id)

    async def run(self) -> None:
        """A switch with an end is off from that moment: every few seconds the kept members are
        looked at, and what depends on one that ended is told."""
        while True:
            await asyncio.sleep(LOOK_S)
            for member_id in list(self._rows):
                self._look(member_id)

    def _look(self, member_id: int) -> dict[str, dict[str, str]]:
        """What is switched on for the member now; the hooks hear of a difference."""
        now_on, before = self.kept(member_id), self._told.get(member_id)
        self._told[member_id] = now_on
        if before is not None and before != now_on:
            self._tell(member_id)
        return now_on

    def _tell(self, member_id: int) -> None:
        for hook in list(self.on_change):
            try:
                hook(member_id)
            except Exception:
                log.exception("a change of a member's switches could not be passed on")
