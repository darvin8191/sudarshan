"""The screener, for the assistant (M17.3, A3): the owner's screens and what each one matches.

The screener's own words and figures. A stock it could not judge is "not checked" with the
reason, never a miss, and a price is the one at the check, with the time of that check.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import fmt, ring, screenwords
from .answer import NotNow, reading
from .tools import now_ms, pick, today, tool

SHOWN = 25
STATUS_WORDS = {"active": "Active", "paused": "Paused", "stopped": "Stopped"}


def _screen_row(row: Mapping[str, Any], day: Mapping[str, Any]) -> dict[str, Any]:
    status = STATUS_WORDS.get(str(row.get("status")), None)
    reason = row.get("status_reason")
    return {
        "screen": row.get("name"),
        "is": f"{status}: {reason}" if status and reason else status,
        "looks at": row.get("where"),
        "matches now": fmt.quantity(row.get("matches")),
        "came in today": fmt.quantity(row.get("entered_today")),
        "went out today": fmt.quantity(day.get("exited")),
        "next": row.get("next_check"),
        "fills the list": row.get("target_name"),
        "alerts": row.get("alerts"),
        "alerts not looked at yet": fmt.quantity(row.get("unseen_alerts"))
        if row.get("unseen_alerts") else None,
    }  # fmt: skip


@tool("Screener: every screen")
def screener_list() -> dict[str, Any]:
    """The owner's screens: what each looks at, whether it is active, how many stocks match now
    and how many came in today, with the latest entries and exits. screener_results lists one
    screen's matches.
    """
    now, on = now_ms(), today()
    state = ring.ask("screener", "state") or {}
    day = ring.ask("screener", "today") or {}
    by_id = {row.get("id"): row for row in day.get("screens") or []}
    screens = state.get("screens") or []
    recent = [
        f"{fmt.when(item.get('at'), on)} {item.get('symbol')} "
        f"{'came into' if item.get('kind') == 'entered' else 'went out of'} {item.get('screen')}"
        for item in (day.get("recent") or [])[:10]
    ]
    return reading(
        "The owner's screens in SUDARSHAN's screener." + ("" if screens else " There are none."),
        now_ms=now,
        figures={
            "screener": (state.get("engine") or {}).get("line"),
            "latest today": recent,
        },
        rows=[_screen_row(row, by_id.get(row.get("id")) or {}) for row in screens[:SHOWN]],
        total=len(screens),
        hint="The Screener page in SUDARSHAN has them all.",
    )


def _screen(name: object) -> Mapping[str, Any]:
    screens = (ring.ask("screener", "state") or {}).get("screens") or []
    if not screens:
        raise NotNow("There are no screens in SUDARSHAN's screener yet.")
    found = screens[0] if len(screens) == 1 else pick(name, screens, lambda s: (s.get("name"),))
    if found is None:
        listed = ", ".join(str(s.get("name")) for s in screens[:30])
        raise NotNow(f"There is no one screen called that. The screens are: {listed}.")
    return found


def _match_row(row: Mapping[str, Any], on) -> dict[str, Any]:
    chip = row.get("chip") or {}
    return {
        "rank": row.get("rank"),
        "symbol": row.get("symbol"),
        "exchange": row.get("exchange"),
        "price at the check": fmt.rupees(row.get("ltp")),
        "change on the day": fmt.percent(row.get("change_pct"), signed=True),
        "why": row.get("values"),
        "from a candle still forming": "yes" if row.get("forming") else None,
        "in the list": " ".join(str(part) for part in (chip.get("text"), chip.get("note")) if part),
    }


@tool("Screener: what one screen matches")
def screener_results(screen: str, check: str = "") -> dict[str, Any]:
    """What one of the owner's screens matches at its last check, best ranked first, with the
    figures that made each one match, and the screen's conditions in words.

    Args:
        screen: The screen's name as screener_list gives it, or part of it.
        check: Left out, the last check. A time such as 10:45 for an earlier one of today.
    """
    now, on, found = now_ms(), today(), _screen(screen)
    answer = _at(found, check, on) if str(check or "").strip() else None
    if answer is None:
        answer = ring.ask("screener", "results", {"id": found["id"]}) or {}
    run, rows = answer.get("run") or {}, answer.get("rows") or []
    left = answer.get("not_checked") or {}
    figures = {
        "conditions": screenwords.conditions((found.get("spec") or {}).get("where")),
        "looks at": found.get("where"),
        "checked at": fmt.when(run.get("at"), on),
        "candle": run.get("candle"),
        "matches": fmt.quantity(len(rows)),
        "came in at this check": fmt.quantity(run.get("entered")),
        "went out at this check": fmt.quantity(run.get("exited")),
        "not checked": f"{fmt.count(int(left['count']), 'instrument')}: "
        f"{'; '.join(str(r) for r in left.get('reasons') or []) or 'no reason kept'}"
        if left.get("count") else None,
    }  # fmt: skip
    if not run:
        return reading(f"{found['name']} has not been checked yet.", now_ms=now, figures={
            "conditions": figures["conditions"], "looks at": figures["looks at"],
            "next": found.get("next_check")})  # fmt: skip
    return reading(
        f"{found['name']}, one of the owner's screens" + (" (no match)." if not rows else "."),
        now_ms=now,
        figures=figures,
        rows=[_match_row(row, on) for row in rows[:SHOWN]],
        total=len(rows),
        hint="The screen's page in SUDARSHAN has them all.",
        notes=[*(str(mark) for mark in run.get("marks") or []), run.get("alerts"),
               answer.get("ex_dates"), answer.get("values_note"),
               "A price here is the one at the check: get_quote has the price now."
               if rows else None],
    )  # fmt: skip


def _at(found: Mapping[str, Any], check: str, on) -> Mapping[str, Any]:
    """The check of today whose candle closed at the time asked for."""
    asked = str(check).strip().rjust(5, "0")
    runs = (ring.ask("screener", "runs", {"id": found["id"], "limit": 100}) or {}).get("runs") or []
    times = {fmt.when(run.get("at"), on): run for run in reversed(runs)}
    run = times.get(asked)
    if run is None:
        today_only = [at for at in times if at and len(at) == 5][-12:]
        raise NotNow(
            f"{found['name']} was not checked at {asked} today."
            + (f" Its last checks were at {', '.join(today_only)}." if today_only else "")
        )
    return ring.ask("screener", "run", {"id": run["id"]}) or {}
