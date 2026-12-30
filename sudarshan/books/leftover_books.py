"""One contract's books, read fresh, in the shape the leftover rule is asked them (M5.20, N10.4).

``live`` reads Upstox: the positions, then the order book, then the trade book, each cut off
after ``READ_LIMIT_S`` and never retried or taken from a cache. What is held is worked out from
the first two by ``sudarshan.books.fills`` (the rows can show a fill a minute late); the trade
book gives the moment of every fill, part fills included. ``sandbox`` reads the sandbox's own
tables. Either raises ``Unreadable`` when a book did not answer or a row of the contract cannot
be read whole: then nothing is cancelled.

Who placed an order (``sources``) decides whether it may be touched at all:

- an order OpenAlgo placed is in its own record (``order_logs``, ``analyzer_logs``) with the name
  its sender gave it. The app's own order ticket names the screen it was opened on
  (``OWN_SCREENS``), its Exit is ``APP_EXIT``; the server's watch on a position is ``WATCH``; any
  other name is a strategy, an alert or a script. These names are kept for the app: an order sent to the API under one of
  them without the owner's own session is recorded under another (``own_names.py``), so an alert
  named "Options" is an alert's. The strategy module keeps a record of its own, which is asked
  first, so a strategy named like a screen is still a strategy's;
- one with no such record and no mark of an API at Upstox (its ``tag``) was placed in Upstox's own
  app, unless Upstox's GTT book names it: then a GTT placed it, and Upstox ends its other leg
  itself. When the GTT book cannot say, it counts as a GTT's;
- anything else is unknown.

Nothing is sent, changed or written here.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sudarshan.books import fills as filled_book
from sudarshan.books import leftover_rule as rule
from sudarshan.books.exit_guard import IST
from utils.logging import get_logger

logger = get_logger(__name__)

#: Each book is read once and cut off after this long.
READ_LIMIT_S = 4.0
#: The names the app's own order ticket writes, one per screen it opens on (the ``strategy`` of
#: ``PlaceOrderDialog``), and the quick-order screen's (M5.22), which sends without that ticket; a
#: test holds this list to the screens' own code.
OWN_SCREENS = frozenset(
    {
        "Positions",
        "Orders",
        "Holdings",
        "Options",
        "OptionChain",
        "Payoff",
        "Build-up",
        "Watchlist",
        "Screener",
        "Quick order",
        "chart-trading",
    }
)
#: The name the app's own Exit of one position is recorded under (``blueprints/orders.py``, both
#: modes). It is no screen's, and the owner's all the same: he pressed it (E69).
APP_EXIT = "UI Exit Position"
#: The name of the server's own exit of a position it watches (``sudarshan/bracket/sender.py``).
WATCH = "Server watch"
#: An Upstox order resting at the exchange: open, waiting for its trigger, and the three that say
#: what became of the last change asked of it while it rests on (``MODIFIED``; a modify or a
#: cancel Upstox refused leaves it as it was), as ``broker/upstox/mapping/order_data.py`` reads
#: them. Its other open statuses are on their way.
_RESTING = frozenset({"OPEN", "TRIGGER PENDING", "MODIFIED", "NOT MODIFIED", "NOT CANCELLED"})
_KINDS = {"SL": rule.STOP, "SL-M": rule.STOP, "LIMIT": rule.LIMIT, "MARKET": rule.MARKET}
#: Upstox's plain orders, by their ``variety``; any other is a leg of something Upstox manages.
_PLAIN = frozenset({"", "SIMPLE", "AMO", "REGULAR", "NONE"})
_TIMES = ("%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S")


class Unreadable(Exception):
    """A book did not answer, or a row of the contract could not be read whole."""


@dataclass(frozen=True)
class Books:
    """What the books say of one contract. ``held`` is None when it cannot be worked out;
    ``rows`` are the broker's own rows by order id, for ``sources`` and for the words; ``listed``
    are the products the positions themselves list the contract in, a row at 0 included. A
    product with fills and no row is in ``held`` (the row may not be there yet) and not in
    ``listed``: nothing may be cancelled, exited or sized on the strength of a row that is
    missing (``leftover_rule.judge``)."""

    held: dict[str, int] | None
    orders: list[rule.Order]
    fills: list[rule.Fill]
    rows: dict[str, dict]
    listed: frozenset[str] = frozenset()


def moment(text: Any) -> float | None:
    """A book's wall-clock time in India as epoch seconds, or None when it is not one."""
    said = " ".join(str(text or "").replace("T", " ").split())[:20]
    for pattern in _TIMES:
        with contextlib.suppress(ValueError):
            return datetime.strptime(said, pattern).replace(tzinfo=IST).timestamp()
    return None


def _word(value: Any) -> str:
    return " ".join(str(value or "").replace("_", " ").split()).upper()


def _number(value: Any) -> float:
    try:
        found = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return found if found == found and found > 0 else 0.0


def _whole(value: Any) -> int:
    found = filled_book._whole(value)
    if found is None:
        raise Unreadable("a quantity")
    return found


# ---- Upstox ------------------------------------------------------------------------------------
def _upstox() -> Any:
    from broker.upstox.api import order_api

    return order_api


def _read(read, auth: str) -> list[dict]:
    """One of Upstox's books, read now and cut off at the limit."""
    upstox = _upstox()
    token = upstox._READ_LIMIT.set(READ_LIMIT_S)
    try:
        book = read(auth)
    except Exception as exc:  # refused by the pacer (gthread), or a failure: not an empty book
        raise Unreadable("a book") from exc
    finally:
        upstox._READ_LIMIT.reset(token)
    if not isinstance(book, dict) or book.get("status") != "success":
        raise Unreadable("a book")
    data = book.get("data")
    if data is not None and not isinstance(data, list):
        raise Unreadable("a book")
    return [row for row in data or [] if isinstance(row, dict)]


def live(auth: str, exchange: str, symbol: str, now: float | None = None) -> Books:
    """One contract's books at Upstox, read now: the positions first, then the orders, then the
    trades, so a fill that lands between two reads leaves them not adding up, never misread.

    ``now`` (epoch seconds) is asked only for a contract the positions do not list at all, by the
    rule every reader of a position shares (``fills.row_overdue``, M6.9): its fills say what is
    held only while they are fresh; past that, or with no clock, nobody can."""
    upstox = _upstox()
    token = str(upstox.get_token(symbol, exchange) or "").strip()
    if not token:
        raise Unreadable("the contract")
    positions = _read(upstox.get_positions, auth)
    orders = [row for row in _read(upstox.get_order_book, auth) if _token(row) == token]
    trades = [row for row in _read(upstox.get_trade_book, auth) if _token(row) == token]
    return Books(
        held=_app_products(
            upstox, exchange, filled_book.held_by_product(positions, orders, token, now)
        ),
        orders=[_live_order(upstox, exchange, row) for row in orders],
        fills=[_live_fill(upstox, exchange, row) for row in trades],
        rows={str(row.get("order_id") or ""): row for row in orders},
        listed=frozenset(
            _product(upstox, exchange, row.get("product"))
            for row in positions
            if _token(row) == token
        ),
    )


def _token(row: dict) -> str:
    return str(row.get("instrument_token") or "").strip()


def _app_products(upstox: Any, exchange: str, held: dict[str, int] | None) -> dict | None:
    if held is None:
        return None
    named = {_product(upstox, exchange, letter): quantity for letter, quantity in held.items()}
    return named if len(named) == len(held) else None


def _product(upstox: Any, exchange: str, letter: Any) -> str:
    product = upstox.reverse_map_product_type(exchange, str(letter or "").strip().upper())
    if not product:
        raise Unreadable("a product")
    return product


def _live_order(upstox: Any, exchange: str, row: dict) -> rule.Order:
    order_id = str(row.get("order_id") or "").strip()
    side = _word(row.get("transaction_type"))
    kind = _KINDS.get(str(row.get("order_type") or "").strip().upper())
    filled = filled_book._filled(row)
    if not order_id or side not in ("BUY", "SELL") or kind is None or filled is None:
        raise Unreadable("an order")
    if kind != rule.STOP and _number(row.get("trigger_price")):
        # A stop loss once it has triggered, whichever kind Upstox then lists it as (E67): only
        # a stop has a trigger price.
        kind = rule.STOP
    status = upstox.normalize_order_status(row.get("status"))
    state = {
        "complete": rule.COMPLETE,
        "cancelled": rule.CANCELLED,
        "rejected": rule.REJECTED,
    }.get(status, rule.WORKING if _word(row.get("status")) in _RESTING else rule.CHANGING)
    parent = str(row.get("parent_order_id") or "").strip()
    return rule.Order(
        id=order_id,
        side=side,
        kind=kind,
        product=_product(upstox, exchange, row.get("product")),
        quantity=_whole(row.get("quantity")),
        filled=filled,
        state=state,
        placed_at=moment(row.get("order_timestamp")),
        changed_at=moment(row.get("exchange_timestamp")),
        linked=parent not in ("", "0") or _word(row.get("variety")) not in _PLAIN,
    )


def _live_fill(upstox: Any, exchange: str, row: dict) -> rule.Fill:
    # The exchange's time is the trade's own; ``order_timestamp`` can be its order's.
    at = moment(row.get("exchange_timestamp"))
    if at is None:
        raise Unreadable("a trade")
    return rule.Fill(
        order_id=str(row.get("order_id") or "").strip(),
        side=_word(row.get("transaction_type")),
        product=_product(upstox, exchange, row.get("product")),
        quantity=_whole(row.get("quantity")),
        at=at,
    )


# ---- the sandbox -------------------------------------------------------------------------------
def sandbox(user_id: str, exchange: str, symbol: str) -> Books:
    """One contract's books in the sandbox: this session's orders and trades, as its own order
    book shows them, and the position rows. Read as plain columns, never as stored objects: a
    second read in one request is then what the tables hold, not what the first one saw."""
    from database.sandbox_db import SandboxOrders, SandboxPositions, SandboxTrades, db_session
    from sudarshan.books.sandbox_day import last_boundary

    since = last_boundary(datetime.now(IST)).replace(tzinfo=None)

    def of(table, *names):
        return db_session.query(*(getattr(table, name) for name in names)).filter(
            table.user_id == user_id, table.symbol == symbol, table.exchange == exchange
        )

    try:
        positions = of(SandboxPositions, "product", "quantity").all()
        orders = (
            of(SandboxOrders, "orderid", "action", "price_type", "product", "quantity",
               "filled_quantity", "order_status", "price", "trigger_price", "strategy",
               "gtt_leg_id", "order_timestamp", "update_timestamp")
            .filter(SandboxOrders.order_timestamp >= since)
            .order_by(SandboxOrders.id)
            .all()
        )  # fmt: skip
        trades = (
            of(SandboxTrades, "orderid", "action", "product", "quantity", "trade_timestamp")
            .filter(SandboxTrades.trade_timestamp >= since)
            .order_by(SandboxTrades.id)
            .all()
        )
    except Exception as exc:
        logger.exception("The sandbox's books could not be read for an order left working")
        raise Unreadable("a book") from exc
    held: dict[str, int] = {}
    for row in positions:
        held[row.product] = held.get(row.product, 0) + int(row.quantity or 0)
    return Books(
        held=held,
        orders=[_sandbox_order(row) for row in orders],
        fills=[
            rule.Fill(
                order_id=row.orderid,
                side=str(row.action or "").upper(),
                product=row.product,
                quantity=int(row.quantity),
                at=_at(row.trade_timestamp),
            )
            for row in trades
        ],
        rows={row.orderid: _sandbox_row(row) for row in orders},
        listed=frozenset(held),
    )


def _at(stamp: datetime | None) -> float | None:
    """The sandbox's own clock: India's wall time, kept without a zone."""
    if stamp is None:
        return None
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=IST)).timestamp()


def _sandbox_order(row: Any) -> rule.Order:
    kind = _KINDS.get(str(row.price_type or "").strip().upper())
    if kind is None:
        raise Unreadable("an order")
    status = _word(row.order_status)
    return rule.Order(
        id=row.orderid,
        side=str(row.action or "").upper(),
        kind=kind,
        product=row.product,
        quantity=int(row.quantity or 0),
        filled=int(row.filled_quantity or 0),
        state={
            "COMPLETE": rule.COMPLETE,
            "CANCELLED": rule.CANCELLED,
            "REJECTED": rule.REJECTED,
            "OPEN": rule.WORKING,
            "TRIGGER PENDING": rule.WORKING,
        }.get(status, rule.CHANGING),
        placed_at=_at(row.order_timestamp),
        changed_at=_at(row.update_timestamp),
        source=screen(row.strategy),
        linked=row.gtt_leg_id is not None,
    )


def _sandbox_row(row: Any) -> dict:
    return {
        "order_id": row.orderid,
        "price": float(row.price or 0),
        "trigger_price": float(row.trigger_price or 0),
        "status": row.order_status,
    }


# ---- who placed it -----------------------------------------------------------------------------
def screen(strategy: Any) -> str:
    """Who an order's recorded name says placed it."""
    name = str(strategy or "").strip()
    if name in OWN_SCREENS or name == APP_EXIT:
        return rule.APP
    return rule.WATCH if name == WATCH else rule.OTHER


def with_sources(books: Books, order_ids: Iterable[str], auth: str) -> Books:
    """``books`` with who placed each of ``order_ids`` (Live): see the module's text."""
    wanted = {each for each in order_ids if each}
    found = {
        order_id: _live_source(order_id, name, books.rows.get(order_id, {}))
        for order_id, name in _recorded(wanted).items()
    }
    outside = [each for each, source in found.items() if source == rule.UPSTOX_APP]
    legs = _gtt_legs(auth, books, outside) if outside else set()
    return replace(
        books,
        orders=[
            replace(order, source=found[order.id], linked=order.linked or order.id in legs)
            if order.id in found
            else order
            for order in books.orders
        ],
    )


#: No record names the order: it was not placed through OpenAlgo, as far as OpenAlgo knows.
_NO_RECORD = object()


def _live_source(order_id: str, name: Any, row: dict) -> str:
    if name is not _NO_RECORD:
        return rule.UNKNOWN if name is None else screen(name)
    if "tag" not in row:
        return rule.UNKNOWN
    return rule.UNKNOWN if str(row.get("tag") or "").strip() else rule.UPSTOX_APP


def _recorded(order_ids: set[str]) -> dict[str, Any]:
    """The name each order was placed under, by OpenAlgo's own records: the sender's name,
    ``_NO_RECORD``, or None when the records could not be read (then nobody can say)."""
    out: dict[str, Any] = dict.fromkeys(order_ids, _NO_RECORD)
    if not order_ids:
        return out
    from database import apilog_db, strategy_module_db

    since = datetime.now(IST).replace(tzinfo=None) - timedelta(days=1)
    try:
        for order_id in order_ids:
            if strategy_module_db.get_order_by_broker_id(order_id) is not None:
                out[order_id] = "the strategy module"
        log = apilog_db.OrderLog
        for order_id in sorted(each for each, name in out.items() if name is _NO_RECORD):
            rows = (
                log.query.filter(
                    log.created_at >= since,
                    log.response_data.contains(order_id, autoescape=True),
                )
                .order_by(log.id)
                .all()
            )
            name = _placed_under(order_id, rows)
            if name is not None:
                out[order_id] = name
    except Exception:
        logger.exception("Who placed an order left working could not be read")
        return dict.fromkeys(order_ids, None)
    finally:
        apilog_db.db_session.remove()
    return out


def _placed_under(order_id: str, rows: Iterable[Any]) -> str | None:
    """The sender's name in the log row that placed ``order_id``; None when no row did. Only one
    order placed on its own is the ticket's; a basket's, a split's or a smart order is not. The
    app's own Exit is recorded as a ``closeposition`` in Live, under a name nobody else can use
    (``own_names``)."""
    from sudarshan.journal.openalgo_ro import placements_of

    placed = placements_of(
        {
            "api_type": row.api_type,
            "request_data": row.request_data,
            "response_data": row.response_data,
            "created_at": str(row.created_at or ""),
        }
        for row in rows
    ).get(order_id)
    if placed is None:
        return None
    if placed.api_type == "placeorder" or placed.strategy == APP_EXIT:
        return placed.strategy
    return f"{placed.api_type}"


def _gtt_legs(auth: str, books: Books, order_ids: list[str]) -> set[str]:
    """Which of these orders, placed outside OpenAlgo, a GTT placed; every one of them when the
    GTT book cannot say. A GTT's rule that has fired names the order it placed; one that has
    fired on this contract and names none may be any of them."""
    tokens = {_token(row) for row in books.rows.values()}
    named: set[str] = set()
    try:
        for gtt in gtt_rows(auth):
            rules = gtt.get("rules")
            if not isinstance(rules, list):
                raise Unreadable("a GTT")
            ids = {str(each.get("order_id") or "").strip() for each in rules} - {""}
            named |= ids
            fired = any(_word(each.get("status")) in _FIRED for each in rules)
            if fired and not ids and _token(gtt) in tokens:
                return set(order_ids)
    except Unreadable:
        return set(order_ids)
    return {each for each in order_ids if each in named}


#: A GTT rule's statuses once it has placed its order.
_FIRED = frozenset({"TRIGGERED", "OPEN", "COMPLETED"})


def gtt_rows(auth: str, limit: float = READ_LIMIT_S) -> list[dict]:
    """Upstox's GTT book as it sends it (the app's own reader keeps only what can still fire), cut
    off after ``limit`` seconds."""
    from broker.upstox.api import gtt_api
    from broker.upstox.api.rate_limiter import apply_rate_limit
    from utils.httpx_client import get_httpx_client

    try:
        apply_rate_limit(gtt_api._RATE_LIMIT_CATEGORY)
        answer = get_httpx_client().get(
            gtt_api._GTT_BASE, headers=gtt_api._headers(auth), timeout=limit
        )
        body = answer.json()
    except Exception as exc:
        raise Unreadable("the GTT book") from exc
    if not isinstance(body, dict) or body.get("status") != "success":
        raise Unreadable("the GTT book")
    return [row for row in body.get("data") or [] if isinstance(row, dict)]
