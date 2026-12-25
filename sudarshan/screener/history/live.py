"""What a run's source asks of the book (runtime.LiveSource, check.ReplaySource): one instrument's
day and week candles with the days before today in front. Pure over what it is given."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from sudarshan.alerts.market.sessions import epoch_ms, key_day, segment_of
from sudarshan.screener.types import DAY, NO_EXCHANGE_DAY, WEEK, Plan, Series, Why

from .book import CLOSE_MIN, Book, Joined, Today
from .figures import monday


def reads_past(plan: Plan) -> bool:
    """Whether a line of the plan, or its rank, reads a day before today or a week."""
    return plan.need.get(DAY, 0) > 1 or WEEK in plan.need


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
    grid = market.sessions.get(segment_of(key))
    known = len(day) and not int(day.flags[-1]) & NO_EXCHANGE_DAY
    now = Today(
        market.today, market.previous, boundary,
        week_end(market.today, tuple(ahead[:AHEAD]), grid.end if grid is not None else boundary),
        cp, int(day.o[-1]) if known else None, events or (),
    )  # fmt: skip
    return book.join(key, day, now)


__all__ = ["join", "reads_past", "week_end"]
