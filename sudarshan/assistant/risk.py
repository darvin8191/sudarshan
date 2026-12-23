"""The risk layer's state, for the assistant (M17.3, A2): the kill switch, today's lock, the
owner's limits and what the layer has done.

Read inside this process (``sudarshan/guard``), as the Risk page reads it: no broker call, and
nothing that finishes or starts a step of the kill switch. The confirm phrase is never read out,
nor who turned the switch on by name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from sudarshan.guard import flag, killswitch
from sudarshan.guard import gate as risk_gate
from sudarshan.guard import store as risk_store
from utils.logging import get_logger

from . import fmt
from .answer import NotNow, reading
from .tools import now_ms, tool

logger = get_logger(__name__)

SHOWN = 15
STAGES = {
    flag.OFF: "off: no order is checked",
    flag.SANDBOX: "checks Sandbox orders only; Live orders pass unchecked",
    flag.ON: "checks Live and Sandbox orders",
}
PIPES = {"live": "Live", "sandbox": "Sandbox"}
SURFACES = {"app": "the app", "telegram": "Telegram", "api": "a script or an alert"}
UNREADABLE = "The risk settings could not be read just now. Try again in a minute."


def _at(moment: datetime | None, now: int) -> str | None:
    if moment is None:
        return None
    today = datetime.fromtimestamp(now / 1000, fmt.IST).date()
    return fmt.when(int(moment.timestamp() * 1000), today)


@tool("Risk: kill switch, limits and history")
def risk_state() -> dict[str, Any]:
    """The state of the owner's risk layer: whether the kill switch is on, whether today is locked
    by the daily loss limit, the limits he has set on orders, and what the layer last did.
    """
    now = now_ms()
    stage = flag.stage()
    try:
        settings = risk_store.STORE.settings()
        done = risk_store.STORE.history(SHOWN + 1)
    except Exception:
        logger.exception("The assistant could not read the risk settings")
        raise NotNow(UNREADABLE) from None
    held_to = {pipe: _held_to(settings, pipe) for pipe in PIPES}
    figures: dict[str, Any] = {
        "risk guard": STAGES[stage],
        "kill switch": _kill_switch(now),
        "daily loss limit": _each(held_to, lambda own: fmt.money(own.daily_loss_limit)),
        "price band around the market": _each(held_to, _band),
        "largest order": _each(held_to, _size),
        "burst of orders": f"new orders pause after {fmt.quantity(settings.burst_n)} in "
        f"{fmt.ratio(settings.burst_window_s, '1')} s" if settings.burst_on else "not set",
    }  # fmt: skip
    notes = []
    for pipe, named in PIPES.items():
        if not flag.covers(pipe):
            continue
        lock = risk_gate.GATE.day_lock(pipe)
        figures[f"new {named} orders today"] = (
            "allowed"
            if lock is None
            else f"locked since {_at(lock.at, now)}: {fmt.money(lock.figure, signed=True)} reached "
            f"the limit of {fmt.money(lock.loss_limit)}"
        )
        if (
            held_to[pipe].daily_loss_limit is not None
            and risk_gate.GATE.day_unchecked_left(pipe) is not None
        ):
            notes.append(f"The daily loss limit cannot be checked on {named} just now.")
    rows = [
        {
            "at": _at(row.at, now),
            "what": row.summary,
            "orders": PIPES.get(row.pipe or ""),
            "times": fmt.quantity(row.count) if row.count > 1 else None,
        }
        for row in done
    ]
    return reading(
        "SUDARSHAN's risk layer, newest first." + ("" if rows else " It has done nothing yet."),
        now_ms=now,
        figures=figures,
        rows=rows[:SHOWN],
        total=len(rows),
        at_least=len(rows) > SHOWN,
        hint="The Risk page in SUDARSHAN has the whole history.",
        notes=notes,
    )


def _held_to(settings: risk_store.RiskSettings, pipe: str) -> risk_store.RiskSettings:
    """The limits an order in ``pipe`` is held to. From v0.26.0 Live has its own (M5.14)."""
    own = getattr(settings, "for_pipe", None)
    return settings if own is None else own(pipe)


def _each(
    held_to: Mapping[str, risk_store.RiskSettings],
    written: Callable[[risk_store.RiskSettings], str | None],
) -> str:
    """One limit in words: once when Live and Sandbox have the same, else each beside its name."""
    said = {pipe: written(own) or "not set" for pipe, own in held_to.items()}
    if len(set(said.values())) == 1:
        return next(iter(said.values()))
    return ". ".join(f"{PIPES[pipe]}: {words}" for pipe, words in said.items())


def _kill_switch(now: int) -> str:
    state = risk_gate.GATE.state()
    if state is None:
        return "not known: the risk record could not be read"
    if not state.on:
        return "off"
    where = SURFACES.get(killswitch.public_state(state).get("surface") or "")
    since = _at(state.since, now)
    return "on, no new order goes out" + (
        f"; since {since}" + (f", turned on from {where}" if where else "") if since else ""
    )


def _band(settings: risk_store.RiskSettings) -> str | None:
    if not settings.band_on:
        return None
    return (
        f"options {fmt.percent(settings.band_opt_pct)}, never less than "
        f"{fmt.money(settings.band_opt_min_rs)}; futures {fmt.percent(settings.band_fut_pct)}; "
        f"shares {fmt.percent(settings.band_cash_pct)}"
        + ("; on both sides of the market" if settings.band_both_sides else "")
    )


def _size(settings: risk_store.RiskSettings) -> str | None:
    if not settings.size_on:
        return None
    return (
        f"{fmt.count(settings.max_lots_fo, 'lot')} in F&O, "
        f"{fmt.count(settings.max_qty_cash, 'share')} in cash"
    )
