"""What the owner reads on Telegram: one short line per order under the brand header.

Plain trader language. The broker's own words appear only after "Broker says:" (the sandbox's after
"Sandbox says:", E59, as on the page); there are no
status codes, protocol words or emojis. OpenAlgo's Telegram path sends with parse_mode Markdown
and does not escape, so the Markdown characters * _ ` [ ] are replaced in every text that comes
from the broker. Money and quantities use Indian digit grouping (1,23,456.50).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sudarshan.autologin.messages import BRAND
from sudarshan.autologin.schedule import IST

MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC"
# OpenAlgo symbols: [Base][DDMMMYY][Strike][CE|PE] and [Base][DDMMMYY]FUT.
_OPTION = re.compile(
    rf"^(?P<base>[A-Z0-9&-]+?)(?P<day>\d{{2}})(?P<mon>{MONTHS})(?P<yy>\d{{2}})"
    r"(?P<strike>\d+(?:\.\d+)?)(?P<side>CE|PE)$"
)
_FUTURE = re.compile(
    rf"^(?P<base>[A-Z0-9&-]+?)(?P<day>\d{{2}})(?P<mon>{MONTHS})(?P<yy>\d{{2}})FUT$"
)
#: Upstox's carry-forward product "D" reaches the order stream as CNC; on these it is NRML.
DERIVATIVE_EXCHANGES = {"NFO", "BFO", "MCX", "CDS", "BCD", "NCDEX", "NCO"}
#: Currency contracts trade in steps of ₹0.0025: four decimals there, two everywhere else.
CURRENCY_EXCHANGES = {"CDS", "BCD"}
STOP_TYPES = {"SL": "SL", "SL-M": "SL-M", "SLM": "SL-M", "SL M": "SL-M"}
_MARKDOWN = str.maketrans({"*": " ", "_": " ", "`": "'", "[": "(", "]": ")"})
REASON_MAX = 220
#: After a line learned from the order book rather than from the stream (resync.py).
FOUND_LATER = " (found after a pause in order alerts)"
#: A merged message spanning more than this shows a range of times rather than one.
SAME_MOMENT = timedelta(seconds=60)

LABELS = {
    "filled": "Filled",
    "part": "Part filled",
    "part_cancelled": "Part filled, rest cancelled",
    "cancelled": "Cancelled",
    "rejected": "Rejected",
    "triggered": "Triggered",
}


def clean(text, limit: int = 60) -> str:
    """Broker text made safe to show: printable, no Markdown characters, one line, bounded."""
    text = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    text = " ".join(text.translate(_MARKDOWN).split())
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


def _group(whole: str) -> str:
    """'123456' -> '1,23,456' (the last three digits, then pairs)."""
    if len(whole) <= 3:
        return whole
    head, tail = whole[:-3], whole[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail])


def quantity(value: int) -> str:
    return ("-" if value < 0 else "") + _group(str(abs(int(value))))


def count(n: int, one: str, many: str) -> str:
    """``1 line was``, ``3 lines were``: a count with the words that agree with it."""
    return f"{quantity(n)} {one if n == 1 else many}"


def money(value: float, places: int = 2) -> str:
    """₹ with Indian grouping and ``places`` decimals (four for currency derivatives)."""
    whole, frac = f"{abs(value):.{places}f}".split(".")
    return f"{'-' if value < 0 else ''}₹{_group(whole)}.{frac}"


def instrument(symbol: str, today: date) -> str:
    """'NIFTY21OCT2525900CE' -> 'NIFTY 21 OCT 25900 CE'; other symbols are shown as they are.

    The year is shown only when the expiry is not in the current year.
    """
    return contract_words(symbol, today) or clean(symbol, 40).upper()


def contract_words(symbol: str, today: date) -> str | None:
    """A future's or an option's symbol in words, as ``instrument`` says it; None when the symbol
    is not one (a share keeps its symbol)."""
    text = clean(symbol, 40).upper()
    for pattern in (_OPTION, _FUTURE):
        match = pattern.match(text)
        if match:
            year = 2000 + int(match["yy"])
            when = f"{int(match['day'])} {match['mon']}" + (
                f" {year}" if year != today.year else ""
            )
            if pattern is _FUTURE:
                return f"{match['base']} {when} FUT"
            return f"{match['base']} {when} {match['strike']} {match['side']}"
    return None


def tags(update) -> str:
    """'(SL, MIS, NFO)': the order type only for stop orders, then product and exchange."""
    exchange = clean(update.exchange, 12).upper()
    product = clean(update.product, 12).upper()
    if product == "CNC" and exchange in DERIVATIVE_EXCHANGES:
        product = "NRML"
    stop = STOP_TYPES.get(" ".join(update.pricetype.upper().replace("_", " ").split()))
    return ", ".join(part for part in (stop, product, exchange) if part)


def line(kind: str, update, today: date, *, found_later: bool = False) -> str:
    """One order's line, e.g. 'Filled: BUY 65 NIFTY 21 OCT 25900 CE at ₹123.45 (MIS, NFO)'.

    ``found_later``: learned from the order book after a pause in the stream, not as it happened;
    the line says so.
    """
    action = clean(update.action, 8).upper() or "ORDER"
    name = instrument(update.symbol, today)
    # Quantities in units, as the broker reports them; a missing one is left out, never "0".
    total = f" {quantity(update.quantity)}" if update.quantity else ""
    done = update.filled or update.quantity
    filled = f" {quantity(done)}" if done else ""
    of_total = f" of {quantity(update.quantity)}" if update.quantity else ""
    places = 4 if clean(update.exchange, 12).upper() in CURRENCY_EXCHANGES else 2
    at = f" at {money(update.average_price, places)}" if update.average_price > 0 else ""
    meta = tags(update)
    meta = f" ({meta})" if meta else ""
    if kind == "filled":
        body = f"{action}{filled} {name}{at}{meta}"
    elif kind in ("part", "part_cancelled"):
        body = f"{action}{filled}{of_total} {name}{at}{meta}"
    elif kind == "cancelled":
        body = f"{action}{total} {name}, none filled{meta}"
    elif kind == "rejected":
        reason = clean(update.reason, REASON_MAX)
        if reason:
            said = f"{'Sandbox' if update.sandbox else 'Broker'} says: {reason}"
        elif found_later:  # the order book row came without Upstox's words
            said = "The reason is in the Upstox app's order book."
        else:
            said = "The broker gave no reason."
        # The rest of a part-filled order can be rejected; the filled part is a position.
        part = f"; {quantity(update.filled)} were filled{at}" if update.filled else ""
        body = f"{action}{total} {name}{meta}{part}. {said}"
    elif kind == "triggered":
        price = update.trigger_price
        trigger = f" at trigger {money(price, places)}" if price > 0 else ""
        # E68: said only of a stop that rests on (orders.TRIGGER_SETTLE_S): the price went past
        # its limit, and nothing closes the position until he does.
        limit = getattr(update, "price", 0.0)
        waits = f"It waits at its limit {money(limit, places)}. " if limit > 0 else ""
        body = (
            f"{action}{total} {name}{trigger}, not filled yet{meta}. {waits}"
            "If the price has gone past it, change the order in Orders or exit in Positions."
        )
    else:
        raise ValueError(f"unknown alert kind {kind!r}")
    label = LABELS[kind]
    if update.sandbox:
        label = f"Sandbox {label[0].lower()}{label[1:]}"
    return f"{label}: {body}{FOUND_LATER if found_later else ''}"


#: Lines of the order lane that are not an order's own news: listed after those that are (N17.1:
#: "held", what a fill left of its position, is one of them).
AFTER_ORDER_ALERTS = frozenset({"leftover", "excess", "held"})


def held_line(symbol: str, before: int, after: int, today: date) -> str | None:
    """What fills left of their position (N17.1), the line sent after the fills' own once the
    positions were read: closed, new, larger, smaller, or turned short or long, with its size.
    ``before`` and ``after``: the signed quantity held, in units, before the fills and after them.
    None when nothing changed. Never a money figure: the journal's close-of-day figures stay the
    one source of P&L (owner decision O9). A short is said as a trader says it, never "you hold"."""
    if before == after:
        return None
    name = instrument(symbol, today)
    if after == 0:
        return f"Position closed: {name}."
    now = (
        f"you now hold {quantity(after)}" if after > 0 else f"you are now short {quantity(-after)}"
    )
    if before == 0:
        label = "New position"
    elif (before > 0) != (after > 0):
        label = f"Position turned {'long' if after > 0 else 'short'}"
    else:
        label = "Position larger" if abs(after) > abs(before) else "Position smaller"
    return f"{label}: {name}, {now}."


def _order_words(order, places: int) -> tuple[str, bool]:
    """'SELL stop for 65 (trigger ₹88.00)' and whether it is a stop, for one working order."""
    side = clean(order.get("action"), 8).upper() or "ORDER"
    kind = " ".join(str(order.get("pricetype") or "").upper().replace("_", " ").split())
    left = quantity(int(order.get("remaining") or 0))
    if kind in STOP_TYPES:
        trigger = float(order.get("trigger_price") or 0)
        at = f" (trigger {money(trigger, places)})" if trigger > 0 else ""
        return f"{side} stop for {left}{at}", True
    price = float(order.get("price") or 0)
    at = f" (at {money(price, places)})" if price > 0 else ""
    return f"{side} limit order for {left}{at}", False


def leftover_line(symbol: str, exchange: str, held: int, effect: str, orders: list, today: date):
    """A closing order left working after the position it closed is gone or has flipped (M5.20):
    what it would do if it filled, and where to cancel it. ``orders``: mappings with ``action``,
    ``remaining``, ``pricetype``, ``trigger_price`` and ``price``. Nothing is cancelled here."""
    name = instrument(symbol, today)
    places = 4 if clean(exchange, 12).upper() in CURRENCY_EXCHANGES else 2
    way = "long" if effect.endswith("long") else "short"
    words = [_order_words(order, places) for order in orders]
    one = len(words) == 1
    if one:
        text, stop = words[0]
        still = f"your {'older ' if held else ''}{text} is still working"
        when = "If it triggers" if stop else "If it fills"
    else:
        listed = "; ".join(text for text, _stop in words)
        older = "older " if held else ""
        still = f"{quantity(len(words))} of your {older}orders are still working: {listed}"
        when = "If one fills"
    if held:
        start = f"you are now {way} {quantity(abs(held))} {name}, and {still}"
        does = f"it would add to the {way} you now hold"
    else:
        start = f"{name} is closed, but {still}"
        does = f"it opens a new {way} position"
    label = "Order left working" if one else "Orders left working"
    return f"{label}: {start}. {when} {does}. Cancel {'it' if one else 'them'} in Orders."


def excess_line(symbol: str, held: int, stop: bool, covered: int, excess: int, today: date,
                *, shares: bool = False) -> str:  # fmt: skip
    """Working stops (or limit orders) on the closing side that add up to more than is held.
    ``shares``: all of them sell shares for delivery, which opens no short; the shares he holds
    from an earlier day are not read here, so it says only where the extra ones can come from
    (E61)."""
    name = instrument(symbol, today)
    side, way = ("SELL", "short") if held > 0 else ("BUY", "long")
    kind = "stops" if stop else "limit orders"
    # A short is said as a trader says it (v0.23.0 server review L5), never "you hold".
    have = f"you hold {quantity(abs(held))}" if held > 0 else f"you are short {quantity(abs(held))}"
    label = "More than you hold" if held > 0 else "More than you are short"
    does = (
        f"The extra {quantity(excess)} can only come from your holdings"
        if shares
        else f"The extra {quantity(excess)} would open a {way} position"
    )
    return (
        f"{label}: {name}: {have}, but {side} {kind} for {quantity(covered)} are working. {does}. "
        "Cancel or reduce one in Orders."
    )


#: What the order book said about a pause, and what the owner can do when it could not say.
BOOK_AFTER_PAUSE = {
    "checked": "the order book was checked",
    "unreadable": "the order book could not be read; open Orders in the app to check",
    "sandbox": (
        "OpenAlgo is in Analyze mode, so the Upstox order book could not be checked; "
        "open it in the Upstox app"
    ),
}


def gap_line(start: datetime, end: datetime, book: str) -> str:
    """The pause in the stream, and what the order book said about it (BOOK_AFTER_PAUSE)."""
    start, end = start.astimezone(IST), end.astimezone(IST)
    return f"Order alerts paused {start:%H:%M:%S} to {end:%H:%M:%S} IST; {BOOK_AFTER_PAUSE[book]}."


def compose(lines: list[str], first: datetime, last: datetime, dropped: int = 0) -> str:
    """The Telegram message: brand header, the lines, then the IST time (or range)."""
    first, last = first.astimezone(IST), last.astimezone(IST)
    when = f"{first:%H:%M:%S}"
    if last - first >= SAME_MOMENT:
        when = f"{first:%H:%M:%S} to {last:%H:%M:%S}"
    parts = [BRAND, *lines]
    if dropped:
        parts.append(
            f"{quantity(dropped)} more order updates could not be listed here. "
            "The order book has them."
        )
    parts.append(f"{when} IST")
    return "\n".join(parts)
