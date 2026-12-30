"""A closing order left working with no position behind it, told once on Telegram (M5.20, M6.8).

A stop and a target placed by hand for one position are two separate orders. When one fills, the
other still works, and a SELL stop left on an option that is no longer held opens a short. After
a fill this desk looks once and says so. It never cancels, modifies or places anything: it reads
two books and writes one line.

    a fill told by the tracker (stream or the re-sync after a pause), live orders only
      -> note(): bookkeeping only, in the data path; the fill is already queued for Telegram
      -> SETTLE_S later, on this desk's own task: positions FIRST, then the order book and the
         trade book (resync.read_held), through the service's one HTTP client
      -> what is held: sudarshan/books/fills.py (the rows corrected by the fills)
      -> the rule: sudarshan/books/cover.py, the one the phone's card runs too (never a copy)
      -> claimed once in alerts.db by (instrument, what is said, the order ids named)
      -> one line in the order lane, sent after any order alert that waits

What starts a look is an order event; there is no timer of its own. One more look AGAIN_S later is
made only when the first could not be worked out or the positions row had not taken the fill yet.
At most MAX_WAITING instruments wait for a look or are being looked at, the further looks among
them; a fill on one more is not looked at, and the log says to open Orders.

Told when a fill leaves the instrument flat or flipped while an older order on the fill's side
still works, and when working stops (or working limit orders) on the closing side add up to more
than is held. An order placed after the last fill is a new idea (a breakout entry) and is never
named: that is the rule's, not this module's. Analyze mode is never told here (the phone's card
shows the sandbox's): a sandbox update starts no look, and a sandbox book ends one.

The rows are OpenAlgo's mapped ones, so they are put into the shape ``fills.held_by_product``
reads: an instrument is its exchange and symbol, an order's filled quantity is the trade book's
sum (a complete order: its quantity), and an order whose fill cannot be told makes the answer
"not checked", which sends nothing. A delivery sale on NSE or BSE with no delivery position
bought today behind it sells from holdings, which no positions row backs: it is marked
``holdings`` and left out, exactly as the phone marks it (``books/coverBooks.ts``).

When a fill happened: the moment this service heard it on the stream when it did, else the
order's and its trades' own times from the books. A working order's time is the book's.

What the fills left (N17.1). The same look says what is held now, on a line after the fill's own,
in the Pacer's positions lane (outbox.PositionLane), never in the order lane's minute, so a fill's
own line waits at most one gap behind it (review M2): "Position closed: ...", "Position turned
short: ..., you are now short 65." The desk keeps, in memory and for today only, every fill it was
told (``note``: the stream, part fills too, or the order book after a pause) and what the book
showed filled after a pause (``learn``), and per instrument the signed quantity the fills told
since its last look moved, product by product. Held before = held now less that. It is said only
when the books show exactly the fills told, no more and no less (``held_tail``): one the stream has
not told yet, or one the books have not taken yet, means "before" cannot be read off the books, so
nothing is said (the second case is looked at again once). Never for a delivery holding on NSE or
BSE (holdings are not read), nor while one product of the instrument is long and another short,
before the fills or after them (v0.24.0 review L3: long 65 MIS and short 65 NRML, the MIS long
closed, read as "New position: ..., you are now short 65" of a short held all along), nor in
Analyze mode.

Bounded, and never a wrong line past the bound (review M1's left part): the fills known and the
working orders in doubt are kept up to MAX_HEARD a day. One forgotten to make room would be
counted again from nothing (a part-filled order filling later read as all new: "Position turned
long" of a long), so past it no Position line is said for the rest of the day, nothing more is
kept, and the log says so once (``lines_off_today`` on /health). The lane that sends the lines
keeps at most one a contract and MAX_PENDING in all, and says when it drops one.

A look that read the books and was not waiting for them to take a fill makes what they show
filled the base (v0.24.0 review M1), whether it said a line or not: a later fill counts only what
is new. Else a fill the desk never knew (a part fill before a restart whose trade book could not
be read, a fill told late or out of order) was counted again with the next one, and "Position
turned long" said of a position that was never short. A working order whose fill the re-sync could
not read is not known at all until a look reads it: a fill told for it before then says nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import math
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime

from sudarshan.autologin.schedule import IST
from sudarshan.books.cover import CASH_EXCHANGES, cover, held_for_rule
from sudarshan.books.fills import held_by_product

from . import messages
from .orders import Alert, classify, parse, state_of
from .outbox import Throttle
from .resync import BookUnavailable, HeldBooks, fills_by_order
from .store import Store, StoreFailed

log = logging.getLogger("sudarshan.alerts")

#: After a fill, before the books are read: the broker's books settle within this.
SETTLE_S = 2.0
#: The one further look, when the first could not be worked out or the row lagged.
AGAIN_S = 60.0
#: Alert kinds that change what is held for good (a part fill still working changes it again).
FILL_KINDS = ("filled", "part_cancelled")
#: N17.1: alert kinds that carry an order's filled quantity (a rejection can follow a part fill).
TOLD_KINDS = ("filled", "part", "part_cancelled", "rejected")
LEFTOVER, EXCESS, HELD = "leftover", "excess", "held"
#: Instruments waiting for a look or being looked at, and fill moments remembered, at most. A
#: further look is never refused: it takes the place its instrument kept while it was looked at.
#: MAX_HEARD also bounds the day's fills known and the working orders in doubt (N17.1): past it no
#: Position line is said until the next day, since one forgotten would be counted again.
MAX_WAITING = 200
MAX_HEARD = 2000
#: The log's words when the day's fills pass MAX_HEARD (review M1's left part), and when the
#: working orders whose fills a re-sync could not read pass it (v0.25.0 review L5: that had said
#: "orders filled" too). The number is written with its separators ("2,000").
LINES_OFF = (
    "More than %s orders filled today: the line saying what a fill left of its position is off "
    "until tomorrow, as this service can no longer count them all. Open Positions in the app to "
    "see what is held."
)
LINES_OFF_DOUBT = (
    "More than %s working orders today had fills that could not be read after a pause: the line "
    "saying what a fill left of its position is off until tomorrow, as this service can no longer "
    "count them all. Open Positions in the app to see what is held."
)
_FINAL = ("complete", "rejected", "cancelled")
_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%b-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
    "%H:%M:%S %d-%m-%Y",
)


def _word(value) -> str:
    return str(value or "").strip().upper()


def instrument_key(exchange, symbol) -> str:
    return f"{_word(exchange)}:{_word(symbol)}"


def _product(row: dict) -> str:
    """The row's product; Upstox's carry-forward product can read CNC on a derivative."""
    product = _word(row.get("product"))
    derivative = _word(row.get("exchange")) in messages.DERIVATIVE_EXCHANGES
    return "NRML" if product == "CNC" and derivative else product


#: The same rule for the alerts on a position (market/positions.py).
product_of = _product


def _pricetype(row: dict) -> str:
    kind = " ".join(_word(row.get("pricetype")).replace("_", " ").split())
    return messages.STOP_TYPES.get(kind, kind)


def _count(value) -> int | None:
    """A whole number of zero or more, or None when the row does not say."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):  # v0.23.0 server review L2: int(inf) raises
        return None
    return int(number) if number >= 0 and number == int(number) else None


def moment(text, today: date) -> float | None:
    """A book's timestamp as seconds, read as IST; a bare time of day is today's. None when it
    cannot be read (the rule then never names that order)."""
    text = " ".join(str(text or "").split())
    if not text:
        return None
    for pattern in _TIME_FORMATS:
        with contextlib.suppress(ValueError):
            return datetime.strptime(text, pattern).replace(tzinfo=IST).timestamp()
    with contextlib.suppress(ValueError):
        at = datetime.strptime(text, "%H:%M:%S").time()
        return datetime.combine(today, at, IST).timestamp()
    return None


@dataclass(frozen=True)
class Judged:
    """One instrument against the books: the rule's answer, whether a positions row had not taken
    a fill yet, and the working orders by id (the book's row, with ``remaining``)."""

    answer: dict
    lagging: bool
    working: dict[str, dict]
    symbol: str
    exchange: str
    #: Whether the books name this instrument at all (review L7): a fill was just told for it,
    #: so its own order must be there. False: the stream's name is not the books' name.
    matched: bool = True
    #: N17.1: each of its orders' filled quantity as the books show it (None: cannot be told).
    fills: dict[str, int | None] = field(default_factory=dict)
    #: N17.1: what is held in each product, as worked out before the cover rule's reading of it.
    by_product: dict[str, int] | None = None


def judge(
    key: str, books: HeldBooks, heard: dict[str, float], today: date, now: float | None = None
) -> Judged:
    """The cover rule for one instrument, from OpenAlgo's rows (see the module's text). Pure.

    ``now`` (epoch seconds) is asked only for an instrument the positions do not list at all: it
    is read from its fills while they are fresh, and "not checked" once a fill is older than
    Upstox takes to list a trade, or with no clock (``sudarshan.books.fills.row_overdue``): what
    was carried from yesterday is in no book, so "closed" or "turned short" cannot be said."""
    fills = None if books.trades is None else fills_by_order(books.trades)
    trade_at: dict[str, float] = {}
    for trade in books.trades or []:
        if isinstance(trade, dict) and (at := moment(trade.get("timestamp"), today)) is not None:
            order_id = str(trade.get("orderid") or "")
            trade_at[order_id] = max(at, trade_at.get(order_id, 0.0))
    rows = [
        {
            "instrument_token": key,
            "product": _product(row),
            "quantity": row.get("quantity"),
            "day_buy_quantity": row.get("day_buy_quantity"),
            "day_sell_quantity": row.get("day_sell_quantity"),
        }
        for row in books.positions
        if isinstance(row, dict) and instrument_key(row.get("exchange"), row.get("symbol")) == key
    ]
    raw, working, last_fill, fills_shown = [], {}, None, {}
    symbol = exchange = ""
    matched = bool(rows)
    for order in books.orders:
        if not isinstance(order, dict):
            continue
        if instrument_key(order.get("exchange"), order.get("symbol")) != key:
            continue
        symbol, exchange = str(order.get("symbol") or ""), str(order.get("exchange") or "")
        matched = True
        order_id = str(order.get("orderid") or "")
        state = state_of(order.get("order_status"))
        total = _count(order.get("quantity"))
        if state == "complete":
            filled = total
        elif state in ("rejected", "trigger_pending"):
            filled = 0
        elif order.get("filled_quantity") is not None:
            filled = _count(order.get("filled_quantity"))
        else:
            filled = None if fills is None else fills.get(order_id, (0, 0.0))[0]
        fills_shown[order_id] = filled
        placed = moment(order.get("timestamp"), today)
        when = max(heard.get(order_id, 0.0), placed or 0.0, trade_at.get(order_id, 0.0))
        raw.append(
            {
                "instrument_token": key,
                "exchange": exchange,
                "transaction_type": order.get("action"),
                "product": _product(order),
                "filled_quantity": filled,
                "status": "",
                # When it filled, as far as is known, in the form fills.age reads.
                "exchange_timestamp": (
                    datetime.fromtimestamp(when, IST).strftime("%Y-%m-%d %H:%M:%S")
                    if filled and when > 0
                    else None
                ),
            }
        )
        if filled:
            if when > 0 and (last_fill is None or when >= last_fill["at"]):
                last_fill = {"side": order.get("action"), "at": when, "quantity": filled}
        if state in _FINAL:
            continue
        left = None if total is None or filled is None or filled > total else total - filled
        working[order_id] = {**order, "remaining": left, "placed_at": placed}
    try:
        held = held_by_product(rows, raw, key, now)
    except OverflowError:  # a quantity that is not a finite number (review L2): not checked
        held = None
    # SUDARSHAN v0.27.0 review 1: a product traded today that the positions do not list, and
    # that the day's fills alone leave at nothing, is not "flat": what was carried from yesterday
    # is in no book when its row is missing (Upstox can answer with success and no row). Not
    # checked, and looked at once more; a new position not listed yet is read from its fills.
    # row_overdue (in held_by_product, above) says the same of an instrument with no row at all
    # once a fill is old; this holds from the first second, and for one product of several.
    listed = {row["product"] for row in rows}
    traded = {order["product"] for order in raw if order["filled_quantity"]}
    if held is not None and any(held.get(product, 0) == 0 for product in traded - listed):
        held = None
    as_read = sum(row["quantity"] for row in rows) if _readable(rows) else None
    lagging = held is not None and as_read is not None and sum(held.values()) != as_read
    inputs = [
        {
            "id": order_id,
            "side": order.get("action"),
            "remaining": order["remaining"],
            "pricetype": _pricetype(order),
            "product": _product(order),
            "placed_at": order["placed_at"],
            # A delivery sale with no delivery position bought today behind it sells from holdings.
            "holdings": _word(order.get("exchange")) in CASH_EXCHANGES
            and _product(order) == "CNC"
            and _word(order.get("action")) == "SELL"
            and not ((held or {}).get("CNC", 0) > 0),
        }
        for order_id, order in working.items()
    ]
    if not symbol and rows:
        exchange, _, symbol = key.partition(":")
    by_product = None if held is None else dict(held)
    # A cash delivery quantity below zero is a sale from holdings, not a short (review M2).
    held = held_for_rule(key.partition(":")[0], held)
    answer = cover(held, inputs, last_fill)
    return Judged(answer, lagging, working, symbol, exchange, matched, fills_shown, by_product)


def held_tail(
    judged: Judged, told: dict[str, int], moved: Mapping[str, int] | None, today: date
) -> tuple[str | None, bool]:
    """N17.1: the line saying what the fills told since the instrument's last look left of its
    position, and whether a further look may still say it. Pure.

    ``told``: every fill this desk knows of the instrument's orders today, by order id (told, or
    learned from the book after a pause); ``moved``: the signed units the fills told since its last
    look moved, by product (None: a fill whose side or product could not be read). Held before is
    held now less ``moved``, so the books must show exactly the fills known: one more (the stream
    has not told it yet) and what was held before cannot be read off them; one fewer (the books
    have not taken it yet) and a further look may say it."""
    answer = judged.answer
    total = None if moved is None else sum(moved.values())
    if not total or not judged.matched or not answer["checked"]:
        return None, False
    shown = {order_id: filled for order_id, filled in judged.fills.items() if filled != 0}
    known = {order_id: filled for order_id, filled in told.items() if filled}
    if any(filled is None for filled in shown.values()):
        return None, False
    if any(shown.get(order_id, 0) < filled for order_id, filled in known.items()):
        return None, True
    if shown != known:
        return None, False
    products = judged.by_product or {}
    if _word(judged.exchange) in CASH_EXCHANGES and "CNC" in products:
        return None, False  # a delivery holding: what is held in holdings is not read here
    before = {product: products.get(product, 0) - moved.get(product, 0)
              for product in {*products, *moved}}  # fmt: skip
    if _two_ways(products) or _two_ways(before):
        return None, False  # long in one product, short in another: not one position (L3)
    after = answer["held"]
    return messages.held_line(judged.symbol, after - total, after, today), False


def _two_ways(held: Mapping[str, int]) -> bool:
    """Long in one product and short in another."""
    return len({quantity > 0 for quantity in held.values() if quantity}) > 1


def _moves(moved: Mapping[str, int] | None) -> bool:
    """Whether the fills told since a look moved anything, or something that cannot be read."""
    return moved is None or any(moved.values())


def _readable(rows: list[dict]) -> bool:
    return all(
        isinstance(row["quantity"], (int, float)) and not isinstance(row["quantity"], bool)
        for row in rows
    )


def _sells_shares(judged: Judged, orders: list[dict]) -> bool:
    """Whether these orders all sell shares for delivery, which opens no short (E61)."""
    return _word(judged.exchange) in CASH_EXCHANGES and all(
        _word(order.get("action")) == "SELL" and _word(order.get("product")) == "CNC"
        for order in orders
    )


def lines(judged: Judged, today: date) -> list[tuple[str, tuple[str, ...], str]]:
    """(what is said, the order ids named, the line) for everything the answer is worth telling."""
    answer, out = judged.answer, []
    if not answer["checked"]:
        return out
    named = [judged.working[i] for i in answer["leftover"] if i in judged.working]
    if named and answer["effect"]:
        orders = [{**order, "pricetype": _pricetype(order)} for order in named]
        text = messages.leftover_line(
            judged.symbol, judged.exchange, answer["held"], answer["effect"], orders, today
        )
        out.append((LEFTOVER, tuple(sorted(answer["leftover"])), text))
    for kind, stop in (("stop", True), ("target", False)):
        excess = answer[f"excess_{kind}"]
        if excess > 0:
            closing = [judged.working[i] for i in answer[f"{kind}s"] if i in judged.working]
            text = messages.excess_line(
                judged.symbol, answer["held"], stop, answer[f"covered_{kind}"], excess, today,
                shares=_sells_shares(judged, closing),
            )  # fmt: skip
            out.append((f"{EXCESS}_{kind}", tuple(sorted(answer[f"{kind}s"])), text))
    return out


def claim_key(key: str, said: str, order_ids: tuple[str, ...]) -> str:
    """The once-only record's name: the instrument, what is said and the orders named."""
    digest = hashlib.sha256("\n".join((key, said, *order_ids)).encode()).hexdigest()[:40]
    return f"{LEFTOVER}:{digest}"


@dataclass
class _Look:
    at: float  # monotonic
    again: bool  # this is the further look: none follows it


class LeftoverDesk:
    """Looks after fills, and queues what the rule names, once each.

    Args:
        store: The service's store (the once-only claims live in its ``sent`` table).
        read: Reads the positions, then the orders and trades; raises BookUnavailable.
        queue: Takes the alerts for the order lane (the service's own queue).
        clock: The service clock (aware datetimes).
    """

    def __init__(
        self,
        store: Store,
        read: Callable[[], Awaitable[HeldBooks]],
        queue: Callable[[list[Alert]], None],
        clock: Callable[[], datetime],
    ):
        self.store, self.read, self.queue, self.clock = store, read, queue, clock
        self._due: dict[str, _Look] = {}
        #: The instruments of the look under way (v0.23.0 audit a): they keep their places under
        #: MAX_WAITING while the books are read, so a further look put back never passes it.
        self._looking: frozenset[str] = frozenset()
        self._heard: OrderedDict[str, float] = OrderedDict()
        # N17.1: today's fills known, by order id (instrument key, filled), and per instrument the
        # signed units the fills told since its last look moved, by product (None: a side or a
        # product not read; review L3 reads the products before the fills too).
        self._known: OrderedDict[str, tuple[str, int]] = OrderedDict()
        self._moved: dict[str, dict[str, int] | None] = {}
        #: Review M1: working orders whose fill the re-sync could not read, until a look reads it.
        self._doubt: OrderedDict[str, str] = OrderedDict()
        self._day: date | None = None
        #: The day the fills known (or the orders in doubt) passed MAX_HEARD: no Position line is
        #: said for the rest of it, and nothing more is kept (review M1's left part).
        self._full: date | None = None
        self._wake = asyncio.Event()
        self._closing = False
        #: SUDARSHAN N10.4 (leftover_cancel.py): asked first about an order left working, while its
        #: setting is on; the line is then its to claim and send. None: told only, as always.
        self.cancel = None
        self.throttle = Throttle(300.0)
        self.stats = {"looks": 0, "told": 0, "not_checked": 0, "unread": 0, "held": 0}

    def note(self, message: dict, alerts: list[Alert], *, heard: bool = True) -> None:
        """A fill was told: look at its instrument soon. Bookkeeping only (no I/O, no await), so
        the data path is not held. ``heard``: it came on the stream now, not from the book."""
        if str(message.get("mode") or "").lower() == "analyze":
            return  # Telegram speaks of Live only; the phone's card shows the sandbox's
        key = instrument_key(message.get("exchange"), message.get("symbol"))
        order_id = str(message.get("orderid") or "")
        if key == ":" or not order_id:
            return
        told = [alert.filled for alert in alerts if alert.kind in TOLD_KINDS]
        if told:  # N17.1: a part fill too, though it starts no look
            self._know(key, order_id, max(told), _word(message.get("action")), _product(message))
        if not any(alert.kind in FILL_KINDS for alert in alerts):
            return
        if heard:
            self._heard[order_id] = self.clock().timestamp()
            self._heard.move_to_end(order_id)
            while len(self._heard) > MAX_HEARD:
                self._heard.popitem(last=False)
        if key not in self._due and key not in self._looking and self._in_care() >= MAX_WAITING:
            self.throttle(logging.WARNING, "full", "Too many fills at once to check each for "
                          "orders left working; open Orders in the app to check")  # fmt: skip
            return
        self._due[key] = _Look(time.monotonic() + SETTLE_S, again=False)
        self._wake.set()

    def learn(self, message: dict, fills_read: bool = True) -> None:
        """N17.1: what the order book shows filled after a pause, known before anything told from
        now on (a fill it shows that the tracker found new was noted first). ``fills_read``: False
        when the trade book could not be read, so a working order's part fill is not known (review
        M1). Bookkeeping only."""
        update = parse(message)
        if update is None or update.sandbox:
            return
        decision = classify(update, "all")
        key = instrument_key(message.get("exchange"), message.get("symbol"))
        order_id = str(message.get("orderid") or "")
        if key == ":" or not order_id:
            return
        if decision and decision[1]:
            self._know(key, order_id, decision[1], None)
        if fills_read:
            self._doubt.pop(order_id, None)  # its fill as the books show it is known now
        elif update.state == "working":
            self._new_day()
            if self._full == self._day:
                return
            if order_id not in self._doubt and len(self._doubt) >= MAX_HEARD:
                self._lines_off(LINES_OFF_DOUBT)  # a doubt forgotten: its fill counted whole
                return
            self._doubt[order_id] = key
            self._doubt.move_to_end(order_id)

    def _new_day(self) -> None:
        """Today's fills only: at the first word of a new day, nothing of yesterday is known."""
        today = self.clock().astimezone(IST).date()
        if today != self._day:
            self._known.clear()
            self._moved.clear()
            self._doubt.clear()
            self._day = today

    def _know(
        self, key: str, order_id: str, filled: int, side: str | None, product: str = ""
    ) -> None:
        """Keep a fill known. ``side`` None: learned, not told, so it moves nothing. A fill told
        for an order in doubt, or whose product is not read, moves what cannot be said (review M1,
        L3)."""
        self._new_day()
        if self._full == self._day:
            return  # past the day's cap: nothing is said, so nothing more is kept
        before = self._known.get(order_id, (key, 0))[1]
        if filled <= before:
            return
        if order_id not in self._known and len(self._known) >= MAX_HEARD:
            # A fill forgotten to make room would be counted again from 0 (a part fill's order
            # filling later read as all new): what fills left could not be said truly any more.
            self._lines_off(LINES_OFF)
            return
        self._known[order_id] = (key, filled)
        self._known.move_to_end(order_id)
        if side is not None:
            sign = None if order_id in self._doubt else {"BUY": 1, "SELL": -1}.get(side)
            moved = self._moved.get(key, {})
            self._moved[key] = (
                None
                if sign is None or moved is None or not product
                else {**moved, product: moved.get(product, 0) + sign * (filled - before)}
            )

    def _known_of(self, key: str) -> dict[str, int]:
        return {order_id: filled for order_id, (k, filled) in self._known.items() if k == key}

    def _lines_off(self, words: str) -> None:
        """Review M1's left part: past MAX_HEARD a day, no Position line until the next day. What
        was kept goes (memory stays bounded), and the log says so once a day, in ``words``: the
        fills known, or the orders in doubt, passed the cap."""
        self._full = self._day
        self._known.clear()
        self._moved.clear()
        self._doubt.clear()
        log.warning(words, messages.quantity(MAX_HEARD))

    def health(self) -> dict:
        today = self.clock().astimezone(IST).date()
        return {**self.stats, "waiting": len(self._due), "lines_off_today": self._full == today}

    def close(self) -> None:
        """At a stop (v0.25.0 review L2): no look starts from now. One already reading the books
        finishes and queues its lines; the lanes' flushes wait for it while ``busy``."""
        self._closing = True
        self._wake.set()

    def busy(self) -> bool:
        """A look is reading the books: its lines may still be queued."""
        return bool(self._looking)

    async def run(self) -> None:
        """Look when a noted instrument is due, until cancelled or closed."""
        while not self._closing:
            self._wake.clear()
            now = time.monotonic()
            ready = {key: look for key, look in self._due.items() if look.at <= now}
            if not ready:
                wait = min((look.at - now for look in self._due.values()), default=None)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), wait)
                continue
            for key in ready:
                del self._due[key]
            self._looking = frozenset(ready)
            try:
                await self._look(ready)
            except Exception:  # a bug must cost one look, never the desk
                self.throttle.exception("look", "checking for orders left working failed")
            finally:
                self._looking = frozenset()

    async def _look(self, ready: dict[str, _Look]) -> None:
        self.stats["looks"] += 1
        try:
            books = await self.read()
        except BookUnavailable as exc:
            self.stats["unread"] += 1
            self.throttle(
                logging.INFO, "unread",
                "Orders left working were not checked (%d times since this service started): %s",
                self.stats["unread"], exc,
            )  # fmt: skip
            self._again(ready)
            self._forget(key for key, look in ready.items() if look.again)  # N17.1: unsaid
            return
        if not books.live:
            self._forget(ready)
            return
        # No await from here to the queue: a cancelled desk must not leave a notice claimed in
        # the store and never queued.
        now = self.clock()
        today = now.astimezone(IST).date()
        again, told = {}, []
        for key, look in ready.items():
            judged = judge(key, books, self._heard, today, now.timestamp())
            # N17.1: the window is taken after the read, so it and the fills known are both as
            # they stand now; a further look gets it back when this one could not say it.
            moved = self._moved.pop(key, {})
            tail, retry = held_tail(judged, self._known_of(key), moved, today)
            unsaid = retry or not judged.matched or not judged.answer["checked"]
            if unsaid and (not look.again or key in self._due) and _moves(moved):
                self._moved[key] = moved
            if not unsaid:  # review M1: what the books show filled is the base from now on
                self._settle(key, judged.fills)
            if retry:
                again[key] = look
            if tail:
                self.stats["held"] += 1
                told.append(Alert(f"{HELD}:{key}", HELD, 0, tail, now))
            if not judged.matched:
                # The stream named the instrument in a way the books do not (review L7): that
                # is "not checked", counted and said, never "checked, nothing left".
                self.stats["not_checked"] += 1
                again[key] = look
                if look.again:
                    self.throttle(
                        logging.INFO, "not-named",
                        "A fill's instrument was not found in the order book under the name the "
                        "stream gave (%d not checked since this service started): nothing is "
                        "said about orders left working", self.stats["not_checked"],
                    )  # fmt: skip
                continue
            if not judged.answer["checked"]:
                self.stats["not_checked"] += 1
                again[key] = look
                if look.again:
                    self.throttle(
                        logging.INFO, "not-checked",
                        "What is held could not be worked out from the books (%d times since "
                        "this service started): "
                        "nothing is said about orders left working", self.stats["not_checked"],
                    )  # fmt: skip
                continue
            if judged.lagging:
                again[key] = look
            for said, order_ids, text in lines(judged, today):
                name = claim_key(key, said, order_ids)
                if said == LEFTOVER and self._handed_on(judged, order_ids, name, text, today):
                    continue  # SUDARSHAN N10.4: asked about first, then told
                if self._claim(name, said, now):
                    told.append(Alert(name, said.partition("_")[0], 0, text, now))
        self._again(again)
        if told:
            self.stats["told"] += sum(1 for alert in told if alert.kind != HELD)
            self.queue(told)

    def _handed_on(self, judged: Judged, order_ids, name: str, text: str, today: date) -> bool:
        """SUDARSHAN N10.4: whether OpenAlgo is asked to cancel these first. Only for a position
        that has closed (never one that has turned round), and only while the setting is on."""
        if self.cancel is None or judged.answer["held"] != 0:
            return False

        def line_for(some: tuple[str, ...]) -> str:
            answer = {**judged.answer, "leftover": [i for i in order_ids if i in some]}
            only = lines(replace(judged, answer=answer), today)
            return next((line for said, _ids, line in only if said == LEFTOVER), text)

        return self.cancel.take(
            judged.exchange, judged.symbol, order_ids, name, text, line_for,
            lambda: self._claim(name, LEFTOVER, self.clock()),
        )  # fmt: skip

    def _settle(self, key: str, fills: dict[str, int | None]) -> None:
        """Review M1: each order's fill as the books show it is known (never lowered), and no
        longer in doubt; one the books cannot tell stays as it was."""
        for order_id, filled in fills.items():
            if filled is None:
                continue
            if filled:
                self._know(key, order_id, filled, None)
            self._doubt.pop(order_id, None)

    def _forget(self, keys) -> None:
        """N17.1: what these instruments' fills moved will not be said (no further look), unless a
        newer fill has asked for its own look meanwhile, which then says it with its own."""
        for key in [key for key in keys if key not in self._due]:
            self._moved.pop(key, None)

    def _again(self, looks: dict[str, _Look]) -> None:
        """The one further look, unless a newer fill has asked for its own already. It takes the
        place the instrument kept while it was looked at, so the count stays within the cap."""
        for key, look in looks.items():
            if not look.again and key not in self._due:
                self._due[key] = _Look(time.monotonic() + AGAIN_S, again=True)

    def _in_care(self) -> int:
        """Instruments waiting for a look or being looked at: what MAX_WAITING bounds."""
        return len(self._due) + sum(1 for key in self._looking if key not in self._due)

    def _claim(self, name: str, said: str, now: datetime) -> bool:
        for _try in (1, 2):  # after StoreFailed the store answers from memory: once more
            try:
                with self.store.transaction() as tx:
                    return tx.claim(name, said, 0, now)
            except StoreFailed:
                continue
        return False
