import contextvars  # SUDARSHAN M6.9
import json
import os
import re
import threading
import time
from contextlib import ExitStack, contextmanager  # SUDARSHAN M6.9
from functools import wraps  # SUDARSHAN E67

import httpx

from broker.upstox.api.rate_limiter import (
    MAX_RETRIES,
    READ_LIMIT,  # SUDARSHAN M5.13
    SEND_DEADLINE,  # SUDARSHAN M6.9
    SendWithdrawn,  # SUDARSHAN M5.13
    apply_rate_limit,
    is_rate_limited,
    retry_delay_from_headers,
)
from broker.upstox.mapping.order_data import (
    became,  # SUDARSHAN E67
    normalize_order_status,  # SUDARSHAN M6.9
)
from broker.upstox.mapping.transform_data import (
    map_product_type,
    reverse_map_product_type,
    transform_data,
    transform_modify_order_data,
)
from database.auth_db import get_auth_token
from database.token_db import get_br_symbol, get_symbol, get_token
from sudarshan.books import (
    add_sizing,  # SUDARSHAN M12.1 (A7): the Automation intake's adds, sized from the fills
    cancel_all_flag,  # SUDARSHAN v0.25.0: Cancel all takes every order the book shows open, if on
    cover,  # SUDARSHAN E64: shares sold out of the holdings are no short
    exit_guard,  # SUDARSHAN M6.9: an Exit all's exits, noted
    fills,
    lag_flag,  # SUDARSHAN M6.9 (GA1.2): a reversal the positions row hides
)
from sudarshan.books.single_exit import EXIT_NOT_CONFIRMED, placed_order_ids  # SUDARSHAN M6.9
from sudarshan.guard import gate as risk_gate  # SUDARSHAN M5.13: the risk gate
from utils.broker_backpressure import (
    BrokerBusyError,
    BusyResponse,
    busy_response,
    cap_server_delay,
)
from utils.httpx_client import NO_READ_RETRY, get_httpx_client
from utils.logging import get_logger
from utils.position_read import (
    PositionReadError,
    read_position_book,
    refuse_smart_order_on_read_failure,
)
from utils.smart_order_guard import PositionBookCache, SymbolLocks

logger = get_logger(__name__)

UPSTOX_BASE_URL = "https://api.upstox.com"
# Order place/modify/cancel use the v3 API, which Upstox serves only from the
# low-latency api-hft host. Every other endpoint (order book, trade book,
# positions, holdings) has no v3 equivalent and stays on UPSTOX_BASE_URL.
UPSTOX_HFT_BASE_URL = "https://api-hft.upstox.com"

# Order-mutating path fragments. Upstox's rate-limit table (04-rate-limits.md)
# scopes the tighter order budget to Place, Modify, Cancel and Multi Order; the
# order book, trade book, positions and holdings reads below are Standard APIs
# even though they live in this file, and must not be charged to the order
# bucket or a squareoff would be queued behind the polling the UI does anyway.
_ORDER_PATH_FRAGMENTS = (
    "/order/place",
    "/order/modify",
    "/order/cancel",
    "/order/multi",
    "/order/exit",
    "/order/gtt",
)


def _rate_limit_category(endpoint, base_url):
    """Which of Upstox's two published budgets this request draws on.

    Order place/modify/cancel are the only endpoints served from the api-hft
    host, so the host alone answers it today; the path check is kept so a v2
    order endpoint added later is categorised correctly rather than silently
    charged to the standard budget.
    """
    if base_url == UPSTOX_HFT_BASE_URL:
        return "order"
    lowered = (endpoint or "").lower()
    if any(fragment in lowered for fragment in _ORDER_PATH_FRAGMENTS):
        return "order"
    return "standard"


# SUDARSHAN M6.9: a limit of its own for the reads made while it is set (Exit all's order book,
# sudarshan/books/exit_guard.EXIT_ALL_ORDERS_READ_S): cut off there and never retried.
_READ_LIMIT = READ_LIMIT  # the pacer keeps to it too (rate_limiter.py)


def read_timeout() -> dict:
    """SUDARSHAN M5.13: the timeout (and no second try) for a GET made while a read limit is set (the
    risk gate's reads, Exit all's order book), else nothing: the shared client's own."""
    limit = _READ_LIMIT.get()
    # Never sent a second time either: the shared client sends a broken read once more
    # (utils/httpx_client._BrokerTransport), which would take the limit twice.
    return {"timeout": limit, "extensions": {NO_READ_RETRY: True}} if limit else {}


# SUDARSHAN M6.9 (v0.26.0): cancels sent one after another (Cancel all with its switch on, the kill
# switch) share one time. Each could wait 120 s for Upstox, so 13 orders held one Cancel all for 26
# minutes, and the kill switch's Exit all waited behind them. Unset everywhere else: a cancel waits
# as it did, and its request is unchanged. ``{"until": monotonic end, "to_send": cancels left}``.
_CANCEL_RUN = contextvars.ContextVar("upstox_cancel_run", default=None)
#: Cancel all sends no cancel this long after its first. Its order list read and this fit inside
#: the 45 s the phone waits for an answer.
CANCEL_ALL_FOR_S = 30.0
CANCEL_ALL_READ_S = 5.0
#: One cancel waits this long at most, less when many are left to send: each gets its share of the
#: time, so with Upstox not answering every order still has a cancel sent for it, down to
#: ``CANCEL_AT_LEAST_S`` each. One cut off may have gone and is said as not confirmed.
CANCEL_LIMIT_S = 5.0
CANCEL_AT_LEAST_S = 2.0
CANCEL_NOT_REACHED = {
    "status": "error",
    "message": (
        "This cancel was not sent: there was no time left for it. Check the order and cancel it "
        "on its own."
    ),
    "not_reached": True,
}


@contextmanager
def cancels_within(seconds):
    """SUDARSHAN M6.9: every cancel sent inside shares ``seconds``. Past them ``cancel_order``
    sends nothing more and says so (``not_reached``), and one whose turn at the order pacer would
    come later is not waited for. Inside another such block the earlier end stands."""
    until, held = time.monotonic() + seconds, _CANCEL_RUN.get()
    until = until if held is None else min(until, held["until"])
    run = _CANCEL_RUN.set({"until": until, "to_send": 1})
    due = SEND_DEADLINE.set((until, CANCEL_NOT_REACHED["message"], []))
    try:
        yield
    finally:
        SEND_DEADLINE.reset(due)
        _CANCEL_RUN.reset(run)


def cancels_to_send(count):
    """SUDARSHAN M6.9: how many cancels follow, so each gets its share of the time they have."""
    run = _CANCEL_RUN.get()
    if run is not None:
        run["to_send"] = count


def cancel_time_over():
    """SUDARSHAN M6.9: whether the time ``cancels_within`` gave is over: no more is sent."""
    run = _CANCEL_RUN.get()
    return run is not None and time.monotonic() >= run["until"]


def cancel_limit():
    """SUDARSHAN M6.9: how long the cancel about to be sent may wait for its answer: None outside
    ``cancels_within``, 0 when its time is over."""
    run = _CANCEL_RUN.get()
    if run is None:
        return None
    left, sharing = run["until"] - time.monotonic(), max(run["to_send"], 1)
    run["to_send"] = sharing - 1
    return min(CANCEL_LIMIT_S, max(CANCEL_AT_LEAST_S, left / sharing)) if left > 0 else 0


def get_api_response(
    endpoint,
    auth,
    method="GET",
    payload="",
    base_url=UPSTOX_BASE_URL,
    retry_count=0,
    timeout=None,
):
    """
    A wrapper to send requests to the Upstox API and handle responses.
    Args:
        endpoint (str): The API endpoint to call.
        auth (str): The authentication token.
        method (str): The HTTP method (GET, POST, PUT, DELETE).
        payload (str): The JSON payload for POST and PUT requests.
        base_url (str): The API host, only overridden for the v3 api-hft endpoints.
        retry_count (int): Internal; how many 429 retries have already been spent.
        timeout (float): SUDARSHAN M5.13: a limit in seconds for a DELETE that must not wait for
            the shared client's own 120 s (the kill switch's cancel of every open order).
    Returns:
        dict: The JSON response from the API, or an error dictionary.
    """
    logger.debug(f"Requesting {method} on endpoint: {endpoint}")
    category = _rate_limit_category(endpoint, base_url)
    apply_rate_limit(category)
    try:
        api_key = os.getenv("BROKER_API_KEY")
        if not api_key:
            logger.error("BROKER_API_KEY environment variable not set.")
            return {"status": "error", "message": "BROKER_API_KEY not set"}

        client = get_httpx_client()
        headers = {
            "Authorization": f"Bearer {auth}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        url = f"{base_url}{endpoint}"

        if method == "GET":
            response = client.get(url, headers=headers, **read_timeout())  # SUDARSHAN M6.9
        elif method == "POST":
            response = client.post(url, headers=headers, content=payload)
        elif method == "PUT":
            response = client.put(url, headers=headers, content=payload)
        elif method == "DELETE":
            response = client.delete(
                url, headers=headers, **({"timeout": timeout} if timeout else {})
            )
        else:
            logger.error(f"Unsupported HTTP method: {method}")
            return {"status": "error", "message": f"Unsupported HTTP method: {method}"}

        response.raise_for_status()
        response_data = response.json()
        logger.debug(f"API response for {endpoint}: {response_data}")
        return response_data

    except httpx.HTTPStatusError as e:
        error_response = e.response.text
        # Reactive rate-limit handling. Only the read endpoints retry: this
        # function also carries order modify and cancel, and a 429 cannot be
        # distinguished from a response lost after Upstox accepted the request,
        # so a mutation surfaces the error and lets the caller decide. The
        # proactive pacer is what is meant to keep mutations out of this branch.
        if is_rate_limited(e.response.status_code):
            delay = None
            # SUDARSHAN M6.9: a read with a limit of its own is answered as it is.
            retries = category == "standard" and retry_count < MAX_RETRIES and not _READ_LIMIT.get()
            if retries:
                # Under gthread a delay past the data ceiling is not slept out.
                delay = cap_server_delay(
                    retry_delay_from_headers(e.response.headers, retry_count), "data"
                )
            if delay is not None:
                logger.warning(
                    f"Upstox rate limit hit on {endpoint}; retrying in {delay:.2f}s "
                    f"(attempt {retry_count + 1}/{MAX_RETRIES})"
                )
                time.sleep(delay)
                return get_api_response(
                    endpoint, auth, method, payload, base_url, retry_count + 1, timeout
                )
            if retries:
                # gthread only (cap_server_delay never answers None elsewhere):
                # Upstox asked for a wait past the ceiling. Handing its throttle
                # body back as data would read as an empty book, and an empty
                # position book sizes a smart order as if flat.
                raise BrokerBusyError(
                    retry_after=retry_delay_from_headers(e.response.headers, retry_count)
                ) from e
            logger.warning(
                f"Upstox rate limit hit on {endpoint} (category={category}); not retrying"
            )

        logger.exception(f"HTTP error on {endpoint}: {error_response}")
        try:
            body = e.response.json()
        except json.JSONDecodeError:
            body = {"status": "error", "message": f"HTTP error: {error_response}"}
        # SUDARSHAN M6.9: an Upstox 5xx does not say a cancel or a modify was not acted on.
        if e.response.status_code >= 500 and isinstance(body, dict):
            body["not_confirmed"] = True
        return body
    except Exception as e:
        logger.exception(f"Unexpected error on {endpoint}")
        # SUDARSHAN M6.9: a timeout or a dropped connection may come after Upstox acted.
        return {"status": "error", "message": str(e), "not_confirmed": True}


def get_order_book(auth):
    """Fetches the order book."""
    return get_api_response("/v2/order/retrieve-all", auth)


def get_trade_book(auth):
    """Fetches the trade book."""
    return get_api_response("/v2/order/trades/get-trades-for-day", auth)


def get_positions(auth):
    """Fetches short-term positions."""
    return get_api_response("/v2/portfolio/short-term-positions", auth)


def get_holdings(auth):
    """Fetches long-term holdings."""
    return get_api_response("/v2/portfolio/long-term-holdings", auth)


# --- Per-Symbol Smart Order Lock ---
# Ensures only one smart order per symbol executes at a time.
# Others queue and execute sequentially, each getting a fresh position book.
# The registry forgets a symbol once nobody holds or waits on it, and under the
# gthread worker a wait is bounded (utils/smart_order_guard.py).
_SMART_ORDER_LOCKS = SymbolLocks()

# --- Position Book Cache ---
# Caches get_positions() for 1 second. Invalidated after each smart order placement.
# A fetch still in flight when an order invalidates the cache is returned to its
# own caller but never cached, so the next order cannot read the book from
# before the previous fill (utils/smart_order_guard.py).
_POSITION_BOOK = PositionBookCache()


def _get_symbol_lock(symbol, exchange, product):
    """Hold the smart order lock for one symbol, as a context manager.

    Yields True while holding it. Yields False when the wait ran out, which
    happens only under the gthread worker; the caller must then return
    ``SymbolLocks.busy(symbol)`` without placing an order.
    """
    return _SMART_ORDER_LOCKS.hold(symbol, exchange, product)


def _position_book_ok(positions_data):
    """Upstox wraps a position book it read as {"status": "success", ...}."""
    return isinstance(positions_data, dict) and positions_data.get("status") == "success"


def _get_cached_positions(auth):
    """Get positions from cache if fresh, otherwise fetch from broker API."""
    return _POSITION_BOOK.get(
        auth,
        lambda: read_position_book("upstox", lambda: get_positions(auth), _position_book_ok),
    )


def _invalidate_position_cache(auth):
    """Invalidate the position cache so the next queued order fetches fresh data.

    Also stops a fetch that started before this order from caching the book
    it read.
    """
    _POSITION_BOOK.invalidate(auth)


def get_open_position(tradingsymbol, exchange, product, auth):
    """
    Gets the net quantity of an open position for a given symbol.
    """
    logger.debug(f"Getting open position for {tradingsymbol} on {exchange} with product {product}")
    try:
        br_symbol = get_br_symbol(tradingsymbol, exchange)
        positions_data = _get_cached_positions(auth)
        net_qty = "0"

        if (
            positions_data
            and positions_data.get("status") == "success"
            and positions_data.get("data")
        ):
            for position in positions_data["data"]:
                if (
                    position.get("tradingsymbol") == br_symbol
                    and position.get("exchange") == exchange
                    and position.get("product") == product
                ):
                    net_qty = position.get("quantity", "0")
                    logger.debug(f"Found open position for {tradingsymbol}: {net_qty}")
                    break
        elif positions_data.get("status") == "error":
            logger.error(f"Failed to get positions: {positions_data.get('message')}")

        return net_qty
    except (BrokerBusyError, PositionReadError):
        # A refused or failed read says nothing about the position. Reading it
        # as flat would send an order sized against a position that may be open.
        raise
    except Exception:
        logger.exception(f"Error getting open position for {tradingsymbol}")
        return "0"


def _position_rows(tradingsymbol, exchange, auth):
    """SUDARSHAN M6.9: Upstox's raw positions rows for one instrument, one per product (empty when
    it lists none).

    The same rows ``get_open_position`` reads its quantity from, through the same cache: they also
    carry the day's buy and sell quantities that ``sudarshan.books.fills`` corrects them by. A
    position converted to another product (MIS to NRML in Upstox's app) has a row in each, and an
    exit of either is sized from both. A refused or failed read raises, as there.
    """
    br_symbol = get_br_symbol(tradingsymbol, exchange)
    positions_data = _get_cached_positions(auth)
    if (
        isinstance(positions_data, dict)
        and positions_data.get("status") == "success"
        and positions_data.get("data")
    ):
        return [
            position
            for position in positions_data["data"]
            if position.get("tradingsymbol") == br_symbol and position.get("exchange") == exchange
        ]
    return []


def _read_order_rows(auth, limit):
    """SUDARSHAN M6.9: Upstox's raw order book rows, cut off after ``limit`` seconds and never
    retried, or None when it could not be read (a refused read, a failure, a cut-off)."""
    token = _READ_LIMIT.set(limit)
    try:
        book = get_order_book(auth)
    except Exception:  # BrokerBusyError included: the read was refused, which is not "none"
        logger.exception("The order book could not be read for an exit")
        return None
    finally:
        _READ_LIMIT.reset(token)
    if not isinstance(book, dict) or book.get("status") != "success":
        logger.error("The order book could not be read for an exit")
        return None
    rows = [row for row in book.get("data") or [] if isinstance(row, dict)]
    risk_gate.order_book_read(auth, rows)  # SUDARSHAN M5.13: the gate reads it no second time
    return rows


def _order_statuses(rows):
    """SUDARSHAN M6.9: ``{order id: status}`` (OpenAlgo's words) from the order book's rows, or
    None when the book was not read. It can also say which MARKET orders work on one side of a
    position, which settles the hold of a scalping or strategy close whose answer named no order
    (exit_guard.OrderBook)."""
    if rows is None:
        return None
    statuses = {
        str(row.get("order_id")): normalize_order_status(row.get("status"))
        for row in rows
        if row.get("order_id")
    }

    def market_working(position, side):
        exchange, symbol, product = position
        token = get_token(symbol, exchange)
        if not token:
            return None  # the contract cannot be matched to the book: it cannot say
        closing = (str(token), map_product_type(product), str(side or "").upper())
        working = _working_exits(rows)[0].get(closing, [])
        return [order for order in working if order.kind == "MARKET"]

    def filled(position, side):
        token = get_token(position[1], position[0])
        return fills.filled_today(rows, str(token).strip(), side) if token else None

    said = {str(row["order_id"]): str(row["status_message"]).strip() for row in rows
            if row.get("order_id") and row.get("status_message")}  # fmt: skip
    return exit_guard.OrderBook(statuses, market_working, said, filled)


def _reduces_or_crosses(current, target):
    """SUDARSHAN M6.9 (X7): whether an order to ``target`` from ``current``, as the positions row
    says, reduces the position or crosses it. One that only adds (from flat, or further the same
    way) does neither. ``target == current`` needs no order."""
    if target == current or current == 0:
        return False
    return (target > 0) != (current > 0) or abs(target) < abs(current)


def _market_exit_working(
    rows, orders, symbol, exchange, product, request_product, current_position, order=False
):
    """SUDARSHAN M6.9 (L2, Y2): the refusal (409, nothing sent) for an order that closes or
    reduces a position while the order book shows a MARKET order working on the closing side
    (SELL when long, BUY when short): one that rests at its protected price, or whose answer was
    lost to a restart, can still fill, and a second beside it would reverse the position. A
    resting stop or target (SL, SL-M, LIMIT) is not a market order and does not block. None when
    nothing blocks. ``order``: the refused request is an order that reduces or crosses the
    position, not an exit, and the sentence says so (exit_guard.on_its_way)."""
    token = rows[0].get("instrument_token") if rows else get_token(symbol, exchange)
    closing = (
        str(token or ""),
        request_product,
        "SELL" if current_position > 0 else "BUY",
    )
    market = [
        order for order in _working_exits(orders)[0].get(closing, []) if order.kind == "MARKET"
    ]
    if not market:
        return None
    said = exit_guard.market_exit_working(
        exit_guard.position_of(exchange, symbol, product), market, order
    )
    return _ErrorResponse(409), {"status": "error", "message": said, "nothing_sent": True}, None


def _epoch():
    """SUDARSHAN v0.27.0: the time Upstox's own fill times are compared with, in epoch seconds."""
    return time.time()


def _held_products(rows, symbol, exchange, orders):
    """SUDARSHAN M6.9: the signed quantity held in each product of one instrument, for an exit to
    be sized from: its positions rows corrected by the order book's fills across the products
    (``sudarshan.books.fills``), or None when that cannot be worked out. No row stands for a
    position the book does not list yet, so its fills alone count, while they are fresh
    (v0.27.0, ``fills.row_overdue``: past that the row is missing and the answer is None); an
    instrument Upstox has no token for holds nothing."""
    if rows:
        # SUDARSHAN M6.9 (Y4): rows are the instrument's own; one with no token is a row this
        # cannot match to the order book, and when none has one what is held cannot be worked
        # out (not "flat").
        tokens = (str(r.get("instrument_token") or "").strip() for r in rows)
        token = next((each for each in tokens if each), None)
        if not token:
            return None
    else:
        token = get_token(symbol, exchange)
        if not token:
            return {}
    # SUDARSHAN v0.27.0: with no row, the fills alone size it only while they are fresh.
    return fills.held_by_product(rows, orders, str(token).strip(), _epoch())


def _held_for_an_add(rows, symbol, exchange, orders):
    """SUDARSHAN v0.27.0: ``_held_products`` for an order that only adds (the Automation
    intake's). A contract no row lists, bought and sold again today so that its fills come to
    nothing, is read as flat however old those fills are (``fills.closed_out_today``): were it
    refused as a missing row, no entry of that contract could be sent again that day. Never
    used for an order that closes, reduces or crosses."""
    held = _held_products(rows, symbol, exchange, orders)
    if held is None and not rows:
        token = get_token(symbol, exchange)
        if token and fills.closed_out_today(rows, orders, str(token).strip()):
            return {}
    return held


def _not_sized(rows, symbol, exchange, orders, place, order=False):
    """SUDARSHAN v0.27.0: why nothing is sent when ``_held_products`` cannot say what is held: the
    contract has fills today and Upstox's positions do not list it, long enough after them that
    the row is missing and not late (sudarshan.books.fills.row_overdue), or the books do not add
    up or were not read (exit_guard.exit_not_sized)."""
    token = None if rows else get_token(symbol, exchange)
    if token and fills.row_overdue(rows, orders, str(token).strip(), _epoch()):
        return exit_guard.row_missing(place, "order" if order else "exit")
    return exit_guard.exit_not_sized(place, orders is not None, order=order)


class _ErrorResponse:
    """Minimal stand-in so callers can rely on the .status contract."""

    def __init__(self, status):
        self.status = status
        self.status_code = status


# SUDARSHAN M6.9: what an order or a cancel that may have reached Upstox says, and what one
# that broke before anything was sent says. Written for a trader, never an exception's words.
_SMART_NOT_CONFIRMED = {
    "status": "error",
    "message": "This order is not confirmed: it may have gone through. Check Orders before "
    "sending it again.",
}
_SMART_NOT_SENT = {
    "status": "error",
    "message": "The order was not sent: something went wrong before it could be. Try again.",
}
_CANCEL_NOT_CONFIRMED = (
    "This cancel is not confirmed: it may have gone through. Check the order's status before "
    "cancelling it again."
)
# SUDARSHAN M6.9 (v0.22.0): the same for a modify; the phone's words for it are its own copy.
_MODIFY_NOT_CONFIRMED = (
    "This change is not confirmed: it may have gone through. Check the order in Orders before "
    "changing it again."
)


def _extract_error(response):
    """Flatten an Upstox error body into OpenAlgo's {status, message} shape.

    Upstox returns errors as {"status": "error", "errors": [{"errorCode": ..,
    "message": ..}]} with no top-level message, which the service layer expects.
    """
    try:
        body = response.json()
    except Exception:
        return {"status": "error", "message": response.text or "Failed to place order."}

    errors = body.get("errors") or []
    if errors:
        parts = []
        for err in errors:
            code = err.get("errorCode") or err.get("error_code")
            msg = err.get("message", "Unknown error")
            parts.append(f"{code}: {msg}" if code else msg)
        body["message"] = " | ".join(parts)
    elif "message" not in body:
        body["message"] = "Failed to place order."
    return body


def _extract_order_id(data):
    """Reads the order id out of a v3 order response body.

    v3 place returns a list under "order_ids" (a sliced order yields one id per
    slice) while modify and cancel kept v2's singular "order_id", so both shapes
    are accepted rather than silently returning None if the other one arrives.
    """
    if not isinstance(data, dict):
        return None

    order_ids = data.get("order_ids")
    if isinstance(order_ids, (list, tuple)):
        return order_ids[0] if order_ids else None
    if order_ids:
        return order_ids

    return data.get("order_id")


@risk_gate.upstox_place  # SUDARSHAN M5.13: new risk refused while the kill switch is on
def place_order_api(data, auth):
    """
    Places an order using the Upstox API.
    Returns a tuple: (httpx.Response, response_data_dict, order_id_str)
    """
    logger.debug(f"Placing order with data: {data}")
    try:
        api_key = os.getenv("BROKER_API_KEY")
        if not api_key:
            logger.error("BROKER_API_KEY not set. Cannot place order.")
            return None, {"status": "error", "message": "BROKER_API_KEY not set"}, None

        token = get_token(data["symbol"], data["exchange"])
        if not token:
            logger.error(f"Instrument token not found for {data['symbol']}. Cannot place order.")
            # SUDARSHAN E62: a refusal with a status, as Upstox answers for a name it does not know.
            # Without one place_order_service broke on it: "An unexpected error occurred".
            named = exit_guard.position_of(data["exchange"], data["symbol"], data.get("product"))
            said = exit_guard.not_in_the_contract_list(named)
            return _ErrorResponse(400), {"status": "error", "message": said}, None

        newdata = transform_data(data, token)
        order_payload = {
            "quantity": newdata["quantity"],
            "product": newdata.get("product", "I"),
            "validity": newdata.get("validity", "DAY"),
            "price": newdata.get("price", "0"),
            "tag": newdata.get("tag", "string"),
            "instrument_token": newdata["instrument_token"],
            "order_type": newdata.get("order_type", "MARKET"),
            "transaction_type": newdata["transaction_type"],
            "disclosed_quantity": newdata.get("disclosed_quantity", "0"),
            "trigger_price": newdata.get("trigger_price", "0"),
            "is_amo": newdata.get("is_amo", False),
        }

        # transform_data only sets market_protection when the caller supplied a
        # usable value; leaving the key out is what selects Upstox's own -1
        # default, so existing orders keep behaving exactly as before.
        if "market_protection" in newdata:
            order_payload["market_protection"] = newdata["market_protection"]

        payload = json.dumps(order_payload)
        logger.debug(f"Placing order with payload: {payload}")

        client = get_httpx_client()
        headers = {
            "Authorization": f"Bearer {auth}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        # Order budget: 10/sec, 500/min, 2000/30min, five times tighter than
        # the standard one. close_all_positions() loops straight through here,
        # one call per open position, so this is the pacer that matters most.
        # No 429 retry: a rejected place is indistinguishable from a response
        # lost after Upstox accepted it, and a duplicate order is far worse
        # than a failed one.
        apply_rate_limit("order")
        response = client.post(
            f"{UPSTOX_HFT_BASE_URL}/v3/order/place", headers=headers, content=payload
        )
        response.raise_for_status()

        # Add status attribute to make response compatible with place_order_service.py
        # as the rest of the codebase expects .status instead of .status_code
        response.status = response.status_code

        response_data = response.json()
        logger.debug(f"Place order API response: {response_data}")

        if response_data.get("status") == "success":
            order_id = _extract_order_id(response_data.get("data"))
            if not order_id:
                logger.error(f"Order placed but no order id in response: {response_data}")
            logger.debug(f"Successfully placed order. Order ID: {order_id}")
            return response, response_data, order_id
        else:
            error_msg = response_data.get("message", "Failed to place order.")
            logger.error(f"Failed to place order: {error_msg} | Response: {response_data}")
            return response, response_data, None

    except SendWithdrawn as exc:
        # SUDARSHAN M5.13: the kill switch went on while this waited for its turn.
        return risk_gate.withdrawn_response(exc.text)
    except BrokerBusyError as exc:
        # Refused by the pacer before anything was sent (gthread only).
        return busy_response(str(exc))
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP error placing order: {e.response.text}")
        # Preserve the .status contract expected by place_order_service.py
        e.response.status = e.response.status_code
        return e.response, _extract_error(e.response), None
    except Exception as e:
        logger.exception("Unexpected error in place_order_api")
        return _ErrorResponse(500), {"status": "error", "message": str(e)}, None


def _with_sent(response, action, quantity, closes):
    """SUDARSHAN M6.9: the side and quantity this smart order sent, beside the broker's answer.

    The request's own side and quantity are placeholders for an exit (position size 0); the alert
    that reports the order says what went (sudarshan/books/telegram_words.py). Callers that pass
    the answer on take it out first, so no API answer changes.
    """
    if not isinstance(response, dict):
        return response
    # SUDARSHAN M5.13: a reversal the risk gate cut to its exit sent only that.
    quantity = response.get("sent_quantity", quantity)
    try:  # never a failure of its own after the order went
        quantity = int(quantity or 0)
    except (TypeError, ValueError):
        return response
    sent = {"action": str(action or "").upper(), "quantity": quantity, "closes": closes}
    return {**response, "sent": sent}


def _over_a_sale(position_size, exchange, product, held):
    """SUDARSHAN E64: whether an order toward a long would be measured from shares sold out of the
    holdings, which Upstox lists as a position below zero (``cover.sold_at_upstox``)."""
    return position_size > 0 and cover.sold_at_upstox(exchange, product, held)


def _not_over_a_sale(exchange, symbol, product):
    """SUDARSHAN E64: its refusal. A long of 10 after a sale of 40 went as BUY 50."""
    logger.warning(f"Order for {symbol} not sent: shares of it were sold out of the holdings today")
    said = exit_guard.sold_from_holdings_today(exit_guard.position_of(exchange, symbol, product))
    return _ErrorResponse(409), {"status": "error", "message": said, "nothing_sent": True}, None


@risk_gate.handing_order_rows  # SUDARSHAN M5.13: its order book read serves the gate's judging
@refuse_smart_order_on_read_failure
def place_smartorder_api(data, auth):
    """
    Places a smart order by comparing the desired position size with the current open position.
    """
    logger.debug(f"Placing smart order with data: {data}")
    sent = False  # SUDARSHAN M6.9: whether a failure below came after the order went
    try:
        symbol = data.get("symbol")
        exchange = data.get("exchange")
        product = data.get("product")
        # Per-symbol lock: serialize smart orders per symbol
        with _get_symbol_lock(symbol, exchange, product) as symbol_lock, ExitStack() as held:
            if not symbol_lock:
                return SymbolLocks.busy(symbol)
            position_size = int(data.get("position_size", "0"))
            # SUDARSHAN M6.9: a position size of 0 claims its position before the read it is
            # sized from (sudarshan/books/exit_guard.py) and holds it until its exit is sent and
            # noted, or nothing is sent: an Exit all or another exit that starts meanwhile then
            # leaves the position to it, however long the read takes. When the claim is refused,
            # ``busy`` says why, and nothing is sent: not a close, and not the request as given either.
            busy = None
            request_product = map_product_type(product)
            if position_size == 0:
                busy = held.enter_context(exit_guard.one_exit("live", exchange, symbol, product))

            unsized = None
            statuses = None
            by_product = None
            reducing = False  # SUDARSHAN M6.9 (Y2): a size other than 0 that reduces or crosses
            if position_size == 0:
                # SUDARSHAN M6.9: an exit is sized from the positions row corrected by what the
                # order book says was filled since (sudarshan/books/fills.py), read after the
                # row, and no clock is involved. When that cannot be worked out nothing is sent.
                rows = _position_rows(symbol, exchange, auth)
                orders = _read_order_rows(auth, exit_guard.EXIT_ORDERS_READ_S)
                statuses = _order_statuses(orders)
                by_product = _held_products(rows, symbol, exchange, orders)
                held_now = None if by_product is None else by_product.get(request_product, 0)
                if held_now is None:
                    unsized = _not_sized(  # SUDARSHAN v0.27.0
                        rows, symbol, exchange, orders,
                        exit_guard.position_of(exchange, symbol, product),
                    )  # fmt: skip
                    held_now = 0  # nothing is sent below
                current_position = held_now
                if cover.sold_at_upstox(exchange, product, held_now):
                    current_position = 0  # SUDARSHAN E64: no position, so nothing to buy back
            else:
                row_position = int(get_open_position(symbol, exchange, request_product, auth))
                if _over_a_sale(position_size, exchange, product, row_position):
                    return _not_over_a_sale(exchange, symbol, product)  # SUDARSHAN E64
                current_position = row_position
                closes_from = row_position  # the position a working closing order is looked for on
                claims = _reduces_or_crosses(row_position, position_size)
                if not claims and add_sizing.asked():
                    # SUDARSHAN M12.1 (A7): an order from the Automation intake that only adds, as
                    # the row says, is sized as one that reduces is: the rows, then the order
                    # book, corrected by its fills. The row alone can show a fill a minute late:
                    # an entry right after the strategy's own exit then read "already matched",
                    # and one repeated before the row showed the first went beside it. When what
                    # is held cannot be worked out nothing is sent, which is safe for an entry.
                    # It takes no claim, so it is never refused for being busy; only when the
                    # corrected figure shows that it reduces or crosses the position is it
                    # claimed, checked and held below, as any such order is. A call without the
                    # mark (every other caller) that adds makes no order book read, as before.
                    rows = _position_rows(symbol, exchange, auth)
                    orders = _read_order_rows(auth, exit_guard.EXIT_ORDERS_READ_S)
                    add_held = _held_for_an_add(rows, symbol, exchange, orders)  # v0.27.0
                    if add_held is None:
                        logger.warning(f"Order for {symbol} not sent: the quantity held is unknown")
                        said = _not_sized(  # SUDARSHAN v0.27.0
                            rows, symbol, exchange, orders,
                            exit_guard.position_of(exchange, symbol, product), order=True,
                        )  # fmt: skip
                        refusal = {"status": "error", "message": said, "nothing_sent": True}
                        return _ErrorResponse(424), refusal, None
                    current_position = add_held.get(request_product, 0)
                    if _over_a_sale(position_size, exchange, product, current_position):
                        return _not_over_a_sale(exchange, symbol, product)  # SUDARSHAN E64
                    closes_from = current_position
                    claims = _reduces_or_crosses(current_position, position_size)
                also_closes_from = 0
                if not claims and row_position == position_size and not add_sizing.asked():
                    # SUDARSHAN M6.9 (GA1.2): the row already shows the size asked for. It can
                    # show a fill a minute late: long 65, reversed to -65, and reversed back to
                    # +65 while the row still shows +65 read as nothing to do, and the account
                    # stayed at -65. So this too is judged on the row corrected by the order
                    # book's fills, read after it. When the corrected figure is the size asked
                    # for, the answer is "No action needed", as before. When it is not, nothing
                    # is sent and the sentence says the positions are behind; with
                    # SUDARSHAN_REVERSAL_FROM_FILLS on (off by default, sudarshan/books/
                    # lag_flag.py) an order that reduces or crosses the corrected position is
                    # claimed, checked and sent below as any reversal is. When the order book did
                    # not answer the row stands, as before: nothing is sent either way.
                    rows = _position_rows(symbol, exchange, auth)
                    orders = _read_order_rows(auth, exit_guard.EXIT_ORDERS_READ_S)
                    lag_held = None if orders is None else _held_products(
                        rows, symbol, exchange, orders
                    )  # fmt: skip
                    corrected = None if lag_held is None else lag_held.get(request_product, 0)
                    behind = orders is not None and corrected != position_size
                    if behind and corrected is not None and lag_flag.sends():
                        claims = _reduces_or_crosses(corrected, position_size)
                        also_closes_from = corrected if claims else 0
                    if behind and not claims:
                        logger.warning(f"Order for {symbol} not sent: the positions are behind")
                        place = exit_guard.position_of(exchange, symbol, product)
                        said = (
                            exit_guard.exit_not_sized(place, True, order=True)
                            if corrected is None
                            else exit_guard.fills_not_shown_yet(place)
                        )
                        refusal = {"status": "error", "message": said, "nothing_sent": True}
                        return _ErrorResponse(424 if corrected is None else 409), refusal, None
                if claims:
                    # SUDARSHAN M6.9 (Y2): an order that reduces or crosses the position, as the
                    # row says, claims the position before the read it is sized from and holds
                    # it until its order is sent and noted, as a size-0 exit does: an Exit all
                    # that starts meanwhile leaves the position to it, and one that holds the
                    # book refuses it. The claim is let go whatever happens below, a refused
                    # dispatch included. An order that only adds never claims.
                    busy = held.enter_context(
                        exit_guard.one_exit("live", exchange, symbol, product, order=True)
                    )
                    if busy:
                        logger.warning(f"Order for {symbol} not sent: an exit for it is on its way")
                        refusal = {"status": "error", "message": busy, "nothing_sent": True}
                        return _ErrorResponse(409), refusal, None
                    # SUDARSHAN M6.9 (X7): sized as an exit is, from the row corrected by the
                    # order book's fills, read after it: the row alone lags a fill, and a
                    # reversal sized from it misses its target. An order that only adds goes as
                    # the row says, with no order book read.
                    rows = _position_rows(symbol, exchange, auth)
                    orders = _read_order_rows(auth, exit_guard.EXIT_ORDERS_READ_S)
                    statuses = _order_statuses(orders)
                    by_product = _held_products(rows, symbol, exchange, orders)
                    if by_product is None:
                        logger.warning(f"Order for {symbol} not sent: the quantity held is unknown")
                        said = _not_sized(  # SUDARSHAN v0.27.0
                            rows, symbol, exchange, orders,
                            exit_guard.position_of(exchange, symbol, product), order=True,
                        )  # fmt: skip
                        refusal = {"status": "error", "message": said, "nothing_sent": True}
                        return _ErrorResponse(424), refusal, None
                    current_position = by_product.get(request_product, 0)
                    if _over_a_sale(position_size, exchange, product, current_position):
                        return _not_over_a_sale(exchange, symbol, product)  # SUDARSHAN E64
                    by_product = None  # only an exit's own guards read it
                    # SUDARSHAN M6.9 (Y2, R1): a reversal or part exit repeated while the first
                    # is held (its order sent, and not yet seen ended in the order book) or still
                    # rests at Upstox would go beside it. The claim was taken on the row's word,
                    # and these checks go with it whatever the corrected figure says: after the
                    # first reversal's market order filled the position's size and rests for the
                    # other side, the corrected figure is flat or past it, and the repeat read as
                    # an add went beside the resting order and doubled the short. The working
                    # order is looked for on the side that closes what the row shows.
                    reducing = True
                    refused = _market_exit_working(
                        rows, orders, symbol, exchange, product, request_product, closes_from,
                        order=True,
                    )  # fmt: skip
                    if not refused and also_closes_from:
                        # SUDARSHAN M6.9 (GA1.2): and on the side that closes what the fills
                        # show, which the row does not: an earlier reversal back still working.
                        refused = _market_exit_working(
                            rows, orders, symbol, exchange, product, request_product,
                            also_closes_from, order=True,
                        )  # fmt: skip
                    if refused:
                        logger.warning(f"Order for {symbol} not sent: a market exit is working")
                        return refused
                    held_by = exit_guard.hold_verdict(
                        "live", exchange, symbol, product, statuses, order=True
                    )
                    if held_by:
                        logger.warning(f"Order for {symbol} not sent: an earlier one is held")
                        refusal = {"status": "error", "message": held_by, "nothing_sent": True}
                        return _ErrorResponse(409), refusal, None
            logger.debug(
                f"Desired position size: {position_size}, Current position: {current_position}"
            )

            held_by = None
            if position_size == 0 and not busy:
                # An earlier exit Upstox answered with an order id holds the position while the
                # order book shows that order working, whatever its age; a resting stop or
                # target placed earlier does not (the same as Upstox's own app).
                held_by = exit_guard.hold_verdict("live", exchange, symbol, product, statuses)
            if unsized and (busy or held_by or position_size == 0):
                # Nothing was sent: what is held cannot be confirmed (the order book that
                # corrects the positions row could not be read, or does not add up). An exit
                # for a position that is busy or held says that first.
                logger.warning(f"Exit for {symbol} not sent: the quantity held is not confirmed")
                said = busy or held_by or unsized
                refusal = {"status": "error", "message": said, "nothing_sent": True}
                return _ErrorResponse(409 if said is not unsized else 424), refusal, None

            if busy:
                # SUDARSHAN M6.9: the claim was refused (another exit of this position is being
                # placed, or Exit all holds the book): this exit is not sent, and never placed
                # as given either. A size-0 alert that finds the position flat is a late or
                # repeated exit, and sent as an order it opens the opposite position.
                logger.warning(f"Exit for {symbol} not sent: an exit for it is on its way")
                # nothing_sent: the services tell Telegram, which hears no other refusal.
                refusal = {"status": "error", "message": busy, "nothing_sent": True}
                return _ErrorResponse(409), refusal, None

            entry = (
                position_size == 0 and current_position == 0 and int(data.get("quantity", 0)) != 0
            )
            if held_by:
                logger.warning(f"Exit for {symbol} not sent: an earlier exit is not ended")
                refusal = {"status": "error", "message": held_by, "nothing_sent": True}
                return _ErrorResponse(409), refusal, None

            if position_size == 0 and current_position != 0 and not held_by:
                # SUDARSHAN M6.9 (L2): a market order still working on the closing side holds a
                # single exit, whether or not this process remembers placing it (a restart, an
                # answer that named no order). A resting stop or target is not a market order.
                refused = _market_exit_working(
                    rows, orders, symbol, exchange, product, request_product, current_position
                )
                if refused:
                    logger.warning(f"Exit for {symbol} not sent: a market exit is still working")
                    return refused

            elsewhere = {}
            if entry and by_product:
                # SUDARSHAN M6.9 (X2): a size-0 order on the side that closes what the instrument
                # holds in another product (it was converted in Upstox's app) is an exit set up
                # for the old product. Sent as given it opens the opposite position beside it.
                closing = data.get("action", "").upper() == "SELL"
                elsewhere = {
                    reverse_map_product_type(exchange, each): quantity
                    for each, quantity in by_product.items()
                    if each != request_product and quantity != 0 and (quantity > 0) == closing
                }
                for each in list(elsewhere):  # SUDARSHAN E64: nor is it held there
                    if cover.sold_from_holdings(exchange, each, elsewhere[each]):
                        del elsewhere[each]
            if elsewhere:
                logger.warning(f"Exit for {symbol} not sent: it is held in another product")
                said = exit_guard.held_in_another_product(
                    exit_guard.position_of(exchange, symbol, product), elsewhere
                )
                return (
                    _ErrorResponse(409),
                    {"status": "error", "message": said, "nothing_sent": True},
                    None,
                )

            if entry:
                # SUDARSHAN M6.9 (Y1): a smart order to a position size of 0 never opens a
                # position. TradingView's strategy alert carries the size after the order, so its
                # only size-0 alert is an exit; from flat such an order is a late or repeated
                # exit, or the exit of an entry that never filled, and sent it would open a
                # position nobody asked for. A quantity of 0 (upstream's own exit form) is below.
                logger.warning(f"Exit for {symbol} not sent: the position is flat already")
                return (
                    None,
                    {
                        "status": "success",
                        "message": "No open position found. Not placing exit order.",
                        "nothing_sent": True,
                    },
                    None,
                )

            if position_size == current_position:
                msg = "No action needed. Position size matches current position."
                if int(data.get("quantity", 0)) == 0:
                    msg = "No open position found. Not placing exit order."
                logger.debug(msg)
                return None, {"status": "success", "message": msg}, None

            action, quantity = None, 0
            if position_size > current_position:
                action, quantity = "BUY", position_size - current_position
            else:
                action, quantity = "SELL", current_position - position_size

            logger.debug(f"Determined action: {action}, Quantity: {quantity}")

            order_data = data.copy()
            order_data["action"] = action
            order_data["quantity"] = str(quantity)

            if position_size != 0 and not reducing:
                sent = True
                res, response, orderid = place_order_api(order_data, auth)
                _invalidate_position_cache(auth)
                return res, _with_sent(response, action, quantity, False), orderid
            # SUDARSHAN M6.9: a close (or an order that reduces or crosses the position), sized
            # from a book that may not show an exit placed just before, and noted, before the
            # claim is let go, whenever it may have gone: the next exit or reducing order for the
            # position is held until the order book shows this one ended.
            sent = True
            answered = None
            try:
                answered = place_order_api(order_data, auth)
            finally:
                if answered is None or _exit_answer(answered[0], answered[2]) != "refused":
                    exit_guard.exit_placed(
                        "live",
                        exchange,
                        symbol,
                        product,
                        _named_orders(answered),
                    )
            _invalidate_position_cache(auth)
            res, response, orderid = answered
            return res, _with_sent(response, action, quantity, position_size == 0), orderid

    except BrokerBusyError as exc:
        # The position read or the order was refused by the pacer (gthread
        # only), so nothing was sent.
        return busy_response(str(exc))
    except PositionReadError:
        raise
    except Exception:
        logger.exception("Unexpected error in place_smartorder_api")
        # SUDARSHAN M6.9: after the send it is not confirmed (the answer's .status is what
        # the close-position route reads); before it, a refusal. Never an exception's words.
        if sent:
            return _ErrorResponse(500), {**_SMART_NOT_CONFIRMED, "not_confirmed": True}, None
        return None, dict(_SMART_NOT_SENT), None


# SUDARSHAN M6.9: what Exit all answers. "All Open Positions SquaredOff" only when every exit
# was placed with an order id; a positions read that failed sent nothing; anything else says how
# many exits were sent, refused and not confirmed, and is marked not_confirmed when any went or
# may have gone. A trader who believes he is flat when he is not is the worst outcome here.
_CLOSE_ALL_EMPTY_NOT_CHECKED = (
    "Upstox's positions show nothing open, but its order list did not come in time, so a "
    "position opened in the last minute may not show yet. Check Positions in a minute."
)
_CLOSE_ALL_NOT_READ = (
    "Nothing was sent: the positions could not be read from Upstox. Check Positions and try again."
)


def _exit_answer(res, orderid):
    """SUDARSHAN M6.9: "sent", "refused" or "unknown", from one exit's place_order_api answer."""
    if res is None or isinstance(res, BusyResponse):
        return "refused"  # refused before anything was sent
    status = getattr(res, "status", None)
    if isinstance(status, int) and 400 <= status < 500:
        return "refused"
    if isinstance(status, int) and status < 400 and orderid:
        return "sent"
    return "unknown"  # a 5xx, a failure after the send, or an answer naming no order


def _named_orders(answered):
    """SUDARSHAN M6.9: the order ids Upstox named in one exit's place_order_api answer, empty when
    it named none (the order book has nothing to be asked about then)."""
    if answered is None:
        return ()
    res, response, orderid = answered
    if not orderid or _exit_answer(res, orderid) != "sent":
        return ()
    return tuple(placed_order_ids(response, orderid))


def _counted(count, one, many):
    return f"{count} {one if count == 1 else many}"


# SUDARSHAN M6.9: Exit all reads the order book once, after the positions: it corrects what each
# position holds and shows the orders still working to close one. When that read fails nothing can
# be sized and nothing is sent (each position says so, exit_guard.exit_not_sized).
_FINAL_ORDER_STATUSES = {"complete", "rejected", "cancelled"}
_CLOCK = re.compile(r"(\d{2}:\d{2}:\d{2})$")


def _count(value):
    try:
        return max(int(float(value)), 0)
    except (TypeError, ValueError):
        return 0


def _amount(value):
    try:
        return max(float(value), 0.0)
    except (TypeError, ValueError):
        return 0.0


def _shown(value):
    """SUDARSHAN M6.9 (R2): a positions row's signed quantity as shown, 0 when it says none."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _sale_from_holdings(row):
    """SUDARSHAN M6.9 (L1, LOW-E): a positions row Upstox shows as a CNC net sale, by its own sign:
    a sale from holdings, not a position. Only an equity delivery row (NSE, BSE) reads as CNC;
    Upstox writes D for an F&O NRML short too, which is a position."""
    product = reverse_map_product_type(row.get("exchange"), row.get("product"))
    return product == "CNC" and _shown(row.get("quantity")) < 0


def _working_exits(rows):
    """SUDARSHAN M6.9: the orders still working at Upstox, by what they would close.

    Args:
        rows: Upstox's raw order book rows, or None when the book could not be read.

    Returns:
        ``({(instrument_token, product, side): [exit_guard.WorkingOrder, ...]}, True)``, or
        ``({}, False)`` when the order book could not be read.
    """
    if rows is None:
        return {}, False
    working = {}
    for order in rows:
        if normalize_order_status(order.get("status")) in _FINAL_ORDER_STATUSES:
            continue
        side = str(order.get("transaction_type") or "").upper()
        token = str(order.get("instrument_token") or "")
        key = (token, str(order.get("product") or "").upper(), side)
        placed = _CLOCK.search(str(order.get("order_timestamp") or "").strip())
        working.setdefault(key, []).append(
            exit_guard.WorkingOrder(
                side=side,
                quantity=_count(order.get("pending_quantity")) or _count(order.get("quantity")),
                kind=str(order.get("order_type") or "").upper(),
                price=_amount(order.get("price")),
                trigger=_amount(order.get("trigger_price")),
                order_id=str(order.get("order_id") or "").strip(),
                placed=placed.group(1) if placed else "",
            )
        )
    return working, True


def _in_time(started):
    """SUDARSHAN M6.9: whether Exit all may still send an exit (its reads are done)."""
    return time.monotonic() - started < exit_guard.EXIT_ALL_SENDS_FOR_S


def _listed(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# SUDARSHAN M6.9: how many positions an Exit all's answer names one by one; the rest are counted,
# so a Telegram message stays well under its 4096 characters. The "positions" list has them all.
_SAID_AT_MOST = 10


def _named(names):
    """Up to _SAID_AT_MOST names, then how many more."""
    if len(names) <= _SAID_AT_MOST:
        return _listed(names)
    return _listed([*names[:_SAID_AT_MOST], f"{len(names) - _SAID_AT_MOST} more"])


def _outcome(held, outcome, reason=None, orderids=None):
    """SUDARSHAN M6.9: what became of one position in an Exit all: "sent", "not_confirmed" (it
    may have gone) or "not_sent" (nothing went for it), with its own reason or orders."""
    exchange, symbol, product = held
    entry = {"exchange": exchange, "symbol": symbol, "product": product, "outcome": outcome}
    if reason:
        entry["reason"] = reason
    if orderids:
        entry["orderids"] = list(orderids)
    return entry


_ERROR_CODE = re.compile(r"\b[A-Z]{3,}\d{3,}\s*:\s*")


def _refusal_words(response):
    """SUDARSHAN M6.9: Upstox's own words for a refusal, without its error code ("UDAPI100050: ")
    that a trader cannot act on; empty when it said none."""
    said = str((response or {}).get("message") or "")
    return " ".join(_ERROR_CODE.sub("", said).split())


def _exit_outcome(held, answer, res, response, orderid):
    """SUDARSHAN M6.9: one sent exit's outcome, from its own answer (``_exit_answer``)."""
    if answer == "sent":
        return _outcome(held, "sent", orderids=placed_order_ids(response, orderid))
    if answer == "unknown":
        return _outcome(held, "not_confirmed", EXIT_NOT_CONFIRMED)
    if isinstance(res, BusyResponse):
        why = (
            "Upstox allows only a limited number of orders per minute and its turn was too far "
            "away, so its exit was not sent. Exit it again."
        )
    elif isinstance(res, risk_gate.RefusedResponse):
        # SUDARSHAN M5.13: the risk gate refused it, in its own sentence; Upstox never saw it.
        why = _refusal_words(response) or "The risk guard refused its exit."
    else:
        said = _refusal_words(response)
        why = f"Upstox refused its exit: {said}" if said else "Upstox refused its exit."
    # SUDARSHAN M5.13 (GA1.3): an exit that was sent for and refused leaves the position open
    # with no order working on it; the kill switch's stop warning counts it by this mark.
    return {**_outcome(held, "not_sent", why), "refused": True}


def _late_words(names):
    """SUDARSHAN M6.9 (N7): the sentence for the exits Exit all had no time left to send. It
    names no cause: the wait may be Upstox's, or SUDARSHAN's own order pacer behind other orders."""
    them = "it" if len(names) == 1 else "them"
    return (
        f"Exit all ran out of its {exit_guard.EXIT_ALL_SENDS_FOR_S:g} seconds before it could send "
        f"an exit for {_named(names)}, so nothing was sent for {them}. Check Positions, then send "
        "Exit all again."
    )


def _close_all_summary(counts, unmatched, busy, reason, skipped=(), late=(), positions=()):
    """SUDARSHAN M6.9: Exit all's answer when not every exit was placed with an order id.

    ``skipped`` holds a sentence for each busy position it sent nothing for, ``late`` the
    positions it had no time left for, and ``positions`` is what became of each position
    (``_outcome``), carried whole while the message names at most _SAID_AT_MOST.
    """
    sent, refused, unknown = counts["sent"], counts["refused"], counts["unknown"]
    if busy and busy == refused and not unknown and not unmatched and not skipped and not late:
        # Only the order window refused (gthread only): its own sentence, as before.
        body = {
            "status": "error",
            "message": (
                f"{refused} of {sent + refused} open positions were not squared off, because "
                "Upstox allows only a limited number of orders per minute and their "
                "turn was too far away. Check your positions and square off the rest "
                "again."
            ),
        }
        if sent:
            body["not_confirmed"] = True
        if positions:
            body["positions"] = list(positions)
        return body, 429
    parts = []
    if sent:
        parts.append(_counted(sent, "was sent", "were sent"))
    if refused:
        parts.append(
            _counted(refused, "was refused", "were refused") + (f" ({reason})" if reason else "")
        )
    if unmatched:
        parts.append(
            _counted(
                unmatched,
                "could not be sent, its contract not found",
                "could not be sent, their contracts not found",
            )
        )
    if unknown:
        parts.append(
            _counted(
                unknown,
                "is not confirmed and may have gone through",
                "are not confirmed and may have gone through",
            )
        )
    if skipped:
        parts.append(_counted(len(skipped), "was not sent", "were not sent"))
    if late:
        parts.append(_counted(len(late), "was not sent in time", "were not sent in time"))
    total = sent + refused + unknown + unmatched + len(skipped) + len(late)
    said = list(dict.fromkeys(skipped))  # E61: a contract held in two products says it once
    words = [
        f"Exit all did not close every position. Of {_counted(total, 'exit', 'exits')}, "
        f"{_listed(parts)}.",
        *said[:_SAID_AT_MOST],
    ]
    if len(said) > _SAID_AT_MOST:
        more = _counted(len(said) - _SAID_AT_MOST, "more position was", "more positions were")
        words.append(f"{more} not sent either. Check Positions.")
    if late:
        words.append(_late_words([exit_guard.trader_name(position) for position in late]))
    if refused or unmatched or unknown:
        words.append("Check Positions and Orders before sending again.")
    body = {"status": "error", "message": " ".join(words)}
    if sent or unknown:
        body["not_confirmed"] = True
    if positions:
        body["positions"] = list(positions)
    if unknown:
        return body, 502
    if refused or unmatched:
        return body, 429 if busy and busy == refused else 400
    return body, 409  # only busy positions and late ones: nothing refused, nothing unknown


#: SUDARSHAN M6.9 (Y3): marks a positions row Exit all made up for an instrument and product the
#: order book shows held and Upstox's positions do not list yet. Never leaves this module.
_UNLISTED = "sudarshan_unlisted"


def _unlisted_positions(rows, orders):
    """SUDARSHAN M6.9 (Y3): the positions the order book shows traded today and held, which
    Upstox's positions do not list yet (bought a second ago), each as a row of the shape Exit all
    exits from, with the quantity held, so they are exited as every listed position is: the
    product from the order rows, the size from what the fills leave held in it
    (``sudarshan.books.fills``), and the symbol looked up from the token in the loop. One whose
    size cannot be worked out is left out with its sentence, never counted as closed. A CNC net
    sale is a sale from holdings, not an open position. An unlisted product of an instrument that
    has a row in another product is named and not sent (V1): a conversion in Upstox's app whose
    new row is not shown yet cannot be told from a fresh position, and an exit sent in the old
    product would open the opposite position. One with no row in any product and a fill older
    than Upstox takes to list a trade is named and not sent either (v0.27.0): the row is missing,
    not late, and today's orders cannot say what was carried from yesterday."""
    candidates, skipped, outcomes = [], [], []
    listed_in = {}  # token -> the products (as the app writes them) Upstox's positions list
    for row in rows or ():
        if isinstance(row, dict) and str(row.get("instrument_token") or "").strip():
            token = str(row["instrument_token"]).strip()
            letter = str(row.get("product") or "").strip().upper()
            product = reverse_map_product_type(str(row.get("exchange") or ""), letter) or letter
            listed_in.setdefault(token, []).append(product)
    now = _epoch()  # SUDARSHAN v0.27.0: no row at all is sized only from fresh fills
    for exchange, raw_name, token, letter, held_now in fills.unlisted_nets(rows, orders, now):
        product = reverse_map_product_type(exchange, letter)
        if held_now is not None and held_now < 0 and product == "CNC":
            continue
        row = {
            "instrument_token": token,
            "exchange": exchange,
            "product": letter,
            "tradingsymbol": raw_name,
            "quantity": 0,
            _UNLISTED: True,
        }
        if held_now is None or not product or token in listed_in:
            # SUDARSHAN M6.9 (Z3): named as every other exit sentence names it, from the
            # OpenAlgo symbol; Upstox's own trading symbol only when the lookup finds nothing.
            name = get_symbol(token, exchange) or raw_name
            held = exit_guard.position_of(exchange, name, product or letter)
            if held_now is not None and product and token in listed_in:
                why = exit_guard.unlisted_in_another_product(held, listed_in[token])
                logger.warning(f"Exit all sent no exit for {name}: unlisted as {product}, listed")
            elif fills.row_overdue(rows, orders, token, now):
                # SUDARSHAN v0.27.0: filled today, and still no row after the time Upstox takes
                # to list a trade: what was carried from yesterday is in no book, and an exit
                # sized from today's orders alone can open a position. Named, never sent.
                why = exit_guard.row_missing(held, "exit_all")
                logger.warning(f"Exit all sent no exit for {name}: no positions row, fills old")
            else:
                why = exit_guard.unlisted_not_sized(held)
                logger.warning(f"Exit all sent no exit for {name}: unlisted, and not sized")
            skipped.append(why)
            outcomes.append(_outcome(held, "not_sent", why))
            continue
        candidates.append((row, held_now))
    return candidates, skipped, outcomes


def _turn(candidate):
    """
    SUDARSHAN M6.9 (E44): the turn of one position in Exit all: 0 for a sold one, then 1.

    By what the order book says is held, else by the row. A row that is no row comes last, so it
    never stops the exits of the others.
    """
    row, held = candidate
    if not isinstance(row, dict):
        return 2
    return 0 if (_shown(row.get("quantity")) if held is None else held) < 0 else 1


@risk_gate.handing_order_rows  # SUDARSHAN M5.13: its order book read serves the gate's judging
def close_all_positions(current_api_key, auth):
    """
    Closes all open positions.
    """
    logger.debug("Attempting to close all open positions.")
    # SUDARSHAN M6.9: every exit is decided on this Exit all's own reads. A busy position (an
    # exit for it being placed or placed lately, sudarshan/books/exit_guard.py, or an order on
    # its closing side still working) is not sent, and says why; the rest are sent at once, and
    # no exit is sent after exit_guard.EXIT_ALL_SENDS_FOR_S from the end of the reads.
    busy = exit_guard.busy_positions("live")  # nothing new starts while the book is held
    counts = {"sent": 0, "refused": 0, "unknown": 0}  # SUDARSHAN M6.9
    sending = None  # SUDARSHAN M6.9: the position whose exit is being sent, until answered
    try:
        positions_response = get_positions(auth)
        # SUDARSHAN M6.9: a read that failed is not an empty book, and nothing was sent.
        if positions_response.get("status") != "success":
            logger.error(f"Close all: positions could not be read: {positions_response}")
            return {"status": "error", "message": _CLOSE_ALL_NOT_READ}, 424
        listed_rows = positions_response.get("data") or []

        refused = 0
        attempted = 0
        unmatched = 0  # SUDARSHAN M6.9
        reason = ""  # SUDARSHAN M6.9: the first refusal's own words
        skipped = []  # SUDARSHAN M6.9: why each busy position was not sent, in its own sentence
        late = []  # SUDARSHAN M6.9: the positions no time was left for
        noted_here = set()  # SUDARSHAN M6.9: positions whose exit this call has noted
        outcomes = []  # SUDARSHAN M6.9: what became of each position, for the phone and the API
        # SUDARSHAN M6.9: the order book, read once and after the positions, tells what each
        # position really holds (sudarshan/books/fills.py) and which orders are still working.
        orders = _read_order_rows(auth, exit_guard.EXIT_ALL_ORDERS_READ_S)
        if orders is None and not any(
            _shown(row.get("quantity")) and not _sale_from_holdings(row) for row in listed_rows
        ):
            # SUDARSHAN M6.9 (Y3, R2): a book that shows nothing open (empty, or only closed
            # positions at 0, or sales from holdings, which are not positions) may be one that has
            # not caught up with a position opened or re-entered a moment ago, and only the order
            # book could say. With it unread, every row would read as nothing held and Exit all
            # would answer success over a position it never saw: the one answer a trader must
            # never get.
            return {"status": "error", "message": _CLOSE_ALL_EMPTY_NOT_CHECKED}, 424
        working, _read = _working_exits(orders)
        statuses = _order_statuses(orders)
        # SUDARSHAN M6.9: the time for sending starts now, so a slow read never uses it up.
        started = time.monotonic()
        # SUDARSHAN M6.9: each row corrected with the other products of its instrument.
        held_rows = fills.held_each(listed_rows, orders)
        candidates = list(zip(listed_rows, held_rows, strict=True))
        # SUDARSHAN M6.9 (Y3): a position the order book shows traded today and held, which
        # Upstox's positions do not list yet, is exited too, from its fills, through the same
        # claim, hold, working-order check and time limit as every other.
        unlisted, left_out, left_outcomes = _unlisted_positions(listed_rows, orders)
        candidates.extend(unlisted)
        skipped.extend(left_out)
        outcomes.extend(left_outcomes)
        if not candidates and not skipped:
            logger.debug("No open positions found to close.")
            return {"message": "No Open Positions Found"}, 200
        # SUDARSHAN M6.9 (E44): the exit of what was sold goes first. Were the bought leg of a
        # spread sold before it, the sold one would stand uncovered for that moment, and Upstox
        # may refuse that sale for the margin it then asks. Within a side the order is Upstox's.
        candidates.sort(key=_turn)
        for position, held_now in candidates:
            shown = _shown(position.get("quantity", 0))
            if shown == 0 and held_now is None and orders is None:
                # Nothing held, as far as the books say, and the order book did not say: with
                # it unread, a row that shows a quantity carries the sentence for the whole
                # answer (and when none does, the answer above said the book was not checked).
                # SUDARSHAN E61: with it read, such a row traded today and could not be sized:
                # it is named below as not worked out, never passed over as nothing open.
                continue
            # A row at 0 whose corrected figure is 0 too is passed over below, once the hold of
            # an exit for it, if one is open, has been asked (E3).
            symbol = (
                get_symbol(position["instrument_token"], position["exchange"])
                if position.get("instrument_token")
                else None
            )
            product = reverse_map_product_type(position["exchange"], position["product"])

            if position.get(_UNLISTED) and (not symbol or not product):
                # SUDARSHAN M6.9 (Y3): with no row, the contract or the product could not be
                # worked out from the order rows: left out, with its sentence, never "closed".
                held = exit_guard.position_of(
                    position["exchange"], symbol or position["tradingsymbol"], product or ""
                )
                why = exit_guard.unlisted_not_sized(held)
                logger.warning(f"Exit all sent no exit for {position['tradingsymbol']}: unlisted")
                skipped.append(why)
                outcomes.append(_outcome(held, "not_sent", why))
                continue
            if not symbol:
                if shown == 0 and held_now == 0:
                    continue  # nothing held, as far as the books say
                logger.warning(
                    f"Could not find symbol for instrument token {position.get('instrument_token')}. Skipping position."
                )
                unmatched += 1  # SUDARSHAN M6.9: not sent, so not squared off
                continue

            held = exit_guard.position_of(position["exchange"], symbol, product)
            if product == "CNC" and (shown if held_now is None else held_now) < 0:
                # SUDARSHAN M6.9 (L1): a CNC net sale is a sale from holdings, not a position
                # to buy back, as the unlisted path already has it. Only an equity delivery row
                # (NSE, BSE) reads as CNC: Upstox writes D for NRML too, and an F&O NRML short
                # is closed as every position is. With the order book unread the row's own sign
                # says it (LOW-E): never told to be closed from the Upstox app.
                logger.debug(f"Exit all: {symbol} is a sale from holdings, not a position")
                continue
            # SUDARSHAN M6.9: a busy position is not sent, and neither is any once time is up.
            # A hold this very call made does not count against a later row of the same name.
            # Busy is said before not-sized: the position is on its way out whatever it holds.
            # Asked before a flat row is passed over (E3): a reversal whose market order filled
            # the position's size and rests for the other side leaves the corrected figure at 0
            # while its hold is open and its order still works, and "All Open Positions
            # SquaredOff" over it would be answered as the rest fills into a short.
            why = busy.get(held) or (
                None
                if held in noted_here
                else exit_guard.hold_verdict(
                    "live", position["exchange"], symbol, product, statuses
                )
            )
            if held_now == 0:
                if why is None:
                    logger.debug(f"Exit all: {symbol} is closed already, as the order book shows")
                    continue
                logger.warning(f"Exit all sent no exit for {symbol}: flat, and its exit is busy")
                skipped.append(why)
                outcomes.append(_outcome(held, "not_sent", why))
                continue
            if why is None and held_now is None:
                # The order book could not be read, or does not add up with the rows: what is
                # held cannot be confirmed, so nothing is sent for it.
                why = exit_guard.exit_not_sized(held, orders is not None)
                logger.warning(f"Exit all sent no exit for {symbol}: the quantity is not confirmed")
            if why is not None and held_now is None:
                skipped.append(why)
                outcomes.append(_outcome(held, "not_sent", why))
                continue
            action = "SELL" if held_now > 0 else "BUY"
            quantity = abs(held_now)
            place_order_payload = {
                "apikey": current_api_key,
                "strategy": "Squareoff",
                "symbol": symbol,
                "action": action,
                "exchange": position["exchange"],
                "pricetype": "MARKET",
                "product": product,
                "quantity": str(quantity),
            }
            logger.debug(f"Closing position with payload: {place_order_payload}")
            closing = (
                str(position.get("instrument_token") or ""),
                str(position.get("product") or "").upper(),
                action,
            )
            if why is None and closing in working:
                why = exit_guard.order_working(held, working[closing], quantity)
            if why is not None:
                logger.warning(f"Exit all sent no exit for {symbol}: it is busy")
                skipped.append(why)
                outcomes.append(_outcome(held, "not_sent", why))
                continue
            if not _in_time(started):
                late.append(held)
                outcomes.append(
                    _outcome(held, "not_sent", _late_words([exit_guard.trader_name(held)]))
                )
                continue
            sending = [position["exchange"], symbol, product]
            # SUDARSHAN M6.9: the pacer's wait is part of the time, so the budget is asked again
            # when this exit's turn comes: past it, nothing is sent (it never left for Upstox).
            ran_out = []
            deadline = SEND_DEADLINE.set(
                (
                    started + exit_guard.EXIT_ALL_SENDS_FOR_S,
                    _late_words([exit_guard.trader_name(held)]),
                    ran_out,
                )
            )
            try:
                res, api_response, orderid = place_order_api(place_order_payload, auth)
            finally:
                SEND_DEADLINE.reset(deadline)
            if ran_out:
                sending = None
                late.append(held)
                outcomes.append(
                    _outcome(held, "not_sent", _late_words([exit_guard.trader_name(held)]))
                )
                continue
            attempted += 1
            if isinstance(res, BusyResponse):
                refused += 1
            logger.debug(f"Close position response for {symbol}: {api_response}")
            # SUDARSHAN M6.9: count what this exit's own answer says.
            answer = _exit_answer(res, orderid)
            counts[answer] += 1
            if answer != "refused":
                # SUDARSHAN M6.9: busy for every exit that follows, until the book shows it.
                exit_guard.exit_placed(
                    "live", *sending, _named_orders((res, api_response, orderid))
                )
                noted_here.add(held)
            sending = None
            if answer == "refused" and not reason and not isinstance(res, BusyResponse):
                reason = _refusal_words(api_response)
            outcomes.append(_exit_outcome(held, answer, res, api_response, orderid))

        # Only under the gthread worker does the order window refuse a square-off
        # whose turn is too far away instead of sending it late (BusyResponse).
        # SUDARSHAN M6.9: reporting success when not every exit was placed would leave
        # those positions unwatched, whatever refused them.
        if counts["sent"] < attempted or unmatched or skipped or late:
            return _close_all_summary(counts, unmatched, refused, reason, skipped, late, outcomes)

        if not outcomes:  # SUDARSHAN E61: every row was flat already, so no exit went
            return {"message": "No Open Positions Found"}, 200
        logger.debug("Successfully initiated closing of all open positions.")
        done = {"status": "success", "message": "All Open Positions SquaredOff"}
        if outcomes:  # SUDARSHAN M6.9: each position's own orders, for the phone's hold
            done["positions"] = outcomes
        return done, 200

    except BrokerBusyError:
        # The positions read was refused (gthread only). The service answers
        # with the busy sentence; a generic failure would hide why.
        raise
    except Exception:
        logger.exception("An error occurred while closing all positions.")
        if sending is not None:  # SUDARSHAN M6.9: it broke while that exit was being sent
            exit_guard.exit_placed("live", *sending)
        # SUDARSHAN M6.9: it broke after some exits went: they may have gone through.
        if sum(counts.values()):
            return {
                "status": "error",
                "message": (
                    "Exit all broke off before every position was closed: some exits may have "
                    "gone through. Check Positions and Orders before sending again."
                ),
                "not_confirmed": True,
            }, 500
        return {"status": "error", "message": "Failed to close all positions"}, 500


def cancel_order(orderid, auth, keep_words=False):
    """
    Cancels a specific order by its ID.

    SUDARSHAN v0.25.0: ``keep_words`` (only Cancel all passes it, with its switch on) keeps
    Upstox's own words for a refusal under ``upstox_words``, empty when it gave none; the request
    and the rest of the answer are the same.
    """
    # SUDARSHAN M6.9 (v0.26.0): inside ``cancels_within`` it waits its share of their time, and
    # sends nothing once that is over. Anywhere else (None) it waits as it did.
    limit = cancel_limit()
    if limit == 0:
        return dict(CANCEL_NOT_REACHED), 429
    logger.debug(f"Attempting to cancel order ID: {orderid}")
    try:
        response_data = get_api_response(
            f"/v3/order/cancel?order_id={orderid}",
            auth,
            method="DELETE",
            base_url=UPSTOX_HFT_BASE_URL,
            **({"timeout": limit} if limit else {}),  # SUDARSHAN M6.9
        )

        if response_data.get("status") == "success":
            canceled_id = _extract_order_id(response_data.get("data"))
            logger.debug(f"Successfully canceled order ID: {canceled_id}")
            risk_gate.cancelled(orderid)  # SUDARSHAN M5.13: its claims end with it
            return {"status": "success", "orderid": canceled_id}, 200
        elif response_data.get("not_confirmed"):
            # SUDARSHAN M6.9: no usable answer (a timeout, a dropped connection, an Upstox
            # 5xx) may still have cancelled it, so it is not a refusal.
            logger.error(f"Cancel of order {orderid} not confirmed: {response_data}")
            return {"status": "error", "message": _CANCEL_NOT_CONFIRMED, "not_confirmed": True}, 502
        else:
            # SUDARSHAN M6.9 (v0.26.0): Upstox's own words, which its error body carries under
            # `errors` with no top-level message: a refused cancel said only that it failed.
            error_msg = _upstox_words(response_data) or "Failed to cancel order"
            logger.error(
                f"Failed to cancel order {orderid}: {error_msg} | Response: {response_data}"
            )
            refused = {"status": "error", "message": error_msg}
            if keep_words:  # SUDARSHAN v0.25.0: Upstox's error body has no top-level message
                refused["upstox_words"] = _upstox_words(response_data)
            return refused, 400

    except SendWithdrawn:  # SUDARSHAN M6.9: its turn at the pacer came after the time was over
        return dict(CANCEL_NOT_REACHED), 429
    except BrokerBusyError as exc:
        return {"status": "error", "message": str(exc)}, 429
    except Exception:
        logger.exception(f"Unexpected error canceling order {orderid}")
        # SUDARSHAN M6.9: it broke after the cancel went.
        return {"status": "error", "message": _CANCEL_NOT_CONFIRMED, "not_confirmed": True}, 500


def _as_it_became(change):
    """SUDARSHAN E67: a change of a stop that has triggered is judged and sent as a change of the
    order it became. The app reads it as a stop still, so that is what a page or a script asks for;
    asked of Upstox as a stop anew, its trigger lies behind the price, and the change is refused
    just when the owner moves the limit after a price that ran past it."""

    @wraps(change)
    def changed(data, auth, *args, **kwargs):
        kind = became(data.get("orderid"))
        if kind and str(data.get("pricetype") or "").upper() in ("SL", "SL-M"):
            data = {**data, "pricetype": kind, "trigger_price": 0}
        return change(data, auth, *args, **kwargs)

    return changed


@_as_it_became  # SUDARSHAN E67: before the gate, which judges what is sent
@risk_gate.upstox_modify  # SUDARSHAN M5.13: new risk refused while the kill switch is on
def modify_order(data, auth):
    """
    Modifies an existing order.
    """
    logger.debug(f"Attempting to modify order with data: {data}")
    try:
        transformed_order_data = transform_modify_order_data(data)
        payload = json.dumps(transformed_order_data)
        logger.debug(f"Modify order payload: {payload}")

        response_data = get_api_response(
            "/v3/order/modify",
            auth,
            method="PUT",
            payload=payload,
            base_url=UPSTOX_HFT_BASE_URL,
        )

        if response_data.get("status") == "success":
            modified_id = _extract_order_id(response_data.get("data"))
            logger.debug(f"Successfully modified order. New Order ID: {modified_id}")
            return {"status": "success", "orderid": modified_id}, 200
        elif response_data.get("not_confirmed"):
            # SUDARSHAN M6.9 (v0.22.0): no usable answer (a timeout, a dropped connection, an
            # Upstox 5xx) may still have modified it, so it is not a refusal, as for a cancel.
            logger.error(f"Modify of order {data.get('orderid')} not confirmed: {response_data}")
            return {"status": "error", "message": _MODIFY_NOT_CONFIRMED, "not_confirmed": True}, 502
        else:
            # SUDARSHAN M6.9 (v0.26.0): Upstox's own words, as for a cancel.
            error_msg = _upstox_words(response_data) or "Failed to modify order"
            logger.error(f"Failed to modify order: {error_msg} | Response: {response_data}")
            return {"status": "error", "message": error_msg}, 400

    except SendWithdrawn as exc:  # SUDARSHAN M5.13
        return risk_gate.withdrawn_body(exc.text)
    except BrokerBusyError as exc:
        return {"status": "error", "message": str(exc)}, 429
    except Exception as e:
        logger.exception("Unexpected error modifying order")
        return {"status": "error", "message": str(e)}, 500


#: Upstox's cancel of every open order is cut off after this long: it runs when Upstox is
#: struggling (its order book could not be read), and a cut counts as not confirmed.
MULTI_CANCEL_LIMIT_S = 10.0


def _summary_count(summary, name):
    """One whole number of Upstox's cancel summary, or None when it is missing or not one."""
    if not isinstance(summary, dict) or isinstance(summary.get(name), bool):
        return None
    try:
        value = float(summary.get(name))
    except (TypeError, ValueError):
        return None
    return int(value) if value == int(value) and value >= 0 else None


def cancel_every_open_order_detail(auth):
    """SUDARSHAN M5.13: Upstox's own cancel of every open order, which needs no read of the
    order book (the kill switch's way when the book cannot be read).

    Upstox cancels at most 10 orders per request (UDAPI1110 above that, which is not done), and
    answers a mix as 207 ``partial_success``. It counts as done only when its summary proves
    every order went: ``error`` is 0 and ``success`` equals ``total``.

    Returns:
        ``{"cancelled": bool, "not_confirmed": bool, "ids": [...], "done": n, "total": n,
        "nothing_open": bool}``: ``cancelled`` only when every order went; ``not_confirmed``
        when the answer cannot say (a timeout, an Upstox 5xx, a success that proves nothing),
        for the cancel may still have gone; ``ids`` are the orders Upstox says it cancelled,
        ``done`` and ``total`` its summary's counts when it gave them (else None);
        ``nothing_open`` when Upstox answered that no order was open or pending (its error
        UDAPI1109), which is every order cancelled and not a failure.
    """
    result = {
        "cancelled": False,
        "not_confirmed": False,
        "ids": [],
        "done": None,
        "total": None,
        "nothing_open": False,
    }
    try:
        answer = get_api_response(
            "/v2/order/multi/cancel", auth, method="DELETE", timeout=MULTI_CANCEL_LIMIT_S
        )
    except BrokerBusyError:
        return result  # refused by the pacer before anything was sent
    except Exception:
        logger.exception("Unexpected error cancelling every open order")
        return {**result, "not_confirmed": True}
    if not isinstance(answer, dict):
        return {**result, "not_confirmed": True}
    if _says_nothing_open(answer):
        return {**result, "cancelled": True, "nothing_open": True, "done": 0, "total": 0}
    data = answer.get("data")
    named = data.get("order_ids") if isinstance(data, dict) else None
    result["ids"] = [str(each) for each in named] if isinstance(named, (list, tuple)) else []
    summary = answer.get("summary")
    total, done, failed = (_summary_count(summary, key) for key in ("total", "success", "error"))
    result["done"], result["total"] = done, total
    status = answer.get("status")
    if status == "success":
        proven = failed == 0 and total is not None and done == total
        result["cancelled"] = proven
        result["not_confirmed"] = not proven  # a success that proves nothing may still have gone
    elif status == "partial_success":
        pass  # some went and some did not: known, not "not confirmed"
    else:
        result["ids"] = []
        result["not_confirmed"] = bool(answer.get("not_confirmed"))
    return result


#: Upstox's answer to a cancel of every open order when none is open or pending.
_NOTHING_OPEN_CODE = "UDAPI1109"


def _says_nothing_open(answer):
    """SUDARSHAN M5.13: whether an Upstox error body says, and says only, UDAPI1109 ("No open or
    pending orders available"): nothing to cancel, which is not a failure. An answer with data,
    one not confirmed (a 5xx), or one that names any other error beside it keeps its meaning."""
    if answer.get("status") != "error" or answer.get("data") or answer.get("not_confirmed"):
        return False
    errors = answer.get("errors")
    if not isinstance(errors, list) or not errors:
        return False
    return all(
        isinstance(error, dict)
        and str(error.get("errorCode") or error.get("error_code") or "").strip().upper()
        == _NOTHING_OPEN_CODE
        for error in errors
    )


def cancel_every_open_order_api(auth):
    """SUDARSHAN M5.13: ``(cancelled, not_confirmed)`` of ``cancel_every_open_order_detail``."""
    result = cancel_every_open_order_detail(auth)
    return result["cancelled"], result["not_confirmed"]


def _shown_open(order):
    """SUDARSHAN v0.25.0: whether the order book shows this Upstox row as open (working), by the
    mapping's own statuses (broker/upstox/mapping/order_data._OPEN_STATUSES), never a copy."""
    return normalize_order_status(order.get("status")) == "open"


def _upstox_words(body):
    """SUDARSHAN v0.25.0: Upstox's own words in an error body, without its error codes. Its
    ``errors`` carry them, with no top-level message (``_extract_error``); empty when it gave none."""
    if not isinstance(body, dict):
        return ""
    errors = body.get("errors")
    said = [
        str(error["message"])
        for error in (errors if isinstance(errors, list) else [])
        if isinstance(error, dict) and error.get("message")
    ]
    if not said and body.get("message"):
        said = [str(body["message"])]
    return " ".join(_ERROR_CODE.sub("", "; ".join(said)).split())


#: SUDARSHAN v0.25.0: the words for a cancel Upstox refused without saying why.
CANCEL_REFUSED_NO_REASON = "Upstox refused this cancel and gave no reason."


def _cancel_refused_words(answer):
    """SUDARSHAN v0.25.0: why one of Cancel all's cancels was not done, in words a trader reads:
    Upstox's own for its refusal, or the order pacer's sentence for one never sent (its 429)."""
    answer = answer if isinstance(answer, dict) else {}
    said = answer["upstox_words"] if "upstox_words" in answer else _refusal_words(answer)
    return said or CANCEL_REFUSED_NO_REASON


def _open_once(rows):
    """SUDARSHAN M6.9 (v0.26.0): the orders the order list shows open, each once by its id:
    ``[(order id, row), ...]``. An order listed twice gets one cancel, and one any row shows
    complete, cancelled or rejected has ended, whatever another row of it says."""
    rows = [row for row in rows if isinstance(row, dict) and row.get("order_id")]
    ended = {
        str(row["order_id"])
        for row in rows
        if normalize_order_status(row.get("status")) in _FINAL_ORDER_STATUSES
    }
    orders = {}
    for row in rows:
        if _shown_open(row) and str(row["order_id"]) not in ended:
            orders.setdefault(str(row["order_id"]), row)
    return list(orders.items())


#: SUDARSHAN M6.9 (v0.26.0): how many orders Cancel all's note names; the rest are counted.
_CANCELS_NAMED_AT_MOST = 5


def _order_in_words(row):
    """SUDARSHAN M6.9 (v0.26.0): "BUY 65 NIFTY 25900 CE", an order as Cancel all's note names it."""
    exchange, symbol = str(row.get("exchange") or ""), None
    try:
        symbol = get_symbol(row.get("instrument_token"), exchange)
    except Exception:  # the cancels have gone: their answer is never lost for a name
        logger.exception("Cancel all: an order's symbol could not be looked up")
    name = exit_guard.trader_name(
        exit_guard.position_of(exchange, symbol or row.get("tradingsymbol"), "")
    )
    quantity = _count(row.get("pending_quantity")) or _count(row.get("quantity"))
    side = str(row.get("transaction_type") or "").upper()
    return " ".join(str(part) for part in (side, quantity, name) if part)


def _not_reached_note(orders):
    """SUDARSHAN M6.9 (v0.26.0): the orders Cancel all had no time to cancel, by name, and what to
    do. It names no cause: the wait may be Upstox's or the order pacer's."""
    names = [_order_in_words(row) for _orderid, row in orders[:_CANCELS_NAMED_AT_MOST]]
    if len(orders) > len(names):
        names.append(f"{len(orders) - len(names)} more")
    one = len(orders) == 1
    return (
        "Cancel all ran out of time before it reached "
        f"{_counted(len(orders), 'working order', 'working orders')}, so "
        f"{'it is' if one else 'they are'} still open: {_listed(names)}. Cancel "
        f"{'it' if one else 'them'} in Orders, or send Cancel all again."
    )


def _cancel_every_open(auth):
    """SUDARSHAN M6.9: Cancel all with SUDARSHAN_CANCEL_ALL_EVERY_OPEN on (v0.25.0): one cancel for
    every order the order list shows open, one after another through the paced single cancel, each
    order id once, all within ``CANCEL_ALL_FOR_S`` (v0.26.0).

    Answers as ``cancel_all_orders_api`` does. The fourth item, when there is something in it:
    ``refusals`` (why each refused cancel was not done, in Upstox's own words), and for the orders
    there was no time to send a cancel for, their ids (``skipped_orders``) and a sentence that
    names them (``note``).
    """
    held = _READ_LIMIT.get()
    limit = _READ_LIMIT.set(min(held, CANCEL_ALL_READ_S) if held else CANCEL_ALL_READ_S)
    try:
        book = get_order_book(auth)
    finally:
        _READ_LIMIT.reset(limit)
    if not isinstance(book, dict) or book.get("status") != "success":
        logger.error("Cancel all: the order book could not be read")
        return [], [], None  # not "no open orders": nothing was cancelled
    orders = _open_once(book.get("data") or [])
    if not orders:
        return [], []
    canceled, failed, not_confirmed, refusals, left = [], [], [], [], []
    with cancels_within(CANCEL_ALL_FOR_S):
        cancels_to_send(len(orders))
        for at, (orderid, _row) in enumerate(orders):
            answer, status = cancel_order(orderid, auth, keep_words=True)
            if status == 200:
                canceled.append(orderid)
            elif answer.get("not_reached"):
                left = orders[at:]
                break
            else:
                failed.append(orderid)
                if answer.get("not_confirmed"):  # no usable answer: it may still have gone
                    not_confirmed.append(orderid)
                else:
                    refusals.append({"orderid": orderid, "message": _cancel_refused_words(answer)})
    logger.debug(f"Cancel all: {len(canceled)} of {len(orders)}; {len(left)} not reached")
    told = {"refusals": refusals} if refusals else {}
    if left:
        logger.warning(f"Cancel all ran out of time with {len(left)} of {len(orders)} orders left")
        told["skipped_orders"] = [orderid for orderid, _row in left]
        told["note"] = _not_reached_note(left)
    return (canceled, failed, not_confirmed, told) if told else (canceled, failed, not_confirmed)


def cancel_all_orders_api(data, auth):
    """
    Cancels all open and trigger-pending orders.

    SUDARSHAN v0.25.0: with SUDARSHAN_CANCEL_ALL_EVERY_OPEN on (sudarshan/books/cancel_all_flag.py)
    it cancels every order the order book shows as open instead (``_cancel_every_open``). With it
    off, a fourth item names the orders the book shows as open that were sent no cancel, when
    there are any (read by services/cancel_all_order_service.py).
    """
    if cancel_all_flag.every_open():  # SUDARSHAN v0.25.0
        return _cancel_every_open(auth)
    logger.debug("Attempting to cancel all open orders.")
    try:
        order_book_response = get_order_book(auth)
        if order_book_response.get("status") != "success":
            logger.error(
                f"Failed to retrieve order book to cancel orders: {order_book_response.get('message')}"
            )
            # SUDARSHAN M6.9: None says the orders could not be read, which is not "no open
            # orders" (services/cancel_all_order_service.py answers that nothing was cancelled).
            return [], [], None

        orders_to_cancel = [
            order
            for order in order_book_response.get("data", [])
            if order.get("status") in ["open", "trigger pending"]
        ]
        # SUDARSHAN v0.25.0: the orders the order book shows as open that get no cancel here (an
        # after-market order, one being placed or changed), so the answer can say they still work.
        taken = {id(order) for order in orders_to_cancel}
        skipped = [
            str(order["order_id"])
            for order in order_book_response.get("data", [])
            if id(order) not in taken and order.get("order_id") and _shown_open(order)
        ]

        if not orders_to_cancel:
            logger.debug("No open orders to cancel.")
            if skipped:  # SUDARSHAN v0.25.0
                return [], [], [], {"skipped_orders": skipped}
            return [], []

        logger.debug(
            f"Found {len(orders_to_cancel)} orders to cancel: {[o['order_id'] for o in orders_to_cancel]}"
        )
        canceled_orders, failed_cancellations = [], []
        not_confirmed = []  # SUDARSHAN M6.9

        cancels_to_send(len(orders_to_cancel))  # SUDARSHAN M6.9: only the kill switch bounds them
        for order in orders_to_cancel:
            orderid = order["order_id"]
            cancel_response, status_code = cancel_order(orderid, auth)
            if status_code == 200:
                canceled_orders.append(orderid)
            else:
                failed_cancellations.append(orderid)
                # SUDARSHAN M6.9: a cancel with no usable answer may still have gone.
                if isinstance(cancel_response, dict) and cancel_response.get("not_confirmed"):
                    not_confirmed.append(orderid)

        logger.debug(
            f"Canceled {len(canceled_orders)} orders. Failed to cancel {len(failed_cancellations)} orders."
        )
        # SUDARSHAN M6.9: which of the failed ones are not confirmed rather than refused
        # (services/cancel_all_order_service.py reads a third list when a broker gives one).
        if skipped:  # SUDARSHAN v0.25.0: and a fourth item, only when there is something in it
            told = {"skipped_orders": skipped}
            return canceled_orders, failed_cancellations, not_confirmed, told
        return canceled_orders, failed_cancellations, not_confirmed

    except BrokerBusyError:
        # The order book read was refused (gthread only), so nothing was
        # cancelled. Returning two empty lists would report a successful
        # cancel-all while every open order is still working.
        raise
    except Exception:
        logger.exception("An error occurred while canceling all orders.")
        return [], []
