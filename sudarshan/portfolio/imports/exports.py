"""The transactions a TradingView portfolio or a Trendlyne portfolio exports (M7.22, v0.26.0).

Both are a table of purchases and sales, a row each, as CSV or Excel. Neither was seen as a real
file here, so the columns are matched loosely: a header cell is read without case, spaces, units in
brackets or full stops, against the spellings in ``COLUMNS``, and the header may stand under a
few title rows. README ("Trendlyne and TradingView files") says what is confirmed and what is not.

WHAT IS CONFIRMED: nothing against a real file. TradingView's names (Symbol, Side, Qty, Fill Price,
Commission, Closing Time) are its documented ones for a portfolio's transactions; Trendlyne's are
the usual names of an Indian portfolio sheet. The first real download is checked against this
table: a column spelt another way is one more word in it, and nothing else reads these names.

The rules, the same for both:

* **Only purchases and sales are taken.** A dividend, a deposit, a bonus or a split is said in words
  and left out: what its number means in these files is not known, and it is never guessed.
* A row needs a day, a side, a quantity, a price and a share. A file with no column for the day or
  the price is a list of what is held, not of what was done, and is refused with where to find
  the other one. Without a column for the side, a file whose day is a purchase's ("Buy date") is
  read as purchases, and any other is refused.
* A number may have thousands commas and a rupee sign. A price with more than four decimals (an
  average) is kept to four and the row's amount is worked out from the price as written; it says so.
* A share is found by its ISIN when there is one, else by its symbol. TradingView writes the exchange
  in front (NSE:RELIANCE) and an underscore for the ``&`` or ``-`` of a symbol (M_M, BAJAJ_AUTO).
* Charges are the sum of the charge columns the file has.
* **A day written in numbers with the year last** (03/04/2026) may be the 3rd of April or the
  4th of March, and neither site was seen writing one. The file itself is asked first
  (``order_said``): one date whose first number is over 12 says every date has the day first,
  one whose second is says the month. A file with no such date is not guessed: the import is
  refused with both readings of its first date, and the owner says which on the import sheet
  (``Context.date_order``). A file that has dates of both kinds is read date by date, and one
  that could be either is that row's problem. What the file says goes before what was chosen.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from fractions import Fraction
from typing import NamedTuple

from ..core import words
from ..core.kinds import (
    IMPORT_DATE_ORDERS,
    IMPORT_MAX_FILE_BYTES,
    IMPORT_MAX_ROWS,
    PRICE_SCALE,
    QTY_SCALE,
    WORDS,
)
from ..core.money import round_div
from .csvutil import BOM, BadFile, parse_day, unguard
from .preview import Context, Draft, Preview, RowProblem, entry_dict, finish

#: The header is looked for this far down: an export often has a title above its table.
HEADER_WITHIN = 15

#: What each column may be called, as ``loose`` reads a header cell. The first of a row's names
#: that the file has is the one used, so the surer name comes first.
SHARED = {
    "day": ("closing_time", "transaction_date", "trade_date", "date", "date_time", "time",
            "execution_time", "fill_time", "order_date"),
    "bought_on": ("buy_date", "purchase_date", "bought_on", "date_of_purchase"),
    "side": ("side", "transaction_type", "buy_sell", "trade_type", "type", "action", "transaction",
             "order_type"),
    "quantity": ("qty", "quantity", "shares", "no_of_shares", "number_of_shares", "units",
                 "buy_qty", "buy_quantity"),
    "price": ("fill_price", "price", "transaction_price", "trade_price", "rate", "price_per_share",
              "buy_price", "purchase_price", "avg_price", "average_price", "avg_buy_price"),
    "isin": ("isin", "isin_code", "isin_no", "isin_number"),
    "exchange": ("exchange", "exch"),
}  # fmt: skip
#: Every one of these a file has is added up.
CHARGES = ("commission", "commissions", "brokerage", "charges", "other_charges", "total_charges",
           "taxes", "tax", "fee", "fees", "stt", "gst", "stamp_duty")  # fmt: skip
#: A total beside its parts would count them twice.
TOTAL_CHARGES = "total_charges"
SYMBOLS = {
    "tradingview": ("symbol", "ticker", "instrument"),
    "trendlyne": ("nse_code", "nse_symbol", "nse", "symbol", "stock_code", "nse_bse_code",
                  "ticker", "code", "bse_symbol"),
}  # fmt: skip
#: Named in no sentence about columns that are not used: they repeat what is used.
KNOWN = ("stock", "stock_name", "company", "company_name", "name", "scrip", "scrip_name", "bse_code",
         "amount", "value", "total", "currency", "portfolio", "portfolio_name")  # fmt: skip
SITES = {"tradingview": "TradingView", "trendlyne": "Trendlyne"}
SIDES = {
    "buy": "BUY", "b": "BUY", "bought": "BUY", "purchase": "BUY", "purchased": "BUY",
    "sell": "SELL", "s": "SELL", "sold": "SELL", "sale": "SELL",
}  # fmt: skip
_NUMBER = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{2,3})+)?(?:\.[0-9]*)?")
_DAY_START = re.compile(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}([-/])[0-9]{1,2}\1[0-9]{4}")
_WORD_DAY = re.compile(r"([0-9]{1,2})[\s-]+([A-Za-z]{3,9})[\s,-]+([0-9]{4})")
_PLACES = ("NSE", "BSE")


class Column(NamedTuple):
    at: int
    name: str


def loose(cell: str) -> str:
    """A header cell as it is compared: "Fill Price (INR)" is fill_price, "Qty." is qty."""
    bare = re.sub(r"\([^)]*\)", " ", unguard(cell).lower())
    return re.sub(r"[^a-z0-9]+", "_", bare).strip("_")


def _columns(cells: Sequence[str], site: str) -> dict[str, Column]:
    """What a header row names, by the use each column has; the first column of a name wins."""
    named: dict[str, Column] = {}
    for at, cell in enumerate(cells):
        name = loose(cell)
        if name:
            named.setdefault(name, Column(at, name))
    found: dict[str, Column] = {}
    for use, spellings in {**SHARED, "symbol": SYMBOLS[site]}.items():
        column = next((named[name] for name in spellings if name in named), None)
        if column is not None:
            found[use] = column
    if "day" not in found and "bought_on" in found:
        found["day"] = found["bought_on"]
    paid = [named[name] for name in CHARGES if name in named]
    if TOTAL_CHARGES in named:
        paid = [named[TOTAL_CHARGES]]
    found.update({f"charge:{column.name}": column for column in paid})
    return found


def _whole(found: Mapping[str, Column]) -> bool:
    return {"day", "quantity", "price"} <= set(found) and bool({"symbol", "isin"} & set(found))


def _table(
    text: str, site: str
) -> tuple[dict[str, Column], list[str], list[tuple[int, list[str]]]]:
    """The columns, the header's own words, and the numbered rows under it."""
    if "\x00" in text:
        raise BadFile(words.IMPORT_UNREADABLE)
    try:
        source = io.StringIO(text.removeprefix(BOM), newline="")
        grid = list(enumerate(csv.reader(source, strict=True, skipinitialspace=True), start=1))
    except csv.Error as error:
        raise BadFile(words.IMPORT_UNREADABLE) from error
    filled = [(number, cells) for number, cells in grid if any(cell.strip() for cell in cells)]
    if not filled:
        raise BadFile(words.IMPORT_EMPTY)
    nearest: dict[str, Column] = {}
    for place, (_, cells) in enumerate(filled[:HEADER_WITHIN]):
        found = _columns(cells, site)
        if _whole(found):
            return found, cells, filled[place + 1 :]
        if len(found) > len(nearest):
            nearest = found
    raise BadFile(words.import_not_export(SITES[site], _lacking(nearest)))


def _lacking(found: Mapping[str, Column]) -> list[str]:
    said = [name for use, name in (("day", "date"), ("quantity", "quantity"), ("price", "price"))
            if use not in found]  # fmt: skip
    return said if {"symbol", "isin"} & set(found) else [*said, "symbol"]


# ---- the cells -----------------------------------------------------------------------------
def exact(text: str) -> Fraction | None:
    """A number as these sites write one ("Rs 1,428.25"), its sign kept; None for no number."""
    bare = text.replace(chr(0x20B9), "").replace(chr(0x2212), "-").strip()
    bare = re.sub(r"^(?:inr|rs\.?)\s*", "", bare, flags=re.IGNORECASE).strip()
    sign = -1 if bare.startswith("-") else 1
    bare = bare.lstrip("+-").strip()
    if not bare or len(bare) > 30 or not _NUMBER.fullmatch(bare) or bare == ".":
        return None
    return sign * Fraction(bare.replace(",", ""))


def _amount(text: str, label: str) -> Fraction:
    found = exact(text)
    if found is None:
        raise RowProblem(words.row_number(label, text))
    return found


def _numbers(text: str) -> tuple[str, int, int, int] | None:
    """A day written in numbers with the year last, as (its text, first, second, year)."""
    found = _DAY_START.match(text.strip())
    if not found or not found[1]:
        return None
    one, two, year = (int(part) for part in re.split(r"[-/]", found[0]))
    return found[0], one, two, year


def _own_order(one: int, two: int) -> str | None:
    """What a date says by itself: "dmy" or "mdy" when only one reading is a date, "" when both
    readings are the same day or neither is a date, None when it could be either."""
    if one == two or (one > 12 and two > 12):
        return ""
    if one > 12 or two > 12:
        return "dmy" if one > 12 else "mdy"
    return None


def order_said(cells: Iterable[str]) -> tuple[set[str], tuple[str, int, int, int] | None]:
    """The orders the dates of a file prove, and the first date that could be either."""
    said: set[str] = set()
    unclear = None
    for cell in cells:
        found = _numbers(cell)
        if found is None:
            continue
        own = _own_order(found[1], found[2])
        if own:
            said.add(own)
        elif own is None and unclear is None:
            unclear = found
    return said, unclear


def file_order(cells: Iterable[str], chosen: str | None) -> str | None:
    """The order every date of the file is read in: the one its own dates prove, else the
    owner's; None for a file with dates of both kinds (each is then read by itself). ``BadFile``
    with both readings of a date when nothing says which it is."""
    said, unclear = order_said(cells)
    if len(said) == 1:
        return next(iter(said))
    if said or unclear is None:
        return None
    if chosen in IMPORT_DATE_ORDERS:
        return chosen
    text, one, two, year = unclear
    ways = [parse_day(f"{year:04d}-{month:02d}-{day:02d}") for day, month in ((one, two), (two, one))]
    raise BadFile(words.import_date_order(text, *ways))


def day_cell(text: str, order: str | None = None) -> str:
    """The day of a cell that may carry a time too: "2026-03-10 09:20:00", "10 Mar 2026".

    A day in numbers with the year last is read in the file's ``order`` (``file_order``); with
    none, by what the date itself says, and one that could be either day is refused."""
    text = text.strip()
    if numbers := _numbers(text):
        shown, one, two, year = numbers
        own = _own_order(one, two)
        if one > 12 and two > 12:
            return shown  # no date either way: said as it is written
        if own is None and order is None:
            raise RowProblem(words.row_day_unclear(shown))
        if (own or order or "dmy") == "mdy":
            one, two = two, one
        return f"{year:04d}-{two:02d}-{one:02d}"
    if found := _DAY_START.match(text):
        return found[0]
    if found := _WORD_DAY.match(text):
        short = found[2][:3].title()
        if short in words.MONTHS:
            return f"{found[3]}-{words.MONTHS.index(short) + 1:02d}-{int(found[1]):02d}"
    return text


def _scaled(value: Fraction, scale: int) -> int:
    scaled = value * scale
    return round_div(scaled.numerator, scaled.denominator)


def _share(cells: Mapping[str, str], ctx: Context) -> int:
    """The holding a row names: by its ISIN, else by its symbol, in each way it may be written."""
    symbol, exchange, isin = cells["symbol"], cells["exchange"].upper(), cells["isin"]
    place, colon, rest = symbol.partition(":")
    if colon:
        symbol, exchange = rest.strip(), place.strip().upper()
        if exchange not in _PLACES:
            raise RowProblem(words.row_other_market(cells["symbol"]))
    exchange = exchange if exchange in _PLACES else ""
    if isin and (found := ctx.resolve("", "", isin)) is not None:
        return found
    if symbol:
        for way in dict.fromkeys((symbol, symbol.replace("_", "&"), symbol.replace("_", "-"))):
            if (found := ctx.resolve(way, exchange, isin)) is not None:
                return found
        # A holding the owner named himself is found by a row's name alone, whatever its ISIN cell.
        if isin and (found := ctx.resolve(symbol, exchange, "")) is not None:
            return found
    if not (symbol or isin):
        raise RowProblem(words.ROW_NO_ASSET)
    raise RowProblem(words.row_symbol(symbol) if symbol else words.row_isin(isin))


def _side(cells: Mapping[str, str], bought: bool) -> str:
    if bought:
        return "BUY"
    said = cells["side"].strip().lower()
    kind = SIDES.get(said) or SIDES.get(said.split(" ")[0] if said else "")
    if kind is None:
        raise RowProblem(words.row_not_a_trade(cells["side"]))
    return kind


def _read(cells: Mapping[str, str], paid: Sequence[str], bought: bool, ctx: Context,
          order: str | None):  # fmt: skip
    """The entry a row means and a remark on it; ``RowProblem`` for the first thing wrong."""
    if cells["symbol"].startswith("$"):  # TradingView's cash rows ($CASH)
        raise RowProblem(words.ROW_CASH)
    kind = _side(cells, bought)
    day = ctx.day(day_cell(cells["day"], order))
    asset = _share(cells, ctx)
    quantity, price = _amount(cells["quantity"], "quantity"), _amount(cells["price"], "price")
    if quantity < 0 and kind == "SELL":
        quantity = -quantity  # some sheets write a sale's quantity with a minus
    for value, label in ((quantity, "quantity"), (price, "price")):
        if value < 0:
            raise RowProblem(words.row_negative(label, cells[label]))
    if (quantity * QTY_SCALE).denominator != 1:
        raise RowProblem(words.row_decimals("quantity", cells["quantity"], 6))
    price_u = _scaled(price, PRICE_SCALE)
    remark = None if Fraction(price_u, PRICE_SCALE) == price else words.row_price_kept(price_u)
    charges = sum((exact(cell) or Fraction(0) for cell in paid), Fraction(0))
    entry = entry_dict(
        kind, day, ctx.account(""), asset_id=asset, qty_u=_scaled(quantity, QTY_SCALE),
        price_u=price_u, amount_paise=_scaled(quantity * price, 100),
        charges_paise=_scaled(abs(charges), 100) or None,
    )  # fmt: skip
    return entry, remark


def preview_of(site: str, text: str, ctx: Context) -> Preview:
    """What importing this export would do to the tab; ``BadFile`` (a sentence for the owner) when
    the file as a whole cannot be used."""
    if len(text.encode("utf-8", "replace")) > IMPORT_MAX_FILE_BYTES:
        raise BadFile(WORDS["import_too_big"])
    found, header, rows = _table(text, site)
    bought = "side" not in found and found["day"].name in SHARED["bought_on"]
    if "side" not in found and not bought:
        raise BadFile(words.import_not_export(SITES[site], ["buy or sell"]))
    if len(rows) > IMPORT_MAX_ROWS:
        raise BadFile(words.import_too_many_rows(IMPORT_MAX_ROWS))
    uses = (*SHARED, "symbol")
    charge_columns = [column for use, column in found.items() if use.startswith("charge:")]
    at = found["day"].at
    order = file_order(
        (unguard(cells[at]) for _, cells in rows if at < len(cells)), ctx.date_order
    )
    drafts = []
    for number, cells in rows:
        clean = [unguard(cell).strip() for cell in cells]

        def cell(column: Column | None, clean=clean) -> str:
            return clean[column.at] if column is not None and column.at < len(clean) else ""

        named = {use: cell(found.get(use)) for use in uses}
        try:
            entry, remark = _read(named, [cell(c) for c in charge_columns], bought, ctx, order)
        except RowProblem as problem:
            drafts.append(Draft(number, problem=words.row_says(number, str(problem))))
        else:
            drafts.append(Draft(number, entry, remark=remark))
    used = {column.at for column in found.values()}
    unused = tuple(
        name for at, cell in enumerate(header)
        if at not in used and (name := loose(cell)) and name not in KNOWN
    )  # fmt: skip
    return replace(finish(drafts, ctx, site), unused=unused)


def tradingview(text: str, ctx: Context) -> Preview:
    return preview_of("tradingview", text, ctx)


def trendlyne(text: str, ctx: Context) -> Preview:
    return preview_of("trendlyne", text, ctx)
