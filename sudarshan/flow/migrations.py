"""flow.db's schema in numbered steps, run by the service itself at start (D17).

The ring's shape (``sudarshan/bracket/migrations.py``): each step is idempotent and runs in one
IMMEDIATE transaction with ``PRAGMA user_version = N``; a file a newer release wrote is refused with
a sentence and nothing is counted. A step is frozen once released.

    day     one row an instrument and trading day: what it was, its row's height (none until a
            volume was judged), and where the count stands (the day's volume counted, what had traded before it began, what came after the
            session, the time and price of the last picture). ``near`` names the index whose near
            future it was that day.
    bar     one row an instrument and minute; ``cells`` is its price rows packed (``rows.pack``).
            ``done`` is 0 for the minute that was still forming when it was written.
    gap     a stretch that was not seen, and the volume that traded in it.
    added   the owner's list, in his order.
    meta    small facts by name (the list's version).

Prices are whole paise, instants epoch milliseconds, ``minute`` minutes since 1970, ``day`` YYYYMMDD.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlalchemy.engine import Connection, Engine

#: An execution option the store's engine reads in its "begin" listener: BEGIN IMMEDIATE.
IMMEDIATE = "sudarshan_immediate"

V1 = (
    """CREATE TABLE IF NOT EXISTS day (
        day INTEGER NOT NULL,
        key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        kind TEXT NOT NULL,
        near TEXT,
        name TEXT NOT NULL,
        expiry TEXT,
        lot INTEGER,
        tick INTEGER NOT NULL,
        row INTEGER,
        vtt INTEGER NOT NULL,
        before INTEGER NOT NULL,
        after INTEGER NOT NULL,
        since_ms INTEGER NOT NULL,
        at_ms INTEGER NOT NULL,
        last INTEGER,
        PRIMARY KEY (day, key)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS bar (
        key TEXT NOT NULL,
        day INTEGER NOT NULL,
        minute INTEGER NOT NULL,
        o INTEGER NOT NULL,
        h INTEGER NOT NULL,
        l INTEGER NOT NULL,
        c INTEGER NOT NULL,
        buy INTEGER NOT NULL,
        sell INTEGER NOT NULL,
        unjudged INTEGER NOT NULL,
        done INTEGER NOT NULL,
        cells BLOB NOT NULL,
        PRIMARY KEY (key, day, minute)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS gap (
        key TEXT NOT NULL,
        day INTEGER NOT NULL,
        from_ms INTEGER NOT NULL,
        to_ms INTEGER NOT NULL,
        volume INTEGER NOT NULL,
        why TEXT NOT NULL,
        PRIMARY KEY (key, day, from_ms)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS added (
        place INTEGER PRIMARY KEY,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        UNIQUE (symbol, exchange)
    )""",
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
)


def _v1(conn: Connection) -> None:
    for sql in V1:
        conn.exec_driver_sql(sql)


STEPS: Sequence[tuple[int, Callable[[Connection], None]]] = ((1, _v1),)
LATEST = STEPS[-1][0]


class SchemaTooNew(RuntimeError):
    """The file was written by a newer release; ``str()`` is a sentence for the owner."""

    def __init__(self, message: str, found: int):
        super().__init__(message)
        self.found, self.cause = found, f"file version {found}, this code {LATEST}"


def version(conn: Connection) -> int:
    return int(conn.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def migrate(engine: Engine, too_new: str) -> list[int]:
    """Bring the file to ``LATEST``; the steps applied. Each step reads the version again inside
    its own IMMEDIATE transaction, so two openers of a new file queue."""
    with engine.connect() as conn:
        found = version(conn)
    if found > LATEST:
        raise SchemaTooNew(too_new, found)
    applied = []
    for number, step in STEPS:
        with engine.execution_options(**{IMMEDIATE: True}).begin() as conn:
            if version(conn) >= number:
                continue
            step(conn)
            conn.exec_driver_sql(f"PRAGMA user_version = {number}")
            applied.append(number)
    return applied
