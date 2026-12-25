"""The owner's own GTTs, cancelled before the server's exit goes (M5.20, v0.28.0).

A GTT waits at Upstox itself and is in no order book until its price comes. The exit therefore did
not see one: the server closed the position, the GTT stayed, and days later it could open a new
position the other way round. It is treated as his resting stop is (``own_orders``), in the same
place and under the same claim (``sender``): which one is his, what is asked before anything of his
is cancelled (L21), and nothing sent beside one that could not be cancelled (L16).

A GTT counts here (``Gtt``) while it can still place an order that closes the position, in the
position's product. One with a stop and a target behind an entry counts by its entry until that has
gone, and by the two once it has filled: while the entry's order works at the exchange, neither can go
and the GTT is not counted. The server cancels it only when all of this holds (``his``):

- it is for no more than is held;
- none of its orders is at the exchange: from then on it is Upstox's own leg (L6, L7, L20);
- the owner placed it himself: on one of the app's order screens, or, when OpenAlgo's log has no
  record of placing it, in Upstox's own app. Never a strategy's, an alert's or a script's, never
  one whose sender cannot be read.

**Never one for delivery** (``DELIVERY``). A sale for delivery needs the shares, so a GTT left behind
opens nothing: Upstox refuses it, as the sandbox does. And it may be the Protect of shares in
Holdings, which stay when the position bought today is closed: that must not be cancelled.

**What is read when.** Upstox pushes nothing for this book, so it is read for each exit, cut off after
``READ_S``: an exit waits no longer than that for it. It is read before the positions and the orders,
so a GTT whose price comes meanwhile has its order in them. One that has just gone and whose order
the book does not show yet is an exit on its way (``fired_just_now``): nothing goes beside it for a
moment. So is one that reads COMPLETED right after the server asked to cancel it (``Seen.done``): it
sold, it was not cancelled, and Upstox's order book can be a moment behind. When the book cannot be
read the exit goes, and the message about it says to look for a GTT.

Upstox's fields are those of its page "Get GTT Order Details API", with the words for a rule's status
that ``broker/upstox/mapping/gtt_data.py`` lists. How they read once an entry has filled is taken
from there, not seen: to be compared with the first live GTT that has a stop and a target. A word that
is not on the list counts as a book that could not be read.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sudarshan.books import leftover_books
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: An exit waits no longer than this for the GTT book.
READ_S = 2.0
#: How long a GTT that has gone, and whose order no book shows, counts as an exit on its way, from
#: when it was first seen so (``exit_guard.EXIT_SHOWS_WITHIN_S`` for an exit that named no order).
#: Without an end, one that Upstox left in that state would keep every exit of the contract back.
FIRED_FOR_S = 15.0
#: Upstox's words for a rule that has not gone yet, for one that is going, and for one that is over
#: (``broker/upstox/mapping/gtt_data.py``). OPEN with no order named has not placed one.
_WAITS = frozenset({"SCHEDULED", "PENDING", "INACTIVE", "OPEN"})
_GOING = frozenset({"TRIGGERED", "OPEN"})
_KNOWN = _WAITS | _GOING | {"COMPLETED", "CANCELLED", "EXPIRED", "FAILED"}
_OPPOSITE = {"BUY": "SELL", "SELL": "BUY"}
#: The names the app's own order screens place one under. Protect's is not among them: that is for
#: shares in Holdings, for delivery.
OWN_NAMES = leftover_books.OWN_SCREENS


@dataclass(frozen=True)
class Gtt:
    """One GTT that can still place an order closing the position."""

    id: str
    side: str  # of that order: BUY or SELL
    quantity: int
    triggers: tuple[float, ...]  # the prices it waits for, lowest first
    whole: bool = True  # none of its orders is at the exchange
    name: str | None = None  # the sandbox: who placed it. Upstox's row does not say


@dataclass(frozen=True)
class Seen:
    """What the GTT book says of one contract, in one product and on one side."""

    waiting: tuple[Gtt, ...] = ()
    #: (GTT id, the order it placed or "", its quantity) of each whose price has come and whose order
    #: may not have ended.
    gone: tuple[tuple[str, str, int], ...] = ()
    #: The same of each that has placed its order and is over. It counts only for one that waited or
    #: was going a moment ago: an older one's order may be of another day, and in no book.
    done: tuple[tuple[str, str, int], ...] = ()
    unread: bool = False  # the book did not answer, or a row of the contract is not understood


UNREAD = Seen(unread=True)
NONE = Seen()
DELIVERY = "CNC"


def _word(value: Any) -> str:
    return str(value or "").strip().upper()


# ---- Upstox's book -----------------------------------------------------------------------------
def live(auth: str, contract: str, product: str, letter: str, side: str) -> Seen:
    """Upstox's GTT book, read now, unless the position is for delivery. ``contract`` is Upstox's
    instrument key, ``letter`` its code for ``product``, ``side`` what closes the position."""
    if product == DELIVERY:
        return NONE
    if not contract:
        return UNREAD
    try:
        return of_rows(leftover_books.gtt_rows(auth, READ_S), contract, letter, side)
    except leftover_books.Unreadable as exc:
        logger.warning(f"The GTTs beside a server watch exit were not read: {exc}")
        return UNREAD
    except Exception:  # a row nobody foresaw: it must not keep a stop's exit back
        logger.exception("The GTTs beside a server watch exit could not be understood")
        return UNREAD


def of_rows(rows: Iterable[dict], contract: str, letter: str, side: str) -> Seen:
    """The same, of Upstox's rows as it sends them. Pure.

    Raises:
        leftover_books.Unreadable: a row that may be of this contract cannot be read whole.
    """
    waiting, gone, done = [], [], []
    for row in rows:
        token = leftover_books._token(row)
        if token and (token != contract or _word(row.get("product")) != letter):
            continue
        rules = row.get("rules")
        quantity = row.get("quantity")
        if (
            not token
            or not isinstance(rules, list)
            or not rules
            or not isinstance(quantity, int | float)
        ):
            raise leftover_books.Unreadable("a GTT")
        coming, placed, ended = _of_rules(row, rules, side)
        number = str(row.get("gtt_order_id") or "")
        gone += [(number, order, int(quantity)) for order in placed]
        done += [(number, order, int(quantity)) for order in ended]
        if coming:
            triggers = tuple(sorted(float(each.get("trigger_price") or 0) for each in coming))
            waiting.append(Gtt(number, side, int(quantity), triggers, whole=not placed))
    return Seen(tuple(waiting), tuple(gone), tuple(done))


def _of_rules(row: dict, rules: list, side: str) -> tuple[list[dict], list[str], list[str]]:
    """Of one GTT's rules on ``side``: those that can place their order next, the orders (or "") of
    those that are placing one or have it at the exchange, and of those that are over with it."""
    entry = next((each for each in rules if _word(each.get("strategy")) == "ENTRY"), None)
    opens = _word(row.get("transaction_type")) or _word((entry or {}).get("transaction_type"))

    def said_side(each: dict) -> str:
        said = _word(each.get("transaction_type"))
        if said not in _OPPOSITE:
            said = opens if each is entry else _OPPOSITE.get(opens, "")
        return said

    def side_of(each: dict) -> str:
        said = said_side(each)
        if said not in _OPPOSITE:
            raise leftover_books.Unreadable("a GTT's side")
        return said

    def status_of(each: dict) -> str:
        status = _word(each.get("status"))
        if status not in _KNOWN:
            raise leftover_books.Unreadable("a GTT's state")
        return status

    def waits(each: dict) -> bool:
        return status_of(each) in _WAITS and not str(each.get("order_id") or "").strip()

    # Nothing behind an entry can go before that has filled, nor after one that was cancelled.
    if entry is not None and waits(entry):
        coming = [entry]
    elif entry is not None and status_of(entry) != "COMPLETED":
        coming = []
    else:
        coming = [each for each in rules if each is not entry and waits(each)]
    placed = [
        str(each.get("order_id") or "").strip()
        for each in rules
        if status_of(each) in _GOING and not waits(each) and side_of(each) == side
    ]
    ended = [
        str(each.get("order_id") or "").strip()
        for each in rules
        if status_of(each) == "COMPLETED" and said_side(each) == side
    ]
    return [each for each in coming if side_of(each) == side], placed, ended


# ---- the sandbox's book ------------------------------------------------------------------------
def sandbox(user_id: str, exchange: str, symbol: str, product: str, side: str) -> Seen:
    """The sandbox's own rows, as they stand; none for a position for delivery."""
    if product == DELIVERY:
        return NONE
    from database.sandbox_db import SandboxGTT, db_session

    try:
        rows = (
            SandboxGTT.query.filter_by(user_id=user_id, symbol=symbol, exchange=exchange)
            .filter(SandboxGTT.gtt_status.in_(("active", "triggered")))
            .all()
        )
        return _of_tables(rows, product, side)
    except Exception:
        logger.exception("The sandbox's GTTs beside a server watch exit could not be read")
        db_session.rollback()
        return UNREAD


def _of_tables(rows: Iterable[Any], product: str, side: str) -> Seen:
    waiting, gone, done = [], [], []
    for row in rows:
        legs = [leg for leg in row.legs if leg.product == product and leg.action == side]
        coming = [leg for leg in legs if leg.leg_status == "pending"]
        # A leg being placed this moment: its order is not in the sandbox's book yet.
        gone += [
            (row.gtt_id, "", int(leg.quantity)) for leg in legs if leg.leg_status == "triggering"
        ]
        # One that has placed it: the sandbox's book shows an order at once, so none is on its way.
        done += [(row.gtt_id, "", 0) for leg in legs if leg.leg_status == "triggered"]
        if coming and row.gtt_status == "active":
            waiting.append(
                Gtt(
                    row.gtt_id,
                    side,
                    max(int(leg.quantity) for leg in coming),
                    tuple(sorted(float(leg.trigger_price or 0) for leg in coming)),
                    whole=len(coming) == len(legs),
                    name=str(row.strategy or ""),
                )
            )
    return Seen(tuple(waiting), tuple(gone), tuple(done))


# ---- which are his -----------------------------------------------------------------------------
def his(seen: Seen, held: int) -> list[Gtt]:
    """Those the server may cancel before it closes ``held`` (a count, never signed)."""
    fits = [each for each in seen.waiting if each.id and each.whole and 0 < each.quantity <= held]
    unnamed = [each.id for each in fits if each.name is None]
    placed_by = _placed_by(unnamed) if unnamed else {}
    return [
        each
        for each in fits
        if each.name in OWN_NAMES or placed_by.get(each.id, "") in OWN_NAMES | {None}
    ]


def _placed_by(ids: list[str]) -> dict[str, str | None]:
    """The name each GTT was placed under, by OpenAlgo's own order log, which is never cut; None for
    one it has no record of (placed in Upstox's app); nothing for any when it cannot be read."""
    from database import apilog_db

    log = apilog_db.OrderLog
    found: dict[str, str | None] = {}
    try:
        for number in ids:
            found[number] = None
            for row in log.query.filter(
                log.api_type == "placegttorder", log.response_data.contains(number, autoescape=True)
            ).all():
                if str(json.loads(row.response_data).get("trigger_id") or "") == number:
                    found[number] = str(json.loads(row.request_data).get("strategy") or "")
    except Exception:
        logger.exception("Who placed a GTT could not be read")
        return {}
    finally:
        apilog_db.db_session.remove()
    return found


# ---- one whose price has just come -------------------------------------------------------------
class _Fired:
    """When each GTT was first seen gone with no order of it in the books. Kept under a real lock
    held for dict work only; per process, which is the whole app."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._first: dict[str, float] = {}

    def lately(self, number: str, note: bool = True) -> bool:
        """Whether it was first seen so less than ``FIRED_FOR_S`` ago; ``note`` False: only one that
        was seen before counts."""
        now = time.monotonic()
        with self._lock:
            if len(self._first) > 500:  # none is asked about for long: the oldest go
                self._first = {k: at for k, at in self._first.items() if now - at < FIRED_FOR_S}
            first = self._first.setdefault(number, now) if note else self._first.get(number)
            return first is not None and now - first < FIRED_FOR_S


FIRED = _Fired()


def fired_just_now(seen: Seen, order_ids: Iterable[str]) -> int:
    """How much is on its way through GTTs whose price has come and whose order none of
    ``order_ids`` (the order book, read after them) is yet; 0 when there is none. One that is over
    counts only when it was seen going before, by this same question."""
    listed = set(order_ids)
    return sum(
        quantity
        for rows, note in ((seen.gone, True), (seen.done, False))
        for number, order, quantity in rows
        if order not in listed and FIRED.lately(number, note)
    )
