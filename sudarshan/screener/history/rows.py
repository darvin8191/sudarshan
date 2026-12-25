"""The queries on step 8's tables, over an open ``Tx`` (store.py): the store's own thread and
transactions, no other way in.

``replace`` writes an instrument's days whole: the rows it had go in the same transaction, so a
half-written read is never left behind and days of two footings never stand together.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from dataclasses import replace as with_values
from typing import Any

from sqlalchemy import delete, func, insert, select

from .days import Day

#: How an instrument's read stands (``Read.state``): complete up to the session asked; Upstox
#: did not have that session yet; the last try failed; Upstox refused this instrument; it has no
#: candle at all.
OK, WAITING, FAILED, REFUSED, EMPTY = "ok", "waiting", "failed", "refused", "empty"
STATES = (OK, WAITING, FAILED, REFUSED, EMPTY)
#: Rows go in and out this many at a time at most: one instrument's days.
_COLUMNS = ("session", "o", "h", "l", "c", "v")


@dataclass(frozen=True, slots=True)
class Read:
    """How the read of one instrument stands: its ``day_read`` row."""

    key: str
    symbol: str
    state: str
    #: Why its earlier days are not used (basis.HOLE, JUMP, SPLIT); None: they are.
    why: str | None = None
    #: Why the last try gave nothing new (settle.CUT, LATE, a governor kind); None: it did.
    trouble: str | None = None
    #: The last session the days held are complete up to (0: none).
    complete_to: int = 0
    #: The first session that may be used; None: every one held.
    usable_from: int | None = None
    #: The last session whose volume counts the shares of before a split; None: none does.
    old_shares_to: int | None = None
    #: The last ex-date seen while the market traded, and the exchange's previous close that day.
    seen_session: int | None = None
    seen_close: int | None = None
    tries: int = 0
    #: Not asked again before this (epoch ms).
    next_at: int = 0
    read_at: int | None = None
    updated_at: int = 0

    def with_(self, **values: Any) -> Read:
        return with_values(self, **values)


_FIELDS = tuple(Read.__dataclass_fields__)


def replace(tx, key: str, days: Sequence[Day]) -> int:
    """The instrument's days, in place of the ones it had."""
    t = tx._t("day_candle")
    tx.conn.execute(delete(t).where(t.c.key == key))
    if days:
        tx.conn.execute(
            insert(t),
            [dict(zip(_COLUMNS, day, strict=True), key=key) for day in days],
        )
    return len(days)


def days_of(tx, key: str) -> tuple[Day, ...]:
    t = tx._t("day_candle")
    found = tx.conn.execute(
        select(*(t.c[name] for name in _COLUMNS)).where(t.c.key == key).order_by(t.c.session)
    )
    return tuple(Day(*row) for row in found)


def put(tx, read: Read) -> None:
    t = tx._t("day_read")
    tx.conn.execute(
        insert(t)
        .prefix_with("OR REPLACE")
        .values(**{name: getattr(read, name) for name in _FIELDS})
    )


def reads(tx) -> dict[str, Read]:
    """Every instrument's read, by key."""
    t = tx._t("day_read")
    found = tx.conn.execute(select(*(t.c[name] for name in _FIELDS)).order_by(t.c.key))
    return {row[0]: Read(*row) for row in found}


def forget(tx, keys: Iterable[str]) -> int:
    """Instruments no longer kept: their days and their read."""
    gone = 0
    for key in keys:
        for name in ("day_candle", "day_read"):
            t = tx._t(name)
            gone += tx.conn.execute(delete(t).where(t.c.key == key)).rowcount
    return gone


def entry_keys(tx, since: int) -> list[tuple[str, str]]:
    """(key, symbol) of every instrument a screen's entry was made on from the session ``since``
    on: its next sessions are measured, whatever the screen looks at today (M9.20)."""
    t = tx._t("entry")
    found = select(t.c.key, t.c.symbol).where(t.c.session >= since).distinct().order_by(t.c.key)
    return [(row[0], row[1]) for row in tx.conn.execute(found)]


def counts(tx) -> dict[str, int]:
    """How much is held (/health)."""
    days, reads_ = tx._t("day_candle"), tx._t("day_read")
    return {
        "days": int(tx.conn.execute(select(func.count()).select_from(days)).scalar() or 0),
        "instruments": int(tx.conn.execute(select(func.count()).select_from(reads_)).scalar() or 0),
    }


__all__ = [
    "EMPTY", "FAILED", "OK", "REFUSED", "STATES", "WAITING", "Read", "counts", "days_of",
    "entry_keys", "forget", "put", "reads", "replace",
]  # fmt: skip
