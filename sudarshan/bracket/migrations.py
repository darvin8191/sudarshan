"""bracket.db's schema in numbered steps, run by the service itself at start (M5.20).

The ring's shape (``sudarshan/signals/migrations.py``): each step is idempotent and runs in one
IMMEDIATE transaction with ``PRAGMA user_version = N``; a file a newer release wrote is refused
with a sentence and the server watches nothing (R8). A step is frozen once released.

    watch     one row per watched position; at most one open row a position (the partial unique
              index), ended rows kept ENDED_KEEP_MS. Prices REAL, instants epoch milliseconds.
              ``claim_json`` is the claim on the exit, written before the request goes.
    happened  what the sheet's history shows: a sentence and when.
    meta      small facts by name.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlalchemy.engine import Connection, Engine

#: An execution option the store's engine reads in its "begin" listener: BEGIN IMMEDIATE.
IMMEDIATE = "sudarshan_immediate"

V1 = (
    """CREATE TABLE IF NOT EXISTS watch (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        version INTEGER NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('watching', 'exiting', 'ended')),
        book TEXT NOT NULL CHECK (book IN ('live', 'sandbox')),
        exchange TEXT NOT NULL,
        symbol TEXT NOT NULL,
        product TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('long', 'short')),
        instrument_key TEXT NOT NULL,
        lot INTEGER NOT NULL,
        tick REAL NOT NULL,
        quantity INTEGER NOT NULL,
        average REAL NOT NULL,
        average_now REAL,
        stop REAL,
        target REAL,
        trail_json TEXT,
        stop_now REAL,
        best REAL,
        trailing INTEGER NOT NULL DEFAULT 0,
        claim_json TEXT,
        note TEXT,
        end_code TEXT,
        end_text TEXT,
        set_ms INTEGER NOT NULL,
        changed_ms INTEGER NOT NULL,
        ended_ms INTEGER
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS watch_open
        ON watch (book, exchange, symbol, product) WHERE state <> 'ended'""",
    "CREATE INDEX IF NOT EXISTS watch_ended ON watch (ended_ms)",
    """CREATE TABLE IF NOT EXISTS happened (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        watch_id INTEGER NOT NULL,
        at_ms INTEGER NOT NULL,
        text TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS happened_watch ON happened (watch_id, id)",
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
