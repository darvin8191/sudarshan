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
left as it is, and a date taken out after the list came stays out.
"""

from __future__ import annotations

from datetime import date
from typing import Any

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
    stored for the day), ``there`` (the list's own entry is), ``own`` (the owner's entry for that
    day, left alone) and ``removed`` (the list came before, which its other days show, and this one
    was taken out on the Holidays page since: it stays out). None when no calendar is stored at
    all: OpenAlgo seeds its own years into an empty table only, so this list must not be the first
    to go in."""
    if calendar.Holiday.query.first() is None:
        return None
    stored: dict[str, set[str]] = {}
    for row in calendar.Holiday.query.filter(
        calendar.Holiday.holiday_date.between(date(year, 1, 1), date(year, 12, 31))
    ):
        stored.setdefault(row.holiday_date.isoformat(), set()).add(row.description)
    came = any(name in stored.get(day, ()) for day, name in LISTS[year])
    steps = []
    for day, name in LISTS[year]:
        if day in stored:
            action = THERE if name in stored[day] else OWN
        else:
            action = REMOVED if came else ADD
        steps.append((action, day, name))
    return steps


def add(calendar: Any, year: int) -> list[tuple[str, str, str]] | None:
    """Add the year's list where ``plan`` says so, in one transaction: all of it or none.

    Returns the plan it applied; None when no calendar is stored or the change could not be made
    (the detail is in the error log, and the next start tries again)."""
    try:
        steps = plan(calendar, year)
        adding = {day for action, day, _name in steps or () if action == ADD}
        if not adding:
            return steps
        for entry in entries(year):
            if entry["date"] in adding:
                calendar._add_holiday(entry, year)
        calendar.db_session.commit()
        calendar.clear_market_calendar_cache()
        logger.info(f"Market Calendar DB: added {len(adding)} NSE trading holiday(s) of {year}")
        return steps
    except Exception:
        calendar.db_session.rollback()
        logger.exception(f"Market Calendar DB: could not add NSE's trading holidays of {year}")
        return None


def add_shipped() -> None:
    """Every year's list, at OpenAlgo's start (``database.market_calendar_db.init_db``)."""
    from database import market_calendar_db as calendar

    for year in LISTS:
        add(calendar, year)


__all__ = ["ADD", "CLOSED", "LISTS", "OWN", "REMOVED", "THERE", "add", "add_shipped", "entries",
           "plan"]  # fmt: skip
