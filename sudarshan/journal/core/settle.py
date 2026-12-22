"""What a contract is worth at its expiry, and the result of a trade the fills do not finish
(M14.1, M14.3, v0.26.0).

An expiry has no fill, so a contract held to it is finished here: an option at its intrinsic value
against the underlying's settlement value, a future at that value itself. The settlement value is
never the last traded price.

**Which value settles a contract is a dated rule** (``RULES``), one row for each day the rule
changed, so an old expiry always keeps the rule of its own day:

* until 6 Dec 2026 the underlying's official close (``close``). It was the average of the last half
  hour until 2 Aug 2026 and the closing auction's price from 3 Aug 2026; the official close says it
  either way.
* from 7 Dec 2026 the average of the last half hour of continuous trading, 15:00 to 15:30, weighted
  by volume (``half_hour``). From that day the official close comes from the auction that follows,
  so it is **not** the settlement value any more.

No feed the server reads gives the volume weighted figure. What the server has is the
underlying's value at every tick, so the half hour's average is worked out from those, each value
weighted by how long it stood (``half_hour``). It is close to the exchange's figure and is not it:
it is always marked an estimate, and the owner's own entry takes its place. One case needs no
better figure (``surely_worthless``): an option that would be worth nothing at every value of the
half hour, with ``MARGIN_BP`` to spare, ended worthless whatever the exact figure was.

**The outcome** (``outcome``) is exact: what went in, what came out by fills, and the part left at
its worth. It also finishes a trade opened before the journal, once the owner has typed what it
was opened at (``held_qty`` units at ``opened_u``). A figure that is missing makes no outcome:
``None`` is "not known", never 0.

Pure: no clock, no file, no database. Prices are ``price_u`` (rupees x 10^4), money is paise.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any, NamedTuple

from sudarshan.journal.core import kinds, money
from sudarshan.journal.core.pairing import MONTHS

CLOSE, HALF_HOUR = "close", "half_hour"


class Rule(NamedTuple):
    """The value contracts settle on from one expiry day on."""

    since: int
    basis: str
    #: Where the rule was read, for the README and whoever checks it next.
    source: str


RULES: tuple[Rule, ...] = (
    Rule(20000101, CLOSE, "NSE: the index's closing value, the last half hour's average"),
    Rule(20260803, CLOSE, "SEBI, 16 Jan 2026: the closing price made by the closing auction"),
    Rule(
        20261207,
        HALF_HOUR,
        "SEBI HO/47/11/11(3)2025-MRD-POD2/I/23843/2026 of 15 Oct 2026, para 4.9.1",
    ),
)
#: The half hour is the last of the cash market's continuous session.
WINDOW_MS = 30 * 60_000
#: A value that stood longer than this with no newer one says nothing of the rest of its gap.
MAX_GAP_MS = 120_000
#: The least part of the half hour the recorded values must cover, in per cent.
MIN_COVER_PCT = 90
#: How far beyond the half hour's own range an option's strike must lie before it is called
#: worthless without the exact figure: a quarter of a per cent of the underlying (about 65 points
#: of NIFTY at 26,000). The exchange's figure is built from each share's own volumes, so it need
#: not lie inside the range of the index's values, only close to it.
MARGIN_BP = 25

_SYMBOL = re.compile(
    r"(?P<under>[A-Z0-9&-]+?)\d{2}(?:" + "|".join(MONTHS) + r")\d{2}"
    r"(?:FUT|(?P<strike>\d+(?:\.\d+)?)(?P<kind>CE|PE))"
)


class Contract(NamedTuple):
    """A derivative as its settlement needs it: ``kind`` CE, PE or FUT."""

    underlying: str
    kind: str
    strike_u: int | None

    @property
    def option(self) -> bool:
        return self.kind != "FUT"


class Average(NamedTuple):
    """The half hour's average from recorded values, its range, and how much of it they cover."""

    level_u: int
    low_u: int
    high_u: int
    cover_pct: int


def rule_on(day: int) -> Rule:
    """The rule of an expiry day (YYYYMMDD)."""
    found = RULES[0]
    for rule in RULES:
        if rule.since <= day:
            found = rule
    return found


def contract_of(symbol: str) -> Contract | None:
    """The contract an OpenAlgo derivative symbol names, or None for anything else (a share)."""
    found = _SYMBOL.fullmatch(str(symbol).strip().upper())
    if found is None:
        return None
    strike = found["strike"]
    strike_u = None if strike is None else int(Decimal(strike) * kinds.PRICE_SCALE)
    return Contract(found["under"], found["kind"] or "FUT", strike_u)


def worth_u(contract: Contract, level_u: int) -> int:
    """What one unit of ``contract`` is worth when its underlying settles at ``level_u``: an
    option's intrinsic value, never below 0; a future the value itself."""
    if contract.strike_u is None:
        return level_u
    if contract.kind == "CE":
        return max(level_u - contract.strike_u, 0)
    return max(contract.strike_u - level_u, 0)


def surely_worthless(contract: Contract, low_u: int, high_u: int) -> bool:
    """Whether an option is worth nothing at every value from ``low_u`` to ``high_u``, with
    ``MARGIN_BP`` of the underlying to spare. Never true of a future."""
    if contract.strike_u is None:
        return False
    spare = money.div_half_up(high_u * MARGIN_BP, 10_000)
    if contract.kind == "CE":
        return high_u + spare <= contract.strike_u
    return low_u - spare >= contract.strike_u


def half_hour(points: Iterable[tuple[int, int]], end_ms: int) -> Average | None:
    """The average of the half hour that ends at ``end_ms`` from ``(ms, price_u)`` values, each
    weighted by how long it stood; None when they cover less than ``MIN_COVER_PCT`` of it.

    The last value before the half hour counts from its start (the value then in force). A value
    stands for at most ``MAX_GAP_MS``: a longer silence is a hole, not a flat line. A value at or
    after ``end_ms`` is no part of it."""
    start = end_ms - WINDOW_MS
    kept: dict[int, int] = {}
    before: tuple[int, int] | None = None
    for ms, price in points:
        if ms < start:
            if before is None or ms >= before[0]:
                before = (ms, price)
        elif ms < end_ms:
            kept[ms] = price  # the last value of one instant is the one that stood
    order = sorted(kept.items())
    if before is not None and (not order or order[0][0] > start):
        order.insert(0, before)
    total = covered = 0
    low = high = None
    for n, (ms, price) in enumerate(order):
        until = order[n + 1][0] if n + 1 < len(order) else end_ms
        stood = min(until, ms + MAX_GAP_MS) - max(ms, start)
        if stood <= 0:
            continue
        total += price * stood
        covered += stood
        low = price if low is None else min(low, price)
        high = price if high is None else max(high, price)
    if low is None or high is None or covered * 100 < MIN_COVER_PCT * WINDOW_MS:
        return None
    return Average(money.div_half_up(total, covered), low, high, covered * 100 // WINDOW_MS)


# ---- the outcome of a trade the fills do not finish --------------------------------------------
def left_qty(trip: Mapping[str, Any]) -> int:
    """The units still held after the trade's fills: what was held before the journal's first
    fill (``held_qty``) and what the fills opened, less what they closed."""
    held = int(trip.get("held_qty") or 0)
    return held + int(trip["entry_qty"]) - int(trip["exit_qty"])


def outcome(trip: Mapping[str, Any], *, opened_u: int | None = None,
            worth: int | None = None) -> dict[str, int] | None:  # fmt: skip
    """The finished trade: ``gross_paise``, ``left_qty`` (the units that ended at expiry), and the
    averages over everything that opened it and everything that ended it, expiry included.

    ``opened_u`` is the price the owner typed for the ``held_qty`` units held before the
    journal's first fill, ``worth`` what a unit was worth at expiry. None while something it
    needs is not known: no opening price for units held before, no worth for units left."""
    held = int(trip.get("held_qty") or 0)
    left = left_qty(trip)
    if left < 0 or (held and opened_u is None) or (left and worth is None):
        return None
    into = int(trip["entry_value_u"]) + money.value_u(held, opened_u or 0)
    out = int(trip["exit_value_u"]) + money.value_u(left, worth or 0)
    opened = int(trip["entry_qty"]) + held
    diff = out - into if trip["side"] == "long" else into - out
    return {
        "gross_paise": money.u_to_paise(diff),
        "left_qty": left,
        "entry_avg_u": money.avg_price_u(into, opened) if opened else 0,
        "exit_avg_u": money.avg_price_u(out, opened) if opened else 0,
    }


_EXERCISE = "expiry:"


def expiry_day_of(order_id: str) -> int | None:
    """The expiry day in an exercise's own order id (``exercise``), None for any other order."""
    if not order_id.startswith(_EXERCISE):
        return None
    day = order_id[len(_EXERCISE) :].partition(":")[0]
    return int(day) if day.isdecimal() else None


def exercise(trip: Mapping[str, Any], contract: Contract, left: int, worth: int,
             day: int) -> dict[str, Any] | None:  # fmt: skip
    """The exercise (or assignment) of the option units left at expiry, as the charges estimate
    reads an order's fill (``core/charges.py``, segment ``options_exercise``): the holder's is a
    SELL at the intrinsic value, which pays the exercise STT; the writer's a BUY, which pays
    none. None for a future, and for an option that ended worthless: nothing is exercised."""
    if not contract.option or left <= 0 or worth <= 0:
        return None
    return {
        "mode": trip.get("mode") or "live",
        "order_id": f"{_EXERCISE}{day}:{trip['exchange']}:{trip['symbol']}:"
        f"{trip['product_class']}",
        "day": day,
        "action": "SELL" if trip["side"] == "long" else "BUY",
        "qty": left,
        "price_u": worth,
        "exchange": trip["exchange"],
        "symbol": trip["symbol"],
        "product": trip["product"],
        "surface": None,
        "exercise": True,
    }
