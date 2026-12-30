"""The portfolio, for the assistant (M17.3, A2): every tab, one tab, its returns, its risk.

Values are the portfolio service's own, at the prices it had at the time each answer names, with
its own sums (``sudarshan/portfolio/core``). Tabs are never added together: one holding can be in
two of them. A family member's or an account's name is never read out: a tab's bars by account
and by member are left where they are, and the net under every answer takes a member's name out
of a tab's own name. While a book of members' names is on but has not answered, that net does not
know whom to take out: a tab the owner named himself is then said only as "a portfolio tab"
(``_called``), and the answer says why.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from sudarshan.portfolio.core.kinds import TAB_KIND_LABELS, UPSTOX_PAGE_PARTS
from sudarshan.portfolio.core.money import pct, value_paise
from sudarshan.portfolio.core.valuation import Row, row_figures

from . import fmt, ring
from .answer import NotNow, reading
from .tools import names_whole, now_ms, pick, tool

SHOWN = 25
NOT_ADDED = "The tabs are not added together: one holding can be in two of them."
ANY_TAB = "a portfolio tab"
NAMES_LEFT_OUT = (
    "The names of the tabs the owner keeps himself are left out just now: SUDARSHAN could not "
    "read the family members' names, so it could not take them out. Try again in a minute."
)


def _called(tab: Mapping[str, Any]) -> str:
    """A tab's name as an answer says it. The Upstox tab's name is SUDARSHAN's own. A tab the
    owner named may carry a member's name: it is said only while every member's name is known,
    so the net under the answer can take it out."""
    return tab["name"] if tab.get("system") or names_whole() else ANY_TAB


def _names_note(*tabs: Mapping[str, Any]) -> str | None:
    return NAMES_LEFT_OUT if any(_called(tab) != tab["name"] for tab in tabs) else None


def _with_pct(paise: object, share: object) -> str | None:
    """``+₹1,820.00 (+1.20%)``."""
    text, part = fmt.rupees(paise, signed=True), fmt.percent(share, signed=True)
    return f"{text} ({part})" if text and part else text


def _today_words(figure: Mapping[str, Any]) -> str | None:
    """Today's move, or why there is none yet; None for a value kept by hand."""
    if figure.get("state") == "ok":
        text = _with_pct(figure.get("paise"), figure.get("pct"))
        unknown = int(figure.get("unknown") or 0)
        left = fmt.count(unknown, "holding")
        return f"{text}, without {left} whose price is not known yet" if unknown else text
    return {
        "unknown": "not known yet",
        "pending": "after AMFI publishes the funds' NAV, around 9 PM",
    }.get(str(figure.get("state")))


def _units(qty_u: object) -> str | None:
    """A quantity in millionths: ``1,300``, or ``12.345`` for a fund's units."""
    if not isinstance(qty_u, int) or isinstance(qty_u, bool):
        return None
    whole, rest = divmod(abs(qty_u), 1_000_000)
    text = fmt.group(str(whole)) + (f".{rest:06d}".rstrip("0") if rest else "")
    return (fmt.MINUS if qty_u < 0 else "") + text


# -- the Upstox account ----------------------------------------------------------------------------


def _upstox_today(row: Mapping[str, Any]) -> int | None:
    close = row.get("close_price_u")
    if not close:
        return None
    return value_paise(row["qty_u"], row["last_price_u"]) - value_paise(row["qty_u"], close)


def _upstox_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    value = sum(value_paise(r["qty_u"], r["last_price_u"]) for r in rows)
    cost = sum(value_paise(r["qty_u"], r["avg_price_u"]) for r in rows)
    moves = [_upstox_today(r) for r in rows]
    known = [m for m in moves if m is not None]
    moved = sum(known)
    gain = sum(int(r["pnl_paise"]) for r in rows)
    figure = {"state": "ok" if known else "unknown", "paise": moved,
              "pct": pct(moved, value - moved), "unknown": len(moves) - len(known)}  # fmt: skip
    return {
        "value": fmt.rupees(value),
        "invested": fmt.rupees(cost),
        "gain": _with_pct(gain, pct(gain, cost)),
        "today": _today_words(figure) if rows else None,
        "holdings": fmt.quantity(len(rows)),
    }


def _upstox_row(row: Mapping[str, Any]) -> dict[str, Any]:
    cost = value_paise(row["qty_u"], row["avg_price_u"])
    value = value_paise(row["qty_u"], row["last_price_u"])
    moved = _upstox_today(row)
    return {
        "what": row.get("symbol") or row.get("name"),
        "name": row.get("name") if row.get("symbol") else None,
        "quantity": _units(row.get("qty_u")),
        "not yet delivered": _units(row.get("t1_qty_u")) if row.get("t1_qty_u") else None,
        "average cost": fmt.price(row.get("avg_price_u")),
        "price": fmt.price(row.get("last_price_u")),
        "value": fmt.rupees(value),
        "gain": _with_pct(row.get("pnl_paise"), pct(int(row["pnl_paise"]), cost)),
        "today": _with_pct(moved, pct(moved, value - moved)) if moved is not None else None,
        "pledged": _units(row.get("collateral_qty_u")) if row.get("collateral_qty_u") else None,
    }


def _part(book: Mapping[str, Any], name: str) -> tuple[Any, str | None]:
    """One part of the Upstox book: its data (None when it could not be read) and what to say."""
    part = book.get(name) or {}
    return part.get("data"), part.get("note")


def _book(*parts: str) -> dict[str, Any]:
    return ring.ask("portfolio", "upstox_book", {"parts": list(parts)}) or {}


def _upstox(tab: Mapping[str, Any], now: int) -> dict[str, Any]:
    book = _book(*UPSTOX_PAGE_PARTS)
    held, note = _part(book, "holdings")
    figures = _upstox_totals(held) if held is not None else {}
    notes = [note]
    positions, said = _part(book, "positions")
    notes.append(said)
    if positions is not None:
        open_now = [p for p in positions if p.get("side") not in ("closed", "sold")]
        figures["open positions"] = fmt.quantity(len(open_now))
        figures["positions' profit or loss today"] = fmt.rupees(
            sum(int(p.get("pnl_paise") or 0) for p in positions), signed=True
        )
    funds, said = _part(book, "funds")
    notes.append(said)
    if funds:
        figures["funds available to trade"] = fmt.rupees(funds.get("available_paise"))
    units, _ = _part(book, "mutual_funds")  # D27: at Upstox beside the shares, in no other figure
    worth = [value_paise(u["qty_u"], u["last_price_u"]) for u in units or () if u["last_price_u"]]
    if worth:
        figures["mutual funds held there, at their last NAV"] = fmt.rupees(sum(worth))
    margin, said = _part(book, "mtf")
    if margin:
        figures["held with Upstox's margin (MTF)"] = fmt.count(len(margin), "share")
    rows = sorted(held or (), key=lambda r: -value_paise(r["qty_u"], r["last_price_u"]))
    read = [p.get("read_at") for p in book.values() if isinstance(p, Mapping) and p.get("read_at")]
    return reading(
        f"The Upstox tab ({tab['name']}): the holdings in the owner's Upstox account, largest "
        "first.",
        now_ms=min(read, default=now),
        figures=figures,
        rows=[_upstox_row(r) for r in rows[:SHOWN]] if held is not None else None,
        total=len(rows),
        hint="The Portfolio page in SUDARSHAN has them all.",
        notes=[*dict.fromkeys(notes), "get_position_book lists the positions."
               if positions else None],
    )  # fmt: skip


# -- every tab -------------------------------------------------------------------------------------


@tool("Portfolio: every tab")
def portfolio_summary() -> dict[str, Any]:
    """The owner's portfolio at a glance: each tab of his Portfolio page with its value, what was
    put in, the gain and today's move. The first is his Upstox account; the others are tabs he
    keeps himself (stocks, funds, gold, FDs, property). portfolio_tab lists one tab's holdings.
    """
    now = now_ms()
    found = ring.ask("portfolio", "summary") or {}
    listed = (ring.ask("portfolio", "state") or {}).get("tabs") or []
    rows, notes = [], [NOT_ADDED]
    for entry in found.get("entries") or []:
        row, said = _entry_row(entry)
        rows.append(row)
        notes.append(said)
    shown = {entry["tab"]["id"] for entry in found.get("entries") or []}
    rest = [t for t in listed if t["id"] not in shown and not t.get("archived")]
    if rest:
        said = ", ".join(dict.fromkeys(_called(t) for t in rest[:20]))
        notes.append(f"Not on the dashboard card, so not read here: {said}.")
    notes.append(_names_note(*(entry["tab"] for entry in found.get("entries") or []), *rest))
    return reading(
        "The tabs of the owner's Portfolio page.",
        now_ms=found.get("read_at") or now,
        rows=rows,
        hint="Ask portfolio_tab for one of them by its name.",
        notes=notes if rows else [],
    )


def _entry_row(entry: Mapping[str, Any]) -> tuple[dict[str, Any], str | None]:
    tab, live = entry["tab"], entry.get("live")
    row: dict[str, Any] = {"tab": _called(tab), "kind": TAB_KIND_LABELS.get(tab["kind"])}
    if live is not None:
        return {**row, **_totals(live), "holdings": fmt.quantity(len(_held(live["rows"])))}, None
    upstox = entry.get("upstox") or {}
    if upstox.get("state") in (None, "reading"):  # Upstox is slow: ask it on its own, for longer
        held, note = _part(_book("holdings"), "holdings")
    else:
        held = upstox.get("holdings") if upstox.get("state") != "unavailable" else None
        note = upstox.get("note")
    return {**row, **(_upstox_totals(held) if held is not None else {})}, note


def _held(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The rows a tab lists: a holding sold out today is in the tab's figures, not in its list."""
    return [row for row in rows if any(line.get("qty_u") for line in row.get("lines") or [])]


def _totals(live: Mapping[str, Any]) -> dict[str, Any]:
    totals, fixed = live.get("totals") or {}, live.get("fixed") or {}
    unpriced = int(totals.get("unpriced") or 0)
    loans = int(fixed.get("liabilities_paise") or 0)
    value = totals.get("value_paise")
    return {
        "value": fmt.rupees(value),
        "invested": fmt.rupees(totals.get("cost_paise")),
        "gain": _with_pct(totals.get("overall_gain_paise"), totals.get("absolute_return_pct")),
        "today": _today_words(totals.get("today") or {}),
        "loans against it": fmt.rupees(loans) if loans else None,
        "after loans": fmt.rupees(value - loans) if loans and isinstance(value, int) else None,
        "counted at cost, no price yet": fmt.count(unpriced, "holding") if unpriced else None,
    }


# -- one tab ---------------------------------------------------------------------------------------


def _find(name: object) -> dict[str, Any]:
    """The tab the AI app named, by its name or a part of it; the Upstox tab when it named none.
    An archived tab is found only when no other fits."""
    tabs = (ring.ask("portfolio", "state") or {}).get("tabs") or []
    live = [t for t in tabs if not t.get("archived")]
    if not str(name or "").strip():
        system = [t for t in live if t.get("system")]
        if system:
            return system[0]
    for among in (live, tabs):
        found = pick(name, among, lambda t: (t.get("name"), t.get("name_alt")))
        if found is not None:
            return found
    listed = ", ".join(dict.fromkeys(_called(t) for t in live[:30]))
    raise NotNow(f"There is no one tab called that. The tabs are: {listed}.")


def _row(row: Mapping[str, Any], whole: int) -> dict[str, Any]:
    asset, price = row["asset"], row.get("price") or {}
    figures = row_figures(Row.of(row))
    units = sum(int(line.get("qty_u") or 0) for line in row.get("lines") or [])
    unit = asset.get("unit_label")
    return {
        "what": asset.get("symbol") or asset.get("name"),
        "name": asset.get("name") if asset.get("symbol") else None,
        "quantity": f"{_units(units)} {unit}" if unit else _units(units),
        "price": fmt.price(price.get("price_u")) or "no price yet, counted at its cost",
        "value": fmt.rupees(figures.value_paise),
        "invested": fmt.rupees(figures.cost_paise),
        "gain": _with_pct(figures.unrealised_paise, figures.gain_pct) if figures.priced else None,
        "today": _today_words(figures.today.as_dict()),
        "share of the tab": fmt.percent(pct(figures.value_paise, whole)),
        "sector": asset.get("sector"),
        "price is old": (row.get("fresh") or {}).get("words")
        if (row.get("fresh") or {}).get("state") == "old" else None,
    }  # fmt: skip


def _bars(rows: Sequence[Mapping[str, Any]] | None) -> str | None:
    """``Equity 62.10%, Gold and silver 20.00%``: at most eight, the largest first."""
    bars = sorted(rows or (), key=lambda bar: -int(bar.get("value_paise") or 0))
    said = ", ".join(f"{bar['label']} {fmt.percent(bar.get('pct'))}" for bar in bars[:8])
    return f"{said} and {len(bars) - 8} more" if len(bars) > 8 else said or None


@tool("Portfolio: one tab's holdings")
def portfolio_tab(tab: str = "") -> dict[str, Any]:
    """One tab of the owner's portfolio: its totals and each holding with its value, gain, today's
    move and share of the tab, largest first.

    Args:
        tab: The tab's name as portfolio_summary gives it, or part of it. Left out, the Upstox
            account.
    """
    now, found = now_ms(), _find(tab)
    if found.get("system"):
        return _upstox(found, now)
    view = ring.ask("portfolio", "tab_get", {"id": found["id"]}) or {}
    held = _held(view.get("rows") or [])
    whole = int((view.get("totals") or {}).get("value_paise") or 0)
    ordered = sorted(held, key=lambda row: -row_figures(Row.of(row)).value_paise)
    bars = view.get("allocation") or {}
    fixed = view.get("fixed") or {}
    return reading(
        ("A portfolio tab the owner keeps himself " if _names_note(found)
         else f"{found['name']}, a tab the owner keeps himself ")
        + f"({TAB_KIND_LABELS.get(found['kind'], 'Other')}), largest first."
        + (" It is archived." if found.get("archived") else "")
        + ("" if held else " It holds nothing now."),
        now_ms=view.get("read_at") or now,
        figures={
            **_totals(view),
            "already taken as gain on sales": fmt.rupees(fixed["realised_paise"], signed=True)
            if fixed.get("realised_paise") else None,
            "dividends and interest": fmt.rupees(fixed["income_paise"])
            if fixed.get("income_paise") else None,
            "by kind": _bars(bars.get("class")),
            "by sector": _bars(bars.get("sector")) if len(bars.get("sector") or ()) > 1 else None,
        },
        rows=[_row(row, whole) for row in ordered[:SHOWN]],
        total=len(ordered),
        hint="The Portfolio page in SUDARSHAN has them all.",
        notes=[_names_note(found),
               *(f"{n['name']}: {n['words']}" for n in (view.get("notes") or [])[:5])],
    )  # fmt: skip


# -- returns and risk ------------------------------------------------------------------------------


@tool("Portfolio: returns of a tab")
def portfolio_returns(tab: str) -> dict[str, Any]:
    """The returns of one tab the owner keeps: total gain, XIRR, time-weighted return, the same
    money put into NIFTY 50 and NIFTY 500, and each financial year.

    Args:
        tab: The tab's name as portfolio_summary gives it, or part of it.
    """
    now, found = now_ms(), _find(tab)
    if found.get("system"):
        return _upstox_returns(now)
    report = ring.ask("portfolio", "performance", {"id": found["id"]}) or {}
    income = report.get("income") or {}
    rows = [
        {
            "year": year.get("label"),
            "gain on sales": fmt.rupees(year.get("realised_paise"), signed=True),
            "dividends and interest": fmt.rupees(year.get("income_paise")),
            "fees": fmt.rupees(year.get("fees_paise")) if year.get("fees_paise") else None,
        }
        for year in report.get("by_fy") or []
    ]
    return reading(
        f"Returns of {_called(found)}, a tab the owner keeps himself.",
        now_ms=now,
        figures={
            **_returns(report),
            "dividends and interest, last 12 months": fmt.rupees(income["last_12m_paise"])
            if income.get("last_12m_paise") else None,
            "yield on what was paid": fmt.percent(income.get("yield_on_cost_pct")),
        },
        rows=rows,
        hint="The tab's Performance view has every year.",
        notes=[_names_note(found), report.get("series_words"), *_benchmark_notes(report)],
    )  # fmt: skip


def _upstox_returns(now: int) -> dict[str, Any]:
    report = ring.ask("portfolio", "upstox_performance") or {}
    data = report.get("data")
    if not data:
        raise NotNow(report.get("note") or "The Upstox returns are not worked out yet.")
    return reading(
        "Returns of the shares in the owner's Upstox account, from Upstox's own trade history"
        + (f" since {fmt.day(report.get('from'))}." if fmt.day(report.get("from")) else "."),
        now_ms=report.get("read_at") or now,
        figures=_returns(data),
        notes=[report.get("note"), *(report.get("words") or [])[:6], *_benchmark_notes(data)],
    )


def _returns(report: Mapping[str, Any]) -> dict[str, Any]:
    """The figures a tab's report and the Upstox account's share."""
    xirr, twr = report.get("xirr") or {}, report.get("twr") or {}
    figures = {
        "valued on": fmt.day(report.get("valuation_day")),
        "value": fmt.rupees(report.get("value_paise")),
        "put in, less taken out": fmt.rupees(report.get("net_put_in_paise")),
        "total gain": _with_pct(report.get("total_gain_paise"), report.get("absolute_return_pct")),
        "XIRR a year": fmt.percent(xirr.get("pct"), signed=True) or xirr.get("words"),
        "time-weighted return": fmt.percent(twr.get("pct"), signed=True) or twr.get("words"),
        "time-weighted return a year": fmt.percent(twr.get("annualised_pct"), signed=True),
    }
    for line in report.get("benchmarks") or []:
        figures[f"the same money in {line.get('label')}"] = _benchmark(line)
    return figures


def _benchmark(line: Mapping[str, Any]) -> str | None:
    parts = [fmt.rupees(line.get("value_paise"))]
    ahead = fmt.percent(line.get("excess_pct"), signed=True)
    if fmt.percent(line.get("xirr_pct")):
        parts.append(f"XIRR {fmt.percent(line.get('xirr_pct'), signed=True)}")
    if ahead:
        parts.append(f"the tab's time-weighted return less the index's {ahead}")
    if line.get("beta"):
        parts.append(f"beta {fmt.ratio(line['beta'])}")
    return ", ".join(part for part in parts if part) or None


def _benchmark_notes(report: Mapping[str, Any]) -> list[str]:
    said = [word for line in report.get("benchmarks") or [] for word in line.get("words") or []]
    return list(dict.fromkeys(said))[:4]


@tool("Portfolio: how risky it is")
def portfolio_risk(tab: str = "") -> dict[str, Any]:
    """How risky the owner's portfolio has been and how concentrated it is: the deepest fall,
    volatility, Sharpe and Sortino, the largest holdings and sectors against his own limits, and
    how many months of expenses his liquid money covers. The notes say what is counted.

    Args:
        tab: A tab's name, or empty for the whole portfolio, as one.
    """
    now, args, title, hidden = now_ms(), {}, None, None
    if str(tab or "").strip():
        found = _find(tab)
        args, title, hidden = {"tab": found["id"]}, _called(found), _names_note(found)
    report = ring.ask("portfolio", "risk", args) or {}
    # the Upstox account's part of the figures, from the release that counts it (M7.32)
    theirs = report.get("upstox") or {}
    title = title or (
        "every tab the owner keeps and his Upstox account, as one"
        if theirs.get("as_of_day")
        else "every tab the owner keeps, as one"
    )
    risk = report.get("risk") or {}
    fall, crowd = risk.get("drawdown") or {}, risk.get("concentration") or {}
    spare = risk.get("emergency") or {}
    figures: dict[str, Any] = {
        "deepest fall from a high": _fall(fall),
        "volatility a year": _stat(risk.get("volatility"), fmt.percent),
        "Sharpe ratio": _stat(risk.get("sharpe"), fmt.ratio),
        "Sortino ratio": _stat(risk.get("sortino"), fmt.ratio),
        "Calmar ratio": _stat(risk.get("calmar"), fmt.ratio),
        "trading days they rest on": fmt.quantity(risk.get("days")),
        "months of expenses covered": f"{fmt.ratio(spare['months'], '0.1')} of "
        f"{spare.get('target_months')} wanted" if spare.get("months") else spare.get("note"),
    }  # fmt: skip
    rows = [
        {kind: weight.get("label"), "share": fmt.percent(weight.get("weight_pct")),
         "over the owner's limit": "yes" if weight.get("over_limit") else None}
        for kind, name in (("holding", "holdings"), ("sector", "sectors"))
        for weight in (crowd.get(name) or [])[:10]
    ]  # fmt: skip
    return reading(
        f"Risk of {title}.",
        now_ms=now,
        figures=figures,
        rows=rows,
        hint="The Risk view in SUDARSHAN has them all.",
        notes=[
            hidden,
            report.get("basis"),
            *(report.get("words") or []),
            *(theirs.get("words") or []),
            *(crowd.get("flags") or []),
        ],
    )


def _stat(stat: Mapping[str, Any] | None, written: Callable[[object], str | None]) -> str | None:
    """The figure, or the service's sentence that says why there is none yet."""
    stat = stat or {}
    return stat.get("note") if stat.get("value") is None else written(stat["value"])


def _fall(fall: Mapping[str, Any]) -> str | None:
    share = fmt.percent(fall.get("pct"))
    if share is None or fall.get("note"):
        return fall.get("note")
    peak, trough = fmt.day(fall.get("peak_day")), fmt.day(fall.get("trough_day"))
    text = f"{share}, from {peak} to {trough}" if peak and trough else share
    back = fmt.day(fall.get("recovered_day"))
    return f"{text}, made back by {back}" if back else text
