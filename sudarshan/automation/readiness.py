"""What the owner reads before he sets a strategy to Live (C6, M12.11).

The page's step in front of "Set to Live" shows how the strategy did in the Sandbox (its alert
log), what is still missing for a sound decision, and what its orders will be. Everything here is a
read: it informs. What the server refuses is refused by ``control.set_mode`` alone, with the
sentences of its own, and this is no second gate: a missing thing never holds the button back.

One thing is not known here and is added by the page: whether the alert links are fenced (M12.2).
nginx answers for that, and only a request from outside says so (``fence.ts``).
"""

from __future__ import annotations

from typing import Any

from utils.logging import get_logger

from . import contract, control, flag, intake, rules, symbols, words
from . import model as m
from .desk import Desk
from .store import KEEP_DAYS, AutomationStore, shared

logger = get_logger(__name__)

DAY_MS = 86_400_000
#: An alert that sent nothing because of something to look at. "stopped" is the owner's own choice
#: and is not counted at all; "claimed" is being handled now, or is settled at the next alert.
REFUSED = (
    "late", "market_closed", "out_of_order", "not_mapped", "not_sized", "mode_refused", "capped",
    "order_refused", "bad_message",
)  # fmt: skip


def _since(strategy: m.Strategy, now_ms: int) -> tuple[int, str]:
    """From when a strategy's alerts say something about what it would send now, and why then."""
    since, why = strategy.created_ms, "made"
    if strategy.set_ms and strategy.set_ms > strategy.created_ms:
        since, why = strategy.set_ms, "changed"
    kept = now_ms - KEEP_DAYS * DAY_MS
    return (kept, "log") if kept > since else (since, why)


def record(strategy: m.Strategy, store: AutomationStore, now_ms: int) -> dict[str, Any]:
    """The strategy's Sandbox record (contract.RECORD), and its refusals by verdict."""
    since, why = _since(strategy, now_ms)
    counted = store.record(strategy.id, since)
    verdicts = counted["verdicts"]
    refusals = {verdict: verdicts[verdict] for verdict in REFUSED if verdicts.get(verdict)}
    return {
        "since_ms": since,
        "since": why,
        "alerts": sum(verdicts.values()),
        "days": counted["days"],
        "sent": verdicts.get("sent", 0),
        "exits": counted["exits"],
        "nothing": verdicts.get("no_action", 0),
        "not_confirmed": verdicts.get("not_confirmed", 0) + verdicts.get("claimed", 0),
        "refused": sum(refusals.values()),
        "refusals": refusals,
    }


def _lot(strategy: m.Strategy, desk: Desk) -> tuple[str | None, int | None]:
    """The contract an entry would take now and its lot size, or ``(None, None)`` when today's
    list cannot say. An option's strike depends on a price: none is asked here, and the lot size is
    the same at every strike of an expiry, so the middle of the list stands in for the price."""
    now_ms, indices = int(desk.now() * 1000), desk.indices()
    try:
        price = None
        if strategy.kind == m.OPTION:
            what, where = strategy.underlying, strategy.exchange
            listed = desk.option_expiries(what, where)
            strikes = desk.strikes(what, listed[0], where) if listed else []
            if not strikes:
                return None, None
            price = strikes[len(strikes) // 2]
        found = intake.resolve(strategy, desk, now_ms, indices, entering=False, price=price)
        if isinstance(found, symbols.Unmapped):
            return None, None
        lot = desk.lot_size(found.exchange, found.symbol) if found.expiry else 1
        return found.symbol, lot
    except Exception:
        logger.exception("Automation: the contract a strategy trades could not be read")
        return None, None


def checks(strategy: m.Strategy, state: m.State, did: dict[str, Any], desk: Desk) -> list[dict]:
    """What a sound decision looks at, what is missing first (contract.LIVE_CHECK)."""
    name, option = strategy.name, strategy.kind == m.OPTION
    found = [
        ("days", did["days"] >= rules.SOUND_DAYS, words.ready_days(did["days"], option)),
        ("exits", did["exits"] > 0, words.ready_exits(did["exits"])),
        ("refused", did["refused"] == 0, words.ready_refused(did["refusals"])),
    ]
    if did["not_confirmed"]:
        found.append(("not_confirmed", False, words.ready_not_confirmed(did["not_confirmed"])))
    if flag.stage() != flag.ON:
        found.append(("stage", False, words.LIVE_WAITS_FOR_STAGE))
    guarded = desk.guard_stage() == "on"
    found.append(("guard", guarded, words.ready_guard(guarded)))
    # In the way today, and said only then.
    if state.held_symbol:
        held = words.holds_position(name, state.held_symbol, state.held_side or "", strategy.mode)
        found.append(("held", False, held))
    if desk.kill_switch_on():
        found.append(("kill_switch", False, words.READY_KILL_SWITCH))
    if desk.app_in_analyze():
        found.append(("analyze", False, words.READY_ANALYZE))
    api_key = desk.api_key()
    # True: orders wait for a tap in the Action Center. None: the order mode could not be read
    # (a desk that can say so does), and every alert is refused until it can.
    held = desk.semi_auto(api_key) if api_key else False
    if held:
        found.append(("semi_auto", False, words.READY_SEMI_AUTO))
    elif held is None:
        found.append(("mode_unread", False, words.READY_MODE_UNREAD))
    listed = [{"key": key, "ok": bool(ok), "sentence": said} for key, ok, said in found]
    return sorted(listed, key=lambda check: check["ok"])  # stable: the order above within each


def read(
    strategy_id: int, *, desk: Desk | None = None, store: AutomationStore | None = None
) -> dict[str, Any] | None:
    """The step's one read (contract.ANSWERS["RecordAnswer"]), or ``None`` for no such strategy."""
    desk, store = desk or Desk(), store or shared()
    both = store.both(strategy_id)
    if both is None:
        return None
    strategy, state = both
    now_ms = int(desk.now() * 1000)
    state, _note = control.held_today(strategy, state, now_ms)
    did = record(strategy, store, now_ms)
    blocked = control.live_gate(desk)
    symbol, lot = _lot(strategy, desk)
    return {
        "status": "success",
        "record": {key: did[key] for key in contract.RECORD},
        "checks": checks(strategy, state, did, desk),
        "orders": [
            *words.live_orders(strategy, symbol, lot),
            words.live_next(strategy.name, strategy.state),
        ],
        "live_allowed": blocked is None,
        "live_blocked_why": blocked,
    }
