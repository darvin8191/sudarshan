"""Futures and options in the owner's own tabs (M7.20, M7.28; v0.26.0).

A tab's ledger holds what is owned and never goes short, so F&O is kept beside it and never in it:
nothing here reaches the tab's value, its allocation, its return, the risk view or a capital gain.
It is a class of its own on the tab's page, and business income in the tax paper.

* **A contract** is an exchange, an underlying, an expiry, a strike and a kind (a future, a call or a
  put). Its symbol is OpenAlgo's name for it, made from those. Today's list of contracts gives its
  lot size and the key the feed prices it by. One that is no longer listed is entered with the lot
  size of the contract note, and has no price.
* **An entry** buys or sells whole lots. What it opens and what it closes is worked out first in,
  first out per account and contract, long and short alike, by the tax core's own pairing
  (``sudarshan.tax.business.pair``): what a tab says is booked and what the paper counts are one
  figure. Charges are kept apart and lower the paper's income, all parts of them (STT too: this is
  a business expense).
* **After the expiry** nothing is guessed. What is still open waits, in words, for the settlement
  price the owner confirms from his contract note (0 for an option that expired worthless). The
  settlement is the contract's: it closes it in every tab, and it can be taken back.
* **Money** is quantity times price, which holds for equity F&O (NFO, BFO). Commodity and currency
  contracts are not taken: their money is not that product.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from sudarshan.tax import business
from sudarshan.tax.model import Trade

from .core import freshness
from .core.days import day_of_instant, is_day
from .core.kinds import FO_EXCHANGES, FO_KINDS, FO_LOTS_MAX, NOTE_MAX, PRICE_SCALE, QTY_SCALE
from .core.money import is_int, paise_ok, price_ok, qty_ok, unit_price_u, value_paise
from .core.words import MONTHS, group_in
from .core.words import date as day_words
from .store import Invalid, NotFound, Refused, Tx
from .upstox import minute_of_day
from .views import NO_PRICE

BUY, SELL = "BUY", "SELL"
FUT = "FUT"
#: From this minute of its last day a contract no longer trades, and may be settled.
CLOSED_FROM_MIN = 15 * 60 + 30
UNDERLYING = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,29}")
WORDS = {
    "exchange": "Choose NSE F&O or BSE F&O. Commodity and currency contracts cannot be entered "
    "here yet.",
    "underlying": "Enter the symbol of the index or share, for example NIFTY or RELIANCE.",
    "expiry": "Enter the contract's expiry date.",
    "kind": "Choose a future, a call or a put.",
    "strike": "Enter the strike price of the option.",
    "side": "Choose bought or sold.",
    "lots": "Enter how many lots, as a whole number from 1 to {most}.",
    "lot_size": "This contract is not in today's list, so its lot size is not known here. Enter "
    "the lot size from your contract note.",
    "lot_size_bad": "Enter the lot size as a whole number above zero.",
    "lot_size_differs": "{name} is kept with a lot of {lot}. If that is wrong, delete its entries "
    "and enter them again with the right lot size.",
    "date": "Enter the day of the trade.",
    "future": "A trade cannot be dated after today.",
    "after_expiry": "{name} had expired by then. Enter a day up to its expiry.",
    "price": "Enter the price of one unit, above zero.",
    "charges": "Enter the charges as an amount, or leave them empty.",
    "too_big": "That quantity is larger than SUDARSHAN can keep. Check the lots and the lot size.",
    "note": "The note can have up to {most} characters.",
    "account": "Choose the account the trade was made in.",
    "upstox_account": "The Upstox account's F&O is read from Upstox itself. Choose another account.",
    "upstox_tab": "The Upstox portfolio shows its own positions; F&O entries belong to your own "
    "portfolios.",
    "archived": "This portfolio is archived. Bring it back before adding or changing entries.",
    "early": "{name} still trades. Its settlement can be entered once trading on {day} has ended.",
    "settle_price": "Enter the settlement price of one unit: 0 for an option that expired "
    "worthless.",
    "settle_zero_future": "A future settles at the price of its index or share, never at 0.",
    "settle_far": "{price} is more than half of this option's strike of {strike}, which looks "
    "like the price of the index or share. Enter what one unit of {name} itself was worth at "
    "expiry: for a call, how far the index or share settled above {strike}; for a put, how far "
    "below; 0 if it expired worthless.",
}
#: An option's worth at expiry above this part of its strike is refused as a slip (v0.26.0
#: review, rv-money 4): the owner typed the index's or the share's own level, which lies near the
#: strike. A true worth that large needs the underlying half as far again above a call's strike,
#: or at half a put's.
SETTLE_FAR = (1, 2)


# ---- a contract ------------------------------------------------------------------------------
def strike_text(strike_u: int, grouped: bool = False) -> str:
    """24000 or 292.5, as a symbol has it; 24,000 with ``grouped``, as a sentence does."""
    whole, part = divmod(strike_u, PRICE_SCALE)
    tail = f".{part:04d}".rstrip("0") if part else ""
    return (group_in(whole) if grouped else str(whole)) + tail


def symbol_of(underlying: str, expiry: int, strike_u: int, kind: str) -> str:
    """OpenAlgo's symbol: ``NIFTY24DEC2624000CE``, ``RELIANCE31DEC26FUT``."""
    month = MONTHS[expiry // 100 % 100 - 1].upper()
    strike = "" if kind == FUT else strike_text(strike_u)
    return f"{underlying}{expiry % 100:02d}{month}{expiry // 10000 % 100:02d}{strike}{kind}"


def name_of(contract: Mapping[str, Any]) -> str:
    """NIFTY 24 Dec 2026 24,000 CE; RELIANCE 31 Dec 2026 FUT."""
    kind = contract["option_type"]
    strike = "" if kind == FUT else f"{strike_text(contract['strike_u'], True)} "
    return f"{contract['underlying']} {day_words(contract['expiry'])} {strike}{kind}"


def contract_of(given: Any) -> dict[str, Any]:
    """The contract a form names, checked field by field; the owner's sentence for the first
    field that will not do. ``lot_size`` is None when he left it to today's list."""
    given = given if isinstance(given, Mapping) else {}
    if given.get("exchange") not in FO_EXCHANGES:
        raise Invalid(WORDS["exchange"])
    underlying = given.get("underlying")
    underlying = underlying.strip().upper() if isinstance(underlying, str) else ""
    if not UNDERLYING.fullmatch(underlying):
        raise Invalid(WORDS["underlying"])
    if not is_day(given.get("expiry")):
        raise Invalid(WORDS["expiry"])
    if given.get("option_type") not in FO_KINDS:
        raise Invalid(WORDS["kind"])
    strike_u = given.get("strike_u") or 0
    if given["option_type"] == FUT:
        strike_u = 0
    elif not is_int(strike_u) or not price_ok(strike_u) or strike_u <= 0:
        raise Invalid(WORDS["strike"])
    lot_size = given.get("lot_size")
    if lot_size is not None and (not is_int(lot_size) or not 0 < lot_size <= 1_000_000):
        raise Invalid(WORDS["lot_size_bad"])
    found = {
        "exchange": given["exchange"], "underlying": underlying, "expiry": given["expiry"],
        "strike_u": strike_u, "option_type": given["option_type"], "lot_size": lot_size,
    }  # fmt: skip
    found["symbol"] = symbol_of(underlying, found["expiry"], strike_u, found["option_type"])
    return found


def kept(tx: Tx, wanted: dict[str, Any], listing: Any, now: int) -> dict[str, Any]:
    """The contract as this book keeps it: the one it has, or a new one with the lot size of
    today's list (``listing``), else the owner's."""
    have = tx.rows(
        "fo_contract", "id", exchange=wanted["exchange"], symbol=wanted["symbol"]
    )  # fmt: skip
    if have:
        one = have[0]
        if wanted["lot_size"] is not None and wanted["lot_size"] != one["lot_size"]:
            raise Refused(WORDS["lot_size_differs"].format(name=name_of(one), lot=one["lot_size"]))
        return one
    lot_size = wanted["lot_size"] or (listing.lot_size if listing else None)
    if lot_size is None:
        raise Invalid(WORDS["lot_size"])
    key = listing.key if listing else None
    return tx.insert("fo_contract", {**wanted, "lot_size": lot_size, "instrument_key": key}, now)


def over(contract: Mapping[str, Any], now: int) -> bool:
    """Whether trading in the contract has ended."""
    today = day_of_instant(now)
    if today != contract["expiry"]:
        return today > contract["expiry"]
    return minute_of_day(now) >= CLOSED_FROM_MIN


# ---- an entry --------------------------------------------------------------------------------
def entry_values(tx: Tx, given: Any, contract: Mapping[str, Any], today: int) -> dict[str, Any]:
    """The columns of an entry, checked; the owner's sentence for the first that will not do."""
    given = given if isinstance(given, Mapping) else {}
    if given.get("side") not in (BUY, SELL):
        raise Invalid(WORDS["side"])
    lots, day, price_u = given.get("lots"), given.get("trade_date"), given.get("price_u")
    if not is_int(lots) or not 0 < lots <= FO_LOTS_MAX:
        raise Invalid(WORDS["lots"].format(most=group_in(FO_LOTS_MAX)))
    if not is_day(day):
        raise Invalid(WORDS["date"])
    if day > today:
        raise Invalid(WORDS["future"])
    if day > contract["expiry"]:
        raise Invalid(WORDS["after_expiry"].format(name=name_of(contract)))
    if not is_int(price_u) or not price_ok(price_u) or price_u <= 0:
        raise Invalid(WORDS["price"])
    charges = given.get("charges_paise") or 0
    if not is_int(charges) or not paise_ok(charges) or charges < 0:
        raise Invalid(WORDS["charges"])
    note = given.get("note")
    note = note.strip() if isinstance(note, str) else None
    if note and len(note) > NOTE_MAX:
        raise Invalid(WORDS["note"].format(most=NOTE_MAX))
    account = tx.get("account", given["account_id"]) if is_int(given.get("account_id")) else None
    if account is None:
        raise Invalid(WORDS["account"])
    if account["system"]:
        raise Refused(WORDS["upstox_account"])
    qty_u = lots * contract["lot_size"] * QTY_SCALE
    if not qty_ok(qty_u) or not paise_ok(amount := value_paise(qty_u, price_u)):
        raise Invalid(WORDS["too_big"])
    return {
        "account_id": account["id"], "side": given["side"], "trade_date": day, "lots": lots,
        "qty_u": qty_u, "price_u": price_u, "amount_paise": amount, "charges_paise": charges,
        "note": note or None,
    }  # fmt: skip


def _tab(tx: Tx, tab_id: int, writing: bool = True) -> dict[str, Any]:
    tab = tx.get("tab", tab_id)
    if tab is None:
        raise NotFound()
    if tab["system"] or tab["kind"] == "upstox":
        raise Refused(WORDS["upstox_tab"])
    if writing and tab["archived"]:
        raise Refused(WORDS["archived"])
    return tab


def add(tx: Tx, tab_id: int, request_id: str, wanted, entry, listing, now: int) -> int:
    """Write an entry (once per ``request_id``); the tab it is on."""
    if tx.by_request("fo_entry", request_id) is not None:
        return tab_id
    _tab(tx, tab_id)
    contract = kept(tx, wanted, listing, now)
    values = entry_values(tx, entry, contract, day_of_instant(now))
    row = {**values, "tab_id": tab_id, "contract_id": contract["id"]}
    tx.insert("fo_entry", row, now, request_id)
    return tab_id


def _entry(tx: Tx, entry_id: int) -> dict[str, Any]:
    entry = tx.get("fo_entry", entry_id)
    if entry is None:
        raise NotFound()
    _tab(tx, entry["tab_id"])
    return entry


def change(tx: Tx, entry_id: int, version: int, given: Any, now: int) -> int:
    """Replace an entry's fields, from its version. Its contract stays: another contract is
    another entry."""
    entry = _entry(tx, entry_id)
    contract = tx.get("fo_contract", entry["contract_id"])
    values = entry_values(tx, given, contract, day_of_instant(now))
    tx.change("fo_entry", entry_id, version, values, now)
    return entry["tab_id"]


def remove(tx: Tx, entry_id: int, version: int, now: int) -> int:
    entry = _entry(tx, entry_id)
    tx.change("fo_entry", entry_id, version, {}, now)  # only from the version it was decided on
    tx.remove("fo_entry", entry_id)
    tx.fo_sweep()
    return entry["tab_id"]


def settle(tx: Tx, contract_id: int, version: int, price_u: Any, now: int) -> dict[str, Any]:
    """Keep the settlement price the owner confirms for an expired contract, or take it back
    (``price_u`` None)."""
    contract = tx.get("fo_contract", contract_id)
    if contract is None:
        raise NotFound()
    if price_u is None:
        return tx.change("fo_contract", contract_id, version,
                         {"settle_price_u": None, "settled_at": None}, now)  # fmt: skip
    if not over(contract, now):
        day = day_words(contract["expiry"])
        raise Refused(WORDS["early"].format(name=name_of(contract), day=day))
    if not is_int(price_u) or not price_ok(price_u) or price_u < 0:
        raise Invalid(WORDS["settle_price"])
    if price_u == 0 and contract["option_type"] == FUT:
        raise Invalid(WORDS["settle_zero_future"])
    strike = contract["strike_u"]
    if contract["option_type"] != FUT and strike and price_u * SETTLE_FAR[1] > strike * SETTLE_FAR[0]:
        raise Invalid(
            WORDS["settle_far"].format(
                price=strike_text(price_u, grouped=True),
                strike=strike_text(strike, grouped=True),
                name=name_of(contract),
            )
        )
    return tx.change("fo_contract", contract_id, version,
                     {"settle_price_u": price_u, "settled_at": now}, now)  # fmt: skip


# ---- what is open and what is booked -----------------------------------------------------------
def tuple_of(contract: Mapping[str, Any]) -> tuple:
    """The contract as the tax core keys one. The scrip is OpenAlgo's symbol, so that a contract
    of the owner's own never meets one of Upstox's reports."""
    return (contract["exchange"], contract["symbol"], contract["expiry"], contract["strike_u"],
            contract["option_type"])  # fmt: skip


def trades_of(entries: Iterable[Mapping], contracts: Mapping[int, Mapping], taxpayer: int = 0,
              seq0: int = 0) -> list[Trade]:  # fmt: skip
    """The entries as the tax core's trades, in the order they were made."""
    ordered = sorted(entries, key=lambda e: (e["trade_date"], e["id"]))
    return [
        Trade(
            taxpayer, e["account_id"], e["trade_date"], n, e["side"], "FO",
            tuple_of(contracts[e["contract_id"]]), e["qty_u"], e["price_u"], e["amount_paise"],
            "ledger", e["charges_paise"],
        )
        for n, e in enumerate(ordered, start=seq0)
    ]  # fmt: skip


def settlements(contracts: Iterable[Mapping[str, Any]], now: int) -> dict[tuple, int | None]:
    """Each contract past its last day: the price the owner confirmed, or None while it waits."""
    return {tuple_of(c): c["settle_price_u"] for c in contracts if over(c, now)}


def price_of(tx: Tx, prices, contract: Mapping[str, Any], today: int) -> dict[str, Any]:
    """The ``PriceInfo`` of a contract: the feed's tick, else the last price the closing record
    kept; none for one that is not listed."""
    if not contract["instrument_key"]:
        return dict(NO_PRICE)
    asked = {"id": 0, "kind": "listed", "instrument_key": contract["instrument_key"]}
    info = prices.now(tx, asked, today)
    if info["price_u"] is not None and (info["day"] or 0) >= (contract["close_day"] or 0):
        return info
    if contract["close_price_u"] is None:
        return info
    return {"price_u": contract["close_price_u"], "prev_close_u": None,
            "day": contract["close_day"], "at": contract["close_at"], "source": "feed",
            "basis": "last", "late": False}  # fmt: skip


def live_contracts(tx: Tx, today: int) -> list[dict[str, Any]]:
    """The contracts of the tabs in use that still trade today."""
    tabs = {t["id"] for t in tx.rows("tab") if not t["archived"]}
    used = {e["contract_id"] for e in tx.rows("fo_entry") if e["tab_id"] in tabs}
    return [c for c in tx.rows("fo_contract", "id") if c["id"] in used and c["expiry"] >= today]


def live_keys(tx: Tx, today: int) -> list[str]:
    return [c["instrument_key"] for c in live_contracts(tx, today) if c["instrument_key"]]


def contract_row(contract: Mapping[str, Any], now: int) -> dict[str, Any]:
    """types.ts ``FoContract``."""
    names = ("id", "exchange", "underlying", "expiry", "strike_u", "option_type", "symbol",
             "lot_size", "settle_price_u", "settled_at", "version")  # fmt: skip
    listed = bool(contract["instrument_key"]) and not over(contract, now)
    return {
        **{name: contract[name] for name in names}, "name": name_of(contract), "listed": listed
    }  # fmt: skip


ENTRY = ("id", "contract_id", "account_id", "side", "trade_date", "lots", "qty_u", "price_u",
         "amount_paise", "charges_paise", "note", "version")  # fmt: skip


def book(tx: Tx, tab_id: int, prices, now: int) -> dict[str, Any]:
    """types.ts ``FoBook``: the tab's F&O, priced at ``now``."""
    _tab(tx, tab_id, writing=False)
    today = day_of_instant(now)
    entries = tx.rows("fo_entry", "trade_date,id", tab_id=tab_id)
    used = {e["contract_id"] for e in entries}
    contracts = {c["id"]: c for c in tx.rows("fo_contract", "expiry,id") if c["id"] in used}
    ids = {tuple_of(c): c["id"] for c in contracts.values()}
    settled = settlements(contracts.values(), now)
    # A contract may be settled on the evening of its last day; the pairing closes what is open
    # only from the day after, so it is told a day past every expiry that is over.
    trades = trades_of(entries, contracts)
    ended = business.pair([t for t in trades if t.instrument in settled], settled, 99991231)
    running = business.pair([t for t in trades if t.instrument not in settled], {}, today)
    positions: dict[tuple[int, int], dict[str, Any]] = {}
    for row in (*running.open, *ended.unknown_settlement):
        _, account_id, instrument, side, day, qty_u, paise = row
        one = contracts[ids[instrument]]
        at = positions.setdefault((one["id"], account_id), {
            "contract_id": one["id"], "account_id": account_id,
            "side": "long" if side == BUY else "short", "qty_u": 0, "opened_paise": 0,
            "since": day, "state": "to_settle" if instrument in settled else "open",
        })  # fmt: skip
        at["qty_u"] += qty_u
        at["opened_paise"] += paise
    session = prices.last_session_day(today, now)
    for at in positions.values():
        one = contracts[at["contract_id"]]
        info = price_of(tx, prices, one, today)
        at["lots"] = at["qty_u"] // (one["lot_size"] * QTY_SCALE)
        at["avg_price_u"] = unit_price_u(at["opened_paise"], at["qty_u"])
        at["price"] = info
        at["fresh"] = freshness.of_price(info, today=today, last_session_day=session).as_dict()
        waits = at["state"] == "to_settle"
        at["pnl_paise"] = None if waits else pnl(at, info["price_u"])
        # What it last traded at on its last day: a figure to check, never one to use by itself.
        at["suggested_u"] = info["price_u"] if waits and info["day"] == one["expiry"] else None
    closed: dict[tuple[int, int], dict[str, Any]] = {}
    for piece in (*running.realised, *ended.realised):
        contract_id = ids[piece.instrument]
        row = closed.setdefault((contract_id, piece.account), {
            "contract_id": contract_id, "account_id": piece.account, "pnl_paise": 0, "qty_u": 0,
            "last_day": 0,
        })  # fmt: skip
        row["pnl_paise"] += piece.pnl_paise
        row["qty_u"] += piece.qty_u
        row["last_day"] = max(row["last_day"], piece.close_day)
    shown = sorted(positions.values(), key=lambda p: (p["state"] == "open",
                   contracts[p["contract_id"]]["expiry"], p["contract_id"], p["account_id"]))  # fmt: skip
    known = [p["pnl_paise"] for p in shown if p["pnl_paise"] is not None]
    return {
        "tab_id": tab_id,
        "today": today,
        "read_at": now,
        "contracts": [contract_row(c, now) for c in contracts.values()],
        "positions": shown,
        "closed": sorted(closed.values(), key=lambda c: (-c["last_day"], c["contract_id"])),
        "entries": [{name: e[name] for name in ENTRY} for e in reversed(entries)],
        "pnl_paise": sum(known) if known else None,
        "unpriced": sum(1 for p in shown if p["state"] == "open" and p["pnl_paise"] is None),
        "to_settle": sum(1 for p in shown if p["state"] == "to_settle"),
        "booked_paise": sum(c["pnl_paise"] for c in closed.values()) if closed else None,
        "charges_paise": sum(e["charges_paise"] for e in entries),
    }


def pnl(position: Mapping[str, Any], price_u: int | None) -> int | None:
    """What the open units have made at a price (types.ts has the phone's twin)."""
    if price_u is None:
        return None
    now = value_paise(position["qty_u"], price_u)
    opened = position["opened_paise"]
    return now - opened if position["side"] == "long" else opened - now


# ---- the tax paper -----------------------------------------------------------------------------
def for_tax(tx: Tx, accounts: Collection[int], taxpayer: int, seq0: int, up_to: int, now: int):
    """``(trades, settlements, words)`` of the accounts the paper counts by their ledger, with the
    entries dated up to ``up_to``. A contract that waits for its settlement is passed as None: the
    core then lists it as unknown, an option too, and never takes it as worthless."""
    entries = [
        e for e in tx.rows("fo_entry", "trade_date,id")
        if e["account_id"] in accounts and e["trade_date"] <= up_to
    ]  # fmt: skip
    if not entries:
        return [], {}, []
    used = {e["contract_id"] for e in entries}
    contracts = {c["id"]: c for c in tx.rows("fo_contract", "id") if c["id"] in used}
    trades = trades_of(entries, contracts, taxpayer, seq0)
    settled = settlements(contracts.values(), now)
    waiting = {row[2] for row in business.pair(trades, settled, 99991231).unknown_settlement}
    names = sorted(name_of(c) for c in contracts.values() if tuple_of(c) in waiting
                   and settled.get(tuple_of(c), 0) is None and c["expiry"] <= up_to)  # fmt: skip
    return trades, settled, [waiting_words(names)] if names else []


def waiting_words(names: list[str]) -> str:
    count = len(names)
    shown = ", ".join(names[:5]) + (f" and {count - 5} more" if count > 5 else "")
    has, it = ("contract has", "it is") if count == 1 else ("contracts have", "they are")
    return (
        f"{count} F&O {has} expired in your own portfolios with no settlement confirmed: {shown}. "
        f"Open F&O on that portfolio and enter the settlement; until then {it} in no figure."
    )
