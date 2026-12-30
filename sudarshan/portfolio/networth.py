"""The household's net worth (M7.41): which parts there are, each once, and the closes behind them.

``core/networth.py`` has the sums; this module reads the store for them, inside one transaction.

**What is counted.** The Upstox account's shares (each holding as the Holdings view values it), the
mutual funds held there at their NAV (D27, ``mutual_funds.py``) and its
own cash (``core.networth.Cash``: what is free, what is held as margin, profit not settled yet);
every tab of the owner's that is in use, one part for each member whose accounts it holds; less the
loans of those tabs.

**What is never counted twice.**

* A share at Upstox and in an own tab is added: an own tab is another account. Only in a tab the
  owner said lists his Upstox shares too (the setting ``upstox_same_tabs``, one choice for the Risk
  page and for this one) is it counted once, on the side that holds more units now, for every day
  of the line as well (``upstox_risk.once``).
* A mutual fund at Upstox and in an own tab of the same member is counted once, on the side that holds
  more units, unless the owner said that tab's units are in other folios
  (``upstox_other_fund_tabs``): he could type them in while SUDARSHAN did not read them.
* The margin that pledged shares give is not money: the shares are counted, the pledge is not.
* What the Upstox tab counts as held is what is counted here (``upstox.held_qty_u``): shares still
  arriving (T1) stand beside the quantity on the card and are in neither value.
* A line of a tab belongs to the member of its account, so to one member. A loan is subtracted once,
  in the first tab that has it: for the member whose accounts that tab holds, for the owner when
  it holds none, and for no one member when it holds several members' (the family's figure has it).
  With a tab that cannot be worked out its loans are left out too, never subtracted alone.

**What is not counted is said** (``not_counted``): an archived tab, a loan on no tab, futures and
options, open positions. None of them is dropped in silence. The mutual funds are a part only while
there are some: an account without any has no part, and a read of them that Upstox refuses is said
there, with every other figure as it was.

**The line** is worked out from closing figures already kept: the Upstox closing records (shares and
funds) and each asset's own closes. A trading day on which any part has none is a gap.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any, NamedTuple

from . import mutual_funds, serialize, sharing, upstox_risk
from .core import freshness, history, networth, words
from .core.days import add_days, day_of_instant, is_weekday
from .core.filters import Filters
from .core.kinds import HOLDING_KINDS, UPSTOX_HISTORY_DAYS
from .core.money import round_div, value_paise
from .store import StoreError, Tx
from .upstox import held_qty_u

log = logging.getLogger(__name__)

SHARES, CASH = "Upstox shares", "Cash at Upstox"
SAME = "upstox_same_tabs"
WORDS = {
    "tab": "This tab could not be worked out just now. Open it to see what it says.",
    "no_margin": "Upstox did not say how much cash it holds as margin, so only the free cash is "
    "counted.",
    "no_cash": "Upstox did not say how much cash is free.",
    "archived": "{name} is archived, so {value} in it is not counted.",
    "archived_loans": "{name} is archived, so neither {value} in it nor {loans} owed on it is "
    "counted.",
    "archived_unread": "{name} is archived, so nothing in it is counted.",
    "loose": "{name} ({value}) is on no tab, so it is not subtracted. Open one of your tabs to "
    "move it there.",
    "fo": "Futures and options kept in your own tabs are not counted, as in the tabs themselves.",
    "funds_unread": "Mutual funds at Upstox are not counted. {why}",
    "fund_unpriced": "Upstox gave neither a NAV nor a buying price for {names}, so {it} not counted.",
    "fund_unsure": "SUDARSHAN cannot tell whether {names} in your own tabs {is_} one of the funds at "
    "Upstox, because {it} typed in by hand. Add {them} to the tab again from the list of funds "
    "to have {them} counted once.",
    "positions": "Open positions and MTF shares at Upstox are not counted. The cash held as "
    "margin for them is.",
}


class Close(NamedTuple):
    """One part at the close of each day, as the line reads it."""

    key: str
    tab_id: int | None
    name: str
    member_id: int | None
    days: Mapping[int, int | None]
    loans: list[list[tuple[int, int]]]


def _part(key: str, name: str, member_id: int | None, **more: Any) -> dict[str, Any]:
    return {"key": key, "tab_id": None, "name": name, "member_id": member_id, "state": "ok",
            "read_at": None, "note": None, "rows": [], "cash_paise": None, "cash": None,
            "closed_today_paise": 0, "closed_today_base_paise": 0, "loans": [], **more}  # fmt: skip


# ---- the Upstox account --------------------------------------------------------------------------
def held_now(part: Mapping[str, Any] | None) -> dict[str, int]:
    """Units at Upstox by ISIN, as the holdings part has them."""
    found: dict[str, int] = {}
    for row in (part or {}).get("data") or ():
        isin = row.get("isin") or upstox_risk.isin_or_key(row["instrument_key"])
        found[isin] = found.get(isin, 0) + held_qty_u(row)
    return found


def held_at_close(tx: Tx) -> dict[str, int]:
    """The same from the newest closing record with holdings."""
    days = [r["day"] for r in tx.rows("upstox_eod", "day") if r["holdings_value_paise"] is not None]
    found: dict[str, int] = {}
    for line in tx.rows("upstox_eod_holding", "instrument_key", day=days[-1]) if days else ():
        isin = upstox_risk.isin_or_key(line["instrument_key"])
        found[isin] = found.get(isin, 0) + held_qty_u(line)
    return found


def _funds(kept: Any) -> Mapping[str, Any] | None:
    """The funds of a closing record. The closing job hands the store JSON text, which the store
    writes as JSON once more, so a record gives the text back (``eod.record_upstox``)."""
    found = json.loads(kept) if isinstance(kept, str) else kept
    return found if isinstance(found, Mapping) else None


def _holding_row(row: Mapping[str, Any], asset: Mapping[str, Any] | None, ident: int,
                 account_id: int, today: int, read_at: int | None) -> dict[str, Any]:  # fmt: skip
    """One Upstox holding as ``NetWorthRow`` (types.ts): the value and the Today of the Holdings
    view, whose previous close is Upstox's own."""
    qty = held_qty_u(row)
    fresh = freshness.Freshness(freshness.FRESH, None)
    ref = {"id": ident, "kind": "listed", "name": row["name"], "exchange": row["exchange"],
           "symbol": row["symbol"], "isin": row.get("isin"), "tags": [],
           "asset_class": (asset or {}).get("asset_class") or "other",
           "sector": (asset or {}).get("sector") or None, "mcap": (asset or {}).get("mcap")}  # fmt: skip
    return {
        "asset": serialize.asset_ref(ref),
        "known_class": asset is not None,
        "price": {"price_u": row["last_price_u"], "prev_close_u": row["close_price_u"],
                  "day": today, "at": read_at, "source": "quote", "basis": "last", "late": False},
        "fresh": fresh.as_dict(),
        "today_mode": "ok",
        "cas": row.get("cas", False), "auction_from": row.get("auction_from"),
        "auction_until": row.get("auction_until"), "auction_close": row.get("auction_close"),
        "lines": [{"account_id": account_id, "qty_u": qty, "open_qty_u": qty,
                   "cost_paise": value_paise(qty, row["avg_price_u"]), "in_today_paise": 0,
                   "out_today_paise": 0, "over_year_qty_u": 0}],
    }  # fmt: skip


def _shares_part(tx: Tx, account, found, left: Collection[str], today: int) -> dict[str, Any]:
    said = {"state": found["state"], "read_at": found["read_at"], "note": found["note"]}
    owned = upstox_risk.own_assets(tx)
    by_key = {a["instrument_key"]: a for a in owned.values() if a.get("instrument_key")}
    rows = []
    for at, row in enumerate(found["data"] or (), start=1):
        isin = row.get("isin") or upstox_risk.isin_or_key(row["instrument_key"])
        if isin in left:
            continue
        asset = owned.get(isin) or by_key.get(row["instrument_key"])
        ident = asset["id"] if asset else -at
        rows.append(_holding_row(row, asset, ident, account["id"], today, found["read_at"]))
    return _part("shares", SHARES, account["member_id"], rows=rows, **said)


def _names(names: Collection[str]) -> str:
    shown = list(names)
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


def _funds_part(home: Household, found) -> dict[str, Any] | None:
    """The mutual funds at Upstox (D27), or None while there are none to count. A read that failed
    is a part that is missing only when a closing record says that funds are held there."""
    if not home.funds:
        lost = found["data"] is None and home.funds_kept
        return None if not lost else _part(
            mutual_funds.KEY, mutual_funds.NAME, home.owner_id, state=networth.MISSING,
            read_at=found["read_at"], note=found["note"],
        )  # fmt: skip
    prices, at = home.views.prices, found["read_at"]
    session = prices.last_session_day(home.today, home.now)
    rows = [mutual_funds.holding_row(fund, home.upstox["id"], home.today, session, at,
                                     prices.holidays())
            for fund in home.funds if fund.known and fund.key not in home.funds_once.isins]  # fmt: skip
    note = found["note"]
    unknown = [fund.name for fund in home.funds if not fund.known]
    unsure = mutual_funds.unsure(home.funds, {t: v for t, v in home.lives.items() if v})
    if not note and unknown:
        note = WORDS["fund_unpriced"].format(
            names=_names(unknown), it="it is" if len(unknown) == 1 else "they are"
        )
    elif not note and unsure:
        one = len(unsure) == 1
        note = WORDS["fund_unsure"].format(
            names=_names(unsure), is_="is" if one else "are", them="it" if one else "them",
            it="it was" if one else "they were",
        )  # fmt: skip
    return _part(
        mutual_funds.KEY, mutual_funds.NAME, home.owner_id, state=found["state"], read_at=at,
        note=note, rows=[{**row, "known_class": True} for row in rows],
    )  # fmt: skip


def _cash_part(account, found) -> dict[str, Any]:
    cash = networth.cash_of(found["data"])
    said = {"state": found["state"], "read_at": found["read_at"], "note": found["note"]}
    if cash is None:
        said = {**said, "state": networth.MISSING, "note": found["note"] or WORDS["no_cash"]}
        return _part("cash", CASH, account["member_id"], **said)
    if cash.held_paise is None and not said["note"]:
        said["note"] = WORDS["no_margin"]
    return _part(
        "cash", CASH, account["member_id"], cash_paise=cash.paise, cash=cash._asdict(), **said
    )


# ---- the household -------------------------------------------------------------------------------
class Household:
    """The owner's tabs replayed once and shared out by member, for the figures now and for the
    line. ``held`` are the units at Upstox a share in a tab may be the same as, ``units`` the
    rows of the mutual funds held there (as read, or as the newest record kept them)."""

    def __init__(self, views, tx: Tx, held: Mapping[str, int], now: int,
                 units: Iterable[Mapping[str, Any]] = ()):  # fmt: skip
        self.views, self.tx, self.now, self.today = views, tx, now, day_of_instant(now)
        self.accounts = {a["id"]: a for a in tx.rows("account", "id")}
        self.upstox = next(a for a in self.accounts.values() if a["kind"] == "upstox")
        self.owner_id = self.upstox["member_id"]
        every = tx.rows("tab", "position,id")
        own = [t for t in every if not (t["system"] or t["kind"] == "upstox")]
        self.tabs = [t for t in own if not t["archived"]]
        self.archived = [t for t in own if t["archived"]]
        self.lives = {t["id"]: self._live(t) for t in self.tabs}
        row = tx.setting_get(SAME)
        self.same = set(row["value"] if row else ()) & {t for t, live in self.lives.items() if live}
        self.once = self._once(held)
        self.other_funds = mutual_funds.others(tx)
        self.funds = mutual_funds.read(tx, units, self.today)
        self.funds_kept = bool(mutual_funds.newest(tx)[1])
        self.funds_once = mutual_funds.once(
            tx, self.funds, self.owner_id, {t: v for t, v in self.lives.items() if v},
            self.other_funds,
        )  # fmt: skip
        self.loans = self._loans()

    def _live(self, tab, accounts: Iterable[int] = ()):
        """The tab as its own page has it, narrowed to some accounts; None when it does not
        replay: one such tab is named and left out, and the others still count."""
        filters = Filters.of({"accounts": sorted(accounts)}) if accounts else Filters()
        try:
            return self.views._live(self.tx, tab, filters, self.today, self.now)
        except StoreError:
            return None

    def _once(self, held: Mapping[str, int]) -> upstox_risk.Once:
        owned = upstox_risk.own_assets(self.tx)
        known = {isin: owned[isin]["id"] for isin in held if isin in owned}
        units: dict[int, int] = {}
        for isin, asset_id in known.items():
            units[asset_id] = units.get(asset_id, 0) + held[isin]
        rows = [{"asset": {"id": i}, "lines": [{"qty_u": qty}]} for i, qty in units.items()]
        book = upstox_risk.Book(0, self.owner_id, None, rows, 0, known)
        lives = {tab_id: live for tab_id, live in self.lives.items() if live}
        recorded = {upstox_risk.isin_or_key(line["instrument_key"])
                    for line in self.tx.rows("upstox_eod_holding", "instrument_key")}  # fmt: skip
        return upstox_risk.once(self.tx, book, lives, {*recorded, *held}, self.same)

    def carriers(self, tab) -> set[int]:
        """The members whose accounts the tab's entries name."""
        named = {
            i for e in self.tx.entries(tab["id"]) for i in (e["account_id"], e["to_account_id"])
        }
        return {self.accounts[i]["member_id"] for i in named if i in self.accounts}

    def _loans(self) -> dict[int, tuple[int | None, list[dict[str, Any]]]]:
        """Each tab's loans, every loan once, with the member they are for. A tab that cannot be
        worked out has none here: one that stands on another tab too is counted there."""
        found, seen = {}, set()
        for tab in self.tabs:
            known = self.lives[tab["id"]] is not None
            mine = [loan for loan in self.views._liabilities(self.tx, tab, self.today, None, self.now)
                    if known and loan["asset_id"] not in seen]  # fmt: skip
            seen |= {loan["asset_id"] for loan in mine}
            who = self.carriers(tab)
            member = self.owner_id if not who else next(iter(who)) if len(who) == 1 else None
            found[tab["id"]] = (member, mine)
        return found

    def left_of(self, tab_id: int) -> frozenset[upstox_risk.Pair]:
        none: frozenset[upstox_risk.Pair] = frozenset()
        return self.once.tabs.get(tab_id, none) | self.funds_once.tabs.get(tab_id, none)

    def tab_parts(self, tab) -> list[dict[str, Any]]:
        """A part for each member the tab carries, with the loans that are theirs. A tab that cannot
        be worked out, or one member's side of it, is left out whole: no loan of it is counted."""
        who, live = self.carriers(tab), self.lives[tab["id"]]
        loans_of, loans = self.loans[tab["id"]]
        lives = {}
        for member in sorted(who):
            mine = {i for i, a in self.accounts.items() if a["member_id"] == member}
            lives[member] = live if live is None or len(who) == 1 else self._live(tab, mine)
        if live is None or None in lives.values():
            return [_part("tab", tab["name"], member, tab_id=tab["id"], state=networth.MISSING,
                          note=WORDS["tab"]) for member in lives or [loans_of]]  # fmt: skip
        found = {}
        for member, seen in lives.items():
            rows = upstox_risk.without(seen.rows, self.left_of(tab["id"]))
            found[member] = _part(
                "tab", tab["name"], member, tab_id=tab["id"], read_at=self.now,
                rows=[{**row, "known_class": True} for row in rows],
                closed_today_paise=seen.fixed["closed_today_paise"],
                closed_today_base_paise=seen.fixed["closed_today_base_paise"],
            )  # fmt: skip
        if loans:
            if loans_of not in found:
                found[loans_of] = _part("tab", tab["name"], loans_of, tab_id=tab["id"],
                                        read_at=self.now)  # fmt: skip
            found[loans_of]["loans"] = loans
        return list(found.values())

    # ---- the closes ----
    def closes(self) -> list[Close]:
        """Every part at each close kept, the same shares left out as now."""
        shares, cash = {}, {}
        left, prices = self.once.isins, {}
        if left:
            for line in self.tx.rows("upstox_eod_holding", "instrument_key"):
                if upstox_risk.isin_or_key(line["instrument_key"]) not in left:
                    prices.setdefault(line["day"], []).append((held_qty_u(line), line["price_u"]))
        for row in self.tx.rows("upstox_eod", "day"):
            value = row["holdings_value_paise"]
            if value is not None and left:
                kept = prices.get(row["day"], ())
                known = all(price is not None for _, price in kept)
                value = sum(value_paise(qty, price) for qty, price in kept) if known else None
            shares[row["day"]] = value
            money = networth.cash_of(_funds(row["funds"]))
            cash[row["day"]] = None if money is None else money.paise
        found = [Close("shares", None, SHARES, self.owner_id, shares, []),
                 Close("cash", None, CASH, self.owner_id, cash, [])]  # fmt: skip
        units = mutual_funds.close_days(self.tx.rows("upstox_eod", "day"), self.funds_once.isins)
        if units is not None:
            found.append(Close(mutual_funds.KEY, None, mutual_funds.NAME, self.owner_id, units, []))
        days = self.days(min(shares, default=None))
        for tab in self.tabs:
            found += self._tab_closes(tab, days)
        return found

    def days(self, first_record: int | None) -> list[int]:
        """The trading days a closing figure is looked for, oldest first: at most 400."""
        firsts = [m.day for live in self.lives.values() if live for m in live.ledger.journal]
        first = min(
            [*firsts, *([] if first_record is None else [first_record])], default=self.today
        )
        shut, day, found = set(self.views.prices.holidays()), self.today, []
        while day >= first and len(found) < UPSTOX_HISTORY_DAYS:
            if is_weekday(day) and day not in shut:
                found.append(day)
            day = add_days(day, -1)
        return found[::-1]

    def _tab_closes(self, tab, days: list[int]) -> list[Close]:
        live, left = self.lives[tab["id"]], self.left_of(tab["id"])
        loans_of, loans = self.loans[tab["id"]]
        owed = [[(p["day"], round_div(p["price_u"], 100)) for p in
                 self.tx.price_points(loan["asset_id"])] for loan in loans]  # fmt: skip
        who = sorted(self.carriers(tab))
        moves: dict[int, list[networth.Change]] = {member: [] for member in who}
        quotes: dict[int, history.Quotes] = {}
        if live is not None:
            for move in live.ledger.journal:
                pair = (move.account_id, move.asset_id)
                if move.asset_id is None or not move.qty_u or pair in left:
                    continue
                moves[self.accounts[move.account_id]["member_id"]].append(
                    (move.day, *pair, move.qty_u, move.cost_paise)
                )
            used = [live.assets[i] for i in sorted({c[2] for one in moves.values() for c in one})]
            used = [asset for asset in used if asset["kind"] in HOLDING_KINDS]
            closes = self.views.prices.closes(self.tx, used)
            quotes = {i: history.Quotes.of(quote) for i, quote in closes.items()}
        shut = self.views.prices.holidays()

        def close(member: int | None) -> Close:
            """Of a tab that cannot be worked out nothing is known: every day of it is a gap."""
            values = networth.value_days(moves.get(member, ()), quotes, days, shut) if live else {}
            return Close("tab", tab["id"], tab["name"], member, values, [])

        found: dict[int | None, Close] = {member: close(member) for member in who}
        if owed or (live is None and not who):
            found[loans_of] = (found.get(loans_of) or close(loans_of))._replace(loans=owed)
        return list(found.values())

    def line(self, closes: Iterable[Close], days: list[int]) -> list[tuple[int, int | None]]:
        closes = list(closes)
        points = networth.line(days, [c.days for c in closes], [o for c in closes for o in c.loans])
        # today's own close is not kept yet: the phone ends the line on the figure of the moment
        return points[:-1] if points and points[-1] == (self.today, None) else points

    # ---- what is left out, in words ----
    def not_counted(self) -> list[str]:
        said = []
        for tab in self.archived:
            live = self._live(tab)
            owed = sum(loan["outstanding_paise"] for loan in
                       self.views._liabilities(self.tx, tab, self.today, None, self.now))  # fmt: skip
            worth = live.totals["value_paise"] if live else 0
            key = ("archived_unread" if live is None else "archived_loans" if owed else
                   "archived" if worth else None)  # fmt: skip
            if key:
                said.append(WORDS[key].format(name=tab["name"], value=words.rupees(worth),
                                              loans=words.rupees(owed)))  # fmt: skip
        for asset in self.tx.rows("asset", kind="liability"):
            if not self.tx.tabs_of_liability(asset["id"]):
                loan = self.views._loan_line(
                    self.tx, asset, 30, self.today, None, self.today, loose=True
                )
                if loan is not None and loan["outstanding_paise"]:
                    value = words.rupees(loan["outstanding_paise"])
                    said.append(WORDS["loose"].format(name=asset["name"], value=value))
        if self.tx.count("fo_entry"):
            said.append(WORDS["fo"])
        return [*said, WORDS["positions"]]


def _lines(home: Household) -> tuple[list[Close], list[int], dict[int | None, list]]:
    """The closes, the days asked, and the line of the family (None) and of each member; kept
    while no entry, price, record or choice changes, and no tab begins or stops to work out."""
    tx = home.tx
    key = ("networth", home.today, home.views.prices.stamp(tx), tx.upstox_stamp(), home.once.isins,
           home.funds_once.isins, tuple(sorted(home.funds_once.tabs.items())),
           tuple(sorted(t for t, live in home.lives.items() if live is None)),
           tuple(sorted(home.once.tabs.items())), tuple(sorted(home.accounts[a]["member_id"] * 10**6 + a
                                                               for a in home.accounts)),
           tuple((t["id"], t["version"], t["name"]) for t in home.tabs))  # fmt: skip
    kept = home.views.cache.get(key)
    if kept is None:
        closes = home.closes()
        days = home.days(min(closes[0].days, default=None))
        lines = {None: home.line(closes, days)}
        for member in sorted({c.member_id for c in closes if c.member_id is not None}):
            lines[member] = home.line([c for c in closes if c.member_id == member], days)
        kept = (closes, days, lines)
        home.views.cache.put(key, kept)
    return kept


def report(views, tx: Tx, book: Mapping[str, Any], now: int) -> dict[str, Any]:
    """``NetWorthReport`` (types.ts) from the holdings and the funds the Upstox reader gave."""
    units = book["mutual_funds"]
    home = Household(views, tx, held_now(book["holdings"]), now, units["data"] or ())
    funds = _funds_part(home, units)
    parts = [_shares_part(tx, home.upstox, book["holdings"], home.once.isins, home.today),
             *([] if funds is None else [funds]), _cash_part(home.upstox, book["funds"])]  # fmt: skip
    for tab in home.tabs:
        parts += home.tab_parts(tab)
    _, _, lines = _lines(home)
    setting = tx.setting_get(SAME)
    return {
        "read_at": now,
        "today": home.today,
        "owner_id": home.owner_id,
        "members": [{"id": m["id"], "name": m["name"]} for m in tx.rows("member", "id")],
        "parts": parts,
        "figures": networth.figures(parts),
        "lines": [{"member_id": who, "points": [list(point) for point in points]}
                  for who, points in lines.items()],
        "shared": [
            {"tab_id": t["id"], "names": home.once.shared[t["id"]], "once": t["id"] in home.same,
             "words": words.risk_both(home.once.shared[t["id"]], t["name"], t["id"] in home.same)}
            for t in home.tabs if t["id"] in home.once.shared
        ] + mutual_funds.shared(home.funds_once, home.tabs, home.other_funds),
        "same_tabs": sorted(setting["value"]) if setting else [],
        "other_fund_tabs": sorted(home.other_funds),
        "not_counted": home.not_counted() if funds or not units["note"] or units["data"] is not None
        else [WORDS["funds_unread"].format(why=units["note"]), *home.not_counted()],
    }  # fmt: skip


def seen_by(tx: Tx, member: Any, now: int) -> Callable[[str, int | None], bool]:
    """Whether a family member is shown the worth of a part already, by the rule their own requests
    go by (``sharing.access_for``): a tab shared with them with its figures; the shares at Upstox
    with the Upstox tab; the cash with that tab and their funds."""
    access = sharing.access_for(tx, sharing.member_key(member), now)
    figures = {s["tab_id"] for s in access.shares if s["level"] == "view"}
    if "pnl" in access.hidden:
        figures = set()
    upstox = access.upstox_tab_id in figures

    def seen(key: str, tab_id: int | None) -> bool:
        if key == "tab":
            return tab_id in figures
        return upstox and (key != "cash" or access.funds_shown)

    return seen


def closing(views, tx: Tx, now: int, member: Any = None) -> dict[str, Any]:
    """``NetWorthClose`` (types.ts): the family's figure at the newest close that has every part,
    and the parts it is made of. Nothing is read from Upstox for it. With ``member``, each part says
    whether that family member is shown its worth already: what the total would tell them beyond it
    is the owner's to know before he switches it on (M7.41)."""
    seen = None if member is None else seen_by(tx, member, now)
    home = Household(views, tx, held_at_close(tx), now, mutual_funds.newest(tx)[1])
    closes, _, lines = _lines(home)
    day = next((day for day, paise in reversed(lines[None]) if paise is not None), None)
    if day is None:
        return {"day": None, "net_paise": None, "parts": []}
    parts: dict[tuple[str, int | None], dict[str, Any]] = {}
    for close in closes:
        part = parts.setdefault((close.key, close.tab_id), {
            "key": close.key, "tab_id": close.tab_id, "name": close.name, "net_paise": 0,
            "loans_paise": 0, **({} if seen is None else {"seen": seen(close.key, close.tab_id)}),
        })  # fmt: skip
        owed = sum(networth.balance_on(loan, day) for loan in close.loans)
        part["net_paise"] += close.days[day] - owed
        part["loans_paise"] += owed
    found = list(parts.values())
    return {"day": day, "net_paise": sum(part["net_paise"] for part in found), "parts": found}
