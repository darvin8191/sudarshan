"""Writing a TradingView watchlist file (M8.12, W20): W18's mapping in reverse.

Pure: the rows of a list come in as ``Block`` records (what the op read from the list and the
master), the text and what was left out go out. No I/O, no clock, no logging. The text is what
TradingView itself writes and what ``tvimport.parse`` reads: exchange-prefixed symbols separated
by commas, ``###Name`` opening a section. A comma inside a section name would split it in
TradingView's import, so it is dropped from the name.

What each row becomes:

* an NSE, BSE or (as the import reads it) MCX plain symbol: ``NSE:INFY``; ``-`` and ``&`` become ``_`` (``BAJAJ_AUTO``, ``M_M``),
  which the import tries back as ``-`` and ``&``;
* an index: its TradingView name through the import's alias table in reverse (``FINNIFTY`` is
  ``CNXFINANCE``); an index the table has no name for is left out;
* a row that follows a future: ``NSE:NIFTY1!`` (current month) or ``NSE:NIFTY2!`` (next month);
* a dated future: the contract itself, by its month's letter and its year (``NSE:NIFTYF2027``), so
  it stays that month's on TradingView as it does here;
* an option contract, which is also what an at-the-money or strike row shows today
  (``Entry.today``): ``NSE:NIFTY261124C25800`` (underlying, expiry as YYMMDD, C or P, strike). The row
  does not follow the price on TradingView, and the answer says so.

An index of BSE goes by BSE's product code (``BSE:BSX1!``, ``BSE:BSX261126C80000``); a BSE share's
future or option has a code nothing here knows and is left out. ``tvnames.py`` has the forms, and
the import reads back every one of them.
"""

from __future__ import annotations

from typing import NamedTuple

from sudarshan.watchlists import tvnames
from sudarshan.watchlists.tvimport import BSE_SHARE
from sudarshan.watchlists.tvnames import INDEX_ALIASES

#: The TradingView name of each index of the master (the alias table of the import, reversed).
TV_INDEX = {target: alias for alias, target in INDEX_ALIASES.items()}
_FO = {"NFO": "NSE", "BFO": "BSE"}
_INDEX_EXCHANGE = {"NSE_INDEX": "NSE", "BSE_INDEX": "BSE"}
_RULE_BANG = {"month": "1!", "next_month": "2!"}
SECTION_DEFAULT = "Section"


class Entry(NamedTuple):
    """One row. ``kind`` is ``follow`` (a row that follows the future of ``symbol``, an
    underlying on ``exchange``, with its expiry rule in ``rule``) or ``row`` (a contract or symbol
    of the master: ``instrument`` CE, PE, FUT or None, ``expiry`` as ``2026-11-24``, ``strike``,
    ``underlying`` its name). ``today`` is true for a contract an at-the-money or strike row shows
    now."""

    kind: str
    exchange: str
    symbol: str
    rule: str | None = None
    instrument: str | None = None
    expiry: str | None = None
    strike: float | None = None
    underlying: str | None = None
    today: bool = False


class Block(NamedTuple):
    """A section (``None`` is the rows in no section) and its entries, plus the cuts the op made
    before the entries (a row it could not turn into one), as ``(token, reason)``."""

    name: str | None
    entries: tuple[Entry, ...]
    cuts: tuple[tuple[str, str], ...] = ()


class Cut(NamedTuple):
    """A row left out and why: no_tv_name, no_form, expired, waiting, no_contract, bse_share."""

    token: str
    reason: str


class Export(NamedTuple):
    text: str
    symbols: int
    sections: int
    cuts: tuple[Cut, ...]
    commas: int  # section names that had a comma, now without
    repeats: int
    follows: tuple[
        tuple[str, str], ...
    ]  # (token, ``month`` or ``next_month``) of rows written 1!/2!
    contracts: tuple[str, ...]  # tokens of the contracts written as they show today


def _cash(e: Entry) -> tuple[str | None, str | None]:
    if e.exchange in ("NSE", "BSE") or (e.exchange == "MCX" and e.instrument in (None, "EQ")):
        return f"{e.exchange}:{tvnames.root('NSE', e.symbol)}", None
    return None, "no_form"


def tv_symbol(e: Entry) -> tuple[str | None, str | None]:
    """``(TradingView symbol, None)`` or ``(None, reason it has none)``."""
    if e.kind == "follow":
        bang = _RULE_BANG.get(e.rule or "")
        ex = _INDEX_EXCHANGE.get(e.exchange, e.exchange)
        if bang is None or ex not in ("NSE", "BSE"):
            return None, "no_form"
        root = tvnames.root(ex, e.symbol)
        return (f"{ex}:{root}{bang}", None) if root else (None, BSE_SHARE)
    if e.exchange in _INDEX_EXCHANGE:
        if e.symbol not in TV_INDEX:
            return None, "no_tv_name"
        return f"{_INDEX_EXCHANGE[e.exchange]}:{TV_INDEX[e.symbol]}", None
    if e.exchange not in _FO:
        return _cash(e)
    ex = _FO[e.exchange]
    if not (e.underlying and e.expiry and e.instrument in ("FUT", "CE", "PE")):
        return None, "no_form"
    root = tvnames.root(ex, e.underlying)
    if root is None:
        return None, BSE_SHARE
    if e.instrument == "FUT":
        return f"{ex}:{tvnames.dated_future(root, e.expiry)}", None
    if e.strike is None:
        return None, "no_form"
    return f"{ex}:{tvnames.option(root, e.expiry, e.instrument, e.strike)}", None


def section_name(raw: str) -> tuple[str, bool]:
    """The name without its commas (and line ends), and whether it had a comma."""
    had = "," in raw
    clean = " ".join(raw.replace(",", "").split())
    return (clean or SECTION_DEFAULT), had


def build(blocks: list[Block]) -> Export:
    """The file for ``blocks``, in their order. Repeats (the same TradingView symbol twice) are
    dropped, as the import drops them."""
    parts: list[str] = []
    seen: set[str] = set()
    cuts: list[Cut] = []
    follows: list[tuple[str, str]] = []
    contracts: list[str] = []
    symbols = sections = commas = repeats = 0
    for block in blocks:
        cuts += [Cut(t, r) for t, r in block.cuts]
        if block.name is not None:
            name, had = section_name(block.name)
            commas += had
            sections += 1
            parts.append("###" + name)
        for e in block.entries:
            sym, why = tv_symbol(e)
            if sym is None:
                cuts.append(
                    Cut(
                        f"{e.exchange}:{e.symbol}" if e.kind == "row" else e.symbol,
                        why or "no_form",
                    )
                )
                continue
            if sym in seen:
                repeats += 1
                continue
            seen.add(sym)
            parts.append(sym)
            symbols += 1
            if e.kind == "follow":
                follows.append((sym, e.rule or ""))
            elif e.today:
                contracts.append(sym)
    return Export(
        ",".join(parts), symbols, sections, tuple(cuts), commas, repeats,
        tuple(follows), tuple(contracts),
    )  # fmt: skip
