"""One position's profit or loss (M10.2, D9, kind ``position``). Pure.

    profit   the position is at a profit of this many rupees or more
    loss     the position is at a loss of this many rupees or more

**What is judged:** the figure the Positions page shows for the position's own row (contract and
product), worked out by ``held.pnl_at`` on every trade of the contract, at the trade's own time and
through the same gate as a price alert. What was booked on the row today is in it, as on the page.
**On what:** the row of the last settled read of the books (positions.py), in the book the alert was
set in: Live or the sandbox, never the other. **Until when:** until the position is closed, by any
way, or its contract expires; a position opened later in the same contract is not it (held.follow).

**Not judged**, and the card says which: before the day's first read; from a fill of the contract until
the books have been read again and show it; while the order stream is down (a fill would not be
heard) or the books cannot be read; while the app is in the other mode; with no average price.

A level check, so a gap past the level fires on the day's first trade. The last trade is judged once
more each time a read of the books settles (Book.again), so a level already met when the alert is set
fires at once, and an own fill in a quiet contract waits for no other trade. Once, or once a day.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from sudarshan.alerts.market import held
from sudarshan.alerts.market.evening import SEGMENTS as OTHER_SEGMENTS
from sudarshan.alerts.market.grain import Grain, edge_up, rupees, to_decimal
from sudarshan.alerts.market.held import LIVE, SANDBOX, Row
from sudarshan.alerts.market.kindbase import (
    DOWN,
    LEVEL,
    NEVER,
    ONCE,
    PER_CANDLE,
    UP,
    Compiled,
    Edges,
    Kind,
    SpecError,
    Waiting,
)
from sudarshan.alerts.market.sessions import AUCTION_SEGMENTS, FO_SEGMENTS
from sudarshan.alerts.market.wording import amount, day_month, hm, number
from sudarshan.alerts.messages import quantity

NAME = "position"
#: The closing auction's price is the day's last: the Positions page's figure moves with it too.
LAST_VALUES = True
PROFIT, LOSS = "profit", "loss"
LONG, SHORT = "long", "short"
#: The most the form takes, in rupees: 100 crore.
MOST = 1_000_000_000
PRODUCTS = {"NRML": FO_SEGMENTS, "MIS": FO_SEGMENTS | AUCTION_SEGMENTS, "CNC": AUCTION_SEGMENTS}

UNREAD = "position_unread"
DOUBT, BEHIND, UNCLEAR = "position_doubt", "position_behind", "position_unclear"
FAILED, MISSING = "position_failed", "position_missing"
APP_ANALYZE, APP_LIVE = "position_app_analyze", "position_app_live"
ORDERS_DOWN, ORDERS_OFF = "position_orders_down", "position_orders_off"
NO_AVERAGE = "position_no_average"

#: Why an alert stopped because its position is no more (held.End.code).
ENDS = frozenset({held.CLOSED, held.TURNED, held.REOPENED, held.GONE})

NOT_HELD_HERE = "An index is not held, so it has no profit or loss. Pick a position's own contract."
#: How Upstox counts a lot of theirs in a position is not checked yet: a figure that may be wrong many
#: times over is not judged.
NOT_FOLLOWED = (
    "A profit or a loss is followed on NSE and BSE positions only for now. Set a price alert on this "
    "contract instead."
)


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    params = params if isinstance(params, Mapping) else {}
    if segment.partition("+")[0] in OTHER_SEGMENTS:
        raise SpecError("instrument", NOT_FOLLOWED)
    if segment not in FO_SEGMENTS | AUCTION_SEGMENTS:
        raise SpecError("instrument", NOT_HELD_HERE)
    side = params.get("side")
    if side not in (PROFIT, LOSS):
        raise SpecError("side", "Pick a profit or a loss.")
    rupees_ = to_decimal(params.get("amount"))
    if rupees_ is None or not 0 < rupees_ <= MOST or rupees_ != round(rupees_, 2):
        raise SpecError("amount", f"Enter the {side} in rupees, a number above 0.")
    product = params.get("product")
    if segment not in PRODUCTS.get(product, ()):
        raise SpecError("product", "Pick the position again: its product could not be read.")
    out = {"side": side, "amount": format(rupees_.normalize(), "f"), "product": product}
    # Whose position it is comes from the books as the alert is set (desk.py), never from the page.
    if params.get("book") in (LIVE, SANDBOX):
        out["book"] = params["book"]
    return out


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    edge = edge_up(to_decimal(params["amount"]))
    place = (params.get("book", LIVE), params["product"])
    if params["side"] == PROFIT:
        return Compiled(LEVEL, UP, extra=(*place, edge, -NEVER))
    return Compiled(LEVEL, DOWN, extra=(*place, NEVER, -edge))


KIND = Kind(
    check,
    compile_,
    lambda p: f"A position's {p['side']}",
    ONCE,
    no_close="A position's profit or loss is judged on every trade, so 'At candle close' is not "
    "available for it.",
    frequencies=(ONCE, PER_CANDLE),
    frequency_words="An alert on a position's profit or loss is sent once, or once a day: pick one "
    "of the two.",
)


def place(alert) -> tuple[str, str, str, str]:
    """Where the alert's position is in the books: (book, exchange, symbol, product)."""
    book, product = alert.cond.extra[:2]
    return book, alert.exchange, alert.symbol, product


def needs(alert) -> tuple[int, int] | None:
    return None


def unread(alert, market) -> Waiting | str | None:
    """Why the position cannot be judged now, whatever the next trade says; None when it can."""
    row = market.held.get(place(alert), UNREAD)
    if row.__class__ is not Row:
        return row
    return NO_AVERAGE if row.average <= 0 else None


def edges(alert, state, frame, value: int, at: int, market, past):
    """The position's profit or loss at this trade, against the alert's amount."""
    why = unread(alert, market)
    if why is not None:
        return why
    row = market.held[place(alert)]
    up, down = alert.cond.extra[2:]
    return Edges(held.pnl_at(row, value), up, down, state.derived, price=value,
                 figure=(row.quantity,))  # fmt: skip


def settle(alert, fire):
    return fire


# ---- the words ---------------------------------------------------------------------------------


def money(paise: int) -> str:
    return number(rupees(paise), "₹")


def size(units: int) -> str:
    """'long 65', 'short 130'."""
    return f"{LONG if units > 0 else SHORT} {quantity(abs(units))}"


def _whose(alert) -> str:
    return "sandbox position" if alert.cond.extra[0] == SANDBOX else "position"


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('NIFTY 29 DEC 26000 CE position reached your profit level', 'a profit of ₹5,012.50, your level is
    ₹5,000.00 · long 65 (NRML), last price ₹112.40'). The title has no amount: it is what a locked
    phone shows while "Hide details" is on (phone_words.py)."""
    side, product = alert.params["side"], alert.cond.extra[1]
    price = "closing auction price" if fire.auction else "last price"
    return f"{name} {_whose(alert)} reached your {side} level", (
        f"a {side} of {money(abs(fire.value))}, your level is {money(abs(fire.level))} · "
        f"{size(fire.figure[0])} ({product}), {price} {amount(alert, fire.price)}"
    )


def amounts(alert, fire) -> tuple[str, str]:
    return money(fire.value), money(fire.level)


def condition(alert) -> str:
    """'Position at a profit of ₹5,000.00 or more (NRML)'."""
    params = alert.params
    whose = _whose(alert)
    rupees_ = money(edge_up(to_decimal(params["amount"])))
    return f"{whose[0].upper()}{whose[1:]} at a {params['side']} of {rupees_} or more ({params['product']})"


def today_words(alert, past, market, today: date) -> str | None:
    """'Read at 10:42: long 65, a profit of ₹3,120.00 at ₹98.40': what the last read of the books
    said, which every trade since moves."""
    row = market.held.get(place(alert))
    if row.__class__ is not Row or row.ltp is None:
        return None
    price = int(row.ltp * 100)
    now = held.pnl_at(row, price)
    if now is None:
        return None
    side = f"a {PROFIT if now > 0 else LOSS} of {money(abs(now))}" if now else "no profit or loss"
    return f"Read at {hm(row.at)}: {size(row.quantity)}, {side} at {amount(alert, price)}"


def _on(at: int) -> str:
    return f"at {hm(at)} on {day_month(at)}"


def ended(end: held.End, product: str, was: int) -> str:
    """Why the alert ended, on its card; ``was``: the units it was set on (sold: below 0)."""
    when = f" {_on(end.at)}" if end.at is not None else ""
    if end.code == held.CLOSED:
        return f"Position closed{when}" if when else "Position closed; no order update came for it"
    if end.code == held.TURNED:
        return (f"Position closed and turned{when}: you now hold it {size(end.quantity)}. This "
                f"alert was for the {LONG if was > 0 else SHORT} one")  # fmt: skip
    if end.code == held.REOPENED and end.at is not None:
        return f"Position closed{when}, then opened again. This alert was for the first one"
    if end.code == held.REOPENED:
        return ("This position may have been closed and opened again: enough was traded to close "
                "it. Set the alert again for what you hold now")  # fmt: skip
    if end.seen is not None:  # that day's orders are not there to ask any more
        how = {"MIS": "squared off, or converted to another product",
               "CNC": "sold, or moved to your holdings"}.get(product, "closed, or converted")  # fmt: skip
        return f"Your positions no longer list it under {product}: after {hm(end.seen)} on " \
               f"{day_month(end.seen)} it was {how}"  # fmt: skip
    return (f"Your positions no longer list it under {product}, and no order closed it: it was "
            "converted, or moved to your holdings")  # fmt: skip


def ended_line(name: str, alert, end: held.End, was: int) -> str:
    """The Telegram line when an alert ends: the owner may count on it while something is still held in
    its contract, and a close no order update told of was told by nobody. '' for a close that was
    heard: the order alerts tell it."""
    if end.code == held.CLOSED and end.at is not None:
        return ""
    check_ = condition(alert)
    line = f"Alert ended: {name}: {check_[0].lower()}{check_[1:]}. " \
           f"{ended(end, alert.cond.extra[1], was)}."  # fmt: skip
    if end.code == held.CLOSED:
        return line
    return f"{line} It watches nothing now; set it again if you still want it."


NOTES = {
    UNREAD: "Waiting for your positions to be read",
    DOUBT: "Reading your position again after an order",
    BEHIND: "Waiting for your positions to show your last order",
    UNCLEAR: "Not checking: what you hold could not be worked out from the order book. It is read "
    "again every 15 seconds",
    FAILED: lambda since: (
        f"Not checking since {hm(since)}: your positions could not be read. They "
        "are asked for again every 15 seconds"
    ),
    MISSING: "Not checking: your positions do not list this one now. They are read again every "
    "15 seconds",
    APP_ANALYZE: "Not checking: the app is in Analyze mode, so your Live positions cannot be read",
    APP_LIVE: "Not checking: this alert is on a sandbox position and the app is in Live mode",
    ORDERS_DOWN: "Not checking: order updates are reconnecting, so a change of your position would "
    "not be heard",
    ORDERS_OFF: "Not checking: order alerts are switched off on the server, so a change of your "
    "position would not be heard",
    NO_AVERAGE: "Not checking: no average price came with this position, so its profit or loss "
    "cannot be followed",
}
