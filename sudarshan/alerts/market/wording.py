"""The small pieces every market alert's words are made of (words.py and the kinds). Pure.

A price has two decimals with Indian grouping: rupees for a traded instrument (₹1,428.25), plain
points for an index (25,903.15). A currency contract's has four (₹84.2575), and one foreign currency
priced in another has no rupee sign (EURUSD 1.0850). Times are IST.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sudarshan.alerts.market.evening import CROSS
from sudarshan.alerts.market.grain import PER_RUPEE, rupees
from sudarshan.alerts.market.kindbase import AT_CLOSE, DAY
from sudarshan.alerts.market.sessions import INDEX_SEGMENTS
from sudarshan.alerts.messages import quantity
from sudarshan.autologin.schedule import IST


def number(value: Decimal, sign: str = "") -> str:
    whole, _, frac = str(abs(value)).partition(".")
    text = quantity(int(whole)) + (f".{frac}" if frac else "")
    return f"{'-' if value < 0 else ''}{sign}{text}"


def sign(alert) -> str:
    """'₹' for what is priced in rupees."""
    foreign = getattr(alert, "grid", "").endswith(f"+{CROSS}")
    return "" if foreign or alert.segment in INDEX_SEGMENTS else "₹"


def amount(alert, paise: int) -> str:
    """'₹1,428.25' for a traded instrument, '25,903.15' (points) for an index; ``paise`` is in the
    alert's own unit (grain.per_rupee)."""
    return number(rupees(paise, getattr(alert, "per", PER_RUPEE)), sign(alert))


def figure(value: float, places: str = "0.01") -> Decimal:
    """A worked-out figure to the decimals shown: 71.2431 -> 71.24."""
    return Decimal(repr(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def hm(at: int) -> str:
    return datetime.fromtimestamp(at / 1000, IST).strftime("%H:%M")


def hms(at: int) -> str:
    return datetime.fromtimestamp(at / 1000, IST).strftime("%H:%M:%S")


def day_month(at: int) -> str:
    moment = datetime.fromtimestamp(at / 1000, IST)
    return f"{moment.day} {moment:%b}"


def lower(text: str) -> str:
    return f"{text[0].lower()}{text[1:]}"


def session_before(day: date, today: date) -> str:
    """Whose figure the session before's is: "yesterday's" only when that session was the
    calendar day before, else its day ("Fri 4 Dec's"), as the build-up board names it."""
    if day == today - timedelta(days=1):
        return "yesterday's"
    return f"{day:%a} {day.day} {day:%b}'s"


def close_lead(alert, name: str) -> str:
    """The Day candle judges the session's last trade, which is not the exchange's closing
    price (the last half hour's weighted average) and can be on the other side of the level."""
    if alert.candle_min == DAY:
        return f"{name} ended the day's trading"
    return f"{name} {alert.candle_min}-min candle closed"


def closing(alert) -> str:
    return "last trade " if alert.candle_min == DAY else "close "


def close_detail(alert, fire, value: str) -> str:
    if fire.span is None:
        return f"{closing(alert)}{value}"
    start, end = fire.span
    return f"{closing(alert)}{value} ({hm(start)} to {hm(end)})"


def auction_close(alert, fire, name: str, value: str) -> tuple[str, str, str]:
    """A fire on the closing auction's print, never passed off as an ordinary trade: (what leads
    the title, what ends it, the detail). At candle close the print is the last candle's close:
    'SBIN 15-min candle closed', and for the day 'SBIN auction close'."""
    detail, where = f"closing auction price {value}", " in the closing auction"
    if alert.frequency == AT_CLOSE and alert.candle_min == DAY:
        return f"{name} auction close", "", detail
    if alert.frequency == AT_CLOSE:
        name = f"{name} {alert.candle_min}-min candle closed"
        if fire.span is not None:
            detail += f" ({hm(fire.span[0])} to {hm(fire.span[1])})"
    return name, where, detail
