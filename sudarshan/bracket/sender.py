"""Inside OpenAlgo: what the books say of a watched position, and the one exit (M5.20).

``sudarshan-bracket`` decides that a level is reached; it never sends an order. It asks here, over
the sealed routes of ``blueprints/sudarshan_bracket.py``, and this module sends through what every
other surface uses:

* **Live**: ``sudarshan.books.surface_exits.exit_once`` around ``place_order_with_auth`` with
  ``force_live=True``, exactly as the strategy module's exits go
  (``services/strategy_module/order_dispatch._dispatch_live``): one claim per position with every
  surface, the hold of an earlier exit respected, the positions read first and the orders after,
  sized by the fills, never more than is held, never on the side that would add. The pipe is the
  record's own: the app's Analyze switch is not read (M1).
* **Sandbox**: the smart order to size 0 that the app's own Exit places in Analyze mode, with the
  pipe decided (``analyze=True``), under the same one-at-a-time claim, after the side was checked.
  The app's mode is not read either (M2).

Neither goes through the order mode's queue: in Semi-Auto an order that comes with an API key waits
for a tap in the Action Center, and an exit that waits for a tap is no exit. Both services are
called past it with the session in hand, as the strategy module does (M6).

Two things are added to ``exit_once``'s reading of the books, both under its claim:

* the owner's **own** stop or target resting on the closing side is cancelled first, through the
  app's own cancel, and the books are read once more: the exit goes when they show it gone, is
  sized on what is held then (so one that filled while it was being cancelled is not sold a
  second time), and is not sent while it still rests (L15 to L18, ``own_orders.py``). So is a GTT
  of his that waits at Upstox (L19, ``own_gtts.py``), and before them: while it still waits the
  exit does not go, so his resting stop stays. Nothing of his is cancelled for an exit that is
  known not to go now (L21): every reason to send nothing that can be known beforehand is asked
  before the first cancel, under the same claim, so no hold can be noted between the question and
  the cancel;
* a closing order that is not his to cancel (a strategy's, a GTT's leg) and is already the exit
  (a stop that triggered or whose trigger the price has reached, a limit the price has reached)
  counts as working for what it covers: nothing is sent beside it, and when it covers less than
  is held only the difference is sent (L7). One that still waits far from the price does not
  count (L6), as with the app's Exit.

Every answer is a dict with ``outcome`` (``contract.OUTCOMES``), the ``stage`` and, when it is
known, ``logged_in``. Nothing here starts a thread, a timer or a loop.
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from sudarshan.books import exit_guard, surface_exits
from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, own_gtts, own_orders, words
from utils.logging import get_logger

logger = get_logger(__name__)

#: The strategy name the exit carries in the order log, the alerts and the journal.
STRATEGY = "Server watch"
#: How far ahead the next trading day is looked for.
LOOK_AHEAD_DAYS = 15
STOP_KINDS = frozenset({"SL", "SL-M"})
GTT = "GTT"  # the kind of a GTT among working orders (``left_words``, ``exit_guard.WorkingOrder``)
#: The sandbox's words for an order still open.
SANDBOX_OPEN = ("open", "trigger pending", "trigger_pending")


# ---- the owner's session -----------------------------------------------------------------------
class Owner:
    """The owner's name, api key and Upstox session, read once for one request."""

    def __init__(self) -> None:
        from database.auth_db import get_api_key_for_tradingview, get_auth_token_broker
        from database.user_db import find_user_by_username

        user = find_user_by_username()
        self.name = user.username if user is not None else None
        self.api_key = get_api_key_for_tradingview(self.name) if self.name else None
        token, broker = get_auth_token_broker(self.api_key) if self.api_key else (None, None)
        self.token = token if str(broker or "").lower() == "upstox" else None
        self.broker = broker

    def fresh(self) -> bool:
        """Whether today's Upstox login is on record. Asked of OpenAlgo's own records, never of
        Upstox: yesterday's token stays stored after it stopped working."""
        if not (self.name and self.token):
            return False
        try:
            from blueprints.sudarshan_autologin import _holds_fresh_token

            return bool(_holds_fresh_token(self.name))
        except Exception:
            logger.exception("The server watch could not tell whether the login is today's")
            return True  # not known: an exit is still tried, and Upstox's own answer says it


def _answer(outcome: str, **more: Any) -> dict[str, Any]:
    return {"outcome": outcome, "stage": flag.stage(), **more}


def ready() -> dict[str, Any]:
    """Whether an exit could be sent: this app answers, and is logged in. Asks Upstox nothing."""
    return _answer("ok", logged_in=Owner().fresh())


# ---- the instrument ----------------------------------------------------------------------------
def session_of(exchange: str, symbol: str, expiry: date | None, now_ms: int) -> dict[str, Any]:
    """The instrument's own trading hours on the IST day of ``now_ms`` and when it opens next, from
    OpenAlgo's calendar (holidays and special sessions included) and the expiry's own stop."""
    from database.market_calendar_db import get_effective_session_window
    from sudarshan import index_contracts
    from sudarshan.instrument_session import IST, stop_of

    today = datetime.fromtimestamp(now_ms / 1000, IST).date()

    def window(day: date) -> tuple[int, int] | None:
        if expiry is not None and day > expiry:
            return None
        found = get_effective_session_window(day, exchange)
        if not found:
            return None
        start, end = int(found["start_ms"]), int(found["end_ms"])
        if day == expiry:
            index = index_contracts.is_index_contract(symbol)
            end = stop_of(exchange, day, expiry, index=index, session_end_ms=end) or end
        return start, end

    now = window(today)
    upcoming = None
    for ahead in range(1, LOOK_AHEAD_DAYS + 1):
        later = window(today + timedelta(days=ahead))
        if later is not None:
            upcoming = later[0]
            break
    last = expiry is not None and today == expiry
    ended = now is None or now_ms >= now[1]
    return {
        "day": today.isoformat(),
        "start_ms": now[0] if now else None,
        "end_ms": now[1] if now else None,
        "next_start_ms": upcoming,
        "last": last,
        "stopped": expiry is not None and (today > expiry or (last and ended)),
    }


def instrument(exchange: str, symbol: str, now_ms: int) -> dict[str, Any] | None:
    """The contract's feed key, lot, price step and hours; None while the instrument list does not
    have it (or lacks one of them)."""
    from database.token_db_enhanced import get_symbol_info
    from sudarshan.instrument_session import parse_expiry

    info = get_symbol_info(symbol, exchange)
    key = str(getattr(info, "token", "") or "")
    tick = float(getattr(info, "tick_size", 0) or 0)
    if info is None or "|" not in key or tick <= 0:
        return None
    lot = c.whole(getattr(info, "lotsize", None)) or 1
    expiry = parse_expiry(getattr(info, "expiry", None))
    if exchange in c.DERIVATIVES and expiry is None:
        return None
    return {
        "key": key,
        "lot": lot,
        "tick": tick,
        "session": session_of(exchange, symbol, expiry, now_ms),
    }


# ---- the owner's own closing orders ------------------------------------------------------------
def is_the_exit(
    kind: str, side: str, trigger: float, limit: float, waiting: bool, price: float | None
) -> bool:
    """Whether a working order on the closing side is already closing the position at ``price``: a
    market order, a stop that triggered (``waiting`` False) or whose trigger the price has
    reached, a limit the price has reached. Pure."""
    kind = kind.upper()
    if kind == "MARKET":
        return True
    if kind in STOP_KINDS:
        if not waiting:
            return True
        if price is None or trigger <= 0:
            return False
        return price <= trigger if side == "SELL" else price >= trigger
    if price is None or limit <= 0:
        return False
    return price >= limit if side == "SELL" else price <= limit


def _waits_for_trigger(status: Any) -> bool:
    return str(status or "").strip().upper().replace("_", " ") == "TRIGGER PENDING"


def named(orders: list[tuple]) -> str:
    """The same orders named and no more: "Your SELL stop for 65 (trigger ₹88.00)"."""
    return left_words(orders).rsplit(" ", 3)[0] if orders else ""


def _as_words(orders: list[Any]) -> list[tuple]:
    """Working orders (``exit_guard.WorkingOrder``) as ``left_words`` takes them."""
    return [
        (o.kind, o.side, o.quantity, o.trigger if o.kind in STOP_KINDS else o.price) for o in orders
    ]


def _filled_by(orders: list[dict], ids: list[str]) -> int | None:
    """What the exit's own orders ``ids`` filled, by Upstox's order rows; None when there are
    none or a row or its filled quantity is missing (unknown is never 0)."""
    by_id = {str(row.get("order_id") or "").strip(): row for row in orders}
    total = 0
    for each in ids:
        filled = by_id.get(each, {}).get("filled_quantity")
        if isinstance(filled, bool) or not isinstance(filled, int | float):
            return None
        total += int(filled)
    return total if ids else None


def _gtt_words(gtts: list[own_gtts.Gtt]) -> list[tuple]:
    """GTTs as ``left_words`` takes them."""
    return [(GTT, each.side, each.quantity, each.triggers) for each in gtts]


def left_words(orders: list[tuple]) -> str:
    """The owner's working closing orders in words: "Your SELL stop for 65 (trigger ₹88.00) is
    still working." Empty when there is none. A GTT's place is the prices it waits for."""
    said = []
    for kind, side, quantity, at in orders:
        stop = kind in STOP_KINDS
        name = GTT if kind == GTT else "stop" if stop else "order"
        where = f"{'trigger' if stop else 'at'} {words.money(at)}" if kind != GTT else (
            f"trigger{'s' if len(at) > 1 else ''} {' and '.join(map(words.money, at))}"
        )  # fmt: skip
        said.append(f"your {side} {name} for {words.quantity(quantity)} ({where})")
    if not said:
        return ""
    text = " and ".join(said)
    return f"{text[0].upper()}{text[1:]} {'is' if len(said) == 1 else 'are'} still working."


# ---- Upstox's books ----------------------------------------------------------------------------
def _average(rows: list[dict], letter: str, orders: list[dict], held: int) -> float | None:
    """The average price of what is held in one product: the positions row's, as the app shows it,
    or, for a position the rows do not list yet, that of the day's fills on its side."""
    from broker.upstox.mapping.order_data import transform_positions_data

    for row in rows:
        if str(row.get("product") or "").upper() == letter:
            found = transform_positions_data([row])[0].get("average_price")
            if found and found > 0:
                return round(float(found), 4)
    side = "BUY" if held > 0 else "SELL"
    value = quantity = 0.0
    for order in orders:
        if (
            str(order.get("product") or "").upper() != letter
            or str(order.get("transaction_type") or "").upper() != side
        ):
            continue
        filled, at = order.get("filled_quantity") or 0, order.get("average_price") or 0
        value, quantity = value + float(filled) * float(at), quantity + float(filled)
    return round(value / quantity, 4) if quantity > 0 and value > 0 else None


def _live_facts(upstox: Any, positions: list[dict], orders: list[dict], ask: dict) -> dict | None:
    """What Upstox's books, read whole just now, say of one position; None when they cannot."""
    exchange, symbol, product = ask["exchange"], ask["symbol"], ask["product"]
    br_symbol = upstox.get_br_symbol(symbol, exchange)
    rows = [
        row for row in positions
        if row.get("tradingsymbol") == br_symbol and row.get("exchange") == exchange
    ]  # fmt: skip
    if not rows and not upstox.get_token(symbol, exchange):
        return None  # a contract the books cannot be matched to is not "nothing held"
    by_product = upstox._held_products(rows, symbol, exchange, orders)
    if by_product is None:
        return None
    letter = upstox.map_product_type(product)
    held = by_product.get(letter, 0)
    token = str((rows[0].get("instrument_token") if rows else None)
                or upstox.get_token(symbol, exchange) or "")  # fmt: skip
    own_orders = [o for o in orders if str(o.get("instrument_token") or "") == token]
    side = ask.get("side") or (c.LONG if held >= 0 else c.SHORT)
    closing = c.closing_side(side)
    working = upstox._working_exits(orders)[0].get((token, letter, closing), [])
    statuses = upstox._order_statuses(orders)
    market = [order for order in working if order.kind == "MARKET"]
    position = exit_guard.position_of(exchange, symbol, product)
    busy = exit_guard.why_busy(c.LIVE, exchange, symbol, product) or exit_guard.hold_verdict(
        c.LIVE, exchange, symbol, product, statuses
    )
    if not busy and market:
        busy = exit_guard.market_exit_working(position, market)
    last = next((row.get("last_price") for row in rows if row.get("last_price")), None)
    return {
        "held": held,
        "average": _average(rows, letter, own_orders, held) if held else None,
        "price": float(last) if last else None,
        "busy": busy,
        "elsewhere": _elsewhere(upstox, exchange, by_product, letter, side),
        "working": left_words(_as_words([o for o in working if o.kind != "MARKET"])),
        "exit_filled": _filled_by(orders, ask.get("exit_orders") or []),
    }  # fmt: skip


def _elsewhere(
    upstox: Any, exchange: str, by_product: dict[str, int], letter: str, side: str
) -> dict[str, int]:
    """The same side held in the instrument's other products (a conversion), by the app's names."""
    return {
        upstox.reverse_map_product_type(exchange, each) or each: quantity
        for each, quantity in by_product.items()
        if each != letter and quantity and (quantity > 0) == (side == c.LONG)
    }


def _look_live(asked: list[dict], now_ms: int) -> dict[str, Any]:
    owner = Owner()
    fresh = owner.fresh()
    if not owner.token:
        return _answer(c.LOGIN, logged_in=False)
    from broker.upstox.api import order_api as upstox

    try:
        book = upstox._get_cached_positions(owner.token)
        positions = [row for row in (book.get("data") or []) if isinstance(row, dict)]
    except Exception:  # a refused or failed read says nothing about a position
        logger.exception("The server watch could not read Upstox's positions")
        return _answer(c.UNSIZED if fresh else c.LOGIN, logged_in=fresh)
    orders = upstox._read_order_rows(owner.token, exit_guard.EXIT_ORDERS_READ_S)
    if orders is None:
        return _answer(c.UNSIZED if fresh else c.LOGIN, logged_in=fresh)
    out = []
    for ask in asked:
        facts = _live_facts(upstox, positions, orders, ask)
        contract = instrument(ask["exchange"], ask["symbol"], now_ms)
        out.append({**facts, **contract} if facts is not None and contract is not None else None)
    return _answer("ok", logged_in=True, positions=out)


# ---- the sandbox's books -----------------------------------------------------------------------
def _sandbox_user(owner: Owner) -> str | None:
    from services.sandbox_service import get_user_id_from_apikey

    return get_user_id_from_apikey(owner.api_key) if owner.api_key else None


def _sandbox_rows(user_id: str, exchange: str, symbol: str) -> list[Any]:
    """The sandbox's own rows of one instrument, as they stand: no quote is fetched for them."""
    from database.sandbox_db import SandboxPositions

    return SandboxPositions.query.filter_by(user_id=user_id, symbol=symbol, exchange=exchange).all()


def _sandbox_orders(user_id: str, exchange: str, symbol: str, product: str, side: str) -> list:
    from database.sandbox_db import SandboxOrders

    return SandboxOrders.query.filter(
        SandboxOrders.user_id == user_id,
        SandboxOrders.symbol == symbol,
        SandboxOrders.exchange == exchange,
        SandboxOrders.product == product,
        SandboxOrders.action == side,
        SandboxOrders.order_status.in_(SANDBOX_OPEN),
    ).all()


def _sandbox_filled(user_id: str, ids: list[str]) -> int | None:
    """What the sandbox orders ``ids`` filled; None when there are none or one is not found."""
    from database.sandbox_db import SandboxOrders

    if not ids:
        return None
    rows = SandboxOrders.query.filter(
        SandboxOrders.user_id == user_id, SandboxOrders.orderid.in_(ids)
    ).all()
    if len(rows) != len(set(ids)):
        return None
    return sum(int(row.filled_quantity or 0) for row in rows)


def _own_exit_in_sandbox(
    user_id: str, ask: dict, side: str, price: float | None, held: int | None = None
) -> str:
    """The sandbox orders that are already the exit at ``price``, in words; "" when there is
    none (L7). With ``held`` (a count): only those the server would not cancel first
    (``_his_in_sandbox``), which is asked before anything of the owner's is cancelled (L21)."""
    spared = set()
    if held is not None:
        resting = _sandbox_orders(user_id, ask["exchange"], ask["symbol"], ask["product"], side)
        spared = {order.orderid for order in _his_in_sandbox(resting, held)}
    own = [
        order
        for order in _sandbox_orders(user_id, ask["exchange"], ask["symbol"], ask["product"], side)
        if order.orderid not in spared
        and is_the_exit(order.price_type, side, float(order.trigger_price or 0),
                        float(order.price or 0), _waits_for_trigger(order.order_status), price)
    ]  # fmt: skip
    return left_words([
        (o.price_type, side, int(o.pending_quantity or o.quantity),
         float((o.trigger_price if o.price_type in STOP_KINDS else o.price) or 0))
        for o in own
    ])  # fmt: skip


def _look_sandbox(asked: list[dict], now_ms: int) -> dict[str, Any]:
    owner = Owner()
    user_id = _sandbox_user(owner)
    if not user_id:
        return _answer(c.UNSIZED, logged_in=owner.fresh())
    out = []
    for ask in asked:
        exchange, symbol, product = ask["exchange"], ask["symbol"], ask["product"]
        contract = instrument(exchange, symbol, now_ms)
        rows = _sandbox_rows(user_id, exchange, symbol)
        row = next((each for each in rows if each.product == product), None)
        held = int(row.quantity) if row is not None else 0
        side = ask.get("side") or (c.LONG if held >= 0 else c.SHORT)
        orders = _sandbox_orders(user_id, exchange, symbol, product, c.closing_side(side))
        gtts = own_gtts.sandbox(user_id, exchange, symbol, product, c.closing_side(side))
        facts = {
            "held": held,
            "average": float(row.average_price) if row is not None and held else None,
            "price": float(row.ltp) if row is not None and row.ltp else None,
            "busy": exit_guard.why_busy(c.SANDBOX, exchange, symbol, product),
            "elsewhere": {
                each.product: int(each.quantity) for each in rows
                if each.product != product and each.quantity
                and (each.quantity > 0) == (side == c.LONG)
            },
            "working": left_words([
                (o.price_type, o.action, int(o.pending_quantity or o.quantity),
                 float((o.trigger_price if o.price_type in STOP_KINDS else o.price) or 0))
                for o in orders if o.price_type != "MARKET"
            ] + _gtt_words(list(gtts.waiting))),
            "exit_filled": _sandbox_filled(user_id, ask.get("exit_orders") or []),
        }  # fmt: skip
        out.append({**facts, **contract} if contract is not None else None)
    return _answer("ok", logged_in=owner.fresh(), positions=out)


def look(book: str, asked: list[dict], now_ms: int | None = None) -> dict[str, Any]:
    """What the books say of each position asked about, in order: held (signed, corrected by the
    day's fills), its average and last price, whether an exit is on its way, the contract's key,
    lot, price step and hours. A position that cannot be worked out is None, never "nothing
    held". One read of the positions and one of the orders, however many are asked about."""
    if not flag.covers(flag.stage(), book):
        return _answer(c.OFF)
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    return _look_live(asked, now_ms) if book == c.LIVE else _look_sandbox(asked, now_ms)


# ---- the exit ----------------------------------------------------------------------------------
def one_order(exchange: str, symbol: str, quantity: int, lot: int) -> int:
    """``quantity``, or the largest whole-lot part of it one order may carry (L14): the exchange's
    freeze quantity, as the scalping terminal's exits are cut (blueprints/scalping.py)."""
    if exchange not in c.DERIVATIVES or lot <= 0:
        return quantity
    try:
        from database.qty_freeze_db import get_freeze_qty_for_option

        freeze = int(get_freeze_qty_for_option(symbol, exchange) or 0)
    except Exception:
        logger.exception("The freeze quantity could not be read for an exit")
        return quantity
    most = freeze // lot * lot
    return min(quantity, most) if most > 0 else quantity


class _Seen:
    """Upstox's books for one close, read whole just now."""

    def __init__(self, upstox: Any, token: str, exchange: Any, symbol: Any, product: Any,
                 side: Any):  # fmt: skip
        Book = surface_exits.Book
        self.failed: Any = None  # the Book to answer with when they could not be read whole
        try:
            rows = upstox._position_rows(symbol, exchange, token)
        except Exception:
            logger.exception("Upstox's positions could not be read to size a server watch exit")
            self.failed = Book(positions_read=False, orders_read=False)
            return
        orders = upstox._read_order_rows(token, exit_guard.EXIT_ORDERS_READ_S)
        if orders is None:
            self.failed = Book(orders_read=False)
            return
        self.statuses = upstox._order_statuses(orders)
        by_product = None
        if rows or upstox.get_token(symbol, exchange):
            by_product = upstox._held_products(rows, symbol, exchange, orders)
        if by_product is None:  # a contract the books cannot be matched to is not "flat"
            self.failed = Book(statuses=self.statuses)
            return
        self.by_product = by_product
        self.letter = upstox.map_product_type(product)
        self.held = by_product.get(self.letter, 0)
        contract = str((rows[0].get("instrument_token") if rows else None)
                       or upstox.get_token(symbol, exchange) or "")  # fmt: skip
        self.rows = [row for row in orders if str(row.get("instrument_token") or "") == contract]
        self.ids = {str(row.get("order_id") or "").strip() for row in self.rows}
        self.waiting = {
            str(row.get("order_id") or "").strip() for row in orders
            if _waits_for_trigger(row.get("status"))
        }  # fmt: skip
        closing = upstox._working_exits(orders)[0].get((contract, self.letter, side), [])
        self.market = [order for order in closing if order.kind == "MARKET"]
        self.resting = [order for order in closing if order.kind != "MARKET"]


def _cancel_live(owner: Any, order_id: str) -> bool:
    """The app's own cancel for one order, with the pipe decided (``force_live``: the app's
    Analyze switch is not read). True when Upstox answered that it took it."""
    from services.cancel_order_service import cancel_order_with_auth

    original = {"orderid": order_id, "apikey": owner.api_key, "strategy": STRATEGY}
    try:
        ok, _response, _status = cancel_order_with_auth(
            order_id, owner.token, str(owner.broker), original, force_live=True
        )
    except Exception:  # it broke on its way: it may have gone, and the books say
        logger.exception("The owner's own order could not be cancelled before a server watch exit")
        return False
    return bool(ok)


def _cancel_gtt_live(owner: Any, number: str) -> bool:
    """The app's own cancel for one GTT, as ``_cancel_live``."""
    from services.cancel_gtt_order_service import cancel_gtt_order_with_auth

    original = {"trigger_id": number, "apikey": owner.api_key, "strategy": STRATEGY}
    try:
        ok, _response, _status = cancel_gtt_order_with_auth(
            number, owner.token, str(owner.broker), original, force_live=True
        )
    except Exception:  # it broke on its way: it may have gone, and the GTT book says
        logger.exception("The owner's own GTT could not be cancelled before a server watch exit")
        return False
    return bool(ok)


class _GttsCancelled:
    """The owner's own GTTs asked to be cancelled for one exit, and what became of them by the GTT
    book read after it: ``taken`` (gone), ``still`` (they wait on, or nobody can say otherwise) and
    ``asked`` (every cancel of one that waits on was taken). One that placed its order meanwhile is
    in neither: it was not cancelled, and until its order is in the books it is on its way
    (``seen.gone``), though Upstox's book may already call it over (``seen.done``)."""

    def __init__(self, book: str, mine: list[own_gtts.Gtt], cancel: Any, read: Any) -> None:
        answered = {gtt.id: own_orders.may_cancel(book, gtt.id) and cancel(gtt.id) for gtt in mine}
        seen = read()
        over = tuple(each for each in seen.done if each[0] in answered)
        self.seen = replace(seen, gone=seen.gone + over)
        waits = {gtt.id for gtt in self.seen.waiting}
        went = {number for number, _order, _quantity in self.seen.gone}
        unread = self.seen.unread
        self.still = [g for g in mine if (not answered[g.id] if unread else g.id in waits)]
        self.taken = [g for g in mine if g not in self.still and g.id not in went]
        self.asked = all(answered[gtt.id] for gtt in self.still)


def _book_and_own(owner: Any, ask: dict, price: float | None, seen: dict) -> Any:
    """``exit_once``'s reader: Upstox's books for one close, as ``surface_exits.upstox_book`` reads
    them (a test holds the two together), after the owner's own GTTs and resting closing orders
    were cancelled and the books read once more (the module's text). ``seen`` is told what was
    cancelled, what still rests (then nothing may be sent) and what is held."""
    from broker.upstox.api import order_api as upstox

    Book = surface_exits.Book
    token = owner.token

    def read(exchange: Any, symbol: Any, product: Any, side: Any) -> Any:
        def gtt_book() -> own_gtts.Seen:
            contract = str(upstox.get_token(symbol, exchange) or "")
            letter = upstox.map_product_type(product)
            return own_gtts.live(token, contract, str(product), letter, str(side))

        gtts = gtt_book()  # before the books, which then hold the order of one that goes meanwhile
        now = _Seen(upstox, token, exchange, symbol, product, side)
        if now.failed is not None:
            return now.failed
        left = surface_exits.closable(side, now.held)
        position = exit_guard.position_of(exchange, symbol, product)

        def earlier_exit() -> str:
            """Why an earlier exit of the position still holds it, by the books just read. A
            hold is noted only under the position's claim, which this exit holds."""
            return exit_guard.EXITS.hold_verdict(c.LIVE, position, now.statuses) or ""

        earlier = earlier_exit()
        going = own_gtts.fired_just_now(gtts, now.ids)
        his: set[str] = set()
        mine: list[own_gtts.Gtt] = []
        if left and not now.market and not going and not earlier:
            if now.resting:
                resting = {order.order_id for order in now.resting}
                his = own_orders.live_his(
                    upstox, token, str(exchange),
                    [row for row in now.rows if str(row.get("order_id") or "").strip() in resting],
                    str(product), str(side), left,
                )  # fmt: skip
            mine = own_gtts.his(gtts, left)
        if (his or mine) and _is_closed_by(now, his, price, left):
            his, mine = set(), []  # L21: that order is the exit; his own stay, and are named
        if his or mine:
            # L21, asked again after the read of who placed each of them, which can take seconds.
            earlier = earlier_exit()
            if earlier:
                his, mine = set(), []
        waits: list[own_gtts.Gtt] = []  # his GTTs that could not be cancelled
        if his or mine:
            asked = _GttsCancelled(
                c.LIVE, mine, lambda number: _cancel_gtt_live(owner, number), gtt_book
            ) if mine else None  # fmt: skip
            went = 0
            if asked is not None:
                gtts, waits = asked.seen, asked.still
                went = own_gtts.fired_just_now(gtts, now.ids)
                if waits or went:
                    his = set()  # L19, L21: the exit does not go now, so his resting stop stays
            before = [order for order in now.resting if order.order_id in his]
            answered = {
                order.order_id: own_orders.may_cancel(c.LIVE, order.order_id)
                and _cancel_live(owner, order.order_id)
                for order in before
            }
            # Whatever each cancel answered, the books say what is so: one that filled while it
            # was being cancelled has closed the position, or a part of it.
            upstox._POSITION_BOOK.invalidate(token)
            now = _Seen(upstox, token, exchange, symbol, product, side)
            taken = [order for order in before if answered[order.order_id]]
            ended = _gtt_words(asked.taken) if asked is not None else []
            if now.failed is not None:
                seen["cancelled"] = named(ended + _as_words(taken))
                return now.failed
            going = went or own_gtts.fired_just_now(gtts, now.ids)
            still = [order for order in now.resting if order.order_id in his]
            rests = {order.order_id for order in still}
            after = surface_exits.closable(side, now.held)
            # Gone after a cancel Upstox took: cancelled. Gone after one with no answer or a
            # refusal: cancelled if all is still held, else it filled (and is not named).
            seen["cancelled"] = named(ended + _as_words([
                order for order in (before if after == left else taken)
                if order.order_id not in rests
            ]))  # fmt: skip
            left = after
            if (still or waits) and left:
                seen["rests"] = named(_gtt_words(waits) + _as_words(still))
                seen["asked"] = all(answered.get(order.order_id) for order in still) and (
                    asked is None or asked.asked
                )
        seen["held"] = now.held
        seen["elsewhere"] = _elsewhere(upstox, exchange, now.by_product, now.letter, ask["side"])
        theirs = [
            order for order in now.resting
            if order.order_id not in his
            and is_the_exit(order.kind, order.side, order.trigger, order.price,
                            order.order_id in now.waiting, price)
        ]  # fmt: skip
        others = _as_words([o for o in now.resting if o not in theirs and o.order_id not in his])
        seen["resting"] = left_words(others)
        # What stays behind the exit, for the message that it went: a GTT that is not his to cancel
        # too (L20). It is no order at the exchange, so it is never why Upstox refused one.
        seen["stays"] = left_words(others + _gtt_words(list(gtts.waiting)))
        seen["gtts_unread"] = gtts.unread
        working, held = list(now.market), now.held
        # A GTT's order is on its way and no book shows it yet: nothing goes beside it.
        if going and left:
            working.append(exit_guard.WorkingOrder(str(side), going, GTT))
        if seen.get("rests"):
            working += [order for order in now.resting if order.order_id in his]
            working += [exit_guard.WorkingOrder(g.side, g.quantity, GTT) for g in waits]
        elif theirs and not now.market:
            # L7: an order nobody here may cancel is already closing the position. Nothing goes
            # beside it for what it covers; what it does not cover is still the server's to close.
            covered = sum(order.quantity for order in theirs)
            if covered >= left or any(order.quantity <= 0 for order in theirs):
                seen["own"] = True
                working += theirs
            else:
                held = (left - covered) * (1 if now.held > 0 else -1)
        return Book(
            statuses=now.statuses,
            held=held,
            elsewhere={
                upstox.reverse_map_product_type(str(exchange or ""), each) or each: quantity
                for each, quantity in now.by_product.items() if each != now.letter and quantity
            },
            working=tuple(working),
            earlier=earlier,
        )  # fmt: skip

    return read


def _is_closed_by(now: _Seen, his: set[str], price: float | None, left: int) -> bool:
    """Whether resting orders that are not the owner's to cancel are already the exit for all
    that is held (L7): the server then sends nothing, so it cancels nothing of his either."""
    theirs = [
        order for order in now.resting
        if order.order_id not in his
        and is_the_exit(order.kind, order.side, order.trigger, order.price,
                        order.order_id in now.waiting, price)
    ]  # fmt: skip
    return bool(theirs) and (
        sum(order.quantity for order in theirs) >= left
        or any(order.quantity <= 0 for order in theirs)
    )


#: What ``exit_once`` sent nothing for, as the watcher hears it.
_HELD_OUTCOMES = {
    surface_exits.BUSY: c.BUSY,
    surface_exits.EARLIER: c.BUSY,
    surface_exits.WORKING: c.BUSY,
    surface_exits.UNCONFIRMED: c.UNSIZED,
    surface_exits.NO_POSITION: c.FLAT,
    surface_exits.OTHER_WAY: c.REVERSED,
    surface_exits.ELSEWHERE: c.ELSEWHERE,
}


def _exit_live(ask: dict, quantity: int, price: float | None) -> dict[str, Any]:
    owner = Owner()
    token, broker = owner.token, str(owner.broker)
    if not token:
        return _answer(c.LOGIN, logged_in=False)
    from services.place_order_service import place_order_with_auth
    from services.strategy_module.order_dispatch import build_order

    exchange, symbol, product = ask["exchange"], ask["symbol"], ask["product"]
    side = c.closing_side(ask["side"])
    order = build_order(symbol=symbol, exchange=exchange, action=side, quantity=quantity,
                        product=product, strategy_name=STRATEGY)  # fmt: skip
    original = {**order, "apikey": owner.api_key}
    sent = {"quantity": quantity}

    def resize(held: int) -> None:
        sent["quantity"] = int(held)
        order["quantity"] = original["quantity"] = str(int(held))

    def send() -> surface_exits.Answer:
        # force_live: the record's own book decides the pipe. Without it the app's Analyze switch
        # would send a Live position's exit to the sandbox, which answers that it was placed.
        return place_order_with_auth(dict(order), token, broker, original, force_live=True)

    seen: dict[str, Any] = {}
    try:
        answer = surface_exits.exit_once(
            c.LIVE, exchange, symbol, product, send, side=side, quantity=quantity,
            read_book=_book_and_own(owner, ask, price, seen), resize=resize,
            tries_again=True, surface=STRATEGY,
        )  # fmt: skip
    except Exception:
        logger.exception("A server watch exit broke; it may have gone")
        return _answer(c.UNCONFIRMED, cancelled=seen.get("cancelled") or "")
    ok, response, status = answer
    said = str(response.get("message") or "") if isinstance(response, dict) else ""
    # Whatever became of the exit, the owner's order that was cancelled for it is gone: said.
    cancelled = {"cancelled": seen.get("cancelled") or ""}
    if ok:
        ids = surface_exits.order_ids(answer)
        logger.info(f"Server watch: exit sent for {symbol} ({side} {sent['quantity']})")
        return _answer(c.SENT, quantity=sent["quantity"], held=abs(seen.get("held") or 0),
                       orders=len(ids), order_ids=c.order_ids(list(ids)),
                       resting=seen.get("stays") or "",
                       gtts_unread=bool(seen.get("gtts_unread")),
                       logged_in=True, **cancelled)  # fmt: skip
    if surface_exits.held(response, status):
        why = str(response.get("why") or "")
        outcome = _HELD_OUTCOMES.get(why, c.BUSY)
        if why == surface_exits.WORKING and seen.get("rests"):
            return _answer(c.OWN_RESTS, message=seen["rests"], asked=bool(seen.get("asked")),
                           held=seen.get("held"), **cancelled)  # fmt: skip
        if why == surface_exits.WORKING and seen.get("own"):
            outcome = c.OWN_ORDER
        if outcome == c.UNSIZED and not owner.fresh():
            return _answer(c.LOGIN, logged_in=False, **cancelled)
        facts = {
            "held": seen.get("held"),
            "product": " and ".join(sorted(seen.get("elsewhere") or ())) or None,
        }
        return _answer(outcome, message=said, **facts, **cancelled)
    if surface_exits.refused(answer):
        if status in (401, 403) and not owner.fresh():
            return _answer(c.LOGIN, logged_in=False, **cancelled)
        # The owner's own order resting beside it is a common cause: the answer names it.
        return _answer(c.REFUSED, message=said, resting=seen.get("resting") or "", **cancelled)
    return _answer(c.UNCONFIRMED, **cancelled)


def _sandbox_words(orders: list[Any], side: str) -> list[tuple[str, str, int, float]]:
    return [
        (o.price_type, side, int(o.pending_quantity or o.quantity),
         float((o.trigger_price if o.price_type in STOP_KINDS else o.price) or 0))
        for o in orders
    ]  # fmt: skip


def _his_in_sandbox(orders: list[Any], held: int) -> list[Any]:
    """Of the sandbox's open closing orders, those the server cancels before its exit, as in Live
    (``own_orders``): resting, placed on one of the app's screens, no leg of a GTT, for no more
    than is held."""
    from sudarshan.books import leftover_books
    from sudarshan.books import leftover_rule as rule

    return [
        order for order in orders
        if order.price_type != "MARKET"
        and leftover_books.screen(order.strategy) == rule.APP and order.gtt_leg_id is None
        and 0 < int(order.pending_quantity or order.quantity) <= held
    ]  # fmt: skip


def _cancel_gtts_in_sandbox(
    owner: Owner, seen: own_gtts.Seen, held: int, read: Any
) -> _GttsCancelled | None:
    """Cancel the owner's own GTTs in the sandbox before its exit, as in Live; None when he has
    none there."""
    from database.sandbox_db import db_session
    from services.sandbox_service import sandbox_cancel_gtt_order

    mine = own_gtts.his(seen, held)
    if not mine:
        return None

    def cancel(number: str) -> bool:
        try:
            return bool(sandbox_cancel_gtt_order(number, owner.api_key)[0])
        except Exception:
            logger.exception("A sandbox GTT could not be cancelled before a server watch exit")
            return False

    def again() -> own_gtts.Seen:
        db_session.expire_all()  # the rows as the tables hold them now, not as the first read saw
        return read()

    return _GttsCancelled(c.SANDBOX, mine, cancel, again)


def _cancel_his_in_sandbox(
    owner: Owner, user_id: str, ask: dict, side: str, held: int
) -> tuple[list[tuple], list[tuple], bool]:
    """Cancel the owner's own resting closing orders in the sandbox before its exit, as in Live
    (``own_orders``): placed on one of the app's screens, no leg of a GTT, for no more than is
    held. Returns what is gone and what still rests, as ``left_words`` takes them, and whether
    every cancel of one that still rests was taken. The sandbox's own cancel is called with the
    pipe decided: the app's mode is not read (M2)."""
    from database.sandbox_db import db_session
    from services.sandbox_service import sandbox_cancel_order

    def resting() -> list[Any]:
        return [
            order
            for order in _sandbox_orders(user_id, ask["exchange"], ask["symbol"], ask["product"],
                                         side)
            if order.price_type != "MARKET"
        ]  # fmt: skip

    his = _his_in_sandbox(resting(), held)
    if not his:
        return [], [], True
    before = {order.orderid: _sandbox_words([order], side) for order in his}
    answered = {}
    for order_id in before:
        taken = False
        if own_orders.may_cancel(c.SANDBOX, order_id):
            try:
                taken = bool(sandbox_cancel_order(
                    {"orderid": order_id}, owner.api_key,
                    {"orderid": order_id, "apikey": owner.api_key, "strategy": STRATEGY},
                )[0])  # fmt: skip
            except Exception:
                logger.exception(
                    "A sandbox order could not be cancelled before a server watch exit"
                )
        answered[order_id] = taken
    db_session.expire_all()  # the rows as the tables hold them now, not as the first read saw
    still = {order.orderid for order in resting()} & set(before)
    gone = [words_ for order_id, each in before.items()
            if order_id not in still and answered[order_id] for words_ in each]  # fmt: skip
    rests = [words_ for order_id in still for words_ in before[order_id]]
    return gone, rests, all(answered[order_id] for order_id in still)


def _nothing_to_close(rows: list[Any], ask: dict, side: str, held: int) -> dict[str, Any] | None:
    """The answer when the sandbox holds nothing that ``side`` closes here; None when it does."""
    if held:
        return None if surface_exits.closable(side, held) else _answer(c.REVERSED, held=held)
    same = {
        row.product for row in rows
        if row.product != ask["product"] and row.quantity
        and (row.quantity > 0) == (ask["side"] == c.LONG)
    }  # fmt: skip
    if same:
        return _answer(c.ELSEWHERE, product=" and ".join(sorted(same)), held=0)
    return _answer(c.FLAT, held=0)


def _exit_sandbox(ask: dict, price: float | None) -> dict[str, Any]:
    """The smart order to size 0: the whole position in that product (B1)."""
    owner = Owner()
    user_id = _sandbox_user(owner)
    if not user_id:
        return _answer(c.UNSIZED, message=words.REFUSALS["failed"])
    if not owner.token:  # the sandbox fills at Upstox's quote
        return _answer(c.LOGIN, logged_in=False)
    exchange, symbol, product = ask["exchange"], ask["symbol"], ask["product"]
    side = c.closing_side(ask["side"])
    with exit_guard.one_exit(c.SANDBOX, exchange, symbol, product) as busy:
        if busy:
            return _answer(c.BUSY, message=busy)
        rows = _sandbox_rows(user_id, exchange, symbol)
        held = next((int(row.quantity) for row in rows if row.product == product), 0)
        nothing = _nothing_to_close(rows, ask, side, held)
        if nothing is not None:
            return nothing
        # L21: an order that is not his to cancel and is already the exit means nothing is sent,
        # so it is asked before his own is cancelled. The sandbox keeps no hold of an earlier
        # exit (its book shows an exit the moment it is placed): the claim above is all of it.
        theirs = _own_exit_in_sandbox(user_id, ask, side, price, abs(held))
        if theirs:
            return _answer(c.OWN_ORDER, message=theirs, cancelled="")

        def gtt_rows() -> own_gtts.Seen:
            return own_gtts.sandbox(user_id, exchange, symbol, product, side)

        gtts = gtt_rows()
        # A GTT's order is being placed this moment: it is the exit. Not for long (own_gtts.py).
        if own_gtts.fired_just_now(gtts, ()):
            return _answer(c.BUSY, message=words.GTT_GOING, cancelled="")
        dropped = _cancel_gtts_in_sandbox(owner, gtts, abs(held), gtt_rows)
        if dropped is not None and (
            dropped.still or own_gtts.fired_just_now(dropped.seen, ())
        ):  # fmt: skip
            # L19, L21: the exit does not go now, so his resting stop stays.
            cancelled = {"cancelled": named(_gtt_words(dropped.taken))}
            if not dropped.still:
                return _answer(c.BUSY, message=words.GTT_GOING, **cancelled)
            return _answer(c.OWN_RESTS, message=named(_gtt_words(dropped.still)),
                           asked=dropped.asked, held=held, **cancelled)  # fmt: skip
        gone, rests, asked = _cancel_his_in_sandbox(owner, user_id, ask, side, abs(held))
        if dropped is not None:
            gone = _gtt_words(dropped.taken) + gone
        cancelled = {"cancelled": named(gone)}
        if gone or rests or dropped is not None:
            # The books once more: his order may have filled while it was being cancelled, or his
            # GTT have placed one.
            rows = _sandbox_rows(user_id, exchange, symbol)
            held = next((int(row.quantity) for row in rows if row.product == product), 0)
            nothing = _nothing_to_close(rows, ask, side, held)
            if nothing is not None:
                return {**nothing, **cancelled}
            if rests:
                return _answer(c.OWN_RESTS, message=named(rests), asked=asked, held=held,
                               **cancelled)  # fmt: skip
        own = _own_exit_in_sandbox(user_id, ask, side, price)
        if own:
            return _answer(c.OWN_ORDER, message=own, **cancelled)
        from services.place_smart_order_service import place_smart_order_with_auth

        order = {
            "apikey": owner.api_key,
            "strategy": STRATEGY, "exchange": exchange, "symbol": symbol, "action": side,
            "product": product, "pricetype": "MARKET", "quantity": "0", "price": "0",
            "trigger_price": "0", "disclosed_quantity": "0", "position_size": "0",
        }  # fmt: skip
        try:
            ok, response, status = place_smart_order_with_auth(
                dict(order), owner.token, str(owner.broker), order, analyze=True
            )
        except Exception:
            logger.exception("A server watch exit in the sandbox broke; it may have gone")
            return _answer(c.UNCONFIRMED, **cancelled)
    response = response if isinstance(response, dict) else {}
    if ok and response.get("orderid"):
        return _answer(c.SENT, quantity=abs(held), held=abs(held), orders=1,
                       order_ids=c.order_ids([str(response["orderid"])]),
                       gtts_unread=gtts.unread, **cancelled)  # fmt: skip
    if ok:  # the sandbox found the position already closed
        return _answer(c.FLAT, held=0, **cancelled)
    if isinstance(status, int) and 400 <= status < 500:
        if not owner.fresh():
            return _answer(c.LOGIN, logged_in=False, **cancelled)
        return _answer(c.REFUSED, message=str(response.get("message") or ""), **cancelled)
    return _answer(c.UNCONFIRMED, **cancelled)


def exit_position(ask: dict, quantity: int, lot: int, price: float | None) -> dict[str, Any]:
    """Close one watched position now: at most ``quantity`` of it, at most what is held, on the
    side that closes what the watch was set for, one exit at a time.

    ``ask`` is the position (``book``, ``exchange``, ``symbol``, ``product``, ``side``); ``price``
    the price that reached the level, for the owner's own orders beside it.
    """
    book = ask["book"]
    if not flag.covers(flag.stage(), book):
        return _answer(c.OFF)
    if quantity <= 0:
        return _answer(c.UNSIZED, message=words.REFUSALS["failed"])
    if book == c.SANDBOX:
        return _exit_sandbox(ask, price)
    part = one_order(ask["exchange"], ask["symbol"], quantity, lot)
    return _exit_live(ask, part, price)
