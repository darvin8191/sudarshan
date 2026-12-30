"""The market's day for the runtime (M10.1): sessions, the trading day before, the CAS keys.

Built only from sessions.py through TradingCalendar (review A7.a-c, cross-design X11):

- a day's sessions come from ``is_trading_day`` and its own window in the extra-days file. A
  weekday that trades anyway (not a holiday) and is given a window too would need two sessions a
  day, which sessions.py does not hold yet: that day keeps its usual hours and the added window is
  refused loudly (one ERROR a day), never the other way round, which would leave 09:15-15:30
  unchecked;
- the trading day before is ``sessions.previous_trading_day`` (Mon 9 Nov 2026 -> Sun 8 Nov);
- the runtime asks again every CHECK_S and at IST midnight, so a changed calendar file counts
  within half a minute.

CAS keys (cross-design X6a): the cash stocks among the alerts' keys whose company has stock
futures in the master contract (``fno_stocks``: NFO futures in OpenAlgo's symtoken, read
read-only), from 7 Dec 2026 too (sessions.closes_by_auction). The master is read at
start and each morning at MASTER_AT, after the day's login has downloaded it.

Expiry days (``expiry_days``, a time alert's "expiry days"): the dates in the NFO and BFO
symbols of the same master, by underlying, read with the CAS keys.

An index's options (``option_rows``), for the alerts on its chain (chains.py), from the same master.

MCX and currency (evening.py) keep calendars of their own: ``others`` is the one the price feed holds its
socket by (sudarshan/feed/markets.py, the file it keeps), so an alert is never judged on another day's
hours than the feed's. Until the feed has read it from Upstox, NSE's trading days stand in, and
``calendar_note`` says so. They are asked only by an alert on one of them.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from sudarshan.alerts.market import evening, sessions
from sudarshan.alerts.market.sessions import Session
from sudarshan.autologin.schedule import IST, TradingCalendar, window_text
from sudarshan.feed.markets import MarketDays

log = logging.getLogger("sudarshan.alerts.market")

#: How often the calendar is asked again for today's sessions.
CHECK_S = 30.0
#: IST minutes: the master contract is read again each day at 09:00, after the 08:35-08:55 login.
MASTER_AT = 9 * 60
#: An OpenAlgo future: [Base][DDMMMYY]FUT.
_FUTURE = re.compile(r"(?P<base>.+?)\d{2}[A-Z]{3}\d{2}FUT")
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
#: An OpenAlgo derivative: [Base][DDMMMYY]FUT or [Base][DDMMMYY][Strike][CE|PE].
_DERIVATIVE = re.compile(
    rf"(?P<base>.+?)(?P<d>\d{{2}})(?P<m>{'|'.join(_MONTHS)})(?P<y>\d{{2}})"
    r"(?:FUT|\d+(?:\.\d+)?(?:CE|PE))"
)


class MasterUnavailable(Exception):
    """OpenAlgo's master contract could not be read."""


#: How far a day before, or the next session, is looked for.
HORIZON_DAYS = 15


class Days:
    def __init__(self, calendar: TradingCalendar, market_days: Path | None = None):
        self.calendar = calendar
        #: MCX's and currency's days, as the feed keeps them; without a file NSE's stand in.
        self.others = MarketDays(market_days, calendar)
        self._refused: set[date] = set()

    def window(self, day: date) -> tuple[int, int] | None:
        """The day's own window when sessions.py can use it; an added one is refused."""
        cal = self.calendar
        window = cal.day_window(day)
        if window is not None and cal.trades_anyway(day):
            if day not in self._refused:
                self._refused = {day}  # told once a day; only the latest day is kept
                log.error(
                    "%s trades its usual hours and the extra-days file adds a window %s to it: "
                    "market alerts check the usual hours only and not the added window, until "
                    "they can hold two sessions in one day",
                    day, window_text(window),
                )  # fmt: skip
            return None
        return window

    def of(self, day: date) -> tuple[dict[str, Session], int]:
        """(session key -> session, the trading day before as YYYYMMDD or 0)."""
        trading = self.calendar.is_trading_day(day)
        found = sessions.sessions_of(day, trading_day=trading, window=self.window(day))
        before = sessions.previous_trading_day(day, self.calendar.is_trading_day)
        return found, sessions.day_key(before) if before else 0

    # ---- MCX and currency (evening.py) ------------------------------------------------------------
    def other(self, grid: str, day: date) -> Session | None:
        """The session of an MCX or currency contract's ``grid`` on ``day``; None: closed."""
        span = self.others.span(grid.partition("+")[0], day)
        return None if span is None else evening.session_on(grid, day, span)

    def session_on(self, grid: str, day: date) -> Session | None:
        """Any alert's session on a day: NSE's and BSE's as ``of`` gives them."""
        if grid.partition("+")[0] in evening.SEGMENTS:
            return self.other(grid, day)
        segment, _, auction = grid.partition("+")
        return sessions.session(segment, day, trading_day=self.calendar.is_trading_day(day),
                                window=self.window(day), auction=bool(auction))  # fmt: skip

    def before(self, grid: str, day: date) -> tuple[int, int]:
        """The session before ``day``'s of an MCX or currency grid: (its day as YYYYMMDD, its end in
        epoch ms); (0, 0) when none is in sight."""
        for back in range(1, HORIZON_DAYS + 1):
            found = self.other(grid, day - timedelta(days=back))
            if found is not None:
                return found.key, found.end
        return 0, 0

    def whole_before(self, grid: str, day: date) -> int:
        """The last day before ``day`` with the grid's usual hours (YYYYMMDD; 0: none in sight). An
        evening alone may leave no day candle of its own in the history."""
        for back in range(1, HORIZON_DAYS + 1):
            earlier = day - timedelta(days=back)
            found, usual = self.other(grid, earlier), evening.session_on(grid, earlier)
            if found is not None and found == usual:
                return found.key
        return 0

    def candles_on(self, grid: str, day: date) -> tuple[Session | None, bool]:
        """How the history's candles of ``day`` lie on an MCX or currency grid (past.read_of): its
        session and whether it kept other hours. A day its calendar has closed, with candles in the
        history all the same, is taken at the usual hours."""
        found, usual = self.other(grid, day), evening.session_on(grid, day)
        return (usual, True) if found is None else (found, found != usual)

    def next_other(self, grid: str, after_ms: int) -> Session | None:
        """The grid's first session starting after ``after_ms`` (sessions.next_session's twin)."""
        first = datetime.fromtimestamp(after_ms / 1000, IST).date()
        for ahead in range(HORIZON_DAYS + 1):
            found = self.other(grid, first + timedelta(days=ahead))
            if found is not None and found.start > after_ms:
                return found
        return None


def cas_keys(alerts, day: date, fno: frozenset[str]) -> frozenset[str]:
    """The keys among ``alerts`` (spec.Alert) that close by auction on ``day``."""
    return frozenset(
        alert.key
        for alert in alerts
        if sessions.closes_by_auction(alert.segment, day, derivatives=alert.symbol in fno)
    )


def fno_stocks(db_path: Path) -> frozenset[str]:
    """The companies with stock futures in OpenAlgo's master contract (NFO, ``...FUT``), read
    read-only; index futures are left out. Raises MasterUnavailable, also when the master holds
    none: OpenAlgo's download empties the table and commits before it inserts the new rows, and
    "no stock closes by auction" read in that moment would hold for the whole day (review M4)."""
    from database.symbol import SymToken

    symbols = _symbols(db_path, SymToken.exchange == "NFO", SymToken.symbol.like("%FUT"))
    bases = {match["base"] for s in symbols if (match := _FUTURE.fullmatch(s or ""))}
    stocks = frozenset(bases - set(sessions.INDEX_UNDERLYINGS))
    if not stocks:
        raise MasterUnavailable(f"{db_path}: no stock futures in the master contract")
    return stocks


def expiry_days(db_path: Path) -> dict[str, frozenset[int]]:
    """Underlying (NIFTY, SENSEX, a stock) -> the days (YYYYMMDD) its futures or options expire,
    from the NFO and BFO symbols of OpenAlgo's master contract, the date from the symbol, read
    read-only. Raises MasterUnavailable, also when the master holds none (read mid-download)."""
    from database.symbol import SymToken

    found: dict[str, set[int]] = {}
    for symbol in _symbols(db_path, SymToken.exchange.in_(("NFO", "BFO"))):
        if match := _DERIVATIVE.fullmatch(symbol or ""):
            day = 20_000_000 + int(match["y"]) * 10_000 + _MONTHS.index(match["m"]) * 100 + 100
            found.setdefault(match["base"], set()).add(day + int(match["d"]))
    if not found:
        raise MasterUnavailable(f"{db_path}: no futures or options in the master contract")
    return {base: frozenset(days) for base, days in found.items()}


def option_rows(db_path: Path, underlying: str, exchange: str) -> list[dict]:
    """The calls and puts of one index in OpenAlgo's master contract, every expiry, as
    ``screener.universe.listing_of`` reads a row; read read-only. Names that only start as this one
    does (NIFTYNXT50 for NIFTY) are among them. Raises MasterUnavailable, also while OpenAlgo is
    downloading the master: the table is being filled, and half a chain looks like a whole one."""
    from sqlalchemy import select

    from database.symbol import SymToken
    from sudarshan.screener.universe import Master

    said = Master(db_path).download()
    if said is not None and said[0] == "downloading":
        raise MasterUnavailable(f"{db_path}: the master contract is being downloaded")
    names = ("symbol", "exchange", "token", "name", "expiry", "strike", "lotsize", "tick_size")
    query = select(*(getattr(SymToken, name) for name in names), SymToken.instrumenttype).where(
        SymToken.exchange == exchange,
        SymToken.instrumenttype.in_(("CE", "PE")),
        SymToken.symbol.like(f"{underlying}%"),
    )
    return _read(db_path, query, lambda found: [dict(row) for row in found.mappings()])


def _symbols(db_path: Path, *where) -> list[str]:
    """The symbols of OpenAlgo's master contract that match ``where``, read read-only."""
    from sqlalchemy import select

    from database.symbol import SymToken

    return _read(db_path, select(SymToken.symbol).where(*where), lambda r: r.scalars().all())


def _read(db_path: Path, query, take):
    """``take`` of the query's result on OpenAlgo's database, opened read-only."""
    from sqlalchemy.exc import SQLAlchemyError

    from database.engine_factory import create_db_engine
    from sudarshan.alerts.owner import database_urls

    for url in database_urls(db_path):
        engine = create_db_engine(url)
        try:
            with engine.connect() as conn:
                return take(conn.execute(query))
        except SQLAlchemyError:
            continue
        finally:
            engine.dispose()
    raise MasterUnavailable(str(db_path))
