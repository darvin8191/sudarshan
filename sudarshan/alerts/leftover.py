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
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import math
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime

from sudarshan.autologin.schedule import IST
from sudarshan.books.cover import CASH_EXCHANGES, cover, held_for_rule
from sudarshan.books.fills import held_by_product

from . import messages
from .orders import Alert, state_of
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
LEFTOVER, EXCESS = "leftover", "excess"
#: Instruments waiting for a look, and fill moments remembered, at most.
MAX_WAITING = 200
MAX_HEARD = 2000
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


def judge(key: str, books: HeldBooks, heard: dict[str, float], today: date) -> Judged:
    """The cover rule for one instrument, from OpenAlgo's rows (see the module's text). Pure."""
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
    raw, working, last_fill = [], {}, None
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
        raw.append(
            {
                "instrument_token": key,
                "transaction_type": order.get("action"),
                "product": _product(order),
                "filled_quantity": filled,
                "status": "",
            }
        )
        placed = moment(order.get("timestamp"), today)
        if filled:
            when = max(heard.get(order_id, 0.0), placed or 0.0, trade_at.get(order_id, 0.0))
            if when > 0 and (last_fill is None or when >= last_fill["at"]):
                last_fill = {"side": order.get("action"), "at": when, "quantity": filled}
        if state in _FINAL:
            continue
        left = None if total is None or filled is None or filled > total else total - filled
        working[order_id] = {**order, "remaining": left, "placed_at": placed}
    try:
        held = held_by_product(rows, raw, key)
    except OverflowError:  # a quantity that is not a finite number (review L2): not checked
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
    # A cash delivery quantity below zero is a sale from holdings, not a short (review M2).
    held = held_for_rule(key.partition(":")[0], held)
    return Judged(cover(held, inputs, last_fill), lagging, working, symbol, exchange, matched)


def _readable(rows: list[dict]) -> bool:
    return all(
        isinstance(row["quantity"], (int, float)) and not isinstance(row["quantity"], bool)
        for row in rows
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
            text = messages.excess_line(
                judged.symbol, answer["held"], stop, answer[f"covered_{kind}"], excess, today
            )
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
        self._heard: OrderedDict[str, float] = OrderedDict()
        self._wake = asyncio.Event()
        self.throttle = Throttle(300.0)
        self.stats = {"looks": 0, "told": 0, "not_checked": 0, "unread": 0}

    def note(self, message: dict, alerts: list[Alert], *, heard: bool = True) -> None:
        """A fill was told: look at its instrument soon. Bookkeeping only (no I/O, no await), so
        the data path is not held. ``heard``: it came on the stream now, not from the book."""
        if not any(alert.kind in FILL_KINDS for alert in alerts):
            return
        if str(message.get("mode") or "").lower() == "analyze":
            return  # Telegram speaks of Live only; the phone's card shows the sandbox's
        key = instrument_key(message.get("exchange"), message.get("symbol"))
        order_id = str(message.get("orderid") or "")
        if key == ":" or not order_id:
            return
        if heard:
            self._heard[order_id] = self.clock().timestamp()
            self._heard.move_to_end(order_id)
            while len(self._heard) > MAX_HEARD:
                self._heard.popitem(last=False)
        if key not in self._due and len(self._due) >= MAX_WAITING:
            self.throttle(logging.WARNING, "full", "Too many fills at once to check each for "
                          "orders left working; open Orders in the app to check")  # fmt: skip
            return
        self._due[key] = _Look(time.monotonic() + SETTLE_S, again=False)
        self._wake.set()

    def health(self) -> dict:
        return {**self.stats, "waiting": len(self._due)}

    async def run(self) -> None:
        """Look when a noted instrument is due, until cancelled."""
        while True:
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
            try:
                await self._look(ready)
            except Exception:  # a bug must cost one look, never the desk
                self.throttle(logging.ERROR, "look", "checking for orders left working failed")
                log.debug("leftover look failed", exc_info=True)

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
            return
        if not books.live:
            return
        # No await from here to the queue: a cancelled desk must not leave a notice claimed in
        # the store and never queued.
        now = self.clock()
        today = now.astimezone(IST).date()
        again, told = {}, []
        for key, look in ready.items():
            judged = judge(key, books, self._heard, today)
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
                if self._claim(name, said, now):
                    told.append(Alert(name, said.partition("_")[0], 0, text, now))
        self._again(again)
        if told:
            self.stats["told"] += len(told)
            self.queue(told)

    def _again(self, looks: dict[str, _Look]) -> None:
        """The one further look, unless a newer fill has asked for its own already."""
        for key, look in looks.items():
            if not look.again and key not in self._due:
                self._due[key] = _Look(time.monotonic() + AGAIN_S, again=True)

    def _claim(self, name: str, said: str, now: datetime) -> bool:
        for _try in (1, 2):  # after StoreFailed the store answers from memory: once more
            try:
                with self.store.transaction() as tx:
                    return tx.claim(name, said, 0, now)
            except StoreFailed:
                continue
        return False
