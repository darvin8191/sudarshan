"""What Upstox's market-information API is asked and what it answers (D24, M3.12). Pure.

Read on 25 Dec 2026 on two pages of Upstox's developer documents, "FII Activity Data API"
(upstox.com/developer/api-documentation/get-fii-data/) and "DII Activity Data API"
(.../get-dii-data/):

* ``GET /v2/market/fii`` and ``GET /v2/market/dii``. ``data_type`` (required) is one value or a list
  with commas between: ``NSE_EQ|CASH`` and, for FII only, ``NSE_FO|INDEX_FUTURES``,
  ``NSE_FO|INDEX_OPTIONS``, ``NSE_FO|STOCK_FUTURES`` and ``NSE_FO|STOCK_OPTIONS``. ``interval``
  (required) is ``1D``, at most 30 trading days a request, or ``1M``, at most 12 months. ``from``
  (YYYY-MM-DD) is optional and there is no ``to``. Figures begin on 1 April 2026. A wrong
  ``data_type`` is UDAPI1198, a wrong ``interval`` UDAPI1199.
* ``data`` is a map of the data type to its records. A record holds ``time_stamp`` (epoch ms; the
  FII sample's is midnight in India, the DII sample's is not, so the day is always taken in India),
  ``buy_amount`` and ``sell_amount``, ``buy_contracts`` and ``sell_contracts``, ``oi_contracts`` and
  ``oi_amount``, ``total_long_contracts`` and ``total_short_contracts`` (which add up to
  ``oi_contracts`` in the sample), and the same apart for calls and puts:
  ``total_call_long_contracts``, ``total_put_long_contracts``, ``total_call_short_contracts``,
  ``total_put_short_contracts``.

**The unit of the amounts.** The two pages disagree: FII's sample (23,109.75) can only be crore of
rupees, DII's (8,523,456,789, "in INR" in its table) only rupees. So the size says it, once for a
record and the same for both its amounts: 1e8 and more is rupees and is divided by 1e7. A day of
either side is in the thousands of crore (tens of billions of rupees), so the two never meet.

**Not on the pages, to confirm on the first live read:** when a day's figures appear; that an
options record fills the four call and put fields (where it does not, the totals are shown, calls
and puts together); and which day of its month a monthly record's ``time_stamp`` names.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, NamedTuple

from sudarshan.market import days

#: The first day the API has figures of.
FIRST_DAY = date(2026, 4, 1)
CASH = "cash"
FO_KINDS = ("index_futures", "index_options", "stock_futures", "stock_options")
DATA_TYPES = {
    CASH: "NSE_EQ|CASH",
    "index_futures": "NSE_FO|INDEX_FUTURES",
    "index_options": "NSE_FO|INDEX_OPTIONS",
    "stock_futures": "NSE_FO|STOCK_FUTURES",
    "stock_options": "NSE_FO|STOCK_OPTIONS",
}
#: An amount of this size or more is in rupees, a smaller one in crore of rupees.
RUPEES_FROM = 1e8
CRORE = 1e7


class Cash(NamedTuple):
    """What was bought and sold, in crore of rupees."""

    bought: float
    sold: float


class Open(NamedTuple):
    """Contracts open at a day's end, on one side of the book: ``name`` is ``all``, or ``calls``
    and ``puts`` where they come apart."""

    name: str
    long: int
    short: int


def params(kinds: Iterable[str], monthly: bool, start: date) -> dict[str, str]:
    """What one request asks: the data types, the interval and the first day."""
    return {
        "data_type": ",".join(DATA_TYPES[kind] for kind in kinds),
        "interval": "1M" if monthly else "1D",
        "from": max(start, FIRST_DAY).isoformat(),
    }


def _number(value: Any) -> float | None:
    """A finite figure not below zero; None for anything else (True is not a figure)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def _cash(record: Mapping[str, Any]) -> Cash | None:
    bought, sold = _number(record.get("buy_amount")), _number(record.get("sell_amount"))
    if bought is None or sold is None or not (bought or sold):  # both 0 says nothing of a day
        return None
    unit = CRORE if max(bought, sold) >= RUPEES_FROM else 1.0
    return Cash(round(bought / unit, 2), round(sold / unit, 2))


def _pair(record: Mapping[str, Any], name: str, what: str) -> Open | None:
    long = _number(record.get(f"total_{what}long_contracts"))
    short = _number(record.get(f"total_{what}short_contracts"))
    if long is None or short is None or not (long or short):
        return None
    return Open(name, int(long), int(short))


def _open(record: Mapping[str, Any], kind: str) -> tuple[Open, ...] | None:
    if kind.endswith("_options"):
        apart = tuple(p for p in (_pair(record, "calls", "call_"), _pair(record, "puts", "put_"))
                      if p is not None)  # fmt: skip
        if apart:
            return apart
    whole = _pair(record, "all", "")
    return (whole,) if whole else None


def _day(record: Mapping[str, Any]) -> str | None:
    stamp = _number(record.get("time_stamp"))
    if not stamp or stamp > 4e12:  # past the year 2096: not epoch milliseconds
        return None
    day = days.today_of(int(stamp))
    return day.isoformat() if day >= FIRST_DAY else None


def rows(answer: Any, kinds: Iterable[str], monthly: bool) -> dict[str, dict[str, Any]] | None:
    """Each kind's figures by day (YYYY-MM-DD), or by month (YYYY-MM): ``Cash`` for the cash kind,
    a tuple of ``Open`` for the others. A record without its figures is left out, never read as 0.
    None when nothing of a non-empty answer could be read: its shape is not the one above."""
    data = answer.get("data") if isinstance(answer, Mapping) else None
    if not isinstance(data, Mapping):
        return None
    out: dict[str, dict[str, Any]] = {}
    for kind in kinds:
        records = data.get(DATA_TYPES[kind])
        found: dict[str, Any] = {}
        for record in records if isinstance(records, list) else ():
            if not isinstance(record, Mapping) or (day := _day(record)) is None:
                continue
            figures = _cash(record) if kind == CASH else _open(record, kind)
            if figures is not None:
                found[day[:7] if monthly else day] = figures
        out[kind] = found
    held = any(records for records in data.values())
    return None if held and not any(out.values()) else out


def sides(figures: Iterable[Open]) -> list[dict[str, Any]]:
    """Each side as the phone reads it, with the long share of what is open in per cent."""
    return [
        {"name": s.name, "long": s.long, "short": s.short,
         "share": round(100 * s.long / (s.long + s.short), 2)}
        for s in figures
    ]  # fmt: skip


def shape_of(answer: Any) -> str:
    """The key names of an answer that could not be read, for the log: never a value."""
    data = answer.get("data") if isinstance(answer, Mapping) else None
    if not isinstance(data, Mapping):
        return f"data is {type(data).__name__}"
    first = next((r for v in data.values() if isinstance(v, list) for r in v[:1]), None)
    names = sorted(map(str, first)) if isinstance(first, Mapping) else type(first).__name__
    return f"data types {sorted(map(str, data))[:8]}, a record holds {names}"
