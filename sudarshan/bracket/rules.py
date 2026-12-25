"""From a watched position to the one risk core and back (M5.20). Pure: no I/O, no clock.

``services/risk/position.py`` decides whether a stop or a target is reached and where a trailing
stop stands. Nothing here decides that a second time: this module turns what the owner set (prices,
a gap and a start in points or percent) into the core's ``PositionRisk``, and writes the core's
answer back. It is the shape of ``services/strategy_module/risk_adapter.py``.

Three things are settled here, once, before the core is asked:

* **Everything sits on the tick.** The prices, the gap and the start are snapped when they are set,
  and the stop the trail moved is snapped as it is written back, so "87.95" is never compared with
  87.94999.
* **A percent is of the average at the moment the watch was set** (default B3) and becomes points
  then; the points are kept, so an average that moves later moves no level.
* **A trailed stop says it was trailed**: the leg is ``trail`` when the stop in force is not the
  one the owner set.

The phone draws the same levels (``frontend/src/sudarshan/bracket/levels.ts``) from the same
vectors (``tests/vectors/levels.json``).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from services.risk import (
    BreachReason,
    PositionRisk,
    Side,
    TrailMode,
    evaluate_position,
    validate_position,
)
from sudarshan.bracket import contract as c

POINTS, PERCENT = "points", "percent"
UNITS = (POINTS, PERCENT)
#: A gap as large as the price itself protects nothing.
MOST_PERCENT = 99.0


def number(value: Any) -> float | None:
    """A finite number, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        found = float(value)
    except (TypeError, ValueError):
        return None
    return found if math.isfinite(found) else None


def snap(value: float, tick: float) -> float:
    """``value`` on the nearest tick, written the way a price is (no 87.94999)."""
    if tick <= 0:
        return round(value, 4)
    return round(round(value / tick) * tick, 4)


@dataclass(frozen=True)
class Trail:
    """A trailing stop as the owner set it, and in points (what is judged)."""

    gap_value: float
    gap_unit: str
    start_value: float
    start_unit: str
    gap: float  # points, on the tick
    start: float  # points of profit from which it follows; 0: as soon as there is a profit

    def as_dict(self) -> dict[str, Any]:
        return {
            "gap_value": self.gap_value,
            "gap_unit": self.gap_unit,
            "start_value": self.start_value,
            "start_unit": self.start_unit,
            "gap": self.gap,
            "start": self.start,
        }

    @classmethod
    def of(cls, value: Mapping[str, Any] | None) -> Trail | None:
        if not value:
            return None
        return cls(
            float(value["gap_value"]), str(value["gap_unit"]),
            float(value["start_value"]), str(value["start_unit"]),
            float(value["gap"]), float(value["start"]),
        )  # fmt: skip


class Unusable(ValueError):
    """What the owner typed cannot be watched. ``field`` names the box, ``code`` the sentence
    (``words.PROBLEMS``)."""

    def __init__(self, code: str, field: str):
        super().__init__(code)
        self.code, self.field = code, field


def in_points(value: Any, unit: Any, average: float, tick: float) -> float | None:
    """A distance in points on the tick, or None when it is not a usable number."""
    amount = number(value)
    if amount is None or amount < 0 or unit not in UNITS:
        return None
    return snap(amount * average / 100.0 if unit == PERCENT else amount, tick)


def trail_from(asked: Any, average: float, tick: float) -> Trail | None:
    """The trail as typed, in points; None when none was asked. Raises ``Unusable`` (S9)."""
    if asked in (None, False, {}):
        return None
    if not isinstance(asked, Mapping):
        raise Unusable("trail_unreadable", "trail")
    gap_unit, start_unit = asked.get("gap_unit"), asked.get("start_unit", POINTS)
    start_value = asked.get("start_value", 0)
    gap = in_points(asked.get("gap_value"), gap_unit, average, tick)
    start = in_points(start_value, start_unit, average, tick)
    if gap is None or not number(asked.get("gap_value")):
        raise Unusable("gap_missing", "gap")
    if start is None:
        raise Unusable("start_unreadable", "start")
    if gap < tick or gap <= 0:
        raise Unusable("gap_small", "gap")
    if gap > average * MOST_PERCENT / 100.0:
        raise Unusable("gap_large", "gap")
    return Trail(float(asked["gap_value"]), str(gap_unit), float(start_value or 0),
                 str(start_unit), gap, start)  # fmt: skip


def price_from(value: Any, tick: float, field: str) -> float | None:
    """A price as typed, on the tick; None when the box is empty."""
    if value in (None, ""):
        return None
    found = number(value)
    if found is None or found <= 0:
        raise Unusable("price_unreadable", field)
    snapped = snap(found, tick)
    if snapped <= 0:
        raise Unusable("price_unreadable", field)
    return snapped


@dataclass(frozen=True)
class Levels:
    """What is judged for one position: the owner's levels and the two ratchets the core keeps."""

    side: str
    average: float
    quantity: int
    tick: float
    stop: float | None = None  # as set
    target: float | None = None
    trail: Trail | None = None
    stop_now: float | None = None  # in force: the one set, or where the trail has moved it
    best: float | None = None  # the best price since the watch was set

    @property
    def is_long(self) -> bool:
        return self.side == c.LONG

    def as_risk(self) -> PositionRisk:
        """The core's own input type."""
        c.closing_side(self.side)  # refuses a lost side; the core would read it as a long
        return PositionRisk(
            side=Side.BUY if self.is_long else Side.SELL,
            entry_price=self.average,
            quantity=float(self.quantity),
            stop_price=self.stop_now if self.stop_now is not None else self.stop,
            initial_stop_price=self.stop,
            target_price=self.target,
            trailing_enabled=self.trail is not None,
            trail_step=self.trail.gap if self.trail else 0.0,
            trail_trigger=self.trail.start if self.trail else 0.0,
            trail_mode=TrailMode.CONTINUOUS,
            highest_price=self.best if self.is_long else None,
            lowest_price=None if self.is_long else self.best,
        )


@dataclass(frozen=True)
class Judged:
    """What one price did: the leg it reached (None: none), and the ratchets to write back."""

    leg: str | None = None
    level: float | None = None  # the level reached
    stop_now: float | None = None
    best: float | None = None
    trailing: bool = False  # the trail has started
    moved: bool = False  # the stop in force or the best price changed
    judged: bool = True  # False: the price was not one


def judge(levels: Levels, price: Any) -> Judged:
    """One price against one position, by ``services.risk.evaluate_position``."""
    decision = evaluate_position(levels.as_risk(), price)
    if not decision.evaluated:
        return Judged(stop_now=levels.stop_now, best=levels.best, judged=False)
    best = decision.highest_price if levels.is_long else decision.lowest_price
    stop_now = decision.stop_price
    if stop_now is not None:
        stop_now = snap(stop_now, levels.tick)
        stop_now = stop_now if stop_now > 0 else None
    leg = level = None
    if decision.breached and decision.reason is BreachReason.STOP:
        leg = c.STOP if levels.stop is not None and stop_now == levels.stop else c.TRAIL
        level = stop_now
    elif decision.breached and decision.reason is BreachReason.TARGET:
        leg, level = c.TARGET, levels.target
    return Judged(
        leg=leg,
        level=level,
        stop_now=stop_now,
        best=best,
        trailing=decision.trail_armed,
        moved=stop_now != levels.stop_now or best != levels.best,
    )


def starts_at(levels: Levels) -> float | None:
    """The price at which the trail begins to follow; None without a trail."""
    if levels.trail is None:
        return None
    ahead = max(levels.trail.start, levels.tick)  # a start of 0 is "as soon as in profit"
    price = levels.average + ahead if levels.is_long else levels.average - ahead
    return snap(price, levels.tick) if price > 0 else None


def check(levels: Levels, price: float | None) -> None:
    """Refuse what would sell at once or protects nothing (S3, S9); ``Unusable`` names the box.

    Which side of the price a level may stand on is the core's own check (``validate_position``),
    asked once for the stop and once for the target, so the words can name the box.
    """
    if levels.stop is None and levels.target is None and levels.trail is None:
        raise Unusable("nothing_set", "stop")
    risk, last = levels.as_risk(), number(price)
    if last is None or last <= 0:
        raise Unusable("no_price", "stop")

    def wrong(**only: Any) -> bool:
        alone = PositionRisk(side=risk.side, entry_price=risk.entry_price, **only)
        return bool(validate_position(alone, price))

    if levels.stop is not None and wrong(stop_price=levels.stop):
        raise Unusable("stop_side", "stop")
    if levels.target is not None and wrong(target_price=levels.target):
        raise Unusable("target_side", "target")
    # What the trail would do with the price as it is: a stop it moves past the price sells at once.
    if judge(levels, price).leg is not None:
        raise Unusable("sells_at_once", "gap" if levels.trail else "stop")
