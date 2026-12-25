"""The books behind the alerts on a position (M10.2, D9): when they are read, and what a read settles.

A position is not market data, so it is read through OpenAlgo's own API on 127.0.0.1 with the key the
service holds (the calls of resync.py), and its price never is: that comes with the ticks. While at
least one such alert is Active and the order stream is up, the books are read

- at the start, on a new day, and each time the order stream comes back;
- after every fill heard, a burst of them as one (SETTLE_MS), and again until the books show it;
- every 15 seconds of the session (RESYNC_MS): one call, the positions alone, while nothing was traded.

"Up" is only this service's own link to OpenAlgo: OpenAlgo's stream from Upstox can be reconnecting behind
it, and a fill made then is heard by nobody. So that call compares all that a fill moves in a row (TAKEN),
not the quantity alone: a close and a reopening of the same size show in what was bought and sold today,
in the average price and in the figure booked. Any difference reads the orders too.

The positions are read first, then the order book, then the trade book, as leftover.py reads them, and
what is held is worked out by the same rule (``leftover.judge``, ``sudarshan/books/fills.py``). A read
**settles** a position only when the books agree: the row shows every fill the order book shows, and
the books show every fill the stream told. From a fill until then the alert is not judged (DOUBT,
BEHIND), so a part close never moves its figure by what is no longer held.

OpenAlgo answers with one book at a time: the sandbox's while the app is in Analyze mode, Upstox's
otherwise. An alert keeps the one it was set in (its ``book``) and waits, in words, while the app is in
the other. Its own last look stays with it (the ``Tie``, held.py; market.db's ``alert_position`` across a
restart), so a position closed meanwhile is found when its book can be read again.

``PositionWatch`` holds what was read and hands the engine a table, place -> Row or the reason there is
none (``Market.held``). It runs as one task of the market alerts, sends nothing and decides no fire.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import NamedTuple

from sudarshan.alerts.leftover import instrument_key, judge, product_of
from sudarshan.alerts.market.held import (
    GONE,
    LIVE,
    SANDBOX,
    End,
    Fill,
    Look,
    Row,
    Tie,
    follow,
    row_of,
)
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import position
from sudarshan.alerts.market.sessions import day_key
from sudarshan.alerts.orders import parse
from sudarshan.alerts.resync import (
    ORDERBOOK_PATH,
    POSITIONBOOK_PATH,
    TRADEBOOK_PATH,
    BookUnavailable,
    HeldBooks,
    post_book,
)
from sudarshan.autologin.schedule import IST

log = logging.getLogger("sudarshan.alerts.market")

#: A read waits this long after a fill, and never longer than MOST_WAIT_MS after a burst's first.
SETTLE_MS, MOST_WAIT_MS = 1_000, 2_500
#: The re-sync, from this long before the open of the alerts' own sessions until their end.
RESYNC_MS, BEFORE_OPEN_MS = 15_000, 10 * 60_000
#: After a read that failed or settled nothing: the wait before the next one. Outside those hours
#: nothing is judged, so once these are used up the next read is the one before the open.
RETRY_MS = (1_500, 2_000, 3_000, 5_000, 10_000, RESYNC_MS)
#: What only a fill moves in a row, by Upstox's and the sandbox's names; the price moves none of it.
TAKEN = ("quantity", "average_price", "day_buy_quantity", "day_sell_quantity", "realised",
         "today_realized_pnl")  # fmt: skip
#: A settled row is judged on this long while the reads after it fail and no fill is heard: what
#: keeps the books from being read may keep a fill from being heard too.
KEEP_MS = 60_000
#: Positions that stop listing one no order closed: taken as gone once that has lasted this long
#: inside the session (Upstox can answer with success and no row for a moment).
MISSING_MS = 120_000
#: Fills kept of one contract between two settled looks; past it, "ever flat" is simply not known.
MAX_HEARD = 500
UP, DOWN, OFF = "up", "down", "off"


class Books(NamedTuple):
    """One read: whose book it was, and its rows (orders and trades None: only the positions)."""

    book: str
    positions: list
    orders: list | None = None
    trades: list | None = None


async def read_books(client, base_url: str, api_key: str, full: bool) -> Books:
    """The positions, and with ``full`` the order book and the trade book after them. Raises
    BookUnavailable, also when the app changed its mode between two of them."""
    answer = await post_book(client, base_url, POSITIONBOOK_PATH, api_key)
    rows, book = answer.get("data"), _book_of(answer)
    if not isinstance(rows, list):
        raise BookUnavailable("OpenAlgo's positions came back in an unexpected shape")
    if not full:
        return Books(book, rows)
    answer = await post_book(client, base_url, ORDERBOOK_PATH, api_key)
    data = answer.get("data")
    orders = data.get("orders") if isinstance(data, dict) else None
    if not isinstance(orders, list):
        raise BookUnavailable("OpenAlgo's order book came back in an unexpected shape")
    trades = []  # the sandbox's orders carry their own fills
    if book == LIVE:
        trades = (await post_book(client, base_url, TRADEBOOK_PATH, api_key)).get("data")
        if not isinstance(trades, list):
            raise BookUnavailable("OpenAlgo's trade book came back in an unexpected shape")
    if _book_of(answer) != book:
        raise BookUnavailable("the app changed its mode while the books were read")
    return Books(book, rows, orders, trades)


def _book_of(answer: Mapping) -> str:
    return SANDBOX if answer.get("mode") == "analyze" else LIVE


class Found(NamedTuple):
    """What is held as an alert is set: in whose book, why none can be set on it (a waiting code;
    MISSING: nothing is held), the look the alert starts from, and the row."""

    book: str | None
    why: str | None = None
    look: Look | None = None
    row: Row | None = None


class Settled(NamedTuple):
    """What a full read said of one contract, product by product."""

    looks: dict[str, Look]
    rows: dict[str, Row]
    #: Order id -> the units it filled, as the books show it.
    fills: dict[str, int]
    #: Product -> why it did not settle.
    not_yet: dict[str, str]


def settle(
    books: Books, key: str, ties: Mapping[str, Tie | None], known: Mapping[str, int], now: int
) -> Settled:
    """One contract (``leftover.instrument_key``) against a full read. Pure.

    ``ties``: each product asked about, with the last look an alert there knew (None: none yet);
    ``known``: the units each order filled as the stream told them. A row is taken only when the
    books agree with each other and with the stream."""
    moment = datetime.fromtimestamp(now / 1000, IST)
    today, session = moment.date(), day_key(moment.date())
    judged = judge(key, HeldBooks(books.positions, books.orders, books.trades, True), {}, today,
                   now / 1000)  # fmt: skip
    fills = {order: units for order, units in judged.fills.items() if units is not None}
    traded: dict[str, list[int]] = {}
    for order in books.orders:
        if isinstance(order, dict) and _key_of(order) == key:
            units = fills.get(str(order.get("orderid") or ""), 0)
            side = str(order.get("action") or "").strip().upper()
            traded.setdefault(product_of(order), [0, 0])[side == "SELL"] += units
    raw = {product_of(row): row for row in books.positions if isinstance(row, dict)
           and _key_of(row) == key}  # fmt: skip
    looks, rows, not_yet = {}, {}, {}
    for product, tie in ties.items():
        bought, sold = traded.get(product, (0, 0))
        row = row_of(raw[product], now) if product in raw else None
        why = None
        if len(fills) != len(judged.fills):
            why = position.UNCLEAR  # an order whose fill cannot be told
        elif any(units > fills.get(order, 0) for order, units in known.items()):
            why = position.BEHIND  # a fill the stream told is not in the books yet
        elif product not in raw:
            then = (0, 0) if tie is None or tie.session != session else (tie.bought, tie.sold)
            moved = (bought - then[0]) - (sold - then[1])
            if tie is not None and moved and tie.quantity + moved == 0:
                looks[product] = Look(session, 0, bought, sold, now)  # its own fills closed it
                continue
            why = position.BEHIND if moved else position.MISSING
        elif row is None or (books.book == LIVE and judged.by_product is None):
            why = position.UNCLEAR
        elif books.book == LIVE and judged.by_product.get(product, 0) != row.quantity:
            why = position.BEHIND  # the row has not taken a fill the order book shows
        if why is None:
            looks[product] = Look(session, row.quantity, bought, sold, now)
            rows[product] = row
        else:
            not_yet[product] = why
    return Settled(looks, rows, fills, not_yet)


def _key_of(row: Mapping) -> str:
    return instrument_key(row.get("exchange"), row.get("symbol"))


def taken(books: Books, key: str) -> dict[str, tuple]:
    """What each row of one contract has taken in, by product (TAKEN)."""
    return {product_of(raw): tuple(raw.get(name) for name in TAKEN)
            for raw in books.positions if isinstance(raw, dict) and _key_of(raw) == key}  # fmt: skip


@dataclass
class _Contract:
    """What is known of one contract in one book, for the alerts on it."""

    key: str
    rows: dict[str, Row] = field(default_factory=dict)
    #: Why nothing in it can be judged now (a waiting code), or None; and one product's own reason.
    why: str | Waiting | None = position.UNREAD
    not_yet: dict[str, str] = field(default_factory=dict)
    settled_at: int = 0
    #: What the rows had taken in at the last full read (``taken``).
    taken: dict[str, tuple] = field(default_factory=dict)
    #: The next look must read the orders too: something was traded, or nothing was settled yet.
    full: bool = True
    #: Moves with every fill heard: a read that a fill overtook settles nothing.
    seq: int = 0
    known: dict[str, int] = field(default_factory=dict)
    heard: list[tuple[str, Fill]] = field(default_factory=list)
    #: Product -> since when, inside the session, the positions have not listed it.
    missing: dict[str, int] = field(default_factory=dict)


class PositionWatch:
    """Reads the books for the Active alerts on positions and follows each one's position.

    Args:
        read: ``read(full)`` gives a ``Books`` or raises BookUnavailable.
        now: The service's clock, epoch ms.
        orders: The order stream: UP, DOWN or OFF (order alerts switched off).
        hours: Today's sessions of the alerts given, as (start, end) epoch ms.
        changed: Told the ids of the alerts whose row or reason changed (``table`` is then new).
        ended: Told an alert whose position is no more, its ``End``, and the units it was set on.
        save: Told each alert's new ``Tie`` when what it says changed.
    """

    def __init__(
        self,
        read: Callable[[bool], Awaitable[Books]],
        now: Callable[[], int],
        orders: Callable[[], str],
        hours: Callable[[list], list[tuple[int, int]]],
        *,
        changed: Callable[[list[int]], None],
        ended: Callable[[object, End, int], None],
        save: Callable[[int, Tie], None],
    ):
        self.read, self.now, self.orders, self.hours = read, now, orders, hours
        self.changed, self.ended, self.save = changed, ended, save
        self.ties: dict[int, Tie] = {}
        #: Place (kinds/position.place) -> its Row, or why there is none: ``Market.held``.
        self.table: dict[tuple, Row | Waiting | str] = {}
        self._alerts: dict[int, object] = {}
        self._contracts: dict[tuple[str, str], _Contract] = {}
        self._wake = asyncio.Event()
        self._next: int | None = None  # when the next look is due (epoch ms); None: not asked
        self._first: int | None = None  # the first fill of the burst waited out
        self._stream = DOWN
        self._book: str | None = None  # whose book the last read was
        self._day = 0
        self._fails = 0
        self._failing_since: int | None = None
        self._looked_at = 0

    # ---- the alerts ----------------------------------------------------------------------------
    def put(self, alert, tie: Tie | None = None) -> None:
        """Follow an Active alert's position from ``tie`` (its last look; None: the next one)."""
        if tie is not None:
            self.ties[alert.id] = tie
        self._alerts[alert.id] = alert
        contract = self._contracts.setdefault(self._where(alert), _Contract(self._where(alert)[1]))
        if position.place(alert)[3] not in contract.rows:  # nothing read for this product yet
            contract.full = True
            self._ask(self.now())
        self._publish()

    def drop(self, alert_id: int, *, forget: bool = True) -> None:
        """The alert is judged no more (paused, stopped, deleted); ``forget`` its tie too."""
        alert = self._alerts.pop(alert_id, None)
        if forget:
            self.ties.pop(alert_id, None)
        if alert is None:
            return
        used = {self._where(each) for each in self._alerts.values()}
        self._contracts = {at: held for at, held in self._contracts.items() if at in used}
        self._publish()

    @staticmethod
    def _where(alert) -> tuple[str, str]:
        book, exchange, symbol, _ = position.place(alert)
        return book, instrument_key(exchange, symbol)

    # ---- the order stream ------------------------------------------------------------------------
    def heard(self, message: Mapping) -> None:
        """An order update from OpenAlgo's stream. Bookkeeping only: no I/O, no await."""
        update = parse(message)
        if update is None or not self._alerts:
            return
        filled = update.quantity if update.state == "complete" else update.filled
        if not filled:
            return
        now, book = self.now(), SANDBOX if update.sandbox else LIVE
        contract = self._contracts.get((book, instrument_key(update.exchange, update.symbol)))
        if contract is not None:
            before = contract.known.get(update.order_id, 0)
            if filled <= before:
                return
            contract.known[update.order_id] = filled
            sign = {"BUY": 1, "SELL": -1}.get(update.action.strip().upper(), 0)
            if len(contract.heard) < MAX_HEARD:
                contract.heard.append((product_of(message), Fill(now, sign * (filled - before))))
            contract.seq += 1
            contract.full, contract.why = True, position.DOUBT
        # Any fill asks for a look: one the stream named in another way is then seen in the row.
        self._first = now if self._first is None else self._first
        self._ask(min(now + SETTLE_MS, self._first + MOST_WAIT_MS), later=True)
        self._publish()

    def _ask(self, at: int, later: bool = False) -> None:
        if self._next is None or at < self._next or later:
            self._next = at
        self._wake.set()

    # ---- the owner's desk --------------------------------------------------------------------------
    async def look_now(self, exchange: str, symbol: str, product: str) -> Found:
        """The position held now, for an alert being set on it. Raises BookUnavailable."""
        if self.orders() == OFF:
            return Found(None, position.ORDERS_OFF)
        key = instrument_key(exchange, symbol)
        held = {at[0]: contract.seq for at, contract in self._contracts.items() if at[1] == key}
        books = await self.read(True)
        contract = self._contracts.get((books.book, key))
        if contract is not None and contract.seq != held.get(books.book, contract.seq):
            return Found(books.book, position.BEHIND)  # a fill came while they were read
        found = settle(books, key, {product: None}, contract.known if contract else {}, self.now())
        look = found.looks.get(product)
        if look is None:
            return Found(books.book, found.not_yet[product])
        why = None if look.quantity else position.MISSING
        return Found(books.book, why, look, found.rows.get(product))

    # ---- the task ----------------------------------------------------------------------------------
    async def run(self) -> None:
        while True:
            try:
                await self.step()
            except Exception:  # costs the alerts on positions their figure, never the other alerts
                log.exception("the positions behind an alert could not be followed")
                for contract in self._contracts.values():
                    contract.full, contract.why = True, position.UNCLEAR
                self._next = None
                self._ask(self.now() + RETRY_MS[-1])
                self._publish()
            now = self.now()
            wait = 1.0 if self._next is None else min(1.0, max(0.05, (self._next - now) / 1000))
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), wait)

    async def step(self) -> None:
        """One pass: the day, the stream, the re-sync, and a look when one is due."""
        now = self.now()
        self._rolled(now)
        self._streamed(now)
        if not self._alerts or self._stream != UP:
            return
        if self._next is not None:  # asked for: a read that fails keeps to its own waits
            due = now >= self._next
        else:
            due = now - self._looked_at >= RESYNC_MS and self._in_hours(now)
        if due:
            self._next = self._first = None
            await self._look()

    def _rolled(self, now: int) -> None:
        """A new day: yesterday's rows are no figure of today's, and its orders are no more."""
        day = day_key(datetime.fromtimestamp(now / 1000, IST).date())
        if day == self._day:
            return
        self._day = day
        self._contracts = {at: _Contract(held.key) for at, held in self._contracts.items()}
        self._ask(now)
        self._publish()

    def _streamed(self, now: int) -> None:
        stream = self.orders()
        if stream == self._stream:
            return
        self._stream = stream
        if stream == UP:  # a fill may have gone unheard: nothing is settled until it is read
            for contract in self._contracts.values():
                contract.full, contract.why = True, contract.why or position.UNREAD
            self._ask(now)
        self._publish()

    def _in_hours(self, now: int) -> bool:
        return any(start - BEFORE_OPEN_MS <= now < end
                   for start, end in self.hours(list(self._alerts.values())))  # fmt: skip

    async def _look(self) -> None:
        # What waits for the app to be in its own mode asks for the orders only once it is.
        full = any(contract.full and at[0] == (self._book or at[0])
                   for at, contract in self._contracts.items())  # fmt: skip
        for _ in range(2):  # a look at the positions alone that shows a change reads the rest
            again = await self._look_once(full)
            if not again:
                return
            full = True

    async def _look_once(self, full: bool) -> bool:
        seen = {at: contract.seq for at, contract in self._contracts.items()}
        try:
            books = await self.read(full)
        except BookUnavailable as exc:
            self._failed(str(exc))
            return False
        now = self._looked_at = self.now()
        self._book, self._failing_since = books.book, None
        again = unsettled = False
        for at, contract in list(self._contracts.items()):
            if at not in seen:
                unsettled = True
            elif at[0] != books.book:
                live = at[0] == LIVE
                contract.why = position.APP_ANALYZE if live else position.APP_LIVE
                contract.full = True
            elif contract.seq != seen[at]:
                unsettled = True  # a fill came while the books were read
            elif books.orders is None:
                again = self._lighter(contract, books, now) or again
            else:
                unsettled = self._settled(at, contract, books, now) or unsettled
        if unsettled:
            self._retry(now)
        else:
            self._fails = 0
        self._publish()
        return again

    def _failed(self, why: str) -> None:
        now = self.now()
        if self._failing_since is None:
            self._failing_since = now
        log.info("the positions behind an alert could not be read: %s", why)
        for contract in self._contracts.values():
            kept = contract.why is None and now - contract.settled_at <= KEEP_MS
            if not kept and self._fails:  # one failed read alone is not said
                contract.why = Waiting(position.FAILED, self._failing_since)
        self._retry(now)
        self._publish()

    def _retry(self, now: int) -> None:
        """Asked again soon, then as often as the re-sync; outside its hours only a few times."""
        if self._fails >= len(RETRY_MS) and not self._in_hours(now):
            return
        self._ask(now + RETRY_MS[min(self._fails, len(RETRY_MS) - 1)])
        self._fails += 1

    def _lighter(self, contract: _Contract, books: Books, now: int) -> bool:
        """The positions alone, with nothing heard since the last settled look: rows that took nothing
        in give their new figures; any other difference asks for the orders too (True)."""
        if contract.full or taken(books, contract.key) != contract.taken:
            contract.full = True
            return True
        rows = {product_of(raw): row for raw in books.positions if isinstance(raw, dict)
                and _key_of(raw) == contract.key and (row := row_of(raw, now)) is not None}  # fmt: skip
        contract.rows = {product: rows[product] for product in contract.rows}
        contract.why, contract.settled_at = None, now
        return False

    def _settled(self, at, contract: _Contract, books: Books, now: int) -> bool:
        """A full read against one contract's alerts; True when one of them is still not settled."""
        alerts = [alert for alert in self._alerts.values() if self._where(alert) == at]
        ties: dict[str, Tie | None] = {}
        for alert in alerts:
            ties.setdefault(position.place(alert)[3], self.ties.get(alert.id))
        found = settle(books, contract.key, ties, contract.known, now)
        for alert in alerts:
            product = position.place(alert)[3]
            look = found.looks.get(product)
            if look is not None:
                contract.missing.pop(product, None)
                self._follow(alert, look, contract, found)
            elif found.not_yet[product] != position.MISSING:
                contract.missing.pop(product, None)
            elif self._in_session(alert, now):
                if now - contract.missing.setdefault(product, now) >= MISSING_MS:
                    tie = ties[product]
                    earlier = tie is not None and tie.session != self._day
                    self._end(alert, End(GONE, None, 0, tie.at if earlier else None))
        contract.not_yet, contract.rows = found.not_yet, found.rows
        contract.taken = taken(books, contract.key)
        contract.why = None
        contract.settled_at = now
        contract.full = bool(found.not_yet)
        for order, units in found.fills.items():
            contract.known[order] = max(units, contract.known.get(order, 0))
        if not found.not_yet:
            contract.heard.clear()
        return contract.full

    def _follow(self, alert, look: Look, contract: _Contract, found: Settled) -> None:
        product = position.place(alert)[3]
        tie = self.ties.get(alert.id)
        if tie is None:  # set before its first look (an older row, or a crash as it was set)
            if look.quantity:
                self._tie(alert, look)
            return
        got = follow(tie, look, [fill for held_in, fill in contract.heard if held_in == product])
        if got is None:  # older books than the alert knew
            found.rows.pop(product, None)
            found.not_yet[product] = position.BEHIND
        elif got.__class__ is End:
            self._end(alert, got)
        else:
            self._tie(alert, got)

    def _tie(self, alert, look: Look) -> None:
        old = self.ties.get(alert.id)
        self.ties[alert.id] = look
        if old is None or old[:4] != look[:4]:
            self.save(alert.id, look)

    def _end(self, alert, end: End) -> None:
        if self._alerts.get(alert.id) is alert:
            was = self.ties[alert.id].quantity if alert.id in self.ties else 0
            self.drop(alert.id)
            self.ended(alert, end, was)

    def _in_session(self, alert, now: int) -> bool:
        return any(start <= now < end for start, end in self.hours([alert]))

    # ---- what the engine and the cards read ------------------------------------------------------------
    def _publish(self) -> None:
        table = {position.place(alert): self._now_of(alert) for alert in self._alerts.values()}
        if table == self.table:
            return
        old, self.table = self.table, table
        self.changed([alert.id for alert in self._alerts.values()
                      if old.get(position.place(alert)) != table[position.place(alert)]])  # fmt: skip

    def _now_of(self, alert) -> Row | Waiting | str:
        if self._stream == OFF:
            return position.ORDERS_OFF
        if self._stream != UP:
            return position.ORDERS_DOWN
        contract, product = self._contracts[self._where(alert)], position.place(alert)[3]
        if contract.why is not None:
            return contract.why
        return contract.rows.get(product) or contract.not_yet.get(product, position.UNREAD)
