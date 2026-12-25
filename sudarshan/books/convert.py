"""A position converted from Intraday to a product that is kept overnight (M6.9).

``POST /sudarshan/books/api/convert`` (``blueprints/sudarshan_books.py``) asks for one position: MIS to
NRML for a future or an option, MIS to CNC for shares that were bought, the whole of it or a part.
No other direction. OpenAlgo has no service for this, so the call itself is the Upstox module's own
(``broker/upstox/api/convert_api.py``); the sandbox does the same on its own books
(``convert_sandbox.py``).

Nothing the screen says is taken on trust. This module

1. checks the setting (``SUDARSHAN_CONVERT_POSITION``) for the book, the app's mode against the
   mode the screen showed, the Upstox login and the kill switch;
2. claims the request (one request converts once, however often it arrives) and the position
   (``exit_guard.EXITS.converting``), so no exit of it is sized from a row that is about to move,
   and none that is on its way is overtaken;
3. reads the contract's books fresh, inside the claim, and sizes from them: the side shown must
   still be the side held, no more than is held, whole lots, no market order at work on it, and
   nothing held the other way in the product asked for;
4. asks Upstox once;
5. says what is true now, from the positions: converted when they show it; taken but not shown yet;
   refused, in Upstox's words; or not confirmed;
6. keeps exits of the contract held, in MIS and in the product it took, until the books add up
   (v0.27.0 review 3). Every exit is sized from the positions rows corrected by the order book's
   fills (``fills.held_by_product``), and that correction reads a converted row whose day's
   figures did not move with it as a second position: 65 in MIS and 65 in NRML. Whether Upstox
   writes its rows that way is not documented. So "converted" is said only when the rows show
   the conversion and the corrected figures say the same as the rows; while they do not, the
   answer says so, no exit or order on the contract is sized by this app, and the same look is
   made again when an exit asks (``exit_guard.Conversion.check``).

It places, changes and cancels no order. A stop or a target resting in MIS stays in MIS and does not
follow: the answer names each one, so the screen can say so.

Nothing waits under a lock; the request holds one green thread or one pool thread while Upstox
answers: correct under eventlet, gthread and the development server.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from sudarshan.books import exit_guard, leftover_books, order_flags
from sudarshan.books import fills as filled_book
from sudarshan.books import leftover_rule as rule
from sudarshan.books.legs import Refused
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

INTRADAY = "MIS"
#: What an Intraday position becomes, by exchange.
KEPT = {"NFO": "NRML", "BFO": "NRML", "NSE": "CNC", "BSE": "CNC"}
MEANING = {"NRML": "NRML, carried forward", "CNC": "Delivery (CNC)"}

#: What became of a conversion.
CONVERTED = "converted"  # the positions show it, and the figures add up
ACCEPTED = "accepted"  # taken; the positions do not show it yet, or their figures do not add up
REFUSED = "refused"
UNCONFIRMED = "unconfirmed"

#: How long the positions are looked at for the conversion after Upstox's answer, and how often.
SHOWS_FOR_S = 3.0
LOOK_AGAIN_S, LOOK_AT_MOST_S = 0.3, 1.0
#: The requests remembered, so that one sent twice converts once.
REQUESTS_KEPT = 100

_REQUEST = re.compile(r"[A-Za-z0-9-]{8,64}")
_NOTHING = "Nothing was converted."
OFF_SAID = f"Converting a position is off on this server. {_NOTHING}"
NO_LOGIN_SAID = f"Log in to Upstox first. {_NOTHING}"
NOT_READ_SAID = f"This position could not be read. {_NOTHING} Open Positions again."
STILL_SAID = "This conversion is still being sent. Wait for it, then look at Positions."
KILL_SWITCH_SAID = (
    f"The kill switch is on, and a converted position stays open overnight. {_NOTHING} Exit the "
    "position, or resume trading from Settings > Risk first."
)


@dataclass(frozen=True)
class Position:
    """What is to be converted, as it was asked."""

    exchange: str
    symbol: str
    long: bool
    quantity: int
    kept: str  # the product it becomes

    @property
    def side(self) -> str:
        return "BUY" if self.long else "SELL"

    @property
    def signed(self) -> int:
        return self.quantity if self.long else -self.quantity

    @property
    def place(self) -> exit_guard.Position:
        return exit_guard.position_of(self.exchange, self.symbol, INTRADAY)

    @property
    def name(self) -> str:
        return exit_guard.trader_name(self.place)


class Requests:
    """What each request came to. Checked and claimed in one hold of a real lock, which is held
    for dict work only."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._answers: OrderedDict[str, tuple[dict, int] | None] = OrderedDict()

    def begin(self, request: str) -> tuple[dict, int] | None:
        """None: it is this caller's. Otherwise what the first one came to."""
        with self._lock:
            if request in self._answers:
                known = self._answers[request]
                return known or ({"status": "error", "message": STILL_SAID}, 409)
            while len(self._answers) >= REQUESTS_KEPT:
                self._answers.popitem(last=False)
            self._answers[request] = None
            return None

    def end(self, request: str, answer: tuple[dict, int]) -> None:
        with self._lock:
            if request in self._answers:
                self._answers[request] = answer


REQUESTS = Requests()


# ---- the two pipes -------------------------------------------------------------------------------
class _Live:
    """Upstox's books, and its own conversion call."""

    book = order_flags.LIVE_BOOK

    def __init__(self, token: str) -> None:
        self.token = token

    def read(self, asked: Position) -> leftover_books.Books:
        return leftover_books.live(self.token, asked.exchange, asked.symbol)

    def send(self, asked: Position) -> tuple[str, str]:
        from broker.upstox.api import convert_api
        from broker.upstox.mapping.transform_data import map_product_type

        upstox = leftover_books._upstox()
        outcome, said = convert_api.convert_position(
            str(upstox.get_token(asked.symbol, asked.exchange)),
            map_product_type(INTRADAY),
            map_product_type(asked.kept),
            asked.side,
            asked.quantity,
            self.token,
        )
        upstox._invalidate_position_cache(self.token)
        return outcome, said

    def figures(self, asked: Position) -> tuple[dict[str, int], dict[str, int] | None] | None:
        """What the positions rows list now, by product, and what is held as every exit sizes it
        (the rows corrected by the order book, read after them); None when the positions did not
        answer, and no second figure when it cannot be worked out."""
        upstox = leftover_books._upstox()
        token = str(upstox.get_token(asked.symbol, asked.exchange) or "").strip()
        try:
            positions = leftover_books._read(upstox.get_positions, self.token)
            rows = {
                leftover_books._product(upstox, asked.exchange, row.get("product")): int(
                    float(row.get("quantity") or 0)
                )
                for row in positions
                if leftover_books._token(row) == token
            }
        except (leftover_books.Unreadable, TypeError, ValueError):
            return None
        try:
            orders = leftover_books._read(upstox.get_order_book, self.token)
            held = leftover_books._app_products(
                upstox, asked.exchange, filled_book.held_by_product(positions, orders, token)
            )
        except (leftover_books.Unreadable, OverflowError):
            held = None
        return rows, held


class _Sandbox:
    """The sandbox's books, and the same conversion on them (``convert_sandbox.py``)."""

    book = order_flags.SANDBOX_BOOK

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id

    def read(self, asked: Position) -> leftover_books.Books:
        return leftover_books.sandbox(self.user_id, asked.exchange, asked.symbol)

    def send(self, asked: Position) -> tuple[str, str]:
        from sudarshan.books import convert_sandbox

        return convert_sandbox.convert_position(
            self.user_id, asked.exchange, asked.symbol, INTRADAY, asked.kept, asked.signed
        )

    def figures(self, asked: Position) -> tuple[dict[str, int], dict[str, int] | None] | None:
        """The sandbox's rows are its own tables: what they list is what is held."""
        try:
            held = self.read(asked).held
        except leftover_books.Unreadable:
            return None
        return (dict(held), held) if held is not None else None


def _in_analyze_mode() -> bool:
    from database.settings_db import get_analyze_mode

    return bool(get_analyze_mode())


def _kill_switch_on(book: str) -> bool:
    """Whether the kill switch refuses new risk in this book, or cannot be read to say no."""
    from sudarshan.guard import flag, gate

    if not flag.covers(book):
        return False
    state = gate.GATE.state()
    return state is None or bool(state.on)


def _pipe_for(user: str, book: str) -> _Live | _Sandbox:
    """Where this conversion goes, decided once; refused when it may not go there."""
    if not order_flags.covers(order_flags.CONVERT_POSITION, book):
        raise Refused(403, OFF_SAID)
    if _in_analyze_mode() != (book == order_flags.SANDBOX_BOOK):
        now = "Live" if book == order_flags.SANDBOX_BOOK else "Analyze mode"
        raise Refused(
            409, f"The app is in {now} now, not in the mode of this screen. {_NOTHING} Open "
            "Positions again."
        )  # fmt: skip
    from database.auth_db import get_api_key_for_tradingview, get_auth_token_broker

    api_key = get_api_key_for_tradingview(user)
    if not api_key:
        raise Refused(403, NO_LOGIN_SAID)
    if _kill_switch_on(book):
        raise Refused(403, KILL_SWITCH_SAID)
    if book == order_flags.SANDBOX_BOOK:
        from services.sandbox_service import get_user_id_from_apikey

        user_id = get_user_id_from_apikey(api_key)
        if not user_id:
            raise Refused(403, NO_LOGIN_SAID)
        return _Sandbox(user_id)
    token, broker = get_auth_token_broker(api_key)
    if not token or str(broker or "").lower() != "upstox":
        raise Refused(403, NO_LOGIN_SAID)
    return _Live(token)


# ---- what was asked, and what the books say of it ------------------------------------------------
def _contract(symbol: str, exchange: str) -> Any:
    from database.token_db_enhanced import get_symbol_info

    return get_symbol_info(symbol, exchange)


def _asked(raw: dict[str, Any]) -> Position:
    """The position as asked, checked against today's contract list; never changed to fit."""
    exchange, symbol, side, quantity = (
        raw.get(name) for name in ("exchange", "symbol", "side", "quantity")
    )
    if (
        exchange not in KEPT
        or not (isinstance(symbol, str) and 0 < len(symbol) <= 64)
        or side not in ("LONG", "SHORT")
        or isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity <= 0
    ):
        raise Refused(400, NOT_READ_SAID)
    asked = Position(exchange, symbol, side == "LONG", quantity, KEPT[exchange])
    if asked.kept == "CNC" and not asked.long:
        raise Refused(
            400,
            f"{asked.name} was sold, and only shares you bought can become Delivery. {_NOTHING}",
        )
    info = _contract(symbol, exchange)
    if info is None:
        raise Refused(400, NOT_READ_SAID)
    lot = int(getattr(info, "lotsize", 0) or 1) if asked.kept == "NRML" else 1
    if quantity % lot:
        raise Refused(400, f"{asked.name}: convert whole lots of {lot}. {_NOTHING}")
    return asked


def _checked(asked: Position, books: leftover_books.Books) -> None:
    """Refuse what the books, read inside the claim, do not allow."""
    if books.held is None:
        raise Refused(
            409,
            f"SUDARSHAN could not work out how much you hold in {asked.name} from Upstox's "
            f"positions and orders. {_NOTHING} Try again in a minute, or convert it in the "
            "Upstox app.",
        )
    held = books.held.get(INTRADAY, 0)
    if held == 0 or (held > 0) != asked.long:
        raise Refused(
            409,
            f"Your books no longer show {asked.name} as this position in {INTRADAY}. {_NOTHING} "
            "Look at Positions again.",
        )
    if asked.quantity > abs(held):
        raise Refused(
            409, f"You hold {abs(held)} of {asked.name} in {INTRADAY}, not {asked.quantity}. "
            f"{_NOTHING}"
        )  # fmt: skip
    other = books.held.get(asked.kept, 0)
    if other and (other > 0) != asked.long:
        way = "bought" if other > 0 else "sold"
        raise Refused(
            409,
            f"{asked.name} is also held the other way: {abs(other)} {way} in {asked.kept}. "
            f"{_NOTHING} Close one of the two first.",
        )
    if any(
        order.kind == rule.MARKET and order.state in (rule.WORKING, rule.CHANGING)
        for order in books.orders
    ):
        raise Refused(
            409,
            f"An order at market is still working on {asked.name}. {_NOTHING} Wait for it in "
            "Orders, then look at Positions again.",
        )


def _left(asked: Position, books: leftover_books.Books) -> list[dict[str, Any]]:
    """The stops and targets at rest in MIS on the closing side: they stay in MIS."""
    closing = "SELL" if asked.long else "BUY"
    return [
        {
            "kind": "stop" if order.kind == rule.STOP else "target",
            "quantity": order.quantity - order.filled,
            "trigger": leftover_books._number(books.rows.get(order.id, {}).get("trigger_price")),
            "price": leftover_books._number(books.rows.get(order.id, {}).get("price")),
        }
        for order in books.orders
        if order.side == closing
        and order.product == INTRADAY
        and order.kind != rule.MARKET
        and order.state in (rule.WORKING, rule.CHANGING)
    ]


# ---- the conversion ------------------------------------------------------------------------------
_clock, _sleep = time.monotonic, time.sleep


#: What a look at the books after a conversion found.
SHOWN, UNMATCHED, NOT_SHOWN = "shown", "unmatched", "not shown"


def _wanted(asked: Position, held: dict[str, int]) -> dict[str, int]:
    """What each of the two products holds once the conversion is through."""
    return {
        INTRADAY: held.get(INTRADAY, 0) - asked.signed,
        asked.kept: held.get(asked.kept, 0) + asked.signed,
    }


def _add_up(rows: dict[str, int], held: dict[str, int] | None) -> bool:
    """Whether the rows and the figures every exit is sized from say the same of the contract."""
    return held is not None and all(
        held.get(product, 0) == rows.get(product, 0) for product in {*rows, *held}
    )


def _looked(pipe: _Live | _Sandbox, asked: Position, wanted: dict[str, int] | None) -> str | None:
    """One look: ``SHOWN`` when the rows show ``wanted`` (any rows when it is None) and add up
    with the corrected figures, ``UNMATCHED`` when they show it and do not add up, ``NOT_SHOWN``
    when the rows are not there yet; None when the positions did not answer."""
    now = pipe.figures(asked)
    if now is None:
        return None
    rows, held = now
    if wanted is not None and any(rows.get(each, 0) != wanted[each] for each in wanted):
        return NOT_SHOWN
    return SHOWN if _add_up(rows, held) else UNMATCHED


def _shown(pipe: _Live | _Sandbox, asked: Position, held: dict[str, int]) -> str:
    """Whether the books come to show the conversion, looked at for ``SHOWS_FOR_S``: ``SHOWN``
    at once when they do and add up; else what the last look that answered found."""
    wanted = _wanted(asked, held)
    ends, pause, last = _clock() + SHOWS_FOR_S, LOOK_AGAIN_S, NOT_SHOWN
    while True:
        last = _looked(pipe, asked, wanted) or last
        if last == SHOWN or _clock() + pause > ends:
            return last
        _sleep(pause)
        pause = min(pause * 2, LOOK_AT_MOST_S)


def _matched(
    pipe: _Live | _Sandbox, asked: Position, wanted: dict[str, int] | None, believed_at: float
):
    """The look an exit makes again later (``exit_guard.Conversion.check``): True when the rows
    and the corrected figures add up, False when they do not, None when it cannot be said. Until ``believed_at`` the rows must also show ``wanted``:
    Upstox took the conversion, so rows that still show the old position are only late. After
    it, and for a conversion whose answer never came, the rows are taken as they stand."""

    def check() -> bool | None:
        found = _looked(pipe, asked, wanted if _clock() < believed_at else None)
        if found is None or found == NOT_SHOWN:
            return None  # not read, or the rows are only late: as it was
        if found == UNMATCHED:
            logger.warning(
                f"After the conversion of {asked.name}, Upstox's positions rows and the day's "
                "fills do not add up: exits of it stay held"
            )
        return found == SHOWN

    return check


def _said(outcome: str, asked: Position, why: str, sandbox: bool, unmatched: bool = False) -> str:
    where = "the sandbox" if sandbox else "Upstox"
    what = f"{asked.quantity} {asked.name}"
    if outcome == CONVERTED:
        until = "until you sell them" if asked.kept == "CNC" else "until you exit it or it expires"
        return f"Converted {what} to {MEANING[asked.kept]}. It stays open {until}."
    if outcome == ACCEPTED and unmatched:
        return (
            f"Upstox's positions show {what} as {asked.kept} now, but they do not add up with "
            "today's orders for it yet. Until they do, SUDARSHAN sends no exit and sizes no order "
            "on it. Look at Positions in a minute; if an Exit is still refused then, exit it in "
            "the Upstox app."
        )
    if outcome == ACCEPTED:
        return (
            f"{where.capitalize() if sandbox else where} took the conversion of {what} to "
            f"{asked.kept}. Positions can take a minute to show it: look there before you exit it."
        )
    if outcome == REFUSED:
        return (
            f"{where.capitalize() if sandbox else where} did not convert {asked.name}"
            f"{f': {why}' if why else ''}. It is still Intraday ({INTRADAY})."
        )
    return (
        f"The conversion of {what} is not confirmed: it may have gone through. Check Positions, "
        "here and in the Upstox app, before converting it again."
    )


_STATUS = {CONVERTED: 200, ACCEPTED: 200, REFUSED: 409, UNCONFIRMED: 502}


def convert(user: str, raw: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Convert one position, or a part of it, and say what became of it.

    Args:
        user: The owner's user name, from the session.
        raw: ``{"request", "mode", "exchange", "symbol", "side", "quantity"}``: the id the screen
            gave this confirmation, the book it showed ("live" or "sandbox"), the position as
            shown ("LONG" or "SHORT") and how much of it.

    Returns:
        ``({"status", "outcome", "message", "left"}, status)``. ``outcome`` is one of this
        module's four; ``left`` names the stops and targets that stay in MIS.
    """
    request = raw.get("request")
    if not isinstance(request, str) or not _REQUEST.fullmatch(request):
        return _refusal(Refused(400, NOT_READ_SAID))
    known = REQUESTS.begin(request)
    if known is not None:
        return known
    # What a request that breaks came to: it may have gone.
    answer = {"status": "error", "outcome": UNCONFIRMED, "not_confirmed": True}, 502
    try:
        answer = _convert(user, raw)
    except Refused as no:
        answer = _refusal(no)
    finally:
        REQUESTS.end(request, answer)
    return answer


def _refusal(no: Refused) -> tuple[dict[str, Any], int]:
    return {"status": "error", "outcome": REFUSED, "message": no.message}, no.status


def _convert(user: str, raw: dict[str, Any]) -> tuple[dict[str, Any], int]:
    book = raw.get("mode")
    if book not in (order_flags.LIVE_BOOK, order_flags.SANDBOX_BOOK):
        raise Refused(400, NOT_READ_SAID)
    pipe = _pipe_for(user, book)
    asked = _asked(raw)
    guard = exit_guard.EXITS
    unmatched = False
    with guard.converting(book, asked.place) as busy:
        if busy is not None:
            raise Refused(409, f"{_NOTHING} {busy}")
        try:
            books = pipe.read(asked)
        except leftover_books.Unreadable as exc:
            logger.warning(f"A position was not converted: {exc} was not read")
            raise Refused(
                409, f"Your books could not be read just now. {_NOTHING} Try again in a minute."
            ) from exc
        _checked(asked, books)
        kept = exit_guard.position_of(asked.exchange, asked.symbol, asked.kept)
        wanted, wait = _wanted(asked, books.held), exit_guard.CONVERSION_SHOWS_WITHIN_S
        # From here on it may go, whatever breaks: the contract is held in both products until
        # a look finds its rows and its corrected figures adding up, the first after a minute.
        guard.conversion_unseen(
            book, asked.place, _matched(pipe, asked, None, 0.0), also=kept, wait=wait
        )
        outcome, why = pipe.send(asked)
        if outcome == REFUSED:
            guard.conversion_settled(book, asked.place)
        else:
            shown = _shown(pipe, asked, books.held)
            unmatched = shown == UNMATCHED
            if shown == SHOWN:
                guard.conversion_settled(book, asked.place)
            elif unmatched or outcome == "done":
                # Upstox took it: looked at again as soon as an exit asks, and until a minute
                # has passed only rows that show the conversion count.
                guard.conversion_unseen(
                    book, asked.place, _matched(pipe, asked, wanted, _clock() + wait),
                    also=kept, wait=0.0, unmatched=unmatched, looked=True,
                )  # fmt: skip
            if shown == SHOWN:
                outcome = CONVERTED
            elif unmatched or outcome == "done":
                outcome = ACCEPTED
            else:
                outcome = UNCONFIRMED
    logger.info(f"Conversion of {asked.name} from {INTRADAY} to {asked.kept}: {outcome}")
    if unmatched:
        logger.warning(
            f"The conversion of {asked.name} shows in Upstox's positions, and they do not add up "
            "with the order book's fills: no exit of it is sized here until they do"
        )
    said = _said(outcome, asked, why, book == order_flags.SANDBOX_BOOK, unmatched)
    body: dict[str, Any] = {
        "status": "success" if outcome in (CONVERTED, ACCEPTED) else "error",
        "outcome": outcome,
        "message": said,
        "left": [] if outcome == REFUSED else _left(asked, books),
    }
    if outcome == UNCONFIRMED:
        body["not_confirmed"] = True
    if unmatched:
        body["unmatched"] = True
    return body, _STATUS[outcome]
