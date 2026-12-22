"""The journal, for the assistant (M17.3, A1): trades, one trade, a day, the statistics, a report.

Every figure is the journal's own answer to its own page (``sudarshan/journal``), written with its
unit; nothing is worked out here but the sum of the rows listed. A charge that is still the
journal's estimate says "est.", as on every screen. Live and Sandbox are two journals and are
never mixed: each answer names which one it is.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from sudarshan.alerts.messages import instrument

from . import days, fmt, ring
from .answer import NotNow, reading
from .tools import now_ms, number, one_of, today, tool

MODES = {"live": "live", "sandbox": "sandbox", "analyze": "sandbox", "analyzer": "sandbox"}
MODE_WORDS = {"live": "Live", "sandbox": "Sandbox"}
STATES = {"closed": "closed", "open": "open", "all": None, "not known": "unmatched",
          "expired": "expired"}  # fmt: skip
#: The most the journal lists in one answer; at it, "at least" is said of what is left.
ASK_FOR = 500
SHOWN = 25
REPORTS = {
    "brief": ("brief", "Morning brief"), "morning brief": ("brief", "Morning brief"),
    "day": ("eod", "Day report"), "day report": ("eod", "Day report"),
    "week": ("weekly", "Week in review"), "week in review": ("weekly", "Week in review"),
    "month": ("monthly", "Monthly statement"),
    "monthly statement": ("monthly", "Monthly statement"),
}  # fmt: skip
#: Why a trade has no result here, as its card says it.
NO_RESULT = {
    "unmatched": "Opened before the journal started, or its closing was not seen: Upstox's own "
    "report has the result.",
    "expired": "Ended at expiry, which has no fill: its result is not known here.",
    "orphan": "Its opening was not seen.",
}
#: Where the value a contract settled at came from (the journal's ``SettleSource``).
SETTLED_BY = {
    "owner": "the owner's own entry", "close": "the official close",
    "half_hour": "the average of the last half hour",
}  # fmt: skip
RATIO_WORDS = {"no_trades": "no trades yet", "no_losing_trades": "no losing trades"}


def _paise(row: Mapping[str, Any], name: str, **how: Any) -> str | None:
    return fmt.rupees(row.get(name), **how)


def _estimated(trip: Mapping[str, Any]) -> bool:
    return trip.get("charges_actual_paise") is None


def _done(trip: Mapping[str, Any]) -> bool:
    """Whether the trade has a result: closed by its fills, or ended without one (held to expiry,
    opened before the journal) with what was missing known since. The journal lists both as
    closed, and counts both."""
    return trip.get("status") not in ("open", "orphan") and isinstance(trip.get("net_paise"), int)


def _ended(trip: Mapping[str, Any]) -> str | None:
    """How a trade ended that its fills did not finish, once its result is known."""
    if trip.get("expired_day"):
        about = ", settlement value estimated" if trip.get("settle_estimated") else ""
        return f"held to its expiry on {fmt.day(trip['expired_day'])}{about}"
    return "the owner gave its opening price" if trip.get("status") == "unmatched" else None


def _net_words(trip: Mapping[str, Any]) -> str | None:
    net = _paise(trip, "net_paise", signed=True)
    if net is None:
        return None
    if trip.get("charges_modelled") is False and _estimated(trip):
        return f"{net} (charges not estimated for this kind of trade)"
    return f"{net} after {'est. ' if _estimated(trip) else ''}charges"


def _side(trip: Mapping[str, Any]) -> str | None:
    """LONG or SHORT, but never for a position whose opening is not known."""
    known = trip.get("status") != "unmatched" or _done(trip)
    return str(trip.get("side") or "").upper() if known else None


def _places(trip: Mapping[str, Any], name: str) -> str | None:
    index = str(trip.get("exchange") or "").endswith("_INDEX")
    return fmt.price(trip.get(name), sign="" if index else fmt.RUPEE)


def trade_row(trip: Mapping[str, Any], tags: Mapping[int, str], on: date) -> dict[str, Any]:
    """One trade as a line: what, which way, how many, in and out, and what it made."""
    status, done = str(trip.get("status") or ""), _done(trip)
    long, seen = trip.get("side") != "short", status not in ("unmatched", "orphan")
    entry, exit_ = _places(trip, "entry_avg_u"), _places(trip, "exit_avg_u")
    opened = fmt.when(trip.get("opened_ms"), on) if seen else fmt.day(trip.get("own_open_day"))
    closed = fmt.when(trip.get("closed_ms"), on)
    risk = trip.get("risk_paise")
    net = trip.get("net_paise")
    multiple = net / risk if isinstance(risk, int) and risk > 0 and isinstance(net, int) else None
    return {
        "trade": trip.get("id"),
        "what": instrument(str(trip.get("symbol") or ""), on),
        "side": _side(trip),
        "product": trip.get("product"),
        "quantity": fmt.quantity(trip.get("qty_max")),
        "bought at" if long else "sold at": ", ".join(
            part for part in (f"{entry} on average", opened) if part)
        if entry and (seen or done) else None,
        "sold at" if long else "bought back at": f"{exit_} on average, {closed}"
        if exit_ and done else None,
        "status": "still open" if status == "open" else _ended(trip) if done
        else NO_RESULT.get(status),
        "result": _net_words(trip) if done else None,
        "before charges": _paise(trip, "gross_paise", signed=True) if done else None,
        "held for": fmt.held(trip.get("hold_s")),
        "against its planned risk": fmt.ratio(multiple, signed=True, unit="R")
        if multiple is not None and done else None,
        "strategy": trip.get("strategy_override") or trip.get("strategy") or "Manual",
        "mistakes noted": [tags[t] for t in trip.get("mistakes") or [] if t in tags],
    }  # fmt: skip


def _tags() -> dict[int, str]:
    """Tag id -> its name. Without them the trades are still told, less the mistakes' names."""
    try:
        return {t["id"]: t["name"] for t in ring.ask("journal", "tags_list") or []}
    except NotNow:
        return {}


def _counted(trips: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [t for t in trips if _done(t)]
    if not closed:
        return {}
    nets = [int(t["net_paise"]) for t in closed]
    est = "est. " if any(_estimated(t) for t in closed) else ""
    won, lost = sum(n > 0 for n in nets), sum(n < 0 for n in nets)
    flat = len(nets) - won - lost
    return {
        "closed trades": f"{len(nets)} (won {won}, lost {lost}" + (f", flat {flat})" if flat else ")"),
        f"result after {est}charges": fmt.rupees(sum(nets), signed=True),
    }  # fmt: skip


@tool("Journal: list trades")
def journal_trades(
    period: str = "month",
    start: str | None = None,
    end: str | None = None,
    status: str = "closed",
    strategy: str | None = None,
    mode: str = "live",
) -> dict[str, Any]:
    """List the owner's trades from his SUDARSHAN journal, newest first, each with its result.

    A trade is a round trip: the fills that opened a position and the fills that closed it.

    Args:
        period: today, yesterday, week, last week, month, last month, year (from 1 April) or all.
        start: First day, such as 2026-11-09, in place of a period.
        end: Last day, such as 2026-11-30.
        status: closed (with a result), open, or all. "not known" lists positions opened before
            the journal started and "expired" contracts that ended at expiry, each while its
            result is not known.
        strategy: Only trades of this strategy, by its name.
        mode: live (real orders) or sandbox (Analyze mode). The two are never mixed.
    """
    now, on = now_ms(), today()
    which, state = one_of(mode, MODES, "The mode"), one_of(status, STATES, "The status")
    named = days.span(period, start, end, on)
    args: dict[str, Any] = {"mode": which, "status": state, "limit": ASK_FOR,
                            "strategy": (strategy or "").strip()[:40] or None}  # fmt: skip
    if state != "open":  # what is open now is open whatever the period
        args["from"] = fmt.day_key(named.first) if named.first else None
        args["to"] = fmt.day_key(named.last)
    trips = ring.ask("journal", "trips", args) or []
    tags = _tags() if any(t.get("mistakes") for t in trips[:SHOWN]) else {}
    kind = {"open": "Open trades now", None: f"Trades, {named.words}"}.get(
        state, f"{status.strip().capitalize()} trades, {named.words}"
    )
    return reading(
        f"{kind} ({MODE_WORDS[which]}), from SUDARSHAN's journal."
        + ("" if trips else " There are none."),
        now_ms=now,
        figures=_counted(trips),
        rows=[trade_row(t, tags, on) for t in trips[:SHOWN]],
        total=len(trips),
        at_least=len(trips) >= ASK_FOR,
        hint="Ask for a shorter period to see them. journal_trade gives one trade in full.",
        notes=[
            f"The figures above count the newest {fmt.quantity(ASK_FOR)} trades only."
            if len(trips) >= ASK_FOR else None,
            "An open trade's profit or loss moves with the price: get_position_book has it."
            if any(t.get("status") == "open" for t in trips) else None,
        ],
    )  # fmt: skip


@tool("Journal: one trade in full")
def journal_trade(trade: int) -> dict[str, Any]:
    """One trade of the owner's journal in full: every fill, the charges, how far it went for and
    against him, and what he wrote about it.

    Args:
        trade: The trade's number, as journal_trades gives it ("trade").
    """
    now, on = now_ms(), today()
    found = ring.ask("journal", "trip_get", {"id": number(trade, "The trade")})
    note = found.get("note") or {}
    tags = _tags() if note.get("mistakes") else {}
    said = trade_row({**found, "mistakes": note.get("mistakes") or []}, tags, on)
    went, charges = found.get("excursion") or {}, _charges(found)
    books = {}
    if found.get("setup_id"):
        try:
            books = {b["id"]: b["name"] for b in ring.ask("journal", "playbooks_list") or []}
        except NotNow:
            pass
    figures = {
        **{name: value for name, value in said.items() if name != "trade"},
        **charges,
        "furthest against him while open": fmt.rupees(went.get("mae_paise"), signed=True),
        "furthest in his favour while open": fmt.rupees(went.get("mfe_paise"), signed=True),
        "kept of the best": fmt.percent(went.get("capture_pct")),
        "contract settled at": _settled(found),
        "TRINETRA at its entry": _regime(found.get("context") or {}),
        "playbook": books.get(found.get("setup_id")),
        "planned risk": fmt.rupees(found.get("risk_paise")),
        "mood he noted": note.get("mood"),
        "his note": str(note.get("notes") or "")[:2000],
    }
    fills = [
        {
            "at": fmt.when(f.get("exch_ts_ms"), on),
            "fill": f"{f.get('action')} {fmt.quantity(f.get('trip_qty') or f.get('qty'))} at "
            f"{fmt.price(f.get('price_u'))}",
            "placed from": str(f.get("surface") or "").replace("_", " "),
        }
        for f in found.get("fills") or []
    ]
    return reading(
        f"Trade {found.get('id')} of SUDARSHAN's journal ({MODE_WORDS.get(found.get('mode'), '')}).",
        now_ms=now,
        figures=figures,
        rows=fills,
        hint="They are all on the trade's page in SUDARSHAN.",
        notes=[went.get("note"), found.get("charges_note")],
    )


def _settled(found: Mapping[str, Any]) -> str | None:
    """The underlying's value a contract held to its expiry settled at, and whose value it is."""
    level = fmt.price(found.get("settle_level_u"), sign="")
    if level is None:
        return None
    parts = [SETTLED_BY.get(str(found.get("settle_source")))]
    parts += ["an estimate"] if found.get("settle_estimated") else []
    name = (found.get("settlement") or {}).get("underlying") or "its underlying"
    return ", ".join([f"{name} {level}", *(part for part in parts if part)])


def _regime(context: Mapping[str, Any]) -> str | None:
    """TRINETRA's regime when the trade was opened, in TRINETRA's own word."""
    if not context.get("known") or not context.get("label"):
        return None
    return f"{context.get('instrument')}: {context['label']}"


def _charges(found: Mapping[str, Any]) -> dict[str, Any]:
    """What it cost, part by part: Upstox's own figures once they are read, else the estimate."""
    actual, est = found.get("charges_actual"), found.get("charges")
    if actual:
        parts = [f"{p['label']} {fmt.rupees(p['paise'])}" for p in actual.get("parts") or []]
        total, name = fmt.rupees(actual.get("total_paise")), "charges, from Upstox"
    elif est and est.get("modelled"):
        labels = {"brokerage_paise": "brokerage", "stt_paise": "STT", "exchange_paise": "exchange",
                  "sebi_paise": "SEBI", "stamp_paise": "stamp duty", "gst_paise": "GST"}  # fmt: skip
        split = est.get("parts") or {}
        parts = [f"{label} {fmt.rupees(split.get(key))}" for key, label in labels.items()
                 if split.get(key)]  # fmt: skip
        total, name = fmt.rupees(split.get("total_paise")), "charges, est."
    else:
        return {}
    return {name: f"{total} ({', '.join(parts)})" if parts else total}


def _ratio_words(block: Mapping[str, Any], name: str, shown: str | None) -> str | None:
    return shown or RATIO_WORDS.get(str(block.get(f"{name}_state") or ""))


def metric_words(block: Mapping[str, Any]) -> dict[str, Any]:
    """The journal's metrics block as labelled figures."""
    est = " est." if block.get("charges_estimated") else ""
    trips, won = int(block.get("trips") or 0), int(block.get("wins") or 0)
    lost, flat = int(block.get("losses") or 0), int(block.get("flats") or 0)
    left = int(block.get("charges_not_estimated") or 0)
    known = int(block.get("r_known") or 0)
    return {
        "closed trades": f"{fmt.quantity(trips)} (won {won}, lost {lost}"
        + (f", flat {flat})" if flat else ")"),
        "net after charges": f"{_paise(block, 'net_paise', signed=True)}{est}",
        "before charges": _paise(block, "gross_paise", signed=True),
        "charges": f"{_paise(block, 'charges_paise')}{est}"
        + (f", not counted for {fmt.count(left, 'trade')}" if left else ""),
        "win rate": _ratio_words(block, "win_rate", fmt.percent(block.get("win_rate"))),
        "profit factor": _ratio_words(block, "profit_factor", fmt.ratio(block.get("profit_factor"))),
        "average result of a trade": _paise(block, "expectancy_paise", signed=True),
        "average win": _paise(block, "avg_win_paise", signed=True),
        "average loss": _paise(block, "avg_loss_paise", signed=True),
        "largest win": _paise(block, "largest_win_paise", signed=True),
        "largest loss": _paise(block, "largest_loss_paise", signed=True),
        "average win to average loss": _ratio_words(block, "payoff", fmt.ratio(block.get("payoff"))),
        "against planned risk": f"{fmt.ratio(block.get('r_total'), signed=True, unit='R')} over "
        f"{fmt.count(known, 'trade')} with a planned risk, "
        f"{fmt.ratio(block.get('r_avg'), signed=True, unit='R')} on average" if known else None,
        "charges as a share of winning trades": fmt.percent(block.get("charges_impact_pct")),
    }  # fmt: skip


def _block_row(name: str, block: Mapping[str, Any], **more: Any) -> dict[str, Any]:
    trips = int(block.get("trips") or 0)
    est = " est." if block.get("charges_estimated") else ""
    return {
        **more, "name": name, "trades": fmt.quantity(trips),
        "net after charges": f"{_paise(block, 'net_paise', signed=True)}{est}",
        "win rate": fmt.percent(block.get("win_rate")),
        "average result": _paise(block, "expectancy_paise", signed=True),
    }  # fmt: skip


def _fell(drawdown: Mapping[str, Any]) -> str | None:
    """The deepest fall from a best point: how much, from when to when, and whether it is back."""
    depth = drawdown.get("max_drawdown_paise")
    if not isinstance(depth, int) or not depth:
        return None
    share = fmt.percent(drawdown.get("max_drawdown_pct"))
    text = f"{fmt.rupees(abs(depth))}" + (f" ({share} of the trading capital)" if share else "")
    peak, trough = fmt.day(drawdown.get("peak_day")), fmt.day(drawdown.get("trough_day"))
    if peak and trough:
        text += f", from {peak} to {trough}"
    back = fmt.day(drawdown.get("recovered_day"))
    if back:
        return f"{text}, made back by {back}"
    return (
        f"{text}, not made back yet"
        if drawdown.get("duration_state") == "still_in_drawdown"
        else text
    )


@tool("Journal: statistics of a period")
def journal_stats(
    period: str = "month",
    start: str | None = None,
    end: str | None = None,
    strategy: str | None = None,
    mode: str = "live",
) -> dict[str, Any]:
    """The statistics of the owner's closed trades over a period: win rate, profit factor, average
    win and loss, charges, the deepest fall, and the same by strategy, by mistake, by how long a
    trade was held and by expiry day.

    Args:
        period: today, yesterday, week, last week, month, last month, year (from 1 April) or all.
        start: First day, such as 2026-11-09, in place of a period.
        end: Last day, such as 2026-11-30.
        strategy: Only trades of this strategy, by its name.
        mode: live (real orders) or sandbox (Analyze mode). The two are never mixed.
    """
    now, on = now_ms(), today()
    which, named = one_of(mode, MODES, "The mode"), days.span(period, start, end, on)
    found = ring.ask("journal", "analytics", {
        "mode": which, "strategy": (strategy or "").strip()[:40] or None,
        "from": fmt.day_key(named.first) if named.first else None,
        "to": fmt.day_key(named.last), "period": None if named.first else "all",
    })  # fmt: skip
    metrics = found.get("metrics") or {}
    if not metrics.get("trips"):
        return reading(
            f"Closed trades, {named.words} ({MODE_WORDS[which]}). There are none in SUDARSHAN's "
            "journal.", now_ms=now,
        )  # fmt: skip
    expiry = found.get("expiry") or {}
    traded = [d for d in (found.get("calendar") or {}).get("days") or [] if d.get("trips")]
    figures = metric_words(metrics)
    figures["deepest fall from a best point"] = _fell(
        (found.get("equity") or {}).get("drawdown") or {}
    )
    if len(traded) > 1:
        best, worst = max(traded, key=_net), min(traded, key=_net)
        figures["best day"] = _day_words(best)
        figures["worst day"] = _day_words(worst)
    beta = found.get("beta") or {}
    if beta.get("state") == "ok":
        figures["beta to NIFTY 50"] = f"{fmt.ratio(beta.get('beta'))} over {beta.get('days')} days"
    rows = [
        _block_row(b["name"], b["metrics"], by="strategy") for b in found.get("by_strategy") or []
    ]
    rows += [_block_row(b["name"], b["metrics"], by="mistake") for b in found.get("by_tag") or []]
    rows += [
        _block_row(b["name"], b["metrics"], by="playbook") for b in found.get("by_playbook") or []
    ]
    regime = found.get("by_regime") or {}
    rows += [
        _block_row(b["name"], b["metrics"], by="TRINETRA's regime at entry")
        for b in regime.get("rows") or []
    ]
    rows += [_block_row(name, block, by="expiry") for name, block in (
        ("on an index expiry day", expiry.get("index_expiry") or {}),
        ("on other days", expiry.get("not_index_expiry") or {})) if block.get("trips")]  # fmt: skip
    rows += [
        {"by": "how long it was held", "name": HOLD_WORDS.get(h.get("bucket"), h.get("bucket")),
         "trades": fmt.quantity(h.get("trips")), "won": fmt.quantity(h.get("wins")),
         "net after charges": fmt.rupees(h.get("net_paise"), signed=True)}
        for h in found.get("hold") or [] if h.get("trips")
    ]  # fmt: skip
    return reading(
        f"Statistics of closed trades, {named.words} ({MODE_WORDS[which]}), from SUDARSHAN's "
        "journal.",
        now_ms=now,
        figures=figures,
        rows=rows,
        hint="The Analytics page in SUDARSHAN has every one.",
        notes=["Under about 30 trades these figures say little: one trade can turn them."
               if metrics["trips"] < 30 else None,
               f"{fmt.count(int(regime['without']), 'trade')} had no fresh reading of TRINETRA at "
               "entry: no regime counts them." if regime.get("without") else None],
    )  # fmt: skip


HOLD_WORDS = {
    "under_5m": "under 5 min", "5_30m": "5 to 30 min", "30m_2h": "30 min to 2 h",
    "over_2h": "over 2 h the same day", "1_5d": "1 to 5 days", "over_5d": "over 5 days",
}  # fmt: skip


def _net(row: Mapping[str, Any]) -> int:
    return int(row.get("net_paise") or 0)


def _day_words(row: Mapping[str, Any]) -> str:
    key = str(row.get("key") or "")
    named = fmt.day(int(key)) if key.isdecimal() else key
    return (
        f"{fmt.rupees(_net(row), signed=True)} on {named} ({fmt.count(int(row['trips']), 'trade')})"
    )


@tool("Journal: one day")
def journal_day(day: str = "today", mode: str = "live") -> dict[str, Any]:
    """One day of the owner's trading: the result, each trade closed that day, and, for today, the
    profit or loss as it stands now with the day's best and worst.

    Args:
        day: today, yesterday, or a day such as 2026-11-09.
        mode: live (real orders) or sandbox (Analyze mode). The two are never mixed.
    """
    now, on = now_ms(), today()
    which, asked = one_of(mode, MODES, "The mode"), days.day(day, on)
    if asked > on:
        raise NotNow("That day has not come yet.")
    key = fmt.day_key(asked)
    trips = ring.ask("journal", "trips", {"mode": which, "status": "closed", "from": key, "to": key,
                                          "limit": ASK_FOR}) or []  # fmt: skip
    tags = _tags() if any(t.get("mistakes") for t in trips[:SHOWN]) else {}
    figures: dict[str, Any] = _counted(trips)
    notes: list[str | None] = []
    if asked == on:
        open_now = ring.ask("journal", "trips", {"mode": which, "status": "open", "limit": ASK_FOR})
        figures["still open"] = fmt.count(len(open_now or []), "trade")
        if which == "live":
            _live_day(figures, notes, on)
    elif which == "live":
        notes.append("journal_report with kind day gives the Day report of that evening.")
    return reading(
        f"{days.label(asked, asked)} ({MODE_WORDS[which]}), from SUDARSHAN's journal."
        + ("" if trips else " No trade was closed that day."),
        now_ms=now,
        figures=figures,
        rows=[trade_row(t, tags, on) for t in trips[:SHOWN]],
        total=len(trips),
        hint="The Trades page in SUDARSHAN has them all.",
        notes=notes,
    )


def _live_day(figures: dict[str, Any], notes: list[str | None], on: date) -> None:
    """Today's profit or loss as the journal records it by the minute: before charges, the day's
    own move of a carried trade only, and how fresh it is."""
    curve = ring.ask("journal", "day_curve") or {}
    now = curve.get("now") or {}
    if now:
        figures["today so far, before charges"] = (
            f"{fmt.rupees(now.get('pnl_paise'), signed=True)} at {fmt.when(now.get('at_ms'), on)}"
        )
        if not now.get("fresh"):
            waiting = int(now.get("waiting") or 0)
            notes.append(
                f"That figure waits for a price on {fmt.count(waiting, 'open trade')}."
                if waiting else "That figure is the last one recorded, not one of this moment."
            )  # fmt: skip
        if now.get("approximate"):
            notes.append("It is approximate: a carried trade had no previous close to count from.")
    for name, label in (("best", "best of the day"), ("worst", "worst of the day")):
        mark = curve.get(name) or {}
        if mark:
            figures[label] = (
                f"{fmt.rupees(mark.get('pnl_paise'), signed=True)} at "
                f"{fmt.when(mark.get('at_ms'), on)}"
            )


@tool("Journal: read a report")
def journal_report(kind: str = "day", period: str | None = None) -> dict[str, Any]:
    """The words of a report SUDARSHAN made for the owner: the morning brief, the Day report, the
    week in review or the monthly statement. Use it to retell one in another language or shorter.

    Args:
        kind: brief, day, week or month.
        period: Which one: a day such as 2026-11-09 (brief and day), a week such as 2026W45, a
            month such as 2026-11. Left out, the newest.
    """
    now, on = now_ms(), today()
    name, title = one_of(kind, REPORTS, "The kind")
    listed = ring.ask("journal", "reports_list", {"kind": name, "limit": 200}) or []
    if not listed:
        return reading(f"There is no {title} in SUDARSHAN's journal yet.", now_ms=now)
    key = _report_key(name, period, on)
    found = next((r for r in listed if key is None or r.get("period_key") == key), None)
    if found is None:
        newest = _period_words(name, str(listed[0].get("period_key") or ""))
        raise NotNow(f"There is no {title} for that. The newest is {newest}.")
    return reading(
        f"{title}, {_period_words(name, str(found.get('period_key') or ''))}, as SUDARSHAN sent it.",
        now_ms=now,
        figures={"made at": fmt.stamp(found.get("built_ms")), "report": found.get("text")},
        notes=["Its figures are as they were when it was made."],
    )


def _report_key(name: str, period: str | None, on: date) -> str | None:
    text = str(period or "").strip().upper().replace(" ", "")
    if not text or text in ("LATEST", "NEWEST"):
        return None
    if name in ("brief", "eod"):
        return str(fmt.day_key(days.day(period, on)))
    if name == "weekly":
        week = text.replace("-", "")
        if len(week) == 7 and week[4] == "W" and (week[:4] + week[5:]).isdecimal():
            return week
        raise NotNow("Give a week as 2026W45, or leave it out for the newest.")
    month = text.replace("-", "")
    if len(month) == 6 and month.isdecimal():
        return month
    raise NotNow("Give a month as 2026-11, or leave it out for the newest.")


def _period_words(name: str, key: str) -> str:
    if name in ("brief", "eod") and key.isdecimal():
        return fmt.day(int(key)) or key
    if name == "monthly" and len(key) == 6 and key.isdecimal():
        return f"{fmt.MONTHS[int(key[4:]) - 1]} {key[:4]}" if 1 <= int(key[4:]) <= 12 else key
    return f"week {key[5:]} of {key[:4]}" if "W" in key else key
