"""The TradingView import's vectors (W18), and a read of a text against their synthetic master."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from watchlists_follow_master import cash, fo

from sudarshan.watchlists import tvimport, tvnames

IMPORT = json.loads(
    (Path(__file__).parent / "vectors" / "tvimport.json").read_text(encoding="utf-8")
)
KNOWN = {tuple(k.split(":", 1)) for k in IMPORT["known"]}
_FO = {"NSE": "NFO", "NSE_INDEX": "NFO", "BSE": "BFO", "BSE_INDEX": "BFO"}


#: 11:00 on the vectors' day.
NOW = int(datetime.fromisoformat(f"{IMPORT['today']}T11:00:00+05:30").timestamp() * 1000)
_CONTRACT = re.compile(r"(.+?)(\d\d)([A-Z]{3})(\d\d)(FUT|[\d.]+(?:CE|PE))")


def terms(symbol):
    """``(underlying, ISO expiry, FUT or CE or PE, strike or None)`` from a contract's own name."""
    under, day, month, year, rest = _CONTRACT.fullmatch(symbol).groups()
    expiry = f"20{year}-{tvnames.MONTHS.index(month) + 1:02d}-{day}"
    if rest == "FUT":
        return under, expiry, "FUT", None
    return under, expiry, rest[-2:], float(rest[:-2])


def contract_row(exchange, symbol):
    """The master's row of a contract, its expiry as OpenAlgo writes it (``05-JAN-27``)."""
    under, expiry, kind, strike = terms(symbol)
    year, month, day = expiry.split("-")
    listed = f"{day}-{tvnames.MONTHS[int(month) - 1]}-{year[2:]}"
    return fo(symbol, under, exchange, kind, listed, strike)


def master_rows():
    """The rows of the vectors' synthetic master."""
    rows = []
    for exchange, symbol in (k.split(":", 1) for k in IMPORT["known"]):
        rows.append(contract_row(exchange, symbol) if exchange in ("NFO", "BFO")
                    else cash(symbol, exchange))  # fmt: skip
    for key, symbols in IMPORT["futures"].items():
        rows += [contract_row(key.partition(":")[0], symbol) for symbol in symbols]
    return rows


def known(exchange, symbol):
    return (exchange, symbol) in KNOWN


def futures(exchange, symbol):
    return f"{_FO[exchange]}:{symbol}" in IMPORT["futures"]


def dated(fo, underlying, month):
    year, number = month.split("-")
    tail = f"{tvnames.MONTHS[int(number) - 1]}{year[2:]}FUT"
    listed = IMPORT["futures"].get(f"{fo}:{underlying}", ())
    return next((s for s in listed if s.endswith(tail)), None)


def read(text, room=tvimport.FOLLOW_ROWS):
    return tvimport.parse(text, known, room, futures, dated, IMPORT["today"])
