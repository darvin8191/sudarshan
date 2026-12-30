"""From Upstox's pictures to who was the aggressor, minute by minute (D17). Pure: no I/O, no clock.

Upstox does not send trades. It sends pictures of an instrument, several a second: the last price
(``ltp``), when it traded (``ltt``), the best bid and ask, and the day's volume so far (``vtt``). So

    volume of a picture  = the rise of the day's volume since the picture before it
    its price            = the picture's last price
    its side             = by the quotes of the picture BEFORE it: at or above that ask it was bought,
                           at or below that bid it was sold; between the two, or with no quote to
                           go by, a higher price than the last was bought and a lower one sold; at
                           the same price it is the side of the last one judged

``Count`` holds one instrument's one trading day and is handed every picture in the order it came. What
cannot be known is never given to a side. Every share or contract of the day's volume is in exactly one
of these, and a test adds them up:

    before      what had traded when counting began: the opening auction and the first moments, or the
                whole morning when it began at 11:00. The first picture only sets the start.
    a bar       a minute's volume: ``buy`` and ``sell`` by price row, and ``unjudged``, traded in that
                minute with no side to be known.
    a gap       what traded while the service was down or the price feed was cut off, from the last
                picture before to the first one after. It is in no bar.
    after       told after the session's end: the closing auction, the post-close session.

A volume is not judged when nothing says who was the aggressor (no quote, and no earlier price or side),
and when the picture before it is more than GAP_MS older and the rise is more than one trade: over such
a silence several trades may have met other quotes than the ones last seen. A rise that is exactly the
last trade's own quantity (``ltq``) is one trade, so a contract that trades once a minute is judged.

A day's volume that reads lower than before is passed over: a picture out of order must not turn into
volume when the right one comes back. When it stays lower for LOWER_MS, the count starts again from it.

A minute is that of the last trade. It closes with the first trade of a later minute, or LATE_MS after
its end; a volume told later than that goes to the minute it was told in.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from sudarshan.flow.rows import pack, paise, row_of, unpack

MINUTE_MS = 60_000
DAY_MS = 86_400_000
#: A picture this much later than the one before it: only a rise of one single trade is judged.
GAP_MS = 5_000
#: How long after its end a minute waits for its last trades.
LATE_MS = 3_000
#: A lower day volume is believed after this long, seen at least LOWER_SEEN times.
LOWER_MS, LOWER_SEEN = 10_000, 3
#: The exchange's clock may run ahead of the server's by this much; a trade is never later than that.
CLOCK_MS = 1_000

SELL, BUY = 0, 1  # a cell is [sold, bought]


def _whole(value: object) -> int | None:
    """A whole number above 0, else None (Upstox's 0 is "not sent")."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if value != value or value in (float("inf"), float("-inf")) or value < 1:
        return None
    return int(value)


@dataclass(slots=True)
class Bar:
    """One minute (``minute`` is minutes since 1970). Prices in paise; volumes as Upstox counts."""

    minute: int
    o: int
    h: int
    l: int  # noqa: E741  open, high, low, close
    c: int
    unjudged: int = 0
    #: row -> [sold, bought]
    cells: dict[int, list[int]] = field(default_factory=dict)

    @property
    def start_ms(self) -> int:
        return self.minute * MINUTE_MS

    @property
    def sell(self) -> int:
        return sum(cell[SELL] for cell in self.cells.values())

    @property
    def buy(self) -> int:
        return sum(cell[BUY] for cell in self.cells.values())

    @property
    def volume(self) -> int:
        return self.buy + self.sell + self.unjudged

    def price(self, price: int) -> None:
        self.h, self.l, self.c = max(self.h, price), min(self.l, price), price

    def widen(self, candle: Mapping) -> None:
        """Upstox's own candle of this minute: it saw the prices between two pictures."""
        opened, high, low = (paise(candle.get(name)) for name in ("open", "high", "low"))
        if opened and high and low and low <= opened <= high:
            self.o, self.h, self.l = opened, max(self.h, high), min(self.l, low)

    def packed(self) -> bytes:
        return pack(self.cells)

    def copy(self) -> Bar:
        """As it is now, for another thread to write while this one goes on."""
        return replace(self, cells={row: list(cell) for row, cell in self.cells.items()})

    @classmethod
    def of(cls, row: Mapping) -> Bar:
        """A bar from its row in the store."""
        return cls(row["minute"], row["o"], row["h"], row["l"], row["c"], row["unjudged"],
                   unpack(row["cells"]))  # fmt: skip


class Gap(NamedTuple):
    """A stretch that was not seen, and what traded in it."""

    from_ms: int
    to_ms: int
    volume: int
    why: str


class Mark(NamedTuple):
    """Where the count stands: what a restart goes on from."""

    vtt: int
    before: int
    after: int
    since_ms: int
    at_ms: int
    last: int | None


class Taken(NamedTuple):
    """What one picture changed."""

    closed: tuple[Bar, ...] = ()
    gap: Gap | None = None
    changed: bool = False


NOTHING = Taken()


def side_of(price: int, bid: int | None, ask: int | None, last: int | None,
            side: int | None) -> int | None:  # fmt: skip
    """Who was the aggressor of a trade at ``price``: the quotes before it, then the last price
    before it, then the side of the last one; None when none of them says."""
    bought = ask is not None and price >= ask
    sold = bid is not None and price <= bid
    if bought is not sold:
        return BUY if bought else SELL
    if last is not None and price != last:
        return BUY if price > last else SELL
    return side


class Count:
    """One instrument's one trading day, from ``start_ms`` up to ``end_ms`` (its continuous trading)."""

    __slots__ = ("start_ms", "end_ms", "row", "bar", "done", "vtt", "before", "after", "since_ms",
                 "at", "last", "side", "bid", "ask", "traded", "broken", "_leftover", "_low",
                 "_midnight", "_row_at")  # fmt: skip

    def __init__(self, start_ms: int, end_ms: int, *, midnight_ms: int,
                 row_at: Callable[[int], int]):  # fmt: skip
        self.start_ms, self.end_ms, self._midnight = start_ms, end_ms, midnight_ms
        #: How tall a price row is (paise), from the price of the first volume judged.
        self.row: int | None = None
        self._row_at = row_at
        #: The minute that is forming, and the last one closed.
        self.bar: Bar | None = None
        self.done: int | None = None
        #: The day's volume counted so far; None until the first picture of the session.
        self.vtt: int | None = None
        self.before = self.after = 0
        self.since_ms: int | None = None
        #: The picture before: when it came, its price, its quotes, when its last trade was.
        self.at: int | None = None
        self.last: int | None = None
        self.bid: int | None = None
        self.ask: int | None = None
        self.traded: int | None = None
        #: The side of the last volume judged.
        self.side: int | None = None
        #: Why what comes next is not a continuation of the picture before (contract.GAP_WHYS).
        self.broken: str | None = None
        self._leftover: int | None = None
        self._low: tuple[int, int] | None = None

    # ---- a restart -----------------------------------------------------------------------------
    def mark(self) -> Mark | None:
        if self.vtt is None or self.since_ms is None or self.at is None:
            return None
        return Mark(self.vtt, self.before, self.after, self.since_ms, self.at, self.last)

    def resume(self, mark: Mark, row: int | None, bar: Bar | None, done: int | None,
               why: str) -> None:  # fmt: skip
        """Go on from what was kept. What traded since is a gap; nothing of the quotes or the side
        of before it judges anything after it."""
        self.vtt, self.before, self.after, self.since_ms, self.at, self.last = mark
        self.row, self.bar, self.done = row, bar, done
        self.cut(why)

    def cut(self, why: str) -> None:
        """The pictures stopped being one after the other: the next rise is a gap, and the side of the
        last volume before it says nothing of what comes after it."""
        if self.vtt is not None:
            self.broken, self.side = self.broken or why, None

    def rejoin(self, frame: Mapping) -> None:
        """``frame`` is the picture taken last and still the newest there is: nothing came meanwhile,
        so nothing was missed, and its quotes stand."""
        if self.broken is not None:
            self.broken, self.traded = None, _whole(frame.get("ltt")) or 0
            self.bid, self.ask = paise(frame.get("bid")), paise(frame.get("ask"))

    # ---- a picture -----------------------------------------------------------------------------
    def take(self, frame: Mapping) -> Taken:
        """One picture, as the feed's bus carries it: the instrument's whole state at ``ts_recv``."""
        at = _whole(frame.get("ts_recv"))
        price, traded = paise(frame.get("ltp")), _whole(frame.get("ltt"))
        volume = _whole(frame.get("vtt"))
        if at is None:
            return NOTHING
        today = traded is not None and self._midnight <= traded < self._midnight + DAY_MS
        if not today:  # nothing has traded today yet: a volume shown is another day's
            self._leftover, volume = (volume if not self.vtt else None), None
        elif volume == self._leftover:  # ... and it can linger beside the day's first trade
            volume = None
        if at < self.start_ms:
            return NOTHING  # nobody trades one after the other yet, and no quote stands
        if self.vtt is None:
            return self._begin(at, price, traded, volume, today, frame)
        if today and volume is None and self.broken is not None:
            return NOTHING  # the stretch ends with the picture that says how much traded in it
        rise = 0 if volume is None else volume - self.vtt
        if rise < 0:
            self._lower(at, volume)
            rise = 0
        elif volume is not None:
            self._low = None
        if rise and price is None:
            return NOTHING
        fresh = today and price is not None and self.traded is not None and traded > self.traded
        closed: list[Bar] = []
        gap = None
        if rise or fresh:
            gap = self._trade(at, price, traded, rise, frame, closed)
        if self.bar is not None:
            self._exchange_candle(frame)
        self.vtt += rise
        self.broken = None
        self._stand(at, price if today else None, traded, frame)
        return Taken(tuple(closed), gap, bool(rise) or fresh)

    def close_due(self, now_ms: int) -> Bar | None:
        """The forming minute, closed when its time is over (asked by the clock)."""
        bar = self.bar
        if bar is None or now_ms < bar.start_ms + MINUTE_MS + LATE_MS:
            return None
        self.bar, self.done = None, bar.minute
        return bar

    # ---- parts of it ---------------------------------------------------------------------------
    def _begin(self, at: int, price: int | None, traded: int | None, volume: int | None,
               today: bool, frame: Mapping) -> Taken:  # fmt: skip
        """The first picture of the session: where counting starts, never a volume."""
        if today and volume is None:
            return NOTHING  # it traded today and does not say how much: wait for one that does
        self.vtt = self.before = volume or 0
        self.since_ms = at
        self._stand(at, price if today else None, traded, frame)
        return Taken(changed=True)

    def _stand(self, at: int, price: int | None, traded: int | None, frame: Mapping) -> None:
        """This picture is the one before the next."""
        self.at, self.traded = at, traded or 0
        self.last = price or self.last
        self.bid, self.ask = paise(frame.get("bid")), paise(frame.get("ask"))

    def _trade(self, at: int, price: int, traded: int, rise: int, frame: Mapping,
               closed: list[Bar]) -> Gap | None:  # fmt: skip
        """A new last trade, or volume told: into its minute, the gap, or what is in no minute."""
        gap = None
        if rise and self.broken is not None:
            gap = Gap(self.at, at, rise, self.broken)
            rise = 0
            if traded // MINUTE_MS != at // MINUTE_MS:
                return gap  # it traded at some time inside the stretch: no minute's price
        if traded >= self.end_ms:
            self.after += rise
            return gap
        if traded < self.start_ms:  # the opening auction's, told late
            self.before += rise
            return gap
        minute = min(traded, at + CLOCK_MS) // MINUTE_MS
        if self.done is not None and minute <= self.done:  # its minute is closed already
            if not rise:
                return gap
            minute = max(at // MINUTE_MS, self.done + 1)
            if minute * MINUTE_MS >= self.end_ms:
                self.after += rise
                return gap
        if self.bar is not None and minute > self.bar.minute:
            self._exchange_candle(frame)  # Upstox's candle of the minute that ends here
            closed.append(self.bar)
            self.done, self.bar = self.bar.minute, None
        if self.bar is None:
            self.bar = Bar(minute, price, price, price, price)
        self.bar.price(price)
        if rise:
            self._judge(at, price, rise, frame)
        return gap

    def _judge(self, at: int, price: int, rise: int, frame: Mapping) -> None:
        side = None
        if abs(at - self.at) <= GAP_MS or rise == _whole(frame.get("ltq")):
            side = side_of(price, self.bid, self.ask, self.last, self.side)
        if side is None:
            self.bar.unjudged += rise
            return
        if self.row is None:
            self.row = self._row_at(price)
        cell = self.bar.cells.setdefault(row_of(price, self.row), [0, 0])
        cell[side] += rise
        self.side = side

    def _exchange_candle(self, frame: Mapping) -> None:
        candle = frame.get("ohlc_1m")
        if isinstance(candle, Mapping) and _whole(candle.get("ts")) == self.bar.start_ms:
            self.bar.widen(candle)

    def _lower(self, at: int, volume: int) -> None:
        """A day volume under what is counted: passed over, and believed when it stays."""
        since, seen = self._low or (at, 0)
        self._low = (since, seen + 1)
        if at - since < LOWER_MS or seen + 1 < LOWER_SEEN:
            return
        self.before = max(0, self.before + volume - self.vtt)
        self.vtt, self._low, self.side = volume, None, None
