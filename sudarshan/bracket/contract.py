"""The names, limits and shapes both halves of the server watch read (M5.20). No I/O.

A **position** is named by its book (``live`` or ``sandbox``), exchange, symbol and product, as the
app writes them. One open record per position; the record is what the phone is shown.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

SERVICE = "sudarshan-bracket"
#: The name the feed keeps for this service: its key file and its quota of 50 keys
#: (``sudarshan/feed/subscriptions.QUOTAS``, ``sudarshan-deploy`` FEED_CLIENTS).
FEED_CLIENT = "sudarshan-protect"
PORT = 5587
STATE_DIR = "/var/lib/sudarshan-bracket"
DB_FILENAME = "bracket.db"

API_PREFIX = "/sudarshan/bracket/api"
INTERNAL_PREFIX = "/sudarshan/bracket/internal"
OPS_PREFIX = "/v1/"
HEALTH_PATH = "/health"

LIVE, SANDBOX = "live", "sandbox"
BOOKS = (LIVE, SANDBOX)
LONG, SHORT = "long", "short"

#: A record's life. ``exiting``: a claim is held (an exit was asked for and is not settled).
WATCHING, EXITING, ENDED = "watching", "exiting", "ended"
OPEN_STATES = (WATCHING, EXITING)
#: What fired. The trail moves the stop, so a stop it moved says ``trail``.
STOP, TARGET, TRAIL = "stop", "target", "trail"
LEGS = (STOP, TARGET, TRAIL)

#: Positions watched at once: under the feed's quota of 50 keys, with room for a claim that is
#: being replaced.
MAX_OPEN = 40
#: Shares and futures and options; nothing else is watched.
CASH = frozenset({"NSE", "BSE"})
DERIVATIVES = frozenset({"NFO", "BFO"})
EXCHANGES = CASH | DERIVATIVES
PRODUCTS = frozenset({"MIS", "NRML", "CNC"})

#: The two doors, each with its own key (``sudarshan/vault/keys.py``), principal and size limit.
API_PRINCIPAL = "owner"
INTERNAL_PRINCIPAL = SERVICE
SEAL_BYTES = 16 * 1024


class Op(NamedTuple):
    """One op of the service's local API and the page's route that carries it."""

    name: str
    method: str
    route: str
    cls: str


#: What the page asks (through OpenAlgo's bridge, ``API_PREFIX`` + route).
OPS = (
    Op("state", "GET", "/state", "read"),
    Op("set", "POST", "/watches", "write"),
    Op("change", "PATCH", "/watches/<int:ident>", "write"),
    Op("remove", "DELETE", "/watches/<int:ident>", "write"),
)
LIMITS_PER_MIN = {"read": 120, "write": 30}
#: What the service asks OpenAlgo (``INTERNAL_PREFIX`` + "/" + op).
INTERNAL_OPS = ("look", "exit", "ready")

#: How an exit request ended, in OpenAlgo's answer (``sender.exit_position``). ``SENT`` and
#: ``UNCONFIRMED`` keep the claim; every other one says nothing was sent and lets it go.
SENT = "sent"
UNCONFIRMED = "unconfirmed"
REFUSED = "refused"  # Upstox, the sandbox or the risk guard said no
BUSY = "busy"  # another exit of the position is being placed or still works
OWN_ORDER = "own_order"  # the owner's own closing order is the exit: triggered or reached
OWN_RESTS = "own_rests"  # the owner's own closing order could not be cancelled and still rests
UNSIZED = "unsized"  # the books cannot say how much is held
FLAT = "flat"  # nothing held any more
REVERSED = "reversed"  # held the other way now
ELSEWHERE = "elsewhere"  # held in another product now (converted)
LOGIN = "login"  # no Upstox login to send with
OFF = "off"  # the setting does not cover this book
UNREACHABLE = "unreachable"  # OpenAlgo took no request (the service's own verdict)
OUTCOMES = (SENT, UNCONFIRMED, REFUSED, BUSY, OWN_ORDER, OWN_RESTS, UNSIZED, FLAT, REVERSED,
            ELSEWHERE,
            LOGIN, OFF, UNREACHABLE)  # fmt: skip

#: Why a record ended.
DONE = "done"  # the server's exit closed it
CLOSED = "closed"  # closed elsewhere (P4)
EXPIRED = "expired"  # the contract stopped trading (T4)
DELIVERED = "delivered"  # shares bought for delivery, at the close (T5)
REMOVED = "removed"  # by the owner
END_CODES = (DONE, CLOSED, REVERSED, ELSEWHERE, EXPIRED, DELIVERED, REMOVED, OFF)

ERROR_STATUS = {
    "bad_request": 400,
    "unauthorized": 401,
    "forbidden": 403,
    "not_found": 404,
    "conflict": 409,
    "refused": 422,
    "rate_limited": 429,
    "unavailable": 503,
    "not_confirmed": 504,
}


def position_key(book: str, exchange: str, symbol: str, product: str) -> tuple[str, str, str, str]:
    """A position's name, however its caller spelled it."""
    word = lambda value: str(value or "").strip().upper()  # noqa: E731
    return (str(book or "").strip().lower(), word(exchange), word(symbol), word(product))


def closing_side(side: str) -> str:
    """The order side that closes a position held ``side``. Strict: a record that lost its side
    is refused, never read as a short (services/strategy_module/risk_adapter.py, ``_side``)."""
    if side == LONG:
        return "SELL"
    if side == SHORT:
        return "BUY"
    raise ValueError(f"a position is long or short, not {side!r}")


#: An order's id as OpenAlgo names it, and how many one exit may name (a split order, L14).
ORDER_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
MAX_EXIT_ORDERS = 20


def order_ids(value: Any) -> list[str]:
    """The order ids in ``value``, each one checked; an empty list for anything else."""
    if not isinstance(value, list) or len(value) > MAX_EXIT_ORDERS:
        return []
    if not all(isinstance(each, str) and ORDER_ID.fullmatch(each) for each in value):
        return []
    return list(value)


def whole(value: Any) -> int | None:
    """``value`` as a whole number, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")) or number != int(number):
        return None
    return int(number)
