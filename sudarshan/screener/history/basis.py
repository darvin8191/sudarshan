"""A split, a bonus and the days before it: which earlier days stand on today's footing. Pure.

A share that splits one into ten opens at a tenth of yesterday's close. Read against days from
before the split, every "crossed below its 50-day average" is false, and every "volume twice its
average" is too. So an earlier day is used only while it is known to be on today's footing, and is
unknown otherwise ("Not checked"), never compared all the same. The checks, each on its own
evidence:

1. ``whole_from``: inside one answer, a jump of more than JUMP between one session's close and the
   next one's open, or a hole (more than HOLE_DAYS, or HOLE_SESSIONS of the index's own sessions
   for a share that trades in every one): the days before it are not used. It finds a split
   Upstox's history was not adjusted for, whenever it was. (An index does not split and India VIX
   does jump: indices are asked for holes only.)
2. ``moved_today``: during the day, the exchange's own previous close (the feed's ``cp``, which
   carries the adjustment from the ex-date's first frame) against the last stored close, and the
   day's open against it by the rule of 1. When they differ the stored days are not used that day.
3. ``footing_of``: after that day, a new answer must agree with the previous close seen then, or
   the days before the ex-date stay unknown. ``unbroken``: unless the answer's own days run on
   across that day (its open within TOLERANCE of the close before it). Then the two closes only
   differed (a last trade against the exchange's official close in a thin share), nothing changed
   the share's footing, and what was seen that day is dropped.
4. ``rebased``: an answer whose closes differ from the stored ones on the same sessions was
   adjusted since. If its volumes were not adjusted with it, the volumes up to the last session
   before the ex-date count the old shares, so they stay unknown (``old_shares_to``) until an
   answer brings them along.

The tolerance is 2%: far under the smallest bonus (one for twenty moves the price 4.8%), well over
what separates a last trade from the official close. A dividend moves neither side and nothing here.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from typing import NamedTuple

from sudarshan.alerts.market.sessions import key_day

from .days import Day

#: A close and the next open further apart than this, in percent of the close, are on two
#: footings: a one for one bonus halves the price, a one for two takes a third off it.
JUMP_DOWN, JUMP_UP = 72, 140
#: No run of holidays is this long: a longer hole is a suspension, or a lost part of the answer.
HOLE_DAYS = 14
#: A share that trades every session missing this many of them in a row has lost a part of its
#: history. (One or two may be a special session Upstox gives for the index alone.)
HOLE_SESSIONS = 3
#: Two closes within this many percent of each other are the same close.
TOLERANCE = 2
#: How many of the latest sessions both answers hold are compared for their volumes.
COMPARED = 20
#: Why the earlier days of an instrument are not used (``day_read.why``).
HOLE, JUMP, SPLIT = "hole", "jump", "split"


def same_close(a: int, b: int, percent: int = TOLERANCE) -> bool:
    return abs(a - b) * 100 <= percent * max(a, b)


def jumped(close: int, opened: int) -> bool:
    return not close * JUMP_DOWN <= opened * 100 <= close * JUMP_UP


def _missing(sessions: Sequence[int], after: int, before: int) -> int:
    """How many of ``sessions`` lie between two of them."""
    return bisect_left(sessions, before) - bisect_left(sessions, after + 1)


def whole_from(
    days: Sequence[Day], *, index: bool, sessions: Sequence[int] = ()
) -> tuple[int | None, str | None]:
    """(the first session on the last one's footing, why the ones before it are not used); None,
    None when every day is. ``sessions``: the index's, for a share that trades in every one."""
    for at in range(len(days) - 1, 0, -1):
        before, day = days[at - 1], days[at]
        if (key_day(day.session) - key_day(before.session)).days > HOLE_DAYS:
            return day.session, HOLE
        if sessions and _missing(sessions, before.session, day.session) >= HOLE_SESSIONS:
            return day.session, HOLE
        if not index and jumped(before.c, day.o):
            return day.session, JUMP
    return None, None


def moved_today(close: int, previous: int | None, opened: int | None) -> bool:
    """Whether today's price stands on another footing than the last stored ``close``:
    ``previous`` is the exchange's previous close, ``opened`` the day's open, None when not known."""
    if previous and not same_close(close, previous):
        return True
    return bool(opened) and jumped(close, opened)


def footing_of(days: Sequence[Day], seen_session: int, seen_close: int) -> int | None:
    """After an ex-date ``seen_session``, on which the exchange's previous close was
    ``seen_close``: None when ``days`` agree with it now, else the session the usable days start
    from. Days that do not reach back past it have nothing to disagree with."""
    before = [day for day in days if day.session < seen_session]
    if not before or same_close(before[-1].c, seen_close):
        return None
    return seen_session


def unbroken(days: Sequence[Day], seen_session: int) -> bool:
    """Whether ``days`` run on across ``seen_session`` on one footing: the open of that session
    (or of the first one after it) is the close before it, within TOLERANCE. The evidence that a
    previous close which did not match the stored one was no split, bonus or rights: any of those
    moves the open by at least 4.8% of that close. False when ``days`` do not hold both sides."""
    before = [day for day in days if day.session < seen_session]
    after = [day for day in days if day.session >= seen_session]
    return bool(before and after) and same_close(before[-1].c, after[0].o)


class Rebased(NamedTuple):
    """What an answer changed about the sessions already held."""

    #: Closes of the same sessions differ: the history was adjusted since.
    prices: bool
    #: The last session whose volume still counts the old shares; None: none does.
    old_shares_to: int | None


def rebased(old: Sequence[Day], new: Sequence[Day], old_shares_to: int | None = None) -> Rebased:
    """``new`` against the days held (``old``) on the sessions both have; ``old_shares_to`` is what
    is known of the held volumes."""
    fresh = {day.session: day for day in new}
    both = [(day, fresh[day.session]) for day in old if day.session in fresh]
    moved = [(a, b) for a, b in both if not same_close(a.c, b.c)]
    # an adjustment moves every day before the ex-date; a day or two put right is not one
    before = [a for a, _ in both if moved and a.session <= moved[-1][0].session]
    if moved and len(moved) * 2 > len(before):
        return Rebased(True, old_shares_to if _followed(moved) else moved[-1][0].session)
    if old_shares_to is None:
        return Rebased(False, None)
    before = [(a, b) for a, b in both if a.session <= old_shares_to]
    return Rebased(False, old_shares_to if _same_volumes(before) else None)


def _sums(pairs) -> tuple[int, int]:
    pairs = pairs[-COMPARED:]
    return sum(a.v for a, _ in pairs), sum(b.v for _, b in pairs)


def _same_volumes(pairs) -> bool:
    held, given = _sums(pairs)
    return held == given or (held > 0 and given > 0 and same_close(held, given))


def _followed(moved) -> bool:
    """Whether the volumes moved the other way with the prices (price down to a half, volume up to
    double), so that price times volume stayed. An index has none, which is neither here nor there."""
    held, given = _sums(moved)
    if held == given == 0:
        return True
    if not held or not given:
        return False
    pairs = moved[-COMPARED:]
    before, after = sum(a.c for a, _ in pairs), sum(b.c for _, b in pairs)
    return same_close(held * before, given * after)


__all__ = [
    "HOLE", "JUMP", "SPLIT", "Rebased", "footing_of", "moved_today", "rebased", "unbroken",
    "whole_from",
]  # fmt: skip
