"""The Upstox account in the risk figures (M7.32, v0.26.0): its shares, from its closing records.

The Upstox tab is read-only: nobody enters its purchases. What it holds, and what that was worth on
each day, come from the closing records kept since v0.5.0 (``upstox_eod``); the money between two
of them from Upstox's share trades as the report reader kept them (M7.6). This module asks Upstox
nothing: it shapes what the store holds for ``core/risk.py`` and says in words what it rests on.

* **What is held now** is the newest closing record with holdings: its quantities, each at the
  price SUDARSHAN has since (the feed's tick, a later closing record), else at the record's own.
  A share with no price and no cost there is left out and counted, never shown as nothing.
* **The daily values** are the records' (``core.upstoxbook``). They begin on the first complete
  one; a day of a delivery trade, a day before a bonus or a split has reached the account and a
  day past the last read of the trades have no value of their own. Without the year's trades read
  in full there is no return, and the sentence says how to read them.
* **The same share in an own tab** (by ISIN, an old one included) is **added** to the account's:
  an own tab is another account (a second demat, a share certificate), and nobody can enter the
  Upstox account's own units in one. The report names each tab that holds such a share, and the
  owner may say of a tab that it lists his Upstox shares too (the setting ``upstox_same_tabs``,
  off for every tab until he turns it on). Only then is a share of that tab counted once: on
  the side that holds more units of it now, the own tab's on a tie, one side for the whole
  report, its past days included. Only what lies in an account of the member whose Upstox
  account it is can be the same units; another member's demat is always another holding.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from types import SimpleNamespace
from typing import Any, NamedTuple

from . import corpactions, serialize, upstox_views
from .core import freshness, upstoxbook, valuation, words
from .core.corpactions import EVE_REACH_DAYS, LOT_KINDS
from .core.days import add_days, day_of_instant, financial_year
from .core.kinds import HOLDING_KINDS
from .core.money import value_paise
from .core.performance import Point
from .reports import fy_settled_from, fy_span
from .store import Tx

#: One line of an own tab: (account, asset).
Pair = tuple[int, int]


class Book(NamedTuple):
    """The account as its closing records have it."""

    tab_id: int
    member_id: int
    #: The newest closing record with holdings; None while there is none.
    as_of_day: int | None
    #: ``HoldingRow`` (types.ts) of each share held then, priced as the module says.
    rows: list[dict[str, Any]]
    #: How many are left out: no price and no cost.
    unpriced: int
    #: The asset each ISIN of the records stands for: the owner's, else a made-up one below zero.
    asset_of: dict[str, int]


class Series(NamedTuple):
    """The account's daily values, ready to join the tabs' (``core.risk.together``)."""

    points: list[Point]
    #: The first day that counts; None when the values cannot be used, and ``why`` says so.
    from_day: int | None
    why: str | None


def last_keys(tx: Tx) -> list[str]:
    """The instrument keys of the newest closing record, for their prices and their names."""
    days = corpactions.holdings_days(tx)
    lines = tx.rows("upstox_eod_holding", "instrument_key", day=days[-1]) if days else []
    return [line["instrument_key"] for line in lines]


def own_assets(tx: Tx) -> dict[str, dict[str, Any]]:
    """The owner's assets by each ISIN they carry or have carried."""
    assets = {a["id"]: a for a in tx.rows("asset") if a["kind"] in HOLDING_KINDS}
    found = {
        alias["value"]: assets[alias["asset_id"]]
        for alias in tx.rows("asset_alias", "id", kind="isin")
        if alias["asset_id"] in assets
    }
    found.update({a["isin"]: a for a in assets.values() if a.get("isin")})
    return found


def isin_or_key(instrument_key: str) -> str:
    return corpactions.isin_of_key(instrument_key) or instrument_key


def read(tx: Tx, prices, listings: Mapping[str, Any], today: int, now: int) -> Book:
    """The account as it stands. ``listings`` is the master contract's row of each key."""
    tab = next(t for t in tx.rows("tab", "id") if t["kind"] == "upstox")
    account = next(a for a in tx.rows("account", "id") if a["kind"] == "upstox")
    days = corpactions.holdings_days(tx)
    if not days:
        return Book(tab["id"], account["member_id"], None, [], 0, {})
    day, owned = days[-1], own_assets(tx)
    head = tx.rows("upstox_eod", "day", day=day)[0]
    merged: dict[str, dict[str, Any]] = {}
    for line in tx.rows("upstox_eod_holding", "instrument_key", day=day):
        units, average = line["qty"] + (line["t1_qty"] or 0), line["avg_price_u"]
        slot = merged.setdefault(
            isin_or_key(line["instrument_key"]),
            {"key": line["instrument_key"], "units": 0, "cost": 0, "price_u": None},
        )
        slot["units"] += units
        slot["price_u"] = slot["price_u"] or line["price_u"]
        slot["cost"] = (
            None
            if average is None or slot["cost"] is None
            else slot["cost"] + value_paise(units, average)
        )
    rows, unpriced, asset_of = [], 0, {}
    session = prices.last_session_day(today, now)
    names: dict[str, str] | None = None
    for made_up, (isin, held) in enumerate(sorted(merged.items()), start=1):
        asset, listing = owned.get(isin), listings.get(held["key"])
        asset_of[isin] = asset["id"] if asset else -made_up
        if held["units"] <= 0:
            continue
        ref = {
            "id": asset_of[isin], "kind": "listed", "isin": isin, "tags": [],
            "name": (asset or {}).get("name") or (listing.name if listing else None),
            "exchange": listing.exchange if listing else (asset or {}).get("exchange"),
            "symbol": listing.symbol if listing else (asset or {}).get("symbol"),
            "asset_class": (asset or {}).get("asset_class") or "other",
            "sector": (asset or {}).get("sector") or None, "mcap": (asset or {}).get("mcap"),
        }  # fmt: skip
        if not ref["name"]:
            names = corpactions.share_names(tx) if names is None else names
            ref["name"] = names.get(isin) or ref["symbol"] or isin
        info = _price(tx, prices, asset, held, head, day, today)
        if info["price_u"] is None and held["cost"] is None:
            unpriced += 1
            continue
        units = held["units"]
        fresh = freshness.of_price(info, today=today, last_session_day=session)
        rows.append(
            {
                "asset": serialize.asset_ref(ref),
                "price": info,
                "fresh": fresh.as_dict(),
                "today_mode": valuation.today_mode("listed", info["basis"], info["day"], today),
                "cas": False,
                "auction_from": None,
                "auction_until": None,
                "auction_close": None,
                "lines": [
                    valuation.Line(account["id"], units, units, held["cost"] or 0, 0, 0).as_dict()
                ],
            }  # fmt: skip
        )
    return Book(tab["id"], account["member_id"], day, rows, unpriced, asset_of)


def _price(tx: Tx, prices, asset, held, head, day: int, today: int) -> dict[str, Any]:
    """What the price book knows of the share since the record's day, else the record's price."""
    listed = asset is not None and asset["kind"] == "listed"
    asked = {"id": asset["id"] if listed else 0, "kind": "listed", "instrument_key": held["key"]}
    info = prices.now(tx, asked, today)
    if info["price_u"] is not None and (info["day"] or 0) >= day:
        return info
    if held["price_u"] is None:
        return info
    return {"price_u": held["price_u"], "prev_close_u": None, "day": day, "at": head["read_at"],
            "source": "quote", "basis": "last", "late": False}  # fmt: skip


# ---- the same share in an own tab --------------------------------------------------------------
class Once(NamedTuple):
    """What is left out so that no share is counted twice."""

    #: Lines of the own tabs, by tab.
    tabs: dict[int, frozenset[Pair]]
    #: ISINs of the Upstox account.
    isins: frozenset[str]
    #: The shares held on both sides now, by name, for each own tab that holds one (those of
    #: ``same`` and the others alike): what the report names and offers the choice on.
    shared: dict[int, list[str]]


def once(tx: Tx, book: Book, lives: Mapping[int, Any], isins: Iterable[str],
         same: Collection[int] = (), *, theirs: Mapping[str, int] | None = None) -> Once:  # fmt: skip
    """Which side counts for each share the account and a tab of ``same`` both list, now or on a
    day of the records (``isins``: every one the account's records and trades name). A tab that
    is not in ``same`` is another account: nothing of it is left out, and its shares are added.
    ``theirs`` names the assets instead of the ISINs (the mutual funds, ``mutual_funds.once``)."""
    if theirs is None:
        owned = own_assets(tx)
        theirs = {isin: owned[isin]["id"] for isin in {*isins, *book.asset_of} if isin in owned}
    accounts = {a["id"] for a in tx.rows("account") if a["member_id"] == book.member_id}
    at_upstox = {row["asset"]["id"]: row["lines"][0]["qty_u"] for row in book.rows}
    pairs: dict[int, dict[int, set[Pair]]] = {}
    units: dict[int, int] = {}
    shared: dict[int, list[str]] = {}
    for tab_id, live in lives.items():
        for asset_id in set(theirs.values()):
            mine = _lines_of(live.ledger, asset_id, accounts)
            if not mine:
                continue
            held = sum(live.ledger.positions[pair].qty_u for pair in mine)
            if held and at_upstox.get(asset_id):
                shared.setdefault(tab_id, []).append(live.assets[asset_id]["name"])
            if tab_id not in same:
                continue
            pairs.setdefault(asset_id, {})[tab_id] = mine
            units[asset_id] = units.get(asset_id, 0) + held
    left_tabs: dict[int, set[Pair]] = {}
    left_isins: set[str] = set()
    for asset_id, by_tab in pairs.items():
        if at_upstox.get(asset_id, 0) > units[asset_id]:
            for tab_id, mine in by_tab.items():
                left_tabs.setdefault(tab_id, set()).update(mine)
        else:
            left_isins |= {isin for isin, one in theirs.items() if one == asset_id}
    return Once(
        {tab_id: frozenset(found) for tab_id, found in left_tabs.items()},
        frozenset(left_isins),
        {tab_id: sorted(found) for tab_id, found in shared.items()},
    )


def _lines_of(ledger, asset_id: int, accounts: Collection[int]) -> set[Pair]:
    """The tab's lines of a share that may be the units at Upstox: those in accounts of the same
    member; with units moved between them and another account, that one too, since the move has
    no money of its own to tell the two apart by."""
    every = {pair for pair in ledger.positions if pair[1] == asset_id}
    mine = {pair for pair in every if pair[0] in accounts}
    if mine and mine != every:
        for move in ledger.journal:
            ends = (move.entry.account_id, move.entry.to_account_id)
            if move.asset_id == asset_id and move.kind == "TRANSFER" and None not in ends:
                return every
    return mine


def without(rows: Iterable[dict[str, Any]], left: Collection[Pair]) -> list[dict[str, Any]]:
    """A tab's rows less the lines left out; a row with no line of its own goes whole."""
    if not left:
        return list(rows)
    kept = []
    for row in rows:
        lines = [ln for ln in row["lines"] if (ln["account_id"], row["asset"]["id"]) not in left]
        if any(line["qty_u"] for line in lines):
            kept.append({**row, "lines": lines})
    return kept


def ledger_without(ledger, left: Collection[Pair]):
    """The replayed tab less the lines left out, as ``core.history.daily`` reads one."""
    if not left:
        return ledger
    return SimpleNamespace(
        journal=[m for m in ledger.journal if (m.account_id, m.asset_id) not in left],
        positions={pair: held for pair, held in ledger.positions.items() if pair not in left},
    )


# ---- the daily values --------------------------------------------------------------------------
class History(NamedTuple):
    """The closing records and the trades since the first of them."""

    held: dict[int, dict[str, list[int | None]]]
    trades: list[upstoxbook.Trade]
    #: The last day whose trades are all known; None when the first year is not read in full.
    through: int | None

    def isins(self) -> set[str]:
        found = {isin for lines in self.held.values() for isin in lines}
        return found | {trade.isin for trade in self.trades if trade.isin}


def history(tx: Tx, today: int) -> History:
    held, _, _ = upstox_views._records(tx)
    if not held:
        return History({}, [], None)
    first, trades, through = min(held), [], None
    for fy in range(financial_year(first), financial_year(today) + 1):
        record = tx.report_get("trades", fy, "EQ")
        if record is None or record["state"] != "ok" or record["read_at"] is None:
            break
        rows = (record.get("payload") or {}).get("rows") or []
        trades += [trade for trade in map(upstoxbook.Trade.of, rows) if trade.day >= first]
        read_day, end = day_of_instant(record["read_at"]), fy_span(fy)[1]
        if read_day < fy_settled_from(fy):
            through = min(end, add_days(read_day, -1))
            break
        through = end
    return History(held, trades, through)


def series(tx: Tx, found: History, left: Collection[str]) -> Series:
    """The account's daily values less the shares counted in an own tab (``left``)."""
    if not found.held:
        return Series([], None, None)
    if found.through is None:
        return Series([], None, words.risk_upstox_trades(min(found.held)))
    held = {
        day: {isin: line for isin, line in lines.items() if isin not in left}
        for day, lines in found.held.items()
        if day <= found.through
    }
    trades = [t for t in found.trades if t.isin not in left and t.day <= found.through]
    isins = sorted({isin for lines in held.values() for isin in lines})
    events = [
        (event["isin"], event["ex_day"])
        for event in (tx.ca_events(isins, from_day=min(held)) if held else ())
        if event["kind"] in LOT_KINDS
    ]
    units = {day: {i: line[0] for i, line in lines.items()} for day, lines in held.items()}
    waiting = upstoxbook.uncredited(units, trades, events, EVE_REACH_DAYS)
    records = [
        (day, None if day in waiting else _worth(lines.values())) for day, lines in held.items()
    ]
    points = upstoxbook.entering(upstoxbook.points(records, trades))
    if not points:
        return Series([], None, words.RISK_UPSTOX_NO_VALUE)
    return Series(points, points[0].day, None)


def _worth(lines: Iterable[list[int | None]]) -> int | None:
    """What a record's holdings were worth; None when any of them has no price there."""
    total = 0
    for units, price in lines:
        if price is None:
            return None
        total += value_paise(units, price)
    return total
