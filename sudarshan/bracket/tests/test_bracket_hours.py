"""An instrument's facts as the server watch is given them (M5.20): its feed key, lot, price step and
its own trading hours, from the real instrument list and the real market calendar on a throwaway
database. Rows T1, T2, T4 and T6 of README.md's table stand on these hours; the other tests of the
sender use made-up ones."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from sudarshan.autologin.schedule import IST
from sudarshan.bracket import sender

#: Contracts no other suite puts in the instrument list: one pytest process shares it.
NIFTY, STOCK, SHARE = "NIFTY29DEC2631250CE", "WATCHCO29DEC261500PE", "WATCHCO"
ROWS = [
    {"symbol": NIFTY, "brsymbol": NIFTY, "name": "NIFTY", "exchange": "NFO", "brexchange": "NSE_FO",
     "token": "NSE_FO|90001", "lotsize": 65, "instrumenttype": "CE", "tick_size": 0.05,
     "expiry": "29-DEC-26", "strike": 31250.0},
    {"symbol": STOCK, "brsymbol": STOCK, "name": "WATCHCO", "exchange": "NFO",
     "brexchange": "NSE_FO", "token": "NSE_FO|90002", "lotsize": 500, "instrumenttype": "PE",
     "tick_size": 0.05, "expiry": "29-DEC-26", "strike": 1500.0},
    {"symbol": SHARE, "brsymbol": "WATCHCO-EQ", "name": "WATCHCO", "exchange": "NSE",
     "brexchange": "NSE_EQ", "token": "NSE_EQ|INE000W01010", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05},
    {"symbol": "OLDFEED", "brsymbol": "OLDFEED", "name": "OLDFEED", "exchange": "NSE",
     "brexchange": "NSE_EQ", "token": "12345", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05},
]  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def _lists():
    from database.market_calendar_db import init_db as init_calendar
    from database.symbol import SymToken, db_session, init_db

    init_db()
    init_calendar()
    for row in ROWS:
        if SymToken.query.filter_by(symbol=row["symbol"], exchange=row["exchange"]).first() is None:
            db_session.add(SymToken(**row))
    db_session.commit()
    db_session.remove()


def at(day: str, clock: str) -> int:
    return int(datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=IST).timestamp() * 1000)


def hours(symbol: str, day: str, clock: str = "10:00", exchange: str = "NFO") -> tuple:
    session = sender.instrument(exchange, symbol, at(day, clock))["session"]
    told = lambda ms: datetime.fromtimestamp(ms / 1000, IST).strftime("%d %b %H:%M") if ms else None  # noqa: E731
    return (told(session["start_ms"]), told(session["end_ms"]), told(session["next_start_ms"]),
            session["last"], session["stopped"])  # fmt: skip


def test_the_contracts_own_key_lot_and_step():
    found = sender.instrument("NFO", NIFTY, at("2026-12-23", "10:00"))
    assert (found["key"], found["lot"], found["tick"]) == ("NSE_FO|90001", 65, 0.05)
    assert sender.instrument("NSE", SHARE, at("2026-12-23", "10:00"))["key"].startswith("NSE_EQ|")
    assert sender.instrument("NFO", "NOSUCH29DEC26100CE", at("2026-12-23", "10:00")) is None
    assert sender.instrument("NSE", "OLDFEED", at("2026-12-23", "10:00")) is None, "no feed key"


def test_t2_shares_stop_at_1530_and_futures_and_options_at_1545():
    assert hours(SHARE, "2026-12-23", exchange="NSE") == (
        "23 Dec 09:15", "23 Dec 15:30", "24 Dec 09:15", False, False)  # fmt: skip
    for symbol in (NIFTY, STOCK):
        assert hours(symbol, "2026-12-23") == (
            "23 Dec 09:15", "23 Dec 15:45", "24 Dec 09:15", False, False)  # fmt: skip


def test_t1_a_weekend_and_a_holiday_have_no_hours_and_name_the_next_open():
    from database.market_calendar_db import get_effective_session_window

    assert get_effective_session_window(date(2026, 12, 25), "NFO") is None, "Christmas is listed"
    assert hours(NIFTY, "2026-12-24")[2] == "28 Dec 09:15"  # the holiday, then the weekend
    assert hours(NIFTY, "2026-12-25") == (None, None, "28 Dec 09:15", False, False)
    assert hours(NIFTY, "2026-12-26")[:3] == (None, None, "28 Dec 09:15")


def test_t4_on_its_expiry_an_index_contract_stops_at_1530_and_a_stocks_at_1545():
    assert hours(NIFTY, "2026-12-29") == ("29 Dec 09:15", "29 Dec 15:30", None, True, False)
    assert hours(STOCK, "2026-12-29") == ("29 Dec 09:15", "29 Dec 15:45", None, True, False)
    assert hours(NIFTY, "2026-12-29", "15:30")[4] is True, "stopped at its own close"
    assert hours(STOCK, "2026-12-29", "15:30")[4] is False
    assert hours(STOCK, "2026-12-29", "15:45")[4] is True
    assert hours(NIFTY, "2026-12-30") == (None, None, None, False, True)


def test_t6_a_special_session_has_its_own_hours():
    from database.market_calendar_db import Holiday, get_effective_session_window

    days = [row.holiday_date for row in Holiday.query.filter_by(holiday_type="SPECIAL_SESSION").all()
            if get_effective_session_window(row.holiday_date, "NSE")]  # fmt: skip
    assert days, "the calendar lists the Muhurat session"
    window = get_effective_session_window(days[0], "NSE")
    noon = at(days[0].isoformat(), "12:00")
    session = sender.instrument("NSE", SHARE, noon)["session"]
    assert (session["start_ms"], session["end_ms"]) == (window["start_ms"], window["end_ms"])
    assert session["end_ms"] - session["start_ms"] < 3 * 3_600_000, "not a whole day's hours"
