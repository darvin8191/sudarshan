"""NSE's trading holidays that SUDARSHAN ships for OpenAlgo's market calendar, year by year (M3.7).

OpenAlgo ships 2025 and 2026 (``database/market_calendar_db.py``), and only into an empty calendar.
A year it does not hold has no holidays at all: each weekday of it reads as a trading day for the
sandbox's sessions, the scheduled strategies, the chart's hours and the phone's day line. This
module holds the lists OpenAlgo does not ship yet. ``database.market_calendar_db.init_db`` calls
``add_shipped`` at every start (one marked line), so a new install and one that was seeded before
the list came both get it, and ``upgrade/migrate_nse_holidays_2027.py`` runs the same step on an
upgrade.

The same days reach the ring's own day file, /etc/sudarshan/nse_holidays.txt, through the release's
calendar list (``sudarshan/ops/deploy/nse-calendar.conf``); ``sudarshan/tests/
test_nse_holidays.py`` holds the two lists equal.

2027: NSE's circular NSE/FAOP/78112 of 22 Dec 2026 for the F&O segment. NSE and BSE close cash and
equity derivatives on the same ten weekdays (their announcement of 22 Dec 2026, as the business
press carried it). Holidays on a Saturday or a Sunday close nothing extra and are not listed, as in
OpenAlgo's own lists: 6 Mar, 1 May, 15 Aug, 4 Sep, 2 Oct, 9 Oct, 30 Oct, 14 Nov and 25 Dec.

* **Currency (CDS, BCD)** closes on these days as it does in every list OpenAlgo ships.
* **MCX** had not published its 2027 list on 23 Dec 2026, so a row says nothing about MCX (nor
  about NCO, which OpenAlgo gives MCX's hours). An exchange a holiday does not list keeps its usual
  hours that day, which is how OpenAlgo reads any year it has no list for. MCX's own morning and
  evening closures come with a later release.
* **29 October** (Diwali Laxmi Pujan) is closed all day here. NSE holds a Muhurat session that day
  whose hours it had not announced, and a guess is worse than none: 2026's guessed 18:00 session was
  a 14:20 one. The release that brings the hours turns the day into a special session.

Nothing the owner typed on the Holidays page is changed: a date that has the owner's own entry is
left as it is, and a date taken out after the list came stays out, all ten of them too.

**Whether a year's list has come is stored**, not guessed from the days found (v0.26.0 review 1:
one holiday the owner had typed under the list's own name read as "the list came", and the other
nine were never added). The mark is one row of ``market_holiday_exchanges`` that belongs to no
holiday (``holiday_id`` 0, ``exchange_code`` "LIST2027"): OpenAlgo reads that table only by a
holiday's id, so no page, hour or export sees it, and no table or column is added. It is written
in the transaction that adds the days. Without the mark every listed day with nothing stored is
added; with it, such a day was taken out by the owner and stays out.

**The add is one transaction that checks and inserts** (review 3). On SQLite it opens with
``BEGIN IMMEDIATE``, so the migration and a starting app cannot both find a day missing and both
write it: the second waits for the first (in Python, ``database/__init__.py``), then finds the mark
and the days there. Another database keeps its own transaction rules and is not covered.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text

from utils.logging import get_logger

logger = get_logger(__name__)

#: What an NSE trading holiday closes, as OpenAlgo's own lists write it.
CLOSED = ("NSE", "BSE", "NFO", "BFO", "CDS", "BCD")

#: Each shipped year's weekday holidays, as (day, name).
LISTS: dict[int, tuple[tuple[str, str], ...]] = {
    2027: (
        ("2027-01-26", "Republic Day"),
        ("2027-03-10", "Id-ul-Fitr"),
        ("2027-03-22", "Holi"),
        ("2027-03-26", "Good Friday"),
        ("2027-04-14", "Dr. Baba Saheb Ambedkar Jayanti"),
        ("2027-04-15", "Shri Ram Navami"),
        ("2027-04-19", "Shri Mahavir Jayanti"),
        ("2027-05-17", "Bakri Id"),
        ("2027-06-16", "Muharram"),
        ("2027-10-29", "Diwali Laxmi Pujan (Muhurat session: hours not announced yet)"),
    ),
}

#: The mark that a year's list has come: a row of ``market_holiday_exchanges`` with this
#: ``holiday_id`` (no holiday has it) and ``mark(year)`` as its ``exchange_code`` (10 characters).
MARK_ID = 0


def mark(year: int) -> str:
    return f"LIST{year}"


def came(calendar: Any, year: int) -> bool:
    """Whether the year's list was added to this calendar before (its stored mark)."""
    rows = calendar.HolidayExchange
    return (
        rows.query.filter(rows.holiday_id == MARK_ID, rows.exchange_code == mark(year)).first()
        is not None
    )


#: What ``plan`` says of each day.
ADD, THERE, OWN, REMOVED = "add", "there", "own", "removed"


def entries(year: int) -> list[dict[str, Any]]:
    """The year's holidays in the form OpenAlgo's seed takes (``_add_holiday``)."""
    return [
        {
            "date": day,
            "description": name,
            "holiday_type": "TRADING_HOLIDAY",
            "closed": list(CLOSED),
            "open": [],
        }
        for day, name in LISTS[year]
    ]


def plan(calendar: Any, year: int) -> list[tuple[str, str, str]] | None:
    """What adding the year's list to a stored calendar would do, one (action, day, name) per day.

    ``calendar`` is the ``database.market_calendar_db`` module. The actions: ``add`` (nothing is
    stored for the day and the list has not come before), ``there`` (the list's own entry is, or
    one the owner typed in the same words), ``own`` (the owner's entry for that day, left alone)
    and ``removed`` (the list came before, which its stored mark says, and this day was taken out
    on the Holidays page since: it stays out). None when no calendar is stored at all: OpenAlgo
    seeds its own years into an empty table only, so this list must not be the first to go in."""
    if calendar.Holiday.query.first() is None:
        return None
    stored: dict[str, set[str]] = {}
    for row in calendar.Holiday.query.filter(
        calendar.Holiday.holiday_date.between(date(year, 1, 1), date(year, 12, 31))
    ):
        stored.setdefault(row.holiday_date.isoformat(), set()).add(row.description)
    missing = REMOVED if came(calendar, year) else ADD
    steps = []
    for day, name in LISTS[year]:
        if day in stored:
            action = THERE if name in stored[day] else OWN
        else:
            action = missing
        steps.append((action, day, name))
    return steps


def add(calendar: Any, year: int) -> list[tuple[str, str, str]] | None:
    """Add the year's list where ``plan`` says so and store its mark, in one transaction that
    checks and inserts: all of it or none, and never a day twice from two starters.

    Returns the plan it applied; None when no calendar is stored or the change could not be made
    (the detail is in the error log, and the next start tries again)."""
    session = calendar.db_session
    try:
        steps = plan(calendar, year)
        if steps is None or came(calendar, year):  # every later start: no lock is taken
            return steps
        session.rollback()  # only reads so far; the lock must be what opens the transaction
        if session.get_bind().dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))  # the write lock, before the check
        steps = plan(calendar, year)
        if steps is None or came(calendar, year):  # another starter wrote it while this one waited
            session.rollback()
            return steps
        adding = {day for action, day, _name in steps if action == ADD}
        for entry in entries(year):
            if entry["date"] in adding:
                calendar._add_holiday(entry, year)
        session.add(
            calendar.HolidayExchange(holiday_id=MARK_ID, exchange_code=mark(year), is_open=False)
        )
        session.commit()
        calendar.clear_market_calendar_cache()
        logger.info(f"Market Calendar DB: added {len(adding)} NSE trading holiday(s) of {year}")
        return steps
    except Exception:
        session.rollback()
        logger.exception(f"Market Calendar DB: could not add NSE's trading holidays of {year}")
        return None


def add_shipped() -> None:
    """Every year's list, at OpenAlgo's start (``database.market_calendar_db.init_db``)."""
    from database import market_calendar_db as calendar

    for year in LISTS:
        add(calendar, year)


__all__ = ["ADD", "CLOSED", "LISTS", "MARK_ID", "OWN", "REMOVED", "THERE", "add", "add_shipped",
           "came", "entries", "mark", "plan"]  # fmt: skip
