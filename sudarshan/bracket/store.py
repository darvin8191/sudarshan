"""bracket.db: the watched positions, owner-only, read back after a restart (M5.20).

``$STATE_DIRECTORY/bracket.db`` (folder 700, file 600, made before SQLite can touch them). The
engine is OpenAlgo's ``database.engine_factory.create_db_engine`` (NullPool, WAL). Every write is
fsynced (``synchronous=FULL``): a claim must be on the disk before the exit it names is asked for,
and there are a handful of writes a minute.

One writer: every call runs on the store's one thread (``call`` from the event loop), in the order
it was handed over, so the file never goes back to an older copy of a record. The deploy's copy
and ``migrate --status`` read it from outside.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from database.engine_factory import create_db_engine
from sudarshan.alerts.owner import database_urls
from sudarshan.bracket import contract as c
from sudarshan.bracket import migrations
from sudarshan.bracket.record import Claim, Record
from sudarshan.bracket.rules import Trail
from sudarshan.bracket.words import REFUSALS

#: How long an ended record stays in the file (the sheet shows the last one of a position).
ENDED_KEEP_MS = 14 * 86_400_000
#: Lines of history kept for one position.
HISTORY_KEEP = 40
THREAD_PREFIX = "bracket-store"

_COLUMNS = (
    "version", "state", "book", "exchange", "symbol", "product", "side", "instrument_key", "lot",
    "tick", "quantity", "average", "average_now", "stop", "target", "trail_json", "stop_now",
    "best", "trailing", "claim_json", "note", "end_code", "end_text", "set_ms", "changed_ms",
    "ended_ms",
)  # fmt: skip


class StoreError(RuntimeError):
    """The record could not be read or written; ``str()`` is a sentence for the owner, ``cause``
    the system's words (for the log only)."""

    def __init__(self, message: str, cause: str = ""):
        super().__init__(message)
        self.cause = cause


class AlreadyWatched(StoreError):
    """An open record for this position is in the file already."""


def cause_of(exc: BaseException | None) -> str:
    if isinstance(exc, OSError):
        return (exc.strerror or "the file cannot be written").lower()
    original = getattr(exc, "orig", None)
    return str(original) if original else "the database refused the change"


def default_path() -> Path:
    base = os.environ.get("SUDARSHAN_BRACKET_STATE_DIR") or os.environ.get("STATE_DIRECTORY")
    return Path((base or c.STATE_DIR).split(":")[0]) / c.DB_FILENAME


def _make_file(path: Path) -> None:
    """The folder (700) and an empty file (600) before SQLite creates it with the umask. A file
    left open to others by an earlier run or a copy is closed again."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    if path.stat().st_mode & 0o077:
        path.chmod(0o600)


def engine(path: Path) -> Engine:
    made = create_db_engine(f"sqlite:///{path}")

    @event.listens_for(made, "connect")
    def _own_begin(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.isolation_level = None
        dbapi_connection.execute("PRAGMA synchronous=FULL")

    @event.listens_for(made, "begin")
    def _begin(conn: Connection) -> None:
        immediate = conn.get_execution_options().get(migrations.IMMEDIATE)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return made


def open_read_only(path: Path) -> Engine:
    """An engine that cannot write, for ``migrate --status``."""
    last: Exception | None = None
    for url in database_urls(path):
        made = create_db_engine(url)
        try:
            with made.connect() as conn:
                migrations.version(conn)
            return made
        except SQLAlchemyError as exc:
            made.dispose()
            last = exc
    raise StoreError(REFUSALS["store_failed"], cause_of(last))


def _dumps(value: Any) -> str | None:
    return None if value is None else json.dumps(value, separators=(",", ":"), sort_keys=True)


def _loads(text: str | None) -> Any:
    try:
        return None if text is None else json.loads(text)
    except ValueError:
        return None


def _row(record: Record) -> dict[str, Any]:
    return {
        "trail_json": _dumps(record.trail.as_dict() if record.trail else None),
        "claim_json": _dumps(record.claim.as_dict() if record.claim else None),
        "trailing": int(record.trailing),
        **{
            name: getattr(record, name)
            for name in _COLUMNS
            if name not in ("trail_json", "claim_json", "trailing")
        },
    }


def _record(row: Any) -> Record:
    values = dict(row)
    trail, claim = _loads(values.pop("trail_json")), _loads(values.pop("claim_json"))
    values["trailing"] = bool(values["trailing"])
    return Record(**values, trail=Trail.of(trail), claim=Claim.of(claim))


class WatchStore:
    """bracket.db, opened (and migrated) once by the service."""

    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            _make_file(self.path)
            self.engine = engine(self.path)
        except OSError as exc:
            raise StoreError(REFUSALS["store_failed"], cause_of(exc)) from exc
        self.writer = self.engine.execution_options(**{migrations.IMMEDIATE: True})
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None
        try:
            self.applied = migrations.migrate(self.engine, REFUSALS["store_newer"])
        except migrations.SchemaTooNew:
            self.engine.dispose()
            raise
        except SQLAlchemyError as exc:
            self.engine.dispose()
            raise StoreError(REFUSALS["store_failed"], cause_of(exc)) from exc

    # ---- the one thread ----------------------------------------------------------------------
    def submit(self, fn: Callable[..., Any], *args: Any) -> asyncio.Future:
        """``fn(*args)`` on the store's one thread, after everything handed over before it."""
        if self._pool is None:
            self._pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=THREAD_PREFIX
            )
        return asyncio.get_running_loop().run_in_executor(self._pool, fn, *args)

    async def call(self, fn: Callable[..., Any], *args: Any) -> Any:
        """``submit``, awaited from the event loop."""
        return await self.submit(fn, *args)

    def close(self) -> None:
        """End the thread after its work and dispose the engine: nothing outlives the store."""
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=True)
        self.engine.dispose()

    def _read(self, fn: Callable[[Connection], Any]) -> Any:
        try:
            with self.engine.connect() as conn:
                return fn(conn)
        except SQLAlchemyError as exc:
            raise StoreError(REFUSALS["failed"], cause_of(exc)) from exc

    def _write(self, fn: Callable[[Connection], Any]) -> Any:
        try:
            with self.writer.begin() as conn:
                return fn(conn)
        except SQLAlchemyError as exc:
            said = cause_of(exc)
            if "UNIQUE constraint failed" in said:
                raise AlreadyWatched(REFUSALS["already"], said) from exc
            raise StoreError(REFUSALS["failed"], said) from exc

    # ---- records -----------------------------------------------------------------------------
    def load(self, ended_after_ms: int) -> list[Record]:
        """Every open record, and those ended since ``ended_after_ms``, with their history."""

        def read(conn: Connection) -> list[Record]:
            rows = conn.exec_driver_sql(
                "SELECT * FROM watch WHERE state <> 'ended' OR ended_ms >= ? ORDER BY id",
                (ended_after_ms,),
            ).mappings()
            found = {row["id"]: _record(row) for row in rows}
            for line in conn.exec_driver_sql("SELECT * FROM happened ORDER BY id").mappings():
                if line["watch_id"] in found:
                    found[line["watch_id"]].happened.append(
                        {"at_ms": line["at_ms"], "text": line["text"]}
                    )
            return list(found.values())

        return self._read(read)

    def insert(self, record: Record) -> int:
        """A new record; its id. Raises ``AlreadyWatched`` for a second open one of a position."""
        row = _row(record)
        names = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        return self._write(
            lambda conn: (
                conn.exec_driver_sql(
                    f"INSERT INTO watch ({names}) VALUES ({marks})", tuple(row.values())
                ).lastrowid
            )
        )

    def save(self, record: Record) -> None:
        """The record as it stands now, whole."""
        row = _row(record)
        sets = ", ".join(f"{name} = ?" for name in row)
        self._write(
            lambda conn: conn.exec_driver_sql(
                f"UPDATE watch SET {sets} WHERE id = ?", (*row.values(), record.id)
            )
        )

    def say(self, watch_id: int, at_ms: int, text: str) -> None:
        """One line of a position's history; the oldest past HISTORY_KEEP go."""

        def write(conn: Connection) -> None:
            conn.exec_driver_sql(
                "INSERT INTO happened (watch_id, at_ms, text) VALUES (?, ?, ?)",
                (watch_id, at_ms, text),
            )
            conn.exec_driver_sql(
                "DELETE FROM happened WHERE watch_id = ? AND id NOT IN (SELECT id FROM happened "
                "WHERE watch_id = ? ORDER BY id DESC LIMIT ?)",
                (watch_id, watch_id, HISTORY_KEEP),
            )

        self._write(write)

    def prune(self, now_ms: int) -> int:
        """Forget the records that ended long ago; how many."""

        def write(conn: Connection) -> int:
            edge = now_ms - ENDED_KEEP_MS
            conn.exec_driver_sql(
                "DELETE FROM happened WHERE watch_id IN "
                "(SELECT id FROM watch WHERE state = 'ended' AND ended_ms < ?)", (edge,),
            )  # fmt: skip
            return conn.exec_driver_sql(
                "DELETE FROM watch WHERE state = 'ended' AND ended_ms < ?", (edge,)
            ).rowcount

        return self._write(write)
