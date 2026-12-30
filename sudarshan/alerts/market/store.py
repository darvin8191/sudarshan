"""market.db, the market alerts' record (M10.4): definitions, state, the log, settings, pauses.

``$STATE_DIRECTORY/market.db`` (directory 700, file 600), beside the order alerts' alerts.db and
not inside it: a definition must never silently become memory-only (alerts.db falls back to
memory on a write failure; here a failed save is refused in the owner's words while the engine
keeps checking from memory), the two keep their history for different times, and this file
migrates by PRAGMA user_version (migrations.py).

The engine comes from OpenAlgo's database.engine_factory (NullPool: a connection per
transaction, closed at once); WAL and synchronous=NORMAL come from the listener in
database/__init__.py. This engine also emits its own BEGIN, so a migration's DDL and every write
are whole transactions, and a write begins IMMEDIATE: it holds the write lock from its first
read, so two writers (two threads, or the service and a replay check) queue instead of one
failing with "database is locked" on a snapshot the other's commit made stale.

Once only: a fire is recorded under its claim (engine.claim), which is UNIQUE. A claim already
there means the fire was told before, and ``record_fire`` says so instead of recording it twice;
the fire's state and any stop it causes are written in the same transaction.

A decision applies only to the definition it was made on. The fire is logged whatever happened
since, but its state and stop, ``set_status`` and each state the flush saves check the alert's
version (and that it is still Active, for a stop): a fire recorded after the owner's edit never
stops the new definition or writes over its reset state. The version counts the owner's edits
only; the engine's own stops leave it, so editing an alert that stopped itself is no conflict.
For the same reason the owner's pause, resume and restart are each accepted only from the status
they are for (Active, Paused, Stopped), checked in their write transaction: a screen still
showing Active cannot pause an alert that has just fired once and stopped.

Principal: every public method takes ``principal`` and refuses one the store was not opened for;
every owner-data table carries it and every read filters on it. A structural test holds each
public method to this.

Retention: events with their deliveries, and pauses, older than ``keep_days`` (100, never under
90) go at start and after each session; baselines after 10 days; definitions never. The
financial-year rule (M19.10) holds them longer, never shorter: an event also stays until the end
of the April after its financial year (``fy_floor``), so the year's records pack, built on 1 and
4 April, lists every alert of the year. At most about 13 months are held.

Read-only (cross-design X7, A7p): ``MarketStore(path, read_only=True)`` is for the replay check
and anything else that only reads. It never creates the file, never migrates it and never
writes: every write raises StoreError, and a file at another version than this code's is refused
in words (an older one waits for the service to migrate it; a newer one keeps market alerts off).
It opens the file read-only (mode=ro), which takes the locks a writer's commit respects. Only a
directory the reader cannot write to, where a read-only open cannot make its shared-memory file,
falls back to immutable (no locks): ``consistent`` then reads again when the file changed
meanwhile, as owner.read_owner does (review L4).
"""

from __future__ import annotations

import contextlib
import json
import uuid
from collections.abc import Callable, Iterator, Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from sqlalchemy import (
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    delete,
    event,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from database.engine_factory import create_db_engine
from sudarshan.alerts.market import chain, migrations, spec
from sudarshan.alerts.market.clock import Pause
from sudarshan.alerts.market.engine import Fire, State, stop_reason
from sudarshan.alerts.market.figures import Base
from sudarshan.alerts.market.held import Look
from sudarshan.alerts.owner import _file_state
from sudarshan.alerts.store import _cause, _private_file

DB_FILENAME = "market.db"
#: The exchanges whose prices the engine counts finer than a paisa (grain.per_rupee): what a fire's
#: ``value_paise`` and ``level_paise`` could not hold.
FINER = frozenset({"CDS", "BCD"})
KEEP_DAYS, MIN_KEEP_DAYS, BASELINE_DAYS = 100, 90, 10
DAY_MS = 86_400_000
#: The financial year in India starts on 1 April. Through April the year just ended is still
#: held: its records pack is built on 1 April and again on 4 April (sudarshan/journal/jobs/
#: fypack.py), a missed build is made up within three days, and the owner may build it again.
FY_START_MONTH, FY_HELD_THROUGH_MONTH = 4, 4
_IST = timezone(timedelta(hours=5, minutes=30))


def fy_floor(now: int) -> int:
    """The first instant (epoch ms; 1 April, 00:00 in India) of the oldest financial year whose
    alerts are still held at ``now``: the running year's, and through April the year before's."""
    today = datetime.fromtimestamp(now / 1000, _IST)
    year = today.year if today.month >= FY_START_MONTH else today.year - 1
    if FY_START_MONTH <= today.month <= FY_HELD_THROUGH_MONTH:
        year -= 1
    return int(datetime(year, FY_START_MONTH, 1, tzinfo=_IST).timestamp() * 1000)


STATUSES = ("active", "paused", "stopped")
#: The owner's own status changes: each is accepted from one status only (store._move).
MOVES = {"pause": ("active", "paused"), "resume": ("paused", "active"),
         "restart": ("stopped", "active")}  # fmt: skip
DELIVERY = ("pending", "sent", "not_sent", "off")
OFF_REASON = "Off in your alert settings"
#: How a list alert's Telegram messages go (M8.14): the first at once, then one a window; or each.
FIRST_THEN_DIGEST, EACH = "first_then_digest", "each"
GROUP_DELIVERY = (FIRST_THEN_DIGEST, EACH)
GROUP_FIELDS = (
    "ref", "name", "kind", "params", "frequency", "candle_min", "cooldown_s", "ends_at",
    "delivery", "digest_min", "note", "covered", "left_out", "synced_version", "synced_at",
    "list_key",
)  # fmt: skip
#: What an edit of a group sets on every member as well (the instrument stays each member's own).
GROUP_SHARED = ("params", "frequency", "candle_min", "cooldown_s", "ends_at", "note")
#: What a member's params hold of its own instrument (a future or an option, spec.py), which the
#: group's params never say.
MEMBER_PARAMS = ("contract",)
DEFINITION = (
    "kind", "symbol", "exchange", "instrument_key", "tick_size", "expiry", "params", "frequency",
    "candle_min", "cooldown_s", "ends_at", "note", "channels",
)  # fmt: skip

meta = MetaData()
alert = Table(
    "alert", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    *(Column(n, String) for n in ("principal", "kind", "symbol", "exchange", "instrument_key")),
    Column("tick_size", String), Column("expiry", String), Column("params", String),
    Column("frequency", String), Column("candle_min", Integer), Column("cooldown_s", Integer),
    Column("ends_at", Integer), Column("status", String), Column("status_reason", String),
    Column("note", String), Column("channels", String), Column("created_at", Integer),
    Column("updated_at", Integer), Column("version", Integer), Column("group_id", Integer),
)  # fmt: skip
alert_group = Table(
    "alert_group", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    *(Column(n, String) for n in ("principal", "ref", "name", "kind", "params", "frequency")),
    Column("candle_min", Integer), Column("cooldown_s", Integer), Column("ends_at", Integer),
    Column("status", String), Column("status_reason", String), Column("delivery", String),
    Column("digest_min", Integer), Column("note", String), Column("covered", Integer),
    Column("left_out", String), Column("synced_version", String), Column("synced_at", Integer),
    Column("list_key", String),
    Column("created_at", Integer), Column("updated_at", Integer), Column("version", Integer),
)  # fmt: skip
STATE_FIELDS = State._fields[:9]
alert_state = Table(
    "alert_state", meta,
    Column("alert_id", Integer, primary_key=True), Column("principal", String),
    *(Column(name, Integer) for name in STATE_FIELDS), Column("updated_at", Integer),
    Column("base", String),  # step 3: an open interest alert's base for its session, as JSON
)  # fmt: skip
alert_position = Table(  # step 4: a position alert's last look at its position
    "alert_position", meta,
    Column("alert_id", Integer, primary_key=True), Column("principal", String),
    *(Column(name, Integer) for name in Look._fields), Column("updated_at", Integer),
)  # fmt: skip
alert_event = Table(
    "alert_event", meta,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("principal", String),
    Column("alert_id", Integer), Column("session", Integer), Column("fired_at", Integer),
    Column("trade_time", Integer),
    *(Column(n, String) for n in ("symbol", "exchange", "kind", "title", "line", "detail", "note",
                                  "value", "level")),
    Column("value_paise", Integer), Column("level_paise", Integer),  # review L8 (X3)
    Column("found_later", Integer), Column("opening", Integer), Column("test", Integer),
    Column("claim", String, unique=True),
)  # fmt: skip
alert_delivery = Table(
    "alert_delivery", meta,
    Column("event_id", Integer, primary_key=True), Column("channel", String, primary_key=True),
    Column("principal", String), Column("status", String), Column("reason", String),
    Column("attempts", Integer), Column("updated_at", Integer),
)  # fmt: skip
prefs_table = Table(
    "prefs", meta,
    Column("principal", String, primary_key=True), Column("telegram", Integer),
    Column("app", Integer), Column("updated_at", Integer),
)  # fmt: skip
baseline_table = Table(
    "baseline", meta,
    Column("instrument_key", String, primary_key=True), Column("session", Integer, primary_key=True),
    Column("days", Integer), Column("value", Float), Column("fetched_at", Integer),
)  # fmt: skip
pause_table = Table(
    "pause", meta,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("started_at", Integer),
    Column("ended_at", Integer), Column("cause", String),
)  # fmt: skip
meta_table = Table("meta", meta, Column("name", String, primary_key=True), Column("value", Integer))


#: How the names of ``meta`` begin that hold what was told of alerts not judged (``unjudged``).
_UNJUDGED = "unjudged:"


class StoreError(RuntimeError):
    """The record refused; ``str()`` is a sentence for the owner, ``cause`` the system's own
    words for the log (never shown: "database is locked" reads as the owner's fault)."""

    def __init__(self, message: str, cause: str = ""):
        super().__init__(message)
        self.cause = cause


class NotFound(StoreError):
    def __init__(self) -> None:
        super().__init__(
            "This alert is no longer there; it may have been deleted on another screen."
        )


class VersionConflict(StoreError):
    def __init__(self, then: str = "edit it") -> None:
        super().__init__(f"This alert was changed on another screen. Open it again, then {then}.")


class Refused(StoreError):
    """The owner's pause, resume or restart, refused by the status the alert has now."""


class GroupRefused(StoreError):
    """A group that does not fit the limits, or a move its status does not allow: the words are
    the owner's, and nothing was made or changed."""


class GroupLimit(GroupRefused):
    """A group the limits cannot hold (the fit check's words, both numbers in them)."""


class UnknownPrincipal(ValueError):
    """A caller asked for someone this store does not serve (a programming error)."""


def engine(path: Path) -> Engine:
    """market.db's engine: NullPool from the factory, and a real BEGIN for every transaction,
    IMMEDIATE on a connection with the ``migrations.IMMEDIATE`` option (``writer``)."""
    made = create_db_engine(f"sqlite:///{path}")

    @event.listens_for(made, "connect")
    def _no_driver_begin(dbapi_connection, record):
        dbapi_connection.isolation_level = None  # SQLAlchemy's "begin" below opens them instead

    @event.listens_for(made, "begin")
    def _begin(conn):
        immediate = conn.get_execution_options().get(migrations.IMMEDIATE)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return made


def writer(made: Engine) -> Engine:
    """The same engine for writes: each transaction begins IMMEDIATE."""
    return made.execution_options(**{migrations.IMMEDIATE: True})


def _read_urls(path: Path) -> list[str]:
    target = quote(str(path))
    return [f"sqlite:///file:{target}?mode=ro&uri=true",
            f"sqlite:///file:{target}?immutable=1&uri=true"]  # fmt: skip


def open_read_only(path: Path) -> Engine:
    """market.db for reading only: never created, migrated or written. Raises StoreError in the
    owner's words (SchemaTooNew for a file from a newer release)."""
    if not path.exists():
        raise StoreError(WORDS["missing"])
    failure: Exception | None = None
    for url in _read_urls(path):  # mode=ro; immutable=1 only where that cannot open
        made = create_db_engine(url)
        try:
            with made.connect() as conn:
                found = migrations.version(conn)
        except SQLAlchemyError as exc:
            made.dispose()
            failure = exc
            continue
        if found > migrations.LATEST:
            made.dispose()
            raise migrations.SchemaTooNew(found, migrations.LATEST)
        if found < migrations.LATEST:
            made.dispose()
            raise StoreError(WORDS["older"].format(found=found, known=migrations.LATEST))
        return made
    raise StoreError(WORDS["read"], _cause(failure))


class MarketStore:
    def __init__(
        self,
        path: Path | str,
        principals=("owner",),
        keep_days: int = KEEP_DAYS,
        *,
        read_only: bool = False,
    ):
        self.path = Path(path)
        self.principals = frozenset(principals)
        self.keep_days = max(MIN_KEEP_DAYS, int(keep_days))
        self.read_only = read_only
        if read_only:
            self.engine = open_read_only(self.path)
            self.writer, self.applied = None, []
            return
        try:
            _private_file(self.path)
            self.engine = engine(self.path)
        except OSError as exc:
            raise StoreError(WORDS["opened"], _cause(exc)) from exc
        self.writer = writer(self.engine)
        try:
            self.applied = migrations.migrate(self.engine)
        except (OSError, SQLAlchemyError) as exc:
            self.engine.dispose()
            raise StoreError(WORDS["opened"], _cause(exc)) from exc
        except BaseException:  # SchemaTooNew, or a step's own failure: nothing is kept open
            self.engine.dispose()
            raise

    # ---- definitions -----------------------------------------------------------------------
    def create(
        self, principal: str, fields: Mapping[str, Any], now: int, *, look: Look | None = None
    ) -> dict[str, Any]:
        """A new Active alert from spec.check's fields; returns the stored row. ``look``: the
        position a position alert is set on, saved with it (as in update, resume and restart)."""
        values = _definition(fields) | {"principal": self._who(principal), "status": "active",
                                        "status_reason": "", "created_at": now,
                                        "updated_at": now, "version": 1}  # fmt: skip
        with self._tx() as conn:
            alert_id = conn.execute(insert(alert).values(**values)).inserted_primary_key[0]
            _put_look(conn, values["principal"], alert_id, look, now)
        return self.alert(principal, alert_id)

    def update(
        self,
        principal: str,
        alert_id: int,
        version: int,
        fields: Mapping[str, Any],
        now: int,
        *,
        reset_state: bool = False,
        look: Look | None = None,
    ) -> dict[str, Any]:
        """The owner's edit, only from ``version`` (else a conflict).

        The edit keeps the status the alert has when it lands, except that a changed condition
        makes a Stopped alert Active again (spec.status_after_edit), so a stop the engine made a
        moment before is neither undone nor a conflict. ``reset_state``
        (spec.changes_condition) forgets the alert's state in the same step."""
        who = self._who(principal)
        mine = and_(alert.c.id == alert_id, alert.c.principal == who)
        with self._tx() as conn:
            row = conn.execute(
                select(alert.c.version, alert.c.status, alert.c.status_reason).where(mine)
            ).first()
            if row is None:
                raise NotFound()
            if row.version != version:
                raise VersionConflict()
            status = spec.status_after_edit(row.status, reset_state)
            status_reason = row.status_reason if status == row.status else ""
            conn.execute(
                update(alert)
                .where(mine)
                .values(
                    **_definition(fields),
                    status=status,
                    status_reason=status_reason,
                    updated_at=now,
                    version=version + 1,
                )  # fmt: skip
            )
            if reset_state:
                conn.execute(delete(alert_state).where(alert_state.c.alert_id == alert_id))
            _put_look(conn, who, alert_id, look, now)
        return self.alert(principal, alert_id)

    def pause(self, principal: str, alert_id: int, version: int, now: int) -> dict[str, Any]:
        """The owner pauses an Active alert (only an Active one), from ``version``."""
        return self._move(principal, alert_id, version, "pause", now)

    def resume(
        self, principal: str, alert_id: int, version: int, now: int, look: Look | None = None
    ) -> dict[str, Any]:
        """The owner resumes a Paused alert (only a Paused one), from ``version``."""
        return self._move(principal, alert_id, version, "resume", now, look)

    def restart(
        self, principal: str, alert_id: int, version: int, now: int, look: Look | None = None
    ) -> dict[str, Any]:
        """The owner sets a Stopped alert going again (only a Stopped one whose end date and
        contract have not passed), from ``version``. Its new version gives its fires new claims,
        so a Once alert may fire once more."""
        return self._move(principal, alert_id, version, "restart", now, look)

    def set_status(
        self,
        principal: str,
        alert_id: int,
        status: str,
        reason: str,
        now: int,
        *,
        version: int,
        was: str = "active",
    ) -> bool:
        """The engine stopped or paused an alert itself (ended, expired, 50 fires), judged at
        ``version`` while it was ``was`` (a Paused alert still stops at its end). False when the
        owner changed the alert first: the owner's change stands."""
        _status(status)
        _status(was)
        with self._tx() as conn:
            who = self._who(principal)
            return _set_status(conn, who, alert_id, version, status, reason, now, was)

    def delete(self, principal: str, alert_id: int) -> bool:
        """The alert and its state go; its history stays in the log."""
        who = self._who(principal)
        with self._tx() as conn:
            gone = conn.execute(
                delete(alert).where(alert.c.id == alert_id, alert.c.principal == who)
            ).rowcount
            conn.execute(
                delete(alert_state).where(
                    alert_state.c.alert_id == alert_id, alert_state.c.principal == who
                )
            )
            conn.execute(
                delete(alert_position).where(
                    alert_position.c.alert_id == alert_id, alert_position.c.principal == who
                )
            )
        return bool(gone)

    def alert(self, principal: str, alert_id: int) -> dict[str, Any] | None:
        query = select(alert).where(
            alert.c.id == alert_id, alert.c.principal == self._who(principal)
        )
        with self._read() as conn:
            row = conn.execute(query).mappings().first()
        return _alert_row(row) if row else None

    def alerts(self, principal: str, status: str | None = None) -> list[dict[str, Any]]:
        query = select(alert).where(alert.c.principal == self._who(principal))
        if status is not None:
            query = query.where(alert.c.status == _status(status))
        with self._read() as conn:
            rows = conn.execute(query.order_by(alert.c.id)).mappings().all()
        return [_alert_row(row) for row in rows]

    # ---- list alerts: groups (M8.14) --------------------------------------------------------
    def create_group(
        self,
        principal: str,
        fields: Mapping[str, Any],
        members: list[Mapping[str, Any]],
        now: int,
        *,
        fit: Callable[[frozenset[str], int, list[str]], str | None] | None = None,
    ) -> dict[str, Any]:
        """A group and its member alerts, all or nothing. ``fit(keys in use, Active alerts in
        use, the members' keys)`` runs in this write transaction, after the write lock is held
        and before anything is written, so two groups made at once cannot both pass on the same
        room; it returns the owner's words to refuse, or None to admit."""
        who = self._who(principal)
        with self._tx() as conn:
            _admit(conn, who, fit, [m["instrument_key"] for m in members])
            group_id = conn.execute(insert(alert_group).values(
                **_group_values(fields), principal=who, status="active", status_reason="",
                created_at=now, updated_at=now, version=1)).inserted_primary_key[0]  # fmt: skip
            _add_members(conn, who, group_id, members, now)
        return self.group(principal, group_id)

    def update_group(
        self, principal: str, group_id: int, version: int, fields: Mapping[str, Any], now: int,
        *, reset_state: bool = False,
        fit: Callable[[frozenset[str], int, list[str]], str | None] | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """The owner's edit of a group, from ``version``: its shared fields and name go to the
        group and to every member in this one transaction, each member keeping the status it has
        (spec.status_after_edit) and its own instrument. A changed condition sets Stopped members
        going again, which adds Active alerts, so ``fit`` holds that to the limits."""
        who = self._who(principal)
        shared = {k: v for k, v in _definition(_plain(fields)).items() if k in GROUP_SHARED}
        shared = {k: v for k, v in shared.items() if k in fields}
        with self._tx() as conn:
            row = _group_for_update(conn, who, group_id, version)
            members = conn.execute(select(alert.c.id, alert.c.status, alert.c.instrument_key,
                alert.c.params).where(
                alert.c.group_id == group_id, alert.c.principal == who)).all()  # fmt: skip
            if reset_state:
                _admit(conn, who, fit, [m.instrument_key for m in members if m.status == "stopped"])
            for member in members:
                own = {}
                if "params" in shared:
                    params = own_params(fields["params"], json.loads(member.params))
                    own = {"params": _params(params)}
                conn.execute(update(alert).where(alert.c.id == member.id).values(
                    **shared | own, status=spec.status_after_edit(member.status, reset_state),
                    updated_at=now, version=alert.c.version + 1))  # fmt: skip
                if reset_state:
                    conn.execute(delete(alert_state).where(alert_state.c.alert_id == member.id))
            own = {k: fields[k] for k in ("name", "delivery", "digest_min") if k in fields}
            _check_delivery(own.get("delivery", row.delivery))
            conn.execute(update(alert_group).where(alert_group.c.id == group_id).values(
                **shared, **own, status=spec.status_after_edit(row.status, reset_state),
                status_reason=row.status_reason if row.status == "active" else "",
                updated_at=now, version=version + 1))  # fmt: skip
        return self.group(principal, group_id)

    def move_group(
        self, principal: str, group_id: int, version: int, move: str, now: int,
        *, fit: Callable[[frozenset[str], int, list[str]], str | None] | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """The owner's pause, resume or restart of a group: the group and every member that is in
        the status the move is for change together. A resume or restart adds Active alerts, so
        it is held to the limits by ``fit`` as a new group is."""
        who = self._who(principal)
        start, end = MOVES[move]
        with self._tx() as conn:
            row = _group_for_update(conn, who, group_id, version, check_version=False)
            if row.status != start:
                raise GroupRefused(
                    f"This alert is already {'paused' if end == 'paused' else 'active'}."
                    if row.status == end
                    else "This alert cannot be moved from here."
                )
            if row.version != version:
                raise VersionConflict("try again")
            moving = conn.execute(select(alert.c.id, alert.c.instrument_key).where(
                alert.c.group_id == group_id, alert.c.principal == who,
                alert.c.status == start)).all()  # fmt: skip
            if end == "active":
                _admit(conn, who, fit, [m.instrument_key for m in moving])
            ids = [m.id for m in moving]
            conn.execute(update(alert).where(alert.c.id.in_(ids)).values(
                status=end, status_reason="", updated_at=now, version=alert.c.version + 1))  # fmt: skip
            conn.execute(update(alert_group).where(alert_group.c.id == group_id).values(
                status=end, status_reason="", updated_at=now, version=version + 1))  # fmt: skip
        return self.group(principal, group_id)

    def stop_group(self, principal: str, group_id: int, reason: str, now: int) -> bool:
        """The service stopped a group itself (its list was deleted): the group and every member
        that is Active or Paused stop with ``reason``. The version stays, as an engine stop's
        does. False when the group is not there or has stopped already."""
        who = self._who(principal)
        with self._tx() as conn:
            done = conn.execute(update(alert_group).where(
                alert_group.c.id == group_id, alert_group.c.principal == who,
                alert_group.c.status != "stopped").values(
                status="stopped", status_reason=reason, updated_at=now)).rowcount  # fmt: skip
            if done:
                conn.execute(update(alert).where(
                    alert.c.group_id == group_id, alert.c.principal == who,
                    alert.c.status != "stopped").values(
                    status="stopped", status_reason=reason, updated_at=now))  # fmt: skip
        return bool(done)

    def delete_group(self, principal: str, group_id: int) -> bool:
        """The group, its members and their state go; their history stays in the log."""
        who = self._who(principal)
        with self._tx() as conn:
            ids = select(alert.c.id).where(alert.c.group_id == group_id, alert.c.principal == who)
            conn.execute(delete(alert_state).where(alert_state.c.alert_id.in_(ids)))
            conn.execute(delete(alert).where(alert.c.group_id == group_id,
                                             alert.c.principal == who))  # fmt: skip
            return bool(conn.execute(delete(alert_group).where(
                alert_group.c.id == group_id, alert_group.c.principal == who)).rowcount)  # fmt: skip

    def sync_group(
        self, principal: str, group_id: int, now: int, *, add: list[Mapping[str, Any]],
        remove: list[int], covered: int, left_out: list[str], synced_version: str | None,
        fit: Callable[[frozenset[str], int, list[str]], str | None] | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """The list changed: ``add`` become members (each in the group's status), ``remove`` (alert
        ids of this group) go with their state, and what the group covers and when it was last in
        step are written, all in one transaction. The group's version stays: it counts the owner's
        edits. A group that is not Active adds nothing to the limits and is not held to them.
        ``note`` (when given) is the card's words for an Active group: frozen, or how far it
        covers; an empty one clears them."""
        who = self._who(principal)
        with self._tx() as conn:
            row = _group_for_update(conn, who, group_id, None)
            mine = alert.c.group_id == group_id
            gone = select(alert.c.id).where(mine, alert.c.principal == who, alert.c.id.in_(remove))
            conn.execute(delete(alert_state).where(alert_state.c.alert_id.in_(gone)))
            conn.execute(delete(alert).where(mine, alert.c.principal == who,
                                             alert.c.id.in_(remove)))  # fmt: skip
            if row.status == "active":
                _admit(conn, who, fit, [m["instrument_key"] for m in add])
            _add_members(conn, who, group_id, add, now, status=row.status)
            conn.execute(update(alert_group).where(alert_group.c.id == group_id).values(
                covered=covered, left_out=json.dumps(list(left_out)),
                synced_version=synced_version, synced_at=now, updated_at=now,
                status_reason=note if note is not None and row.status == "active"
                else row.status_reason))  # fmt: skip
        return self.group(principal, group_id)

    def mark_synced(
        self, principal: str, group_id: int, synced_version: str | None, now: int
    ) -> bool:
        """The group's list holds what it held when the lists version moved for another list: only
        the version it is in step with, and when, are written (v0.9.0 review L1). The group's own
        version and ``updated_at`` stay. False when the group is not there."""
        who = self._who(principal)
        with self._tx() as conn:
            done = conn.execute(update(alert_group).where(
                alert_group.c.id == group_id, alert_group.c.principal == who).values(
                synced_version=synced_version, synced_at=now)).rowcount  # fmt: skip
        return bool(done)

    def group(self, principal: str, group_id: int) -> dict[str, Any] | None:
        query = select(alert_group).where(
            alert_group.c.id == group_id, alert_group.c.principal == self._who(principal)
        )
        with self._read() as conn:
            row = conn.execute(query).mappings().first()
        return _group_row(row) if row else None

    def groups(self, principal: str) -> list[dict[str, Any]]:
        query = select(alert_group).where(alert_group.c.principal == self._who(principal))
        with self._read() as conn:
            rows = conn.execute(query.order_by(alert_group.c.id)).mappings().all()
        return [_group_row(row) for row in rows]

    def group_members(self, principal: str, group_id: int) -> list[dict[str, Any]]:
        """The group's alerts, by id."""
        query = select(alert).where(
            alert.c.group_id == group_id, alert.c.principal == self._who(principal)
        )
        with self._read() as conn:
            rows = conn.execute(query.order_by(alert.c.id)).mappings().all()
        return [_alert_row(row) for row in rows]

    # ---- state -----------------------------------------------------------------------------
    def states(self, principal: str) -> dict[int, State]:
        query = select(alert_state).where(alert_state.c.principal == self._who(principal))
        with self._read() as conn:
            rows = conn.execute(query).mappings().all()
        return {row["alert_id"]: _state(row) for row in rows}

    def save_states(self, principal: str, states: Mapping[int, tuple[int, State]], now: int) -> int:
        """The 1 s flush (Book.changed): alert id -> (the version it was judged at, its state).
        A state is saved only while the alert is at that version; one judged before an edit, or
        for a deleted alert, is dropped."""
        who = self._who(principal)
        with self._tx() as conn:
            query = select(alert.c.id, alert.c.version).where(alert.c.principal == who)
            versions = dict(conn.execute(query).tuples().all())
            saved = 0
            for alert_id, (version, state) in states.items():
                if versions.get(alert_id) == version:
                    _put_state(conn, who, alert_id, state, now)
                    saved += 1
        return saved

    def looks(self, principal: str) -> dict[int, Look]:
        """What each position alert last knew of its position (step 4)."""
        query = select(alert_position).where(alert_position.c.principal == self._who(principal))
        with self._read() as conn:
            rows = conn.execute(query).mappings().all()
        return {row["alert_id"]: Look(*(row[name] for name in Look._fields)) for row in rows}

    def save_look(self, principal: str, alert_id: int, look: Look, now: int) -> bool:
        """A position alert's newest look at its position; False for a deleted alert."""
        who = self._who(principal)
        with self._tx() as conn:
            held = conn.execute(
                select(alert.c.id).where(alert.c.id == alert_id, alert.c.principal == who)
            ).first()
            if held is not None:
                _put_look(conn, who, alert_id, look, now)
        return held is not None

    # ---- the log ---------------------------------------------------------------------------
    def record_fire(
        self,
        principal: str,
        fire: Fire,
        state: State | None,
        *,
        title: str,
        line: str,
        value: str,
        level: str,
        channels: Mapping[str, bool],
        status: str | None = None,
        status_reason: str = "",
        detail: str = "",
        note: str = "",
    ) -> int | None:
        """One fire with its state (and its stop), once: the event id, or None when its claim
        was already told. The state and the stop apply only while the alert is Active at the
        version the fire was decided on (``fire.version``); ``state`` None keeps the saved one
        (a fire recorded again later, whose state the Book has saved since). ``title``,
        ``detail`` and ``note`` are the toast's words and ``line`` the Telegram line, all frozen
        as they were at the fire."""
        who = self._who(principal)
        if status is not None:
            _status(status)
        with self._tx() as conn:
            row = conn.execute(
                select(
                    alert.c.symbol, alert.c.exchange, alert.c.kind, alert.c.version, alert.c.status
                ).where(alert.c.id == fire.alert_id, alert.c.principal == who)
            ).first()
            if row is None:
                raise NotFound()
            event_id = _log(conn, who, fire.claim, channels, fire.at, {
                "alert_id": fire.alert_id, "session": fire.session, "fired_at": fire.at,
                "trade_time": fire.trade_time, "symbol": row.symbol, "exchange": row.exchange,
                "kind": row.kind, "title": title, "line": line, "detail": detail, "note": note,
                "value": value, "level": level,
                # not in paise (grain.per_rupee): ``value`` and ``level`` have it in words
                "value_paise": None if row.exchange in FINER else fire.value,
                "level_paise": None if row.exchange in FINER else fire.level,
                "found_later": int(fire.found_later is not None), "opening": int(fire.opening),
                "test": 0,
            })  # fmt: skip
            if row.version == fire.version and row.status == "active":
                if state is not None:
                    _put_state(conn, who, fire.alert_id, state, fire.at)
                if status is not None:
                    _set_status(
                        conn, who, fire.alert_id, fire.version, status, status_reason, fire.at
                    )
        return event_id

    def record_screener(
        self,
        principal: str,
        claim: str,
        *,
        title: str,
        line: str,
        detail: str,
        note: str,
        now: int,
        channels: Mapping[str, bool],
    ) -> int | None:
        """A screener digest (M9.18), logged like a fire under its once-only claim
        (``scr:<screen_id>:<run_key>``): the event id, or None when already told (a retried
        post). ``alert_id`` 0 and kind ``screener``: no table changes (screener design 4.4)."""
        who = self._who(principal)
        with self._tx() as conn:
            return _log(conn, who, claim, channels, now, {
                "alert_id": 0, "session": 0, "fired_at": now, "trade_time": None,
                "symbol": "", "exchange": "", "kind": "screener", "title": title, "line": line,
                "detail": detail, "note": note, "value": None, "level": None,
                "value_paise": None, "level_paise": None, "found_later": 0, "opening": 0,
                "test": 0,
            })  # fmt: skip

    def record_test(
        self,
        principal: str,
        title: str,
        line: str,
        now: int,
        channels: Mapping[str, bool],
        detail: str = "",
    ) -> int:
        """A test from the Settings sheet, logged like a fire so its deliveries show."""
        who = self._who(principal)
        with self._tx() as conn:
            return _log(conn, who, f"test:{uuid.uuid4().hex}", channels, now, {
                "alert_id": 0, "session": 0, "fired_at": now, "trade_time": None,
                "symbol": "", "exchange": "", "kind": "test", "title": title, "line": line,
                "detail": detail, "note": "", "value": None, "level": None, "value_paise": None,
                "level_paise": None, "found_later": 0,
                "opening": 0, "test": 1,
            })  # fmt: skip

    def set_delivery(
        self,
        principal: str,
        event_id: int,
        channel: str,
        status: str,
        reason: str,
        now: int,
        attempts: int | None = None,
    ) -> bool:
        """A channel's result for one event (the outbox's on_result, the push's answer)."""
        if status not in DELIVERY:
            raise ValueError(f"not a delivery status: {status!r}")
        values = {"status": status, "reason": reason, "updated_at": now}
        if attempts is not None:
            values["attempts"] = attempts
        key = alert_delivery.c
        with self._tx() as conn:
            return bool(
                conn.execute(
                    update(alert_delivery)
                    .where(
                        key.event_id == event_id,
                        key.channel == channel,
                        key.principal == self._who(principal),
                    )  # fmt: skip
                    .values(**values)
                ).rowcount
            )

    def deliveries(self, principal: str, event_ids) -> dict[int, dict[str, dict[str, Any]]]:
        """Event id -> channel -> its delivery, for these events (what a settled one became)."""
        who = self._who(principal)
        ids = sorted({int(event_id) for event_id in event_ids})
        with self._read() as conn:
            return _deliveries_of(conn, who, ids)

    def events(
        self,
        principal: str,
        *,
        before: int | None = None,
        limit: int = 50,
        alert_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """The log, newest first, a page at a time, with each event's deliveries."""
        query = select(alert_event).where(alert_event.c.principal == self._who(principal))
        if before is not None:
            query = query.where(alert_event.c.id < before)
        if alert_id is not None:
            query = query.where(alert_event.c.alert_id == alert_id)
        query = query.order_by(alert_event.c.id.desc()).limit(max(1, min(int(limit), 200)))
        return self._with_deliveries(principal, query)

    def events_since(self, principal: str, after: int, limit: int = 200) -> list[dict[str, Any]]:
        """What fired after event ``after``, oldest first: the app catching up on reconnect."""
        query = (
            select(alert_event)
            .where(alert_event.c.principal == self._who(principal), alert_event.c.id > after)
            .order_by(alert_event.c.id)
            .limit(max(1, min(int(limit), 500)))
        )
        return self._with_deliveries(principal, query)

    def event_by_claim(self, principal: str, claim: str) -> dict[str, Any] | None:
        """The event recorded under ``claim``, with its deliveries, or None. A write reported as
        failed may still have committed: the runtime asks before it tells (review A7.l)."""
        query = select(alert_event).where(
            alert_event.c.principal == self._who(principal), alert_event.c.claim == claim
        )
        found = self._with_deliveries(principal, query)
        return found[0] if found else None

    def pending(self, principal: str, channel: str) -> list[dict[str, Any]]:
        """Events whose delivery on ``channel`` is still pending (after a restart)."""
        who = self._who(principal)
        query = (
            select(alert_event)
            .join(alert_delivery, alert_delivery.c.event_id == alert_event.c.id)
            .where(
                alert_event.c.principal == who,
                alert_delivery.c.channel == channel,
                alert_delivery.c.status == "pending",
            )  # fmt: skip
            .order_by(alert_event.c.id)
        )
        return self._with_deliveries(principal, query)

    # ---- settings and market facts ---------------------------------------------------------
    def prefs(self, principal: str) -> dict[str, bool]:
        query = select(prefs_table).where(prefs_table.c.principal == self._who(principal))
        with self._read() as conn:
            row = conn.execute(query).mappings().first()
        return {"telegram": bool(row["telegram"]), "app": bool(row["app"])} if row else {
            "telegram": True, "app": True}  # fmt: skip

    def set_prefs(self, principal: str, *, telegram: bool, app: bool, now: int) -> dict[str, bool]:
        values = {"telegram": int(bool(telegram)), "app": int(bool(app)), "updated_at": now}
        stmt = sqlite_insert(prefs_table).values(principal=self._who(principal), **values)
        with self._tx() as conn:
            conn.execute(stmt.on_conflict_do_update(index_elements=["principal"], set_=values))
        return self.prefs(principal)

    def put_baseline(
        self, principal: str, key: str, session: int, days: int, value: float, now: int
    ) -> None:
        """An instrument's N-day average volume for a session (volume alerts)."""
        self._who(principal)
        values = {"days": days, "value": value, "fetched_at": now}
        stmt = sqlite_insert(baseline_table).values(instrument_key=key, session=session, **values)
        with self._tx() as conn:
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=["instrument_key", "session"], set_=values
                )
            )

    def baseline(self, principal: str, key: str, session: int) -> tuple[int, float] | None:
        self._who(principal)
        query = select(baseline_table.c.days, baseline_table.c.value).where(
            baseline_table.c.instrument_key == key, baseline_table.c.session == session
        )
        with self._read() as conn:
            row = conn.execute(query).first()
        return (row.days, row.value) if row else None

    def open_pause(self, principal: str, started_at: int, cause: str) -> int:
        self._who(principal)
        with self._tx() as conn:
            stmt = insert(pause_table).values(started_at=started_at, cause=cause)
            return conn.execute(stmt).inserted_primary_key[0]

    def close_pause(self, principal: str, pause_id: int, ended_at: int) -> None:
        self._who(principal)
        with self._tx() as conn:
            conn.execute(
                update(pause_table).where(pause_table.c.id == pause_id).values(ended_at=ended_at)
            )

    def pauses(self, principal: str, since: int) -> tuple[Pause, ...]:
        """Pauses that reach past ``since`` (the session's start), oldest first."""
        self._who(principal)
        p = pause_table.c
        query = select(p.started_at, p.ended_at, p.cause).where(
            or_(p.started_at >= since, p.ended_at.is_(None), p.ended_at > since)
        )
        with self._read() as conn:
            rows = conn.execute(query.order_by(p.started_at, p.id)).all()
        return tuple(Pause(row.started_at, row.ended_at, row.cause) for row in rows)

    def open_pauses(self, principal: str) -> list[tuple[int, int, str]]:
        """(row id, start, cause) of each pause never closed: a run that stopped inside it."""
        self._who(principal)
        p = pause_table.c
        query = select(p.id, p.started_at, p.cause).where(p.ended_at.is_(None)).order_by(p.id)
        with self._read() as conn:
            return [(row.id, row.started_at, row.cause) for row in conn.execute(query)]

    def seen(self, principal: str) -> int | None:
        """The last moment market alerts were known to be checking (written every 10 s)."""
        self._who(principal)
        query = select(meta_table.c.value).where(meta_table.c.name == "market_seen")
        with self._read() as conn:
            return conn.execute(query).scalar()

    def set_seen(self, principal: str, at: int) -> None:
        self._who(principal)
        stmt = sqlite_insert(meta_table).values(name="market_seen", value=at)
        with self._tx() as conn:
            conn.execute(stmt.on_conflict_do_update(index_elements=["name"], set_={"value": at}))

    def unjudged(self, principal: str) -> tuple[dict[str, int], dict[str, dict[int, int]]]:
        """What the owner was told of alerts that could not be judged (unjudged.py): each cause's last
        session, and the alerts of a message whose second is still owed, with since when."""
        self._who(principal)
        query = select(meta_table).where(meta_table.c.name.startswith(_UNJUDGED, autoescape=True))
        days, owed = {}, {}
        with self._read() as conn:
            for name, value in conn.execute(query):
                cause, _, alert_id = name.removeprefix(_UNJUDGED).partition("|")
                if alert_id:
                    owed.setdefault(cause, {})[int(alert_id)] = value
                else:
                    days[cause] = value
        return days, owed

    def set_unjudged(
        self, principal: str, cause: str, session: int, owed: Mapping[int, int]
    ) -> None:
        """A cause was told in ``session``, or its second message is owed to nobody any more."""
        self._who(principal)
        name = f"{_UNJUDGED}{cause}"
        stmt = sqlite_insert(meta_table).values(name=name, value=session)
        with self._tx() as conn:
            conn.execute(delete(meta_table).where(
                meta_table.c.name.startswith(f"{name}|", autoescape=True)))  # fmt: skip
            conn.execute(
                stmt.on_conflict_do_update(index_elements=["name"], set_={"value": session})
            )
            for alert_id, since in owed.items():
                conn.execute(
                    sqlite_insert(meta_table).values(name=f"{name}|{alert_id}", value=since)
                )

    # ---- upkeep ----------------------------------------------------------------------------
    def cutoff(self, now: int) -> int:
        """Events fired before this instant are forgotten at ``now``: never later than
        ``keep_days`` back, and earlier while the financial-year rule still holds them."""
        return min(now - self.keep_days * DAY_MS, fy_floor(now))

    def prune(self, now: int) -> int:
        """Drop events, deliveries and pauses older than keep_days and from before the oldest
        financial year still held (``fy_floor``), whichever is earlier; baselines over 10 days."""
        cutoff = self.cutoff(now)
        old = select(alert_event.c.id).where(alert_event.c.fired_at < cutoff)
        with self._tx() as conn:
            removed = conn.execute(
                delete(alert_delivery).where(alert_delivery.c.event_id.in_(old))
            ).rowcount
            removed += conn.execute(
                delete(alert_event).where(alert_event.c.fired_at < cutoff)
            ).rowcount
            removed += conn.execute(
                delete(pause_table).where(pause_table.c.started_at < cutoff)
            ).rowcount
            removed += conn.execute(
                delete(baseline_table).where(
                    baseline_table.c.fetched_at < now - BASELINE_DAYS * DAY_MS
                )
            ).rowcount
        return removed

    def close(self) -> None:
        self.engine.dispose()

    def consistent(self, read):
        """``read()`` on this store; on a lock-free (immutable) open it is done again once if the
        file or its log changed while it ran, for a writer may have been mid-commit (review L4)."""
        if not (self.read_only and "immutable=1" in str(self.engine.url)):
            return read()
        for _ in range(2):
            before = _file_state(self.path)
            found = read()
            if _file_state(self.path) == before:
                break
        return found

    # ---- inside ----------------------------------------------------------------------------
    def _move(
        self,
        principal: str,
        alert_id: int,
        version: int,
        move: str,
        now: int,
        look: Look | None = None,
    ) -> dict:
        """A pause, resume or restart, accepted only from the status it is for, checked in the
        write transaction: an engine stop keeps the version, so a screen still showing Active
        holds a current version, and its Pause must not wipe "Fired once" for a Resume to undo
        (a Once alert would fire twice). The status is checked before the version, so a stale
        screen reads what the alert is now."""
        who = self._who(principal)
        mine = and_(alert.c.id == alert_id, alert.c.principal == who)
        with self._tx() as conn:
            row = conn.execute(select(alert).where(mine)).mappings().first()
            if row is None:
                raise NotFound()
            why = _refusal(move, row, now)
            if why is not None:
                raise Refused(why)
            if row["version"] != version:
                raise VersionConflict("try again")
            conn.execute(
                update(alert)
                .where(mine)
                .values(
                    status=MOVES[move][1], status_reason="", updated_at=now, version=version + 1
                )  # fmt: skip
            )
            _put_look(conn, who, alert_id, look, now)
        return self.alert(principal, alert_id)

    def _who(self, principal: str) -> str:
        if principal not in self.principals:
            raise UnknownPrincipal(f"this store does not serve {principal!r}")
        return principal

    def _with_deliveries(self, principal: str, query) -> list[dict[str, Any]]:
        who = self._who(principal)
        with self._read() as conn:
            rows = [dict(row) for row in conn.execute(query).mappings().all()]
            found = _deliveries_of(conn, who, [row["id"] for row in rows])
        for row in rows:
            for flag in ("found_later", "opening", "test"):
                row[flag] = bool(row[flag])
            row["deliveries"] = found[row["id"]]
        return rows

    @contextlib.contextmanager
    def _tx(self) -> Iterator:
        if self.read_only:
            raise StoreError(WORDS["read_only"], "opened read-only")
        try:
            with self.writer.begin() as conn:
                yield conn
        except (OSError, SQLAlchemyError) as exc:
            raise StoreError(WORDS["written"], _cause(exc)) from exc

    @contextlib.contextmanager
    def _read(self) -> Iterator:
        try:
            with self.engine.connect() as conn:
                yield conn
        except (OSError, SQLAlchemyError) as exc:
            raise StoreError(WORDS["read"], _cause(exc)) from exc


#: What the owner reads when the record fails: what still works and what to check, never the
#: system's own message (StoreError.cause keeps that for the log).
WORDS = {
    "opened": "Market alerts are off: their record could not be opened. Order alerts carry on. "
    "Check that the server has free disk space.",
    "written": "This could not be saved to the market alert record. Alerts already set are still "
    "checked. Try again in a minute; if it keeps failing, check that the server has free disk "
    "space.",
    "read": "The market alert record could not be read just now. Alerts already set are still "
    "checked. Try again in a minute; if it keeps failing, check that the server has free disk "
    "space.",
    "missing": "There is no market alert record yet: sudarshan-alerts makes it when market "
    "alerts first start.",
    "older": "The market alert record is from an older release (version {found}; this one reads "
    "version {known}). Start sudarshan-alerts once to bring it up to date, then try again.",
    "read_only": "The market alert record was opened only to read: nothing can be saved here.",
}


def _params(params: Mapping[str, Any]) -> str:
    return json.dumps(params, sort_keys=True, separators=(",", ":"))


def own_params(params: Mapping[str, Any], held: Mapping[str, Any]) -> dict[str, Any]:
    """A group's params as one member keeps them: with what its own say of its instrument."""
    return dict(params) | {name: held[name] for name in MEMBER_PARAMS if name in held}


def _plain(fields: Mapping[str, Any]) -> dict[str, Any]:
    """An edit's shared fields as a definition for ``_definition`` (which wants every one)."""
    return {name: fields.get(name) for name in GROUP_SHARED} | {"params": fields.get("params", {})}


def _check_delivery(delivery: str) -> str:
    if delivery not in GROUP_DELIVERY:
        raise ValueError(f"not a list alert delivery: {delivery!r}")
    return delivery


def _group_values(fields: Mapping[str, Any]) -> dict[str, Any]:
    values = {name: fields.get(name) for name in GROUP_FIELDS}
    values["params"] = _params(fields["params"])
    values["left_out"] = json.dumps(list(fields.get("left_out") or []))
    values["delivery"] = _check_delivery(values["delivery"] or "first_then_digest")
    values["digest_min"] = values["digest_min"] or 5
    values["note"], values["cooldown_s"] = values["note"] or "", values["cooldown_s"] or 0
    values["covered"] = values["covered"] or 0
    return values


def _group_row(row) -> dict[str, Any]:
    out = dict(row)
    out["params"], out["left_out"] = json.loads(out["params"]), json.loads(out["left_out"])
    return out


def _group_for_update(conn, who: str, group_id: int, version: int | None, *, check_version=True):
    row = conn.execute(select(alert_group).where(
        alert_group.c.id == group_id, alert_group.c.principal == who)).first()  # fmt: skip
    if row is None:
        raise NotFound()
    if check_version and version is not None and row.version != version:
        raise VersionConflict()
    return row


def _admit(conn, who: str, fit, new_keys: list[str]) -> None:
    """Refuse, in the write transaction, what ``fit`` says does not fit: it sees the instruments
    and Active alerts in use as this transaction reads them."""
    if fit is None:
        return
    held = conn.execute(select(alert.c.instrument_key, alert.c.kind).where(
        alert.c.principal == who, alert.c.status == "active")).tuples().all()  # fmt: skip
    words = fit(chain.followed(held), len(held), new_keys)
    if words:
        raise GroupLimit(words)


def _add_members(conn, who, group_id, members, now, status: str = "active") -> None:
    rows = [_definition(m) | {"principal": who, "status": status, "status_reason": "",
                              "created_at": now, "updated_at": now, "version": 1,
                              "group_id": group_id} for m in members]  # fmt: skip
    if rows:
        conn.execute(insert(alert), rows)


def _status(status: str) -> str:
    if status not in STATUSES:
        raise ValueError(f"not an alert status: {status!r}")
    return status


def _refusal(move: str, row: Mapping[str, Any], now: int) -> str | None:
    """Why the owner's ``move`` does not apply to the alert as it is now; None when it does."""
    status, (start, end) = row["status"], MOVES[move]
    if status == start:
        return _ended(row, now) if move == "restart" else None
    if status == end:
        return (
            "This alert is already paused." if end == "paused" else "This alert is already active."
        )
    if status == "paused":  # a restart
        return "This alert is paused. Use Resume to check it again."
    reason = row["status_reason"]
    stopped = f"This alert has stopped ({reason})." if reason else "This alert has stopped."
    if move == "pause":
        return f"{stopped} There is nothing to pause."
    return f"{stopped} Use Restart to check it again."


def _ended(row: Mapping[str, Any], now: int) -> str | None:
    """A Stopped alert cannot restart past its contract's expiry or its end date."""
    stop = stop_reason(spec.Alert.of(_alert_row(row)), now)
    if stop is None:
        return None
    if stop.code == "expired":
        expiry = date.fromisoformat(row["expiry"])
        return (
            f"This alert's contract expired on {expiry.day} {expiry:%b}, so it cannot be checked "
            "again. Set a new alert on a contract that is still trading."
        )
    return "This alert's end date has passed. Change the end date, then restart it."


def _definition(fields: Mapping[str, Any]) -> dict[str, Any]:
    values = {name: fields.get(name) for name in DEFINITION}
    values["params"] = _params(fields["params"])
    if values["channels"] is not None:
        values["channels"] = json.dumps(values["channels"], sort_keys=True)
    values["note"] = values["note"] or ""
    values["cooldown_s"] = values["cooldown_s"] or 0
    return values


def _alert_row(row) -> dict[str, Any]:
    out = dict(row)
    out["params"] = json.loads(out["params"])
    out["channels"] = json.loads(out["channels"]) if out["channels"] else None
    return out


def _set_status(
    conn,
    who: str,
    alert_id: int,
    version: int,
    status: str,
    reason: str,
    now: int,
    was: str = "active",
) -> bool:
    """The engine's own stop or pause, while the alert is still ``was`` at ``version``. The
    version stays: it counts the owner's edits, and editing an alert that stopped itself is no
    conflict."""
    return bool(
        conn.execute(
            update(alert)
            .where(
                alert.c.id == alert_id,
                alert.c.principal == who,
                alert.c.version == version,
                alert.c.status == was,
            )  # fmt: skip
            .values(status=status, status_reason=reason, updated_at=now)
        ).rowcount
    )


def _deliveries_of(conn, who: str, ids: list[int]) -> dict[int, dict[str, dict[str, Any]]]:
    """Event id -> channel -> its delivery, an empty map for an event with none."""
    found: dict[int, dict[str, dict[str, Any]]] = {event_id: {} for event_id in ids}
    if ids:
        d = alert_delivery.c
        query = select(alert_delivery).where(d.event_id.in_(ids), d.principal == who)
        for row in conn.execute(query).mappings():
            found[row["event_id"]][row["channel"]] = {
                name: row[name] for name in ("status", "reason", "attempts", "updated_at")
            }
    return found


def _state(row) -> State:
    """A stored row as the engine's state, with an open interest alert's base or the strikes a chain
    alert's last reading was of, when it has one (a value this release cannot read is none: the next
    figure sets it)."""
    state = State(*(row[name] for name in STATE_FIELDS))
    try:
        kept = json.loads(row["base"]) if row["base"] else None
        held = chain.unpack(kept)
        if held is None and kept:
            held = Base(int(kept[0]), int(kept[1]), int(kept[2]), str(kept[3]))
    except (ValueError, TypeError, IndexError, KeyError):
        held = None
    return state._replace(derived=held) if held is not None else state


def _put_state(conn, who: str, alert_id: int, state: State, now: int) -> None:
    held = state.derived
    kept = (list(held) if held.__class__ is Base
            else chain.pack(held) if held.__class__ is chain.Seen else None)  # fmt: skip
    values = dict(zip(STATE_FIELDS, state[:9], strict=True)) | {
        "updated_at": now, "base": json.dumps(kept) if kept is not None else None}  # fmt: skip
    stmt = sqlite_insert(alert_state).values(alert_id=alert_id, principal=who, **values)
    conn.execute(stmt.on_conflict_do_update(index_elements=["alert_id"], set_=values))


def _put_look(conn, who: str, alert_id: int, look: Look | None, now: int) -> None:
    if look is None:
        return
    values = look._asdict() | {"principal": who, "updated_at": now}
    stmt = sqlite_insert(alert_position).values(alert_id=alert_id, **values)
    conn.execute(stmt.on_conflict_do_update(index_elements=["alert_id"], set_=values))


def _log(conn, who: str, claim: str, channels: Mapping[str, bool], now: int, values) -> int | None:
    """The event under its claim, with a delivery row per channel; None if already told."""
    stmt = sqlite_insert(alert_event).values(principal=who, claim=claim, **values)
    result = conn.execute(stmt.on_conflict_do_nothing(index_elements=["claim"]))
    if result.rowcount != 1:
        return None
    event_id = result.lastrowid
    for channel, on in channels.items():
        conn.execute(
            insert(alert_delivery).values(
                event_id=event_id,
                channel=channel,
                principal=who,
                status="pending" if on else "off",
                reason="" if on else OFF_REASON,
                attempts=0,
                updated_at=now,
            )  # fmt: skip
        )
    return event_id
