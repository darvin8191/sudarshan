"""flow.db: the minutes of the last ten trading days, and the owner's list (D17).

``$STATE_DIRECTORY/flow.db`` (folder 750, file 640, made before SQLite can touch them). The engine is
OpenAlgo's ``database.engine_factory.create_db_engine`` (NullPool: a connection per transaction, closed
at once; WAL and synchronous=NORMAL from ``database/__init__.py``), with its own BEGIN, IMMEDIATE for
a write, as the ring's other stores do.

One writer: every call runs on the store's one thread (``call`` from the event loop), in the order it
was handed over. What one instrument's minutes, its gap and where its count stands say of the day's
volume always goes in one transaction (``Write``), so a restart goes on from figures that add up. The
nightly backup and ``migrate --status`` read the file from outside.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from database.engine_factory import create_db_engine
from sudarshan.alerts.owner import database_urls
from sudarshan.flow import contract as c
from sudarshan.flow import migrations
from sudarshan.flow.count import Bar, Gap, Mark
from sudarshan.flow.master import Instrument

THREAD_PREFIX = "flow-store"
_VERSION = "list_version"


class StoreError(RuntimeError):
    """The records could not be read or written; ``str()`` is a sentence for the owner, ``cause`` the
    system's words (for the log only)."""

    def __init__(self, message: str, cause: str = ""):
        super().__init__(message)
        self.cause = cause


class VersionConflict(StoreError):
    def __init__(self) -> None:
        super().__init__(c.WORDS["version_conflict"])


class Write(NamedTuple):
    """One instrument's day as it stands: the minutes closed since the last write, the one forming,
    a gap found, and the mark they add up to."""

    day: int
    instrument: Instrument
    row: int | None
    mark: Mark
    closed: tuple[Bar, ...] = ()
    forming: Bar | None = None
    gaps: tuple[Gap, ...] = ()


class Kept(NamedTuple):
    """One instrument's day as the file has it."""

    day: int
    instrument: Instrument
    row: int | None
    mark: Mark
    bars: tuple[Bar, ...]
    #: The minute that was still forming when it was last written (the last of ``bars``), or None.
    forming: int | None
    gaps: tuple[Gap, ...]


def cause_of(exc: BaseException | None) -> str:
    if isinstance(exc, OSError):
        return (exc.strerror or "the file cannot be written").lower()
    original = getattr(exc, "orig", None)
    return str(original) if original else "the database refused the change"


def default_path() -> Path:
    base = os.environ.get("SUDARSHAN_FLOW_STATE_DIR") or os.environ.get("STATE_DIRECTORY")
    return Path((base or c.STATE_DIR).split(":")[0]) / c.DB_FILENAME


def _make_file(path: Path) -> None:
    """The folder (750) and an empty file (640) before SQLite creates it with the umask."""
    path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o640))


def engine(path: Path) -> Engine:
    made = create_db_engine(f"sqlite:///{path}")

    @event.listens_for(made, "connect")
    def _own_begin(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.isolation_level = None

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
    raise StoreError(c.WORDS["store_failed"], cause_of(last))


_DAY = ("day", "key", "symbol", "exchange", "kind", "near", "name", "expiry", "lot", "tick", "row",
        "vtt", "before", "after", "since_ms", "at_ms", "last")  # fmt: skip
_PUT_DAY = f"INSERT OR REPLACE INTO day ({', '.join(_DAY)}) VALUES ({', '.join('?' * len(_DAY))})"
_PUT_BAR = "INSERT OR REPLACE INTO bar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
_PUT_GAP = "INSERT OR REPLACE INTO gap VALUES (?, ?, ?, ?, ?, ?)"


def _instrument(row: Any) -> Instrument:
    return Instrument(row["key"], row["symbol"], row["exchange"], row["kind"], row["name"],
                      row["expiry"], row["lot"], row["tick"], row["near"])  # fmt: skip


class FlowStore:
    """flow.db, opened (and migrated) once by the service."""

    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            _make_file(self.path)
            self.engine = engine(self.path)
        except OSError as exc:
            raise StoreError(c.WORDS["store_failed"], cause_of(exc)) from exc
        self.writer = self.engine.execution_options(**{migrations.IMMEDIATE: True})
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None
        try:
            self.applied = migrations.migrate(self.engine, c.WORDS["store_newer"])
        except migrations.SchemaTooNew:
            self.engine.dispose()
            raise
        except SQLAlchemyError as exc:
            self.engine.dispose()
            raise StoreError(c.WORDS["store_failed"], cause_of(exc)) from exc

    # ---- the one thread ----------------------------------------------------------------------
    def submit(self, fn: Callable[..., Any], *args: Any) -> asyncio.Future:
        """``fn(*args)`` on the store's one thread, after everything handed over before it."""
        if self._pool is None:
            self._pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=THREAD_PREFIX
            )
        return asyncio.get_running_loop().run_in_executor(self._pool, fn, *args)

    async def call(self, fn: Callable[..., Any], *args: Any) -> Any:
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
            raise StoreError(c.WORDS["failed"], cause_of(exc)) from exc

    def _write(self, fn: Callable[[Connection], Any], words: str = "failed") -> Any:
        try:
            with self.writer.begin() as conn:
                return fn(conn)
        except SQLAlchemyError as exc:
            raise StoreError(c.WORDS[words], cause_of(exc)) from exc

    # ---- the minutes -------------------------------------------------------------------------
    def put(self, writes: Iterable[Write]) -> None:
        """Every ``Write`` in one transaction: all of them or none."""

        def write(conn: Connection) -> None:
            for each in writes:
                key, i, m = each.instrument.key, each.instrument, each.mark
                conn.exec_driver_sql(_PUT_DAY, (
                    each.day, key, i.symbol, i.exchange, i.kind, i.near, i.name, i.expiry, i.lot,
                    i.tick, each.row, m.vtt, m.before, m.after, m.since_ms, m.at_ms, m.last,
                ))  # fmt: skip
                bars = [(bar, 1) for bar in each.closed]
                bars += [(each.forming, 0)] if each.forming is not None else []
                for bar, done in bars:
                    conn.exec_driver_sql(_PUT_BAR, (
                        key, each.day, bar.minute, bar.o, bar.h, bar.l, bar.c, bar.buy, bar.sell,
                        bar.unjudged, done, bar.packed(),
                    ))  # fmt: skip
                for gap in each.gaps:
                    conn.exec_driver_sql(_PUT_GAP, (key, each.day, *gap))

        self._write(write)

    def load(self, day: int, key: str) -> Kept | None:
        """An instrument's day, whole; None when nothing is kept for it."""

        def read(conn: Connection) -> Kept | None:
            sql = "SELECT * FROM day WHERE day = ? AND key = ?"
            row = conn.exec_driver_sql(sql, (day, key)).mappings().first()
            if row is None:
                return None
            bars = conn.exec_driver_sql(
                "SELECT * FROM bar WHERE key = ? AND day = ? ORDER BY minute", (key, day)
            ).mappings().all()  # fmt: skip
            gaps = conn.exec_driver_sql(
                "SELECT from_ms, to_ms, volume, why FROM gap WHERE key = ? AND day = ? "
                "ORDER BY from_ms", (key, day)
            ).all()  # fmt: skip
            mark = Mark(row["vtt"], row["before"], row["after"], row["since_ms"], row["at_ms"],
                        row["last"])  # fmt: skip
            forming = bars[-1]["minute"] if bars and not bars[-1]["done"] else None
            return Kept(day, _instrument(row), row["row"], mark, tuple(Bar.of(b) for b in bars),
                        forming, tuple(Gap(*gap) for gap in gaps))  # fmt: skip

        try:
            return self._read(read)
        except ValueError as exc:  # packed rows that are not ours
            raise StoreError(c.WORDS["failed"], str(exc)) from exc

    def days(self) -> dict[int, list[Instrument]]:
        """What is kept: each day's instruments, the newest day first."""

        def read(conn: Connection) -> dict[int, list[Instrument]]:
            out: dict[int, list[Instrument]] = {}
            rows = conn.exec_driver_sql("SELECT * FROM day ORDER BY day DESC, key").mappings()
            for row in rows:
                out.setdefault(row["day"], []).append(_instrument(row))
            return out

        return self._read(read)

    def prune(self, before_day: int) -> int:
        """Forget every day earlier than ``before_day``; how many instruments' days went."""

        def write(conn: Connection) -> int:
            for table in ("bar", "gap"):
                conn.exec_driver_sql(f"DELETE FROM {table} WHERE day < ?", (before_day,))
            return conn.exec_driver_sql("DELETE FROM day WHERE day < ?", (before_day,)).rowcount

        return self._write(write)

    # ---- the owner's list ----------------------------------------------------------------------
    def added(self) -> tuple[int, list[tuple[str, str]]]:
        """(the list's version, its (symbol, exchange) in order)."""

        def read(conn: Connection) -> tuple[int, list[tuple[str, str]]]:
            rows = conn.exec_driver_sql("SELECT symbol, exchange FROM added ORDER BY place").all()
            return _version(conn), [(symbol, exchange) for symbol, exchange in rows]

        return self._read(read)

    def set_added(self, version: int, items: list[tuple[str, str]]) -> int:
        """The whole list anew, if nobody saved it since ``version``; its new version."""

        def write(conn: Connection) -> int:
            if _version(conn) != version:
                raise VersionConflict
            conn.exec_driver_sql("DELETE FROM added")
            for place, (symbol, exchange) in enumerate(items):
                conn.exec_driver_sql(
                    "INSERT INTO added VALUES (?, ?, ?)", (place, symbol, exchange)
                )
            conn.exec_driver_sql("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                                 (_VERSION, str(version + 1)))  # fmt: skip
            return version + 1

        return self._write(write, "not_saved")


def _version(conn: Connection) -> int:
    found = conn.exec_driver_sql("SELECT value FROM meta WHERE key = ?", (_VERSION,)).scalar()
    return int(found or 1)
