"""What a run's source asks of the book (runtime.LiveSource, check.ReplaySource): one instrument's
day and week candles with the days before today in front, and its candles of 15 minutes and the
sizes made of them with those of earlier days in front. Pure over what it is given."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from sudarshan.alerts.market.clock import Pause
from sudarshan.alerts.market.sessions import Session, epoch_ms, key_day, segment_of
from sudarshan.screener.catalog import KEPT
from sudarshan.screener.types import DAY, NO_EXCHANGE_DAY, PAST_DAYS, TF, WEEK, Plan, Series, Why

from .book import CLOSE_MIN, UNSEEN, Book, Joined, Today
from .figures import monday
from .m15 import TFS


def reads_past(plan: Plan) -> bool:
    """Whether a line of the plan, or its rank, reads a day before today or a week."""
    return plan.need.get(DAY, 0) > 1 or WEEK in plan.need


def sizes_15(plan: Plan) -> tuple[int, ...]:
    """The candle sizes of the plan's lines that the 15-minute candles of earlier days carry on."""
    return tuple(tf for tf in TFS if tf in plan.need)


#: Sessions looked at for the end of a week: seven days and one of the next week.
AHEAD = 8


@lru_cache(maxsize=8)
def week_end(session: int, ahead: tuple[int, ...], closes: int) -> int:
    """When the last session of ``session``'s week ends (epoch ms). ``ahead``: the sessions from
    ``session`` on; ``closes``: when today's own ends. The same for every instrument of a run."""
    this_week, last = monday(session), session
    for later in ahead:
        if monday(later) != this_week:
            break
        last = max(last, later)
    return closes if last == session else epoch_ms(key_day(last), CLOSE_MIN)


def _today(
    key: str,
    day: Series,
    market: Any,
    ahead: Sequence[int],
    boundary: int,
    cp: int | None,
    events: Sequence[tuple[str, int]] | None,
) -> Today:
    grid = market.sessions.get(segment_of(key))
    known = len(day) and not int(day.flags[-1]) & NO_EXCHANGE_DAY
    return Today(
        market.today, market.previous, boundary,
        week_end(market.today, tuple(ahead[:AHEAD]), grid.end if grid is not None else boundary),
        cp, int(day.o[-1]) if known else None, events or (),
    )  # fmt: skip


def join(
    book: Book,
    key: str,
    day: Series,
    market: Any,
    ahead: Sequence[int],
    boundary: int,
    cp: int | None,
    events: Sequence[tuple[str, int]] | None,
) -> Joined | Why:
    """``day``: today's own day candle at the boundary, as the bars give it (none: not traded)."""
    return book.join(key, day, _today(key, day, market, ahead, boundary, cp, events))


def unseen_candle(
    pauses: Sequence[Pause], tf: int, grid: Session, boundary: int
) -> tuple[int, int] | None:
    """The first stretch of today nobody watched that holds a whole candle of ``tf`` minutes closed
    by the boundary: (its start, its end), pauses that meet taken as one; None when there is none.

    With such a candle missing, the ones of earlier days are no longer the ones before today's: a
    cross of 10:45 in a share first followed at 11:00 would be told at 12:30 as a new one. A stretch
    inside one candle leaves that candle there, marked (UNVERIFIED)."""
    size, met = tf * 60_000, []
    for pause in sorted(pauses, key=lambda p: p.start):
        start = max(pause.start, grid.start)
        end = min(grid.end if pause.end is None else pause.end, grid.end, boundary)
        if met and start <= met[-1][1]:
            met[-1][1] = max(met[-1][1], end)
        elif start < end:
            met.append([start, end])
    for start, end in met:
        first = grid.start + -(-(start - grid.start) // size) * size
        if first < end and min(first + size, grid.end) <= end:
            return start, end
    return None


def join_15(
    book: Book,
    key: str,
    series: Mapping[TF, Series],
    day: Series,
    market: Any,
    ahead: Sequence[int],
    boundary: int,
    cp: int | None,
    events: Sequence[tuple[str, int]] | None,
    *,
    needs: Mapping[TF, int],
    holds: Callable[[int], int | None],
    pauses: Sequence[Pause] = (),
) -> dict[TF, Series] | Why:
    """Today's candles of each size in ``series`` with those of earlier days in front. Where these
    cannot be used, today's own stand alone when they can still be enough for ``needs`` (``holds``:
    how many of a size one session gives), else the reason. ``pauses``: the stretches of today the
    instrument was not watched, its own and everybody's (``unseen_candle``)."""
    now, out = _today(key, day, market, ahead, boundary, cp, events), {}
    grid = market.sessions.get(segment_of(key)) if pauses else None
    for tf, today in series.items():
        gap = unseen_candle(pauses, tf, grid, boundary) if grid is not None else None
        if gap is None:
            found = book.m15(key, tf, today, now, KEPT[tf])
        else:
            found = Why(PAST_DAYS, (UNSEEN, *gap))
        if isinstance(found, Why):
            most = holds(tf)
            if most is not None and needs.get(tf, 0) > most:
                return found
            found = today
        out[tf] = found
    return out


__all__ = ["TFS", "join", "join_15", "reads_past", "sizes_15", "unseen_candle", "week_end"]
