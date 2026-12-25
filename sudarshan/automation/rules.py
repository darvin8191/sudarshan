"""Whether one alert may become an order (M12.1). Pure: no I/O, no clock, no logging.

``decide`` is asked twice for an alert: once before the strategy's lock, to learn whether to wait
for a sibling, and once holding it, on rows read again under the lock. Only the second answer
counts. ``pipe`` says where a strategy's order goes, or why it goes nowhere; it never reads the
app's mode itself, the caller passes it.

The rules, in order:

1. repeat        the alert's claim is already there: nothing is sent.
2. out of order  it fired before the newest alert applied: nothing, an exit included (an old exit
                 must not close a newer entry). The mark it is judged against never runs more than
                 5 s ahead of the server's clock (``mark_of``), and one read further ahead counts
                 as unset.
3. stopped       a Stopped strategy sends nothing; one stopped for new entries lets only a flat
                 target through.
4. capped        the day's alerts are used up: the strategy takes no new entries today, and only a
                 flat target goes on.
5. late          older than the strategy's window, or dated more than 5 s ahead of this server: a
                 target that opens, adds or reverses is refused; a flat target goes on.
6. chain         the alert says where the strategy was before it, and that differs from what was
                 last applied (and from the last alert refused because the market was closed, which
                 the owner was told of): a fresh alert waits for its sibling; if none comes it is
                 applied and the gap is said.

Before any of them the direction filter reads a target the strategy does not trade as flat (a
long-only strategy reads short as flat), so an exit is never refused as an entry.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import flag
from . import model as m

FUTURE_SLACK_S = 5
#: From this many trading days without an alert, an Active strategy's card says so: a halted or
#: expired TradingView alert looks exactly like a quiet strategy.
QUIET_DAYS = 3
#: Days with an order in the Sandbox before Live is a sound decision (the owner's own plan).
SOUND_DAYS = 3
CHAIN_WAIT_S = 1.5
CHAIN_STEP_S = 0.1
#: The state's values once no refused alert stands against what the strategy holds.
NOTHING_UNSENT: dict[str, object] = {"unsent_target": None, "unsent_ms": None}


@dataclass(frozen=True)
class Decision:
    """``verdict`` None means go on to the order. ``target`` is +1, 0 or -1 after the direction
    filter."""

    verdict: str | None
    target: int
    wait: bool = False  # ask again in a moment: a sibling alert may be on its way
    late_s: int | None = None  # how late it was, when it was late (negative: dated ahead)
    gap: bool = False  # an earlier alert did not arrive; this one was applied
    capped_now: bool = False  # the cap is reached: the strategy takes no new entries today
    tell_stopped: bool = False  # the first ignored alert of the day for a stopped strategy


def target_of(strategy: m.Strategy, alert: m.Alert) -> int:
    """Where the alert points for this strategy: a side it does not trade is flat."""
    target = alert.target
    if (strategy.direction == m.LONG and target < 0) or (
        strategy.direction == m.SHORT and target > 0
    ):
        return 0
    return target


def decide(
    strategy: m.Strategy,
    state: m.State,
    alert: m.Alert,
    now_s: float,
    day: str,
    *,
    claimed: bool = False,
    waited: bool = False,
) -> Decision:
    """The verdict for one alert. ``day`` is today's date in India; ``claimed`` says the alert's
    claim is already written; ``waited`` that the wait for a sibling is over (or not allowed)."""
    target = target_of(strategy, alert)
    if claimed:
        return Decision("repeat", target)
    mark = state.last_fired_s
    if mark is not None and mark > now_s + FUTURE_SLACK_S:
        # A mark ahead of this server's clock is no mark: an alert's own time is never trusted
        # ahead of now, or one wrongly dated alert would refuse every later one, exits included.
        mark = None
    if mark is not None and alert.fired_s < mark:
        return Decision("out_of_order", target)
    if strategy.state == m.STOPPED or (strategy.state == m.EXITS_ONLY and target != 0):
        return Decision("stopped", target, tell_stopped=state.told_stopped_day != day)
    capped = state.alerts_on(day) >= strategy.max_alerts_day
    if capped and target != 0:
        return Decision("capped", target, capped_now=strategy.state == m.ACTIVE)
    age = int(now_s) - alert.fired_s
    late = age > strategy.max_age_s or -age > FUTURE_SLACK_S
    if late and target != 0:
        return Decision("late", target, late_s=age)
    before = alert.before_target
    gap = before is not None and before not in (state.last_target, state.unsent_target)
    if gap and not late and not waited:
        return Decision(None, target, wait=True)
    # A sibling fired in the same second was applied just before this one: TradingView does not
    # say what "before" holds when two orders fill on one bar, so that is not called a gap.
    said_gap = gap and state.last_fired_s != alert.fired_s
    return Decision(
        None,
        target,
        late_s=age if late else None,
        gap=said_gap,
        capped_now=capped and strategy.state == m.ACTIVE,
    )


def held_points(strategy: m.Strategy, state: m.State) -> int:
    """The way what the strategy holds points on its chart: +1, -1, or 0 for nothing held. An
    option strategy only buys, so its put is held long and points short."""
    if not state.held_symbol:
        return 0
    if strategy.kind == m.OPTION:
        return -1 if state.held_symbol.endswith("PE") else 1
    return -1 if state.held_side == m.SHORT else 1


def moments(alert: m.Alert, now_ms: int) -> tuple[int, ...]:
    """The moments an alert's exchange may be open at: the server's clock, and the alert's own
    second when that is up to ``FUTURE_SLACK_S`` ahead of it. TradingView's clock may run a little
    ahead: an alert of the day's first tick, fired at 09:15:00, is not before the open because
    this server still says 09:14:59."""
    fired_ms = alert.fired_s * 1000
    if now_ms < fired_ms <= now_ms + FUTURE_SLACK_S * 1000:
        return now_ms, fired_ms
    return (now_ms,)


#: Why an order goes nowhere although the alert itself was in order.
SANDBOX_ONLY, GUARD_NOT_ON, APP_IN_ANALYZE, SEMI_AUTO, MODE_UNREAD = (
    "sandbox_only",
    "guard_not_on",
    "app_in_analyze",
    "semi_auto",
    "mode_unread",
)


def pipe(
    stage: str, guard_stage: str, mode: str, app_in_analyze: bool, target: int
) -> tuple[bool | None, str | None]:
    """Where a strategy's order goes: (analyze, None), or (None, why) when it is sent nowhere.

    ``analyze`` True is the sandbox, False is Upstox. The pipe is the strategy's own: a Sandbox
    strategy goes to the sandbox whatever the app's mode, and a Live strategy's exit goes to
    Upstox even while the app is in Analyze mode, because a strategy closes its position where it
    opened it. Nothing here ever turns a Live strategy's order into a sandbox order: that would
    answer success while the real position stayed open.
    """
    if stage not in (flag.SANDBOX, flag.ON):
        return None, "off"
    if mode != m.LIVE:
        return True, None
    if stage != flag.ON:
        return (
            None,
            SANDBOX_ONLY,
        )  # no Live order leaves this server at this stage, an exit included
    if target != 0 and guard_stage != "on":
        return None, GUARD_NOT_ON
    if target != 0 and app_in_analyze:
        return None, APP_IN_ANALYZE
    return False, None


SENT, NO_ACTION, ORDER_REFUSED, NOT_CONFIRMED = (
    "sent",
    "no_action",
    "order_refused",
    "not_confirmed",
)


#: The Upstox module's own words for a size-0 order that found the position flat
#: (broker/upstox/api/order_api.py), as the Live service passes them on.
_NOTHING_TO_CLOSE = "no open position found. not placing exit order."


def read_answer(success: bool, response: object, status: int) -> tuple[str, bool, bool]:
    """What the smart order's answer means: (verdict, flat_found, cut).

    ``flat_found`` is True when the answer says there was no position to close. ``cut`` is True
    when an order went but the risk gate cut a reversal to its exit (the kill switch is on, or
    the day's loss limit is reached): the position is flat, not on the other side, and the
    answer's own sentence says so. Anything that is not a clear refusal (a 4xx before the send)
    and not a clear success reads as not confirmed: it may have reached the broker.
    """
    body = response if isinstance(response, dict) else {}
    message = str(body.get("message") or "").lower()
    if success:
        if body.get("orderid"):
            # The sandbox passes the gate's note on as ``risk_note``; the Live service puts it in
            # ``message``, which a placed order carries for no other reason.
            return SENT, False, bool(body.get("risk_note") or body.get("message"))
        if "no open position" in message or "no openposition" in message:
            return NO_ACTION, True, False
        if "no action" in message or "already matched" in message:
            return NO_ACTION, False, False
        return NOT_CONFIRMED, False, False
    if message == _NOTHING_TO_CLOSE and status != 502 and not body.get("not_confirmed"):
        # The Live service answers an exit that found the position flat as a failure with no
        # order (the sandbox answers the same words as a success). Nothing was sent, and there
        # was nothing to close: read as the sandbox's answer is, never as "not confirmed".
        return NO_ACTION, True, False
    if isinstance(status, int) and 400 <= status < 500 and not body.get("not_confirmed"):
        return ORDER_REFUSED, False, False
    return NOT_CONFIRMED, False, False


def mark_of(alert: m.Alert, now_ms: int) -> int:
    """The order mark an applied alert leaves (``auto_state.last_fired_s``): the second it fired,
    and never later than the server's own clock plus the slack ``decide`` allows.

    An alert up to ``FUTURE_SLACK_S`` ahead keeps its own time: TradingView's clock may run a few
    seconds ahead of this server's, and an alert that fired before it must still read as out of
    order (clamped to now, an older exit would close the newer entry). An alert dated further
    ahead (a wrong time in the alert message, or anyone holding the link) is stored as now, so
    the alerts after it are judged against a time that has passed, from the next second on."""
    return clamp_mark(alert.fired_s, now_ms)


def clamp_mark(fired_s: int, now_ms: int) -> int:
    """``mark_of`` for a fire time read from a row."""
    now_s = now_ms // 1000
    return fired_s if fired_s <= now_s + FUTURE_SLACK_S else now_s


def state_after(
    verdict: str,
    flat_found: bool,
    target: int,
    alert: m.Alert,
    exchange: str,
    symbol: str,
    now_ms: int,
    state: m.State | None = None,
    bought: bool = False,
) -> dict[str, object]:
    """The state's new values once an order's answer is in. Empty when nothing was sent: the state
    moves on only when an order went or may have gone.

    The held contract is set when an entry went or may have gone, cleared when an exit answered
    success or found nothing to close, and kept when an exit is not confirmed. ``bought`` says
    the strategy only buys (an option strategy): what it holds is long whichever way it points.
    """
    if verdict not in m.MOVED:
        return {}
    values: dict[str, object] = {
        "last_target": target,
        "last_fired_s": mark_of(alert, now_ms),
        **NOTHING_UNSENT,
    }
    if target == 0:
        if verdict != NOT_CONFIRMED:
            values.update(held_exchange=None, held_symbol=None, held_side=None, held_since_ms=None)
        return values
    side = m.LONG if target > 0 or bought else m.SHORT
    same = state is not None and (state.held_symbol, state.held_side) == (symbol, side)
    values.update(
        held_exchange=exchange,
        held_symbol=symbol,
        held_side=side,
        held_since_ms=state.held_since_ms if same else now_ms,
    )
    return values


@dataclass(frozen=True)
class Books:
    """What the account holds of the contracts an unsettled alert can have touched.

    ``named`` is the (exchange, symbol) the alert's row names: the contract it ends in. ``held``
    is the one the state holds. ``quantity`` is the signed quantity the account shows for each.
    """

    named: tuple | None
    held: tuple | None
    quantity: dict


def state_settled(
    books: Books, row: dict, bought: bool, now_ms: int, state: m.State
) -> dict[str, object]:
    """The state for a strategy whose alert was claimed and never answered on record, from what
    the account holds. Pure. The account is the truth and the state only a note:

    - the contract the alert named is held on the alert's side: the strategy holds it, and the
      alert was applied (its time becomes the order mark);
    - else the contract the state held is still held: the alert's order did not go, and the
      state stays as it was;
    - else nothing is held: the strategy holds nothing.

    ``bought`` says the strategy only buys (an option strategy), so what it holds is long
    whichever way the alert pointed.
    """
    target = int(row.get("target") or 0)
    mark = clamp_mark(int(row.get("fired_s") or 0), now_ms) or state.last_fired_s
    named_qty = books.quantity.get(books.named, 0) if books.named else 0
    held_qty = books.quantity.get(books.held, 0) if books.held else 0
    wanted = named_qty > 0 if bought or target > 0 else named_qty < 0
    if target != 0 and books.named and wanted:
        side = m.LONG if bought or target > 0 else m.SHORT
        same = (state.held_symbol, state.held_side) == (books.named[1], side)
        return {
            "last_target": target,
            "last_fired_s": mark,
            "held_exchange": books.named[0],
            "held_symbol": books.named[1],
            "held_side": side,
            "held_since_ms": state.held_since_ms if same else now_ms,
            **NOTHING_UNSENT,
        }
    if books.held and held_qty != 0:
        return {
            "last_target": state.last_target,
            "last_fired_s": state.last_fired_s,
            "held_exchange": state.held_exchange,
            "held_symbol": state.held_symbol,
            "held_side": state.held_side,
            "held_since_ms": state.held_since_ms,
        }
    return {
        "last_target": 0,
        "last_fired_s": mark if target == 0 else state.last_fired_s,
        "held_exchange": None,
        "held_symbol": None,
        "held_side": None,
        "held_since_ms": None,
        **NOTHING_UNSENT,
    }


def quiet_days(since_day: str, today: str, trading) -> int:
    """Whole trading days that passed with no alert: the days after ``since_day`` and before
    ``today`` (both YYYY-MM-DD in India) on which the market traded. ``trading`` answers that for
    one date; the caller reads the calendar. Never more than 60 days are asked."""
    from datetime import date, timedelta

    try:
        day, end = date.fromisoformat(since_day), date.fromisoformat(today)
    except (TypeError, ValueError):
        return 0
    count, asked = 0, 0
    while (day := day + timedelta(days=1)) < end and asked < 60:
        asked += 1
        count += 1 if trading(day) else 0
    return count
