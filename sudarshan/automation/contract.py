"""The contract between the automation's server (lane A) and its page (lane P), frozen by A1.

Three things live here and nowhere else:

- what a strategy may be (``clean`` reads the owner's form and answers a refusal in a sentence);
- which contract and product a strategy owns (``contract_key``);
- the routes, fields, verdicts and the live event the page is built against. ``gentypes.py``
  writes them as TypeScript, so the two sides cannot drift.

Pure: no I/O, no clock, no logging.
"""

from __future__ import annotations

import re
from typing import Any

from sudarshan.watchlists.tvimport import INDEX_ALIASES

from . import chart as charts
from . import model as m
from . import words

VERSION = 1
PUBLIC_PREFIX = "/sudarshan/tv"
API_PREFIX = "/sudarshan/automation/api"
PAGE = "/automation"
#: The Socket.IO event sent to the owner's admitted screens when an alert was handled or a
#: strategy changed. It carries ``EVENT_FIELDS`` and never a token or an API key.
EVENT = "sudarshan_automation"
TOKEN_PREFIX = "sdt_"
TOKEN = re.compile(r"sdt_[A-Za-z0-9_-]{43}")
MAX_BODY = 8 * 1024
ALERTS_PAGE = 200
TOKEN_PER_MINUTE, CALLER_PER_MINUTE = 60, 120
READS_PER_MINUTE, WRITES_PER_MINUTE = 120, 30
STRATEGIES_MOST = 50

#: method, path under API_PREFIX, what it takes, what it answers, write or read.
ROUTES = (
    ("GET", "/list", "", "ListAnswer", "read"),
    ("GET", "/one", "id", "OneAnswer", "read"),
    ("POST", "/create", "StrategyForm", "CreateAnswer", "write"),
    ("PUT", "/update", "UpdateRequest", "OneAnswer", "write"),
    ("POST", "/state", "StateRequest", "OneAnswer", "write"),
    ("POST", "/mode", "ModeRequest", "OneAnswer", "write"),
    ("POST", "/token", "TokenRequest", "CreateAnswer", "write"),
    ("POST", "/delete", "DeleteRequest", "DeleteAnswer", "write"),
    ("GET", "/alerts", "strategy, before", "AlertsAnswer", "read"),
    ("POST", "/check", "CheckRequest", "CheckAnswer", "read"),
    ("GET", "/others", "", "OthersAnswer", "read"),
    ("GET", "/record", "id", "RecordAnswer", "read"),
)

#: name -> TypeScript type. ``?`` after a name marks a field that may be left out.
FORM = {
    "name": "string",
    "chart?": "string | null",
    "kind": "Kind",
    "exchange?": "string",
    "underlying?": "string",
    "expiry_rule?": "string | null",
    "strike_offset?": "string | null",
    "product": "Product",
    "direction?": "Direction",
    "lots?": "number | null",
    "quantity?": "number | null",
    "size_mode?": "SizeMode",
    "multiplier?": "number | null",
    "max_lots?": "number | null",
    "max_age_s?": "number",
    "max_alerts_day?": "number",
    "roll_on_expiry_day?": "boolean",
    "no_entry_before_stop_min?": "number",
}
STRATEGY = {
    "id": "number",
    "name": "string",
    "state": "StrategyState",
    "stopped_why": "string | null",
    "mode": "Mode",
    "chart": "string | null",
    "kind": "Kind",
    "exchange": "string",
    "underlying": "string",
    "expiry_rule": "string | null",
    "strike_offset": "string | null",
    "product": "Product",
    "direction": "Direction",
    "size_mode": "SizeMode",
    "lots": "number | null",
    "quantity": "number | null",
    "multiplier": "number | null",
    "max_lots": "number | null",
    "max_age_s": "number",
    "max_alerts_day": "number",
    "roll_on_expiry_day": "boolean",
    "no_entry_before_stop_min": "number",
    "token_tail": "string",
    "created_ms": "number",
    "updated_ms": "number",
    "version": "number",
    # the state row, and what the page shows from it
    "trades": "string",  # "NIFTY future, this month · Intraday · 1 lot"
    "last_target": "number",
    "held_exchange": "string | null",
    "held_symbol": "string | null",
    "held_side": "string | null",
    "held_since_ms": "number | null",
    # said in place of a held contract: an intraday position of an earlier day, closed at its
    # session's end, until the day's first alert clears the note
    "held_note": "string | null",
    "alerts_today": "number",
    "last_alert": "AlertLine | null",
    # what the owner has to do himself after an alert that came while the market was closed: said
    # while the position it was about is still held, and null otherwise
    "unsent_note": "string | null",
    # trading days gone with no alert, for an Active strategy; 0 when it is not known
    "quiet_days": "number",
    # the held contract's row in the book of the strategy's own mode (the sandbox's for a
    # Sandbox strategy, Upstox's for a Live one), read with the page; the card's P&L moves on
    # from it with the ticks. Null when nothing is held or the book could not be read (Upstox's
    # read is cut off after 4 s), and always null in the answer to a change (/update, /state,
    # /mode): the page reads the list again after one and keeps its row until then.
    "held_book": "HeldBook | null",
}
#: A book's row for the held contract, as that book reports it (GA10.4): the signed quantity in
#: the strategy's product, its average price, the book's own last price, the day's P&L at that
#: price (realised and not; null when the row carries no price), the day's booked part, and
#: when those figures were priced.
HELD_BOOK = {
    "quantity": "number",
    "average_price": "number",
    "ltp": "number | null",
    "pnl": "number | null",
    "today_realized_pnl": "number",
    "priced_ms": "number",
}
ALERT = {
    "id": "number",
    "strategy_id": "number",
    "received_ms": "number",
    "fired_s": "number | null",
    "verdict": "Verdict",
    "sentence": "string",
    "exchange": "string | null",
    "symbol": "string | null",
    "action": "string | null",
    "quantity": "number | null",
    "target": "number | null",
    "mode": "Mode | null",
    "order_id": "string | null",
    "tv_delay_ms": "number | null",
    "answer_ms": "number | null",
}
#: How a strategy did in the Sandbox (readiness.py), for the step before Live. Counted from
#: ``since_ms``: the day it was made, or when what it trades was last changed (``since`` says
#: which), and never further back than the log keeps.
RECORD = {
    "since_ms": "number",
    "since": "'made' | 'changed' | 'log'",
    "alerts": "number",  # handled while it was not stopped, each once
    "days": "number",  # days in India on which it sent an order
    "sent": "number",
    "exits": "number",  # of the orders sent
    "nothing": "number",  # the position was already where the alert said
    "not_confirmed": "number",
    "refused": "number",
}
#: One thing a sound decision looks at. ``ok`` false: still missing, or in the way.
LIVE_CHECK = {"key": "string", "ok": "boolean", "sentence": "string"}
#: A strategy the owner deleted, as long as the alert log has lines of it.
DELETED = {"id": "number", "name": "string", "deleted_ms": "number"}
EVENT_FIELDS = {
    "kind": "'alert' | 'strategy'",
    "strategy_id": "number",
    "name": "string",
    "verdict?": "Verdict",
    "sentence?": "string",
    "state?": "StrategyState",
    "mode?": "Mode",
    "at_ms": "number",
}
ANSWERS = {
    "ListAnswer": {
        "status": "'success'",
        "stage": "Stage",
        "stage_words": "string",
        "live_allowed": "boolean",
        "live_blocked_why": "string | null",
        "kill_switch_on": "boolean",
        "notes": "string[]",  # sentences for the top of the page (a set-up fault the owner can fix)
        "strategies": "Strategy[]",
        "deleted": "DeletedStrategy[]",  # newest first; their log can still be read
    },
    "OneAnswer": {"status": "'success'", "strategy": "Strategy", "messages": "AlertMessages"},
    "CreateAnswer": {
        "status": "'success'",
        "strategy": "Strategy",
        "token": "string",  # shown once, here and nowhere after
        "link_path": "string",
        "messages": "AlertMessages",
    },
    "DeleteAnswer": {"status": "'success'", "message": "string"},
    "AlertsAnswer": {"status": "'success'", "alerts": "AlertLine[]", "more": "boolean"},
    "CheckAnswer": {
        "status": "'success'",
        "verdict": "Verdict",
        "sentence": "string",
        "order": "Record<string, string> | null",
    },
    "OthersAnswer": {"status": "'success'", "others": "OtherAutomation[]"},
    "RecordAnswer": {
        "status": "'success'",
        "record": "SandboxRecord",
        "checks": "LiveCheck[]",
        "orders": "string[]",  # what it will trade in Live, a sentence each
        "live_allowed": "boolean",
        "live_blocked_why": "string | null",
    },
    "Refusal": {"status": "'error'", "message": "string", "field?": "string"},
}
REQUESTS = {
    "UpdateRequest": {"id": "number", "version": "number", "changes": "Partial<StrategyForm>"},
    "StateRequest": {
        "id": "number",
        "version": "number",
        "state": "StrategyState",
        "phrase?": "string",
    },
    "ModeRequest": {"id": "number", "version": "number", "mode": "Mode", "phrase?": "string"},
    "TokenRequest": {"id": "number", "version": "number"},
    "DeleteRequest": {"id": "number", "version": "number"},
    "CheckRequest": {"id": "number", "message": "string"},
}
ALERT_MESSAGES = {"strategy": "string", "indicator": "string", "condition": "string[]"}
OTHER = {"kind": "string", "name": "string", "on": "boolean", "detail": "string", "path": "string"}

#: What may change while a strategy holds a position: its name and its limits.
HELD_EDITABLE = frozenset({"name", "max_age_s", "max_alerts_day"})
EDITABLE = frozenset(key.rstrip("?") for key in FORM)

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}")
_OFFSET = re.compile(r"ATM|(?:ITM|OTM)(?:10|[1-9])")
_COMMODITY = ("MCX", "NCDEX", "NCO")


class Refused(ValueError):
    """The owner's form cannot be saved. ``str()`` is the sentence he reads."""

    def __init__(self, sentence: str, field: str | None = None):
        super().__init__(sentence)
        self.field = field


def contract_key(kind: str, exchange: str, underlying: str, chart: str | None) -> str:
    """What a strategy trades, as far as two strategies must not share it: every future of an
    underlying is one key (they meet at a roll), and so is every option of one. A name goes in as
    ``charts.spelled`` writes it, so ``M&M`` in the form and ``M_M`` on a chart are one."""
    if kind == m.FUTURE:
        return charts.spelled(f"{exchange}:{underlying}:FUT")
    if kind == m.OPTION:
        return charts.spelled(f"{exchange}:{underlying}:OPT")
    named = charts.read(chart)
    if named is None:
        return charts.spelled(f"{exchange}:{underlying}")
    if named.is_future:
        return charts.spelled(f"{named.fo}:{named.name}:FUT")
    where = named.fo if named.form == charts.OPTION else named.exchange
    return charts.spelled(f"{where}:{named.ticker}")


def _whole(value: Any, low: int, high: int, what: str, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Refused(f"{what} must be a whole number from {low} to {high}.", field)
    return value


def clean(form: dict[str, Any]) -> dict[str, Any]:
    """The owner's form as the columns of a strategy, or ``Refused`` with its sentence.

    A strategy is born Sandbox and Stopped: the mode and the switch have their own routes.
    """
    if not isinstance(form, dict):
        raise Refused("The strategy could not be read. Open the form again.")
    unknown = sorted(set(form) - EDITABLE)
    if unknown:
        raise Refused("The strategy has a setting this release does not know. Reload the page.")
    name = " ".join(str(form.get("name") or "").split())
    if not _NAME.fullmatch(name):
        raise Refused(
            "Give the strategy a name of 1 to 40 letters, digits, spaces, dots, dashes or "
            "underscores, starting with a letter or a digit.",
            "name",
        )
    kind = form.get("kind")
    if kind not in m.KINDS:
        raise Refused("Choose what the strategy trades.", "kind")
    chart = (form.get("chart") or "").strip().upper() or None
    parts = charts.parts(chart)
    if chart and parts is None:
        raise Refused(
            "Write the chart as TradingView shows it, exchange first: NSE:NIFTY1! or NSE:RELIANCE.",
            "chart",
        )
    if parts and parts[0] in _COMMODITY:
        raise Refused("Commodity strategies are not supported yet.", "chart")
    product = form.get("product")
    if product not in m.PRODUCTS:
        raise Refused("Choose Intraday (MIS), Carry (NRML) or Delivery (CNC).", "product")
    direction = form.get("direction") or m.BOTH
    if direction not in m.DIRECTIONS:
        raise Refused("Choose long and short, long only or short only.", "direction")
    expiry_rule, strike_offset, lots, quantity = None, None, None, None
    if kind in (m.FUTURE, m.OPTION):
        exchange = str(form.get("exchange") or "NFO").upper()
        underlying = str(form.get("underlying") or "").strip().upper()
        if exchange in _COMMODITY:
            raise Refused("Commodity strategies are not supported yet.", "exchange")
        if exchange not in ("NFO", "BFO"):
            raise Refused("Futures and options trade on NFO or BFO.", "exchange")
        if not re.fullmatch(r"[A-Z0-9&-]{1,40}", underlying):
            raise Refused(
                "Name the underlying whose future or option it trades, such as NIFTY.",
                "underlying",
            )
        if kind == m.OPTION:
            # Buying only: a long target buys a call, a short target buys a put.
            expiry_rule = form.get("expiry_rule") or "nearest"
            if expiry_rule not in m.OPTION_RULES:
                raise Refused(
                    "Choose the nearest expiry, the next one or this month's.", "expiry_rule"
                )
            strike_offset = str(form.get("strike_offset") or "ATM").strip().upper()
            if not _OFFSET.fullmatch(strike_offset):
                raise Refused(
                    "Choose the strike: ATM, or 1 to 10 strikes in the money (ITM1 to ITM10) or "
                    "out of the money (OTM1 to OTM10).",
                    "strike_offset",
                )
        else:
            expiry_rule = form.get("expiry_rule") or "month"
            if expiry_rule not in m.FUTURE_RULES:
                raise Refused("Choose this month's future or next month's.", "expiry_rule")
        derivative = True
    else:
        if parts is None:
            raise Refused(
                "A strategy that trades what its chart shows needs the chart's name, such as "
                "NSE:RELIANCE.",
                "chart",
            )
        named = charts.read(chart)
        if named is None:
            raise Refused("The chart must be an NSE or BSE chart.", "chart")
        derivative = named.form != charts.SHARE
        if derivative and not named.names:
            raise Refused(words.unread_chart(chart), "chart")
        if derivative:
            exchange, underlying, expiry_rule = named.fo, named.name, named.rule
            if named.form == charts.OPTION and direction != m.LONG:
                raise Refused(
                    "A strategy on an option's own chart can only buy that option: choose long only.",
                    "direction",
                )
        else:
            if "!" in named.ticker:
                raise Refused(
                    "The chart of a future that moves on by itself ends in 1! (this month's) or 2! "
                    "(next month's), such as NSE:NIFTY1!.",
                    "chart",
                )
            if named.ticker in INDEX_ALIASES:
                raise Refused(
                    "An index cannot be traded itself. Choose its future as what the strategy trades.",
                    "kind",
                )
            exchange, underlying = named.exchange, named.ticker
    size_mode = form.get("size_mode") or m.FIXED
    if size_mode not in m.SIZE_MODES:
        raise Refused("Choose a fixed size, or a size scaled from the chart's.", "size_mode")
    scaled = size_mode == m.SCALED
    multiplier, max_lots = None, None
    if scaled:
        if kind == m.OPTION:
            raise Refused("An option strategy takes a fixed size.", "size_mode")
        multiplier = form.get("multiplier")
        if (
            isinstance(multiplier, bool)
            or not isinstance(multiplier, (int, float))
            or not 0.0001 <= multiplier <= 100000
        ):
            raise Refused(
                "The multiplier must be a number from 0.0001 to 100000: the chart's size times "
                "it is the quantity traded.",
                "multiplier",
            )
        multiplier = float(multiplier)
    if derivative:
        if product == "CNC":
            raise Refused("Futures and options take Intraday (MIS) or Carry (NRML).", "product")
        if scaled:
            max_lots = _whole(form.get("max_lots"), 1, 100, "The cap in lots", "max_lots")
        else:
            lots = _whole(form.get("lots", 1), 1, 100, "Lots", "lots")
    elif scaled:
        if product == "NRML":
            raise Refused("Shares take Intraday (MIS) or Delivery (CNC).", "product")
        if product == "CNC" and direction != m.LONG:
            raise Refused(
                "Delivery (CNC) cannot go short. Choose Intraday (MIS), or long only.", "direction"
            )
        max_lots = _whole(form.get("max_lots"), 1, 100000, "The cap in shares", "max_lots")
    else:
        if product == "NRML":
            raise Refused("Shares take Intraday (MIS) or Delivery (CNC).", "product")
        if product == "CNC" and direction != m.LONG:
            raise Refused(
                "Delivery (CNC) cannot go short. Choose Intraday (MIS), or long only.", "direction"
            )
        quantity = _whole(form.get("quantity"), 1, 100000, "Shares", "quantity")
    carry = product in ("NRML", "CNC")
    return {
        "name": name,
        "chart": chart,
        "kind": kind,
        "exchange": exchange,
        "underlying": underlying,
        "expiry_rule": expiry_rule,
        "strike_offset": strike_offset,
        "product": product,
        "direction": direction,
        "size_mode": size_mode,
        "lots": lots,
        "quantity": quantity,
        "multiplier": multiplier,
        "max_lots": max_lots,
        "max_age_s": _whole(
            form.get("max_age_s", m.MAX_AGE_DEFAULT_S),
            m.MAX_AGE_MIN_S,
            m.MAX_AGE_MAX_S,
            "The seconds an alert may be late",
            "max_age_s",
        ),
        "max_alerts_day": _whole(
            form.get("max_alerts_day", m.MAX_ALERTS_DEFAULT),
            1,
            m.MAX_ALERTS_MOST,
            "The most alerts in a day",
            "max_alerts_day",
        ),
        "roll_on_expiry_day": bool(form.get("roll_on_expiry_day", carry)) and derivative,
        "no_entry_before_stop_min": _whole(
            form.get("no_entry_before_stop_min", m.NO_ENTRY_BEFORE_STOP_MIN),
            0,
            120,
            "The minutes before a contract stops",
            "no_entry_before_stop_min",
        ),
        "contract_key": contract_key(kind, exchange, underlying, chart),
    }


def form_of(strategy: m.Strategy) -> dict[str, Any]:
    """A saved strategy as the form that made it, for an edit."""
    return {key.rstrip("?"): getattr(strategy, key.rstrip("?")) for key in FORM}
