"""The past days for the replay check (check.py), from a screener.db opened read-only: what the runs
of a recorded day had in front of its candles. Tonight's reading has replaced the rows since, with
the same days; only a split between the two can make a replayed run differ from the service's."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .book import Book
from .days import Day
from .reader import SWITCH
from .rows import _FIELDS, Read


def book_from(engine: Any, keys: Iterable[str], session: int) -> Book | None:
    """The days before ``session`` of ``keys``; None when past days are switched off, or the file
    is from before they were kept."""
    book = Book()
    with engine.connect() as conn:
        try:
            on = conn.execute(
                text("SELECT value FROM meta WHERE name = :n"), {"n": SWITCH}
            ).scalar()
            found = conn.execute(text(f"SELECT {', '.join(_FIELDS)} FROM day_read")).all()
        except SQLAlchemyError:
            return None
        if on != "on":
            return None
        wanted = set(keys)
        for row in found:
            read = Read(*row)
            if read.key not in wanted:
                continue
            days = conn.execute(
                text(
                    "SELECT session, o, h, l, c, v FROM day_candle "
                    "WHERE key = :k AND session < :s ORDER BY session"
                ),
                {"k": read.key, "s": session},
            )
            book.put(read, [Day(*day) for day in days] or None)
    book.on = True
    return book


__all__ = ["book_from"]
