"""What the owner reads about market alerts (M10.5): Telegram lines and the app's words. Pure.

English under the सुदर्शन / SUDARSHAN header, as order alerts are: no icons, no emojis, no codes.
A price has two decimals (the engine counts in paise) with Indian grouping; a traded instrument's
prices are in rupees (₹1,428.25), an index's are plain points (25,903.15).
The owner's note is cleaned of Markdown characters (messages.clean): OpenAlgo sends with
parse_mode Markdown and does not escape.

    सुदर्शन / SUDARSHAN
    Alert: NIFTY crossed above 25,900.00: now 25,903.15 (index)
    Alert: RELIANCE up 2.03% on the day: ₹1,428.25 (previous close ₹1,399.80) (NSE)
    Alert: SBIN broke today's high ₹812.40: now ₹812.55 (NSE) · Note: book half
    Alert: 09:20 NIFTY: 25,901.20 at 09:19:59, up 0.10% on the day · today's high 25,940.10, low
    25,812.35 (index)
    Alert: NIFTY 15 DEC 26000 CE open interest up 10.1%: now 14.2L, from 12.9L (yesterday's last
    figure, 15:44) · price ₹112.40 (NFO)
    Alert: NIFTY 15 DEC 26000 PE delta crossed above 0.30: now 0.31 (a put's delta, without its
    sign) · price ₹98.15 (NFO)
    Alert: TATAMOTORS volume spike: 2,45,600 in the last 5 minutes, 4.1 times the usual 59,900
    (NSE)
    Alert: SBIN volume spike: day's volume 46,50,000, 1.5 times the 20-day average 31,00,000 (NSE)
    10:42:05 IST

A fire's words come in two halves, ``describe`` -> (title, detail): the app's toast shows them,
and ``line`` joins them for Telegram with the exchange, the pause mark and the note.
"""

from __future__ import annotations

import re
import types
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sudarshan.alerts.market import (
    book,
    clock,
    conditions,
    engine,
    figures,
    spec,
    splits,
    timed,
    unjudged,
    volume,
)
from sudarshan.alerts.market.grain import PER_RUPEE, edge_up, rupees, to_decimal
from sudarshan.alerts.market.kinds import MODULES, position
from sudarshan.alerts.market.sessions import INDEX_SEGMENTS
from sudarshan.alerts.market.spec import (
    AT_CLOSE,
    CROSS,
    DAY,
    DOWN,
    ONCE,
    OP_WORDS,
    PER_CANDLE,
    UP,
    Alert,
)
from sudarshan.alerts.market.wording import amount, auction_close, session_before
from sudarshan.alerts.market.wording import close_detail as _close_detail
from sudarshan.alerts.market.wording import close_lead as _close_lead
from sudarshan.alerts.market.wording import closing as _closing
from sudarshan.alerts.market.wording import day_month as _day
from sudarshan.alerts.market.wording import hm as _hm
from sudarshan.alerts.market.wording import hms as _hms
from sudarshan.alerts.market.wording import lower as _lower
from sudarshan.alerts.market.wording import number as _number
from sudarshan.alerts.market.wording import sign as _sign
from sudarshan.alerts.messages import SAME_MOMENT, clean, instrument, quantity
from sudarshan.autologin.messages import BRAND
from sudarshan.autologin.schedule import IST

NOTE_MAX = 120
#: Lines one digest lists; the rest are counted ("5 more on the Alerts page.").
MAX_DIGEST_LINES = 15
#: A pause gets its Telegram lines only when it lasts longer than this inside the session.
PAUSE_TELL_MS = 60_000
TEST_LINE = "Test: market alerts reach this chat (sent from the Alerts page)."
TEST_TITLE = "Test alert"
TEST_DETAIL = "sent from the Alerts page"
WATCHING = "Watching · Real-time"
STARTING = "Starting up"
SWITCHED_OFF = "Switched off on the server"
STOPPED_UNEXPECTEDLY = (
    "Market alerts stopped after an unexpected failure. Order alerts carry on; restart "
    "sudarshan-alerts to start them again."
)
_PAST = {"feed": "the price feed was reconnecting", "service": "market alerts were not running"}
_NOW = {"feed": "the price feed is reconnecting", "service": "market alerts are not running"}


def describe(
    alert: Alert, fire: engine.Fire, today: date, feed: clock.Feed | None = None
) -> tuple[str, str]:
    """The fire's two halves: (title, detail), e.g. ('NIFTY crossed above 25,900.00',
    'now 25,903.15'). ``feed`` is the feed's health as the fire was decided: a time alert that
    withheld its figures for the feed says why."""
    name = instrument(alert.symbol, today)
    if alert.kind == "time":
        return _timed(alert, fire, name, feed)
    if alert.kind in spec.FIGURE_KINDS:
        return _figure(alert, fire, name, today)
    if alert.kind == "volume":
        return f"{name} volume spike", _spike(alert, fire)
    if alert.kind in MODULES:
        return MODULES[alert.kind].describe(alert, fire, name, today)
    way = "above" if fire.direction == UP else "below"
    level, value = amount(alert, fire.level), amount(alert, fire.value)
    closed = alert.frequency == AT_CLOSE
    lead = _close_lead(alert, name) if closed else name
    if fire.auction:  # the closing auction's print, never passed off as an ordinary trade
        return _auction(alert, fire, name, way, level, value)
    if alert.kind == "move":
        rise = "up" if fire.direction == UP else "down"
        on, base = ("on the day", "previous close")
        if alert.params["base"] == "open":
            on, base = ("from today's open", "open")
        if fire.base is None:  # not known: say the alert's own threshold
            return f"{lead} {rise} {alert.params['percent']}% {on}", f"now {value}"
        detail = f"{value} ({base} {amount(alert, fire.base)})"
        share = _share(alert, fire)
        return f"{lead} {rise} {share}% {on}", (_closing(alert) + detail) if closed else detail
    if alert.kind == "day_break":
        side = "high" if fire.direction == UP else "low"
        broke = f"{name} broke today's {side} {amount(alert, fire.base)}"
        if fire.found_later is not None:
            return f"{broke} while market alerts were paused", f"today's {side} is now {value}"
        if fire.price is not None and fire.price != fire.value:
            last = amount(alert, fire.price)
            return broke, f"today's {side} is now {value}, last trade {last}"
        return broke, f"now {value}"
    if alert.kind == "vwap":
        title = f"{lead} {way} VWAP {level}" if closed else f"{name} crossed {way} VWAP {level}"
        return title, _close_detail(alert, fire, value) if closed else f"now {value}"
    quote = alert.cond.source if alert.cond.source in ("bid", "ask") else ""
    source = f"{quote} " if quote else ""
    if fire.opening:
        return (
            f"{name} {source}opened {way} {level}",
            f"first {quote or 'price'} {value} (previous {amount(alert, fire.previous)})",
        )
    verb = f"crossed {way}" if alert.cond.mode == CROSS else f"is at or {way}"
    if closed:
        verb = way if alert.cond.mode == CROSS else f"at or {way}"
        return f"{lead} {verb} {level}", _close_detail(alert, fire, value)
    return f"{name} {source}{verb} {level}", f"now {value}"


def _last_minutes(minutes: int) -> str:
    return "the last minute" if minutes == 1 else f"the last {minutes} minutes"


def _spike(alert: Alert, fire: engine.Fire) -> str:
    """'2,45,600 in the last 5 minutes, 4.1 times the usual 59,900', or "day's volume 46,50,000,
    1.5 times the 20-day average 31,00,000": whole shares or contracts, Indian grouping."""
    p, now = alert.params, quantity(fire.value)
    known = bool(fire.base) and fire.figure is not None
    times = volume.ratio(fire.value, fire.base) if known else p["times"]
    if p["way"] == volume.DAY:
        if not known:  # not known: say the alert's own threshold
            return f"day's volume {now}, {times} times the {p['days']}-day average or more"
        days = fire.figure[1]
        return f"day's volume {now}, {times} times the {days}-day average {quantity(fire.base)}"
    span = _last_minutes(p["window"])
    if not known:
        return f"{now} in {span}, {times} times the usual or more"
    return f"{now} in {span}, {times} times the usual {quantity(fire.base)}"


def oi_text(count: int) -> str:
    """Open interest as the owner reads it: '3.42Cr', '14.2L', '85,300' (three figures)."""
    for size, unit in ((10_000_000, "Cr"), (100_000, "L")):
        if count >= size:
            return f"{float(f'{count / size:.3g}'):g}{unit}"
    return quantity(count)


def figure_text(alert: Alert, value: int) -> str:
    """A figure in its own unit: open interest '14.2L', an IV '18.6%', a delta '0.31'."""
    if alert.kind == "oi":
        return oi_text(value)
    if alert.kind == "iv":
        return f"{(Decimal(value) / 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"
    return str((Decimal(value) / 10_000).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def amounts(alert: Alert, fire: engine.Fire) -> tuple[str, str]:
    """A fire's value and level as History keeps them: prices, or a figure in its own unit."""
    if alert.kind in spec.FIGURE_KINDS:
        return figure_text(alert, fire.value), figure_text(alert, fire.level)
    if alert.kind == "volume":
        return quantity(fire.value), quantity(fire.level)
    if alert.kind in MODULES:
        return MODULES[alert.kind].amounts(alert, fire)
    return amount(alert, fire.value), amount(alert, fire.level)


#: Where an open interest change counts from, as every message says it.
_ORIGIN = {figures.FIRST: "today's first figure"}


def _session_before(seen: int, today: date) -> str:
    return session_before(datetime.fromtimestamp(seen / 1000, IST).date(), today)


BUILDUP_WORDS = {
    "long_buildup": "long build-up",
    "short_buildup": "short build-up",
    "short_covering": "short covering",
    "long_unwinding": "long unwinding",
}


def _figure(alert: Alert, fire: engine.Fire, name: str, today: date) -> tuple[str, str]:
    """An open interest, IV or delta fire: the figure, what it is measured against, and the
    option's or future's last price when the frame carried one."""
    price = f" · price {amount(alert, fire.price)}" if fire.price else ""
    now = figure_text(alert, fire.value)
    if alert.kind == "oi":
        return _oi(alert, fire, name, now, price, today)
    way = "above" if fire.direction == UP else "below"
    verb = f"crossed {way}" if alert.cond.mode == CROSS else f"is at or {way}"
    level = figure_text(alert, fire.level)
    if alert.kind == "iv":
        return f"{name} IV {verb} {level}", f"now {now}{price} · IV is Upstox's figure"
    put = " (a put's delta, without its sign)" if alert.symbol.upper().endswith("PE") else ""
    return f"{name} delta {verb} {level}", f"now {now}{put}{price}"


def _oi(
    alert: Alert, fire: engine.Fire, name: str, now: str, price: str, today: date
) -> tuple[str, str]:
    rise = "up" if fire.direction == UP else "down"
    what = alert.params["what"]
    if not fire.base or fire.figure is None:  # not known: say the alert's own threshold
        return (
            f"{name} open interest {rise} {alert.params['percent']}% or more",
            f"now {now}{price}",
        )
    origin, seen, close = fire.figure
    # yesterday's figure with its minute, today's with its second (it may be the open's own)
    when = _hm(seen) if origin == figures.CLOSE else _hms(seen)
    moved = _number(abs(figures.change_percent(fire.value, fire.base)))
    if origin == figures.CLOSE:  # the session before: named unless it was yesterday (L3)
        before = _session_before(seen, today)
        since = f"from {oi_text(fire.base)} ({before} last figure, {when})"
    else:
        before = "the previous"  # its day is not known here
        since = f"from {oi_text(fire.base)} ({_ORIGIN[figures.FIRST]}, {when})"
    if what == "change":
        return f"{name} open interest {rise} {moved}%", f"now {now}, {since}{price}"
    detail = f"open interest {now}, {rise} {moved}% {since}"
    if fire.price and close:
        gap = abs(Decimal(fire.price - close) / close * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
        side = "up" if fire.price > close else "down"
        lead = f"price {amount(alert, fire.price)}, {side} {_number(gap)}% on {before} close"
        detail = f"{lead} · {detail}"
    return f"{name} {BUILDUP_WORDS[what]}", detail


#: A segment the exchange has not opened or has closed: its last trade, then why.
_HALTED = {clock.CLOSED_BY_EXCHANGE: "closed by the exchange",
           clock.NOT_OPEN_YET: "the exchange has not opened it yet"}  # fmt: skip


def _timed(alert: Alert, fire: engine.Fire, name: str, feed: clock.Feed | None):
    """('14:45 NIFTY, expiry day', '25,912.35 at 14:44:59, up 0.43% on the day · today's high
    25,940.10, low 25,812.35'): every figure with its trade's own time (timed.py)."""
    title = f"{alert.params['at']} {name}"
    if alert.params.get("days") == "expiry":
        title += ", expiry day"
    blind = fire.blind
    if blind == timed.FEED_DOWN:
        detail = f"prices not shown: {_feed_down(feed, fire.at)}"
    elif blind == timed.NO_TRADE:
        detail = "no trade yet today"
    elif blind is not None:  # its last trade only, with its time
        last = f"{amount(alert, fire.price)} at {_hms(fire.trade_time)}"
        if blind == timed.AUCTION_WINDOW:
            detail = f"closing auction · last trade {last}"
        else:
            detail = f"{last} · {_HALTED.get(blind, 'closed by the exchange')}"
    else:
        detail = f"{amount(alert, fire.value)} at {_hms(fire.trade_time)}"
        if fire.auction:
            detail = f"closing auction price {detail}"
        if fire.base:
            moved = fire.value - fire.base
            way = "up" if moved > 0 else "down"
            change = f"{way} {_share(alert, fire)}%" if moved else "unchanged"
            detail += f", {change} on the day"
        if fire.high is None or fire.low is None:
            detail += " · today's high and low not known yet"
        else:
            detail += f" · today's high {amount(alert, fire.high)}, low {amount(alert, fire.low)}"
    if fire.late is not None and fire.due_at is not None:
        minutes = max(1, (fire.at - fire.due_at) // 60_000)
        why = _PAST.get(fire.late)
        detail += f" · sent at {_hm(fire.at)}, {minutes} min late" + (
            f": {why} at {_hm(fire.due_at)}" if why else "")  # fmt: skip
    return title, detail


def _auction(alert: Alert, fire: engine.Fire, name: str, way: str, level: str, value: str):
    """'SBIN crossed above ₹100.00 in the closing auction', 'closing auction price ₹100.20'.

    At candle close the print is the last candle's close: 'SBIN 15-min candle closed above
    ₹100.00 in the closing auction', and for the day 'SBIN auction close above ₹100.00'."""
    closed = alert.frequency == AT_CLOSE
    name, where, detail = auction_close(alert, fire, name, value)
    if alert.kind == "move":
        rise = "up" if fire.direction == UP else "down"
        on, base = ("on the day", "previous close")
        if alert.params["base"] == "open":
            on, base = ("from today's open", "open")
        if fire.base is None:
            return f"{name} {rise} {alert.params['percent']}% {on}{where}", detail
        title = f"{name} {rise} {_share(alert, fire)}% {on}{where}"
        return title, f"{detail} ({base} {amount(alert, fire.base)})"
    if closed:
        verb = way if alert.cond.mode == CROSS else f"at or {way}"
    else:
        verb = f"crossed {way}" if alert.cond.mode == CROSS else f"closed at or {way}"
    return f"{name} {verb} {level}{where}", detail


def _share(alert: Alert, fire: engine.Fire) -> str:
    """The move from the base in percent, two decimals: 1428.25 on 1399.80 -> '2.03'."""
    base = rupees(fire.base)
    move = abs(rupees(fire.value) - base) / base * 100
    return _number(move.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def line(alert: Alert, fire: engine.Fire, today: date, feed: clock.Feed | None = None) -> str:
    """One fire on Telegram: 'Alert: NIFTY crossed above 25,900.00: now 25,903.15 (index)'."""
    title, detail = describe(alert, fire, today, feed)
    tag = "index" if alert.segment in INDEX_SEGMENTS else clean(alert.exchange, 12).upper()
    mark = ""
    if fire.found_later is not None and alert.kind != "day_break":
        start, end = fire.found_later
        mark = f" (seen after a pause in market alerts, {_hm(start)} to {_hm(end)})"
    return f"Alert: {title}: {detail} ({tag}){mark}{note(alert)}"


def note(alert: Alert) -> str:
    """' · Note: book half', or '' without a note."""
    text = clean(alert.note, NOTE_MAX)
    return f" · Note: {text}" if text else ""


def message(lines: list[str], first: datetime, last: datetime, dropped: int = 0) -> str:
    """The market lane's Telegram message: the header, its lines, then the IST time or range."""
    first, last = first.astimezone(IST), last.astimezone(IST)
    when = f"{first:%H:%M:%S}"
    if last - first >= SAME_MOMENT:
        when = f"{first:%H:%M:%S} to {last:%H:%M:%S}"
    parts = [BRAND, *lines]
    if dropped:
        parts.append(
            f"{quantity(dropped)} more market alerts could not be listed here. "
            "The Alerts page has them."
        )
    parts.append(f"{when} IST")
    return "\n".join(parts)


def group_title(name: str, kind: str, params: dict) -> str:
    """A list alert's title in a digest and on its card: 'Swing list · Up 2% on the day'."""
    shape = types.SimpleNamespace(kind=kind, params=params)
    return f"{clean(name, 40)} list · {condition(shape)}"


def digest(title: str, lines: list[str], first: datetime, last: datetime, more: int = 0) -> str:
    """One list alert's digest on Telegram: the header, the list and its check with the count and
    the IST time span, up to MAX_DIGEST_LINES lines, then how many more the Alerts page has.

        सुदर्शन / SUDARSHAN
        Swing list · Up 2% on the day: 4 alerts, 10:40-10:45 IST
        RELIANCE up 2.03% on the day: ₹1,428.25 (previous close ₹1,399.80) (NSE)
        1 more on the Alerts page.
    """
    first, last = first.astimezone(IST), last.astimezone(IST)
    span = (
        f"{first:%H:%M}" if f"{first:%H:%M}" == f"{last:%H:%M}" else f"{first:%H:%M}-{last:%H:%M}"
    )
    total = len(lines) + more
    count = f"{quantity(total)} alert{'' if total == 1 else 's'}"
    shown = [text.removeprefix("Alert: ") for text in lines]
    parts = [BRAND, f"{title}: {count}, {span} IST", *shown]
    if more:
        parts.append(f"{quantity(more)} more on the Alerts page.")
    return "\n".join(parts)


def tells_pause(start: int, end: int, active: int) -> bool:
    """A pause in checking gets its two Telegram lines only when it is long and alerts wait."""
    return active > 0 and end - start > PAUSE_TELL_MS


def pause_started(start: int, cause: str = "feed") -> str:
    return f"Market alerts paused since {_hms(start)} IST: {_NOW.get(cause, _NOW['feed'])}."


def pause_ended(start: int, end: int, cause: str = "feed") -> str:
    why = _PAST.get(cause, _PAST["feed"])
    return (
        f"Market alerts paused {_hms(start)} to {_hms(end)} IST: {why}. A level crossed and "
        "crossed back inside that time was not seen."
    )


def watching(watched: int, waiting: int) -> str:
    """The page's head line while the market is open: 'Watching 5 · not checking 1'."""
    if not waiting:
        return WATCHING
    if watched:
        return f"Watching {quantity(watched)} · not checking {quantity(waiting)}"
    if waiting == 1:
        return "Not checking 1 alert · its card says why"
    return f"Not checking {quantity(waiting)} alerts · their cards say why"


_LEAD = re.compile(r"^Not check(?:ing|ed)(?: since [\d:]+)?: ")


def _count_on(count: int, names: list[str]) -> str:
    """'1 alert on NIFTY', '3 alerts on NIFTY and BANKNIFTY', '12 alerts on INFY, TCS and 8 more'."""
    shown = names if len(names) <= 2 else [", ".join(names[:2]), f"{quantity(len(names) - 2)} more"]
    return f"{quantity(count)} alert{'' if count == 1 else 's'} on {' and '.join(shown)}"


def not_judged(count: int, names: list[str], since: int, why: engine.Reason) -> str:
    """The Telegram line of alerts that cannot be judged (unjudged.py), with the card's own reason."""
    said = note_words(why)
    said = _LEAD.sub("", said) if _LEAD.match(said) else _lower(said)
    it = "it is" if count == 1 else "they are"
    return (
        f"Not checked: {_count_on(count, names)} since {_hm(since)} IST: {said}. You are told once when "
        f"{it} checked again."
    )


def judged_again(count: int, names: list[str], since: int, back: int) -> str:
    was = _hm(since) if _day(since) == _day(back) else f"{_hm(since)} on {_day(since)}"
    it = "It was" if count == 1 else "They were"
    return f"Checked again: {_count_on(count, names)}, since {_hm(back)} IST. {it} not checked from {was}."


def status_reason(reason: engine.Reason) -> str:
    """Why an alert stopped or paused itself, as its card says it."""
    if reason.code == "fired_once":
        return f"Fired once at {_hm(reason.at)} on {_day(reason.at)}"
    if reason.code == "ended":
        last = reason.at - 1
        if _hm(reason.at) == "00:00":
            return f"Ended on {_day(last)}"
        return f"Ended at {_hm(reason.at)} on {_day(reason.at)}"
    if reason.code == "expired":
        return f"Contract expired on {_day(reason.at)}"
    if reason.code == splits.CODE:
        return splits.reason(reason.at)
    if reason.code == splits.ADJUSTED:
        return splits.adjusted_reason(*reason.at)
    if reason.code in position.ENDS:  # (the End, the product, the units it was set on)
        return position.ended(*reason.at)
    if reason.code == "fire_limit":
        return f"Fired {engine.FIRE_LIMIT} times today; paused so Telegram is not flooded"
    raise ValueError(f"not a stop reason: {reason.code!r}")


_NOTES = {
    conditions.WAITING_CLOSE: "Waiting for the previous close",
    conditions.WAITING_OPEN: "Waiting for today's open",
    conditions.WAITING_VWAP: "Waiting for the day's VWAP",
    conditions.UNREACHABLE: "This fall would take the price below 0.01, so it cannot happen today",
    figures.WAITING_OI: "Waiting for open interest from Upstox",
    figures.WAITING_IV: "Waiting for this option's IV",
    figures.WAITING_GREEKS: "Waiting for this option's delta",
    figures.IV_UNIT_UNSET: "Not checked: the server no longer says which unit Upstox's IV comes in",
    figures.OI_UNREACHABLE: "Open interest cannot fall this far from where it started today",
    volume.WAITING_VOLUME: "Waiting for the day's volume from Upstox",
    volume.WARMING_LATE: "Too little of today's session is left to work out the usual volume. It "
    "checks again on the next trading day",
    volume.SHORT_HISTORY: "Fewer than 5 earlier sessions with volume, so there is no average to "
    "compare with yet",
    book.BASE_CHANGED: "The previous close changed, so the level was worked out again",
    unjudged.NO_PRICES: "No prices from Upstox for this instrument yet",
    unjudged.NO_QUOTE: lambda source: f"Waiting for the first {source} from the price feed",
    **{code: said for module in MODULES.values() for code, said in module.NOTES.items()},
}


#: A time alert's card (desk.py): its expiry days not known, or none in the contract list.
EXPIRY_UNKNOWN = (
    "Expiry days not known yet: the contract list could not be read. It is read again every 5 "
    "minutes."
)


def no_expiry(symbol: str) -> str:
    """The card of an alert on an underlying's expiry days when it has none: the cause, that it
    is never sent, and the edit that makes it work (review L3)."""
    return (
        f"No expiry day for {clean(symbol, 40)} in the contract list, so it is never sent. Edit "
        "it and pick Trading days."
    )


def no_expiry_refusal(symbol: str) -> str:
    name = clean(symbol, 40)
    return (
        f"{name} has no options or futures in the contract list, so it has no expiry days. Pick "
        "trading days."
    )


def next_time(at: int, now: int) -> str:
    """'Next: 14:45', 'Next: Tue 14:45', 'Next: 1 Dec 14:45'."""
    return f"Next: {_when(at, now)}"


def time_note(reason: engine.Reason, session=None) -> str:
    """A time alert's note for today: not sent, and why (timed.NOTES)."""
    if reason.code == timed.OUTSIDE_SESSION:
        span = f" ({_hm(session.start)} to {_hm(session.end)})" if session is not None else ""
        return f"Not sent today: {_hm(reason.at)} is outside today's session{span}"
    if reason.code == timed.TIME_MISSED:
        return f"Not sent at {_hm(reason.at)}: market alerts were not running then"
    return f"Not sent at {_hm(reason.at)}: it could not be sent within 5 minutes of its time"


def note_words(reason: engine.Reason) -> str:
    """An alert's note for its card: what it waits for, or a candle it could not judge."""
    if reason.code == engine.NOT_CHECKED:
        return f"Not checked: the price feed paused during the {_hm(reason.at)} candle"
    if reason.code == engine.NOT_JUDGED:
        return f"Not checked: the close of the {_hm(reason.at)} candle on {_day(reason.at)}"
    if reason.code == volume.WARMING:
        return f"Warming up until {_hm(reason.at)}"
    if reason.code == volume.WAITING_AVERAGE:
        return f"Waiting for the {reason.at}-day average"
    said = _NOTES[reason.code]
    return said if isinstance(said, str) else said(reason.at)


#: Why the feed is down, by the state its last health message gave, with what to check.
_FEED_DOWN = {
    "token_rejected": "Upstox refused the price feed's token: put the current Analytics Token "
    "in the feed's token file",
    "no_token": "the price feed has no token: put the Analytics Token in the feed's token file",
    "stopped": "the price feed is stopped: start sudarshan-feed again",
    "closed": "the price feed's calendar says the market is closed",
}


def check_words(
    code: str,
    *,
    now: int,
    opens_at: int | None = None,
    since: int | None = None,
    feed: clock.Feed | None = None,
    auction: tuple[int, int] | None = None,
    quotes: bool = False,
) -> str:
    """The page's status line for a segment (clock.status), never a trade's gate result.

    ``opens_at`` is the next session's start (sessions.next_session), ``since`` when the feed
    went down, ``feed`` its last health: a feed that is stopped or refused needs the owner, so
    it is not called "reconnecting". ``auction`` is a CAS key's (from, close): its continuous
    end and when its price is expected (Session.end, Session.auction_close: "price at about
    15:30", X6j); ``quotes`` an alert on its bid or ask."""
    if code == clock.CLOSING_AUCTION and auction is not None:
        if quotes:
            return f"Closing auction · bid and ask are not checked after {_hm(auction[0])}"
        return f"Closing auction · price at about {_hm(auction[1])}"
    then = f" · checks from {_when(opens_at, now)}" if opens_at is not None else ""
    if code == clock.CLOSED_TODAY:
        return f"Market closed today{then}"
    if code == clock.OUTSIDE_HOURS:
        return f"Market closed{then}"
    if code == clock.NOT_OPEN_YET:
        return "The exchange has not opened this segment yet"
    if code == clock.CLOSED_BY_EXCHANGE:
        return "Closed by the exchange"
    if code == clock.FEED_DOWN:
        when = f" since {_hms(since)}" if since is not None else ""
        return f"Not checking{when} · {_feed_down(feed, now)}"
    return WATCHING


def _feed_down(feed: clock.Feed | None, now: int) -> str:
    heard = feed is not None and feed.heard_at is not None
    if not heard or now - feed.heard_at > clock.HEALTH_MAX_AGE_MS:
        return "the price feed is not answering: check that sudarshan-feed is running"
    return _FEED_DOWN.get(feed.state, "the price feed is reconnecting")


def _when(at: int, now: int) -> str:
    """'14:20' later today, 'Mon 09:15' within a week, '9 Nov 09:15' further on."""
    moment, today = datetime.fromtimestamp(at / 1000, IST), datetime.fromtimestamp(now / 1000, IST)
    if moment.date() == today.date():
        return f"{moment:%H:%M}"
    if moment.date() - today.date() < timedelta(days=7):
        return f"{moment:%a %H:%M}"
    return f"{moment.day} {moment:%b %H:%M}"


#: What an exchange of its own calendar is called in a sentence.
MARKETS = {"MCX": "MCX", "CDS": "NSE's currency market", "BCD": "BSE's currency market"}


def market_day(name: str, session, after, now: int) -> str:
    """When MCX, a currency market or one contract of theirs trades, for the form: 'MCX trades until
    23:55.', 'MCX opens at 17:00 today and trades until 23:55.', 'MCX is closed now. It opens Fri
    09:00 and trades until 23:55.' (``session``: today's, ``after``: the next one)."""
    if session is not None and now < session.end:
        until = f"trades until {_hm(session.end)}."
        if now >= session.start:
            return f"{name} {until}"
        return f"{name} opens at {_hm(session.start)} today and {until}"
    if after is None:
        return f"{name} is closed now."
    return f"{name} is closed now. It opens {_when(after.start, now)} and trades until {_hm(after.end)}."


def market_calendar(known: bool, followed: bool) -> str:
    """What the form adds while that market's own calendar is not read."""
    if known:
        return ""
    if followed:
        return "Upstox's calendar could not be read yet, so NSE's trading days are taken for it."
    return "Its own holidays are read from Upstox once an alert is set there."


def checks_at(alert: Alert) -> str | None:
    """'Checks at ₹100.05 (nearest tick)' when a fixed level is off the tick the master gave
    when the alert was set; None on it. A hint only: the engine checks the level itself."""
    cond = alert.cond
    if cond.up is None or alert.kind != "price":
        return None
    level = to_decimal(alert.params["level"])
    up, down = alert.grain.up(level), alert.grain.down(level)
    if up == down:
        return None
    up, down = amount(alert, edge_up(up, alert.per)), amount(alert, edge_up(down, alert.per))
    if cond.direction == UP:
        return f"Checks at {up} (nearest tick)"
    if cond.direction == DOWN:
        return f"Checks at {down} (nearest tick)"
    return f"Checks at {up} going up and {down} going down (nearest ticks)"


def condition(alert: Alert) -> str:
    """The alert's check, for its card: 'Crosses above ₹1,428.25', 'Bid crosses below ₹99.50',
    'Up 2% on the day', "Breaks today's high after 09:30", 'Crosses above VWAP'."""
    p = alert.params
    if alert.kind in MODULES:
        return MODULES[alert.kind].condition(alert)
    if alert.kind == "price":
        check = OP_WORDS[p["op"]]
        source = p.get("source", "ltp")
        if source != "ltp":
            check = f"{source.capitalize()} {check[0].lower()}{check[1:]}"
        return f"{check} {level(alert)}"
    if alert.kind == "move":
        way = {"up": "Up", "down": "Down", "either": "Up or down"}[p["direction"]]
        on = "from today's open" if p["base"] == "open" else "on the day"
        return f"{way} {p['percent']}% {on}"
    if alert.kind == "day_break":
        return f"Breaks today's {p['side']} after {p['after']}"
    if alert.kind == "time":
        return f"At {p['at']} on {'expiry' if p.get('days') == 'expiry' else 'trading'} days"
    if alert.kind == "oi":
        if p["what"] == "change":
            way = {"up": "up", "down": "down", "either": "up or down"}[p["direction"]]
            return f"Open interest {way} {p['percent']}% or more"
        state = BUILDUP_WORDS[p["what"]]
        return f"{state.capitalize()} with open interest {p['direction']} {p['percent']}% or more"
    if alert.kind == "iv":
        return f"IV {_lower(OP_WORDS[p['op']])} {p['level']}%"
    if alert.kind == "greek":
        return f"Delta {_lower(OP_WORDS[p['op']])} {p['level']}"
    if alert.kind == "volume":
        if p["way"] == volume.DAY:
            return f"Day's volume {p['times']} times the {p['days']}-day average"
        least = f", at least {quantity(p['floor'])}" if p.get("floor") else ""
        span = "1 minute" if p["window"] == 1 else f"{p['window']} minutes"
        return f"Volume in {span} {p['times']} times the usual{least}"
    return {"above": "Crosses above VWAP", "below": "Crosses below VWAP"}.get(
        p["direction"], "Crosses VWAP"
    )


def level(alert: Alert) -> str:
    """The level as the owner set it, grouped: '₹25,900.00', or '25,900.00' points for an index
    (a level finer than a paisa keeps its digits; the "Checks at" hint says where it checks)."""
    value, places = to_decimal(alert.params["level"]), 2 if alert.per == PER_RUPEE else 4
    if value.as_tuple().exponent >= -places:
        value = value.quantize(Decimal(1).scaleb(-places))
    return _number(value, _sign(alert))


def meta(alert: Alert, today: date) -> str:
    """How often, the wait between alerts and the end: 'Every time · wait 5 min · ends 20 Dec'."""
    parts = [_how_often(alert)]
    if alert.cooldown_ms:
        parts.append(f"wait {_span(alert.cooldown_ms // 1000)}")
    parts.append(_ending(alert, today))
    return " · ".join(parts)


def _how_often(alert: Alert) -> str:
    candle = alert.candle_min
    if alert.frequency == ONCE:
        if not alert.at_close:
            return "Once"
        return f"Once, at {'the day' if candle == DAY else f'a {candle}-min candle'}'s close"
    if alert.frequency == PER_CANDLE:
        return "Once a day" if candle == DAY else f"Once per {candle}-min candle"
    if alert.frequency == AT_CLOSE:
        return "At the day's close" if candle == DAY else f"At {candle}-min candle close"
    return "Every time"


def _span(seconds: int) -> str:
    """300 -> '5 min', 90 -> '1 min 30 s', 5400 -> '1 h 30 min'."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = (f"{hours} h" if hours else "", f"{minutes} min" if minutes else "",
             f"{secs} s" if secs else "")  # fmt: skip
    return " ".join(part for part in parts if part)


def _ending(alert: Alert, today: date) -> str:
    """'ends 20 Dec' (it works through that day), 'ends 20 Dec 14:30', 'until expiry 25 Nov' or
    'no end date'."""
    ends, expires = alert.ends_at, alert.expires_at
    if ends is not None and (expires is None or ends < expires):
        moment = datetime.fromtimestamp(ends / 1000, IST)
        if (moment.hour, moment.minute, moment.second) == (0, 0, 0):
            return f"ends {_on(moment.date() - timedelta(days=1), today)}"
        return f"ends {_on(moment.date(), today)} {moment:%H:%M}"
    if alert.expiry is not None:
        return f"until expiry {_on(alert.expiry, today)}"
    return "no end date"


def _on(day: date, today: date) -> str:
    """'20 Dec', with the year only when it is not this one."""
    return f"{day.day} {day:%b}" + (f" {day.year}" if day.year != today.year else "")


#: An alert whose key has sent nothing for a minute with the feed connected (design 2.3).
# ---- the screener's digests (M9.18, screener design 4.4, SV10) ----------------------------------------

SCREENER_NAME_MAX = 40
SCREENER_NAMED_MAX = 5
SCREENER_TITLE = "Screener"
SCREENER_MORE = "the Screener page has them"


def _pct(change: object) -> str:
    """'+1.20%' from the digest's Decimal string ('1.2', '-0.8'); '' when unknown."""
    value = to_decimal(change) if isinstance(change, str) else None
    if value is None:
        return ""
    shown = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{'+' if shown > 0 else ''}{shown}%"


def _screener_instrument(item: dict) -> str:
    """'RELIANCE ₹1,428.25 (+1.20%)', or just the name when no price came with it."""
    name = clean(item.get("symbol") or "", SCREENER_NAME_MAX)
    ltp = item.get("ltp")
    if not isinstance(ltp, int) or ltp <= 0:
        return name
    key = str(item.get("key") or "")
    sign = "" if key.partition("|")[0] in INDEX_SEGMENTS else "₹"
    text = f"{name} {_number(rupees(ltp), sign)}"
    pct = _pct(item.get("change"))
    return f"{text} ({pct})" if pct else text


def _screener_side(items: list, more: int, verb: str) -> str:
    named = [
        _screener_instrument(item) for item in items[:SCREENER_NAMED_MAX] if isinstance(item, dict)
    ]
    left = more + max(0, len(items) - SCREENER_NAMED_MAX)
    count = len(named) + left
    text = f"{quantity(count)} {verb}: " + ", ".join(named)
    if left:
        text += f" and {quantity(left)} more ({SCREENER_MORE})"
    return text


def screener_line(digest: dict, at: int) -> str:
    """The Telegram line of one screener digest, composed here and never in the screener:
    'Screener: 15-min EMA cross, 10:30 to 10:45 candle: 3 entered: RELIANCE ₹1,428.25 (+1.20%),
    SBIN ₹812.55 (+0.80%); 7 match now'. Pause and not-checked notes stay in the app."""
    name = clean(digest.get("screen") or "", SCREENER_NAME_MAX) or "screen"
    candle = digest.get("candle")
    when = (
        f"{_hm(int(candle[0]))} to {_hm(int(candle[1]))} candle"
        if isinstance(candle, list) and len(candle) == 2
        else f"{_hm(at)} check"
    )
    parts = []
    entered, exited = digest.get("entered") or [], digest.get("exited") or []
    if entered:
        parts.append(_screener_side(entered, int(digest.get("more_entered") or 0), "entered"))
    if exited:
        parts.append(_screener_side(exited, int(digest.get("more_exited") or 0), "left"))
    if not parts:
        parts.append("nothing new")
    matches = digest.get("matches")
    tail = f"; {quantity(int(matches))} match now" if isinstance(matches, int) else ""
    return f"{SCREENER_TITLE}: {name}, {when}: " + "; ".join(parts) + tail


def screener_detail(digest: dict) -> str:
    """The toast's second line: what entered and left, counts only."""
    entered = len(digest.get("entered") or []) + int(digest.get("more_entered") or 0)
    exited = len(digest.get("exited") or []) + int(digest.get("more_exited") or 0)
    parts = []
    if entered:
        parts.append(f"{quantity(entered)} entered")
    if exited:
        parts.append(f"{quantity(exited)} left")
    matches = digest.get("matches")
    if isinstance(matches, int):
        parts.append(f"{quantity(matches)} match now")
    return ", ".join(parts) if parts else "nothing new"


def screener_note(digest: dict) -> str:
    """The app's note (never Telegram): a late check, or alerts paused after this one."""
    notes = []
    late = digest.get("late_at")
    if isinstance(late, int):
        notes.append(f"checked late at {_hm(late)} after a restart")
    if digest.get("pause") is True:
        notes.append("alerts paused after this one; resume them on the Screener page")
    return "; ".join(notes)
