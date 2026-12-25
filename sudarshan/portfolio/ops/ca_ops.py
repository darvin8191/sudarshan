"""Corporate actions, expected dividends and the calendar (phase P7, lane C: M7.13, M7.29, M7.36).

Owner ops (none is a family or a journal op), each behind ``SUDARSHAN_PORTFOLIO_INSIGHTS``
(``ops.switched``), and ``ex_dates``, the screener purpose's one read (M9.13): public ex-dates for
its "days to ex-date" line, behind the same switch. ``ca_list`` shows Upstox's events with the owner's decisions and the bonuses
and splits waiting for his one tap; ``ca_decide`` is that tap. Neither reads Upstox by itself: the
events come from the nightly read (``corpactions.py``), except one instrument a minute that the
owner asks to be read again (``isin``). Nothing here writes a ledger: a tab gets a split or a bonus
through the entry form, and ``ca_decide`` only records that it did. ``ca_join`` is his answer on
a share whose ISIN changed in a split (``joins.py``): the same share, or not.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from .. import corpactions, dividends, joins, lotcheck
from ..core.days import add_days, day_of_instant, financial_year, from_date, is_day, to_date
from ..core.kinds import CALENDAR_NEXT_DAYS, CALENDAR_PAST_DAYS
from ..errors import ApiError
from . import op
from .common import OWNER, answer, maybe_whole, need, whole

ASK = "The request was incomplete. Reload the page."


def _span(message, today: int) -> tuple[int, int]:
    """The days asked for; without them the calendar's reach back and on."""
    start = message.get("from") or add_days(today, -CALENDAR_PAST_DAYS)
    end = message.get("to") or add_days(today, CALENDAR_NEXT_DAYS)
    if not is_day(start) or not is_day(end) or start > end:
        raise ApiError(400, "bad_request", ASK)
    return start, end


def _scope(message) -> str | None:
    scope = message.get("scope")
    if scope is not None and not (isinstance(scope, str) and 0 < len(scope) <= 24):
        raise ApiError(400, "bad_request", ASK)
    return scope


def _held_now(ctx) -> list[dict[str, Any]]:
    return corpactions.ensure(ctx)._held_now()


@op("ca_list")
async def ca_list(ctx, message):
    store, now = need(ctx), ctx.clock()
    today = day_of_instant(now)
    start, end = _span(message, today)
    scope, held = _scope(message), _held_now(ctx)
    isin = message.get("isin")
    if isinstance(isin, str):  # the owner opened one instrument: read it again, once a minute
        await corpactions.ensure(ctx).read_now(isin, now)
    return await answer(
        lambda: store.read(
            OWNER,
            lambda tx: corpactions.listing(
                tx, today, scope=scope, from_day=start, to_day=end, held_now=held, now=now
            ),
        )
    )


@op("ca_decide")
async def ca_decide(ctx, message):
    store, now = need(ctx), ctx.clock()
    event_id = whole(message, "id")
    args = {key: message.get(key) for key in ("scope", "state", "ratio_num", "ratio_den",
                                              "version", "request_id")}  # fmt: skip
    keep = ("id", "event_id", "scope", "state", "ratio_num", "ratio_den", "activity_id", "version")
    return await answer(
        lambda: store.write(
            OWNER, lambda tx: corpactions.decide(tx, event_id, args, day_of_instant(now), now)
        ),
        lambda row: {key: row[key] for key in keep},
    )


JOIN_KEYS = ("id", "event_id", "old_isin", "new_isin", "state", "version")


@op("ca_join")
async def ca_join(ctx, message):
    store, now = need(ctx), ctx.clock()
    today, event_id = day_of_instant(now), whole(message, "id")
    args = {key: message.get(key) for key in ("old_isin", "new_isin", "state", "version",
                                              "request_id")}  # fmt: skip

    def run(tx):
        return joins.decide(tx, event_id, args, today, now, lotcheck.TaxLots(tx, today, now))

    return await answer(
        lambda: store.write(OWNER, run), lambda row: {key: row[key] for key in JOIN_KEYS}
    )


@op("dividends")
async def dividends_year(ctx, message):
    """The lines are brought up to date first (``dividends.sync``): a closing record or an event
    that arrived since the nightly read is counted the moment the owner looks."""
    store, now = need(ctx), ctx.clock()
    today = day_of_instant(now)
    fy, member = maybe_whole(message, "fy"), maybe_whole(message, "member")
    fy = financial_year(today) if fy is None else fy
    if not 2000 <= fy <= financial_year(today):
        raise ApiError(400, "bad_request", ASK)

    held, previous = _held_now(ctx), _previous_day(ctx)

    def run(tx):
        dividends.sync(tx, today, now, held)
        who = dividends.owner_member(tx) if member is None else member
        return dividends.report(tx, fy, who, now, held, previous)

    return await answer(lambda: store.write(OWNER, run))


def _previous_day(ctx) -> Callable[[int], int | None] | None:
    """The trading day before a day, by the exchange's calendar (review L4); None without one."""
    calendar = ctx.ensure_calendar() if hasattr(ctx, "ensure_calendar") else None
    if calendar is None:
        return None

    def previous(day: int) -> int | None:
        when = to_date(day)
        for _ in range(14):
            when -= timedelta(days=1)
            if calendar.is_trading_day(when):
                return from_date(when)
        return None

    return previous


@op("dividend_set")
async def dividend_set(ctx, message):
    store, now = need(ctx), ctx.clock()
    line_id = whole(message, "id")
    args = {key: message.get(key) for key in ("state", "credited_paise", "tds_paise",
                                              "credited_day", "version")}  # fmt: skip
    return await answer(
        lambda: store.write(
            OWNER, lambda tx: dividends.set_line(tx, line_id, args, day_of_instant(now), now)
        )
    )


@op("calendar")
async def calendar(ctx, message):
    store, now = need(ctx), ctx.clock()
    today = day_of_instant(now)
    start, end = _span(message, today)
    held = _held_now(ctx)
    return await answer(
        lambda: store.read(OWNER, lambda tx: dividends.calendar(tx, today, start, end, held))
    )


@op("ex_dates")
async def ex_dates(ctx, message):
    """The screener's read, under its own purpose (M9.13): from the store alone, never Upstox."""
    store, today = need(ctx), day_of_instant(ctx.clock())
    return await answer(lambda: store.read(OWNER, lambda tx: corpactions.ex_dates(tx, today)))
