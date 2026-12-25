"""What one answer means for one instrument: its read after it, and the days that take the place of
the ones held. Pure: the reader asks, this decides, the store keeps both in one transaction.

- An answer that is less than what is held (it begins later, ends earlier, or is empty) is a part:
  the days held stay, and the instrument is asked again. The same part again half a day later
  (CUT_TRIES) is taken as all the history there is. An answer of as many days as are ever kept
  (KEEP_SESSIONS) is whole wherever it begins: after two weeks without a read the newest 620
  sessions begin later than the 620 held, and nothing is missing from them.
- An answer without the session asked for: a share that trades every session, or an index, waits
  for Upstox to publish it (LATE). Another share, once Upstox had the night to publish, did not
  trade that day, and its history is complete.
  Late and none are told apart by the session and the hour. In the evening every answer without
  the session is late. After the night (a final slot) a share or an index that trades every
  session still is, on an ordinary session: it has a candle of every one, so the days held end
  before it until Upstox gives it. On a special session (slots.special: a weekend or a holiday
  opened for its own window) Upstox may give a day candle for the index and none for a share:
  once the leading index's days hold that session, a share without it has none, and is complete.
- An answer that has it: complete, on the footing basis.py finds.
- A try that failed is counted; the next one waits longer (RETRY_MIN), and an instrument Upstox
  does not know is asked again half a day later.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from typing import NamedTuple

from . import basis
from .days import KEEP_SESSIONS, Day, shorter
from .governor import REFUSED as UNKNOWN_THERE
from .rows import EMPTY, FAILED, OK, REFUSED, WAITING, Read
from .slots import EVENING, MORNING, Slot

#: Why a try gave nothing new, besides the governor's kinds (governor.py): a part of the history;
#: Upstox did not have the session yet.
CUT, LATE = "cut", "late"
MIN_MS = 60_000
#: Minutes to the next try after the first failure in a row, the second, and every later one.
RETRY_MIN = (5, 15, 60)
#: After this long an instrument Upstox does not know, or has no candle of, is asked again: an
#: evening's in the next morning's slot, a morning's in the evening's.
HALF_DAY_MS = 12 * 60 * MIN_MS
#: A part that comes this often (the last one half a day after the others) is all there is.
CUT_TRIES = 4
#: Minutes until a session Upstox had not published yet is asked for again, by slot.
LATE_MIN = {EVENING: 120, MORNING: 20}
LATE_CLOSED_MIN = 120


class Settled(NamedTuple):
    read: Read
    #: What takes the place of the days held; None: they stay.
    days: tuple[Day, ...] | None


def failed(read: Read, kind: str, now: int) -> Read:
    """The read after a try that gave nothing: the days held stay as they are."""
    tries = read.tries + 1 if read.trouble == kind else 1
    if kind == UNKNOWN_THERE or (kind == CUT and tries >= CUT_TRIES - 1):
        wait = HALF_DAY_MS
    else:
        wait = RETRY_MIN[min(tries, len(RETRY_MIN)) - 1] * MIN_MS
    state = REFUSED if kind == UNKNOWN_THERE else FAILED
    return read.with_(state=state, trouble=kind, tries=tries, next_at=now + wait, updated_at=now)


def late_ms(slot: Slot) -> int:
    return LATE_MIN.get(slot.kind, LATE_CLOSED_MIN) * MIN_MS


def answered(
    read: Read,
    held: Sequence[Day],
    got: Sequence[Day],
    *,
    slot: Slot,
    asked_from: int,
    steady: bool,
    index: bool,
    sessions: Sequence[int],
    now: int,
    special: bool = False,
) -> Settled:
    """The read after an answer. ``asked_from``: the first day asked for (YYYYMMDD); ``steady``: the
    instrument trades every session (an index, a share with derivatives); ``sessions``: the
    index's sessions, ascending; ``special``: the session asked for is a special one
    (slots.special)."""
    if not got and not held:
        return Settled(
            read.with_(state=EMPTY, trouble=None, tries=0, next_at=now + HALF_DAY_MS,
                       read_at=now, updated_at=now), None,
        )  # fmt: skip
    parts = read.tries if read.trouble == CUT else 0
    if not got or (held and parts + 1 < CUT_TRIES and _is_part(got, held, asked_from)):
        return Settled(failed(read, CUT, now), None)

    moved = basis.rebased(held, got, read.old_shares_to)
    start, why = basis.whole_from(got, index=index, sessions=sessions if steady else ())
    seen, close = read.seen_session, read.seen_close
    if seen is not None:
        # with no close seen (the ex-date known from the portfolio alone), only a history that
        # moved under the days held shows that it was adjusted
        if close is None:
            fine = moved.prices
        else:
            # the answer agrees with the close seen that day, or runs on across the day unbroken:
            # the two closes only differed, and nothing is held against the earlier days for it
            fine = basis.footing_of(got, seen, close) is None or basis.unbroken(got, seen)
        if fine:
            seen = close = None
        elif start is None or start < seen:
            start, why = seen, basis.SPLIT

    last = got[-1].session
    # Upstox had the night: what is not there now is not late (the module notes)
    none = slot.final and (not steady or (special and _holds(sessions, slot.target)))
    here = last >= slot.target or none
    known = last if steady else max(last, read.complete_to)
    return Settled(
        read.with_(
            state=OK if here else WAITING,
            why=why,
            trouble=None if here else LATE,
            complete_to=slot.target if here else known,
            usable_from=start,
            old_shares_to=moved.old_shares_to,
            seen_session=seen,
            seen_close=close,
            tries=0,
            next_at=0 if here else now + late_ms(slot),
            read_at=now,
            updated_at=now,
        ),
        tuple(got),
    )


def _holds(sessions: Sequence[int], session: int) -> bool:
    at = bisect_left(sessions, session)
    return at < len(sessions) and sessions[at] == session


def _is_part(got: Sequence[Day], held: Sequence[Day], asked_from: int) -> bool:
    if got[-1].session < held[-1].session:
        return True
    if len(got) >= KEEP_SESSIONS:
        return False  # all that is ever kept: it begins later only because time has passed
    return shorter(got, max(held[0].session, asked_from))


__all__ = ["CUT", "CUT_TRIES", "LATE", "Settled", "answered", "failed", "late_ms"]
