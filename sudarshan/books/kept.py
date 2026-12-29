"""What the app notes with an order it leaves waiting in the Action Center (D22, M6.9, v0.28.0).

In Semi-Auto an order that comes by API key waits there for the owner's approval, and OpenAlgo keeps
its body, a JSON text, until then. Approved, it takes the pipe the app is in at that moment. For an
order of the app's own, two things are lost on the way, and both can cost money:

- **the mode it was decided in.** A practice order placed in Analyze mode and approved after a switch
  went to Upstox. An order that named its mode (``expected_mode``) keeps it here, and an approval in
  the other mode sends nothing and leaves it waiting, with a sentence.
- **that it closes a position.** The scalping terminal's Close, Close all and stop send a plain order
  for what is held as they are pressed (``blueprints/scalping._reducing_exit``), and so do Exit part, a
  stop, a target and a Sell typed in the ticket. Approved later, when part of it or all of it was
  closed another way, that order opened a position the other way round. Such an order is kept as a
  close and is sized again when it is approved (``approved.close``). The terminal says so itself
  (``a_close``), and keeps the mode whoever asked: a stop's close comes with no request. For every
  other single order of the app's own the server works it out as it is kept (``compared.py``).

The note is one key in the body, ``KEY``, written only for these, so an alert or a script's order is
kept byte for byte as before. It is taken off before the order is sent, and it is never shown as a
field of the order: the Action Center's page is told in words (``approved.shown``).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from sudarshan.books import expected_mode

#: The one key of ours in a waiting order's body.
KEY = "sudarshan"
_DECIDED_IN = "decided_in"
#: What a single order of the app's own does to what was held when it was placed. A row that says
#: neither (kept by an earlier version, or while the books could not be read) was not compared, and
#: its approval compares it: the safe reading is the one that needs no word.
CLOSES, OPENS = "closes", "opens"
UNREAD = "not_compared"  # said to the page only; never written
#: The numbers of a basket's orders that only closed what was held (``approved_basket``).
CLOSING_LEGS = "closing_legs"

#: OpenAlgo's kinds of a waiting order that hold one order for one contract, its GTT, and its basket.
SINGLE, GTT, BASKET = ("placeorder", "splitorder"), "placegttorder", "basketorder"
SMART = "smartorder"  # an alert's, to a position size
MARKET = "MARKET"
#: Marks an approval that sent nothing and left the order waiting: the sentence that says why.
STILL_WAITS = "still_waits"
#: What makes another waiting order one that closes the same position as a close does.
_SAME_CLOSE = ("exchange", "symbol", "product", "action")

_NAMES = {expected_mode.ANALYZE: "Analyze mode", expected_mode.LIVE: "Live"}


def still_waits(decided_in: str) -> str:
    """Why an approval sent nothing: the order was placed in the other mode."""
    was = _NAMES[decided_in]
    now = _NAMES[
        expected_mode.LIVE if decided_in == expected_mode.ANALYZE else expected_mode.ANALYZE
    ]
    return (
        f"This order was placed in {was}, and the app is in {now} now, so nothing was sent. It "
        f"still waits here: switch to {was} to approve it, or reject it."
    )


#: The mode a close is being sent in, while it is on its way to be kept or placed (``a_close``).
_closing: ContextVar[str | None] = ContextVar("sudarshan_a_close", default=None)


@contextmanager
def a_close(decided_in: str) -> Iterator[None]:
    """The order placed inside closes a position its surface holds, and was sized for ``decided_in``,
    "live" or "analyze": should it have to wait for approval, it is kept as that."""
    token = _closing.set(decided_in)
    try:
        yield
    finally:
        _closing.reset(token)


def is_a_close() -> bool:
    """Whether the order being kept was called a close by the surface that sends it (``a_close``)."""
    return _closing.get() is not None


#: What a close is answered that has to wait for approval and could not be kept for it.
NOT_KEPT = (
    "This close has to wait for your approval, and the app could not write it down just now. Nothing was "
    "sent. Use Exit in Positions to be out now."
)


def or_refused(answer: tuple[bool, Any, int]) -> tuple[bool, Any, int]:
    """``answer`` of the queue for orders that wait. A close that could not be kept is refused, because
    nothing has left this machine: OpenAlgo says 500 of it, which everywhere else means that an order
    may have gone, and every exit of the position was held back for two and a half minutes. The answer
    to any other order stays as it came."""
    ok, _body, status = answer
    if ok or status < 500 or not is_a_close():
        return answer
    return False, {"status": "error", "message": NOT_KEPT, "nothing_sent": True}, 424


def noted(order_data: dict[str, Any], does: str | tuple[int, ...] | None = None) -> dict[str, Any]:
    """``order_data`` as it is kept: with the app's note when it is a close or the request named its
    mode, else as it came. ``does``: what the server found it does (``compared.at_the_door``); for a
    basket, the numbers of its orders that only close."""
    closing = _closing.get()
    decided_in = expected_mode.decided_in() or closing
    if decided_in is None:
        return order_data
    if closing is not None:
        does = CLOSES
    found: dict[str, Any] = {does: True} if does in (CLOSES, OPENS) else {}
    if does and isinstance(does, tuple):
        found = {CLOSING_LEGS: list(does)}
    return {**order_data, KEY: {_DECIDED_IN: decided_in, **found}}


def told(does: str | tuple[int, ...] | None) -> dict[str, bool]:
    """What the page that placed the order is told beside "it waits"; nothing for a plain order."""
    return {does: True} if does in (CLOSES, UNREAD) else {}


@dataclass
class Note:
    """The app's note on one waiting order; empty for every other order."""

    decided_in: str | None = None
    closes: bool = False  # it closes a position: approved, it is sized on what is held then
    opens: bool = False  # compared as it was kept, and it does more than close: a plain order
    closing_legs: tuple[int, ...] = ()  # of a basket: its orders that have to close, approved
    _held: Any = field(default=None, repr=False)

    @property
    def placed_in(self) -> str | None:
        """The mode it was decided in, as the page names it."""
        return _NAMES.get(self.decided_in or "")

    @property
    def not_compared(self) -> bool:
        """For one of the app's own single orders: nobody knows whether it closes a position."""
        return self.decided_in is not None and not (self.closes or self.opens)

    def start(self) -> Note:
        """From here to ``stop`` the order carries the mode it was decided in, so the read that
        picks its pipe refuses it in the other one. Without one, the approval's own stands."""
        if self.decided_in is not None:
            self._held = expected_mode.expecting(self.decided_in)
            self._held.__enter__()
        return self

    def stop(self) -> None:
        if self._held is not None:
            self._held.__exit__(None, None, None)
            self._held = None

    def why_waits(self, response: Any) -> str | None:
        """Why the order still waits when ``response`` sent nothing and left it: refused for the mode
        (``expected_mode.refusal``), or it may only close and would not (``approved.close``); None
        for any other answer."""
        if not isinstance(response, dict):
            return None
        if response.get(STILL_WAITS):
            return str(response[STILL_WAITS])
        if response.get(expected_mode.MARK) is not True:
            return None
        return str(response["message"]) if self.decided_in is None else still_waits(self.decided_in)


def _kind(order: dict[str, Any]) -> str:
    return str(order.get("pricetype") or MARKET).strip().upper()


def rests(order: dict[str, Any], kind: str = SINGLE[0]) -> bool:
    """Whether an order waits at its price once it is placed: LIMIT, SL or SL-M, or a GTT."""
    return kind == GTT or _kind(order) != MARKET


def taken(order_data: dict[str, Any]) -> tuple[dict[str, Any], Note]:
    """The order as its service takes it, and the note that was with it."""
    note = order_data.get(KEY)
    if not isinstance(note, dict):
        return order_data, Note()
    rest = {key: value for key, value in order_data.items() if key != KEY}
    decided_in, legs = note.get(_DECIDED_IN), note.get(CLOSING_LEGS)
    return rest, Note(
        decided_in if decided_in in _NAMES else None,
        closes=note.get(CLOSES) is True,
        opens=note.get(OPENS) is True,
        closing_legs=tuple(each for each in legs if type(each) is int and each >= 0)
        if isinstance(legs, list)
        else (),
    )


@dataclass(frozen=True)
class _Row:
    """One waiting order, as its turn in Approve all is decided."""

    what: tuple[str, ...] = ()  # its contract, product and side; empty when it cannot be read
    ours: bool = False  # a close of the app's own, sized when its turn comes
    sure: bool = True  # False: not compared, so it may be an entry
    kind: str = MARKET  # MARKET, LIMIT, SL, SL-M, or a GTT
    price: float = 0.0
    #: Of a basket: the contract, product and side of its orders that close.
    closes: frozenset[tuple[str, ...]] = frozenset()
    number: int = 0  # its id: of two, the older has the lower
    opens: bool = False  # one of the app's own that opened something when it was compared
    to_none: bool = False  # an alert's exit: it asks for a position of size 0, and never opens one

    @property
    def may_open(self) -> tuple[str, ...]:
        """What would close the position that this order may open. Empty when it opens none: an alert's
        exit, a close, or one that was never compared, which goes only if it closes."""
        if not self.what or self.to_none or self.ours:
            return ()
        *where, side = self.what
        return (*where, {"BUY": "SELL", "SELL": "BUY"}.get(side, ""))


#: When an order could fill once it is placed: at once, as soon as its price is there, after a trigger.
_WHEN = {MARKET: 1, "LIMIT": 2, "SL": 3, "SL-M": 3, GTT: 4}
_BASKET, _AFTER_A_BASKET, _LAST = 7, 8, 9


def _what(order: dict[str, Any]) -> tuple[str, ...]:
    return tuple(str(order.get(name) or "").strip().upper() for name in _SAME_CLOSE)


def _read(row: Any) -> _Row:
    from sudarshan.books import approved  # it reads this module

    try:
        order, note = taken(json.loads(row.order_data))
        kind = getattr(row, "api_type", None) or SINGLE[0]
        held_to = approved.terms(kind, order, note)  # its turn is that of what its approval does
        if held_to == approved.LEGS:
            legs = [order["orders"][each] for each in note.closing_legs]
            return _Row(closes=frozenset(map(_what, legs)), number=int(row.id))
        what = _what(order)
        return _Row(
            what if all(what) else (),
            ours=held_to is not None,
            sure=held_to != approved.NOT_COMPARED,
            kind=GTT if kind == GTT else _kind(order),
            price=float(order.get("price") or 0),
            opens=note.opens,
            to_none=kind == SMART and int(float(order.get("position_size") or 0)) == 0,
        )
    except (TypeError, ValueError, AttributeError, LookupError):  # its own approval says why
        return _Row()


class Press:
    """One press of Approve all: the waiting orders in their turns (``orders``), and which of them may only
    close what is still held when its turn comes (``beside_a_close``).

    A close is sized when its turn comes and sends what is left, so what goes before it is what keeps
    one press from turning a position, and what goes after it is what may be left resting for one it
    closed. So the orders on a close's own contract, product and side go in the order in which each
    could fill, the newest first among equals:

    - an alert's market order: after the close it would open a position, before it the close finds
      what is left. Then the closes at market, and after them one that was never compared: it is an
      entry, perhaps, and is judged on what they leave;
    - limit orders, the one nearest to the price first: it can fill as it is placed, and the next then
      finds nothing. Then stops, and a Protect;
    - an alert's resting order that comes after one which may have filled is held to what is left.

    Then the baskets that close something, the oldest first: one that closes what a single close did
    finds it gone and waits on, and an old one is asked before a newer one that opens its contract again.
    An alert's order on what such a basket closes goes as above: at market before it, a resting one after
    it and held to what is left. When that basket is known to have closed nothing (``answered``), one goes
    as it was placed that is for a new position: the app's own that opened one when it was compared, or any
    when another order in the press may open what it closes.

    Everything else goes last, in the order it came: an entry sent before an old close of its contract
    would be what that close sells.
    """

    def __init__(self, rows: Iterable[Any]) -> None:
        read = [(row, _read(row)) for row in rows]
        closed = {each.what for _row, each in read if each.ours and each.what}
        in_baskets = {what for _row, each in read for what in each.closes}
        read.sort(key=lambda one: _turn(one[1], closed, in_baskets))
        self.orders = [row for row, _each in read]
        self._turns = [(row.id, each, _may_close(each, closed)) for row, each in read]
        #: What an alert's market order in this press may have closed before its basket's turn came.
        self._by_alerts = {
            each.what for _row, each in read if each.kind == MARKET and each.what in in_baskets
        }
        self._baskets = {row.id: each.closes for row, each in read if each.closes}
        self._closed_nothing: set[Any] = set()
        #: What would close a position that an order in this press may open.
        self._may_open = {each.may_open for _row, each in read} - {()}

    def answered(self, number: Any, answer: tuple[bool, Any, int]) -> None:
        """The order ``number`` was approved, and what came of it. A basket that sent nothing because its
        position is gone does not hold back the stop of a new entry: that one stayed waiting, and the
        entry stood without it."""
        from sudarshan.books import approved_basket  # it reads this module

        closes = self._baskets.get(number)
        if closes and not closes & self._by_alerts and approved_basket.closed_nothing(answer):
            self._closed_nothing.add(number)

    def beside_a_close(self, number: Any) -> bool:
        """Whether the order ``number``, whose turn it is, may only close what is still held: an alert's
        limit or stop order for a contract that a close waits for too, after another order in this press
        that may have closed it, or found it gone. Sent as it is, it would rest on for a position that is
        gone, and open one the other way later."""
        may_have_closed: set[tuple[str, ...]] = set()
        found_gone: set[tuple[str, ...]] = set()
        for one, each, may_close in self._turns:
            if one == number:
                for_a_new_one = each.opens or each.what in self._may_open
                gone = each.what in found_gone and not for_a_new_one
                return not each.ours and (each.what in may_have_closed or gone)
            (found_gone if one in self._closed_nothing else may_have_closed).update(may_close)
        return False


def _may_close(each: _Row, closed: set[tuple[str, ...]]) -> frozenset[tuple[str, ...]]:
    """What ``each`` may have closed by the time the next one goes, of what the closes are for."""
    at_once = each.what in closed and each.kind in (MARKET, "LIMIT")
    return each.closes or frozenset({each.what} if at_once else ())


def _turn(
    each: _Row, closed: set[tuple[str, ...]], in_baskets: set[tuple[str, ...]]
) -> tuple[int, float, bool]:
    if each.closes:
        return _BASKET, each.number, False
    if not each.ours and each.what not in closed:
        if each.what in in_baskets:
            return (0 if each.kind == MARKET else _AFTER_A_BASKET), 0.0, False
        return _LAST, 0.0, False
    if each.kind == MARKET:
        return int(each.ours), 0.0, not each.sure
    nearest = 0.0 if each.kind != "LIMIT" else each.price * (1 if "SELL" in each.what else -1)
    return _WHEN.get(each.kind, _WHEN["SL"]), nearest, not each.sure
