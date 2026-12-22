#!/usr/bin/env python3
"""Add NSE's 2027 trading holidays to a stored market calendar (SUDARSHAN M3.7).

OpenAlgo seeds its holidays into an empty calendar only, so an installed server
holds the years it was seeded with and nothing for 2027: every weekday of that
year would read as a trading day. NSE published the list on 22 December 2026
(circular NSE/FAOP/78112). Ten weekdays are closed for cash, equity derivatives
and currency:

    26 Jan  Republic Day           15 Apr  Shri Ram Navami
    10 Mar  Id-ul-Fitr             19 Apr  Shri Mahavir Jayanti
    22 Mar  Holi                   17 May  Bakri Id
    26 Mar  Good Friday            16 Jun  Muharram
    14 Apr  Dr. Ambedkar Jayanti   29 Oct  Diwali Laxmi Pujan

29 October also holds a Muhurat session whose hours are not announced yet; a
later release adds them. MCX's own 2027 list was not published either, so these
entries say nothing about MCX and it keeps its usual hours in the calendar.

Only a date with no entry gets one. A date the owner entered on the Holidays
page stays as he wrote it, and one he removed after the list came stays
removed. The app adds the same list at startup (sudarshan/nse_holidays.py), so
this script is for upgrades and for looking with --status.

Idempotent, and safe to re-run.

Usage:
    cd upgrade
    uv run migrate_nse_holidays_2027.py
    uv run migrate_nse_holidays_2027.py --status
"""

import argparse
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, PROJECT_ROOT)
# Register the app's SQLite pragmas on this process's engines, so a migration
# waits the same 15s for a write lock the running app does instead of the
# sqlite3 default of 5s (GitHub issue #1726).
import _pragmas  # noqa: F401,E402

YEAR = 2027
MCX_NOTE = (
    "  MCX's own 2027 list is not published yet: it keeps its usual hours",
    "  on these days until a release brings it.",
)


def resolve_sqlite_path(db_url):
    """Make a relative sqlite:/// path absolute against the project root.

    The documented invocation runs from upgrade/, and DATABASE_URL is relative
    by default ("sqlite:///db/openalgo.db"). Left relative it would point at
    upgrade/db/openalgo.db, which SQLAlchemy creates empty on connect, and the
    migration would report success against a database the app never opens.

    Args:
        db_url: The database URL.

    Returns:
        str: The URL with any relative SQLite path made absolute.
    """
    prefix = "sqlite:///"
    if not db_url.startswith(prefix):
        return db_url
    path = db_url[len(prefix) :]
    if not path or path == ":memory:" or os.path.isabs(path):
        return db_url
    return prefix + os.path.join(PROJECT_ROOT, path)


def get_database_url():
    """The database this instance uses.

    Returns:
        str: The SQLAlchemy URL.
    """
    from dotenv import load_dotenv

    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
    return resolve_sqlite_path(os.getenv("DATABASE_URL", "sqlite:///db/openalgo.db"))


def sqlite_file(db_url):
    """The file a sqlite URL points at, or None for any other backend.

    Args:
        db_url: The database URL.

    Returns:
        str | None: The file path.
    """
    prefix = "sqlite:///"
    if not db_url.startswith(prefix):
        return None
    path = db_url[len(prefix) :]
    return path if path and path != ":memory:" else None


def describe(step):
    """One report line for a planned step.

    Args:
        step: An (action, day, name) tuple from nse_holidays.plan().

    Returns:
        str: The line.
    """
    from sudarshan import nse_holidays

    action, day, name = step
    if action == nse_holidays.ADD:
        return f"  + {day}  {name}"
    said = {
        nse_holidays.THERE: "already there",
        nse_holidays.OWN: "has an entry of your own, left as it is",
        nse_holidays.REMOVED: "removed on the Holidays page, left out",
    }[action]
    return f"    {day}  {name}: {said}"


def main():
    """Entry point.

    Returns:
        int: 0 on success, 1 on failure.
    """
    parser = argparse.ArgumentParser(description="Add NSE's 2027 trading holidays")
    parser.add_argument(
        "--status", action="store_true", help="Report what would change without changing it"
    )
    args = parser.parse_args()

    db_url = get_database_url()
    path = sqlite_file(db_url)
    if path is not None and not os.path.exists(path):
        # Connecting would create an empty file; the app seeds a new one.
        print("No database yet. The app adds the 2027 holidays on its first start.")
        return 0

    # database.market_calendar_db builds its engine from DATABASE_URL at import.
    os.environ["DATABASE_URL"] = db_url
    from sqlalchemy import inspect

    from database import market_calendar_db as calendar
    from sudarshan import nse_holidays

    try:
        stored = calendar.Holiday.__tablename__ in set(
            inspect(calendar.engine).get_table_names()
        )
        steps = nse_holidays.plan(calendar, YEAR) if stored else None
        if steps is None:
            print("No market calendar stored yet. The app adds the 2027 holidays")
            print("when it next starts.")
            return 0
        pending = sum(1 for action, _day, _name in steps if action == nse_holidays.ADD)

        if args.status:
            print("NSE trading holidays 2027: status")
            print("-" * 62)
            for step in steps:
                print(describe(step))
            print("\n".join(MCX_NOTE))
            print(f"Would add {pending} holiday(s)." if pending else "Nothing to change.")
            return 0

        print("=" * 62)
        print("Migration: NSE trading holidays 2027")
        print("=" * 62)
        nse_holidays.add(calendar, YEAR)
        after = nse_holidays.plan(calendar, YEAR)
        for step in steps:
            print(describe(step))
        if after is None or any(action == nse_holidays.ADD for action, _day, _name in after):
            print("  [FAIL] The holidays were not added. See log/errors.jsonl.")
            print("-" * 62)
            print("Migration failed. See the messages above.")
            return 1
        print("\n".join(MCX_NOTE))
        if pending:
            print(f"  [OK] Added {pending} holiday(s). Restart OpenAlgo to apply them.")
        else:
            print("  [OK] Nothing to change.")
        print("-" * 62)
        print("Migration complete.")
        return 0
    except Exception as exc:
        print(f"  [FAIL] Could not add the 2027 holidays: {type(exc).__name__}: {exc}")
        return 1
    finally:
        calendar.db_session.remove()
        calendar.engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
