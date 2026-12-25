#!/usr/bin/env python3
"""
Migration: one record of a logout of every device (SUDARSHAN review HIGH-2, folded in v0.26.0)

From v0.8.0 SUDARSHAN kept its own table, session_cutoffs: per user, when every session was last
ended at once (a logout, a password change or a reset), as IST wall-clock time. OpenAlgo 2.0.3.3
brought session_revocations for the same endings, in UTC, and both were written and read. Now
there is one, OpenAlgo's: each time in session_cutoffs that is later than the one it holds moves
into it, so no session that had ended is let back in, and session_cutoffs is dropped.

Runs after migrate_broker_keys.py, which adds session_revocations. A database without
session_cutoffs (a new install, or one already folded) is left as it is. Going back to an earlier
release is safe: it adds an empty session_cutoffs at its start and reads both.

Idempotent and safe to re-run.

Usage:
    cd upgrade
    uv run migrate_session_cutoffs.py           # Apply
    uv run migrate_session_cutoffs.py --status  # Report what would change, change nothing
"""

import argparse
import os
import sys
from datetime import UTC, datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Register the app's SQLite pragmas on this process's engines (GitHub issue #1726).
import _pragmas  # noqa: F401,E402
import pytz  # noqa: E402
from sqlalchemy import (  # noqa: E402
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    create_engine,
    inspect,
    select,
)
from sqlalchemy.pool import NullPool  # noqa: E402

META = MetaData()
#: The table being folded, as v0.8.0 to v0.25.1 declared it.
OLD = Table(
    "session_cutoffs",
    META,
    Column("username", String(255), primary_key=True),
    Column("valid_after", DateTime(timezone=True), nullable=False),
)
#: The part of database.auth_db.SessionRevocation this writes, written out so this runs without
#: importing the app (which needs API_KEY_PEPPER).
KEPT = Table(
    "session_revocations",
    META,
    Column("username", String(255), primary_key=True),
    Column("revoked_at", DateTime, nullable=False),
)


def naive_utc(value: datetime) -> datetime:
    """A stored cutoff as the naive UTC session_revocations keeps. SQLite kept the IST wall-clock
    time without its zone; a database that keeps zones gives an aware value."""
    aware = pytz.timezone("Asia/Kolkata").localize(value) if value.tzinfo is None else value
    return aware.astimezone(UTC).replace(tzinfo=None)


def fold(connection) -> int:
    """Move every later time into session_revocations and drop session_cutoffs. Returns how many
    users' times moved."""
    held = dict(connection.execute(select(KEPT.c.username, KEPT.c.revoked_at)).all())
    moved = 0
    # Read whole before writing: an open read would hold the drop below.
    rows = connection.execute(select(OLD.c.username, OLD.c.valid_after)).all()
    for username, valid_after in rows:
        when = naive_utc(valid_after)
        if username not in held:
            connection.execute(KEPT.insert().values(username=username, revoked_at=when))
        elif held[username] < when:
            connection.execute(
                KEPT.update().where(KEPT.c.username == username).values(revoked_at=when)
            )
        else:
            continue
        moved += 1
    OLD.drop(connection)
    return moved


def main():
    parser = argparse.ArgumentParser(description="SUDARSHAN: one record of a logout everywhere")
    parser.add_argument(
        "--status", action="store_true", help="Report what would change without changing anything"
    )
    args = parser.parse_args()
    print("\nSUDARSHAN: One Record of a Logout of Every Device\n" + "-" * 50)
    from dotenv import load_dotenv

    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))  # never overrides the environment
    url = os.getenv("DATABASE_URL", "sqlite:///db/openalgo.db")
    path = url[len("sqlite:///") :] if url.startswith("sqlite:///") else None
    if path and path != ":memory:" and not os.path.isabs(path):
        # Run from upgrade/ as documented, a relative path still means the app's own file.
        path = os.path.join(PROJECT_ROOT, path)
        url = "sqlite:///" + path
    if path and path != ":memory:" and not os.path.exists(path):
        print("  No database yet. Nothing to do.")
        return 0  # and not even an empty file is made here
    engine = create_engine(url, poolclass=NullPool) if path else create_engine(url)
    try:
        tables = inspect(engine).get_table_names()
        if OLD.name not in tables:
            print("Up to date. Nothing to do.")
            return 0
        if KEPT.name not in tables:
            # Its own migration comes first and says why it failed; the times stay where they are.
            print(f"  {KEPT.name} is not there yet: run migrate_broker_keys.py first.")
            return 0
        if args.status:
            print(f"  {OLD.name:<26} to be folded into {KEPT.name}")
            print("-" * 50)
            print("Migration needed.")
            return 0
        with engine.begin() as connection:
            moved = fold(connection)
        print(f"  [OK] {OLD.name} folded into {KEPT.name} ({moved} moved) and dropped")
        return 0
    except Exception as exc:
        print(f"\n[ERROR] Migration failed: {exc}")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
