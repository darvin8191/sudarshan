"""How a figure is written for a chat (M17.3): with its unit, its sign and Indian grouping.

An AI app repeats what it is given, so every figure leaves here as the text the owner should read:
``+₹1,82,400.00``, ``1,300``, ``54.76%``, ``9 Nov 10:42``. A figure that is not known is ``None``
here and left out by the tools, never written as 0. Pure, integers and exact decimals only.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

IST = timezone(timedelta(hours=5, minutes=30))
MINUS = "−"  # the true minus, as every report of SUDARSHAN writes it
RUPEE = "₹"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _exact(value: object, places: str = "0.01") -> Decimal | None:
    """A number, or a ready one as text, rounded; None for anything else (not a number included)."""
    if not isinstance(value, int | float | Decimal | str) or isinstance(value, bool):
        return None
    try:
        exact = Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return exact if exact.is_finite() else None


def group(digits: str) -> str:
    """``182400`` as ``1,82,400``: the last three digits, then pairs."""
    head, tail = digits[:-3], digits[-3:]
    pairs: list[str] = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([part for part in (head, *pairs, tail) if part])


def _signed(text: str, negative: bool, zero: bool, signed: bool) -> str:
    if negative and not zero:
        return MINUS + text
    return f"+{text}" if signed and not zero else text


def rupees(paise: object, *, signed: bool = False) -> str | None:
    """Whole paise as ``₹1,82,400.00``; ``signed`` writes a gain with its plus."""
    if not isinstance(paise, int) or isinstance(paise, bool):
        return None
    whole, cents = divmod(abs(paise), 100)
    return _signed(f"{RUPEE}{group(str(whole))}.{cents:02d}", paise < 0, paise == 0, signed)


def money(value: object, *, signed: bool = False) -> str | None:
    """Rupees as a number (a service that answers in rupees) as ``₹1,82,400.00``."""
    exact = None if isinstance(value, str) else _exact(value)
    return None if exact is None else rupees(int(exact * 100), signed=signed)


def price(price_u: object, *, sign: str = RUPEE) -> str | None:
    """A price in ten-thousandths of a rupee: two decimals, or four where it has them (currency).
    ``sign`` is empty for an index, whose levels are points."""
    if not isinstance(price_u, int) or isinstance(price_u, bool):
        return None
    whole, rest = divmod(abs(price_u), 10_000)
    places = f"{rest // 100:02d}" if rest % 100 == 0 else f"{rest:04d}"
    return _signed(f"{sign}{group(str(whole))}.{places}", price_u < 0, price_u == 0, False)


def quantity(value: object) -> str | None:
    """A whole number of shares, contracts or trades: ``1,300``."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    return (MINUS if value < 0 else "") + group(str(abs(value)))


def percent(text: object, *, signed: bool = False) -> str | None:
    """A ready ratio (``"54.7600"`` or 54.76) as ``54.76%``."""
    exact = _exact(text)
    return None if exact is None else _signed(f"{abs(exact)}%", exact < 0, exact == 0, signed)


def ratio(
    text: object, places: str = "0.01", *, signed: bool = False, unit: str = ""
) -> str | None:
    """A ready ratio with no percent sign: a profit factor ``1.85``, an R ``+1.20R``."""
    exact = _exact(text, places)
    return None if exact is None else _signed(f"{abs(exact)}{unit}", exact < 0, exact == 0, signed)


def count(n: int, one: str, many: str | None = None) -> str:
    """``1 trade``, ``1,300 trades``."""
    return f"{quantity(n)} {one if n == 1 else many or one + 's'}"


def _moment(ms: object) -> datetime | None:
    if not isinstance(ms, int | float) or isinstance(ms, bool) or not 0 < ms < 4_102_444_800_000:
        return None
    return datetime.fromtimestamp(ms / 1000, IST)


def stamp(ms: object) -> str | None:
    """The time a reading was taken, whole: ``23 Dec 2026, 10:42:05 IST``."""
    at = _moment(ms)
    if at is None:
        return None
    return f"{at.day} {MONTHS[at.month - 1]} {at.year}, {at:%H:%M:%S} IST"


def when(ms: object, today: date) -> str | None:
    """A moment beside a figure: ``10:42`` today, ``9 Nov 10:42``, ``9 Nov 2025 10:42``."""
    at = _moment(ms)
    if at is None:
        return None
    if at.date() == today:
        return f"{at:%H:%M}"
    year = f" {at.year}" if at.year != today.year else ""
    return f"{at.day} {MONTHS[at.month - 1]}{year} {at:%H:%M}"


def day(value: object, today: date | None = None) -> str | None:
    """A YYYYMMDD day as ``Mon 9 Nov 2026``; the year is left out when it is this one."""
    found = day_of(value)
    if found is None:
        return None
    year = "" if today is not None and found.year == today.year else f" {found.year}"
    return f"{WEEKDAYS[found.weekday()]} {found.day} {MONTHS[found.month - 1]}{year}"


def day_of(value: object) -> date | None:
    """A YYYYMMDD whole number as a date, None when it is not one."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        return date(value // 10_000, value // 100 % 100, value % 100)
    except ValueError:
        return None


def day_key(value: date) -> int:
    return value.year * 10_000 + value.month * 100 + value.day


def day_at(ms: object) -> int | None:
    """The day a moment falls on in India, as YYYYMMDD."""
    at = _moment(ms)
    return None if at is None else day_key(at.date())


def held(seconds: object) -> str | None:
    """How long a trade was held: ``45 s``, ``23 min``, ``2 h 10 min``, ``3 days``."""
    if not isinstance(seconds, int) or isinstance(seconds, bool) or seconds < 0:
        return None
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    return count(hours // 24, "day")
