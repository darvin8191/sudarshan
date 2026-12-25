"""push.db's schema in numbered steps, run by the service itself at start (D13).

The ring's shape (``sudarshan/signals/migrations.py``): each step is idempotent and runs in one
IMMEDIATE transaction with ``PRAGMA user_version = N``. A file a newer release wrote is refused with
a sentence for the owner and phone notifications stay off. A step is frozen once released; a later
change is a new step. Instants are epoch milliseconds.

    device   one row per phone: the address its browser gave, the browser's two keys, its public
             mark, the public key it was made with, a label, when it was added, when a message last
             reached it, and its failures in a row.
    message  the once-only record: a message's id, its kind and when it was taken. Never a title, a
             line or an address. 7 days.
    sent     per kind, when one last reached a phone.
    removed  the marks of the phones the owner took out of the list, and when: such a phone does not
             put itself back when the app is opened on it. One whose subscription simply ended is
             not here, and does.
    meta     the switches, with their version.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlalchemy.engine import Connection, Engine

#: An execution option the store's engine reads in its "begin" listener: this transaction writes.
IMMEDIATE = "sudarshan_immediate"

V1 = (
    """CREATE TABLE IF NOT EXISTS device (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mark TEXT NOT NULL UNIQUE,
        endpoint TEXT NOT NULL UNIQUE,
        p256dh TEXT NOT NULL,
        auth TEXT NOT NULL,
        made_with TEXT NOT NULL,
        label TEXT NOT NULL,
        added_ms INTEGER NOT NULL,
        seen_ms INTEGER NOT NULL,
        last_ok_ms INTEGER,
        failures INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS message (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        taken_ms INTEGER NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS message_taken ON message (taken_ms)",
    "CREATE TABLE IF NOT EXISTS sent (kind TEXT PRIMARY KEY, at INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS removed (mark TEXT PRIMARY KEY, at INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
)


def _v1(conn: Connection) -> None:
    for sql in V1:
        conn.exec_driver_sql(sql)


Step = tuple[int, Callable[[Connection], None]]
STEPS: tuple[Step, ...] = ((1, _v1),)
LATEST = STEPS[-1][0]


class SchemaTooNew(RuntimeError):
    """push.db was migrated by a newer release; this one must not write to it. ``str()`` is the
    owner's sentence; the versions are for the log and ``--status``."""

    def __init__(self, found: int, known: int):
        from .contract import WORDS

        self.found, self.known = found, known
        self.cause = f"file version {found}, this release knows up to {known}"
        super().__init__(WORDS["store_newer"])


def version(conn: Connection) -> int:
    return int(conn.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def pending(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """The steps that would run, without running them; SchemaTooNew for a newer file."""
    steps = STEPS if steps is None else steps
    with engine.connect() as conn:
        found = version(conn)
    known = steps[-1][0]
    if found > known:
        raise SchemaTooNew(found, known)
    return [number for number, _ in steps if number > found]


def migrate(engine: Engine, steps: Sequence[Step] | None = None) -> list[int]:
    """Run every step the file lacks, each in its own IMMEDIATE transaction; the steps run."""
    steps = STEPS if steps is None else steps
    done = []
    writer = engine.execution_options(**{IMMEDIATE: True})
    for number in pending(engine, steps):
        step = dict(steps)[number]
        with writer.begin() as conn:
            if version(conn) >= number:  # another opener got here first
                continue
            step(conn)
            conn.exec_driver_sql(f"PRAGMA user_version = {int(number)}")
        done.append(number)
    return done
