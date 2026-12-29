"""What every part of the owner's phone notifications reads: the kinds of message, one message's
shape, the ops, the limits and the owner's sentences (D13). No I/O and no clock.

    sudarshan-alerts, OpenAlgo --put, sealed--> sudarshan-push (127.0.0.1:5589) --> Google's (or
                                                 another browser's) notification service --> phone
    OpenAlgo's bridge ---------state, settings_set, device_put, device_remove, test, sealed--^

A message is an ``Item``. Its ``title`` says what happened and never holds a quantity or a price
of the owner's; its ``line`` is the one line with the details. A market alert's and a screener
result's title names its instrument or its screen. ``titled`` and ``shown`` are the one place that
decides what a locked phone may read.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple
from urllib.parse import parse_qsl

SERVICE = "sudarshan-push"
SWITCH_ENV = "SUDARSHAN_PUSH"
SETTINGS_FILE = "/etc/sudarshan/push.env"
STATE_DIR = "/var/lib/sudarshan-push"
DB_FILENAME = "push.db"
VAPID_PRIVATE = "vapid_private.pem"
PORT = 5589
HEALTH_PATH = "/health"
OPS_PREFIX = "/v1/"
API_PREFIX = "/sudarshan/push/api"
#: The page that holds the switches (frontend/src/sudarshan/push).
PAGE = "/phone-notifications"
BRAND = "सुदर्शन · SUDARSHAN"

MINUTE_S = 60
HOUR_S = 3600
HIGH, NORMAL = "high", "normal"


@dataclass(frozen=True)
class Kind:
    """One switch on the page. ``money``: its messages can hold the owner's quantity, price or
    P&L, so their line is hidden while "Hide details" is on, whatever the sender said. ``keep_s``:
    a message older than this is not sent, and a phone that was away does not get it later.
    ``one``: what one of them is called when a burst is counted ("7 more order updates").
    ``plain``: set for a kind whose title names an instrument or a screen of the owner's: all
    that such a message's title says while "Hide details" is on, and its line is hidden too."""

    name: str
    label: str
    what: str
    money: bool
    keep_s: int
    urgency: str
    page: str
    one: str
    plain: str | None = None


#: In the page's order. Every one is off until the owner turns it on in the app.
KINDS = (
    Kind(
        "orders",
        "Fills and rejections",
        "An order filled, part filled, rejected or cancelled, a stop that triggered, and an "
        "order left working after its position closed.",
        True,
        30 * MINUTE_S,
        HIGH,
        "/orderbook",
        "order update",
    ),
    Kind(
        "market",
        "Market alerts",
        "Each alert you set on the Market alerts page, as it fires.",
        False,
        5 * MINUTE_S,
        HIGH,
        "/market-alerts?tab=history",
        "market alert",
        "Market alert",
    ),
    Kind(
        "screener",
        "Screener results",
        "What a screen found or dropped, for the screens that send alerts.",
        False,
        5 * MINUTE_S,
        HIGH,
        "/screener",
        "screener result",
        "Screener",
    ),
    Kind(
        "automation",
        "Automation",
        "A TradingView alert that was not sent as an order, and why.",
        True,
        30 * MINUTE_S,
        HIGH,
        "/automation",
        "automation notice",
    ),
    Kind(
        "server",
        "Server and login",
        "The Upstox login failing, a service that stopped or came back, a release that waits, went "
        "on or did not, the backup, and the weekly summary.",
        False,
        12 * HOUR_S,
        NORMAL,
        "/system",
        "server notice",
    ),
    Kind(
        "reports",
        "Reports",
        "The day report, the morning brief and the other reports, when each is ready.",
        True,
        12 * HOUR_S,
        NORMAL,
        "/reports",
        "report",
    ),
)
BY_NAME = {kind.name: kind for kind in KINDS}
TEST = "test"

TITLE_MAX = 60
LINE_MAX = 200
#: The pages a tap may open: the owner's own, never the family's, never a step that acts.
PAGES = frozenset({
    "orderbook", "positions", "holdings", "market-alerts", "screener", "automation", "autologin",
    "system", "risk", "reports", "journal", "phone-notifications",
})  # fmt: skip
_ID = re.compile(r"[A-Za-z0-9:._|@+-]{1,96}")
_TAG = re.compile(r"[A-Za-z0-9:._|@+-]{1,64}")
_URL = re.compile(r"/([a-z][a-z-]{0,40})(?:\?[A-Za-z0-9=&._~%+:|@-]{1,240})?")


def _acts(address: str) -> bool:
    """Whether the address carries ``act``, which names a confirmation (exit, cancel): a
    notification never opens one. The query is read as the browser reads it, so ``%61ct=`` is
    ``act=`` here too, in any case of its letters."""
    query = address.partition("?")[2]
    return any(name.strip().lower() == "act" for name, _ in parse_qsl(query, keep_blank_values=True))


#: What a hidden line reads.
HIDDEN = "Tap to see it in SUDARSHAN."


def text(value: object, limit: int) -> str | None:
    """One line of plain text, cut with "..." at ``limit``; None when there is nothing to say."""
    if not isinstance(value, str):
        return None
    line = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
    if not line:
        return None
    return line if len(line) <= limit else line[: limit - 3].rstrip() + "..."


def page(value: object, fallback: str) -> str:
    """The address a tap opens: one of the owner's pages with a plain query, else ``fallback``."""
    if isinstance(value, str):
        found = _URL.fullmatch(value)
        if found and found.group(1) in PAGES and not _acts(value):
            return value
    return fallback


@dataclass(frozen=True)
class Item:
    """One message as a sender gives it, checked whole."""

    id: str
    kind: str
    title: str
    line: str
    at: int
    url: str
    tag: str
    money: bool = False
    urgent: bool = False
    renotify: bool = False

    @classmethod
    def read(cls, raw: object) -> Item | None:
        """The item in ``raw``, or None when it is not one (counted, never sent)."""
        if not isinstance(raw, Mapping):
            return None
        kind = BY_NAME.get(raw.get("kind")) if isinstance(raw.get("kind"), str) else None
        title, line = text(raw.get("title"), TITLE_MAX), text(raw.get("line"), LINE_MAX)
        ident, tag, at = raw.get("id"), raw.get("tag"), raw.get("at")
        if kind is None or title is None or line is None:
            return None
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            return None
        if not isinstance(at, int) or isinstance(at, bool) or at <= 0:
            return None
        tag = tag if isinstance(tag, str) and _TAG.fullmatch(tag) else ident[:64]
        return cls(ident, kind.name, title, line, at, page(raw.get("url"), kind.page), tag,
                   bool(raw.get("money")), bool(raw.get("urgent")),
                   bool(raw.get("renotify")))  # fmt: skip


def shown(item: Item, hide: bool) -> str:
    """The one line the phone gets. With "Hide details" on, a message that can hold the owner's
    money, or that names what he watches (a market alert, a screener result), says only that
    there is something to see: the details never leave the server, because Chrome cannot tell a
    locked phone from an unlocked one."""
    kind = BY_NAME[item.kind]
    if hide and (item.money or kind.money or kind.plain):
        return HIDDEN
    return item.line


def titled(item: Item, hide: bool) -> str:
    """The title the phone gets. With "Hide details" on, a market alert and a screener result
    say only what kind they are ("Market alert", "Screener"): their own title names the
    instrument or the screen."""
    plain = BY_NAME[item.kind].plain
    return plain if hide and plain else item.title


class OpSpec(NamedTuple):
    name: str
    method: str
    route: str
    cls: str


#: The page's ops, each with its route at OpenAlgo's bridge.
OPS = (
    OpSpec("state", "GET", "/state", "read"),
    OpSpec("settings_set", "PUT", "/settings", "write"),
    OpSpec("device_put", "POST", "/devices", "write"),
    OpSpec("device_remove", "POST", "/devices/remove", "write"),
    OpSpec("test", "POST", "/test", "write"),
)
PUT = "put"
#: purpose -> the principals it speaks for, the ops it opens and the size of one sealed request.
PURPOSES = {"api": "sudarshan/push/api/v1", "inbox": "sudarshan/push/inbox/v1"}
PRINCIPALS = {"api": frozenset({"owner"}), "inbox": frozenset({"sudarshan-alerts", "openalgo"})}
PURPOSE_OPS = {"api": frozenset(spec.name for spec in OPS), "inbox": frozenset({PUT})}
SEAL_LIMITS = {"api": 16 * 1024, "inbox": 32 * 1024}
#: Messages in one request to the inbox.
PUT_MAX = 20
LIMITS_PER_MIN = {"read": 60, "write": 30}
#: How long OpenAlgo's bridge waits. A test waits for the push service's answer (20 s at most).
TIMEOUTS_S = {"read": 3.0, "write": 6.0, "test": 23.0}
MAX_DEVICES = 5

ERROR_STATUS = {
    "bad_request": 400,
    "unauthorized": 401,
    "forbidden": 403,
    "not_found": 404,
    "version_conflict": 409,
    "rate_limited": 429,
    "not_ready": 501,
    "unavailable": 503,
    "not_confirmed": 504,
}

#: The owner's sentences. The page shows these and no other text from an answer.
WORDS = {
    "off": "Phone notifications are switched off on the server.",
    "unauthorized": "Your sign-in has ended. Log in again, then open this page.",
    "forbidden": "Only the account owner can use phone notifications.",
    "rate_limited": "Too many requests in a minute. Wait a little, then try again.",
    "bad_request": "That could not be read. Reload the page, then try again.",
    "too_big": "That is too large to send.",
    "not_found": "That phone is no longer in the list. Reload the page to see it as it is now.",
    "version_conflict": "The settings were changed on another screen. Here they are as they are "
    "now; make your change again.",
    "not_ready": "This server's release does not have phone notifications yet.",
    "not_answering": "The phone notifications service is not answering. Telegram is not affected. "
    "Try again in a minute; if it stays, look at the System page.",
    "held": "Another program on this server holds the phone notifications service's port, so "
    "nothing was sent to it. Stop that program, then restart sudarshan-push.",
    "sealed": "The phone notifications service could not confirm that this request came from "
    "OpenAlgo. If OpenAlgo's .env was changed, restart sudarshan-push.",
    "busy": "The phone notifications service is busy. Try again in a minute.",
    "failed": "That did not work. Nothing was changed. Try again in a minute.",
    "not_confirmed": "No answer came back, so it is not known whether that was done. Reload the "
    "page to see how it is now.",
    "store_failed": "The record of your phones could not be opened, so phone notifications are "
    "off. Telegram is not affected. Check that the server has free disk space, then restart "
    "sudarshan-push.",
    "store_newer": "The record of your phones was written by a newer release, so phone "
    "notifications are off until that release is back. Telegram is not affected.",
    "key_failed": "The key that signs your phone notifications cannot be read, so they are off. "
    "Telegram is not affected. sudarshan/push/README.md, Troubleshooting, says how to make a "
    "new one.",
    "other_key": "This phone was set up with an older key. Turn notifications off and on again "
    "on this phone.",
    "too_many": "Five phones are in the list already. Remove one you no longer use, then turn "
    "notifications on here.",
    "test_sent": "Sent at {time}. It shows on this phone within a few seconds.",
    "test_failed": "Not sent: {reason}.",
    "test_gone": "This phone's notifications have ended: they were cleared in Chrome or expired. "
    "Turn them on again here.",
    "failing": "The last {count} messages could not be delivered to this phone.",
}
#: The test's own words on the phone.
TEST_TITLE = "Test"
TEST_LINE = "Notifications reach this phone. Telegram stays on as well."


def mark_ok(value: object) -> bool:
    """A phone's public mark: the first 16 hex digits of its address's SHA-256 (store.mark_of)."""
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{16}", value) is not None


def health_shape(document: Mapping[str, Any]) -> bool:
    """Whether a ``/health`` answer is this service's."""
    return document.get("service") == SERVICE
