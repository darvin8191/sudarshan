"""push.db, the owner's phones, switches and the once-only record (D13).

``$STATE_DIRECTORY/push.db`` (folder 700, file 600, made before SQLite can touch them). The engine
is OpenAlgo's ``create_db_engine`` (NullPool: a connection per transaction, closed at once) with
``hide_parameters``, so a phone's address never stands in a failed statement's text. One writer:
every call runs on the store's one thread (``call`` from the service's loop; a method called
directly runs on the caller's thread, as the tests do).

A phone is known outside this file by its ``mark`` only, the first 16 hex digits of its address's
SHA-256: the page works out its own the same way, so no address is ever sent back or logged.
No message's words are kept, only its id and kind.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import hashlib
import json
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from database.engine_factory import create_db_engine
from sudarshan.alerts.owner import database_urls

from . import contract as c
from . import migrations

log = logging.getLogger("sudarshan.push.owner")

THREAD_PREFIX = "push-store"
#: A message's id is kept this long: longer than any message may live, so one that comes again
#: (a restart, a second post) is never shown twice.
KEEP_MESSAGES_MS = 7 * 86_400_000
#: Marks of phones the owner took out of the list, newest kept.
REMOVED_MAX = 20
DEFAULTS = {"kinds": {kind.name: False for kind in c.KINDS}, "hide": True, "version": 1}
FAILED = c.WORDS["failed"]


class StoreError(RuntimeError):
    """The record refused; ``str()`` is a sentence for the owner, ``cause`` the system's words."""

    def __init__(self, message: str, cause: str = ""):
        super().__init__(message)
        self.cause = cause


class VersionConflict(StoreError):
    def __init__(self) -> None:
        super().__init__(c.WORDS["version_conflict"])


class TooManyDevices(StoreError):
    def __init__(self) -> None:
        super().__init__(c.WORDS["too_many"])


def mark_of(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16]


def default_path() -> Path:
    """push.db under the service's state directory (systemd's StateDirectory=, or the setting,
    else /var/lib/sudarshan-push); a list of directories takes its first."""
    base = os.environ.get("SUDARSHAN_PUSH_STATE_DIR") or os.environ.get("STATE_DIRECTORY")
    return Path((base or c.STATE_DIR).split(":")[0]) / c.DB_FILENAME


def cause_of(exc: BaseException | None) -> str:
    """The failure in the system's or SQLite's own words, never a statement or a value."""
    if isinstance(exc, OSError):
        return (exc.strerror or "the file cannot be written").lower()
    original = getattr(exc, "orig", None)
    return str(original) if original else "the database refused the change"


def _make_file(path: Path) -> None:
    """The folder (700) and an empty file (600) before SQLite creates it with the umask."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


def engine(path: Path) -> Engine:
    """NullPool from the factory, and a real BEGIN for every transaction (IMMEDIATE on a
    connection with the ``migrations.IMMEDIATE`` option)."""
    made = create_db_engine(f"sqlite:///{path}", hide_parameters=True)

    @event.listens_for(made, "connect")
    def _no_driver_begin(dbapi_connection, record):
        dbapi_connection.isolation_level = None

    @event.listens_for(made, "begin")
    def _begin(conn):
        immediate = conn.get_execution_options().get(migrations.IMMEDIATE)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return made


def open_read_only(path: Path) -> Engine:
    """An engine that cannot write, for ``--status``; never migrates."""
    last: Exception | None = None
    for url in database_urls(path):
        made = create_db_engine(url, hide_parameters=True)
        try:
            with made.connect() as conn:
                conn.exec_driver_sql("PRAGMA user_version").scalar()
            return made
        except SQLAlchemyError as exc:
            made.dispose()
            last = exc
    raise StoreError(c.WORDS["store_failed"], cause_of(last))


@dataclass(frozen=True)
class Device:
    """One phone. Its address and keys are never in its ``repr``."""

    mark: str
    label: str
    added_ms: int
    seen_ms: int
    last_ok_ms: int | None
    failures: int
    endpoint: str = field(repr=False)
    p256dh: str = field(repr=False)
    auth: str = field(repr=False)


def _device(row: Mapping[str, Any]) -> Device:
    return Device(**{name: row[name] for name in Device.__dataclass_fields__})


class PushStore:
    """push.db, opened (and migrated) once by the service."""

    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            _make_file(self.path)
            self.engine = engine(self.path)
        except OSError as exc:
            raise StoreError(c.WORDS["store_failed"], cause_of(exc)) from None
        self.writer = self.engine.execution_options(**{migrations.IMMEDIATE: True})
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None
        try:
            self.applied = migrations.migrate(self.engine)
        except migrations.SchemaTooNew:
            self.engine.dispose()
            raise
        except SQLAlchemyError as exc:
            self.engine.dispose()
            raise StoreError(c.WORDS["store_failed"], cause_of(exc)) from None

    # ---- the one thread --------------------------------------------------------------------
    async def call(self, fn: Callable[..., Any], *args: Any) -> Any:
        """``fn(*args)`` on the store's one thread, awaited from the event loop."""
        if self._pool is None:
            self._pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=THREAD_PREFIX
            )
        return await asyncio.get_running_loop().run_in_executor(self._pool, fn, *args)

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
            raise StoreError(FAILED, cause_of(exc)) from None

    def _write(self, fn: Callable[[Connection], Any]) -> Any:
        try:
            with self.writer.begin() as conn:
                return fn(conn)
        except SQLAlchemyError as exc:
            raise StoreError(FAILED, cause_of(exc)) from None

    # ---- the switches ------------------------------------------------------------------------
    @staticmethod
    def _settings(conn: Connection) -> dict[str, Any]:
        """The switches, every kind present; a kind this record has never heard of is off."""
        row = conn.exec_driver_sql("SELECT value FROM meta WHERE key = 'settings'").first()
        kept: Any = {}
        if row is not None:
            with contextlib.suppress(ValueError):
                kept = json.loads(row[0])
        if not isinstance(kept, dict):
            kept = {}
        on = kept.get("kinds") if isinstance(kept.get("kinds"), dict) else {}
        return {"kinds": {kind.name: on.get(kind.name) is True for kind in c.KINDS},
                "hide": kept.get("hide") is not False,  # hidden unless he said otherwise
                "version": int(kept.get("version") or 1)}  # fmt: skip

    def settings(self) -> dict[str, Any]:
        return self._read(self._settings)

    def settings_set(self, version: int, kinds: Mapping[str, bool] | None, hide: bool | None
                     ) -> dict[str, Any]:  # fmt: skip
        """The switches changed, from the version the page showed; VersionConflict otherwise."""

        def write(conn: Connection) -> dict[str, Any]:
            held = self._settings(conn)
            if held["version"] != version:
                raise VersionConflict()
            after = {"kinds": {**held["kinds"], **(kinds or {})},
                     "hide": held["hide"] if hide is None else hide,
                     "version": version + 1}  # fmt: skip
            conn.exec_driver_sql(
                "INSERT INTO meta (key, value) VALUES ('settings', ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (json.dumps(after, separators=(",", ":"), sort_keys=True),),
            )
            return after

        return self._write(write)

    # ---- the phones --------------------------------------------------------------------------
    def devices(self) -> list[Device]:
        return self._read(lambda conn: [
            _device(row) for row in conn.exec_driver_sql("SELECT * FROM device ORDER BY id").mappings()
        ])  # fmt: skip

    def device_put(self, *, endpoint: str, p256dh: str, auth: str, made_with: str, label: str,
                   now: int, replaces: str | None = None) -> tuple[str, bool]:  # fmt: skip
        """Keep a phone's subscription: (its mark, whether it is new). The one it replaces (the
        same phone's old one) goes in the same transaction. More than ``MAX_DEVICES``: refused."""
        mark = mark_of(endpoint)

        def write(conn: Connection) -> tuple[str, bool]:
            if replaces and replaces != mark:
                conn.exec_driver_sql("DELETE FROM device WHERE mark = ?", (replaces,))
            conn.exec_driver_sql("DELETE FROM removed WHERE mark = ?", (mark,))
            known = conn.exec_driver_sql(
                "UPDATE device SET p256dh = ?, auth = ?, made_with = ?, label = ?, seen_ms = ? "
                "WHERE mark = ?", (p256dh, auth, made_with, label, now, mark),
            ).rowcount  # fmt: skip
            if known:
                return mark, False
            held = conn.exec_driver_sql("SELECT COUNT(*) FROM device").scalar() or 0
            if held >= c.MAX_DEVICES:
                raise TooManyDevices()
            conn.exec_driver_sql(
                "INSERT INTO device (mark, endpoint, p256dh, auth, made_with, label, added_ms, "
                "seen_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (mark, endpoint, p256dh, auth, made_with, label, now, now),
            )
            return mark, True

        return self._write(write)

    def device_remove(self, mark: str, by_owner_at: int | None = None) -> bool:
        """Forget a phone. ``by_owner_at``: he took it out himself, then; remembered, so the phone
        does not put itself back."""

        def write(conn: Connection) -> bool:
            gone = conn.exec_driver_sql("DELETE FROM device WHERE mark = ?", (mark,)).rowcount
            if gone and by_owner_at is not None:
                conn.exec_driver_sql(
                    "INSERT OR REPLACE INTO removed (mark, at) VALUES (?, ?)", (mark, by_owner_at)
                )
                conn.exec_driver_sql(
                    "DELETE FROM removed WHERE mark NOT IN "
                    "(SELECT mark FROM removed ORDER BY at DESC, rowid DESC LIMIT ?)",
                    (REMOVED_MAX,),
                )
            return bool(gone)

        return self._write(write)

    def removed(self) -> list[str]:
        """The marks of the phones the owner took out of the list, newest first."""
        return self._read(lambda conn: [
            row[0] for row in conn.exec_driver_sql("SELECT mark FROM removed ORDER BY at DESC, rowid DESC")
        ])  # fmt: skip

    def drop_other_keys(self, public_key: str) -> int:
        """Forget the phones that subscribed with another key pair: every push to one would be
        refused. The phone subscribes again, with the key in use, at the app's next open."""
        return int(self._write(lambda conn: conn.exec_driver_sql(
            "DELETE FROM device WHERE made_with <> ?", (public_key,)).rowcount))  # fmt: skip

    def reached(self, mark: str, kind: str, now: int) -> None:
        """A push service took a message for this phone."""

        def write(conn: Connection) -> None:
            conn.exec_driver_sql(
                "UPDATE device SET last_ok_ms = ?, failures = 0 WHERE mark = ?", (now, mark)
            )
            if kind in c.BY_NAME:
                conn.exec_driver_sql(
                    "INSERT INTO sent (kind, at) VALUES (?, ?) "
                    "ON CONFLICT (kind) DO UPDATE SET at = excluded.at", (kind, now),
                )  # fmt: skip

        self._write(write)

    def missed(self, mark: str) -> None:
        self._write(lambda conn: conn.exec_driver_sql(
            "UPDATE device SET failures = failures + 1 WHERE mark = ?", (mark,)))  # fmt: skip

    def last_sent(self) -> dict[str, int]:
        """Per kind, when one last reached a phone."""
        return self._read(lambda conn: {
            kind: int(at) for kind, at in conn.exec_driver_sql("SELECT kind, at FROM sent")
        })  # fmt: skip

    # ---- once ----------------------------------------------------------------------------------
    def claim(self, items: Iterable[tuple[str, str]], now: int) -> set[str]:
        """The ids not seen before, recorded before anything is sent: a message is sent at most
        once, however often it is posted and whatever stops in between."""

        def write(conn: Connection) -> set[str]:
            fresh = set()
            for ident, kind in items:
                if conn.exec_driver_sql(
                    "INSERT OR IGNORE INTO message (id, kind, taken_ms) VALUES (?, ?, ?)",
                    (ident, kind, now),
                ).rowcount:
                    fresh.add(ident)
            return fresh

        return self._write(write)

    def prune(self, now: int) -> int:
        return int(self._write(lambda conn: conn.exec_driver_sql(
            "DELETE FROM message WHERE taken_ms < ?", (now - KEEP_MESSAGES_MS,)).rowcount))  # fmt: skip
