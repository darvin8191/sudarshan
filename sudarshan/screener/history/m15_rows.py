"""The queries on step 9's tables, the 15-minute candles of earlier days, over an open ``Tx``
(store.py): the store's own thread and transactions, no other way in.

A session's candles are one packed row (m15.pack), written with the instrument's ``m15_read`` in one
transaction, so a stop between two requests loses nothing that was answered.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from dataclasses import replace as with_values
from typing import Any

from sqlalchemy import delete, insert, select

from .rows import OK


@dataclass(frozen=True, slots=True)
class Read15:
    """How the reading of one instrument's 15-minute candles stands: its ``m15_read`` row."""

    key: str
    symbol: str
    state: str = OK
    #: Why the last try gave nothing new (settle.CUT, LATE, a governor kind); None: it did.
    trouble: str | None = None
    #: The newest session the last answer should have held and did not (0: none).
    stuck_at: int = 0
    #: Upstox has nothing usable of this session and the ones before it (0: not found so), and
    #: since when; asked again after a week.
    floor: int = 0
    floor_at: int = 0
    #: The last session whose volume counts the shares of before a split (0: none does).
    old_shares_to: int = 0
    tries: int = 0
    #: Not asked again before this (epoch ms).
    next_at: int = 0
    read_at: int | None = None
    updated_at: int = 0

    def with_(self, **values: Any) -> Read15:
        return with_values(self, **values)


FIELDS = tuple(Read15.__dataclass_fields__)


def put(tx, read: Read15) -> None:
    t = tx._t("m15_read")
    tx.conn.execute(
        insert(t).prefix_with("OR REPLACE").values(**{name: getattr(read, name) for name in FIELDS})
    )


def reads(tx) -> dict[str, Read15]:
    """Every instrument's reading, by key."""
    t = tx._t("m15_read")
    found = tx.conn.execute(select(*(t.c[name] for name in FIELDS)).order_by(t.c.key))
    return {row[0]: Read15(*row) for row in found}


def sessions_of(tx, key: str) -> list[tuple[int, bytes]]:
    """(session, packed candles) held of an instrument, oldest first."""
    t = tx._t("m15_day")
    found = tx.conn.execute(
        select(t.c.session, t.c.packed).where(t.c.key == key).order_by(t.c.session)
    )
    return [(row[0], row[1]) for row in found]


def keep(tx, key: str, sessions: Mapping[int, bytes], since: int) -> None:
    """Sessions in place of what was held of them; those before ``since`` go."""
    t = tx._t("m15_day")
    tx.conn.execute(delete(t).where(t.c.key == key, t.c.session < since))
    if sessions:
        tx.conn.execute(
            insert(t).prefix_with("OR REPLACE"),
            [{"key": key, "session": s, "packed": packed} for s, packed in sessions.items()],
        )


def forget(tx, keys: Iterable[str]) -> int:
    """Instruments no longer kept."""
    gone = 0
    for key in keys:
        for name in ("m15_day", "m15_read"):
            t = tx._t(name)
            gone += tx.conn.execute(delete(t).where(t.c.key == key)).rowcount
    return gone


__all__ = ["FIELDS", "Read15", "forget", "keep", "put", "reads", "sessions_of"]
