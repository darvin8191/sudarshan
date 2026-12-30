"""The mutual funds held at Upstox (D27): which fund each one is, and what is kept of them.

The reader's part ``mutual_funds`` gives units, buying price and the latest NAV with its own day
(``upstox.parse_mutual_fund``). This module names each fund, joins it to the fund of an own tab,
and shapes it for net worth, the Risk page and the closing record. It asks Upstox nothing.

* **Which fund it is** is its ISIN. An own fund carries AMFI's scheme code, so the ISINs AMFI lists
  for that scheme are the join; its class (equity, debt ...) is the owner's own, else AMFI's
  category. A fund whose ISIN either side does not know is joined by its whole name alone, letter
  for letter but for case and spaces: never by a name that is only like it.
* **Two folios of one fund** are one fund here: units and cost added, at the newer of their NAVs.
* **Never twice.** A share in an own tab is added to the one at Upstox, because nobody can enter the
  Upstox account's own units in a tab. A fund can be: until D27 SUDARSHAN did not read these, so an
  owner who wanted them counted typed them in. So a fund held at Upstox and in an own tab of the
  same member is **counted once**, on the side that holds more units (``upstox_risk.once``), unless
  the owner says of that tab that its units are in other folios (the setting
  ``upstox_other_fund_tabs``); then both are added.
* **What is not known is not 0.** Without a NAV a fund counts at its cost, as in an own tab, and is
  said to; with neither it is left out and named.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from . import serialize, upstox_risk
from .core import freshness, valuation, words
from .core.allocation import mf_class
from .core.money import value_paise
from .store import Tx

KEY = "mf"
NAME = "Mutual funds at Upstox"
#: The own tabs whose fund units are in other folios than Upstox's: both are added there.
OTHER = "upstox_other_fund_tabs"
#: The made-up id of a fund that is no asset of the owner's: below zero, apart from the shares'.
MADE_UP = 1_000_000
FUND_CLASSES = ("mf_equity", "mf_debt", "mf_hybrid", "mf_other")
_SPACES = re.compile(r"[\s\-_.,()&]+")


class Fund(NamedTuple):
    """One fund, its folios added."""

    #: Its ISIN, else its name as ``_same`` reads it.
    key: str
    name: str
    isin: str | None
    qty_u: int
    #: None: Upstox gave no buying price for some of the units.
    cost_paise: int | None
    nav_u: int | None
    nav_day: int | None
    #: The owner's own asset for it, and its class: his, else AMFI's, else "MF other".
    asset: dict[str, Any] | None
    asset_class: str
    asset_id: int
    prev_nav_u: int | None
    source: str

    @property
    def known(self) -> bool:
        """Whether what it is worth can be said at all."""
        return self.nav_u is not None or self.cost_paise is not None


def _same(name: Any) -> str:
    return _SPACES.sub(" ", str(name or "").casefold()).strip()


def _cut(name: str) -> bool:
    """A name the Add sheet shortened to its limit says nothing exact any more."""
    return name.endswith("...")


def _merged(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The rows of the part, or of a closing record, one a fund, in Upstox's order."""
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row["qty_u"] <= 0:
            continue
        key = row["isin"] or _same(row["name"])
        cost = value_paise(row["qty_u"], row["avg_price_u"]) if row["avg_price_u"] else None
        one = found.get(key)
        if one is None:
            found[key] = {"key": key, "name": row["name"], "isin": row["isin"], "cost": cost,
                          "qty_u": row["qty_u"], "nav_u": row["last_price_u"],
                          "nav_day": row["nav_day"]}  # fmt: skip
            continue
        one["qty_u"] += row["qty_u"]
        one["cost"] = None if cost is None or one["cost"] is None else one["cost"] + cost
        if row["last_price_u"] and (row["nav_day"] or 0) >= (one["nav_day"] or 0):
            one["nav_u"], one["nav_day"] = row["last_price_u"], row["nav_day"]
    return list(found.values())


def _own(tx: Tx, isins: Iterable[str]) -> tuple[dict[str, dict], dict[str, dict], dict[str, dict]]:
    """The owner's funds by ISIN, those with no ISIN known by name, and AMFI's scheme of each
    ISIN asked for."""
    by_isin: dict[str, dict] = {}
    by_name: dict[str, dict] = {}
    for asset in tx.rows("asset", "id"):
        fund = asset["kind"] == "mf"
        if not fund and not (asset["kind"] == "manual" and asset["asset_class"] in FUND_CLASSES):
            continue
        scheme = tx.mf_get(asset["amfi_code"]) if asset["amfi_code"] else None
        its = {asset["isin"], *((scheme["isin_growth"], scheme["isin_reinvest"]) if scheme else ())}
        for isin in its - {None}:
            by_isin.setdefault(isin, asset)
        if not _cut(asset["name"]):
            named = by_name.setdefault(_same(asset["name"]), {"asset": asset, "isins": set()})
            named["isins"] |= its - {None}
    return by_isin, by_name, tx.mf_by_isin(sorted(isins))


def read(tx: Tx, rows: Iterable[Mapping[str, Any]], today: int, *, newest: bool = False) -> list[Fund]:  # fmt: skip
    """The funds of the reader's part or of a closing record, each joined to what is known of it.
    The NAV is Upstox's own; AMFI's list stands in where Upstox gave none and, with ``newest``
    (a closing record's figures), where it has a newer one."""
    merged = _merged(rows)
    if not merged:
        return []
    by_isin, by_name, schemes = _own(tx, {one["isin"] for one in merged if one["isin"]})
    found = []
    for at, one in enumerate(merged, start=1):
        isin, named = one["isin"], by_name.get(_same(one["name"]))
        asset = by_isin.get(isin) if isin else None
        if asset is None and named and not (isin and named["isins"]):
            asset = named["asset"]
        scheme = schemes.get(isin) if isin else None
        nav, day, source = one["nav_u"], one["nav_day"], "quote"
        listed = scheme is not None and scheme["nav_u"] and scheme["nav_date"]
        if listed and (nav is None or (newest and scheme["nav_date"] > (day or 0))):
            nav, day, source = scheme["nav_u"], scheme["nav_date"], "amfi"
        prev = None
        if listed and day is not None:
            prev = scheme["nav_u"] if scheme["nav_date"] < day else scheme["prev_nav_u"]
        found.append(Fund(
            one["key"], one["name"], isin, one["qty_u"], one["cost"], nav, day, asset,
            asset["asset_class"] if asset else mf_class(scheme["category"]) if scheme else "mf_other",
            asset["id"] if asset else -(MADE_UP + at), prev, source,
        ))  # fmt: skip
    return found


def holding_row(fund: Fund, account_id: int, today: int, session: int, at: int | None,
                holidays: Iterable[int] = ()) -> dict[str, Any]:  # fmt: skip
    """``HoldingRow`` (types.ts) of one fund, as an own tab gives a fund: its value at the NAV with
    the NAV's day, and Today only once that NAV is dated today."""
    price = {"price_u": fund.nav_u, "prev_close_u": fund.prev_nav_u, "day": fund.nav_day,
             "at": at, "source": fund.source, "basis": "nav" if fund.nav_u else None,
             "late": False}  # fmt: skip
    fresh = freshness.of_price(price, today=today, last_session_day=session, holidays=holidays)
    ref = {"id": fund.asset_id, "kind": "mf", "name": fund.name, "isin": fund.isin, "tags": [],
           "asset_class": fund.asset_class, "sector": (fund.asset or {}).get("sector") or None,
           "mcap": (fund.asset or {}).get("mcap")}  # fmt: skip
    return {
        "asset": serialize.asset_ref(ref),
        "price": price,
        "fresh": fresh.as_dict(),
        "today_mode": valuation.today_mode("mf", price["basis"], fund.nav_day, today),
        "cas": False,
        "auction_from": None,
        "auction_until": None,
        "auction_close": None,
        "lines": [
            valuation.Line(account_id, fund.qty_u, fund.qty_u, fund.cost_paise or 0, 0, 0).as_dict()
        ],
    }


# ---- never twice ---------------------------------------------------------------------------------
def others(tx: Tx) -> frozenset[int]:
    """The own tabs whose funds the owner said are in other folios."""
    row = tx.setting_get(OTHER)
    return frozenset(row["value"] if row else ())


def once(tx: Tx, funds: Sequence[Fund], member_id: int, lives: Mapping[int, Any],
         other: Collection[int]) -> upstox_risk.Once:  # fmt: skip
    """Which side counts for each fund held at Upstox and in an own tab: the shares' own rule
    (``upstox_risk.once``), for every tab but those of ``other``. ``isins`` of the answer are the
    funds' keys (``Fund.key``)."""
    theirs = {fund.key: fund.asset_id for fund in funds if fund.asset is not None}
    rows = [{"asset": {"id": f.asset_id}, "lines": [{"qty_u": f.qty_u}]} for f in funds
            if f.asset is not None]  # fmt: skip
    book = upstox_risk.Book(0, member_id, None, rows, 0, {})
    return upstox_risk.once(tx, book, lives, (), set(lives) - set(other), theirs=theirs)


def unsure(funds: Sequence[Fund], lives: Mapping[int, Any]) -> list[str]:
    """The funds in own tabs that were typed by hand, with no scheme behind them, while Upstox
    holds funds too: whether one of them is a fund at Upstox cannot be told from its name."""
    joined = {fund.asset_id for fund in funds if fund.asset is not None}
    if all(fund.asset is not None for fund in funds):
        return []
    named = {}
    for live in lives.values():
        for asset_id in live.rows_by:
            asset = live.assets[asset_id]
            if (asset["kind"] == "manual" and asset["asset_class"] in FUND_CLASSES
                    and asset_id not in joined):  # fmt: skip
                named[asset_id] = asset["name"]
    return sorted(named.values())


def shared(once_: upstox_risk.Once, tabs: Iterable[Mapping[str, Any]],
           other: Collection[int]) -> list[dict[str, Any]]:  # fmt: skip
    """``RiskShared`` (types.ts) of each own tab that holds a fund the account holds too."""
    return [
        {
            "tab_id": tab["id"],
            "kind": KEY,
            "names": once_.shared[tab["id"]],
            "once": tab["id"] not in other,
            "words": words.fund_both(once_.shared[tab["id"]], tab["name"], tab["id"] not in other),
        }
        for tab in tabs
        if tab["id"] in once_.shared
    ]


# ---- the closing record ----------------------------------------------------------------------------
KEPT = ("isin", "name", "qty_u", "avg_price_u", "last_price_u", "nav_day")


def kept_text(rows: Iterable[Mapping[str, Any]]) -> str:
    """What a closing record keeps of the part: no folio (an account number)."""
    return json.dumps([{name: row[name] for name in KEPT} for row in rows], sort_keys=True)


def of_record(row: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """The funds of a closing record (``upstox_eod``); None when they were not read that day, or
    the record is from before they were kept."""
    text = row.get("mutual_funds")
    if not text:
        return None
    found = json.loads(text) if isinstance(text, str) else text
    return found if isinstance(found, list) else None


def newest(tx: Tx) -> tuple[Mapping[str, Any] | None, list[dict[str, Any]]]:
    """The newest closing record that has the funds, and its rows."""
    for row in reversed(tx.rows("upstox_eod", "day")):
        if (rows := of_record(row)) is not None:
            return row, rows
    return None, []


def close_days(records: Iterable[Mapping[str, Any]], left: Collection[str]) -> dict[int, int | None] | None:  # fmt: skip
    """What the funds were worth at each closing record, less those counted in an own tab
    (``left``); None when no record has ever held one, so that nothing of them is on the line.

    A day they were not read is not known. The days before the first record that has them were
    never read: nothing, when that first record held none, and otherwise not known."""
    rows = {row["day"]: of_record(row) for row in records}
    known = [day for day in sorted(rows) if rows[day] is not None]
    if not any(rows[day] for day in known):
        return None
    before = 0 if not rows[known[0]] else None
    return {day: before if day < known[0] else _worth(held, left) for day, held in rows.items()}


def _worth(rows: list[dict[str, Any]] | None, left: Collection[str]) -> int | None:
    if rows is None:
        return None
    total = 0
    for one in _merged(rows):
        if one["key"] in left:
            continue
        if one["nav_u"] is None and one["cost"] is None:
            return None
        total += one["cost"] if one["nav_u"] is None else value_paise(one["qty_u"], one["nav_u"])
    return total
