"""One part of OpenAlgo's, read for a member when a screen asks and kept a few seconds (v0.26.0).

Each member's own: OpenAlgo's note is asked for every one, and what one member was given is never
handed to another. In memory only (Y44), and forgotten the moment that member's switches change, so
that nothing read before a switch went off, or at a higher level, is shown after it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .contract import RING_STATES
from .errors import FamilyError
from .internal_client import InternalClient
from .portfolio_client import Refusal

KEEP_MS = 20_000


def state_of(data: Mapping[str, Any]) -> str:
    return data["state"] if data.get("state") in RING_STATES else "down"


class PartReader:
    """``words``: the sentence (``WORD_KEYS``) for a part OpenAlgo gave no answer for."""

    def __init__(self, client: InternalClient, *, words: str, clock: Callable[[], int]):
        self.client, self.words, self.clock = client, words, clock
        self.reads = 0
        self._kept: dict[tuple[int, str, str], tuple[int, dict[str, Any]]] = {}

    async def read(self, member: Mapping[str, Any], op: str, **fields: Any) -> tuple[int, dict]:
        """When it was read, and OpenAlgo's answer as it came: the caller takes the fields it
        knows. FamilyError ``not_shared``, or ``busy`` in the part's own words."""
        which, now = (int(member["id"]), op, repr(sorted(fields.items()))), self.clock()
        kept = self._kept.get(which)
        if kept is not None and 0 <= now - kept[0] < KEEP_MS:
            return kept
        try:
            data = await self.client.part(op, member, **fields)
        except Refusal as exc:
            if exc.state == "not_shared":
                raise FamilyError("not_shared") from None
            raise FamilyError("busy", self.words) from None
        self.reads += 1
        self._kept[which] = (now, data)
        for old in [k for k, (at, _) in self._kept.items() if now - at >= KEEP_MS]:
            del self._kept[old]
        return now, data

    def forget(self, member_id: int) -> None:
        for which in [w for w in self._kept if w[0] == member_id]:
            del self._kept[which]
