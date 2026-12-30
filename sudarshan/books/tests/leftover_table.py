"""The table of cases for the order left when its position closes (M5.20, N10.4): one row per
case, for the rule itself and for both readers of the books (Upstox's and the sandbox's).

Each row is the day's orders of one contract in lots of 65, as a trader would write them down:

    order(id, side, kind, quantity, placed, filled=0, at=None, state=..., product="MIS", by=...)

``placed`` and ``at`` (when it filled, or the moments of its part fills) are minutes after 09:15.
What the day began with (a position carried from yesterday) is ``carried``. The answer is what
the owner sees: ``cancel``, the orders cancelled for him, and ``left``, the others with why.
``held`` is what the books show now, worked out here from the fills and what was carried.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sudarshan.books import leftover_rule as rule

MIN = 60.0
#: The day of the table, and its 09:15 in India's time as epoch seconds.
DAY = "2026-12-23"
IST = timezone(timedelta(hours=5, minutes=30), "IST")
OPEN = datetime.fromisoformat(f"{DAY}T09:15:00").replace(tzinfo=IST).timestamp()


@dataclass(frozen=True)
class Line:
    id: str
    side: str
    kind: str
    quantity: int
    placed: float
    filled: int
    at: tuple[tuple[float, int], ...]
    state: str
    product: str
    by: str
    changed: float | None
    linked: bool


def order(
    id, side, kind, quantity, placed, at=None, *, filled=None, state=None, product="MIS",
    by=rule.APP, changed=None, linked=False,
):  # fmt: skip
    """One order. ``at``: when all of it filled, or ``{minute: quantity}`` for part fills."""
    if at is None:
        parts = ()
    elif isinstance(at, dict):
        parts = tuple(at.items())
    else:
        parts = ((at, quantity),)
    done = sum(part for _minute, part in parts) if filled is None else filled
    if state is None:
        state = rule.COMPLETE if done == quantity else rule.WORKING
    return Line(id, side, kind, quantity, placed, done, parts, state, product, by, changed, linked)


@dataclass(frozen=True)
class Case:
    name: str
    orders: tuple[Line, ...]
    cancel: tuple[str, ...] = ()
    left: dict[str, str] = field(default_factory=dict)
    state: str = rule.READY
    carried: dict[str, int] = field(default_factory=dict)
    exchange: str = "NFO"
    #: Minutes after 09:15 the books are read; default: two seconds after the last fill.
    now: float | None = None

    def held(self) -> dict[str, int]:
        held = dict(self.carried)
        for each in self.orders:
            sign = 1 if each.side == "BUY" else -1
            held.setdefault(each.product, 0)
            held[each.product] += sign * each.filled
        return held

    @property
    def converted(self) -> bool:
        """A quantity moved between products by a conversion, which no order shows."""
        return bool(self.carried) and sum(self.carried.values()) == 0

    def moment(self) -> float:
        if self.now is not None:
            return OPEN + self.now * MIN
        last = max((minute for each in self.orders for minute, _q in each.at), default=0.0)
        return OPEN + last * MIN + 2.0


B, S = "BUY", "SELL"
STOP, LIMIT, MARKET = rule.STOP, rule.LIMIT, rule.MARKET
entry = order("E", B, MARKET, 65, 5, 5)  # long 65, bought at market at 09:20
entry2 = order("E", B, MARKET, 130, 5, 5)

CASES = (
    # -- the pair ---------------------------------------------------------------------------------
    Case(
        "the target fills and closes the position: the stop is cancelled",
        (entry, order("S", S, STOP, 65, 6), order("T", S, LIMIT, 65, 7, 60)),
        cancel=("S",),
    ),
    Case(
        "the stop fills and closes the position: the target is cancelled",
        (entry, order("S", S, STOP, 65, 6, 60), order("T", S, LIMIT, 65, 7)),
        cancel=("T",),
    ),
    Case(
        "a short option bought back at its target: the buy stop is cancelled",
        (
            order("E", S, MARKET, 65, 5, 5, product="NRML"),
            order("S", B, STOP, 65, 6, product="NRML"),
            order("T", B, LIMIT, 65, 7, 60, product="NRML"),
        ),
        cancel=("S",),
    ),
    Case(
        "a position carried from yesterday closes at today's target: its stop is cancelled",
        (
            order("S", S, STOP, 65, 1, product="NRML"),
            order("T", S, LIMIT, 65, 2, 60, product="NRML"),
        ),
        cancel=("S",),
        carried={"NRML": 65},
    ),
    Case(
        "both orders placed in Upstox's own app are his too",
        (
            entry,
            order("S", S, STOP, 65, 6, by=rule.UPSTOX_APP),
            order("T", S, LIMIT, 65, 7, 60, by=rule.UPSTOX_APP),
        ),
        cancel=("S",),
    ),
    Case(
        "intraday shares: the stop is cancelled as an option's is",
        (
            order("E", B, MARKET, 40, 5, 5),
            order("S", S, STOP, 40, 6),
            order("T", S, LIMIT, 40, 7, 60),
        ),
        cancel=("S",),
        exchange="NSE",
    ),
    # -- part fills -------------------------------------------------------------------------------
    Case(
        "the target has filled in part and the rest works: something is still held",
        (entry2, order("S", S, STOP, 130, 6), order("T", S, LIMIT, 130, 7, {60: 65})),
        state=rule.HELD,
    ),
    Case(
        "the target fills in two parts: the stop is cancelled after the last",
        (entry2, order("S", S, STOP, 130, 6), order("T", S, LIMIT, 130, 7, {60: 65, 70: 65})),
        cancel=("S",),
    ),
    Case(
        "the target filled in part, then the stop closed the rest: the rest of the target goes",
        (
            entry2,
            order("T", S, LIMIT, 130, 6, {50: 65}),
            order("S", S, STOP, 65, 55, 60),
        ),
        cancel=("T",),
    ),
    Case(
        "the closing order was for more and its rest still works: nothing is touched",
        (entry, order("S", S, STOP, 65, 6), order("T", S, LIMIT, 130, 7, {60: 65})),
        state=rule.NOT_A_PAIR,
        left={"S": rule.MOVING},
    ),
    Case(
        "the target's rest was cancelled after a part fill, and the stop closed what was left",
        (
            entry2,
            order("T", S, LIMIT, 130, 6, {50: 65}, state=rule.CANCELLED, changed=52),
            order("S", S, STOP, 65, 53, 60),
            order("T2", S, LIMIT, 65, 54),
        ),
        cancel=("T2",),
    ),
    # -- two stops --------------------------------------------------------------------------------
    Case(
        "two stops for a half each: both are cancelled when the target closes the whole",
        (
            entry2,
            order("S1", S, STOP, 65, 6),
            order("S2", S, STOP, 65, 7),
            order("T", S, LIMIT, 130, 8, 60),
        ),
        cancel=("S1", "S2"),
    ),
    Case(
        "two stops for the whole each: which is the position's cannot be told, so neither",
        (
            entry,
            order("S1", S, STOP, 65, 6),
            order("S2", S, STOP, 65, 7),
            order("T", S, LIMIT, 65, 8, 60),
        ),
        left={"S1": rule.MORE, "S2": rule.MORE},
    ),
    Case(
        "one of two whole stops fills: the target goes, the second stop is left and told",
        (
            entry,
            order("S1", S, STOP, 65, 6, 60),
            order("S2", S, STOP, 65, 7),
            order("T", S, LIMIT, 65, 8),
        ),
        cancel=("T",),
        left={"S2": rule.MORE},
    ),
    Case(
        "scaled out at two targets under one stop: the stop goes with the last",
        (
            entry2,
            order("S", S, STOP, 130, 6),
            order("T1", S, LIMIT, 65, 7, 40),
            order("T2", S, LIMIT, 65, 8, 60),
        ),
        cancel=("S",),
    ),
    # -- a reversal -------------------------------------------------------------------------------
    Case(
        "a reversal: the sell for twice the position leaves a short, so nothing is left over",
        (entry, order("S", S, STOP, 65, 6), order("R", S, LIMIT, 130, 7, 60)),
        state=rule.HELD,
    ),
    Case(
        "a stop for twice the position is a stop and a new short: left and told",
        (entry, order("R", S, STOP, 130, 6), order("T", S, LIMIT, 65, 7, 60)),
        left={"R": rule.MORE},
    ),
    Case(
        "after a reversal is itself closed, the first round's sell stop is not on that side",
        (
            entry,
            order("S", S, STOP, 65, 6),
            order("R", S, MARKET, 130, 20, 20),
            order("T", B, LIMIT, 65, 21, 60),
        ),
    ),
    # -- a GTT leg --------------------------------------------------------------------------------
    Case(
        "a GTT's leg: Upstox ends it itself, so it is left",
        (
            entry,
            order("G", S, LIMIT, 65, 6, by=rule.UPSTOX_APP, linked=True),
            order("S", S, STOP, 65, 7, 60),
        ),
        left={"G": rule.LINKED},
    ),
    # -- a manual limit order that happens to match -----------------------------------------------
    Case(
        "a sell limit placed before the position was opened is a trade of its own",
        (
            order("L", S, LIMIT, 65, 1),
            entry,
            order("T", S, LIMIT, 65, 6, 60),
            order("S", S, STOP, 65, 7),
        ),
        cancel=("S",),
        left={"L": rule.EARLIER},
    ),
    Case(
        "a sell stop placed after the close is a new trade",
        (entry, order("T", S, LIMIT, 65, 6, 60), order("N", S, STOP, 65, 60.02)),
        left={"N": rule.LATER},
    ),
    Case(
        "a second limit beside the target that filled: more than was held, left and told",
        (entry, order("T", S, LIMIT, 65, 6, 60), order("L", S, LIMIT, 65, 7)),
        left={"L": rule.MORE},
    ),
    Case(
        "a stop he changed after the close is his to keep",
        (entry, order("S", S, STOP, 65, 6, changed=60.03), order("T", S, LIMIT, 65, 7, 60)),
        left={"S": rule.CHANGED},
        now=60.1,
    ),
    Case(
        "a stop from an earlier round is not this position's",
        (
            entry,
            order("S", S, STOP, 65, 6),
            order("X", S, MARKET, 65, 20, 20),
            order("E2", B, MARKET, 65, 30, 30),
            order("T", S, LIMIT, 65, 31, 60),
        ),
        left={"S": rule.EARLIER},
    ),
    # -- a strategy's or an alert's order ---------------------------------------------------------
    Case(
        "the order left is a strategy's or an alert's: its sender looks after it",
        (entry, order("A", S, STOP, 65, 6, by=rule.OTHER), order("T", S, LIMIT, 65, 7, 60)),
        left={"A": rule.NOT_HIS},
    ),
    Case(
        "a strategy's or an alert's order closed the position: his stop is told, not cancelled",
        (entry, order("S", S, STOP, 65, 6), order("A", S, LIMIT, 65, 7, 60, by=rule.OTHER)),
        state=rule.NOT_A_PAIR,
        left={"S": rule.CLOSED_BY_OTHER},
    ),
    Case(
        "nobody can say who placed the order left: it is told, not cancelled",
        (entry, order("S", S, STOP, 65, 6, by=rule.UNKNOWN), order("T", S, LIMIT, 65, 7, 60)),
        left={"S": rule.NOT_KNOWN},
    ),
    Case(
        "the server's watch sold at his target: the stop resting at Upstox is cancelled",
        (entry, order("S", S, STOP, 65, 6), order("W", S, MARKET, 65, 60, 60, by=rule.WATCH)),
        cancel=("S",),
    ),
    Case(
        "a strategy's order closed it at market: his stop is told, not cancelled",
        (entry, order("S", S, STOP, 65, 6), order("A", S, MARKET, 65, 60, 60, by=rule.OTHER)),
        state=rule.NOT_A_PAIR,
        left={"S": rule.CLOSED_BY_OTHER},
    ),
    Case(
        "nobody can say who placed the order that closed it, as of an Exit all's: told, not cancelled",
        (entry, order("S", S, STOP, 65, 6), order("A", S, MARKET, 65, 60, 60, by=rule.UNKNOWN)),
        state=rule.NOT_A_PAIR,
        left={"S": rule.CLOSED_BY_UNKNOWN},
    ),
    # -- the rest ---------------------------------------------------------------------------------
    Case(
        "he closed it at market himself: the stop is told, as before",
        (entry, order("S", S, STOP, 65, 6), order("X", S, MARKET, 65, 60, 60)),
        state=rule.NOT_A_PAIR,
        left={"S": rule.BY_HAND},
    ),
    Case(
        "the stop is in the product the position was converted from: told, not cancelled",
        (
            entry,
            order("S", S, STOP, 65, 6),
            order("T", S, LIMIT, 65, 30, 60, product="NRML"),
        ),
        left={"S": rule.OTHER_PRODUCT},
        # the conversion moved the 65 from MIS to NRML with no order
        carried={"MIS": -65, "NRML": 65},
    ),
    Case(
        "the same contract is still held in another product: nothing is left over",
        (entry, order("S", S, STOP, 65, 6), order("T", S, LIMIT, 65, 7, 60)),
        state=rule.HELD,
        carried={"NRML": 65},
    ),
    Case(
        "closed more than three minutes ago: he has seen it, so it is his",
        (entry, order("S", S, STOP, 65, 6), order("T", S, LIMIT, 65, 7, 60)),
        state=rule.NOT_A_PAIR,
        left={"S": rule.STALE},
        now=63.1,
    ),
    Case(
        "he is changing or cancelling it at this moment: it is his",
        (entry, order("S", S, STOP, 65, 6, state=rule.CHANGING), order("T", S, LIMIT, 65, 7, 60)),
        left={"S": rule.MOVING},
    ),
    Case(
        "two orders filled in the same second: which closed it cannot be told",
        (
            entry2,
            order("T1", S, LIMIT, 65, 6, 60),
            order("T2", S, LIMIT, 65, 7, 60),
            order("S", S, STOP, 130, 8),
        ),
        state=rule.NOT_A_PAIR,
    ),
    Case(
        "shares sold from what is held for delivery: never judged here",
        (
            order("E", B, MARKET, 40, 5, 5, product="CNC"),
            order("S", S, STOP, 40, 6, product="CNC"),
            order("T", S, LIMIT, 40, 7, 60, product="CNC"),
        ),
        state=rule.NOT_A_PAIR,
        left={"S": rule.DELIVERY},
        exchange="NSE",
    ),
    Case(
        "a plain entry with a stop: nothing has closed",
        (entry, order("S", S, STOP, 65, 6)),
        state=rule.HELD,
    ),
)


def rule_orders(case: Case) -> list[rule.Order]:
    def when(minute):
        return None if minute is None else OPEN + minute * MIN

    return [
        rule.Order(
            id=each.id, side=each.side, kind=each.kind, product=each.product,
            quantity=each.quantity, filled=each.filled, state=each.state,
            placed_at=when(each.placed), changed_at=when(each.changed), source=each.by,
            linked=each.linked,
        )
        for each in case.orders
    ]  # fmt: skip


def rule_fills(case: Case) -> list[rule.Fill]:
    return [
        rule.Fill(each.id, each.side, each.product, quantity, OPEN + minute * MIN)
        for each in case.orders
        for minute, quantity in each.at
    ]
