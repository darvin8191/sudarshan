"""The automation database: strategies, their state and one line per alert (M12.1).

The tables are in schema.py. The engine comes from OpenAlgo's ``database.engine_factory``
(NullPool, and inside OpenAlgo the cooperative SQLite lock wait that keeps the eventlet hub
running); every use is ``with self._session() as session``. The store creates what is missing
when first used, for a dev checkout; deployments get it from
upgrade/migrate_sudarshan_automation.py.

Two writes here are claims, and both are one statement against a unique index:

- ``claim_alert`` inserts the alert's row before any order is sent; a second delivery of the same
  alert loses the insert and is a repeat;
- ``set_state`` makes a strategy Active only if no other strategy that is not Stopped owns the
  same contract and product in the same mode.

A link's token is never kept: only its SHA-256 and its last four characters.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database.engine_factory import create_db_engine
from utils import real_threading
from utils.lazy import LazyInit
from utils.logging import get_logger

from . import contract
from . import model as m
from .schema import AlertRow, StateRow, StrategyRow, create_missing, default_path

logger = get_logger(__name__)

PAYLOAD_KEEP = 1024
SENTENCE_KEEP = 600
#: How long an alert's line is kept (the design's figure), and the most lines kept for one
#: strategy: a leaked link can add 60 lines a minute, and must not be able to fill the disk.
KEEP_DAYS = 90
KEEP_ROWS = 20_000
#: The most deleted strategies the page lists. One whose last line has gone is not listed at all.
DELETED_SHOWN = 50
#: A strategy that was not deleted.
_KEPT = StrategyRow.deleted_ms.is_(None)


class Conflict(Exception):
    """The strategy was changed after the page read it (its version moved on)."""


class Missing(Exception):
    """No such strategy, or one that was deleted."""


class Taken(Exception):
    """Another strategy that is not Stopped owns the contract. ``other`` is its name."""

    def __init__(self, other: str):
        super().__init__(other)
        self.other = other


def now_ms() -> int:
    return int(time.time() * 1000)


def new_token() -> str:
    """A link's token: 32 random bytes, URL-safe, behind its prefix. Shown once."""
    return contract.TOKEN_PREFIX + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _strategy(row: StrategyRow) -> m.Strategy:
    return m.from_row(m.Strategy, row)


def _row(session, strategy_id: int) -> StrategyRow | None:
    """A strategy's row, or ``None`` when there is none or it was deleted. Every read by id that is
    not of the alert log goes through here."""
    row = session.get(StrategyRow, strategy_id)
    return None if row is None or row.deleted_ms is not None else row


def _state(row: StateRow | None, strategy_id: int) -> m.State:
    return m.State(strategy_id) if row is None else m.from_row(m.State, row)


class AutomationStore:
    """The automation database at ``path`` (``schema.default_path()`` when omitted)."""

    def __init__(self, path: Path | str | None = None):
        self._path = Path(path) if path else None
        self._engine = None
        self._factory = None
        self._lock = real_threading.Lock()  # reference work only, never across a database call

    @property
    def path(self) -> Path:
        return self._path or default_path()

    def _session(self):
        factory = self._factory
        if factory is None:
            engine, built = self._prepare()  # database work, outside any lock
            with self._lock:
                if self._factory is None:
                    self._engine, self._factory, engine = engine, built, None
                factory = self._factory
            if engine is not None:  # another caller prepared it first
                engine.dispose()
        return factory()

    def _prepare(self):
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        # hide_parameters: a failed statement's error text must not carry a token's hash or an
        # alert's text into log/errors.jsonl.
        engine = create_db_engine(f"sqlite:///{path}", hide_parameters=True)
        try:
            create_missing(engine)
        except BaseException:
            engine.dispose()
            raise
        return engine, sessionmaker(bind=engine, expire_on_commit=False)

    def dispose(self) -> None:
        """Close the engine (tests; the app keeps one for its life)."""
        with self._lock:
            engine, self._engine, self._factory = self._engine, None, None
        if engine is not None:
            engine.dispose()

    # -- strategies ---------------------------------------------------------------------------

    def create(self, columns: dict[str, Any]) -> tuple[m.Strategy, str]:
        """A new strategy, Sandbox and Stopped, with its link's token (returned once)."""
        token, at = new_token(), now_ms()
        row = StrategyRow(
            **columns,
            token_sha256=token_hash(token),
            token_tail=token[-4:],
            state=m.STOPPED,
            mode=m.SANDBOX,
            created_ms=at,
            updated_ms=at,
            set_ms=at,
            version=1,
        )
        with self._session() as session:
            session.add(row)
            try:
                session.flush()
                session.add(StateRow(strategy_id=row.id))
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise contract.Refused(
                    "Another strategy already has this name. Choose a different one.", "name"
                ) from exc
            return _strategy(row), token

    def count(self) -> int:
        with self._session() as session:
            mine = select(func.count()).select_from(StrategyRow).where(_KEPT)
            return session.scalar(mine) or 0

    def strategies(self) -> list[m.Strategy]:
        with self._session() as session:
            rows = session.scalars(select(StrategyRow).where(_KEPT).order_by(StrategyRow.id)).all()
            return [_strategy(row) for row in rows]

    def strategy(self, strategy_id: int) -> m.Strategy | None:
        with self._session() as session:
            row = _row(session, strategy_id)
            return None if row is None else _strategy(row)

    def by_token(self, token: str) -> m.Strategy | None:
        """The strategy a link's token belongs to. The lookup is by hash; the token is not kept."""
        with self._session() as session:
            row = session.scalar(
                select(StrategyRow).where(StrategyRow.token_sha256 == token_hash(token), _KEPT)
            )
            return None if row is None else _strategy(row)

    def state(self, strategy_id: int) -> m.State:
        with self._session() as session:
            return _state(session.get(StateRow, strategy_id), strategy_id)

    def both(self, strategy_id: int) -> tuple[m.Strategy, m.State] | None:
        """The strategy and its state in one read."""
        with self._session() as session:
            row = _row(session, strategy_id)
            if row is None:
                return None
            return _strategy(row), _state(session.get(StateRow, strategy_id), strategy_id)

    def _write(self, strategy_id: int, version: int | None, values: dict[str, Any]) -> m.Strategy:
        """One versioned update. ``version`` None writes whatever version is there (the intake's
        own changes, made under the strategy's lock)."""
        with self._session() as session:
            where = [StrategyRow.id == strategy_id, _KEPT]
            if version is not None:
                where.append(StrategyRow.version == version)
            try:
                done = session.execute(
                    update(StrategyRow)
                    .where(*where)
                    .values(**values, updated_ms=now_ms(), version=StrategyRow.version + 1)
                )
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise self._why_refused(strategy_id, values, exc) from exc
            row = session.get(StrategyRow, strategy_id)
            if row is None or (done.rowcount != 1 and row.deleted_ms is not None):
                raise Missing(strategy_id)
            if done.rowcount != 1:
                raise Conflict(strategy_id)
            return _strategy(row)

    def _why_refused(self, strategy_id: int, values: dict[str, Any], exc: IntegrityError):
        text = str(getattr(exc, "orig", exc))
        if "auto_strategy.name" in text:
            return contract.Refused(
                "Another strategy already has this name. Choose a different one.", "name"
            )
        return Taken(self._owner_of_contract(strategy_id, values))

    def _owner_of_contract(self, strategy_id: int, values: dict[str, Any]) -> str:
        with self._session() as session:
            mine = session.get(StrategyRow, strategy_id)
            if mine is None:
                return ""
            want = {
                key: values.get(key, getattr(mine, key))
                for key in ("mode", "contract_key", "product")
            }
            other = session.scalar(
                select(StrategyRow.name).where(
                    StrategyRow.id != strategy_id,
                    StrategyRow.state != m.STOPPED,
                    StrategyRow.mode == want["mode"],
                    StrategyRow.contract_key == want["contract_key"],
                    StrategyRow.product == want["product"],
                )
            )
            return other or ""

    def update(self, strategy_id: int, version: int, columns: dict[str, Any]) -> m.Strategy:
        return self._write(strategy_id, version, columns)

    def set_state(
        self, strategy_id: int, version: int | None, state: str, why: str | None = None
    ) -> m.Strategy:
        """Active, exits only or Stopped. Raises ``Taken`` when another strategy owns the
        contract."""
        return self._write(strategy_id, version, {"state": state, "stopped_why": why})

    def clear_mark(self, strategy_id: int) -> None:
        """Forget the time of the newest alert applied: the next alert is judged on its own. The
        owner's New link and Start do this, holding the strategy's lock."""
        self.write_state(strategy_id, {"last_fired_s": None})

    def set_mode(self, strategy_id: int, version: int, mode: str) -> m.Strategy:
        return self._write(strategy_id, version, {"mode": mode})

    def replace_token(self, strategy_id: int, version: int) -> tuple[m.Strategy, str]:
        """A new link. From the commit on, the old one answers as a link nobody made."""
        token = new_token()
        strategy = self._write(
            strategy_id, version, {"token_sha256": token_hash(token), "token_tail": token[-4:]}
        )
        return strategy, token

    def delete(self, strategy_id: int, version: int, at_ms: int) -> None:
        """Take a strategy away and keep its alert lines, in one write: Stopped, its link nobody's,
        its name and its contract free for another. Call it holding the strategy's lock."""
        self._write(
            strategy_id,
            version,
            {
                "deleted_ms": at_ms,
                "deleted_name": StrategyRow.name,  # the row's own, read by the same statement
                "name": f"#{strategy_id}",
                "state": m.STOPPED,
                "stopped_why": "deleted",
                "token_sha256": token_hash(new_token()),  # of a token nobody was given
                "token_tail": "",
            },
        )

    #: An alert whose order went, or may have gone.
    _ORDERED = ("sent", "not_confirmed")
    _ORDER_COLUMNS = (
        AlertRow.received_ms, AlertRow.exchange, AlertRow.symbol, AlertRow.target, AlertRow.mode,
        AlertRow.order_id,
    )  # fmt: skip

    def orders_since(self, strategy_id: int, since_ms: int) -> list[dict[str, Any]]:
        """The strategy's alerts from ``since_ms`` on whose order went, or may have, entries and
        exits alike, oldest first: when each came, its contract, its target, the mode it was sent in
        and its order's id (``None`` when the answer was not confirmed)."""
        with self._session() as session:
            rows = session.execute(
                select(*self._ORDER_COLUMNS)
                .where(
                    AlertRow.strategy_id == strategy_id,
                    AlertRow.received_ms >= since_ms,
                    AlertRow.verdict.in_(self._ORDERED),
                )
                .order_by(AlertRow.id)
            ).mappings()
            return [dict(row) for row in rows]

    def last_order_before(self, strategy_id: int, before_ms: int) -> dict[str, Any] | None:
        """The newest such alert that came before ``before_ms``, or ``None``."""
        with self._session() as session:
            row = session.execute(
                select(*self._ORDER_COLUMNS)
                .where(
                    AlertRow.strategy_id == strategy_id,
                    AlertRow.received_ms < before_ms,
                    AlertRow.verdict.in_(self._ORDERED),
                )
                .order_by(AlertRow.id.desc())
                .limit(1)
            ).mappings().first()  # fmt: skip
            return dict(row) if row else None

    def bought(self, strategy_id: int) -> list[dict[str, Any]]:
        """Every contract an entry of the strategy's went to, or may have, in the log that is kept:
        its mode, exchange and symbol, each once."""
        with self._session() as session:
            rows = session.execute(
                select(AlertRow.mode, AlertRow.exchange, AlertRow.symbol)
                .where(
                    AlertRow.strategy_id == strategy_id,
                    AlertRow.target != 0,
                    AlertRow.symbol.is_not(None),
                    AlertRow.verdict.in_(self._ORDERED),
                )
                .distinct()
                .order_by(AlertRow.symbol, AlertRow.mode)
            ).mappings()
            return [dict(row) for row in rows]

    def deleted_since(self, name: str, since_ms: int) -> bool:
        """Whether a strategy deleted from ``since_ms`` on had this name, in any case of letters."""
        with self._session() as session:
            found = session.scalar(
                select(StrategyRow.id)
                .where(
                    StrategyRow.deleted_ms >= since_ms,
                    func.lower(StrategyRow.deleted_name) == name.lower(),
                )
                .limit(1)
            )
            return found is not None

    def deleted(self, limit: int = DELETED_SHOWN) -> list[dict[str, Any]]:
        """Deleted strategies that still have lines in the log, newest first."""
        with self._session() as session:
            rows = session.execute(
                select(StrategyRow.id, StrategyRow.deleted_name, StrategyRow.deleted_ms)
                .where(
                    StrategyRow.deleted_ms.is_not(None),
                    exists().where(AlertRow.strategy_id == StrategyRow.id),
                )
                .order_by(StrategyRow.deleted_ms.desc(), StrategyRow.id.desc())
                .limit(limit)
            ).all()
            return [{"id": id_, "name": name, "deleted_ms": at} for id_, name, at in rows]

    # -- alerts -------------------------------------------------------------------------------

    def claim_alert(
        self,
        strategy_id: int,
        decide: Callable[[m.Strategy, m.State], dict[str, Any] | None],
        day: str,
        token: str | None = None,
    ) -> tuple[m.Strategy, m.State, int | None, dict[str, Any] | None] | None:
        """Read the strategy and its state, let ``decide`` judge them, and write the alert's row,
        all in one transaction. Call it holding the strategy's lock.

        ``decide`` returns the row's columns (with ``claim`` and ``verdict``), or ``None`` to
        write nothing. ``counts`` in them (taken out) adds one to the day's alerts;
        ``state_values`` and ``strategy_values`` (taken out) are written with the row. Returns
        the strategy and state as read, the new row's id and its columns; the id is ``None`` when
        the claim was already there (a repeat: nothing was written). ``None`` when the strategy is
        gone, or when ``token`` is given and is no longer its link's.
        """
        with self._session() as session:
            row = _row(session, strategy_id)
            if row is None or (token is not None and row.token_sha256 != token_hash(token)):
                return None
            state_row = session.get(StateRow, strategy_id)
            if state_row is None:
                state_row = StateRow(strategy_id=strategy_id)
                session.add(state_row)
                session.flush()
            strategy, state = _strategy(row), _state(state_row, strategy_id)
            columns = decide(strategy, state)
            if columns is None:
                session.rollback()
                return strategy, state, None, None
            columns = dict(columns)
            counts = columns.pop("counts", False)
            state_values = columns.pop("state_values", None) or {}
            strategy_values = columns.pop("strategy_values", None) or {}
            alert = AlertRow(strategy_id=strategy_id, **_kept(columns))
            session.add(alert)
            if counts:
                state_values = {
                    **state_values,
                    "day": day,
                    "alerts_today": state.alerts_on(day) + 1,
                }
            for key, value in state_values.items():
                setattr(state_row, key, value)
            if state_values:
                state_row.version = (state_row.version or 0) + 1
            for key, value in strategy_values.items():
                setattr(row, key, value)
            if strategy_values:
                row.version, row.updated_ms = (row.version or 0) + 1, now_ms()
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return strategy, state, None, columns
            return strategy, state, alert.id, columns

    def finish_alert(
        self,
        alert_id: int,
        *,
        verdict: str,
        sentence: str,
        order_id: str | None = None,
        answer_ms: int | None = None,
        state_values: dict[str, Any] | None = None,
        **columns: Any,
    ) -> None:
        """The order's answer on the alert's row, and the state moved on when it should be."""
        with self._session() as session:
            alert = session.get(AlertRow, alert_id)
            if alert is None:
                return
            for key, value in _kept(
                {**columns, "verdict": verdict, "sentence": sentence, "order_id": order_id}
            ).items():
                setattr(alert, key, value)
            alert.answer_ms = answer_ms
            if state_values:
                state_row = session.get(StateRow, alert.strategy_id)
                if state_row is not None:
                    for key, value in state_values.items():
                        setattr(state_row, key, value)
                    state_row.version = (state_row.version or 0) + 1
            session.commit()

    def note_unrecorded(self, alert_id: int, sentence: str) -> None:
        """Only a sentence on a row that stays ``claimed``: its order's answer could not be
        written, and the next alert settles it from the books (intake.settle)."""
        with self._session() as session:
            alert = session.get(AlertRow, alert_id)
            if alert is not None and alert.verdict == "claimed":
                alert.sentence = str(sentence)[:SENTENCE_KEEP]
                session.commit()

    def unsettled(self, strategy_id: int) -> list[dict[str, Any]]:
        """A strategy's rows still ``claimed``, oldest first. Read holding the strategy's lock,
        none of them is being handled: each is an alert whose answer was never written (the
        write failed, or the server stopped), so what its order did is not known."""
        with self._session() as session:
            rows = session.scalars(
                select(AlertRow)
                .where(AlertRow.strategy_id == strategy_id, AlertRow.verdict == "claimed")
                .order_by(AlertRow.id)
                .limit(20)
            ).all()
            return [
                {column.name: getattr(row, column.name) for column in AlertRow.__table__.columns}
                for row in rows
            ]

    def note_alert(self, strategy_id: int, **columns: Any) -> int | None:
        """A line that is no claim: a repeat, or a message that could not be read."""
        if not columns.get("claim"):
            columns["claim"] = f"note|{now_ms()}|{secrets.token_hex(4)}"
        with self._session() as session:
            alert = AlertRow(strategy_id=strategy_id, **_kept(columns))
            session.add(alert)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
            return alert.id

    def write_state(self, strategy_id: int, values: dict[str, Any]) -> None:
        with self._session() as session:
            state_row = session.get(StateRow, strategy_id)
            if state_row is None:
                return
            for key, value in values.items():
                setattr(state_row, key, value)
            state_row.version = (state_row.version or 0) + 1
            session.commit()

    def alerts(
        self, strategy_id: int | None = None, before: int | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        """Alert lines, newest first, without the stored message text or the sender's address."""
        query = select(AlertRow).order_by(AlertRow.id.desc()).limit(max(1, min(limit, 500)))
        if strategy_id is not None:
            query = query.where(AlertRow.strategy_id == strategy_id)
        if before is not None:
            query = query.where(AlertRow.id < before)
        with self._session() as session:
            rows = session.scalars(query).all()
            return [{key: getattr(row, key) for key in contract.ALERT} for row in rows]

    def last_alert(self, strategy_id: int) -> dict[str, Any] | None:
        found = self.alerts(strategy_id, limit=1)
        return found[0] if found else None

    def alert(self, alert_id: int) -> dict[str, Any] | None:
        with self._session() as session:
            row = session.get(AlertRow, alert_id)
            if row is None:
                return None
            return {column.name: getattr(row, column.name) for column in AlertRow.__table__.columns}

    def record(self, strategy_id: int, since_ms: int) -> dict[str, Any]:
        """How a strategy did in the sandbox from ``since_ms`` on, for the step before Live
        (readiness.py): its handled alerts by verdict, how many of the orders sent were exits, and
        the days in India on which it sent one. Counted in the database. A second delivery is no
        alert of its own, and one that came while the strategy was stopped is no rehearsal: both are
        left out. A message that could not be read carries no mode and is counted."""
        india = 19_800_000  # India's time, +5:30, in ms
        mine = (AlertRow.strategy_id == strategy_id, AlertRow.received_ms >= since_ms)
        counted = or_(AlertRow.mode == m.SANDBOX, AlertRow.verdict == "bad_message")
        sent = (AlertRow.mode == m.SANDBOX, AlertRow.verdict == "sent")
        with self._session() as session:
            verdicts = session.execute(
                select(AlertRow.verdict, func.count())
                .where(*mine, counted, AlertRow.verdict.notin_(("repeat", "stopped")))
                .group_by(AlertRow.verdict)
            ).all()
            exits = session.scalar(
                select(func.count()).select_from(AlertRow).where(*mine, *sent, AlertRow.target == 0)
            )
            day = (AlertRow.received_ms + india) // 86_400_000  # whole days in India
            days = session.scalar(select(func.count(func.distinct(day))).where(*mine, *sent))
        return {
            "verdicts": {verdict: int(count) for verdict, count in verdicts},
            "exits": int(exits or 0),
            "days": int(days or 0),
        }

    def prune(self, now_ms: int, keep_days: int = KEEP_DAYS, keep_rows: int = KEEP_ROWS) -> int:
        """Remove alert lines older than ``keep_days``, and for a strategy with more than
        ``keep_rows`` lines its oldest ones. Returns how many went. Never called from an alert's
        own request: the owner's page read asks, once a day (control.listing)."""
        gone = 0
        with self._session() as session:
            cutoff = now_ms - keep_days * 86_400_000
            gone += session.execute(delete(AlertRow).where(AlertRow.received_ms < cutoff)).rowcount
            crowded = (
                session.execute(
                    select(AlertRow.strategy_id)
                    .group_by(AlertRow.strategy_id)
                    .having(func.count() > keep_rows)
                )
                .scalars()
                .all()
            )
            for strategy_id in crowded:
                oldest_kept = session.scalar(
                    select(AlertRow.id)
                    .where(AlertRow.strategy_id == strategy_id)
                    .order_by(AlertRow.id.desc())
                    .limit(1)
                    .offset(keep_rows - 1)
                )
                if oldest_kept is not None:
                    gone += session.execute(
                        delete(AlertRow).where(
                            AlertRow.strategy_id == strategy_id, AlertRow.id < oldest_kept
                        )
                    ).rowcount
            session.commit()
        return gone


def _kept(columns: dict[str, Any]) -> dict[str, Any]:
    """Columns cut to what the table keeps."""
    out = dict(columns)
    if out.get("payload") is not None:
        out["payload"] = str(out["payload"])[:PAYLOAD_KEEP]
    if out.get("sentence") is not None:
        out["sentence"] = str(out["sentence"])[:SENTENCE_KEEP]
    if out.get("claim") is not None:
        out["claim"] = str(out["claim"])[:160]
    return out


#: The process's one store. Its factory only constructs: nothing is opened until it is used.
_shared: LazyInit[AutomationStore] = LazyInit(AutomationStore, "automation-store")


def shared() -> AutomationStore:
    return _shared.get()
