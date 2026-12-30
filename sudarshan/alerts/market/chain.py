"""An index's option chain, for the put-call ratio and max pain alerts (M10.2, D9). Pure.

**Which options.** The calls and the puts of the 21 strikes nearest the money of the index's nearest
expiry: 42 options, the window the screener places by the same rules (screener/universe.py, asked by
chains.py). It is placed on the index's first price of the session and stays there until the index
comes within three strikes of its outermost strike; then it is placed again around the index. On
an expiry day the chain is that day's; the next trading day it is the next expiry's.

**Which figures.** Each option's open interest from its latest frame, all 42 together once a second,
inside the index's session (09:15 to 15:30). Upstox sends an option only when something in it changes, so
one that has sent a frame since it is followed, and since the price feed last paused, may be silent for 10
minutes (QUIET_MS): its open interest is what it was. One whose only frame is from before it was followed
(the feed's snapshot of it) counts for 2 minutes. One option without a figure, and nothing is judged: a sum
with a leg missing is another figure, not a move. A strike with no open interest on one side (Upstox
sends 0 for "none") is left out on both, as the screener leaves it out, and the words then count the
strikes that are in; with more than four left out nothing is judged.

**One set of strikes at a time.** A put-call ratio over other strikes is another number, so a crossing
is counted only between two readings of the same strikes: after the window moves, a strike comes in or
goes out, or the day changes, the next reading only says where it stands. Max pain's three minutes
start again too. The set is kept in market.db with the alert's state (``pack``), so a restart goes on
from it.

- put-call ratio: the puts' open interest over the calls', in millionths, rounded down.
- max pain: the strike at which the options' writers would pay out least; the lower of two equal.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple

from sudarshan.alerts.market.grain import rupees
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.sessions import key_day
from sudarshan.alerts.market.wording import hm, number

#: ``Compiled.source`` of an alert judged on the chain's reading, and the mark of the frame that
#: carries one (book.on_tick): never a tick of the index.
SOURCE = "chain"
#: The indices whose chain the app offers, and the exchange their options are on.
UNDERLYINGS: Mapping[str, str] = {
    "NIFTY": "NFO",
    "BANKNIFTY": "NFO",
    "FINNIFTY": "NFO",
    "MIDCPNIFTY": "NFO",
    "SENSEX": "BFO",
    "BANKEX": "BFO",
}
#: Strikes each side of the money, the strikes that makes, and their calls and puts.
EACH_SIDE = 10
STRIKES = 2 * EACH_SIDE + 1
LEGS = 2 * STRIKES
#: The kinds judged on a chain (kinds/pcr.py, kinds/max_pain.py).
KINDS = frozenset({"pcr", "max_pain"})
#: The kind judged on the index's own IV, at the same instants (kinds/iv_rank.py), and the options of the
#: month-end it follows (ownyear.LEGS).
IV_KIND, IV_LEGS = "iv_rank", 10
#: Past this many strikes without open interest on one side nothing is judged.
MOST_EMPTY = 4
#: An option heard since it is followed counts this long without another frame.
QUIET_MS = 10 * 60_000
#: A put-call ratio is held in millionths.
SCALE = 1_000_000

UNREAD = "chain_unread"
NO_LIST = "chain_no_list"
NO_INDEX = "chain_no_index"
FIRST, LATE = "chain_first", "chain_late"
EMPTY = "chain_empty"
REFUSED = "chain_refused"
FAILED = "chain_failed"
#: A note: a candle whose close was not known, since the options' figures were not all there.
NO_CLOSE = "chain_no_close"

NOT_OFFERED = (
    "Put-call ratio and max pain alerts are set on an index: NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, "
    "SENSEX or BANKEX."
)


class Reading(NamedTuple):
    """What one chain says at one moment (epoch ms)."""

    at: int
    #: The expiry (YYYYMMDD) and the window's outermost strikes (paise).
    expiry: int
    low: int
    high: int
    #: The strikes in the figures (paise, ascending), out of ``of`` followed.
    used: tuple[int, ...]
    of: int
    #: Puts over calls, in ``SCALE``ths; the max pain strike and the index, in paise.
    pcr: int
    pain: int
    spot: int
    #: When this window was placed, if it was placed again since the session's first one.
    moved_at: int | None = None


class Seen(NamedTuple):
    """The strikes an alert's last reading was of, kept in its state (engine.State.derived)."""

    session: int
    expiry: int
    low: int
    high: int
    used: tuple[int, ...]
    #: Max pain: the strike it is known to stand at (it stayed there), the other one it is at now
    #: and since when.
    pain: int | None = None
    other: int | None = None
    since: int | None = None
    #: The last reading's time; None after a restart.
    at: int | None = None
    #: Put-call ratio: the first reading of these strikes, when it was past the alert's level already
    #: (that is not told), for as long as the ratio stands past it (kinds/pcr.py).
    past: int | None = None

    def same(self, session: int, reading: Reading) -> bool:
        """Whether ``reading`` is of the same strikes, in the same session."""
        return (self.session, self.expiry, self.low, self.high, self.used) == (
            session, reading.expiry, reading.low, reading.high, reading.used)  # fmt: skip


def seen_of(session: int, reading: Reading) -> Seen:
    return Seen(session, reading.expiry, reading.low, reading.high, reading.used)


_TAG = "chain"


def pack(seen: Seen) -> list:
    """What market.db keeps of it (``alert_state.base``): the strikes and where max pain stood. A
    stay that was not over is not kept: nobody saw the time between."""
    return [_TAG, *seen[:4], list(seen.used), seen.pain, seen.past]


def unpack(kept: Any) -> Seen | None:
    """``pack``'s list back; None for anything else."""
    if not isinstance(kept, list) or len(kept) != 8 or kept[0] != _TAG:
        return None
    _, session, expiry, low, high, used, pain, past = kept
    return Seen(int(session), int(expiry), int(low), int(high), tuple(int(s) for s in used),
                None if pain is None else int(pain),
                past=None if past is None else int(past))  # fmt: skip


def followed(alerts: Iterable[tuple[str, str]]) -> frozenset[str]:
    """The instruments that Active alerts of these (instrument key, kind) follow, for the limit: each
    one's own, and the 42 options of every index with an alert on its chain (10 of its month-end for one
    on its own IV), by their place in the window: which contracts they are changes with the index, how
    many does not."""
    own, chained = set(), set()
    for key, kind in alerts:
        own.add(key)
        if kind in KINDS:
            chained |= {f"{key} option {n}" for n in range(1, LEGS + 1)}
        elif kind == IV_KIND:
            chained |= {f"{key} month-end option {n}" for n in range(1, IV_LEGS + 1)}
    return frozenset(own | chained)


def refuses(symbol: str, segment: str) -> str | None:
    """Why these alerts are not set on an instrument; None for an index whose chain is offered."""
    offered = segment.endswith("_INDEX") and symbol.strip().upper() in UNDERLYINGS
    return None if offered else NOT_OFFERED


def unread(alert, market) -> Waiting | str | None:
    """Why the chain cannot be judged now; None when its reading is there."""
    found = market.chains.get(alert.symbol, UNREAD)
    return None if found.__class__ is Reading else found


# ---- the words ---------------------------------------------------------------------------------


def ratio(value: int, level: int | None = None) -> str:
    """'1.21'; with more decimals when two would read as the level it is not at (1.1996 is not
    1.20)."""
    for places in (2, 3, 4, 6):
        text = (Decimal(value) / SCALE).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
        if level is None or value == level or text * SCALE != level:
            break
    return str(text)


def strike(paise: int) -> str:
    """'26,000', or '292.5' for a strike between whole points."""
    points = rupees(paise)
    return number(points.quantize(Decimal(1)) if points == int(points) else points.normalize())


def of_strikes(used: int, of: int) -> str:
    """'of the 21 strikes nearest the money', or, with some left out, 'of 20 of the 21 strikes
    nearest the money (the others have no open interest)'."""
    if used == of:
        return f"of the {of} strikes nearest the money"
    left = "the other has" if of - used == 1 else "the others have"
    return f"of {used} of the {of} strikes nearest the money ({left} no open interest)"


def expiry(day: int) -> str:
    """'expiry 29 Dec'."""
    when: date = key_day(day)
    return f"expiry {when.day} {when:%b}"


def where(reading: Reading) -> str:
    """'at 10:42, strikes 25,500 to 26,500, expiry 29 Dec', and from when these strikes are followed
    when they moved with the index today."""
    since = f" (followed from {hm(reading.moved_at)})" if reading.moved_at is not None else ""
    return (f"at {hm(reading.at)}, strikes {strike(reading.low)} to {strike(reading.high)}{since}, "
            f"{expiry(reading.expiry)}")  # fmt: skip


def _some(detail, one: str, more: str) -> str:
    count, of = detail
    return f"{count} of the {of} {one if count == 1 else more}"


NOTES = {
    UNREAD: "Looking up the options nearest the money",
    NO_LIST: "Not checking: the options of this index could not be read from the contract list. It is "
    "read again every 5 minutes",
    NO_INDEX: "Waiting for a fresh price of the index, which picks the strikes",
    FIRST: lambda d: (
        "Waiting for "
        + _some(
            d,
            "options nearest the money to send its figures",
            "options nearest the money to send their figures",
        )
    ),
    LATE: lambda d: (
        "Not checking: "
        + _some(
            d,
            "options nearest the money has sent nothing for 10 minutes",
            "options nearest the money have sent nothing for 10 minutes",
        )
    ),
    EMPTY: lambda d: (
        "Not checking: "
        + _some(
            d,
            "strikes nearest the money has no open interest yet",
            "strikes nearest the money have no open interest yet",
        )
    ),
    REFUSED: f"Not checking: the price feed cannot take {LEGS} more options now. It is asked again "
    "every 10 minutes",
    FAILED: "Not checking: the option chain could not be worked out after an unexpected failure. The "
    "alert service's journal has the cause",
    NO_CLOSE: lambda at: (
        f"Not checked: the options' figures were not all there at the close of the {hm(at)} candle"
    ),
}
