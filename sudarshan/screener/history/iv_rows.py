"""``iv_daily``'s worked-out days in screener.db (M9.25, D9): which sessions hold a row, and new rows that
take nobody's place."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import insert, select


def held(tx: Any, underlying: str) -> set[int]:
    """The sessions with a row, measured or worked out, with an IV or with the reason it has none."""
    t = tx._t("iv_daily")
    return set(tx.conn.execute(select(t.c.session).where(t.c.underlying == underlying)).scalars())


def fill(tx: Any, rows: Sequence[Mapping[str, Any]]) -> int:
    """Worked-out days, each only where no row is; how many were written."""
    t = tx._t("iv_daily")
    return sum(
        tx.conn.execute(insert(t).prefix_with("OR IGNORE").values(**row)).rowcount for row in rows
    )


__all__ = ["fill", "held"]
