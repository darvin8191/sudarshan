"""Everything a screen can say: fields, indicators, operators, universes, their units and limits.

One table for the checker (spec), the engine, the words and the phone's builder, so the four cannot
disagree. Pure: no I/O.

Units (types.py): a typed number takes the unit of what it is compared with, so ``close > 2500.03``
reads the number as rupees and compares in paise, and ``change_pct >= 2`` reads 2 as a percent.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction

from sudarshan.screener.types import (
    DAY,
    DELTA,
    GAMMA,
    MINUTE_TFS,
    NUM,
    ONCE_A_DAY,
    PAISE,
    PCT,
    QTY,
    RUPEES,
    STATE,
    TF,
    WEEK,
    plain,
)

SCHEMA = 1
NAME_MAX = 60
LIST_NAME_MAX = 64
MAX_CLAUSES = 20
MAX_DEPTH = 3
MAX_INSTANCES = 12
#: The most candles of each size a line may ask for (a series is capped at 1,600). While past days
#: are switched on, 15, 30, 60, 120 and 240-minute candles are made from the 15-minute candles kept
#: of 90 trading days (history/m15.py): 90 days of 7 sixty-minute candles is 630. The other minute
#: sizes start afresh each morning, whatever a line may ask for (30 days of 1-minute bars, 21
#: trading days, would give what stands here).
KEPT: dict[TF, int] = {
    1: 1600, 2: 1600, 3: 1600, 5: 1575, 10: 798, 15: 1600, 20: 399, 30: 1170,
    60: 630, 120: 360, 240: 180, DAY: 1600, WEEK: 320,
}  # fmt: skip

TF_WORDS: dict[TF, str] = {tf: f"{tf}-min" for tf in MINUTE_TFS} | {DAY: "day", WEEK: "week"}


def candles_of(tf: TF) -> str:
    """'15-min candles', 'day candles'."""
    return f"{TF_WORDS[tf]} candles"


# ---- what a candle or the session offers ------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FieldSpec:
    unit: str
    #: True: read from a candle (takes a timeframe and an offset). False: a level of the session.
    candle: bool
    words: str


FIELDS: dict[str, FieldSpec] = {
    "open": FieldSpec(PAISE, True, "Open"),
    "high": FieldSpec(PAISE, True, "High"),
    "low": FieldSpec(PAISE, True, "Low"),
    "close": FieldSpec(PAISE, True, "Close"),
    "volume": FieldSpec(QTY, True, "Volume"),
    "oi": FieldSpec(QTY, True, "Open interest"),
    "vwap": FieldSpec(PAISE, True, "VWAP"),
    "change_pct": FieldSpec(PCT, True, "% change from the previous close"),
    "turnover": FieldSpec(RUPEES, True, "Turnover"),
    "prev_close": FieldSpec(PAISE, False, "Previous close"),
    "day_open": FieldSpec(PAISE, False, "Day open"),
    "day_high": FieldSpec(PAISE, False, "Day high"),
    "day_low": FieldSpec(PAISE, False, "Day low"),
    "prev_day_high": FieldSpec(PAISE, False, "Yesterday's high"),
    "prev_day_low": FieldSpec(PAISE, False, "Yesterday's low"),
    "prev_day_close": FieldSpec(PAISE, False, "Yesterday's close"),
    # M9.1 D4: the last week and the last calendar month before today's
    "prev_week_high": FieldSpec(PAISE, False, "Last week's high"),
    "prev_week_low": FieldSpec(PAISE, False, "Last week's low"),
    "prev_week_close": FieldSpec(PAISE, False, "Last week's close"),
    "prev_month_high": FieldSpec(PAISE, False, "Last month's high"),
    "prev_month_low": FieldSpec(PAISE, False, "Last month's low"),
    "prev_month_close": FieldSpec(PAISE, False, "Last month's close"),
    "year_high": FieldSpec(PAISE, False, "52-week high"),
    "year_low": FieldSpec(PAISE, False, "52-week low"),
    "gap_pct": FieldSpec(PCT, False, "Opening gap %"),
}
#: Session levels that move with every candle: a cross against them can never be told.
RUNNING_LEVELS = frozenset({"day_open", "day_high", "day_low"})
#: Session levels that need the day candles.
DAY_LEVELS = frozenset(
    {"day_open", "day_high", "day_low", "prev_day_high", "prev_day_low", "prev_day_close", "gap_pct"}
)  # fmt: skip

#: Session levels that need days before today, and how many day candles (today's among them) hold
#: them (M9.1 D4): yesterday; the 52 weeks; a week and a month up to the day before they began.
PAST_LEVELS: dict[str, int] = {
    "prev_day_high": 2, "prev_day_low": 2, "prev_day_close": 2, "year_high": 246, "year_low": 246,
    "prev_week_high": 7, "prev_week_low": 7, "prev_week_close": 7,
    "prev_month_high": 23, "prev_month_low": 23, "prev_month_close": 23,
}  # fmt: skip

PRICE_SOURCES = ("close", "open", "high", "low", "hl2", "hlc3", "ohlc4")
VOLUME_SOURCES = ("volume", "oi", "obv")
SOURCES = (*PRICE_SOURCES, *VOLUME_SOURCES)


# ---- indicators -------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Param:
    name: str
    kind: str  # "int" | "dec" | "choice"
    default: object
    low: Fraction | int | None = None
    high: Fraction | int | None = None
    choices: tuple = ()
    words: str = ""


@dataclass(frozen=True, slots=True)
class IndSpec:
    label: str
    #: "library": over openalgo.ta (counts toward the 12 instances); "price": the screener's own.
    family: str
    params: tuple[Param, ...]
    outs: tuple[str, ...]
    #: Unit of each output; "source" follows the ``source`` parameter.
    units: Mapping[str, str]
    #: Candles before the value counts as ready (types.WARMING).
    warmup: Callable[[Mapping, str], int]
    title: Callable[[Mapping], str]
    #: Timeframes it can be read on; None: any.
    tfs: tuple | None = None
    #: Output values that mean something to read: {"direction": {-1: "up trend", 1: "down trend"}}.
    meanings: Mapping[str, Mapping[int, str]] | None = None

    @property
    def default_out(self) -> str:
        return self.outs[0]

    def param(self, name: str) -> Param | None:
        for item in self.params:
            if item.name == name:
                return item
        return None

    def unit(self, params: Mapping, out: str) -> str:
        unit = self.units[out]
        if unit != "source":
            return unit
        return QTY if params.get("source") in VOLUME_SOURCES else PAISE


def _length(default: int, low: int = 1, high: int = 500, name: str = "length") -> Param:
    return Param(name, "int", default, low, high, words=name.replace("_", " "))


def _dec(name: str, default: str, low: str, high: str) -> Param:
    return Param(name, "dec", Fraction(default), Fraction(low), Fraction(high), words=name)


def _source(default: str = "close", choices: tuple = SOURCES) -> Param:
    return Param("source", "choice", default, choices=choices, words="source")


def _times(factor: int, name: str = "length"):
    return lambda p, out: factor * p[name]


def _fixed(unit: str, *outs: str) -> dict[str, str]:
    return dict.fromkeys(outs, unit)


def _hma_warmup(p: Mapping, out: str) -> int:
    return p["length"] + math.ceil(math.sqrt(p["length"]))


def _named(label: str, *names: str) -> Callable[[Mapping], str]:
    """'EMA 20', 'MACD 12, 26, 9': the label and the parameters, in their order."""

    def title(p: Mapping) -> str:
        shown = [
            plain(p[name]) if isinstance(p[name], Fraction) else str(p[name])
            for name in names
            if name in p
        ]
        return f"{label} {', '.join(shown)}" if shown else label

    return title


_CLASSIC = ("P", "R1", "R2", "R3", "S1", "S2", "S3")
_CPR = ("P", "TC", "BC")
_PRICE_ONLY = ("close", "open", "high", "low")
#: An opening range is built from whole candles of 60 minutes at most.
_MINUTES = tuple(tf for tf in MINUTE_TFS if tf <= 60)

IND: dict[str, IndSpec] = {
    "sma": IndSpec("SMA", "library", (_length(20), _source()), ("value",),
                   {"value": "source"}, _times(1), _named("SMA", "length")),
    "wma": IndSpec("WMA", "library", (_length(20), _source()), ("value",),
                   {"value": "source"}, _times(1), _named("WMA", "length")),
    "vwma": IndSpec("VWMA", "library", (_length(20), _source("close", PRICE_SOURCES)), ("value",),
                    {"value": PAISE}, _times(1), _named("VWMA", "length")),
    "ema": IndSpec("EMA", "library", (_length(20), _source()), ("value",),
                   {"value": "source"}, _times(3), _named("EMA", "length")),
    "hma": IndSpec("HMA", "library", (_length(20),), ("value",), {"value": PAISE},
                   _hma_warmup, _named("HMA", "length")),
    "tema": IndSpec("TEMA", "library", (_length(20),), ("value",), {"value": PAISE},
                    _times(9), _named("TEMA", "length")),
    "rsi": IndSpec("RSI", "library", (_length(14, 2, 200),), ("value",), {"value": NUM},
                   _times(7), _named("RSI", "length")),
    "macd": IndSpec("MACD", "library",
                    (_length(12, 1, 200, "fast"), _length(26, 2, 400, "slow"),
                     _length(9, 1, 200, "signal")),
                    ("macd", "signal", "hist"), _fixed(PAISE, "macd", "signal", "hist"),
                    lambda p, out: 3 * p["slow"] + 3 * p["signal"],
                    _named("MACD", "fast", "slow", "signal")),
    "stochastic": IndSpec("Stochastic", "library",
                          (_length(14, 1, 200, "k"), _length(3, 1, 50, "d"),
                           _length(3, 1, 50, "smooth")),
                          ("k", "d"), _fixed(NUM, "k", "d"),
                          lambda p, out: p["k"] + p["d"] + p["smooth"],
                          _named("Stochastic", "k", "d", "smooth")),
    "supertrend": IndSpec("Supertrend", "library",
                          (_length(10, 1, 100, "atr_length"), _dec("factor", "3", "0.5", "10")),
                          ("value", "direction"), {"value": PAISE, "direction": NUM},
                          _times(7, "atr_length"), _named("Supertrend", "atr_length", "factor"),
                          meanings={"direction": {-1: "up trend", 1: "down trend"}}),
    "bbands": IndSpec("Bollinger Bands", "library",
                      (_length(20, 2, 500), _dec("mult", "2", "0.1", "10")),
                      ("upper", "middle", "lower", "pct_b", "width"),
                      {"upper": PAISE, "middle": PAISE, "lower": PAISE, "pct_b": NUM, "width": NUM},
                      _times(1), _named("Bollinger Bands", "length", "mult")),
    "adx": IndSpec("ADX", "library", (_length(14, 2, 100),), ("adx", "plus_di", "minus_di"),
                   _fixed(NUM, "adx", "plus_di", "minus_di"), _times(10), _named("ADX", "length")),
    "atr": IndSpec("ATR", "library", (_length(14, 1, 100),), ("value",), {"value": PAISE},
                   _times(7), _named("ATR", "length")),
    "cci": IndSpec("CCI", "library", (_length(20, 2, 200),), ("value",), {"value": NUM},
                   lambda p, out: p["length"] + 1, _named("CCI", "length")),
    "mfi": IndSpec("MFI", "library", (_length(14, 2, 200),), ("value",), {"value": NUM},
                   lambda p, out: p["length"] + 1, _named("MFI", "length")),
    "cmf": IndSpec("CMF", "library", (_length(20, 2, 200),), ("value",), {"value": NUM},
                   lambda p, out: p["length"] + 1, _named("CMF", "length")),
    "williams_r": IndSpec("Williams %R", "library", (_length(14, 2, 200),), ("value",),
                          {"value": NUM}, lambda p, out: p["length"] + 1,
                          _named("Williams %R", "length")),
    "donchian": IndSpec("Donchian", "library", (_length(20, 2, 500),),
                        ("upper", "lower", "middle"), _fixed(PAISE, "upper", "lower", "middle"),
                        _times(1), _named("Donchian", "length")),
    "keltner": IndSpec("Keltner", "library",
                       (_length(20, 2, 200), _length(10, 1, 100, "atr_length"),
                        _dec("mult", "2", "0.1", "10")),
                       ("upper", "middle", "lower"), _fixed(PAISE, "upper", "middle", "lower"),
                       lambda p, out: max(3 * p["length"], 7 * p["atr_length"]),
                       _named("Keltner", "length", "atr_length", "mult")),
    "rvol": IndSpec("Relative volume", "library", (_length(20, 2, 500),), ("value",),
                    {"value": NUM}, _times(1), _named("Relative volume", "length")),
    "obv": IndSpec("OBV", "library", (), ("value",), {"value": QTY}, lambda p, out: 1,
                   lambda p: "OBV"),
    # The screener's own: cheap, so they do not count toward the 12 instances.
    "highest": IndSpec("Highest", "price",
                       (_length(20), _source("high", (*_PRICE_ONLY, "volume"))), ("value",),
                       {"value": "source"}, _times(1), _named("Highest", "length")),
    "lowest": IndSpec("Lowest", "price",
                      (_length(20), _source("low", (*_PRICE_ONLY, "volume"))), ("value",),
                      {"value": "source"}, _times(1), _named("Lowest", "length")),
    "avg_turnover": IndSpec("Average turnover", "price", (_length(20),), ("value",),
                            {"value": RUPEES}, _times(1),
                            _named("Average turnover", "length")),  # M9.1 D4
    "orb_high": IndSpec("Opening range high", "price",
                        (Param("minutes", "int", 15, 5, 60, words="minutes"),), ("value",),
                        {"value": PAISE}, lambda p, out: 1, _named("Opening range high", "minutes"),
                        tfs=_MINUTES),
    "orb_low": IndSpec("Opening range low", "price",
                       (Param("minutes", "int", 15, 5, 60, words="minutes"),), ("value",),
                       {"value": PAISE}, lambda p, out: 1, _named("Opening range low", "minutes"),
                       tfs=_MINUTES),
    "pivot": IndSpec("Pivot", "price",
                     (Param("kind", "choice", "classic", choices=("classic", "cpr"), words="kind"),),
                     (*_CLASSIC, "TC", "BC"), _fixed(PAISE, *_CLASSIC, "TC", "BC"),
                     lambda p, out: 2, lambda p: f"Pivot ({p['kind']})", tfs=(DAY,)),
    "rs": IndSpec("Relative strength", "price",
                  (Param("index", "choice", "NIFTY50", choices=("NIFTY50", "NIFTYBANK"),
                         words="index"), _length(20, 1, 100, "n")),
                  ("value",), {"value": PCT}, lambda p, out: p["n"] + 1,
                  lambda p: f"Relative strength {p['n']} vs {p['index']}"),
    "pattern": IndSpec("Candle pattern", "price", (), ("state",), {"state": STATE},
                       lambda p, out: 1, lambda p: "Candle pattern"),
}  # fmt: skip
#: Indicators that read volume whatever their source (M9.1 D4: a split's old shares).
VOLUME_READERS = frozenset({"vwma", "mfi", "cmf", "rvol", "obv", "avg_turnover"})


def reads_volume(name: str, params: Mapping) -> bool:
    return name in VOLUME_READERS or params.get("source") in ("volume", "obv")


PIVOT_OUTS = {"classic": _CLASSIC, "cpr": _CPR}
PATTERNS = (
    "bullish_engulfing", "bearish_engulfing", "doji", "hammer", "shooting_star", "inside_bar", "nr7",
)  # fmt: skip
BUILDUP_STATES = ("long_buildup", "short_buildup", "short_covering", "long_unwinding", "none")
STATES = {"buildup": BUILDUP_STATES, "pattern": PATTERNS}
#: Candles a pattern needs to exist (the current one and what it is compared with).
PATTERN_NEEDS = dict.fromkeys(PATTERNS, 2) | {"doji": 1, "hammer": 1, "shooting_star": 1, "nr7": 7}


# ---- open interest and options -----------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class OiSpec:
    """A reading of an instrument's own open interest."""

    unit: str
    words: str
    #: The universes whose rows have it (None: ``OI_UNIVERSES``), and what a screen on another says.
    universes: frozenset | None = None
    refusal: str = ""
    #: False: one figure at the check, which no window measures.
    windowed: bool = True
    #: What the figure means and what it reads, said where it is picked.
    about: str = ""


#: Rollover is counted this many sessions before the monthly expiry, and on that day (rollover.py).
ROLL_SESSIONS = 5
OI: dict[str, OiSpec] = {
    "buildup": OiSpec(STATE, "OI build-up"),
    "oi_change_pct": OiSpec(PCT, "OI change %"),
    "oi_change": OiSpec(QTY, "OI change"),
    "rollover": OiSpec(
        PCT, "Rollover",
        frozenset({"fno_stocks", "fno_futures", "index_futures", "indices", "index_list",
                   "watchlist"}),
        "Rollover compares an underlying's two nearest monthly futures. Look at F&O stocks, F&O "
        "futures, index futures, indices or a NIFTY list.",
        False,
        "How much of an underlying's open interest is already in next month's future: next month's, "
        "out of this month's and next month's together, so 40 means 40 of every 100. Counted in the "
        "last 5 sessions before the monthly expiry and on that day. The screener follows next "
        "month's future for it, which counts toward its limit of instruments.",
    ),
    "oi_pctile": OiSpec(
        PCT, "OI percentile", frozenset({"fno_futures", "index_futures"}),
        "OI percentile ranks a future's open interest among the days the screener has recorded. "
        "Look at F&O futures or index futures.",
        False,
        "Where the open interest of the nearest future stands among the days the screener has "
        "recorded: 90 means it was lower on 90 of every 100 of them. One figure a day is kept, for "
        "up to 120 days, and this waits for 20. In the week before the monthly expiry positions "
        "move to next month's future, so it reads low then; and after a split or a bonus the "
        "earlier days are not on the same footing.",
    ),
}  # fmt: skip
OI_WHATS = {what: spec.unit for what, spec in OI.items()}
#: What a change in open interest is measured from: yesterday's close, the open, some minutes ago,
#: or some of the screen's candles ago.
OI_WINDOWS = ("day", "open", "minutes", "candles")
#: The minutes a "minutes" window can take, and the windows read inside today (moments.pair).
OI_MINUTES = (15, 30, 60)
TODAY_WINDOWS = frozenset({"open", "minutes"})
#: How many strikes each side of the ATM a figure near the money may add up: a followed window
#: always holds ``universe.EDGE`` (3) beyond the money before it is placed again.
NEAR_EACH = 3
UNDERLYINGS = ("NIFTY", "BANKNIFTY")


@dataclass(frozen=True, slots=True)
class OptSpec:
    unit: str
    words: str
    #: True: reads a timeframe (the change over one candle).
    timed: bool = False
    #: True: names an underlying; False: the India VIX stand-in, or the row's own figure.
    underlying: bool = True
    #: True: the option strike's own figure, which only the option strikes have.
    row: bool = False
    #: True: one side's figure: names the call (CE) or the put (PE).
    side: bool = False
    #: True: adds up the strikes around the ATM over a stretch of today: names how many strikes
    #: each side (0 to ``NEAR_EACH``) and the stretch ("open", or "minutes" of ``OI_MINUTES``).
    near: bool = False
    #: What the figure is and which sign it carries, said on the phone where it is picked
    #: (frontend catalog.ts holds the same words; test_ui_catalog_matches.py).
    about: str = ""


#: The Greeks' meaning and sign convention (M9.10). Upstox works them out; a put's delta is
#: always read below 0 and a call's above (chains.greeks_of), so the words hold.
_DELTA = (
    "How far the option's price moves for each point its index moves. A call's delta is 0 to 1 "
    "and a put's is -1 to 0, so for puts type a number below 0, like -0.4."
)
_GAMMA = (
    "How far the delta moves for each point the index moves. It is above 0 for calls and puts "
    "alike, and small: 0.0008, say."
)
_THETA = (
    "What one day takes off the option's price, in rupees a share. It is below 0 for calls and "
    "puts alike: -12 means the price loses about 12 rupees a day."
)
_VEGA = (
    "How far the option's price moves, in rupees a share, when implied volatility moves by one "
    "point. It is above 0 for calls and puts alike."
)
_NEAR = (
    "How far the open interest of the calls, or of the puts, moved over a stretch of today, on the "
    "strike nearest the index and as many strikes each side as you pick, added up. Since the open "
    "is against each strike's first minute of the day, by 09:20 at the latest."
)
#: The whole definition (unusual.py), so nobody has to guess what "unusual" is.
_UNUSUAL = (
    "How many times its usual pace the strike traded in the last 15 minutes: their volume against "
    "an average 15 minutes of the hour before them, so 3 means three times as fast. It reads 0, "
    "nothing unusual, unless three things hold: at least 1 crore rupees of premium changed hands "
    "in those 15 minutes, the day's volume is above the strike's open interest, and the pace is at "
    "least twice that of the strikes on each side of it, so a rush in the whole chain does not "
    "count. Not checked before 10:30, nor on the day the strike expires."
)
_UPSTOX = " Worked out by Upstox; not read when it is over 2 minutes old."
_AT_MONEY = " Read on the strike nearest the index, at the nearest expiry."

OPT: dict[str, OptSpec] = {
    "pcr": OptSpec(NUM, "PCR"),
    "max_pain": OptSpec(PAISE, "Max pain"),
    "atm_iv": OptSpec(PCT, "ATM implied volatility"),
    "iv_change": OptSpec(PCT, "Change in ATM implied volatility", timed=True),
    "straddle": OptSpec(PAISE, "ATM straddle price"),
    "iv_rank": OptSpec(PCT, "IV rank"),
    "iv_pct": OptSpec(PCT, "IV percentile"),
    "vix_rank": OptSpec(PCT, "India VIX rank", underlying=False),
    "vix_pct": OptSpec(PCT, "India VIX percentile", underlying=False),
    "delta": OptSpec(DELTA, "Delta", underlying=False, row=True, about=_DELTA + _UPSTOX),
    "gamma": OptSpec(GAMMA, "Gamma", underlying=False, row=True, about=_GAMMA + _UPSTOX),
    "theta": OptSpec(PAISE, "Theta", underlying=False, row=True, about=_THETA + _UPSTOX),
    "vega": OptSpec(PAISE, "Vega", underlying=False, row=True, about=_VEGA + _UPSTOX),
    "atm_delta": OptSpec(DELTA, "ATM delta", side=True, about=_DELTA + _AT_MONEY + _UPSTOX),
    "atm_gamma": OptSpec(GAMMA, "ATM gamma", side=True, about=_GAMMA + _AT_MONEY + _UPSTOX),
    "atm_theta": OptSpec(PAISE, "ATM theta", side=True, about=_THETA + _AT_MONEY + _UPSTOX),
    "atm_vega": OptSpec(PAISE, "ATM vega", side=True, about=_VEGA + _AT_MONEY + _UPSTOX),
    "atm_oi_change": OptSpec(QTY, "ATM OI change", side=True, near=True, about=_NEAR),
    "atm_oi_change_pct": OptSpec(PCT, "ATM OI change %", side=True, near=True, about=_NEAR),
    "unusual": OptSpec(NUM, "Unusual activity", underlying=False, row=True, about=_UNUSUAL),
}
#: The Greeks, in the order the phone lists them; "atm_<name>" is the ATM strike's.
GREEKS = ("delta", "gamma", "theta", "vega")
SIDES = ("CE", "PE")
SIDE_WORDS = {"CE": "call", "PE": "put"}
#: The universe whose rows are option strikes: where a strike's own figure can be read.
STRIKE_UNIVERSES = frozenset({"options"})


def opt_label(what: str, side: str = "") -> str:
    """An option figure's name with its side: 'ATM call delta', 'PCR'."""
    words = OPT[what].words
    return f"ATM {SIDE_WORDS[side]} {words.removeprefix('ATM ')}" if side in SIDES else words


# ---- events (M9.13, gap audit GA8.3) -----------------------------------------------------------
@dataclass(frozen=True, slots=True)
class EventSpec:
    words: str
    #: True: names the kind of corporate action it counts to (``EVENT_KINDS``).
    kinds: bool
    #: The universes whose instruments have such a date; another is refused with ``refusal``.
    universes: frozenset
    refusal: str


#: The corporate actions an ex-date belongs to, as the portfolio reads them from Upstox
#: (portfolio.core.kinds.CA_KINDS); "any" counts every one of them.
CA_KINDS = ("dividend", "bonus", "split", "rights")
EVENT_KINDS = ("any", *CA_KINDS)
EVENTS: dict[str, EventSpec] = {
    "ex_days": EventSpec(
        "Days to ex-date", True, frozenset({"fno_stocks", "index_list", "watchlist"}),
        "Days to ex-date is for shares. Pick F&O stocks, a NIFTY list or a watchlist.",
    ),
    "expiry_days": EventSpec(
        "Days to expiry", False, frozenset({"fno_futures", "index_futures", "options", "watchlist"}),
        "Days to expiry is for futures and options. Pick F&O futures, index futures, option "
        "strikes or a watchlist.",
    ),
}  # fmt: skip


# ---- the market's breadth (M9.9) ----------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class BreadthSpec:
    words: str
    #: The universe it is counted on, followed for any screen that reads it (chains.needs).
    universe: str
    about: str


_SHARE = (
    " A share of the F&O stocks in percent, the same for every row; not read when fewer than 9 in "
    "10 of them have traded in the last 5 minutes."
)
_BUILDUPS = (
    " on its nearest future since yesterday's close, by at least 0.1% and 1%, as the build-up "
    "board counts it. Needs the day's closing record."
)
BREADTH: dict[str, BreadthSpec] = {
    "above_vwap": BreadthSpec(
        "F&O stocks above VWAP", "fno_stocks",
        "How many of the F&O stocks trade above their own VWAP of the day." + _SHARE,
    ),
    "above_close": BreadthSpec(
        "F&O stocks above yesterday's close", "fno_stocks",
        "How many of the F&O stocks trade above yesterday's close." + _SHARE,
    ),
    "long_buildup": BreadthSpec(
        "F&O stocks in long build-up", "fno_futures",
        "How many of the F&O stocks have the price up and open interest up" + _BUILDUPS + _SHARE,
    ),
    "short_buildup": BreadthSpec(
        "F&O stocks in short build-up", "fno_futures",
        "How many of the F&O stocks have the price down and open interest up" + _BUILDUPS + _SHARE,
    ),
}  # fmt: skip
#: The build-up board's own minimums (frontend options/buildup.ts, vectors/buildup.json), in
#: percent of the previous close and of yesterday's open interest.
BOARD_MIN_PRICE, BOARD_MIN_OI = Fraction(1, 10), Fraction(1)

# ---- operators -------------------------------------------------------------------------------
BINARY, UNARY = "binary", "unary"


@dataclass(frozen=True, slots=True)
class OpSpec:
    arity: str
    words: str
    #: The arguments it takes: "pct" (a percent), "n" (candles), "low"/"high", "name" (a state).
    args: tuple = ()
    crossing: bool = False


OPS: dict[str, OpSpec] = {
    "gt": OpSpec(BINARY, "Is above"),
    "gte": OpSpec(BINARY, "Is at or above"),
    "lt": OpSpec(BINARY, "Is below"),
    "lte": OpSpec(BINARY, "Is at or below"),
    "eq": OpSpec(BINARY, "Equals"),
    "between": OpSpec(UNARY, "Is between", ("low", "high")),
    "within_pct": OpSpec(BINARY, "Is within % of", ("pct",)),
    "crosses_above": OpSpec(BINARY, "Crosses above", crossing=True),
    "crosses_below": OpSpec(BINARY, "Crosses below", crossing=True),
    "rising": OpSpec(UNARY, "Is rising for", ("n",)),
    "falling": OpSpec(UNARY, "Is falling for", ("n",)),
    "is": OpSpec(UNARY, "Is", ("name",)),
}
MAX_RISING = 20
MATH_OPS = ("add", "sub", "mul", "div")

# ---- where a screen looks and when -----------------------------------------------------------
UNIVERSES = ("fno_stocks", "fno_futures", "index_futures", "indices", "options", "index_list",
             "watchlist")  # fmt: skip
#: Shipped lists: id -> (name, followed tick by tick, so a candle-close screen can use it).
INDEX_LISTS: dict[str, tuple[str, bool]] = {
    "NIFTY50": ("NIFTY 50", True),
    "NIFTYBANK": ("NIFTY BANK", True),
    "NIFTY100": ("NIFTY 100", False),
    "NIFTY200": ("NIFTY 200", False),
    "NIFTY500": ("NIFTY 500", False),
}
#: Universes with open interest.
OI_UNIVERSES = frozenset({"fno_futures", "index_futures", "options", "watchlist"})
RUN_ON = ("close", *ONCE_A_DAY)
RUN_TFS = MINUTE_TFS
GRACE_MODES = ("runs", "day_end", "never")
AFTER_TRIGGER = ("continue", "pause")
ALERT_COLUMNS = ("ltp", "change_pct", "value")
DEFAULT_GRACE_RUNS = 2
DEFAULT_MAX_ADDS = 10
MAX_ADDS = 250
DEFAULT_ALERT_CAP = 3
