"""One part of OpenAlgo's, read for a member when a screen asks and kept a few seconds (v0.27.0).

Each member's own: OpenAlgo's note is asked for every one, and what one member was given is never
handed to another. In memory only (Y44), and forgotten the moment that member's switches change, so
that nothing read before a switch went off, or at a higher level, is shown after it.

**Each member at their own pace** (``Pace``). OpenAlgo's sealed door counts what it is asked, so a
read that is not answered from what is kept is first counted against the member it is for, here,
before anything is asked or kept for it: ``READS_A_MINUTE`` for the parts read this way together.
A member past it is told to wait in words, and no other member's screen is held back by it.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

from .contract import RING_STATES
from .errors import FamilyError
from .internal_client import InternalClient
from .portfolio_client import Refusal

KEEP_MS = 20_000
#: The reads one member's screens may cost OpenAlgo in a minute, for every part read here together.
READS_A_MINUTE = 30


class Pace:
    """At most ``most`` a minute for each member, counted apart: one member's count never touches
    another's. ``take`` counts one or raises ``busy`` in ``words``; a member who is refused is not
    counted again, so waiting a minute is enough."""

    def __init__(self, most: int, words: str, *, monotonic: Callable[[], float] = time.monotonic):
        self.most, self.words, self.mono = most, words, monotonic
        self._asked: dict[int, deque[float]] = {}

    def take(self, member_id: int) -> None:
        now = self.mono()
        for other in [
            m for m, asked in self._asked.items() if not asked or now - asked[-1] >= 60.0
        ]:
            del self._asked[other]  # a member who left costs nothing to keep
        asked = self._asked.setdefault(member_id, deque())
        while asked and now - asked[0] >= 60.0:
            asked.popleft()
        if len(asked) >= self.most:
            raise FamilyError("busy", self.words)
        asked.append(now)


def state_of(data: Mapping[str, Any]) -> str:
    return data["state"] if data.get("state") in RING_STATES else "down"


class PartReader:
    """``words``: the sentence (``WORD_KEYS``) for a part OpenAlgo gave no answer for."""

    def __init__(self, client: InternalClient, *, words: str, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.client, self.words, self.clock = client, words, clock
        self.pace = pace if pace is not None else Pace(READS_A_MINUTE, "part_busy")
        self.reads = 0
        self._kept: dict[tuple[int, str, str], tuple[int, dict[str, Any]]] = {}

    async def read(self, member: Mapping[str, Any], op: str, **fields: Any) -> tuple[int, dict]:
        """When it was read, and OpenAlgo's answer as it came: the caller takes the fields it
        knows. FamilyError ``not_shared``, or ``busy`` in the part's own words."""
        which, now = (int(member["id"]), op, repr(sorted(fields.items()))), self.clock()
        kept = self._kept.get(which)
        if kept is not None and 0 <= now - kept[0] < KEEP_MS:
            return kept
        self.pace.take(which[0])  # before OpenAlgo is asked, and before anything is kept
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


class Noted:
    """OpenAlgo's half of a switch whose part reads nothing else of OpenAlgo's (the chart, a
    member's own list): the part ``noted`` answers only while OpenAlgo's own note holds that switch
    for that member. Asked as any part is (kept ``KEEP_MS``, the member's pace, forgotten when
    their switches change), so a row in family.db alone opens nothing."""

    def __init__(self, client: InternalClient, *, words: str, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words=words, clock=clock, pace=pace)

    async def need(self, member: Mapping[str, Any], kind: str, ref: str) -> None:
        """FamilyError ``not_shared`` when the note does not hold it, ``busy`` when OpenAlgo gave
        no answer: either way nothing is shown."""
        await self.reader.read(member, "noted", kind=kind, ref=ref)

    def forget(self, member_id: int) -> None:
        self.reader.forget(member_id)
