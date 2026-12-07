"""The day's P&L from the journal's own trades, and the levels it is told at (N12.1, M16.6).

Pure: no clock, no store, no feed. Every input is an argument and every decision a return value.

**The day's figure** (``day_figure``) is the day's own move of the live trades, before charges:

    for one trade      side x (sold today + what is still open at the last price
                               - bought today - what was held at the start of the day
                                 at the previous close)

so a trade opened and closed today gives its gross, and a trade carried from yesterday gives
only what it moved today: a long bought at 90 that closed yesterday at 100 and trades at 104 made
4 a unit today, not 14. Sums are exact in 10^-4 rupee and become paise once, half up. A carried
trade whose previous close is not known is measured from its own entry average instead and the
figure is marked ``approximate``; the words say so. Sandbox trades never count.

**Fresh.** A figure is fresh when every trade still open has a price, and that price is no
older than ``STALE_MS`` (a price exactly that old still counts) or its exchange's session is
closed. A figure that is not fresh is kept for the record, marked incomplete, and no level is judged on it.

**Levels** (``judge``): a loss level L (the day at or below -L), a profit level P (the day at or
above P) and "gave back": the day at or below ``best x (1 - G / 100)`` once the best has reached
the floor F. Each speaks once a day; after it spoke, a level changed that day speaks again only
when the new one is further out (a larger loss, a larger profit, a larger share given back).

**The record** (``observe``, ``minute_row``): the best and the worst are the extremes of the
fresh figures with their instants (the first instant on a tie); a minute's row is its last fresh
figure, how many trades were open, whether the figure was fresh at the minute's end, and the
minute's own high and low.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sudarshan.journal.core import money

#: A price older than this is not judged while its exchange trades (owner decision D3).
STALE_MS = 60_000
MINUTE_MS = 60_000
LEVEL_NAMES = ("loss", "profit", "giveback")
#: The share of the best a "gave back" level may name, in whole per cent.
GIVEBACK_MIN, GIVEBACK_MAX = 1, 99


def _trade_move(trade: Mapping[str, Any], today: int) -> dict[str, Any] | None:
    """One trade's move today in 10^-4 rupee, or None when it has no part in today."""
    held = bought_before_u = bought_before = 0
    in_qty = in_u = out_qty = out_u = 0
    for leg in trade.get("legs") or ():
        qty, value = int(leg["qty"]), int(leg["qty"]) * int(leg["price_u"])
        entry = leg["role"] == "entry"
        if int(leg["day"]) < today:
            held += qty if entry else -qty
            if entry:
                bought_before += qty
                bought_before_u += value
        elif int(leg["day"]) == today:
            if entry:
                in_qty, in_u = in_qty + qty, in_u + value
            else:
                out_qty, out_u = out_qty + qty, out_u + value
    held = max(held, 0)
    if not held and not in_qty and not out_qty:
        return None
    open_qty = max(held + in_qty - out_qty, 0)
    approximate = False
    start_u = 0
    if held:
        base = trade.get("base_u")
        if base is None:
            approximate = True  # measured from its own entry average: not the day's own move
            start_u = money.div_half_up(held * bought_before_u, bought_before)
        else:
            start_u = held * int(base)
    last = trade.get("last_u")
    priced = last is not None
    if open_qty and not priced:
        # no price yet: valued where the day started for it, so it moves nothing
        if held:
            last_value = money.div_half_up(open_qty * start_u, held)
        else:
            last_value = money.div_half_up(open_qty * in_u, in_qty)
    else:
        last_value = open_qty * int(last or 0)
    sign = 1 if trade["side"] == "long" else -1
    return {
        "move_u": sign * (out_u + last_value - start_u - in_u),
        "open_qty": open_qty,
        "closed": open_qty == 0,
        "approximate": approximate,
        "priced": priced,
    }


def day_figure(trades: Iterable[Mapping[str, Any]], today: int, now_ms: int) -> dict[str, Any]:
    """The day's figure from the trades (see the module): ``pnl_paise``, how many trades are
    ``open_trades`` and how many closed today (``closed_trades``), whether it is ``fresh``, how
    many open trades wait for a price (``waiting``) and whether it is ``approximate``."""
    total_u = open_trades = closed_trades = waiting = 0
    approximate = False
    for trade in trades:
        if trade.get("mode", "live") != "live":
            continue
        found = _trade_move(trade, today)
        if found is None:
            continue
        total_u += found["move_u"]
        approximate = approximate or found["approximate"]
        if found["closed"]:
            closed_trades += 1
            continue
        open_trades += 1
        if not found["priced"]:
            waiting += 1  # no price at all: never judged, open or closed
            continue
        if not trade.get("price_today", True):
            # its price was last received in an earlier session: at the open it is not the
            # price yet (v0.23.0 review H1), and after the close it is not today's (L1)
            waiting += 1
            continue
        if found["approximate"] and trade.get("session_open", True):
            # carried, with no previous close yet, in market hours: the figure from its entry
            # is the whole profit since then, not the day's move (review H1). It waits.
            waiting += 1
            continue
        if not trade.get("session_open", True):
            continue  # its exchange is closed: the last price is the price
        tick_ms = trade.get("tick_ms")
        if tick_ms is None or now_ms - int(tick_ms) > STALE_MS:
            waiting += 1
    return {
        "pnl_paise": money.u_to_paise(total_u),
        "open_trades": open_trades,
        "closed_trades": closed_trades,
        "fresh": waiting == 0,
        "waiting": waiting,
        "approximate": approximate,
    }


def _further(new: int, spoken: Any) -> bool:
    return spoken is None or new > int(spoken)


def judge(
    levels: Mapping[str, Any],
    figure: Mapping[str, Any],
    best_paise: int | None,
    spoken: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The levels the figure has reached and that may speak: ``[{"name", "level"}]``, ``level``
    in paise (per cent for "gave back"). Nothing on a figure that is not fresh. ``spoken`` is
    what each level was when it last spoke today (absent: it has not)."""
    if not figure.get("fresh"):
        return []
    spoken = spoken or {}
    pnl = int(figure["pnl_paise"])
    out = []
    loss = levels.get("loss_paise")
    if loss and pnl <= -int(loss) and _further(int(loss), spoken.get("loss")):
        out.append({"name": "loss", "level": int(loss)})
    profit = levels.get("profit_paise")
    if profit and pnl >= int(profit) and _further(int(profit), spoken.get("profit")):
        out.append({"name": "profit", "level": int(profit)})
    share, floor = levels.get("giveback_pct"), levels.get("giveback_floor_paise")
    if (
        share
        and floor
        and best_paise is not None
        and best_paise >= int(floor)
        and best_paise > 0
        and pnl * 100 <= best_paise * (100 - int(share))
        and _further(int(share), spoken.get("giveback"))
    ):
        out.append({"name": "giveback", "level": int(share)})
    return out


def new_day(day: int) -> dict[str, Any]:
    """The record of a day with nothing seen yet."""
    return {"day": day, "best": None, "worst": None, "last": None, "minute": None}


def minute_of(ms: int) -> int:
    """Minutes after IST midnight of an instant."""
    hour, minute, _ = money.ist_clock(ms)
    return hour * 60 + minute


def observe(state: Mapping[str, Any], figure: Mapping[str, Any], at_ms: int) -> dict[str, Any]:
    """The record after one more figure taken at ``at_ms``. Only a fresh figure moves the best,
    the worst and the minute's high and low; the last figure is kept either way."""
    out = dict(state)
    out["last"] = {**figure, "at_ms": at_ms}
    minute = minute_of(at_ms)
    bucket = state.get("minute")
    if bucket is None or bucket["minute"] != minute:
        bucket = {"minute": minute, "high": None, "low": None, "fresh": None}
    else:
        bucket = dict(bucket)
    if figure["fresh"]:
        point = [int(figure["pnl_paise"]), at_ms]
        if state.get("best") is None or point[0] > state["best"][0]:
            out["best"] = point
        if state.get("worst") is None or point[0] < state["worst"][0]:
            out["worst"] = point
        if bucket["high"] is None or point[0] > bucket["high"][0]:
            bucket["high"] = point
        if bucket["low"] is None or point[0] < bucket["low"][0]:
            bucket["low"] = point
        bucket["fresh"] = {**figure, "at_ms": at_ms}
        out["last_fresh"] = bucket["fresh"]
    out["minute"] = bucket
    return out


def minute_row(state: Mapping[str, Any], minute: int) -> dict[str, Any] | None:
    """The row of ``minute`` at its end, or None when the day has no figure yet. ``complete``
    says the last figure was fresh; an incomplete minute keeps the last fresh figure (the phone
    draws it as a gap, never as a zero)."""
    last = state.get("last")
    if last is None:
        return None
    bucket = state.get("minute")
    mine = bucket if bucket is not None and bucket["minute"] == minute else None
    kept = state.get("last_fresh")
    high = mine["high"] if mine else None
    low = mine["low"] if mine else None
    return {
        "minute": minute,
        "pnl_paise": int((kept or last)["pnl_paise"]),
        "open_trades": int(last["open_trades"]),
        "complete": bool(last["fresh"]),
        "high_paise": high[0] if high else None,
        "high_ms": high[1] if high else None,
        "low_paise": low[0] if low else None,
        "low_ms": low[1] if low else None,
    }


def extremes(rows: Iterable[Mapping[str, Any]]) -> tuple[list[int] | None, list[int] | None]:
    """The day's best and worst (``[paise, ms]``) from its kept minutes: what a restart reads
    back, so a level that spoke on the morning's best is judged on it again."""
    best = worst = None
    for row in rows:
        if row.get("high_paise") is not None and (best is None or row["high_paise"] > best[0]):
            best = [int(row["high_paise"]), int(row["high_ms"])]
        if row.get("low_paise") is not None and (worst is None or row["low_paise"] < worst[0]):
            worst = [int(row["low_paise"]), int(row["low_ms"])]
    return best, worst


def under_water_minutes(rows: Iterable[Mapping[str, Any]]) -> int:
    """How many kept minutes ended below zero on a fresh figure (the day report's line)."""
    return sum(1 for row in rows if row.get("complete") and int(row["pnl_paise"]) < 0)
