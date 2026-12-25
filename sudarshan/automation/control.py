"""The owner's switch for one strategy, and its link (M12.1). ORDER PATH: the switch decides
whether an alert's order goes.

Every change here takes the strategy's lock, the one an alert holds from its claim to its order's
answer. So an alert is either applied whole before a stop, or sees the stop; and an alert on a
link that was replaced is either applied before the new link is handed out, or is nobody's. Under
gthread the wait for the lock is bounded, and the answer says an alert is being handled; under
eventlet and the development server it waits, as the smart order's own lock does.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from utils import runtime
from utils.keyed_locks import LockBusy
from utils.logging import get_logger

from . import contract, flag, messages, rules, symbols, words
from . import model as m
from .desk import Desk
from .intake import LOCK_WAIT_S, LOCKS, local_sender_seen_ms, settle
from .store import AutomationStore, Conflict, Missing, Taken, shared

logger = get_logger(__name__)

BUSY = "An alert of this strategy is being handled right now. Try again in a few seconds."


class Refused(Exception):
    """The change was not made. ``str()`` is the sentence the owner reads; ``status`` is how the
    route answers (never shown)."""

    def __init__(self, sentence: str, status: int = 409):
        super().__init__(sentence)
        self.status = status


def _held(strategy_id: int):
    wait = LOCK_WAIT_S if runtime.gthread_active() else None
    return LOCKS.hold(strategy_id, timeout=wait)


def _said(desk: Desk, strategy: m.Strategy, sentence: str, reason: str, **more: Any) -> None:
    desk.emit(
        {
            "kind": "strategy",
            "strategy_id": strategy.id,
            "name": strategy.name,
            "state": strategy.state,
            "mode": strategy.mode,
            "sentence": sentence,
            "at_ms": int(desk.now() * 1000),
            **more,
        }
    )
    try:
        desk.tell(strategy.id, reason, sentence)
    except Exception:
        logger.exception("Automation: a notice could not be queued")


def _write(strategy_id: int, change, store: AutomationStore) -> m.Strategy:
    try:
        with _held(strategy_id):
            return change()
    except LockBusy as busy:
        raise Refused(BUSY, 409) from busy
    except Missing as gone:
        raise Refused(words.NOT_FOUND, 404) from gone
    except Conflict as moved:
        raise Refused(words.CHANGED_ELSEWHERE, 409) from moved


def live_gate(desk: Desk) -> str | None:
    """Why a strategy cannot be Live now, or ``None``."""
    if flag.stage() != flag.ON:
        return words.LIVE_WAITS_FOR_STAGE
    if desk.guard_stage() != "on":
        return words.LIVE_WAITS_FOR_GUARD
    return None


#: The state's values once an intraday note of an earlier day is cleared (as intake.plan does).
_DAY_ENDED = {
    "held_exchange": None,
    "held_symbol": None,
    "held_side": None,
    "held_since_ms": None,
    "last_target": 0,
    **rules.NOTHING_UNSENT,
}


def held_today(strategy: m.Strategy, state: m.State, now_ms: int) -> tuple[m.State, str | None]:
    """The state as a reader should see it now, and what to say when a note was read as ended.

    The date rule is the intake's own (``symbols.day_ended``): an intraday position does not
    outlive its session, so from the next India date its note names nothing held. The intake
    clears the note at the day's first alert; until then every read says the same thing the
    alert will. Nothing is written here."""
    today = symbols.india_date(now_ms)
    if not state.held_symbol or not symbols.day_ended(
        strategy.product, state.held_since_ms, today
    ):
        return state, None
    yesterday = symbols.india_date((state.held_since_ms or 0) + 86_400_000) == today
    note = words.day_closed(state.held_symbol, yesterday)
    return replace(state, **_DAY_ENDED), note


def unsent_note(strategy: m.Strategy, state: m.State, now_ms: int) -> str | None:
    """What the owner still has to do for an alert that came while the market was closed: said
    while the position it did not close, or turn, is still held. ``None`` when there is none."""
    points = rules.held_points(strategy, state)
    if points == 0 or state.unsent_target is None or state.unsent_target == points:
        return None
    return words.unsent(
        strategy.name, state.unsent_target, state.unsent_ms or now_ms, now_ms,
        state.held_symbol or "", state.held_side or m.LONG, intraday=strategy.product == "MIS",
    )  # fmt: skip


def _state_today(strategy: m.Strategy, state: m.State, desk: Desk, store) -> m.State:
    """For a change made holding the strategy's lock: a note the date rule has ended is cleared
    in the store first, exactly as the day's first alert would clear it, so the change is judged
    on what the page shows and a later edit of the product cannot bring the note back."""
    seen, note = held_today(strategy, state, int(desk.now() * 1000))
    if note is not None:
        store.write_state(strategy.id, dict(_DAY_ENDED))
    return seen


def _taken(name: str, taken: Taken) -> Refused:
    return Refused(words.contract_taken(name, taken.other or "another strategy"))


def switch(
    strategy_id: int,
    version: int | None,
    state: str,
    surface: str,
    *,
    phrase: object = None,
    desk: Desk | None = None,
    store: AutomationStore | None = None,
) -> m.Strategy:
    """Active, stopped for new entries, or Stopped. Holding the strategy's lock.

    Making a strategy Active (or leaving it to its exits) claims its contract and product in its
    mode: the claim is one write against a unique index, so of two strategies started together on
    one contract exactly one is Active, and the other is refused with a sentence. Starting a Live
    strategy needs automation and the risk guard both at ``on``, and the owner's confirm phrase;
    stopping never needs anything.
    """
    if state not in m.STATES:
        raise Refused("Choose Active or Stopped.", 400)
    desk, store = desk or Desk(), store or shared()
    why = None if state == m.ACTIVE else f"by you, from {surface}"

    def change() -> m.Strategy:
        before = store.strategy(strategy_id)
        if before is None:
            raise Missing(strategy_id)
        if state == m.ACTIVE and before.mode == m.LIVE:
            blocked = live_gate(desk)
            if blocked:
                raise Refused(blocked)
            if not desk.phrase_ok(phrase, f"start {before.name} Live", surface):
                raise Refused(words.WRONG_PHRASE, 400)
        try:
            changed = store.set_state(strategy_id, version, state, why)
        except Taken as taken:
            raise _taken(before.name, taken) from taken
        if state == m.ACTIVE and before.state != m.ACTIVE:
            # Stop and Start: the strategy begins again, and no earlier alert's time decides
            # which alert is out of order.
            store.clear_mark(strategy_id)
        return changed

    changed = _write(strategy_id, change, store)
    _said(desk, changed, words.switched(changed.name, state, surface), "switched")
    return changed


def set_mode(
    strategy_id: int,
    version: int,
    mode: str,
    surface: str,
    *,
    phrase: object = None,
    desk: Desk | None = None,
    store: AutomationStore | None = None,
) -> m.Strategy:
    """Sandbox or Live for one strategy. Holding the strategy's lock.

    Live needs automation at ``on``, the risk guard at ``on`` and the confirm phrase. A strategy
    holding a position cannot change its mode: it closes the position where it opened it.
    """
    if mode not in m.MODES:
        raise Refused("Choose Sandbox or Live.", 400)
    desk, store = desk or Desk(), store or shared()

    def change() -> m.Strategy:
        both = store.both(strategy_id)
        if both is None:
            raise Missing(strategy_id)
        before, state = both
        if before.mode == mode:
            return before
        state = _state_today(before, state, desk, store)
        if state.held_symbol:
            raise Refused(
                words.holds_position(
                    before.name, state.held_symbol, state.held_side or "", before.mode
                )
            )
        if mode == m.LIVE:
            blocked = live_gate(desk)
            if blocked:
                raise Refused(blocked)
            if not desk.phrase_ok(phrase, f"set {before.name} to Live", surface):
                raise Refused(words.WRONG_PHRASE, 400)
        try:
            return store.set_mode(strategy_id, version, mode)
        except Taken as taken:
            raise _taken(before.name, taken) from taken

    changed = _write(strategy_id, change, store)
    _said(desk, changed, words.mode_changed(changed.name, mode, surface), "mode")
    return changed


def create(
    form: dict[str, Any], *, desk: Desk | None = None, store: AutomationStore | None = None
) -> tuple[m.Strategy, str]:
    """A new strategy, Sandbox and Stopped, and its link's token (given once)."""
    desk, store = desk or Desk(), store or shared()
    try:
        columns = contract.clean(form)
        if store.count() >= contract.STRATEGIES_MOST:
            raise contract.Refused(
                f"You can have at most {contract.STRATEGIES_MOST} strategies. Delete one you no "
                "longer use first: Edit, then Delete."
            )
        return store.create(columns)
    except contract.Refused as refused:
        raise Refused(str(refused), 400) from refused


def update(
    strategy_id: int,
    version: int,
    changes: dict[str, Any],
    *,
    desk: Desk | None = None,
    store: AutomationStore | None = None,
) -> m.Strategy:
    """An edit. While the strategy holds a position only its name and its limits may change:
    what it trades, its product and its size decide which position its exit closes."""
    desk, store = desk or Desk(), store or shared()
    if not isinstance(changes, dict) or not changes:
        raise Refused("Nothing was changed.", 400)

    def change() -> m.Strategy:
        both = store.both(strategy_id)
        if both is None:
            raise Missing(strategy_id)
        before, state = both
        try:
            unknown = set(changes) - contract.EDITABLE
            if unknown:
                raise contract.Refused("The strategy has a setting this release does not know.")
            columns = contract.clean({**contract.form_of(before), **changes})
        except contract.Refused as refused:
            raise Refused(str(refused), 400) from refused
        moved = {k for k, v in columns.items() if getattr(before, k) != v}
        if moved - contract.HELD_EDITABLE:
            state = _state_today(before, state, desk, store)
        if state.held_symbol and moved - contract.HELD_EDITABLE:
            raise Refused(
                words.holds_position(
                    before.name, state.held_symbol, state.held_side or "", before.mode
                )
            )
        if not moved:
            return before
        values = {k: columns[k] for k in moved}
        if moved - contract.HELD_EDITABLE:
            values["set_ms"] = int(desk.now() * 1000)  # its record starts again (readiness.py)
        try:
            return store.update(strategy_id, version, values)
        except Taken as taken:
            raise _taken(before.name, taken) from taken
        except contract.Refused as refused:
            raise Refused(str(refused), 400) from refused

    return _write(strategy_id, change, store)


def _may_still_fill(name: str, sent: list[dict[str, Any]], desk: Desk) -> str | None:
    """Why the orders a strategy sent today hold it back, or ``None`` when every one has ended. Each
    is looked up in the book it went to: the strategy's mode may have changed since."""
    api_key = desk.api_key()
    for mode in m.MODES:
        contracts = {entry["order_id"]: entry["symbol"] for entry in sent if entry["mode"] == mode}
        if not contracts:
            continue
        known = api_key and None not in contracts  # None: its answer was not confirmed
        working = desk.orders_working(list(contracts), api_key, mode != m.LIVE) if known else None
        if working is None:
            return words.delete_unsure(name, contracts.get(None) or list(contracts.values())[-1])
        if working:
            return words.delete_working(name, contracts[working[0]])
    return None


def _in_the_way(
    strategy: m.Strategy, state: m.State, desk: Desk, store: AutomationStore
) -> str | None:
    """Why a strategy cannot be deleted now, or ``None``: the position its note names is open, or an
    order it sent today may still open one, whatever the note says (an exit alert that found nothing
    to close clears the note while the entry still rests). The book decides, not the note: a position
    closed by hand stays on the note until the next alert."""
    name = strategy.name
    if state.held_symbol:
        api_key, quantity = desk.api_key(), None
        if api_key:
            quantity = desk.held_quantity(
                state.held_exchange, state.held_symbol, strategy.product, api_key,
                strategy.mode != m.LIVE,
            )  # fmt: skip
        if quantity is None:
            return words.delete_unread(name)
        if quantity:
            side = state.held_side or ""
            return words.delete_holds(name, state.held_symbol, side, strategy.mode)
    now_ms = int(desk.now() * 1000)
    today = symbols.india_date(now_ms)
    # An order ends with its day, so nothing of an earlier one can still fill.
    sent = [
        entry
        for entry in store.entries_since(strategy.id, now_ms - 86_400_000)
        if symbols.india_date(entry["received_ms"]) == today
    ]
    return _may_still_fill(name, sent, desk)


def delete(
    strategy_id: int,
    version: int,
    surface: str,
    *,
    desk: Desk | None = None,
    store: AutomationStore | None = None,
) -> str:
    """Take a strategy away for good, and return what the owner reads. Holding its lock.

    An alert being handled finishes first, and is then seen here; one that waited for the lock finds
    a link nobody holds. Refused while the strategy holds a position, while an order it sent today
    can still fill, and while either is not known: with the strategy gone, no alert would ever close
    that position. Its alert log is kept.
    """
    desk, store = desk or Desk(), store or shared()

    def change() -> m.Strategy:
        before = store.strategy(strategy_id)
        if before is None:
            raise Missing(strategy_id)
        # An answer that was never written is settled from the books first, as the next alert would.
        if settle(strategy_id, desk, store, before):
            raise Refused(words.delete_unread(before.name))
        state = _state_today(before, store.state(strategy_id), desk, store)
        why = _in_the_way(before, state, desk, store)
        if why:
            raise Refused(why)
        store.delete(strategy_id, version, int(desk.now() * 1000))
        return replace(before, state=m.STOPPED)

    gone = _write(strategy_id, change, store)
    said = words.deleted(gone.name)
    _said(desk, gone, f"{said} Changed from {surface}.", "deleted")
    return said


CLAIMED_STALE_MS = 180_000


def alert_line(row: dict[str, Any], name: str, now_ms: int) -> dict[str, Any]:
    """An alert's line for the page. A line still ``claimed`` minutes later was being handled
    when the server stopped, or its answer could not be written (it then carries its own
    sentence): its order is not confirmed, until the next alert settles it from the books."""
    line = {key: row.get(key) for key in contract.ALERT}
    if line["verdict"] == "claimed" and (
        line["sentence"] or now_ms - (line["received_ms"] or 0) > CLAIMED_STALE_MS
    ):
        line["verdict"] = "not_confirmed"
        line["sentence"] = line["sentence"] or words.interrupted(name)
    return line


def view(
    strategy: m.Strategy, store: AutomationStore, now_ms: int, trading=None, book=None
) -> dict[str, Any]:
    """One strategy as the page reads it (contract.STRATEGY). Never a token or its hash.

    ``trading`` says whether the market traded on a date; with it, an Active strategy that has
    had no alert since it last heard one (or since it was started) carries the trading days gone.
    ``book`` reads the held contract's row in the book of the strategy's mode (``Desk.held_book``,
    GA10.4); asked only while something is held, and only reads.
    """
    state, held_note = held_today(strategy, store.state(strategy.id), now_ms)
    last = store.last_alert(strategy.id)
    quiet = 0
    if trading is not None and strategy.state == m.ACTIVE:
        heard = (last or {}).get("received_ms") or strategy.updated_ms or strategy.created_ms
        if heard:
            quiet = rules.quiet_days(symbols.india_date(heard), symbols.india_date(now_ms), trading)
    out = {key: getattr(strategy, key) for key in contract.STRATEGY if hasattr(strategy, key)}
    out.update(
        trades=words.trades(strategy),
        last_target=state.last_target,
        held_exchange=state.held_exchange,
        held_symbol=state.held_symbol,
        held_side=state.held_side,
        held_since_ms=state.held_since_ms,
        held_note=held_note,
        alerts_today=state.alerts_today,
        last_alert=alert_line(last, strategy.name, now_ms) if last else None,
        quiet_days=quiet,
        held_book=None,
        unsent_note=unsent_note(strategy, state, now_ms),
    )
    if book is not None and state.held_symbol and state.held_exchange:
        row = book(strategy.mode, state.held_exchange, state.held_symbol, strategy.product)
        out["held_book"] = row
        if row is not None and row["quantity"] == 0:
            out["unsent_note"] = None  # closed since, by hand: nothing is left to do
    return out


#: The India date the alert log was last pruned on, by this process. In memory: a restart
#: prunes once more, which costs one small delete.
_pruned_on: dict[int, str] = {}


def _prune_once_a_day(store: AutomationStore, now_ms: int) -> None:
    """The alert log keeps 90 days and at most 20,000 lines a strategy. It is pruned from the
    owner's own page read, once a day, never from an alert's request and never by a timer inside
    the app. A failure costs nothing: the page is read as before and tomorrow tries again."""
    day = symbols.india_date(now_ms)
    if _pruned_on.get(id(store)) == day:
        return
    _pruned_on.clear()
    _pruned_on[id(store)] = day
    try:
        gone = store.prune(now_ms)
        if gone:
            logger.info(f"Automation: {gone} old alert lines were removed")
    except Exception:
        logger.exception("Automation: the alert log could not be pruned")


def listing(*, desk: Desk | None = None, store: AutomationStore | None = None) -> dict[str, Any]:
    """Everything the page's first read needs (contract.ANSWERS["ListAnswer"])."""
    desk, store = desk or Desk(), store or shared()
    now_ms = int(desk.now() * 1000)
    _prune_once_a_day(store, now_ms)
    stage = flag.stage()
    blocked = live_gate(desk)
    notes = []
    if now_ms - local_sender_seen_ms() < 86_400_000 and local_sender_seen_ms():
        notes.append(words.SENDER_HIDDEN)
    if desk.sender_banned():
        notes.append(words.SENDER_BANNED)
    return {
        "status": "success",
        "stage": stage,
        "stage_words": words.STAGE_WORDS[stage],
        "live_allowed": blocked is None,
        "live_blocked_why": blocked,
        "kill_switch_on": desk.kill_switch_on(),
        "notes": notes,
        "strategies": [
            view(strategy, store, now_ms, desk.trading_day, desk.held_book)
            for strategy in store.strategies()
        ],
        "deleted": store.deleted(),
    }


def created(
    strategy: m.Strategy, token: str, store: AutomationStore, now_ms: int
) -> dict[str, Any]:
    """The answer that carries a link's token: the only one that ever does."""
    return {
        "status": "success",
        "strategy": view(strategy, store, now_ms),
        "token": token,
        "link_path": f"{contract.PUBLIC_PREFIX}/{token}",
        "messages": messages.for_strategy(strategy),
    }


def new_link(
    strategy_id: int,
    version: int,
    surface: str,
    *,
    desk: Desk | None = None,
    store: AutomationStore | None = None,
) -> tuple[m.Strategy, str]:
    """A new link for the strategy. When this returns, the old one is nobody's: an alert on it
    that was already being handled finished first, and no later one is applied."""
    desk, store = desk or Desk(), store or shared()
    made: list[str] = []

    def change() -> m.Strategy:
        strategy, token = store.replace_token(strategy_id, version)
        made.append(token)
        store.clear_mark(strategy_id)  # a new link starts the order of alerts again
        return strategy

    changed = _write(strategy_id, change, store)
    _said(desk, changed, words.new_link(changed.name, surface), "new_link")
    return changed, made[0]
