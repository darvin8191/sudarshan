"""What the owner's phone says of each thing Telegram is told (M10.6, D13): a short title and one
line for the inbox of sudarshan-push, made from the words Telegram gets, never from new ones.

The title never holds a quantity, a price of the owner's or his P&L: it is what stays readable on a
locked phone while "Hide details" is on. The page a tap opens is the thing itself: the order's row,
the alert's card, the screen, the report.

Not sent to the phone: what a fill left of its position (N17.1, a second notification for one fill),
and an alert's own note (the owner's private words; the alert's card and Telegram have it).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from sudarshan.push.owner.inbox import message

from . import messages
from .leftover import HELD
from .notices import _at_once, run_lines
from .orders import Alert

ORDER_TITLES = {
    "filled": "Order filled",
    "part": "Order part filled",
    "part_cancelled": "Order part filled, the rest cancelled",
    "cancelled": "Order cancelled",
    "rejected": "Order rejected",
    "triggered": "Stop triggered",
    "leftover": "Order left working",
    "excess": "Orders for more than you hold",
    "gap": "Order alerts paused",
}
_SANDBOX = "Sandbox "
_ORDER_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
AFTER_A_PAUSE = " (found after a pause)"


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def _order(alert: Alert) -> dict[str, Any] | None:
    title = ORDER_TITLES.get(alert.kind)
    if title is None:  # HELD, or a kind this release has no words for
        return None
    label, colon, rest = alert.line.partition(": ")
    line = rest if colon and alert.kind != "gap" else alert.line
    if label.startswith(_SANDBOX):
        title = f"{_SANDBOX}{title[0].lower()}{title[1:]}"
    if alert.line.endswith(messages.FOUND_LATER):
        title, line = title + AFTER_A_PAUSE, line.removesuffix(messages.FOUND_LATER)
    order_id = alert.key.removeprefix("sandbox:") if alert.kind in messages.LABELS else ""
    page = f"/orderbook?row={order_id}" if _ORDER_ID.fullmatch(order_id) else "/orderbook"
    return message("orders", title, line, url=page, tag=alert.key, at_ms=_ms(alert.at),
                   key=f"{alert.key}:{alert.kind}:{alert.filled}:{_ms(alert.at)}",
                   renotify=alert.kind != "part")  # fmt: skip


def orders(alerts: Iterable[Alert]) -> list[dict[str, Any]]:
    """An order's own news, a closing order left working, and a pause in order alerts."""
    made = [_order(alert) for alert in alerts if alert.kind != HELD]
    return [each for each in made if each is not None]


# ---- market alerts and the screener ---------------------------------------------------------------
def market(alert, fire, said: Mapping[str, Any]) -> dict[str, Any] | None:
    """One firing. ``said``: the words its record keeps (title, detail, and Telegram's line, which
    names the exchange and a pause it was seen after; the owner's note is left out)."""
    from .market import words

    title = said["title"]
    line = said["line"].removeprefix(f"Alert: {title}: ").removesuffix(words.note(alert))
    return message("market", title, line or said["detail"], key=fire.claim, at_ms=fire.at,
                   url=f"/market-alerts?alert={alert.id}", tag=f"alert-{alert.id}")  # fmt: skip


_PAUSED = "Market alerts paused "


#: How a line that is neither a firing nor a pause begins, and its title: alerts that stopped without
#: firing (kinds/position.py, market/splits.py), and alerts that cannot be judged (market/words.py).
_LINES = {
    "Alert ended: ": "Market alert ended",
    "Alert stopped: ": "Market alert stopped",
    "Not checked: ": "Some market alerts are not checked",
    "Checked again: ": "Market alerts are checked again",
}


def market_pause(text: str, at_ms: int) -> dict[str, Any] | None:
    """A line on Telegram that is no firing. Checking stopped, or is back: the second takes the first's
    place on the phone. Or an alert is no more, though it never fired: its position ended, or its
    share was split. Or some cannot be judged, or can again."""
    if not text.startswith(_PAUSED):
        title, line = "Market alerts stopped", text
        for lead, said in _LINES.items():
            if text.startswith(lead):
                title, line = said, text.removeprefix(lead)
        return message("market", title, line, key=f"gone:{at_ms}:{text}", at_ms=at_ms,
                       url="/market-alerts")  # fmt: skip
    rest = text.removeprefix(_PAUSED)
    started = rest.startswith("since ")
    title = "Market alerts paused" if started else "Market alerts are checking again"
    line = f"Since {rest.removeprefix('since ')}" if started else f"Paused {rest}"
    return message("market", title, line, key=f"pause:{at_ms}:{text}", at_ms=at_ms,
                   url="/market-alerts", tag="market-pause")  # fmt: skip


def screener(digest: Mapping[str, Any], said: Mapping[str, Any], at_ms: int) -> dict | None:
    """One run of a screen worth telling: how many entered and left."""
    screen = digest.get("screen_id")
    return message("screener", said["title"], said["detail"] or "Open the Screener page for it.",
                   key=f"{screen}:{digest.get('run_key')}", at_ms=at_ms, tag=f"screen-{screen}",
                   url=f"/screener?screen={screen}")  # fmt: skip


# ---- the server's notices -------------------------------------------------------------------------
NOTICE_TITLES = {
    "installed": "New release installed",
    "rolled_back": "A release was undone",
    "checksum_failed": "A release was not installed",
    "unit_refused": "A service file was refused",
    "backup_failed": "The nightly backup failed",
    "webhooks_open": "The alert links are open",
    "waiting": "A release is waiting",
    "lockout": "Family view: sign-in locked",
    "new_device": "Family view: a new device",
    "member_removed": "Family view: a member removed",
    "watch_failing": "Something stopped working",
    "watch_warning": "Something on the server to look at",
    "watch_fine": "Working again",
    "watch_new": "Was this you?",
    "drill_failed": "The restore test failed",
    "drill_passed": "The restore test passed",
    "watch_summary": "Weekly server summary",
    "signals_quiet": "TRINETRA has sent nothing",
    "signals_stale": "TRINETRA's readings are old",
    "signals_back": "TRINETRA is back",
    # D25: a change from the Features page (sudarshan/switches)
    "switch_done": "A feature was turned on or off",
    "switch_waits": "A change waits for the market's close",
    "switch_put_back": "A change was put back",
    "switch_failed": "A change went wrong",
    "switch_odd": "A setting was asked for",
}
#: A check with a name of its own on a locked phone, and the page that puts it right.
CHECK_TITLES = {
    ("watch_failing", "login"): "Upstox login problem",
    ("watch_fine", "login"): "Upstox is connected again",
    ("watch_failing", "feed"): "Price feed problem",
    ("watch_fine", "feed"): "The price feed is back",
}
CHECK_PAGES = {"login": "/autologin"}


def notice(event, now: datetime) -> dict[str, Any] | None:
    """One of the server's notices, in the words Telegram gets; None when it has none."""
    lines = run_lines([event], now)
    if not lines:
        return None
    check = event.fact("check") if event.kind.startswith("watch_") else ""
    title = CHECK_TITLES.get((event.kind, check)) or NOTICE_TITLES.get(
        event.kind, "Family view" if event.src == "family" else "Server notice"
    )
    return message("server", title, " ".join(lines), key=event.id, at_ms=int(event.at * 1000),
                   url=CHECK_PAGES.get(check, "/system"), tag=f"check-{check}" if check else event.kind,
                   urgent=_at_once(event))  # fmt: skip


# ---- the journal's reports ------------------------------------------------------------------------
REPORT_TITLES = {
    "eod": "Day report",
    "brief": "Morning brief",
    "weekly": "Week in review",
    "monthly": "Monthly statement",
    "fy": "Tax pack",
    "records": "Records pack",
    "day_level": "A P&L level was reached",
    "unsent": "Some reports were not sent",
}
#: The names the journal puts beside the period on a message's second line (journal/core/words.py).
_NAMED = frozenset(REPORT_TITLES.values()) | {"Day's P&L", "Reports not sent"}


def report(event, report_id: int, text: str) -> dict[str, Any] | None:
    """A report as it is ready: its name, then its period and first figures (hidden on the phone
    unless the owner shows details)."""
    kind = event.fact("report_kind")
    title = REPORT_TITLES.get(kind, "Report")
    body = [line.strip() for line in text.splitlines()[1:] if line.strip()]  # without the brand
    if body:  # "Mon 9 Nov · Day report": the period stays, the name is the title already
        body[0] = " · ".join(part for part in body[0].split(" · ") if part not in _NAMED)
    line = ". ".join(part.rstrip(".") for part in body[:2] if part) or title
    listed = kind not in ("day_level", "unsent")
    return message("reports", title, line, key=event.id, at_ms=int(event.at * 1000),
                   url=f"/reports?report={report_id}" if listed else "/reports",
                   tag=f"report-{report_id}", urgent=kind == "day_level")  # fmt: skip
