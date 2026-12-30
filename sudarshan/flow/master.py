"""Which instrument is meant, from OpenAlgo's master contract (D17).

The master contract is ``symtoken`` in ``openalgo.db``, filled by Upstox's daily download: ``token`` is
the instrument key (``NSE_FO|49081``), ``expiry`` reads ``27-JAN-27`` and ``tick_size`` is in rupees.
The file is opened read-only, the way the alerts, the portfolio and the screener open it
(``sudarshan.alerts.owner.database_urls``), one question per connection, on the store's thread. Nothing
of Upstox is asked.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any, NamedTuple

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database.engine_factory import create_db_engine
from sudarshan import regimes
from sudarshan.alerts.owner import database_urls
from sudarshan.flow import contract as c
from sudarshan.flow.rows import FUTURE, OPTION, SHARE, USUAL_TICK, paise

log = logging.getLogger("sudarshan.flow")

_COLUMNS = "symbol, exchange, token, name, expiry, lotsize, instrumenttype, tick_size"


class Instrument(NamedTuple):
    """One instrument as the count and the page need it. ``tick`` in paise, ``expiry`` YYYY-MM-DD."""

    key: str
    symbol: str
    exchange: str
    kind: str
    name: str
    expiry: str | None
    lot: int | None
    tick: int
    #: ``NIFTY`` or ``BANKNIFTY`` when it is counted as that index's near future.
    near: str | None = None

    @property
    def id(self) -> str:
        return self.near or c.id_of(self.symbol, self.exchange)


class MasterUnavailable(RuntimeError):
    """The master contract could not be read, or is empty (it is being downloaded)."""


def _date(value: Any) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip().upper(), "%d-%b-%y").date()
    except ValueError:
        return None


def _of(row: Any, near: str | None = None) -> Instrument | None:
    mark = str(row["instrumenttype"] or "").upper()
    derivative = row["exchange"] in c.DERIVATIVES
    kind = {"FUT": FUTURE, "CE": OPTION, "PE": OPTION}.get(mark) if derivative else SHARE
    expiry = _date(row["expiry"]) if derivative else None
    if kind is None or not row["token"] or (derivative and expiry is None):
        return None
    lot = row["lotsize"]
    return Instrument(
        key=row["token"],
        symbol=row["symbol"],
        exchange=row["exchange"],
        kind=kind,
        name=row["name"] or row["symbol"],
        expiry=expiry.isoformat() if expiry else None,
        lot=lot if isinstance(lot, int) and lot > 0 else None,
        tick=paise(row["tick_size"]) or USUAL_TICK,
        near=near,
    )


class Master:
    """Reads ``symtoken`` read-only; every question opens a connection and closes it."""

    def __init__(self, db_path: Path, engine_factory: Callable[[str], Any] = create_db_engine):
        self.db_path = Path(db_path)
        self._factory = engine_factory

    def _query(self, where: str, **params: Any) -> list[Any]:
        if not self.db_path.is_file():  # opening a missing file would make an empty one
            raise MasterUnavailable("there is no openalgo.db")
        last: Exception | None = None
        for url in database_urls(self.db_path):
            made = self._factory(url)
            try:
                with made.connect() as conn:
                    sql = text(f"SELECT {_COLUMNS} FROM symtoken WHERE {where}")
                    return list(conn.execute(sql, params).mappings().all())
            except SQLAlchemyError as exc:
                last = exc
            finally:
                made.dispose()
        raise MasterUnavailable(type(last).__name__) from last

    def near_futures(self, today: date) -> dict[str, Instrument]:
        """NIFTY's and BANKNIFTY's future that expires first, on or after ``today``."""
        rows = self._query("exchange = 'NFO' AND instrumenttype = 'FUT' AND symbol LIKE '%NIFTY%'")
        best: dict[str, Instrument] = {}
        for row in rows:
            name = regimes.underlying_of(row["symbol"] or "")
            found = _of(row, near=name) if name in c.NEAR else None
            if found is None or found.expiry < today.isoformat():
                continue
            if name not in best or found.expiry < best[name].expiry:
                best[name] = found
        return best

    def find(self, symbol: str, exchange: str) -> Instrument | None:
        """The share, future or option of this name; a share's plain equity series first."""
        rows = self._query("symbol = :symbol AND exchange = :exchange", symbol=symbol,
                           exchange=exchange)  # fmt: skip
        if not rows and not self._query("exchange = :exchange LIMIT 1", exchange=exchange):
            raise MasterUnavailable("the list is empty")
        rows.sort(key=lambda row: (row["instrumenttype"] or "EQ") != "EQ")
        found = (_of(row) for row in rows)
        return next((each for each in found if each is not None), None)
