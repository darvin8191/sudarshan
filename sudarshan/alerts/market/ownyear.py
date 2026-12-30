"""NIFTY's and BANKNIFTY's own IV in its last year: what a reading is, the year it is placed in, and the
words (M10.2, D9). Pure; ivs.py reads the year and follows the options, ivstrikes.py works out today's
IV, and kinds/iv_rank.py judges it.

**The year** is the last 252 sessions before today the screener's closing record holds an ATM IV of, 60 at
least, or there is no place. A day worked out later from closing prices is counted, and always said:
"of its last 126 sessions (9.80% to 21.40%), 120 worked out from closing prices".

IVs are whole hundredths of a per cent (1342 for 13.42%), so a place is worked out by India VIX's own
functions (kinds/vix_rank.py) from the same kind of numbers.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.sessions import key_day

#: The indices whose own IV the record keeps.
UNDERLYINGS = ("NIFTY", "BANKNIFTY")
SEGMENT = "NSE_INDEX"
#: Sessions in a year, and the fewest that place anything (kinds/vix_rank.py).
YEAR_SESSIONS, MIN_SESSIONS = 252, 60
#: Strikes followed each side of the money, and the options that makes.
EACH_SIDE = 2
LEGS = 2 * (2 * EACH_SIDE + 1)

UNREAD, NO_LIST, NO_INDEX = "iv_unread", "iv_no_list", "iv_no_index"
FIRST, LATE, EMPTY = "iv_first", "iv_late", "iv_empty"
REFUSED, FAILED = "iv_refused", "iv_failed"
YEAR_UNREAD, YEAR_OFF, FEW, FLAT = "iv_year_unread", "iv_year_off", "iv_year_few", "iv_year_flat"


class Own(NamedTuple):
    """An index's own year: its IVs in hundredths of a per cent, lowest first."""

    closes: tuple[int, ...]
    #: How many of them were worked out from closing prices.
    worked_out: int
    #: When it was read (epoch ms): another read is another year.
    stamp: int

    @property
    def low(self) -> int:
        return self.closes[0]

    @property
    def high(self) -> int:
        return self.closes[-1]


class Reading(NamedTuple):
    """What an index's own IV is at one moment (epoch ms)."""

    at: int
    #: The month-end (YYYYMMDD) and the ATM strike (paise) it is of.
    expiry: int
    strike: int
    #: In hundredths of a per cent.
    iv: int
    spot: int
    year: Own


class Unread(RuntimeError):
    """The screener could not be asked, or its answer could not be read; ``off``: it keeps no record."""

    def __init__(self, why: str, off: bool = False):
        super().__init__(why)
        self.off = off


def parse(data: Any, stamp: int) -> dict[str, Own | Waiting]:
    """The screener's answer: each index's year, or how many days it has while they are too few."""
    days = data.get("days") if isinstance(data, Mapping) else None
    if not isinstance(days, Mapping):
        raise Unread("its answer could not be read")
    found: dict[str, Own | Waiting] = {}
    for name in UNDERLYINGS:
        rows = days.get(name)
        if not isinstance(rows, list) or not all(_is_day(row) for row in rows):
            raise Unread("its answer could not be read")
        year = rows[-YEAR_SESSIONS:]
        if len(year) < MIN_SESSIONS:
            found[name] = Waiting(FEW, len(year))
            continue
        found[name] = Own(tuple(sorted(iv for _, iv, _ in year)), sum(w for *_, w in year), stamp)
    return found


def _is_day(row: Any) -> bool:
    if not isinstance(row, list) or len(row) != 3 or any(type(part) is not int for part in row):
        return False
    return row[1] > 0 and row[2] in (0, 1)


def set_from(today: date, days: int, is_trading_day: Callable[[date], bool]) -> date | None:
    """The first trading day an alert can be set on when the record holds ``days`` sessions before
    ``today`` and adds one each session; None past two years (a calendar that knows no session)."""
    short, day = MIN_SESSIONS - days, today
    for _ in range(730):
        short -= bool(is_trading_day(day))  # today's is recorded at 15:25, and counts from tomorrow
        day = date.fromordinal(day.toordinal() + 1)
        if short <= 0 and is_trading_day(day):
            return day
    return None


def too_few(name: str, days: int, start: date | None, filling: bool) -> str:
    """Why an alert cannot be set yet, and from when it can."""
    kept = f"{days or 'none'} {'is' if days == 1 else 'are'} kept so far"
    when = ""
    if start is not None:
        when = f" One is added each trading day, so it can be set from {start:%a} {start.day} {start:%b %Y}."
    sooner = (
        " The days before are read from Upstox in the evening, which can bring it forward: try again "
        "tomorrow." if filling else ""
    )  # fmt: skip
    return (
        f"{name}'s own IV rank needs {MIN_SESSIONS} sessions of its IV, and {kept}.{when}{sooner}"
    )


WORDS = {
    "off": "SUDARSHAN's daily record is switched off on the server, so {name}'s own IV of the last year is "
    "not kept. Switch it on there, then set this alert.",
    "unread": "{name}'s own IV of the last year could not be read just now, so this was not saved. Try "
    "again in a minute.",
}


# ---- the words ---------------------------------------------------------------------------------


def percent(hundredths: int) -> str:
    """'13.42%'."""
    return f"{hundredths / 100:.2f}%"


def of_year(figure: tuple[int, int, int, int]) -> str:
    """'of its last 126 sessions (9.80% to 21.40%), 120 worked out from closing prices'."""
    sessions, low, high, worked = figure
    which = (
        ""
        if not worked
        else f", {'all' if worked == sessions else worked} worked out from closing prices"
    )
    return f"of its last {sessions} sessions ({percent(low)} to {percent(high)}){which}"


def expiry(day: int) -> str:
    """'29 Dec expiry'."""
    when = key_day(day)
    return f"{when.day} {when:%b} expiry"


NOTES = {
    UNREAD: "Looking up the options its IV is worked out on",
    NO_LIST: "Not checking: the options of this index could not be read from the contract list. It is "
    "read again every 5 minutes",
    NO_INDEX: "Waiting for a fresh price of the index, which picks the strike",
    FIRST: "Waiting for the call and the put at the money to send their first figures",
    LATE: "Not checking: the call or the put at the money has sent nothing for 2 minutes",
    EMPTY: "Not checking: Upstox gives no IV for the call or the put at the money now",
    REFUSED: f"Not checking: the price feed cannot take {LEGS} more options now. It is asked again "
    "every 10 minutes",
    FAILED: "Not checking: its IV could not be worked out after an unexpected failure. The alert "
    "service's journal has the cause",
    YEAR_UNREAD: "Waiting for its IV of the last year from SUDARSHAN's daily record",
    YEAR_OFF: "Not checking: SUDARSHAN's daily record is switched off on the server, so its IV of the "
    "last year is not kept",
    FEW: lambda n: (
        f"Not checking: its IV is kept for {n or 'no'} session{'' if n == 1 else 's'}, and its place in "
        f"the year needs {MIN_SESSIONS}"
    ),
    FLAT: "Not checking: its IV was the same on every day of the last year, so it has no rank",
}
#: The reasons that are one index's own (unjudged.py); the year's hold up both alike.
OF_AN_INDEX = frozenset({UNREAD, NO_LIST, NO_INDEX, FIRST, LATE, EMPTY, FEW, FLAT})
OF_THE_RECORD = frozenset({YEAR_UNREAD, YEAR_OFF})
