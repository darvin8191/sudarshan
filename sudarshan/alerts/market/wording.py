"""The small pieces every market alert's words are made of (words.py and the kinds). Pure.

A price has two decimals with Indian grouping: rupees for a traded instrument (₹1,428.25), plain
points for an index (25,903.15). Times are IST.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sudarshan.alerts.market.grain import rupees
from sudarshan.alerts.market.sessions import INDEX_SEGMENTS
from sudarshan.alerts.messages import quantity
from sudarshan.autologin.schedule import IST


def number(value: Decimal, sign: str = "") -> str:
    whole, _, frac = str(abs(value)).partition(".")
    text = quantity(int(whole)) + (f".{frac}" if frac else "")
    return f"{'-' if value < 0 else ''}{sign}{text}"


def amount(alert, paise: int) -> str:
    """'₹1,428.25' for a traded instrument, '25,903.15' (points) for an index."""
    return number(rupees(paise), "" if alert.segment in INDEX_SEGMENTS else "₹")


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
