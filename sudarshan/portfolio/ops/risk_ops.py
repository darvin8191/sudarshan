"""Risk and X-ray, and the owner's settings for it (phase P7, lane R: M7.32).

``risk`` answers ``RiskReport`` (types.ts) for one custom tab, for the Upstox tab, or for every
custom tab and the Upstox account together when no tab is named; ``settings_get`` and
``settings_set`` read and write the five settings the figures use (``kinds.SETTING_KEYS``). All
three wait for ``SUDARSHAN_PORTFOLIO_INSIGHTS`` (``ops.switched``) and are the owner's alone: none
is a family op.

This module translates and never decides: the rows of the store become the arguments of
``core/risk.py``, and what it answers is what is sent. The series figures rest on closing values
(the same daily series the Performance view draws, and the Upstox account's closing records); the
concentration bars, the overlap and the emergency fund on what each holding is worth now. A share
in an own tab and at Upstox is added, the tab being another account, unless the owner said that
tab lists his Upstox shares too (the setting ``upstox_same_tabs``; ``upstox_risk.once``). The mutual
funds held at Upstox (D27) are in the bars and the overlap, from the same closing record, each counted
once with an own tab's (``mutual_funds.once``); they are in none of the series figures.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Iterable, Mapping
from fractions import Fraction
from typing import Any

from .. import mutual_funds, upstox_risk
from ..core import history, performance, risk, valuation, words
from ..core.days import day_of_instant
from ..core.filters import Filters
from ..core.kinds import HOLDING_KINDS, MAX_PAISE, SETTING_KEYS
from ..core.money import format_pct
from ..resolver import ResolverUnavailable
from ..store import Invalid, NotFound, Tx, VersionConflict
from . import op
from .common import answer, need, parts, scope_now, warmed, whole, work

log = logging.getLogger(__name__)

#: What a setting may be, in the owner's words when it is not.
RATE_MAX_BP = 5000
MONTHS_MAX = 120
MAX_TABS = 50
#: The settings that are lists of the owner's own tabs, by id.
TAB_LISTS = ("upstox_same_tabs", "upstox_other_fund_tabs")
MAX_ID = 2**53
SAYS = {
    "unknown": "That is not a setting of this page. Reload the page.",
    "risk_free_bp": "The risk-free rate must be between 0% and 50% a year.",
    "max_holding_pct": "The limit for one holding must be above 0% and at most 100%.",
    "max_sector_pct": "The limit for one sector must be above 0% and at most 100%.",
    "monthly_expenses_paise": "Monthly expenses must be an amount above zero, or left empty.",
    "months_target": "The emergency fund target must be between 1 and 120 months.",
    "upstox_same_tabs": "That choice could not be kept. Reload the page and choose again.",
    "upstox_other_fund_tabs": "That choice could not be kept. Reload the page and choose again.",
    "empty": "Nothing was changed. Change a setting, then save.",
}


def _int(value: Any, low: int, high: int) -> bool:
    return value.__class__ is int and low <= value <= high


def _limit(value: Any) -> str | None:
    """A limit as the text of four decimals it is kept as, from a number or a text; None when it
    is not above 0 and at most 100, or has more than four decimals."""
    if value.__class__ is int:
        value = str(value)
    if value.__class__ is not str:
        return None
    try:
        scaled = Fraction(value.strip()) * 10_000
    except (ValueError, ZeroDivisionError):
        return None
    if scaled.denominator != 1 or not 0 < scaled <= 1_000_000:
        return None
    return format_pct(int(scaled))


def checked(values: Any) -> dict[str, Any]:
    """The settings a request carries, each as it is kept; the owner's sentence for the first
    that cannot be."""
    if not isinstance(values, Mapping) or not values:
        raise Invalid(SAYS["empty"])
    found: dict[str, Any] = {}
    for name, value in values.items():
        if name not in SETTING_KEYS:
            raise Invalid(SAYS["unknown"])
        if name == "risk_free_bp":
            ok = _int(value, 0, RATE_MAX_BP)
        elif name == "months_target":
            ok = _int(value, 1, MONTHS_MAX)
        elif name == "monthly_expenses_paise":
            ok = value is None or _int(value, 1, MAX_PAISE)
        elif name in TAB_LISTS:
            ok = (
                value.__class__ is list
                and len(value) <= MAX_TABS
                and all(_int(one, 1, MAX_ID) for one in value)
                and len(set(value)) == len(value)
            )
            value = sorted(value) if ok else value
        else:
            value = _limit(value)
            ok = value is not None
        if not ok:
            raise Invalid(SAYS[name])
        found[name] = value
    return found


def settings_of(tx: Tx) -> dict[str, Any]:
    """``OwnerSettings`` (types.ts): each setting or its default, and one version for them all
    (the sum of the rows' own, so that any change to any of them moves it on)."""
    out: dict[str, Any] = {**risk.DEFAULTS, **{name: [] for name in TAB_LISTS}}
    version = 0
    for name in SETTING_KEYS:
        row = tx.setting_get(name)
        if row is not None:
            out[name] = row["value"]
            version += row["version"]
    return {**out, "version": version}


def settings_put(tx: Tx, values: Mapping[str, Any], version: int, now: int) -> dict[str, Any]:
    """Write the settings named, only from the version the five were read at."""
    if settings_of(tx)["version"] != version:
        raise VersionConflict("version_conflict_item")
    for name, value in values.items():
        row = tx.setting_get(name)
        tx.setting_put(name, value, 0 if row is None else row["version"], now)
    return settings_of(tx)


@op("settings_get")
async def settings_get(ctx, message):
    store, scope = need(ctx), scope_now()
    return await answer(lambda: store.read(scope, settings_of))


@op("settings_set")
async def settings_set(ctx, message):
    store, scope, now = need(ctx), scope_now(), ctx.clock()
    version = whole(message, "version")

    def run():
        values = checked(message.get("values"))
        return store.write(scope, lambda tx: settings_put(tx, values, version, now))

    return await answer(run)


# ---- the report ------------------------------------------------------------------------------


def _custom(tx: Tx) -> list[dict[str, Any]]:
    """The owner's own tabs that are in use: not the Upstox tab, not an archived one."""
    return [
        tab
        for tab in tx.rows("tab", "position,id")
        if not (tab["system"] or tab["kind"] == "upstox" or tab["archived"])
    ]


def _rows(live, left: Collection[upstox_risk.Pair] = ()) -> list[dict[str, Any]]:
    """What a tab holds, as its own view gives it (``HoldingRow``), less the lines left out: what
    the figures below and the phone's bars are worked out from."""
    rows = [row for row in live.rows if row["asset"]["kind"] in HOLDING_KINDS]
    return upstox_risk.without(rows, left)


def _value(row: Mapping[str, Any]) -> int:
    return valuation.row_figures(valuation.Row.of(row)).value_paise


def _holdings(rows: Iterable[Mapping[str, Any]]) -> list[risk.Holding]:
    """One line per asset: its value at the price, or its cost without one (as the holdings list
    and the allocation bars count it). The asset is the instrument: the same asset in another tab
    is the same holding."""
    return [
        risk.Holding(
            str(row["asset"]["id"]), row["asset"]["name"], _value(row), row["asset"]["sector"]
        )
        for row in rows
    ]


def _liquid(rows: Iterable[Mapping[str, Any]], whole_tab: bool = False) -> int:
    """Cash-like value: all of a tab of the kind FD and cash (``whole_tab``), and elsewhere the
    assets the owner gave the class cash."""
    return sum(
        max(0, _value(row)) for row in rows if whole_tab or row["asset"]["asset_class"] == "cash"
    )


def _daily(
    views, tx: Tx, tab: Mapping[str, Any], live, today: int, left: Collection[upstox_risk.Pair] = ()
) -> history.Daily:
    """The tab's daily series, from the cache the Performance view fills (same key); with lines
    left out, one of its own."""
    key = (tab["id"], tab["version"], today, views.prices.stamp(tx))
    key = (*key, frozenset(left)) if left else key
    days = views.cache.get(key)
    if days is None:
        ledger = upstox_risk.ledger_without(live.ledger, left)
        used = [live.assets[a] for a in sorted({a for (_, a) in ledger.positions if a is not None})]
        used = [a for a in used if a["kind"] in HOLDING_KINDS]
        quotes = {aid: history.Quotes.of(q) for aid, q in views.prices.closes(tx, used).items()}
        days = history.daily(ledger, quotes, today)
        views.cache.put(key, days)
    return days


def _records(views, tx: Tx, book: upstox_risk.Book, today: int) -> upstox_risk.History:
    """The Upstox account's closing records and trades, kept while neither changes: they are
    read whole, and there is one more set of them each trading day."""
    key = ("upstox", today, *tx.upstox_stamp())
    found = views.cache.get(key)
    if found is None:
        found = upstox_risk.history(tx, today)
        views.cache.put(key, found)
    return found


def report(
    views, tx: Tx, tab_id: int | None, now: int, listings: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """``RiskReport`` (types.ts) of the tab ``tab_id``, or of every custom tab and the Upstox
    account as one. ``listings`` names the Upstox holdings (the master contract's rows)."""
    today = day_of_instant(now)
    tabs = _custom(tx)
    book = upstox_risk.read(tx, views.prices, listings or {}, today, now)
    if tab_id is not None and tab_id not in {book.tab_id, *(tab["id"] for tab in tabs)}:
        raise NotFound()
    settings = settings_of(tx)
    lives = {tab["id"]: views._live(tx, tab, Filters(), today, now) for tab in tabs}
    records = _records(views, tx, book, today)
    # An own tab is another account, and its shares are added to the account's. Only in a tab
    # the owner said lists his Upstox shares too is a share counted once (rv-money 3).
    same = set(settings["upstox_same_tabs"]) & set(lives)
    once = upstox_risk.once(tx, book, lives, records.isins(), same)
    record, kept = mutual_funds.newest(tx)
    funds = mutual_funds.read(tx, kept, today, newest=True)
    other = frozenset(settings["upstox_other_fund_tabs"])
    funds_once = mutual_funds.once(tx, funds, book.member_id, lives, other)
    units = _fund_rows(views, tx, funds, record, today, now)
    left = once if tab_id is None else upstox_risk.Once({}, frozenset(), {})
    # A fund counted at Upstox leaves its tab's bars only: the series have no fund of Upstox's, so
    # the tab's own units stay in the fall and the swings.
    fund_left = funds_once if tab_id is None else upstox_risk.Once({}, frozenset(), {})
    asked = [tab for tab in tabs if tab_id is None or tab["id"] == tab_id]
    with_upstox = tab_id is None or tab_id == book.tab_id

    series = [
        _daily(views, tx, tab, lives[tab["id"]], today, left.tabs.get(tab["id"], ())).points
        for tab in asked
    ]
    rows = [
        row
        for tab in asked
        for row in _rows(
            lives[tab["id"]],
            {*left.tabs.get(tab["id"], ()), *fund_left.tabs.get(tab["id"], ())},
        )
    ]
    theirs = None
    if with_upstox:
        theirs = upstox_risk.series(tx, records, left.isins)
        series.append(theirs.points)
        rows += [row for row in book.rows if row["asset"]["isin"] not in left.isins]
        rows += [row for key, row in units if key not in fund_left.isins]
    points, opening = risk.together(series)
    periods = performance.periods(points, opening)
    figures = risk.series_figures(
        periods,
        performance.twr(points, opening).annualised_pct,
        settings["risk_free_bp"],
        views.prices.holidays(),
    )
    mine = _holdings(rows)
    figures["concentration"] = risk.concentration(
        mine, settings["max_holding_pct"], settings["max_sector_pct"]
    )
    others = [(tab["id"], _rows(lives[tab["id"]])) for tab in tabs]
    at_upstox = [*book.rows, *(row for _, row in units)]
    others += [(book.tab_id, at_upstox)] if book.as_of_day is not None or units else []
    figures["overlap"] = (
        []
        if tab_id is None
        else [risk.overlap(one, mine, _holdings(held)) for one, held in others if one != tab_id]
    )
    liquid = sum(
        _liquid(_rows(lives[tab["id"]], once.tabs.get(tab["id"], ())), tab["kind"] == "cash")
        for tab in tabs
    ) + _liquid(row for row in book.rows if row["asset"]["isin"] not in once.isins)
    figures["emergency"] = risk.emergency(
        liquid, settings["monthly_expenses_paise"], settings["months_target"]
    )
    last = periods[-1].day if periods else None
    typed = {
        aid
        for tab in asked
        for aid in lives[tab["id"]].rows_by
        if lives[tab["id"]].assets[aid]["kind"] == "manual"
    }
    return {
        "tab_id": tab_id,
        "as_of_day": last or today,
        "basis": words.risk_basis(last) if last else words.SERIES_WAITING,
        # What softens the figures, said beside them (review M4, L1).
        "words": [words.risk_typed(len(typed))] if typed else [],
        # The Upstox account's part, and what it rests on; none in one own tab's report.
        "upstox": (
            _upstox(
                book,
                theirs,
                []
                if tab_id is not None
                else _shared(tabs, once, same) + mutual_funds.shared(funds_once, tabs, other),
                settings,
                [row for _, row in units],
            )
            if with_upstox
            else None
        ),
        "risk": figures,
        # The inputs of ``concentration`` above, read in the same transaction: the phone prices
        # the rows from ticks newer than ``read_at`` and applies the same rule (risk.json).
        "live": {
            "read_at": now,
            "max_holding_pct": settings["max_holding_pct"],
            "max_sector_pct": settings["max_sector_pct"],
            "rows": rows,
        },
    }


def _shared(tabs: Iterable[Mapping[str, Any]], once: upstox_risk.Once,
            same: Collection[int]) -> list[dict[str, Any]]:  # fmt: skip
    """``RiskShared`` (types.ts) of each own tab that holds a share the account holds too, in
    the tabs' order: which shares, whether the owner said they are the same, and the sentence."""
    return [
        {
            "tab_id": tab["id"],
            "names": once.shared[tab["id"]],
            "once": tab["id"] in same,
            "words": words.risk_both(once.shared[tab["id"]], tab["name"], tab["id"] in same),
        }
        for tab in tabs
        if tab["id"] in once.shared
    ]


def _fund_rows(views, tx: Tx, funds: list[mutual_funds.Fund], record: Mapping[str, Any] | None,
               today: int, now: int) -> list[tuple[str, dict[str, Any]]]:  # fmt: skip
    """``(key, HoldingRow)`` of each mutual fund the newest record has at Upstox, at the newest NAV
    known; one with neither a NAV nor a cost is left out, as a share without a price is."""
    if record is None or not funds:
        return []
    account = next(a for a in tx.rows("account", "id") if a["kind"] == "upstox")
    session, shut = views.prices.last_session_day(today, now), views.prices.holidays()
    return [
        (fund.key, mutual_funds.holding_row(fund, account["id"], today, session,
                                            record["read_at"], shut))
        for fund in funds if fund.known
    ]  # fmt: skip


def _upstox(book: upstox_risk.Book, theirs: upstox_risk.Series, shared: list[dict[str, Any]],
            settings: Mapping[str, Any], funds: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    """``RiskUpstox`` (types.ts): from which day the account counts and what is said of it."""
    choice = {"shared": shared, "same_tabs": settings["upstox_same_tabs"],
              "other_fund_tabs": settings["upstox_other_fund_tabs"],
              "settings_version": settings["version"]}  # fmt: skip
    days = [row["price"]["day"] for row in funds if row["price"]["day"] is not None]
    held = [words.risk_upstox_funds(min(days) if days else None)] if funds else []
    if book.as_of_day is None:
        return {"from_day": None, "as_of_day": None, "words": [words.RISK_UPSTOX_NONE, *held],
                **choice}  # fmt: skip
    said = [words.risk_upstox(book.as_of_day)]
    if theirs.from_day is not None:
        said.append(words.risk_upstox_from(theirs.from_day))
    elif theirs.why is not None:
        said.append(theirs.why)
    if book.unpriced:
        said.append(words.risk_upstox_unpriced(book.unpriced))
    return {"from_day": theirs.from_day, "as_of_day": book.as_of_day, "words": [*said, *held],
            **choice}  # fmt: skip


async def _listings(ctx, keys: list[str]) -> Mapping[str, Any]:
    """The master contract's row of each Upstox holding, for its name and the ticks the phone
    follows; none when the contract cannot be read (the shares are then named as Upstox does)."""
    resolver = ctx.ensure_resolver() if keys else None
    if resolver is None:
        return {}
    try:
        return await asyncio.get_running_loop().run_in_executor(None, resolver.by_keys, keys)
    except ResolverUnavailable:
        log.warning("The master contract could not be read, so Upstox shares carry no symbol.")
        return {}


@op("risk")
async def risk_report(ctx, message):
    _, views = parts(ctx)
    scope = scope_now()
    tab_id = None if message.get("tab") is None else whole(message, "tab")
    keys = await work(lambda: views.store.read(scope, upstox_risk.last_keys))
    _, listings = await asyncio.gather(warmed(ctx, keys), _listings(ctx, keys))
    now = ctx.clock()
    return await answer(
        lambda: views.store.read(scope, lambda tx: report(views, tx, tab_id, now, listings))
    )
