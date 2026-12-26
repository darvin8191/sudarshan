"""The symbol master with a few contracts in it, for one test (M6.9).

Left there for the whole process, they made every other contract unknown to the tests that ran after
these in one database: code takes an empty master for "not downloaded" and one with anything in it for the
whole list, and refuses a contract it does not find.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any


@contextmanager
def listed(contracts: list[dict[str, Any]]) -> Iterator[None]:
    """``contracts`` (columns of ``SymToken``) are listed inside. What was there before stays, and what
    was added for this goes with it."""
    from database.symbol import SymToken, db_session

    added = []
    for contract in contracts:
        where = {name: contract[name] for name in ("symbol", "exchange")}
        if SymToken.query.filter_by(**where).first() is None:
            db_session.add(SymToken(**contract))
            added.append(where)
    db_session.commit()
    db_session.remove()
    try:
        yield
    finally:
        db_session.remove()
        for where in added:
            SymToken.query.filter_by(**where).delete()
        db_session.commit()
        db_session.remove()
