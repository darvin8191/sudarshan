"""Upstox's answers, typed by hand (nothing here was ever asked of Upstox by a test).

``FII_SAMPLE`` and ``DII_SAMPLE`` are the sample records of the two pages ``mapping.py`` names. The
cash figures of 14 to 22 Dec 2026 are those Upstox shows everybody on upstox.com/fii-dii-data/, in
crore; what a test needs beyond them (open contracts, other days, months) is invented and round.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
CASH, INDEX_FUT, INDEX_OPT = "NSE_EQ|CASH", "NSE_FO|INDEX_FUTURES", "NSE_FO|INDEX_OPTIONS"
STOCK_FUT, STOCK_OPT = "NSE_FO|STOCK_FUTURES", "NSE_FO|STOCK_OPTIONS"

FII_SAMPLE = {
    "time_stamp": 1777487400000, "buy_amount": 23109.75, "sell_amount": 24642.52,
    "buy_contracts": 353981, "sell_contracts": 384079, "oi_contracts": 7245154,
    "oi_amount": 452650.0, "total_long_contracts": 4021980, "total_short_contracts": 3223174,
    "total_call_long_contracts": 0, "total_put_long_contracts": 0,
    "total_call_short_contracts": 0, "total_put_short_contracts": 0,
}  # fmt: skip
#: The DII page's: its amounts are in rupees, and its time is 21:30 in India (7 May 2025, before
#: the first day the API says it has; ``at`` moves it).
DII_SAMPLE = {**dict.fromkeys(FII_SAMPLE, 0), "time_stamp": 1746633600000,
              "buy_amount": 8523456789.0, "sell_amount": 7234567890.5}  # fmt: skip

#: (day, FII bought, FII sold, DII bought, DII sold), newest first.
PUBLISHED = (
    ("2026-12-22", 11542.58, 14076.89, 15436.64, 12105.20),
    ("2026-12-21", 13769.35, 23199.02, 21493.93, 13839.29),
    ("2026-12-18", 34773.36, 30647.19, 22763.41, 22914.20),
    ("2026-12-17", 14220.80, 12748.14, 15790.01, 14439.52),
    ("2026-12-16", 15165.96, 13181.55, 16890.94, 17317.30),
    ("2026-12-15", 16772.64, 15704.44, 11557.60, 14033.55),
    ("2026-12-14", 15806.22, 14064.23, 14303.37, 13491.04),
)


def at(day: str, clock: str = "00:00") -> int:
    """A moment in India as epoch ms."""
    hour, minute = map(int, clock.split(":"))
    on = date.fromisoformat(day)
    return int(datetime(on.year, on.month, on.day, hour, minute, tzinfo=IST).timestamp()) * 1000


def day_of(record: dict) -> str:
    """The day in India (YYYY-MM-DD) a record is of."""
    return datetime.fromtimestamp(record["time_stamp"] / 1000, IST).date().isoformat()


def cash(day: str, bought: float, sold: float) -> dict:
    return {**dict.fromkeys(FII_SAMPLE, 0), "time_stamp": at(day), "buy_amount": bought,
            "sell_amount": sold}  # fmt: skip


def futures(day: str, long: int, short: int) -> dict:
    return {**dict.fromkeys(FII_SAMPLE, 0), "time_stamp": at(day), "oi_contracts": long + short,
            "total_long_contracts": long, "total_short_contracts": short}  # fmt: skip


def options(day: str, call_long: int, call_short: int, put_long: int, put_short: int) -> dict:
    return {**futures(day, call_long + put_long, call_short + put_short),
            "total_call_long_contracts": call_long, "total_call_short_contracts": call_short,
            "total_put_long_contracts": put_long, "total_put_short_contracts": put_short}  # fmt: skip


def body(**series: list) -> dict:
    names = {"cash": CASH, "index_futures": INDEX_FUT, "index_options": INDEX_OPT,
             "stock_futures": STOCK_FUT, "stock_options": STOCK_OPT}  # fmt: skip
    return {"status": "success", "data": {names[name]: rows for name, rows in series.items()}}


def fii_days(upto: str = "2026-12-22") -> dict:
    """FII's days up to one, cash and futures and options, as one request brings them."""
    days = [row for row in PUBLISHED if row[0] <= upto]
    newest, before = days[0][0], days[1][0]
    return body(
        cash=[cash(d, b, s) for d, b, s, _, _ in days],
        index_futures=[futures(newest, 30_000, 170_000), futures(before, 25_000, 175_000)],
        index_options=[options(newest, 500_000, 300_000, 400_000, 600_000),
                       options(before, 400_000, 400_000, 500_000, 500_000)],
        stock_futures=[futures(newest, 4_000_000, 3_000_000), futures(before, 3_900_000, 3_100_000)],
        stock_options=[options(newest, 90_000, 110_000, 60_000, 40_000)],
    )  # fmt: skip


def dii_days(upto: str = "2026-12-22", rupees: bool = True) -> dict:
    """DII's days up to one: in rupees, as its page's sample is, or in crore."""
    unit = 1e7 if rupees else 1
    return body(cash=[cash(d, b * unit, s * unit) for d, _, _, b, s in PUBLISHED if d <= upto])


def months(bought: float, sold: float, *names: str) -> dict:
    """A record for each month (YYYY-MM), dated on its first day."""
    return body(cash=[cash(f"{name}-01", bought, sold) for name in names])
