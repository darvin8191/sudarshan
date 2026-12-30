"""Upstox's stream says that a book changed (D27): the holdings, the positions, the GTT orders.

The order stream (``broker/upstox/streaming/upstox_order_adapter.py``) is also asked for its
``holding``, ``position`` and ``gtt_order`` messages. Each is used as one word: "this book changed".
``tell`` passes that word to the owner's screens as the Socket.IO event ``book_changed`` with the
book's name, and a page that shows the book reads it again from Upstox, at most once in two seconds
(``frontend/src/sudarshan/books/useBookSync.ts``). So a delivery that arrives, a pledge, or a
conversion made in Upstox's own app shows within seconds and not at the next slow re-read.

* **No figure is taken from a message**, none is passed on and none is kept: nobody has compared these
  messages with the books they are about. An order message never comes here.
* **A repeat is not a change.** A message that says what the last one of the same instrument said,
  prices and times left out, is not passed on: a position re-valued with every tick would otherwise have
  each open page read Upstox without end.
* **A flood is slowed down.** Past ``BURST`` changes of one book in a row it is passed on once in
  ``REFILL_S``; what is left out shows at the page's own re-sync. A field that moves with the
  price and is not in ``_MOVES`` would be such a flood: every ten seconds of it cost one open
  Dashboard 1,616 of the 1,900 calls Upstox gives in half an hour, once a minute a sixth of that.
* It runs on the stream's thread between two order messages, so it does no input or output but the
  emit, waits for nothing and never raises.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)

EVENT = "book_changed"
#: The stream's ``update_type`` and the book it is about.
BOOKS = {"holding": "holdings", "position": "positions", "gtt_order": "gtt"}
#: Changes of one book passed on at once, and the seconds in which one more is allowed after them.
BURST, REFILL_S = 10, 60.0
#: Which row of the book a message is about, as far as it says.
_ROW = ("instrument_token", "instrument_key", "isin", "product", "gtt_order_id")
#: What moves with the price or the clock: a message that differs only here is a repeat.
_MOVES = ("price", "ltp", "pnl", "unrealised", "unrealized", "change", "time", "date")
#: Values a price multiplies; the buy and sell values are the trades' own and stay.
_VALUED = frozenset({"value", "market_value", "current_value"})
_KEPT = 500  # rows remembered; past it all are forgotten and the next message of each counts


def _same_for_the_book(name: str) -> bool:
    if name in ("average_price", "buy_price", "sell_price"):
        return False  # they move with a trade, never with a tick
    return name in _VALUED or any(word in name for word in _MOVES)


class Told:
    """What was passed on, to tell a change from a repeat and a flood from trading."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._last: dict[tuple, dict[str, Any]] = {}
        self._left: dict[str, tuple[float, float]] = {}

    def changed(self, frame: Mapping[str, Any]) -> str | None:
        """The book a message says has changed; None for a repeat, a flood or another message."""
        kind = frame.get("update_type")
        book = BOOKS.get(kind) if isinstance(kind, str) else None
        if book is None:
            return None
        row = (kind, *(str(frame.get(name) or "") for name in _ROW))
        says = {
            name: value
            for name, value in frame.items()
            if not (isinstance(name, str) and _same_for_the_book(name.lower()))
        }
        if self._last.get(row) == says:
            return None
        if len(self._last) >= _KEPT:
            self._last.clear()
        self._last[row] = says
        now = self._clock()
        left, at = self._left.get(book, (float(BURST), now))
        left = min(float(BURST), left + (now - at) / REFILL_S)
        self._left[book] = (left - 1.0 if left >= 1.0 else left, now)
        return book if left >= 1.0 else None


_told = Told()


def tell(frame: Mapping[str, Any]) -> None:
    """Pass on that a book changed. Never raises: the stream it is called from carries the orders."""
    try:
        book = _told.changed(frame)
        if book is None:
            return
        from extensions import emit_from_any_thread

        emit_from_any_thread(EVENT, {"book": book})
    except Exception:
        logger.debug("a changed book could not be told to the screens", exc_info=True)


__all__ = ["BOOKS", "BURST", "EVENT", "REFILL_S", "Told", "tell"]
