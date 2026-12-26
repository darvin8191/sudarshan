"""The past days for the replay check (check.py), from a screener.db opened read-only: what the runs
of a recorded day had in front of its candles, the 15-minute candles of earlier days with them.
Tonight's reading has replaced the rows since, with the same days; only a split between the two can
make a replayed run differ from the service's."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from . import m15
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
            _put_15(conn, book, read.key, session)
    book.on = True
    return book


def _put_15(conn: Any, book: Book, key: str, session: int) -> None:
    """The 15-minute candles before ``session``; none in a file from before they were kept."""
    asked = {"k": key, "s": session}
    try:
        found = conn.execute(
            text("SELECT session, packed FROM m15_day WHERE key = :k AND session < :s"), asked
        ).all()
        shares = conn.execute(
            text("SELECT old_shares_to FROM m15_read WHERE key = :k"), {"k": key}
        ).scalar()
    except SQLAlchemyError:
        return
    if found:
        book.put_m15(key, {day: m15.unpack(packed) for day, packed in found}, 0)
    book.old_shares_m15(key, shares or 0)


__all__ = ["book_from"]
