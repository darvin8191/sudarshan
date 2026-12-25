"""What a kind of market alert is made of (M10.2). Pure.

spec.py, conditions.py and every module under kinds/ take these names from here, so a kind's module
never imports the modules that read the registry. spec and conditions pass them on under their own
names, as they always had them.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, NamedTuple, Protocol

from sudarshan.alerts.market.grain import Grain

#: How a condition fires: on a move across its level, on every value that meets it, or on each
#: new break of a day high or low (a level check whose every hit is a new event); a time alert has
#: no condition on the price, only a clock time (timed.py). "Reaches" (a volume spike, a break of
#: the previous day's high or low) fires when its value is first past its edge, the first value of
#: a session counting as from this side of it, and again only after it has been back.
CROSS, LEVEL, BREAK, TIME, REACH = "cross", "level", "break", "time", "reach"
#: Which way, matching the engine's sides (-1 below, 0 at, 1 above).
UP, DOWN, EITHER = 1, -1, 0
ONCE, PER_CANDLE, AT_CLOSE, EVERY_TIME = "once", "per_candle", "at_close", "every_time"
FREQUENCIES = (ONCE, PER_CANDLE, AT_CLOSE, EVERY_TIME)
#: Candle choices in minutes; 0 is the day (the whole session).
DAY = 0
CANDLES = (1, 5, 15, 30, 60, DAY)
#: The words a kind's direction choice comes in, and the way each means.
DIRECTIONS = {"above": UP, "below": DOWN, "either": EITHER}
#: An edge no value reaches: the level is not there yet (before the start time, or unseeded).
NEVER = 1 << 62


class SpecError(ValueError):
    """A definition the engine cannot run; ``message`` is for the owner, ``field`` for the form."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True, slots=True)
class Compiled:
    """What a kind's parameters mean to the engine."""

    mode: str
    direction: int
    source: str = "ltp"
    #: Fixed edges in paise (a price level); None when a condition derives them from the feed.
    up: int | None = None
    down: int | None = None
    #: The feed mode the alert needs: "ltpc" (last price and previous close), "option_greeks"
    #: (an option's open interest, IV and Greeks) or "full".
    feed: str = "ltpc"
    #: A kind's own numbers (conditions.py): a % move's factors, a day break's start offset.
    extra: tuple = ()
    #: Judged only when its candle closes, whatever "how often" says (an indicator).
    closes: bool = False


@dataclass(frozen=True, slots=True)
class Kind:
    #: (params, segment, grain, the day the alert is set): the day's own session hours apply.
    check: Callable[[Any, str, Grain, date | None], dict[str, Any]]
    compile: Callable[[Mapping[str, Any], Grain, str], Compiled]
    #: Words for this kind's check in a sentence ("Every time on '% move' needs ...").
    words: Callable[[Mapping[str, Any]], str]
    frequency: str
    candle: int | None = None
    wait_s: int = 0
    #: Why "At candle close" makes no sense for the kind, when it does not.
    no_close: str | None = None
    #: The only frequencies the kind takes (once per candle with the Day candle only), and the
    #: words for any other; None: every frequency.
    frequencies: tuple[str, ...] | None = None
    frequency_words: str = ""
    #: The candles the kind takes, and the words for any other; None: every candle.
    candles: tuple[int, ...] | None = None
    candle_words: str = ""
    #: Judged at its candle's close whatever "how often" says, so it always has a candle.
    closes: bool = False
    #: (symbol, segment) -> why the kind is not set on that instrument, for the owner; None: it is.
    refuses: Callable[[str, str], str | None] | None = None


class Edges(NamedTuple):
    value: int
    up: int
    down: int
    #: The condition's working values for the session, kept in the alert's state.
    derived: tuple | None = None
    #: For the words: a % move's base, or the day's high or low before this value.
    base: int | None = None
    #: The last trade, when ``value`` is not it (a day high taken from the feed's own high).
    price: int | None = None
    #: An open interest alert's words (engine.Fire.figure).
    figure: tuple | None = None
    #: The side the value before stood on, for an alert that has none of its own yet (an
    #: indicator's, from the closed candles behind it).
    before: int | None = None
    #: What is measured has changed since the value before (engine.Obs.anew).
    anew: bool = False


class Waiting(NamedTuple):
    """What a condition waits for, with a figure of its own for the words (book.waiting_reason);
    a condition with no figure to give answers the bare code."""

    code: str
    detail: Any = None


class KindModule(Protocol):
    """What a module under kinds/ gives the engine, the words and the runtime. The registry holds
    each module by its ``NAME``; nothing else has to name it."""

    NAME: str
    KIND: Kind
    #: Whether the closing auction's print and an index's closing value are judged, as a price
    #: level's and a % move's are (book.py).
    LAST_VALUES: bool
    #: Waiting code -> its words on the card, or a function of the code's detail.
    NOTES: Mapping[str, Any]
    #: The waiting code while the candles it ``needs`` have not been read at all.
    UNREAD: str

    @staticmethod
    def needs(alert) -> tuple[int, int] | None:
        """(candle minutes, how many closed candles) the alert reads before it can be judged (0
        minutes: day candles), or None."""

    #: Optional, ``unread(alert, market)``: why the alert cannot be judged now, whatever the next
    #: trade says (a waiting code, or None), for a kind that knows it without one (a position's).
    #: Optional, ``standing(alert, state)``: what the card says while the alert is judged, but will not
    #: tell what the owner may be waiting for (a ratio past its level since the open), or None.
    #: Optional, ``ended(end, params)``: the words of a stop its own part of the runtime made.

    @staticmethod
    def edges(alert, state, frame, value: int, at: int, market, past) -> Edges | Waiting | str:
        """The edges of the condition at this trade, or what it waits for."""

    @staticmethod
    def settle(alert, fire):
        """The fire as it is recorded and told: its value and level in paise."""

    @staticmethod
    def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
        """The fire's title and detail (words.describe)."""

    @staticmethod
    def amounts(alert, fire) -> tuple[str, str]:
        """The fire's value and level as History keeps them."""

    @staticmethod
    def condition(alert) -> str:
        """The alert's check for its card (words.condition)."""

    @staticmethod
    def today_words(alert, past, market, today: date) -> str | None:
        """Today's own level in words, where the condition does not say it ("Today's level:
        ₹812.40, yesterday's high"); None while it is not known, or when there is none to say."""
