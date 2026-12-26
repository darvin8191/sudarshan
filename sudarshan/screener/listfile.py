"""The file of a NIFTY list the owner gives the Screener page: what is read out of it (M9.2 D4).

He downloads the list of NIFTY 100, 200 or 500 from the index's own page and chooses the file on
his phone; SUDARSHAN never fetches it. The file is somebody else's bytes, so nothing of it is
believed: the bridge (``blueprints/sudarshan_screener.py``) reads at most ``MAX_BYTES`` of it, and
``read`` takes the symbols out of the column called Symbol and nothing else. No name, no other
column and no line of the file goes any further, is kept, or is shown.

    size      200 KB, asked before a byte is read
    text      UTF-8 without a NUL; a workbook, a web page or a picture is named for what it is
    columns   a header line with "Symbol" among the first lines (the index's own file: Company
              Name, Industry, Symbol, Series, ISIN Code)
    symbols   capitals, digits, & _ and -, at most 32 letters; the line of any other is counted
    how many  within a tenth of what the list holds: the NIFTY 50 file is not taken for NIFTY 500
    which     nine in ten of NIFTY 50's shares are in it, as all of them are in NIFTY 100, 200 and
              500: the NIFTY Midcap 100 file, of the right size, is not taken for NIFTY 100
              (``holds_nifty50``, asked by the service, which has the shipped NIFTY 50)

``checked`` holds the same rules over symbols that come from the page (the second step, "Keep
this list"), so what is kept never rests on what the page says it checked. Pure: no OpenAlgo, no
Flask, no file and no clock; the service then looks each symbol up in the contract list
(``list_ops.py``).
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Collection
from typing import Any, NamedTuple

from .contract import GIVEN_LISTS

MAX_BYTES = 200 * 1024
#: Lines looked at for the header: a title or an empty line may stand over it.
HEADER_WITHIN = 5
MAX_ROWS = 2_000
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&_-]{0,31}\Z")
#: How far from its usual number of shares a list may be, in percent (NIFTY 500 has held 504).
WITHIN_PCT = 10
#: How much of the shipped NIFTY 50 a list must hold, in percent: 45 of 50. All of it belongs to
#: these lists; the shipped one may be a review or two old, or a share renamed.
NIFTY50_PCT = 90
#: How many unreadable lines are named.
NAMED = 5

TOO_BIG = (
    "This file is larger than 200 KB, so it is not one of these lists. Download the list again "
    "from the index's page."
)
AGAIN = "Download the list again from the index's page and give that file as it is."
EMPTY = f"This file is empty. {AGAIN}"
WORKBOOK = f"This is an Excel workbook, not the CSV file. {AGAIN}"
WEB_PAGE = f"This is a web page, not the CSV file. {AGAIN}"
NOT_TEXT = f"This file could not be read as text. {AGAIN}"
NO_COLUMN = f"This file has no column called Symbol. {AGAIN}"
TOO_LONG = f"This file has more lines than any of these lists. {AGAIN}"
NO_SUCH_LIST = "Choose NIFTY 100, NIFTY 200 or NIFTY 500 first, then its file."


class Unusable(ValueError):
    """The file (or the symbols) cannot be used; ``str()`` is the owner's sentence."""


class Read(NamedTuple):
    #: Each symbol once, in the file's order.
    symbols: tuple[str, ...]
    #: The line numbers (from 1) whose symbol cannot be one, at most ``NAMED`` of them.
    bad_lines: tuple[int, ...] = ()
    bad: int = 0
    #: Lines that repeat a symbol already read.
    repeated: int = 0


def _text(data: bytes) -> str:
    if not data.strip():
        raise Unusable(EMPTY)
    if data[:2] == b"PK" or data[:4] == b"\xd0\xcf\x11\xe0":
        raise Unusable(WORKBOOK)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Unusable(NOT_TEXT) from None
    if "\0" in text:
        raise Unusable(NOT_TEXT)
    if text.lstrip()[:1] == "<":
        raise Unusable(WEB_PAGE)
    return text


def _fits(list_id: Any, found: int) -> None:
    """The list is one of the three, and the file holds about as many shares as it does."""
    if list_id.__class__ is not str or list_id not in GIVEN_LISTS:
        raise Unusable(NO_SUCH_LIST)
    name, about = GIVEN_LISTS[list_id]
    if abs(found - about) * 100 > about * WITHIN_PCT:
        shares = "1 share" if found == 1 else f"{found} shares"
        raise Unusable(
            f"This file has {shares}, and {name} has about {about}. Choose the file of the {name}."
        )


def read(data: bytes, list_id: Any) -> Read:
    """The symbols of the file ``data`` for the list ``list_id``, or ``Unusable``."""
    if len(data) > MAX_BYTES:
        raise Unusable(TOO_BIG)
    if list_id.__class__ is not str or list_id not in GIVEN_LISTS:
        raise Unusable(NO_SUCH_LIST)
    lines = csv.reader(io.StringIO(_text(data), newline=""))
    column, symbols, bad, bad_lines, repeated = None, {}, 0, [], 0
    try:
        for row in lines:
            if lines.line_num > MAX_ROWS:
                raise Unusable(TOO_LONG)
            if column is None:
                names = [cell.strip(' "\t\r\n').lower() for cell in row]
                if "symbol" in names:
                    column = names.index("symbol")
                elif lines.line_num >= HEADER_WITHIN:
                    raise Unusable(NO_COLUMN)
                continue
            if not any(cell.strip() for cell in row):
                continue
            symbol = row[column].strip() if column < len(row) else ""
            if not SYMBOL.match(symbol):
                bad += 1
                if len(bad_lines) < NAMED:
                    bad_lines.append(lines.line_num)
            elif symbol in symbols:
                repeated += 1
            else:
                symbols[symbol] = None
    except csv.Error:
        raise Unusable(NOT_TEXT) from None
    if column is None:
        raise Unusable(NO_COLUMN)
    _fits(list_id, len(symbols))
    return Read(tuple(symbols), tuple(bad_lines), bad, repeated)


def checked(symbols: Any, list_id: Any) -> tuple[str, ...]:
    """The symbols the page sent, held to the file's own rules, or ``Unusable``."""
    most = MAX_BYTES // 100
    if symbols.__class__ is not list or len(symbols) > most:
        raise Unusable(NOT_TEXT)
    if any(s.__class__ is not str or not SYMBOL.match(s) for s in symbols):
        raise Unusable(NOT_TEXT)
    found = tuple(dict.fromkeys(symbols))
    _fits(list_id, len(found))
    return found


def holds_nifty50(symbols: Collection[str], list_id: str, fifty: Collection[str]) -> None:
    """``Unusable`` when the symbols lack too much of NIFTY 50 (``fifty``): another index's file."""
    held = len(set(symbols) & set(fifty))
    if held * 100 < len(fifty) * NIFTY50_PCT:
        name = GIVEN_LISTS[list_id][0]
        raise Unusable(
            f"This file has {held or 'none'} of the {len(fifty)} shares of NIFTY 50, and {name} holds "
            f"them all, so it is the file of another index. Choose the file of the {name}."
        )


__all__ = [
    "MAX_BYTES", "Read", "SYMBOL", "TOO_BIG", "Unusable", "checked", "holds_nifty50", "read",
]  # fmt: skip
