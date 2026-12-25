"""Net worth (M7.41): what the household holds less what it owes, from integers.

The view is made of **parts**: the Upstox account's shares, its cash, and each member's part of each
of the owner's own tabs, with the loans of that tab. This module adds the parts up for the whole
family or for one member; the phone repeats the same sums as ticks arrive (networth.ts), and both run
tests/vectors/networth.json. Which parts there are, and that no share stands in two of them, is
decided before (``sudarshan/portfolio/networth.py``).

* **A part's value** is what its own page shows: a line is ``round(qty_u x price_u / 10^8)`` paise,
  or its cost while the holding has no price (``unpriced`` says how many), and cash is ``Cash``.
* **Net worth** is the assets of the parts less their loans. The bars by kind add up to the
  assets and the members to the net worth, to the paisa: each is made of the same lines.
* **A part that could not be read is left out and named** (``missing``), its loans with it: a loan
  subtracted without the flat it is on would be a figure of nothing. It is never 0: the total is then
  said to be without it, and the day has no point on the line.
* **Today** is the parts' own Today added up; a value typed by hand, cash and a loan have none.
* **The line over time** has a point only on a day on which every part had its closing figure
  (``line``). Any other trading day is a gap (None), never a lower figure.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from . import history, valuation

MISSING = "unavailable"
#: The bar of a holding with no class set: said as such, never guessed.
NO_CLASS = ""
CASH_CLASS = "cash"
FREE_GROUP, LATER_GROUP = "cash_available_to_trade", "cash_unavailable_to_trade"
USED, LOST = "margin_used.total", "margin_used.loss.total"
UNSETTLED = ("unsettled_profit.todays_profit", "unsettled_profit.previous_days")


class Cash(NamedTuple):
    """The money in the trading account, in the lines Upstox gives for it (the Funds view shows
    each). What pledged shares give to trade with is not money and never here: the shares are."""

    #: "Cash available to trade".
    free_paise: int
    #: Held as margin for open positions, less the losses Upstox counts as margin (they are
    #: gone). None: Upstox did not say, and only the free cash is counted.
    held_paise: int | None
    #: Profit already made that Upstox adds to the cash later.
    unsettled_paise: int

    @property
    def paise(self) -> int:
        return self.free_paise + (self.held_paise or 0) + self.unsettled_paise


def cash_of(funds: Mapping[str, Any] | None) -> Cash | None:
    """The trading account's own money from the funds part (types.ts ``UpstoxFunds``), live or as a
    closing record kept it; None when it does not say how much cash is free."""
    groups = {group["key"]: group for group in (funds or {}).get("groups", ())}
    free = groups.get(FREE_GROUP, {}).get("total_paise")
    if free is None:
        return None
    lines = {line["key"]: line["paise"] for line in groups[FREE_GROUP]["lines"]}
    later = {line["key"]: line["paise"] for line in groups.get(LATER_GROUP, {}).get("lines", ())}
    used = lines.get(USED)
    held = None if used is None else max(0, used - lines.get(LOST, 0))
    return Cash(free, held, sum(later.get(name, 0) for name in UNSETTLED))


# ---- the figures now -----------------------------------------------------------------------------
def figures(parts: Iterable[Mapping[str, Any]], member_id: int | None = None) -> dict[str, Any]:
    """``NetWorthFigures`` (types.ts) of the parts of one member, or of every part (None)."""
    mine = [p for p in parts if member_id is None or p["member_id"] == member_id]
    kinds: dict[str, int] = {}
    members: dict[int | None, list[int]] = {}
    todays: list[valuation.Today] = []
    unpriced = sold = base = sold_unknown = 0
    missing = list(dict.fromkeys(p["name"] for p in mine if p["state"] == MISSING))
    for part in mine:
        assets = loans = 0
        if part["state"] != MISSING:
            loans = sum(loan["outstanding_paise"] for loan in part["loans"])
            if part["cash_paise"] is not None:
                assets += part["cash_paise"]
                kinds[CASH_CLASS] = kinds.get(CASH_CLASS, 0) + part["cash_paise"]
            for raw in part["rows"]:
                row = valuation.Row.of(raw)
                if not row.held:
                    continue
                found = valuation.row_figures(row)
                kind = raw["asset"]["asset_class"] if raw["known_class"] else NO_CLASS
                assets += found.value_paise
                kinds[kind] = kinds.get(kind, 0) + found.value_paise
                unpriced += not found.priced
                todays.append(found.today)
            if part["closed_today_paise"] is None:
                sold_unknown += 1
            else:
                sold += part["closed_today_paise"]
                base += part["closed_today_base_paise"]
        sums = members.setdefault(part["member_id"], [0, 0])
        sums[0] += assets
        sums[1] += loans
    fixed = valuation.Fixed(closed_today_paise=sold, closed_today_base_paise=base)
    today = valuation.tab_today(todays, fixed)
    if today.state != valuation.OK and sold_unknown:
        today = valuation.Today(
            valuation.UNKNOWN, None, 0, None, today.counted, today.unknown, today.pending
        )
    assets = sum(sums[0] for sums in members.values())
    loans = sum(sums[1] for sums in members.values())
    return {
        "assets_paise": assets,
        "loans_paise": loans,
        "net_paise": assets - loans,
        "unpriced": unpriced,
        "today": today.as_dict(),
        "sold_unknown": sold_unknown,
        "missing": missing,
        "kinds": [
            {"key": key, "paise": paise}
            for key, paise in sorted(kinds.items(), key=lambda kind: (-kind[1], kind[0]))
            if paise
        ],
        "members": [
            {"member_id": who, "assets_paise": a, "loans_paise": b, "net_paise": a - b}
            for who, (a, b) in sorted(members.items(), key=lambda m: (m[0] is None, m[0] or 0))
        ],
    }


# ---- the line over time --------------------------------------------------------------------------
Change = tuple[int, int, int, int, int]  # day, account, asset, change of qty_u, of the cost


def _not_yet_typed(quotes: history.Quotes | None, day: int) -> bool:
    """Whether ``day`` is before the first value the owner typed for something only he prices."""
    return quotes is not None and quotes.kind == "manual" and not (
        quotes.days and quotes.days[0] <= day
    )  # fmt: skip


def value_days(
    changes: Iterable[Change],
    quotes: Mapping[int, history.Quotes],
    days: Sequence[int],
    holidays: Iterable[int] = (),
) -> dict[int, int | None]:
    """What the lines were worth at the close of each of ``days`` (rising): 0 before the first
    unit and after the last, None on a day on which something held has no price of its own
    (``history``'s rule: a listed share that very day's close, a fund's NAV while it is not old,
    the newest value typed).

    What only the owner prices is at its cost until the first value he typed, as the figure of the
    moment has a holding without a price: no record will ever say what it was worth then, and
    gold bought years ago and typed today would otherwise take every earlier day with it."""
    left = sorted(changes, key=lambda change: change[0])
    shut, held, at = sorted(holidays), {}, 0
    found: dict[int, int | None] = {}
    for day in days:
        while at < len(left) and left[at][0] <= day:
            _, account, asset, units, cost = left[at]
            have = held.get((account, asset), (0, 0))
            have = (have[0] + units, have[1] + cost)
            if have[0]:
                held[account, asset] = have
            else:
                held.pop((account, asset), None)
            at += 1
        lines, at_cost = {}, 0
        for (account, asset), (units, cost) in held.items():
            if _not_yet_typed(quotes.get(asset), day):
                at_cost += cost
            else:
                lines[account, asset] = units
        value = history._value(lines, quotes, day, shut)
        found[day] = None if value is None else value + at_cost
    return found


def balance_on(points: Iterable[tuple[int, int]], day: int) -> int:
    """What a loan was on ``day``: its newest balance on or before it; 0 before it was owed."""
    newest = max((point for point in points if point[0] <= day), default=None)
    return max(0, newest[1]) if newest else 0


def line(
    days: Sequence[int],
    layers: Iterable[Mapping[int, int | None]],
    loans: Iterable[Sequence[tuple[int, int]]] = (),
) -> list[tuple[int, int | None]]:
    """The net worth at the close of each day, from the first day on which every layer has its
    figure: ``(day, paise)``, and None on a later day one of them lacks. A layer that does not
    name a day has no figure for it."""
    layers, loans = list(layers), list(loans)
    found: list[tuple[int, int | None]] = []
    for day in days:
        values = [layer.get(day) for layer in layers]
        if None in values:
            if found:
                found.append((day, None))
            continue
        found.append((day, sum(values) - sum(balance_on(loan, day) for loan in loans)))
    return found
