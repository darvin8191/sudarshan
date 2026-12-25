"""The ETFs the owner counts as shares for tax (M7.27, v0.26.0): "Equity ETF (taxed like shares)".

Nothing in an ISIN tells an equity ETF from a gold, liquid, bond or overseas one, so the working
paper computes none until the owner says so, with one tag for each ETF (``tax_etf``, by ISIN). What
a fund holds is a fact of the fund, so the tag counts for every account and every taxpayer, as a
31 Jan 2018 price does. The rule itself is the tax core's (``classify.is_tagged_etf``).

* **What is offered.** Every ETF unit (a fund's ISIN, INF) the records know: in the owner's tabs, in
  Upstox's trade history, among the Upstox holdings. One whose name or symbol says gold, silver,
  liquid, bond or overseas (``classify.etf_kind``), or whose class the owner set to one of those, is
  listed with the reason and never offered; a tag asked for it is refused, and so is one for an
  ISIN that no record and no list of shares names.
* **What is counted.** ``counted`` is the one answer the paper, the lots and the lot check read: the
  tagged ETFs, under each ISIN their holding has had, less any whose class or name in the owner's
  own list has become one of the five kinds since.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sudarshan.tax import words as tax_words
from sudarshan.tax.classify import EQUITY_ETF, etf_kind, is_etf_unit

from .store import Tx

TABLE = "tax_etf"
#: The owner's own classes that say an ETF is not an equity one (kinds.ASSET_CLASSES).
KIND_OF_CLASS = {"gold": "gold", "cash": "liquid", "bonds": "bond", "mf_debt": "bond"}
WORDS = {
    "not_etf": "This is not an ETF: an ETF's ISIN starts INF. A company's share is counted "
    "without a tag.",
    "unknown": "No ETF with this ISIN is in your entries, your Upstox trades or today's list of "
    "shares. Check the ISIN.",
}


def kind_of(names: Iterable[Any], asset_class: str | None = None) -> str | None:
    """Which of the five kinds an ETF is by the owner's class or by its names; None: neither
    says, so the owner may be asked."""
    return KIND_OF_CLASS.get(asset_class or "") or etf_kind(names)


def _isins(tx: Tx, assets: Iterable[Mapping[str, Any]], aliases=None) -> dict[int, set[str]]:
    """The ISINs each asset has had, by its id."""
    if aliases is None:
        aliases = {}
        for row in tx.rows("asset_alias", "id", kind="isin"):
            aliases.setdefault(row["asset_id"], []).append(row["value"])
    return {a["id"]: {i for i in (a.get("isin"), *aliases.get(a["id"], ())) if i} for a in assets}


def counted(tx: Tx, assets: Mapping[int, Mapping[str, Any]] | None = None,
            aliases: Mapping[int, list[str]] | None = None) -> frozenset[str]:  # fmt: skip
    """The ISINs the paper computes as equity ETFs. ``assets`` and ``aliases`` are the owner's
    assets and their ISIN aliases by asset id, when the caller has read them."""
    tags = {row["isin"] for row in tx.rows(TABLE)}
    if not tags:
        return frozenset()
    rows = list((assets or {}).values()) or tx.rows("asset")
    found, isins = set(tags), _isins(tx, rows, aliases)
    for asset in rows:
        mine = {isin for isin in isins[asset["id"]] if is_etf_unit(isin)}
        if mine & tags:
            named = (asset["name"], asset.get("symbol"))
            if kind_of(named, asset["asset_class"]) is None:
                found |= mine
            else:
                found -= mine
    return frozenset(found)


def known(tx: Tx, held_now: Iterable[Mapping[str, Any]] = ()) -> dict[str, dict[str, Any]]:
    """Each ETF unit the records know, by ISIN: ``name`` and ``symbol`` to show, every name it
    goes by (``names``) and the class the owner gave it, if he did. The owner's own list wins
    over the Upstox holdings (``held_now``, what the reader last read) and those over the trades."""
    out: dict[str, dict[str, Any]] = {}

    def add(isin: Any, name: Any, symbol: Any, asset_class: str | None = None) -> None:
        if is_etf_unit(isin):
            row = out.setdefault(isin, {"name": None, "symbol": None, "names": set(),
                                        "asset_class": None})  # fmt: skip
            row["name"], row["symbol"] = name or row["name"], symbol or row["symbol"]
            row["names"] |= {str(each) for each in (name, symbol) if each}
            row["asset_class"] = asset_class or row["asset_class"]

    for kind in ("pnl", "trades"):
        for record in tx.report_list(kind):
            if record["segment"] != "EQ":  # a fund bought from the fund itself is no ETF
                continue
            for row in (record.get("payload") or {}).get("rows") or []:
                add(row.get("isin"), row.get("scrip_name"), row.get("symbol"))
    for row in held_now:
        add(row.get("isin"), row.get("name"), row.get("symbol"))
    assets = tx.rows("asset", kind="listed")
    isins = _isins(tx, assets)
    for asset in assets:
        for isin in isins[asset["id"]]:
            add(isin, asset["name"], asset.get("symbol"), asset["asset_class"])
    return out


def shown(isin: str, row: Mapping[str, Any], tag: Mapping[str, Any] | None) -> dict[str, Any]:
    """types.ts ``TaxEtf``: one ETF with its tag (``id`` and ``version``; both null without one)
    and, where the tag is not offered, which kind it is and why in words."""
    kind = kind_of(row["names"], row.get("asset_class"))
    return {
        "isin": isin,
        "name": row.get("name"),
        "symbol": row.get("symbol"),
        "not_equity": kind,
        "words": tax_words.etf_not_equity(kind) if kind else None,
        "id": tag["id"] if tag else None,
        "version": tag["version"] if tag else None,
    }


def listing(tx: Tx, held_now: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Every ETF the records know and every tag: the tagged ones first, then those that may be
    tagged, then those that are not offered the tag, each part by name."""
    tags = {row["isin"]: row for row in tx.rows(TABLE)}
    rows = known(tx, held_now)
    none = {"name": None, "symbol": None, "names": (), "asset_class": None}
    found = [shown(isin, rows.get(isin, none), tags.get(isin)) for isin in {*rows, *tags}]
    return sorted(
        found,
        key=lambda e: (e["id"] is None, e["not_equity"] is not None,
                       e["symbol"] or e["name"] or e["isin"], e["isin"]),
    )  # fmt: skip


def states(tx: Tx, names: Mapping[str, str]) -> dict[str, str | None]:
    """The kind of each ETF in ``names`` (its ISIN and the one name the paper knows it by) with
    what the owner's own list adds; for the sales the paper lists and does not compute."""
    assets = tx.rows("asset", kind="listed")
    isins = _isins(tx, assets)
    mine = {isin: a for a in assets for isin in isins[a["id"]]}
    out: dict[str, str | None] = {}
    for isin in {i for i in (*names, *mine) if is_etf_unit(i)}:
        asset = mine.get(isin) or {}
        said = (names.get(isin), asset.get("name"), asset.get("symbol"))
        out[isin] = kind_of(said, asset.get("asset_class"))
    return out


def refusal(tx: Tx, isin: str, listed: Iterable[str] = ()) -> str | None:
    """Why ``isin`` cannot be tagged, in a sentence; None when it can. ``listed`` are the names
    today's list of shares (and the Upstox holdings last read) gives it."""
    if not is_etf_unit(isin):
        return WORDS["not_etf"]
    row = known(tx).get(isin) or {"names": set(), "asset_class": None}
    names = {*row["names"], *(name for name in listed if name)}
    if not names:
        return WORDS["unknown"]
    kind = kind_of(names, row["asset_class"])
    return tax_words.etf_not_equity(kind) if kind else None


__all__ = ["EQUITY_ETF", "counted", "kind_of", "known", "listing", "refusal", "shown", "states"]
