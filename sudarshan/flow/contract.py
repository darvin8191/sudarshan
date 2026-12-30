"""The names, limits, ops and words of order flow (D17). No I/O.

The service (``sudarshan-flow``), OpenAlgo's bridge (``blueprints/sudarshan_flow.py``) and the page
(``frontend/src/sudarshan/flow``) read this one contract. The page's copy is
``frontend/src/sudarshan/flow/contract.json``, written by ``python -m sudarshan.flow.gencontract``
and held to this file by a test.

An **instrument** is named by an id: ``NIFTY`` and ``BANKNIFTY`` are the near future of each, whichever
contract that is on the day asked about; every other is ``<exchange>:<symbol>`` as the app writes them
(``NFO:RELIANCE27JAN27FUT``, ``NSE:SBIN``).
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

SERVICE = "sudarshan-flow"
#: The name the price feed keeps for this service: its key file and its quota
#: (``sudarshan/feed/subscriptions.QUOTAS``, ``sudarshan-deploy`` FEED_CLIENTS).
FEED_CLIENT = SERVICE
PORT = 5590
STATE_DIR = "/var/lib/sudarshan-flow"
DB_FILENAME = "flow.db"
SWITCH_ENV = "SUDARSHAN_ORDER_FLOW"

API_PREFIX = "/sudarshan/flow/api"
PUSH_PATH = "/sudarshan/flow/internal/push"
OPS_PREFIX = "/v1/"
HEALTH_PATH = "/health"

PUSH_OP = "push"
EVENT_UPDATE = "sudarshan_flow_update"
PUSH_EVENTS = (EVENT_UPDATE,)
JOIN_EVENT = "sudarshan_flow_join"
ROOM = "sudarshan:flow:owner"

#: The near futures that are always counted, and how many instruments the owner may add.
NEAR = ("NIFTY", "BANKNIFTY")
MAX_ADDED = 8
#: Shares, futures and options of NSE and BSE: what the price feed is open for.
CASH = frozenset({"NSE", "BSE"})
DERIVATIVES = frozenset({"NFO", "BFO"})
EXCHANGES = CASH | DERIVATIVES
#: Trading days kept before today's.
KEEP_DAYS = 10
#: A page that is open holds its instrument this long; it asks again well before.
LEASE_S = 30
#: Pages that may hold an instrument at once (the app allows five signed-in devices).
MAX_SCREENS = 10
#: The forming bar goes to the page at most this often.
PUSH_EVERY_S = 0.5

#: Each door with its own key (``sudarshan/vault/keys.py``), principal and size limit.
PURPOSES = {"api": "sudarshan/flow/api/v1", "push": "sudarshan/flow/push/v1"}
PRINCIPALS = {"api": "owner", "push": SERVICE}
SEAL_LIMITS = {"api": 16 * 1024, "push": 128 * 1024}

#: What an instrument is doing now.
COUNTING = "counting"  # its session is on and pictures come
WAITING = "waiting"  # its session is on and no picture has come yet
NO_FEED = "no_feed"  # its session is on and the price feed is not connected to Upstox
BEFORE = "before"  # its session has not started today
CLOSED = "closed"  # its session is over, or there is none today
EXPIRED = "expired"  # the contract stopped trading
UNKNOWN = "unknown"  # not in today's list of instruments
REFUSED = "refused"  # the price feed would not follow it
STATES = (COUNTING, WAITING, NO_FEED, BEFORE, CLOSED, EXPIRED, UNKNOWN, REFUSED)

#: Why a stretch was not seen.
RESTART, FEED_DOWN, LET_GO = "restart", "feed", "let_go"
GAP_WHYS = (RESTART, FEED_DOWN, LET_GO)


class Op(NamedTuple):
    """One op of the service's local API and the page's route that carries it."""

    name: str
    method: str
    route: str
    cls: str
    #: A GET op's query fields: (name, "str" or "int").
    query: tuple[tuple[str, str], ...] = ()


OPS = (
    Op("instruments_get", "GET", "/instruments", "read"),
    Op("instruments_set", "PUT", "/instruments", "write"),
    Op("bars", "GET", "/bars", "read", (("id", "str"), ("day", "str"), ("after", "int"))),
    Op("watch", "POST", "/watch", "watch"),
)
LIMITS_PER_MIN = {"read": 120, "write": 30, "watch": 60}
TIMEOUTS_S = {"read": 5.0, "write": 6.0, "watch": 3.0}

ERROR_STATUS = {
    "bad_request": 400,
    "unauthorized": 401,
    "forbidden": 403,
    "not_found": 404,
    "version_conflict": 409,
    "refused": 422,
    "rate_limited": 429,
    "unavailable": 503,
    "not_confirmed": 504,
}

WORDS = {
    "off": "Order flow is switched off. Turn it on in Features.",
    "store_newer": "The order flow records were written by a newer release. Install that release "
    "again; nothing was changed.",
    "store_failed": "The order flow records could not be opened. Check that the server has free disk "
    "space.",
    "not_saved": "The list could not be saved. Nothing was changed; try again in a minute.",
    "not_answering": "The order flow service is not answering. Try again in a minute.",
    "failed": "Order flow could not do that just now. Try again in a minute.",
    "busy": "Order flow is busy. Wait a minute, then try again.",
    "bad_request": "That request could not be read. Open the page again, then repeat it.",
    "too_big": "That is too large for order flow. Send less at a time.",
    "unauthorized": "Your session has ended. Log in again.",
    "forbidden": "Only the account owner can use order flow.",
    "rate_limited": "Too many requests. Wait a minute, then try again.",
    "version_conflict": "The list was changed on another screen. Nothing was saved; look at it again.",
    "not_confirmed": "Not confirmed: open the page again to see whether the list was saved.",
    "held": "Another program on this server holds the order flow service's port, so nothing was sent "
    "to it. Stop that program, then restart sudarshan-flow.",
    "sealed": "The order flow service could not confirm that this request came from OpenAlgo. If "
    "OpenAlgo's .env was changed, restart sudarshan-flow.",
    # the list
    "index": "An index is not traded, so nobody buys or sells it. Add its future instead.",
    "exchange": "Order flow follows shares, futures and options of NSE and BSE.",
    "full": f"At most {MAX_ADDED} instruments can be added. Take one out first.",
    "twice": "This instrument is in the list already.",
    "near": "NIFTY's and BANKNIFTY's near futures are always here; they need not be added.",
    "not_listed": "This instrument is not in today's list of NSE and BSE instruments. If it has "
    "expired, choose another.",
    "no_master": "The list of instruments is not ready yet. Try again in a minute.",
    "not_followed": "This instrument is not in your order flow list. Add it first.",
    "no_day": "Nothing is kept for this day.",
}

#: OpenAlgo symbols: letters, digits and the few signs of NSE's own names (M&M, BAJAJ-AUTO).
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&_.-]{0,59}")
SCREEN = re.compile(r"[A-Za-z0-9_-]{8,40}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def id_of(symbol: str, exchange: str) -> str:
    return f"{exchange}:{symbol}"


def named(ident: Any) -> tuple[str, str] | None:
    """(symbol, exchange) of an added instrument's id; None for a near future or anything else."""
    if not isinstance(ident, str):
        return None
    exchange, sep, symbol = ident.partition(":")
    if not sep or exchange not in EXCHANGES or not SYMBOL.fullmatch(symbol):
        return None
    return symbol, exchange
