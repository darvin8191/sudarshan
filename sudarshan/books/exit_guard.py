"""Exits that could close a position twice, and what keeps them apart (M6.9).

Upstox's REST position book can say the old quantity for a second or more after
an exit, and every exit is sized from that book: Exit all sends one order per
open position, and a smart order to a position size of 0 (the app's Exit, a
TradingView alert, a script, Flow) sends what takes the position to 0. Sized
again before the book shows the first exit, a second one closes the position a
second time, which reverses it. And the phone gives up after 45 s while the
server goes on placing (one Upstox call may take 120 s), so a second tap can
arrive while the first is still being placed.

So in the Live book every exit decides on its own read of the book, and a
position is busy while

- an exit for it is being placed: claimed here from before the read it is
  sized from until after it is noted, or until it has sent nothing (``one``);
- an exit for it that Upstox answered with an order id is on hold (``Hold``) and the order book
  still shows that order working. The hold is noted here (``exit_placed``) by the app's Exit, by
  any smart order to a position size of 0, by a smart order to another size that reduces or
  crosses the position (a reversal or a part exit, which claims it too), by Exit all for each
  exit it sent, and by the scalping terminal's closes and the strategy module's exits
  (``sudarshan.books.surface_exits``, which claim too). It ends when
  Upstox's order book shows the order complete, cancelled or rejected, and no clock decides:
  the book is read only when a second exit comes in while a hold is open. If the book cannot be
  read, or does not list the order, the hold lasts up to ``EXIT_HOLD_UNCONFIRMED_S`` from the
  answer, and the refusal says the first exit is not confirmed;
- an exit for it whose answer named no order id may have placed one the book cannot be asked
  about: that note lasts ``EXIT_SHOWS_WITHIN_S``. A close the scalping terminal or the strategy
  module sized from its own book (``sudarshan.books.surface_exits``) is held longer, because
  nothing corrects that book: its hold (``Hold.side``) lasts ``EXIT_HOLD_UNCONFIRMED_S`` from the
  answer, then while the order book shows a market order working on the side it closes on (counted
  again from the last read that showed one), ends at the first read that shows none after that, is
  never ended by a read that failed, and never lasts past ``EXIT_HOLD_KEPT_AT_MOST_S``.

A resting stop loss or target placed earlier is not a hold: it does not stop a single Exit (the
same as Upstox's own app). Exit all keeps leaving such a position out, with its own sentence.

Every exit the server sizes (Exit all, the smart order to size 0, the app's Exit, Flow's close
and the kill switch's Exit all) is sized from the positions row corrected by the order book's
fills (``sudarshan.books.fills``), never by a clock; when that cannot be worked out, Exit all
leaves the position out with a sentence and a single exit is refused.

Exit all (``close_all_once``, which every surface passes: the app's, the one at
/api/v1/closeposition that TradingView, scripts and Telegram's /closeall use,
and Flow's close-all node) takes the whole book while it places its orders, so
no other exit starts in it meanwhile (409, at once), and closes every open
position at once except the busy ones, each of which it reports as not sent in
a sentence of its own. It never waits for anything, and it starts no Upstox
call after ``EXIT_ALL_SENDS_FOR_S``.

One position's exit claims its position before the read it is sized from and
holds it across that read, so an Exit all or another exit that starts during a
slow read leaves the position to it: a read can answer older than an exit sent
while it was on its way. It is refused with that sentence (409) if its position
is busy, or an Exit all holds the book, when it claims, and then never placed as given: a smart
order to a position size of 0 that finds the position flat is a late or repeated exit. A smart
order to a size other than 0 claims the position the same way when, as the positions row says,
it reduces or crosses the position; one that only adds is never refused.

A position being converted to another product (``sudarshan/books/convert.py``, v0.27.0) is busy
too, from before the read the conversion is sized from: its row is about to move to another
product with no order behind it, and an exit sized from the old row would open a position there.
It stays busy, in the product it had and in the one it was converted to, after a conversion
that may have gone until a look at the books finds that Upstox's positions rows and what
``sudarshan.books.fills`` works out from them and the order book say the same (v0.27.0 review 3):
a row that shows no day's figure after a conversion is counted twice by that correction, and an
exit sized on it would sell what is not there. The look is the conversion's own
(``convert._matched``), made when the next exit, order or conversion of the position asks, at
most once in ``CONVERSION_CHECK_EVERY_S``, outside the lock; one whose answer is not known is not
looked at before ``CONVERSION_SHOWS_WITHIN_S``, and none is kept past
``EXIT_HOLD_KEPT_AT_MOST_S``. One the positions show, with the figures adding up, ends at once.

The sandbox's book shows each exit the moment it is placed, so nothing is noted
there; the app's Exit still claims its position in the sandbox's book while it
is placed.

The claims and notes are per process, which is the whole app (gunicorn runs a
single worker). They are kept under a real lock from utils.real_threading that
is held for dict work only, never across I/O or a wait: correct under the
eventlet worker, under the gthread worker's real threads, and on the development
server. A claim is let go in a ``finally``, after its exit has been noted, so no
moment exists in which a position whose exit may have gone is neither claimed
nor noted.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: E61: what the brokers' close-all answers with nothing open, and what the service makes of it: the
#: sandbox's own sentence. It said "All Open Positions Squared Off", and the phone "Exit all sent".
NOTHING_FOUND = "No Open Positions Found"
NOTHING_OPEN = "No open positions to close"
EXIT_ALL_BEING_PLACED = "Exit all is still being placed. Wait for it, then check Orders."

#: How long an exit whose answer named no order id counts as placed just now: the book has no
#: order to be asked about, so only a clock can end it (frontend/src/sudarshan/books/sent.ts,
#: SENT_HOLD_MS).
EXIT_SHOWS_WITHIN_S = 15.0

#: How long a hold lasts, at most, when Upstox's order book cannot say how its order ended (it
#: could not be read, or does not list it): the phone's no-answer hold
#: (frontend/src/sudarshan/books/sent.ts, NO_ANSWER_HOLD_MS).
EXIT_HOLD_UNCONFIRMED_S = 150.0

#: A surface's close whose answer named no order is held no longer than this (``Hold.side``):
#: longer than any Indian session, so a market order still working is never let go by a clock,
#: the same cap as the risk gate's market exit claim (sudarshan/guard/gate.CLAIM_KEPT_AT_MOST_S).
EXIT_HOLD_KEPT_AT_MOST_S = 16 * 3600.0

#: A single exit reads the order book with the gate's limit (sudarshan/guard/readers.READ_LIMIT_S),
#: cut off there and never retried.
EXIT_ORDERS_READ_S = 4.0

#: How long, at most, no exit is sent for a position whose conversion to another product Upstox's
#: positions do not show yet (they can show a fill a minute late, and nothing says a conversion is
#: quicker).
CONVERSION_SHOWS_WITHIN_S = 60.0
#: A position held for a conversion whose figures do not add up is looked at again no more often
#: than this, however often an exit of it is tried (a strategy tries on every tick).
CONVERSION_CHECK_EVERY_S = 5.0

#: Order statuses that end a hold: Upstox's order is done, whatever filled.
FINAL_STATUSES = frozenset({"complete", "rejected", "cancelled"})

#: Exit all reads the order book with a limit of its own and no retry: a read that takes longer
#: counts as not read. Nothing can be sized then (a position is sized from the positions row
#: corrected by the order book's fills), so Exit all sends no exit and says so for each position.
EXIT_ALL_ORDERS_READ_S = 5.0

#: Exit all sends no exit after this long from the end of its reads. Its positions read may take
#: 120 s (utils/httpx_client.REQUEST_TIMEOUT_SECONDS) plus 7 s of Upstox's 429 back-off, the order
#: book EXIT_ALL_ORDERS_READ_S, and the last exit 120 s after up to 10 s in the order window under
#: gthread (utils/broker_backpressure): 277 s in all, inside the 300 s nginx gives a request
#: (install/install.sh). A slow read never uses up the time for sending, but one that fails or is
#: cut off leaves nothing to size an exit from, and then nothing is sent. Overlaps stay safe through the claims and
#: notes here, not through the phone's hold: a tap that comes after the phone stopped holding an
#: unanswered Exit all (frontend/src/sudarshan/books/sent.ts, NO_ANSWER_HOLD_MS) gets the server's
#: 409 and its sentence.
EXIT_ALL_SENDS_FOR_S = 15.0

IST = timezone(timedelta(hours=5, minutes=30), "IST")  # India keeps no daylight saving

Position = tuple[str, str, str]  # (exchange, symbol, product), as the app writes them

_MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC"
#: OpenAlgo's derivative symbol: base, expiry DDMMMYY, then FUT or a strike and CE/PE.
_CONTRACT = re.compile(rf"^(.+?)\d{{2}}(?:{_MONTHS})\d{{2}}(?:(FUT)|(\d+(?:\.\d+)?)(CE|PE))$")
_DERIVATIVE_EXCHANGES = {"NFO", "BFO", "MCX", "CDS", "BCD", "NCDEX", "NCO"}


def _word(value: object) -> str:
    return str(value or "").strip().upper()


def position_of(exchange: object, symbol: object, product: object) -> Position:
    """A position as the app writes it, however a caller spelled it."""
    return (_word(exchange), _word(symbol), _word(product))


def trader_name(position: Position) -> str:
    """A position as the phone names it: "NIFTY 25900 CE", "BANKNIFTY FUT", "SBIN"."""
    exchange, symbol, _product = position
    parsed = _CONTRACT.match(symbol) if exchange in _DERIVATIVE_EXCHANGES else None
    if parsed is None:
        return symbol
    base, future, strike, right = parsed.groups()
    return f"{base} FUT" if future else f"{base} {strike} {right}"


def clock(at: float) -> str:
    """A moment as the trader's clock shows it (IST), to the second."""
    return datetime.fromtimestamp(at, IST).strftime("%H:%M:%S")


def on_its_way(position: Position, at: float, order: bool = False) -> str:
    """Why no exit was sent for a position whose earlier exit went at ``at``, or is going.

    Args:
        position: The position, as the app writes it.
        at: When the earlier exit began (epoch seconds).
        order: True when what was refused is an order that reduces or crosses the position (a
            reversal or a part exit from TradingView, say), not an exit: a trader who sent a
            reversal is told what became of his order, not to "exit again".
    """
    if order:
        return (
            f"An exit for {trader_name(position)} is already on its way (sent {clock(at)}), so "
            "this order was not sent. Check Orders and Positions, then send it again if the "
            "position still needs it."
        )
    return (
        f"An exit for {trader_name(position)} is already on its way (sent {clock(at)}). Check "
        "Orders, and exit it again only if it is still open."
    )


def close_being_placed(position: Position, at: float, order: bool = False) -> str:
    """Why nothing was sent for a position while a stop, a target or a limit order that closes it is
    being placed (an approved one, ``sudarshan.books.approved``): it only rests, so no exit is on
    its way. ``order``: see ``on_its_way``."""
    what = "this order was not sent" if order else "no exit was sent"
    return (
        f"A stop, a target or a limit order for {trader_name(position)} is just being placed (since "
        f"{clock(at)}), so {what}. Press again in a moment."
    )


def being_converted(position: Position, at: float, order: bool = False) -> str:
    """Why nothing was sent for a position that is being converted to another product since
    ``at``, or was and Upstox's positions do not show it yet. ``order``: see ``on_its_way``."""
    what = "this order was not sent" if order else "no exit was sent"
    then = (
        "send it again if the position still needs it"
        if order
        else "exit it in the product it shows"
    )
    return (
        f"{trader_name(position)} was being converted from {position[2]} at {clock(at)}, and "
        f"Upstox's positions do not show it yet, so {what}. Look at Positions in a minute, then "
        f"{then}."
    )


def conversion_not_matched(position: Position, at: float, order: bool = False) -> str:
    """Why nothing was sent for a position converted at ``at`` whose rows at Upstox and today's
    orders do not add up: its size cannot be trusted. ``order``: see ``on_its_way``."""
    what = "this order was not sent" if order else "no exit was sent"
    then = "place it in the Upstox app" if order else "exit it in the Upstox app"
    return (
        f"{trader_name(position)} was converted to another product at {clock(at)}, and Upstox's "
        f"positions and today's orders do not add up for it yet, so {what}. Try again in a "
        f"minute; if it still says this, {then}."
    )


@dataclass(eq=False)
class Conversion:
    """One conversion that holds its position, in the product it had and the one it took."""

    began: float  # epoch seconds, for the words
    started: float  # monotonic
    #: None while it is being sent. After that: when a note with no ``check`` ends, or the
    #: earliest moment its ``check`` is asked.
    until: float | None = None
    #: Says whether the positions rows and the corrected figures agree now: True ends the hold,
    #: False keeps it, None (the books did not answer) keeps it as it was.
    check: Callable[[], bool | None] | None = None
    asked: float = float("-inf")  # when ``check`` last answered, monotonic
    checking: bool = False
    unmatched: bool = False  # a look found the figures not adding up


def first_exit_unconfirmed(position: Position, at: float, order: bool = False) -> str:
    """Why no exit was sent for a position whose first exit (sent at ``at``) cannot be checked.
    ``order``: see ``on_its_way``."""
    if order:
        return (
            f"The earlier exit for {trader_name(position)} (sent {clock(at)}) is not confirmed: "
            "its order could not be checked at Upstox, so this order was not sent. Check Orders "
            "and Positions, then send it again."
        )
    return (
        f"The earlier exit for {trader_name(position)} (sent {clock(at)}) is not confirmed: its "
        "order could not be checked at Upstox. Check Orders, and exit it again only if it is "
        "not there."
    )


# ---- closing by hand while SUDARSHAN may still send the exit (v0.15.0 verify V1) -------------
#: The books count only a MARKET order as an exit on its way (``surface_exits.sized``): one placed
#: in Upstox's app is seen and nothing more is sent, but a LIMIT close left waiting there is not,
#: so an exit SUDARSHAN sends later could fill beside it and reverse the position.
_BY_MARKET_ORDER = (
    "close it in the Upstox app with a market order; SUDARSHAN then sends nothing. Do not leave a "
    "limit order waiting there: SUDARSHAN's exit can still go, and both would fill."
)
#: How a message says to close by hand when SUDARSHAN may still send the exit itself.
CLOSE_BY_HAND = f"If you want out now, {_BY_MARKET_ORDER}"

#: How the books' refusals end when they send the trader to the Upstox app: as they are for a
#: surface that sends nothing more after a refusal (the app's Exit, Exit all, a scalping close
#: with no stop set). ``while_tried`` gives a surface that may send the exit later its own words.
_CLOSE_OR_TRY_AGAIN = "Close it from the Upstox app, or try again in a minute."
_CLOSE_OR_CHECK = (
    "Close it from the Upstox app, or check Positions and Orders and try again in a minute."
)
_IF_NOT_THERE_CLOSE = (
    "if that exit is not there and the position is still open, close it from the Upstox app."
)
_WHILE_TRIED = {
    _CLOSE_OR_TRY_AGAIN: f"Try again in a minute. {CLOSE_BY_HAND}",
    _CLOSE_OR_CHECK: f"Check Positions and Orders and try again in a minute. {CLOSE_BY_HAND}",
    _IF_NOT_THERE_CLOSE: (
        f"if that exit is not there and the position is still open, {_BY_MARKET_ORDER}"
    ),
}


def while_tried(said: str) -> str:
    """``said`` as told by a surface that may send the exit itself after this refusal: a strategy
    run, which keeps the leg managed (its stop, target, square-off and a pending stop try again),
    or a scalping close on a position with a stop or target set (v0.15.0 verify V1b).

    A refusal that sends the trader to the Upstox app then says how to close there without a
    second fill. Any other sentence comes back as it came, and the shared sentence is never
    changed for its other callers (the kill switch matches ``exit_not_sized`` word for word)."""
    for ends, tried in _WHILE_TRIED.items():
        if said.endswith(ends):
            return said[: -len(ends)] + tried
    return said


def close_not_confirmed(position: Position, at: float, order: bool = False) -> str:
    """Why no exit was sent for a position whose earlier close (sent at ``at``) was one a surface
    sized from its own book and Upstox's answer to it named no order (a timeout, say): it may have
    gone through, and Upstox's positions, which that surface sizes from, may not show it yet.
    ``order``: see ``on_its_way``."""
    name = trader_name(position)
    if order:
        return (
            f"The earlier exit for {name} (sent {clock(at)}) is not confirmed: it may have gone "
            "through, and Upstox's positions can take a minute to show it, so this order was not "
            "sent. Check Orders and Positions, then send it again if the position still needs it."
        )
    return (
        f"The earlier exit for {name} (sent {clock(at)}) is not confirmed: it may have gone "
        "through, and Upstox's positions can take a minute to show it, so no exit was sent. Check "
        f"Orders: {_IF_NOT_THERE_CLOSE}"
    )


def exit_not_sized(position: Position, orders_read: bool = True, order: bool = False) -> str:
    """Why no exit was sent for a position whose quantity could not be confirmed.

    Args:
        position: The position, as the app writes it.
        orders_read: False when Upstox's order list did not answer (the read failed or was cut
            off), so that is the cause; True when it answered and does not add up with the
            positions.
        order: See ``on_its_way``.
    """
    name = trader_name(position)
    if order:
        if not orders_read:
            return (
                "Upstox did not send your orders in time, so SUDARSHAN could not confirm how much "
                f"you hold in {name}, and this order was not sent. Check Positions in the Upstox "
                "app, or try again in a minute."
            )
        return (
            f"SUDARSHAN could not work out how much you hold in {name} from Upstox's positions "
            "and orders, so this order was not sent. Check Positions and Orders, or the Upstox "
            "app, and try again in a minute."
        )
    if not orders_read:
        return (
            "Upstox did not send your orders in time, so SUDARSHAN could not confirm how much "
            f"you hold in {name} and sent no exit. {_CLOSE_OR_TRY_AGAIN}"
        )
    return (
        f"SUDARSHAN could not work out how much you hold in {name} from Upstox's positions and "
        f"orders, and sent no exit. {_CLOSE_OR_CHECK}"
    )


def positions_not_read(position: Position) -> str:
    """Why a scalping or strategy close sent nothing: Upstox's positions did not answer, so what
    is held could not be confirmed (sudarshan.books.surface_exits)."""
    return (
        "Upstox did not send your positions in time, so SUDARSHAN could not confirm how much you "
        f"hold in {trader_name(position)} and sent no exit. {_CLOSE_OR_TRY_AGAIN}"
    )


def nothing_left_to_close(position: Position, held: int = 0) -> str:
    """Why a scalping or strategy close sent nothing: Upstox's positions corrected by today's
    fills show the position closed already, or held the other way (``held``, signed), so a close
    would open or add to a position (sudarshan.books.surface_exits). An earlier exit has filled
    and the screen, read from Upstox's positions, may not show it yet."""
    name = trader_name(position)
    if held:
        side = "long" if held > 0 else "short"
        return (
            f"Upstox's orders show {name} is now {side} {abs(held)} as {position[2]}, so this "
            "close would add to it and was not sent. Check Positions and Orders."
        )
    return (
        f"Upstox's orders show {name} is already closed as {position[2]}, so no exit was sent. "
        "Upstox's positions can take a minute to show it. Check Orders and Positions."
    )


def fills_not_shown_yet(position: Position) -> str:
    """Why an order to a position size that Upstox's positions already show was not sent, and
    not answered as matched either: today's fills say the position is another size, so the row is
    behind (a reversal sent back inside the positions' lag)."""
    return (
        f"Upstox's positions do not show your latest fills in {trader_name(position)} yet, so "
        "SUDARSHAN could not tell whether this order is still needed, and it was not sent. Check "
        "Orders and Positions, then send it again in a minute if the position still needs it."
    )


def sold_from_holdings_today(position: Position) -> str:
    """Why an order that would make shares a long position was not sent (E64): some were sold out of
    the holdings today, which the broker counts as a position below zero. Measured from there an
    order for 10 bought those shares back as well, and how many are held apart from them is in no
    book."""
    return (
        f"You sold {trader_name(position)} from your holdings today, and the broker counts those "
        "shares as a minus. SUDARSHAN cannot tell how many this order has to buy, so it was not "
        "sent. Buy by hand if you still want them."
    )


def only_a_sale_from_holdings(position: Position) -> str:
    """Why an exit was not sent (E64): what the broker counts below zero is that day's sale."""
    return (
        f"No position in {trader_name(position)} is open: the broker counts the shares you sold from "
        "your holdings today as a minus. Nothing was sent."
    )


def not_in_the_contract_list(position: Position) -> str:
    """Why an order was not sent whose instrument today's contract list does not have (E62)."""
    return (
        f"{trader_name(position)} is not in today's contract list, so nothing was sent. Check the "
        "name and the expiry. The list is loaded again after each day's login to Upstox."
    )


def unlisted_not_sized(position: Position) -> str:
    """Why Exit all sent no exit for a position the order book shows traded today and held, which
    Upstox's positions do not list yet, when its contract, product or size could not be worked
    out from the order rows. One that could be is exited like every other."""
    return (
        f"{trader_name(position)} was traded today but Upstox's positions do not show it yet, "
        "and SUDARSHAN could not work out from its orders what to send, so Exit all did not "
        "close it. Close it from the Upstox app, or tap Exit all again in a minute."
    )


def unlisted_in_another_product(position: Position, listed: list[str]) -> str:
    """Why Exit all sent no exit for a product of an instrument the order book shows traded today
    and held, which Upstox's positions list only in another product: a conversion in Upstox's app
    moves quantity between products with no order and can show its new row late, so this cannot
    be told from a fresh position, and when that cannot be worked out nothing is sent.

    Args:
        position: The position as it would have been sent, with the unlisted product.
        listed: The products (as the app writes them) Upstox's positions do list it in.
    """
    shown = " and ".join(listed)
    return (
        f"{_shown_only_as(position)}{shown}: it may have been converted, so Exit all did not close "
        f"it as {position[2]}. Check Positions, and close it from the Upstox app if it is still "
        "held."
    )


def _shown_only_as(position: Position) -> str:
    """How ``unlisted_in_another_product`` begins, up to the products it names."""
    return (
        f"{trader_name(position)} was traded today as {position[2]}, but Upstox's positions show "
        "it only as "
    )


def row_missing(position: Position, sender: str = "exit") -> str:
    """Why nothing was sent for a contract with orders filled today that Upstox's positions do
    not list in any product, longer after its fills than Upstox takes to list a trade
    (``sudarshan.books.fills.row_overdue``): today's orders alone cannot say what the day began
    with, so what is held is in no book SUDARSHAN reads (v0.27.0).

    Args:
        position: The contract, as the app writes it.
        sender: ``"exit"`` for one exit, ``"exit_all"`` for Exit all, ``"order"`` for an order
            that reduces or crosses the position.
    """
    done = {
        "exit_all": "Exit all sent nothing for it",
        "order": "this order was not sent",
    }.get(sender, "sent no exit")
    return (
        f"{trader_name(position)} has orders filled today, but Upstox's positions do not list "
        f"it, so SUDARSHAN cannot tell how much of it you hold, and {done}. Look at Positions in "
        "the Upstox app, and close it there if it is still held."
    )


def left_unlisted(position: Position, reason: object) -> bool:
    """Whether ``reason`` is a sentence Exit all writes for a position Upstox's positions do not
    list, which it sent nothing for and no order of its own is working on (``unlisted_not_sized``,
    ``unlisted_in_another_product``, ``row_missing``): the kill switch's stop warning counts such
    a position."""
    said = str(reason or "")
    return said in (
        unlisted_not_sized(position),
        row_missing(position, "exit_all"),
    ) or said.startswith(_shown_only_as(position))


def exit_working(
    position: Position, at: float, order_ids: tuple[str, ...], order: bool = False
) -> str:
    """Why no exit was sent for a position whose earlier exit (sent at ``at``) is seen working at
    Upstox: the position is still open, so exiting again is refused until that order ends.
    ``order``: see ``on_its_way``."""
    named = f"order ending {order_ids[0][-4:]}, " if order_ids else ""
    if order:
        return (
            f"The earlier exit for {trader_name(position)} ({named}sent {clock(at)}) is still "
            "working at Upstox, so this order was not sent. Wait for it or cancel it in Orders, "
            "then send the order again."
        )
    return (
        f"The earlier exit for {trader_name(position)} ({named}sent {clock(at)}) is still "
        "working at Upstox, so no exit was sent. Cancel or modify it in Orders, then exit."
    )


def held_in_another_product(position: Position, elsewhere: dict[str, int]) -> str:
    """Why an exit sent as ``position``'s product was not sent: nothing is held in that product
    now, and the instrument is held in another (it was converted in Upstox's app).

    Args:
        position: The position as the request wrote it.
        elsewhere: The signed quantity held in each other product, by the name the app writes.
    """
    held = " and ".join(f"{abs(quantity)} in {product}" for product, quantity in elsewhere.items())
    where = " or ".join(elsewhere)
    return (
        f"No exit was sent for {trader_name(position)} as {position[2]}: nothing is held in "
        f"{position[2]} now, but {held} {'is' if len(elsewhere) == 1 else 'are'}. Send the exit "
        f"for {where}, or close it from the Upstox app."
    )


@dataclass(frozen=True)
class Hold:
    """An exit Upstox answered with order ids, held until its orders end in the order book; or
    a surface's close whose answer named none (``side``), held as ``ExitsInFlight.hold_verdict``
    says."""

    order_ids: tuple[str, ...]  # empty: the answer named none
    started: float  # monotonic, for how long it has been held
    at: float  # epoch, for the sentence
    # A close its surface sized from its own book (sudarshan.books.surface_exits) whose answer
    # may have reached Upstox and named no order: the side it closes on, BUY or SELL. Empty for
    # every other hold (one that names no order is then the EXIT_SHOWS_WITHIN_S note).
    side: str = ""
    seen_working: float | None = None  # monotonic: the last read that showed a market order
    # working on ``side``

    @property
    def unconfirmed_close(self) -> bool:
        """A surface's close whose answer named no order: the order book settles its hold."""
        return not self.order_ids and bool(self.side)


class OrderBook(dict):
    """Upstox's order book as ``{order id: status}`` (OpenAlgo's words), the shape every hold
    check reads, which can also say which market orders work on one side of a position: what
    settles the hold of a surface's close whose answer named no order (``Hold.side``).

    Args:
        statuses: ``{order id: status}``.
        market_working: ``(position, side) -> [WorkingOrder, ...]`` from the rows the statuses
            were read from, answering None when it cannot say (the broker module builds it).
        said: ``{order id: the broker's words}`` for the orders it says something of: why one was
            rejected.
        filled: ``(position, side) -> quantity`` of the position's contract that has filled today on
            ``side`` in any product, None when they cannot say.
    """

    def __init__(
        self,
        statuses: dict[str, str],
        market_working: Callable[[Position, str], list | None],
        said: dict[str, str] | None = None,
        filled: Callable[[Position, str], int | None] = lambda _position, _side: None,
    ) -> None:
        super().__init__(statuses)
        self._market_working = market_working
        self._said = said or {}
        self._filled = filled

    def said_of(self, order_id: str) -> str:
        """The broker's own words about one order, empty when it said none."""
        return self._said.get(order_id, "")

    def filled(self, position: Position, side: str) -> int | None:
        """How much of the contract of ``position`` has filled today on ``side``, in any product, or None
        when it cannot say."""
        try:
            return self._filled(position, side)
        except Exception:
            logger.exception("The order book could not say what has filled")
            return None

    def market_working(self, position: Position, side: str) -> list | None:
        """The market orders working on ``side`` of ``position``, or None when it cannot say."""
        try:
            return self._market_working(position, side)
        except Exception:
            logger.exception("The order book could not say which market orders are working")
            return None


@dataclass(frozen=True)
class WorkingOrder:
    """An order still working at the broker on a position's closing side, as Exit all read it."""

    side: str  # BUY or SELL
    quantity: int  # still to fill; 0 when the broker did not say
    kind: str = ""  # MARKET, LIMIT, SL or SL-M
    price: float = 0.0
    trigger: float = 0.0
    order_id: str = ""
    placed: str = ""  # HH:MM:SS, India's time, as the broker stamped it


def _described(order: WorkingOrder) -> str:
    """One working order in a trader's words: "a SELL 65 MARKET order (order ending 1234, ...)"."""
    what = " ".join(part for part in (order.side, str(order.quantity or ""), order.kind) if part)
    details = []
    if order.trigger > 0:
        details.append(f"trigger {order.trigger:.2f}")
    if order.price > 0 and order.kind not in ("MARKET", "SL-M"):
        details.append(f"price {order.price:.2f}")
    if order.order_id:
        details.append(f"order ending {order.order_id[-4:]}")
    if order.placed:
        details.append(f"placed {order.placed}")
    return f"a {what} order" + (f" ({', '.join(details)})" if details else "")


def market_exit_working(position: Position, orders: list[WorkingOrder], order: bool = False) -> str:
    """Why a single exit was not sent for a position with a market order on its closing side
    still working: a market exit that rests at its protected price (or one whose answer was lost
    to a restart) can still fill, and a second exit beside it would reverse the position.

    Args:
        position: The position, as the app writes it.
        orders: Every market order working on its closing side; the first is named.
        order: See ``on_its_way``.
    """
    said = _described(orders[0])
    more = len(orders) - 1
    if more:
        said += f" and {more} more {'order' if more == 1 else 'orders'}"
    them = "them" if more else "it"
    if order:
        return (
            f"{trader_name(position)} has {said} still working at Upstox, so this order was not "
            f"sent. Wait for {them} in Orders, or cancel {them} there, then send the order again."
        )
    return (
        f"{trader_name(position)} has {said} still working at Upstox, so no exit was sent. Wait "
        f"for {them} in Orders, or cancel {them} there, then exit."
    )


def order_working(position: Position, orders: list[WorkingOrder], held: int) -> str:
    """Why Exit all sent no exit for a position with an order on its closing side still working.

    A stop loss or a target left working after the position is closed can fill later and turn it
    the other way, and with the broker's book lagging, sizing only the part not covered cannot be
    trusted: so nothing is sent for the position, and the trader is told which order to cancel.
    One that covers only part of the position stops the whole exit, and the sentence says so.

    Args:
        position: The position, as the app writes it.
        orders: Every order working on its closing side; the first is named.
        held: The position's quantity, unsigned.
    """
    said = _described(orders[0])
    more = len(orders) - 1
    if more:
        said += f" and {more} more {'order' if more == 1 else 'orders'}"
    covered = sum(order.quantity for order in orders)
    if 0 < covered < held:
        working = f"working to close {covered} of the {held} held"
        working += ", so no exit was sent for any of it"
    else:
        working = "working to close it, so no exit was sent for it"
    them = "them" if more else "it"
    return f"{trader_name(position)} has {said} {working}. Cancel {them} in Orders, then exit."


def _conversion_said(position: Position, found: Conversion, order: bool = False) -> str:
    """The sentence for a position its conversion holds."""
    if found.unmatched:
        return conversion_not_matched(position, found.began, order)
    return being_converted(position, found.began, order)


def _busy_said(position: Position, since: float, rests: bool, order: bool = False) -> str:
    """The sentence for a position that is claimed, or noted, since ``since``; ``rests``: what is
    being placed is a stop, a target or a limit order."""
    return (close_being_placed if rests else on_its_way)(position, since, order)


#: Where an Exit all is counted, in the place of a position; and how many counts are kept.
_ALL: Position = ("", "", "")
_PRESSES_KEPT = 512


class ExitsInFlight:
    """The exits this process is placing and has placed just now, by book."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        # (book, *position) -> when its exit began (epoch seconds), while it is being placed.
        self._positions: dict[tuple[str, str, str, str], float] = {}
        # Those of them whose order only rests once it is placed (``one``, ``rests``).
        self._resting: set[tuple[str, str, str, str]] = set()
        # How often an exit was asked for each position, or for the whole book under ``_ALL``
        # (``presses``): a scalping stop that waits between its tries goes at once after one.
        self._presses: dict[tuple[str, str, str, str], int] = {}
        self._every: set[str] = set()
        # Per book, the exits Upstox answered (or may have answered), until their orders end.
        self._placed: dict[str, dict[Position, Hold]] = {}
        # (book, *position) -> its conversion, while that holds it; a conversion that may have
        # gone holds the position in both products with one record.
        self._converting: dict[tuple[str, str, str, str], Conversion] = {}

    def _since(self, book: str, position: Position, now: float) -> float | None:
        """When the position's latest exit began, or its latest exit with no order id was noted,
        if it is busy for a reason no order book can settle; under the lock."""
        self._forget_old(book, now)
        times = []
        began = self._positions.get((book, *position))
        if began is not None:
            times.append(began)
        noted = self._placed.get(book, {}).get(position)
        if noted is not None and not noted.order_ids and not noted.side:
            times.append(noted.at)
        return max(times) if times else None

    def conversion_settled(self, book: str, position: Position) -> None:
        """The conversion was refused, or the positions show it and the figures add up: exits of
        ``position`` may go once ``converting`` ends, and those of the other product now."""
        key = (book, *position)
        with self._lock:
            found = self._converting.get(key)
            if found is not None:
                found.until = found.check = None
                found.unmatched = False
                self._converting = {
                    each: other
                    for each, other in self._converting.items()
                    if other is not found or each == key
                }

    def _moving(self, book: str, position: Position, now: float) -> Conversion | None:
        """The conversion that still holds ``position``, if one does; under the lock."""
        found = self._converting.get((book, *position))
        if found is None or found.until is None:
            return found
        over = (
            now >= found.until
            if found.check is None
            else now - found.started > EXIT_HOLD_KEPT_AT_MOST_S
        )
        if over:
            del self._converting[(book, *position)]
            return None
        return found

    def _look_again(self, book: str, position: Position | None = None) -> None:
        """Ask the conversions that hold ``position`` (or any position of ``book``) whether their
        figures add up now, and let go of those that do. The look reads Upstox, so it is made
        outside the lock, by one caller at a time, at most once in ``CONVERSION_CHECK_EVERY_S``:
        everyone else is answered from what is known. With no conversion noted, which is
        nearly always, it takes no lock and does nothing: the claim's own hold is the first."""
        if not self._converting:  # one read of a dict's size: nothing to look at
            return
        now = time.monotonic()
        due: list[Conversion] = []
        with self._lock:
            for (claimed_in, *where), found in self._converting.items():
                if claimed_in != book or (position is not None and tuple(where) != position):
                    continue
                if (
                    found.check is None
                    or found.until is None
                    or now < found.until
                    or found.checking
                    or now - found.asked < CONVERSION_CHECK_EVERY_S
                    or any(found is each for each in due)
                ):
                    continue
                found.checking = True
                due.append(found)
        for found in due:
            agreed = None
            try:
                agreed = found.check()
            except Exception:
                logger.exception("A converted position's figures could not be looked at again")
            finally:
                with self._lock:
                    found.checking = False
                    found.asked = time.monotonic()
                    if agreed:
                        self._converting = {
                            each: other
                            for each, other in self._converting.items()
                            if other is not found
                        }
                    elif agreed is False:
                        found.unmatched = True

    @contextmanager
    def converting(self, book: str, position: Position) -> Iterator[str | None]:
        """Claim ``position`` while it is converted to another product: no exit of it starts.

        The claim is let go when the block ends, unless ``conversion_unseen`` was called in it
        and ``conversion_settled`` was not after it.

        Yields:
            None while the claim is held; otherwise the sentence saying why nothing may be
            converted now (an exit of it, an Exit all or another conversion holds it).
        """
        key = (book, *position)
        self._look_again(book, position)
        now = time.monotonic()
        since = moving = None
        with self._lock:
            resting = key in self._resting
            # Notes that are over go here, so none outlives its use.
            for each in [each for each in self._converting if each[0] == book]:
                self._moving(book, each[1:], now)
            busy = EXIT_ALL_BEING_PLACED if book in self._every else None
            if busy is None:
                since = self._since(book, position, now)
                moving = self._moving(book, position, now)
                if since is None and moving is None:
                    self._converting[key] = Conversion(time.time(), now)
        if since is not None:  # words built outside the lock
            busy = _busy_said(position, since, resting)
        elif moving is not None:
            busy = _conversion_said(position, moving)
        try:
            yield busy
        finally:
            if busy is None:
                with self._lock:
                    found = self._converting.get(key)
                    if found is not None and found.until is None:
                        del self._converting[key]

    def conversion_unseen(
        self,
        book: str,
        position: Position,
        check: Callable[[], bool | None] | None = None,
        also: Position | None = None,
        wait: float = CONVERSION_SHOWS_WITHIN_S,
        unmatched: bool = False,
        looked: bool = False,
    ) -> None:
        """The conversion may have gone: no exit of ``position``, nor of ``also`` (the same
        contract in the product it was converted to), until ``check`` says the positions rows and
        the corrected figures agree. Called inside ``converting``.

        Args:
            check: The look (``Conversion.check``), first asked ``wait`` seconds from now. None:
                the note simply ends after ``wait``, as before v0.27.0.
            also: The position in the other product, held by the same record.
            wait: How long before the first look.
            unmatched: A look has already found the figures not adding up.
            looked: The books were looked at a moment ago: the next look waits its turn.
        """
        key = (book, *position)
        now = time.monotonic()
        with self._lock:
            found = self._converting.get(key) or Conversion(time.time(), now)
            found.until, found.check, found.unmatched = now + wait, check, unmatched
            found.asked = now if looked else float("-inf")
            self._converting[key] = found
            if also is not None:
                self._converting[(book, *also)] = found

    @contextmanager
    def one(
        self, book: str, position: Position, order: bool = False, rests: bool = False
    ) -> Iterator[str | None]:
        """Claim one position's exit in ``book`` ("live" or "sandbox").

        Args:
            book: "live" or "sandbox".
            position: The position, as the app writes it.
            order: True when the claim is for an order that reduces or crosses the position
                rather than an exit (``on_its_way``); the words of a refusal say so.
            rests: True when what is claimed for is a stop, a target or a limit order: whoever is
                refused meanwhile reads that, not that an exit is on its way.

        Yields:
            None while the claim is held; otherwise the sentence saying why no exit is sent
            for it now (the claim is then not taken): an Exit all holds the book, or the
            position is busy.
        """
        key = (book, *position)
        moving = None
        self._look_again(book, position)
        with self._lock:
            self._pressed(key)
            resting = key in self._resting
            if book in self._every:
                busy, since = EXIT_ALL_BEING_PLACED, None
            else:
                now = time.monotonic()
                busy, since = None, self._since(book, position, now)
                moving = self._moving(book, position, now)
                if since is None and moving is None:
                    self._positions[key] = time.time()
                    if rests:
                        self._resting.add(key)
        if since is not None:
            busy = _busy_said(position, since, resting, order)  # built outside the lock
        elif moving is not None:
            busy = _conversion_said(position, moving, order)
        try:
            yield busy
        finally:
            if busy is None:
                with self._lock:
                    self._positions.pop(key, None)
                    self._resting.discard(key)

    @contextmanager
    def every(self, book: str) -> Iterator[str | None]:
        """Claim Exit all in ``book``: no other exit starts in it while the claim is held.

        Yields:
            None while the claim is held; otherwise the sentence saying another Exit all is
            being placed (the claim is then not taken). It never waits.
        """
        with self._lock:
            self._pressed((book, *_ALL))
            if book in self._every:
                busy = EXIT_ALL_BEING_PLACED
            else:
                self._every.add(book)
                busy = None
        try:
            yield busy
        finally:
            if busy is None:
                with self._lock:
                    self._every.discard(book)

    def why_busy(self, book: str, position: Position) -> str | None:
        """Why an exit for ``position`` would be refused right now, without claiming anything."""
        self._look_again(book, position)
        with self._lock:
            if book in self._every:
                return EXIT_ALL_BEING_PLACED
            now = time.monotonic()
            since = self._since(book, position, now)
            moving = self._moving(book, position, now)
            resting = (book, *position) in self._resting
        if since is None and moving is not None:
            return _conversion_said(position, moving)
        return None if since is None else _busy_said(position, since, resting)

    def busy(self, book: str) -> dict[Position, str]:
        """Every position busy in ``book`` now for a reason no order book can settle, each with
        the sentence that says why (an exit being placed, or noted with no order id)."""
        self._look_again(book)
        now = time.monotonic()
        with self._lock:
            self._forget_old(book, now)
            since = {
                position: hold.at
                for position, hold in self._placed.get(book, {}).items()
                if not hold.order_ids and not hold.side
            }
            for (claimed_in, *position), began in self._positions.items():
                if claimed_in == book:
                    key = tuple(position)
                    since[key] = max(began, since.get(key, began))
            moving = {
                tuple(position): self._moving(book, tuple(position), now)
                for claimed_in, *position in list(self._converting)
                if claimed_in == book
            }
            resting = {tuple(position) for at, *position in self._resting if at == book}
        said = {
            position: _conversion_said(position, found)
            for position, found in moving.items()
            if found is not None
        }
        return said | {
            position: _busy_said(position, at, position in resting)
            for position, at in since.items()
        }

    def placed(
        self, book: str, position: Position, order_ids: tuple[str, ...] = (), side: str = ""
    ) -> None:
        """Note that an exit for ``position`` in ``book`` may have placed an order just now, and
        which orders Upstox named for it. ``side``: the side a surface's close closes on
        (sudarshan.books.surface_exits); when the answer named no order, the order book then
        settles the hold (``hold_verdict``) instead of the ``EXIT_SHOWS_WITHIN_S`` note."""
        now = time.monotonic()
        side = "" if order_ids else _word(side)
        with self._lock:
            self._forget_old(book, now)
            self._placed.setdefault(book, {})[position] = Hold(order_ids, now, time.time(), side)

    def hold_verdict(
        self,
        book: str,
        position: Position,
        statuses: dict[str, str] | None,
        order: bool = False,
    ) -> str | None:
        """Why an exit for ``position`` is refused because of an earlier exit's orders, or None.

        Args:
            book: "live" or "sandbox".
            position: The position, as the app writes it.
            statuses: Upstox's order book as ``{order id: status}`` (OpenAlgo's words), read for
                this exit; None when it could not be read.
            order: True when what is refused is an order that reduces or crosses the position,
                not an exit (``on_its_way``); the words say so.

        A hold ends here, for good, when every order of it shows complete, cancelled or rejected;
        a hold whose orders cannot be seen ends only ``EXIT_HOLD_UNCONFIRMED_S`` after its answer.
        A surface's close whose answer named no order is settled as ``_close_verdict`` says.
        """
        with self._lock:
            hold = self._placed.get(book, {}).get(position)
        if hold is not None and hold.unconfirmed_close:
            return self._close_verdict(book, position, hold, statuses, order)
        if hold is None or not hold.order_ids:
            return None
        seen = None if statuses is None else [statuses.get(each) for each in hold.order_ids]
        if seen is not None and all(each in FINAL_STATUSES for each in seen):
            ended = True
            said = None
        elif seen is not None and any(
            each is not None and each not in FINAL_STATUSES for each in seen
        ):
            ended = False
            working = tuple(
                each
                for each, status in zip(hold.order_ids, seen, strict=True)
                if status is not None and status not in FINAL_STATUSES
            )
            said = exit_working(position, hold.at, working, order)
        else:  # not read, or an order the book does not list
            ended = time.monotonic() - hold.started > EXIT_HOLD_UNCONFIRMED_S
            said = None if ended else first_exit_unconfirmed(position, hold.at, order)
        if ended:
            self._end(book, position, hold)
        return said

    def _close_verdict(
        self,
        book: str,
        position: Position,
        hold: Hold,
        statuses: dict[str, str] | None,
        order: bool,
    ) -> str | None:
        """``hold_verdict`` for a surface's close whose answer named no order (``Hold.side``).

        No order id can be looked up, and the surface sizes its next close from Upstox's
        positions, which can show the fill a minute late: so the hold stands
        ``EXIT_HOLD_UNCONFIRMED_S`` from the answer whatever the order book says, and after that
        while the book shows a market order working on the side the close closes on (it may be
        that close, resting at its protected price), counted again from the last read that showed
        one. It ends at the first read after that which shows none. A read that failed, or a book
        that cannot say, ends nothing (the way the risk gate keeps a market exit's claim,
        sudarshan/guard/gate.py); ``_forget_old``, which every claim, Exit all and surface close
        runs before asking here, lets no such hold last past ``EXIT_HOLD_KEPT_AT_MOST_S``.
        """
        now = time.monotonic()
        working = (
            statuses.market_working(position, hold.side)
            if isinstance(statuses, OrderBook)
            else None
        )
        if working:
            with self._lock:
                recent = self._placed.get(book)
                if recent is not None and recent.get(position) is hold:
                    recent[position] = replace(hold, seen_working=now)
            return market_exit_working(position, working, order)
        since = hold.started if hold.seen_working is None else max(hold.started, hold.seen_working)
        if working is not None and now - since > EXIT_HOLD_UNCONFIRMED_S:
            self._end(book, position, hold)
            return None
        return close_not_confirmed(position, hold.at, order)

    def _end(self, book: str, position: Position, hold: Hold) -> None:
        """End ``hold``, unless a newer one has taken its place."""
        with self._lock:
            recent = self._placed.get(book)
            if recent is not None and recent.get(position) is hold:
                del recent[position]
                if not recent:
                    del self._placed[book]

    def exit_begun(
        self, book: str, position: Position, since: float, own: Collection[str] = ()
    ) -> bool:
        """Whether an exit of ``position``, or an Exit all, is being placed in ``book`` now, or one
        of ``position`` was placed at ``since`` (epoch seconds) or later. For a set of legs that
        sells against what it has just bought (``sudarshan/books/legs.py``); ``own`` are the
        set's own orders, whose holds are not exits of what it bought."""
        with self._lock:
            if book in self._every or (book, *position) in self._positions:
                return True
            hold = self._placed.get(book, {}).get(position)
            if hold is None or hold.at < since:
                return False
            return not (hold.order_ids and set(hold.order_ids) <= set(own))

    def placed_lately(self, book: str) -> set[Position]:
        """The positions with a note or a hold of an exit in ``book``."""
        with self._lock:
            self._forget_old(book, time.monotonic())
            return set(self._placed.get(book, {}))

    def _forget_old(self, book: str, now: float) -> None:
        """Drop the notes that name no order and are older than ``EXIT_SHOWS_WITHIN_S``, and the
        holds of a surface's close older than ``EXIT_HOLD_KEPT_AT_MOST_S``, in ``book``; call
        under the lock. A hold on Upstox's orders is never dropped here: only the order book ends
        it, or ``EXIT_HOLD_UNCONFIRMED_S`` when the book cannot say, at the next exit for the
        position (``hold_verdict``), so no timer is needed."""
        recent = self._placed.get(book)
        if recent is None:
            return
        for position, hold in list(recent.items()):
            if hold.unconfirmed_close:
                gone = now - hold.started > EXIT_HOLD_KEPT_AT_MOST_S
            else:
                gone = not hold.order_ids and now - hold.started > EXIT_SHOWS_WITHIN_S
            if gone:
                del recent[position]
        if not recent:
            del self._placed[book]

    def converted(self, book: str, position: Position) -> bool:
        """Whether a conversion to another product holds ``position`` now (``converting``)."""
        with self._lock:
            return self._moving(book, position, time.monotonic()) is not None

    def every_held(self, book: str) -> bool:
        """Whether an Exit all holds ``book`` now (M5.13: the kill switch's resume waits)."""
        with self._lock:
            return book in self._every

    def _pressed(self, key: tuple[str, str, str, str]) -> None:
        """Count one more exit asked for ``key``; under the lock. Emptied when it has grown large:
        every count then reads as changed once, which costs a waiting stop one early try."""
        if len(self._presses) > _PRESSES_KEPT:
            self._presses.clear()
        self._presses[key] = self._presses.get(key, 0) + 1

    def pressed(self, book: str, position: Position) -> None:
        """An exit of ``position`` was asked for on a surface that takes no claim (the scalping
        terminal's Close in the sandbox)."""
        with self._lock:
            self._pressed((book, *position))

    def presses(self, book: str, position: Position) -> int:
        """How often an exit of ``position`` was asked for in ``book`` so far, by anyone and
        whatever came of it, Exit all included. Only whether it has changed means something."""
        with self._lock:
            return self._presses.get((book, *position), 0) + self._presses.get((book, *_ALL), 0)

    def __len__(self) -> int:
        """How many claims are held right now."""
        with self._lock:
            return len(self._positions) + len(self._every)


EXITS = ExitsInFlight()


def one_exit(book: str, exchange: object, symbol: object, product: object, order: bool = False):
    """``EXITS.one`` for a position however its caller spelled it; ``order`` as there."""
    return EXITS.one(book, position_of(exchange, symbol, product), order)


def why_busy(book: str, exchange: object, symbol: object, product: object) -> str | None:
    """Why an exit for this position would be refused right now (``EXITS.why_busy``).

    The phone's Exit asks first, so a second tap is answered at once instead of waiting behind
    the first for the broker's per-symbol lock; the claim itself is taken under that lock,
    before the read the exit is sized from (broker/upstox/api/order_api.py).
    """
    return EXITS.why_busy(book, position_of(exchange, symbol, product))


def exit_placed(
    book: str,
    exchange: object,
    symbol: object,
    product: object,
    order_ids: object = (),
) -> None:
    """Note that an exit for this position may have placed an order just now.

    Called by every exit in the Live book that was not refused, before its claim (or, for Exit
    all, the book's) is let go: a second exit that came before the order book shows this one
    ended would close the position again. ``order_ids`` are the orders Upstox named for it.
    """
    ids = tuple(str(each).strip() for each in (order_ids or ()) if str(each or "").strip())
    EXITS.placed(book, position_of(exchange, symbol, product), ids)


def hold_verdict(
    book: str,
    exchange: object,
    symbol: object,
    product: object,
    statuses: dict[str, str] | None,
    order: bool = False,
) -> str | None:
    """Why an exit for this position is refused because of an earlier exit's orders
    (``EXITS.hold_verdict``), or None; ``order`` as there."""
    return EXITS.hold_verdict(book, position_of(exchange, symbol, product), statuses, order)


def exit_all_held(book: str) -> bool:
    """Whether an Exit all is being placed in ``book`` now (``EXITS.every_held``)."""
    return EXITS.every_held(book)


def busy_positions(book: str) -> dict[Position, str]:
    """Every position busy in ``book`` now, each with the sentence that says why (``EXITS.busy``)."""
    return EXITS.busy(book)


def close_all_once(book: str, close_all: Callable, *args):
    """Run one Exit all in ``book`` while holding the whole book, whichever surface it came from.

    Args:
        book: "live" or "sandbox".
        close_all: The broker's ``close_all_positions``, answering ``(body, status)``. It skips
            the busy positions (``busy_positions``) and notes each exit it sends
            (``exit_placed``), while the book is still held.
        *args: What ``close_all`` takes.

    Returns:
        ``close_all``'s own answer; or ``({"status": "error", "message": <why>}, 409)`` at once,
        without calling it, while another Exit all runs in that book.
    """
    with EXITS.every(book) as busy:
        if busy:
            logger.warning(f"Exit all refused while another is being placed ({book})")
            return {"status": "error", "message": busy}, 409
        return close_all(*args)
