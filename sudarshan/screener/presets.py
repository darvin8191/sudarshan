"""The library's ready-made screens, to review and use (M9.22).

A preset is a screen written the way the phone sends it. ``use`` checks it with ``spec.check`` and
hands back the fields of a new screen that starts Paused, so the owner reads it before anything runs.
``library`` lists the cards the Library tab shows. Pure: nothing here opens a file or reads a clock.

Seven presets can always be judged: ORB breakout, VWAP reclaim, Unusual option activity and four
from the dashboards study (the opening-range follow-through up and down, opened at the low, opened
at the high). Eight more are written out and listed with what they wait for (``waits``), each usable
as soon as it is there (``waits_now``): the day's record of open interest or implied volatility
(M9.25), or the past days (``past_days``, and ``past_15``, the sessions of 15-minute candles the
15-min EMA cross and the Supertrend turn read; M9.1 D4). One of them still lacks an input when past
days are on: Volume spike reads the NIFTY 500 list, which the release does not carry. "Delivery
spike" is listed too, with the reason it cannot be used yet, because it needs the daily delivery
file that is not set up: "Volume spike" does the same on volume.

The six presets of the dashboards study (design 3.10) port technical scans in the order the study
listed them; each one's about says, in our own words, every way it differs from the usual form of
its scan, and none carries another product's name or wording.

The three build-up presets read stock futures. Until the price feed follows those futures all day
they are checked once, after the close; ``use(key, futures_followed=True)`` gives the copy that is
checked at every 15-minute close instead. Nothing else about a preset depends on the feed.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from sudarshan.screener import catalog as cat
from sudarshan.screener import spec

__all__ = ["PAUSED", "PRESETS", "Preset", "Unavailable", "library", "preset", "use", "where"]

#: What a screen made from a preset starts as.
PAUSED = "paused"
NOT_IN_LIBRARY = "That preset is not in the library."
NO_DELIVERY_FILE = (
    "Needs the daily delivery file, not set up yet. Volume spike does the same on volume."
)
#: What a preset waits for (release review MEDIUM-6), each in the owner's words. These read past days
#: (M9.1 D4), the first two their 15-minute candles: what they say while those are switched off,
#: while the first ones are being read, and what one still lacks once they are there.
WAITS_HISTORY_15 = (
    "Needs past days, which are switched off: 151 candles of 15 minutes, and a day gives 25."
)
WAITS_SUPERTREND = (
    "Needs past days, which are switched off: 50 day candles and 49 candles of 60 minutes, and "
    "today gives 1 and 7."
)
WAITS_THREE_DAYS = "Needs past days, which are switched off: 3 day candles, and today gives 1."
WAITS_HISTORY_DAYS = (
    "Needs past days, which are switched off, and the NIFTY 500 list of stocks, which you give "
    "below, under NIFTY lists."
)
#: The same once the owner has given the list.
WAITS_PAST_ONLY = "Needs past days, which are switched off."
PAST_COMING = "Waits for its past days: they are read after the close and before 08:30."
WAITS_LIST = (
    "Waits for the NIFTY 500 list of stocks: give its file below, under NIFTY lists. The same rule "
    "works on F&O stocks in a screen of your own."
)
WAITS_OI = "Waits for yesterday's open interest: the day's record keeps it from the next close."
WAITS_IV = "Waits for the IV history: {have} of {need} sessions recorded."
#: Sessions of IV the IV presets need recorded (options.MIN_RANK_DAYS).
IV_SESSIONS = 20


class Unavailable(ValueError):
    """A preset that cannot be used; ``message`` is for the owner, ``key`` is the preset asked for."""

    def __init__(self, key: str, message: str):
        super().__init__(message)
        self.key = key
        self.message = message


@dataclass(frozen=True, slots=True)
class Preset:
    key: str
    name: str
    about: str
    #: The screen as the phone sends it; None for a preset that cannot be used yet.
    spec: dict | None = None
    #: Why it cannot be used yet.
    unavailable: str | None = None
    #: The run once the price feed follows the stock futures all day; None: the run never changes.
    followed_run: dict | None = None
    #: What a preset that cannot be judged as shipped waits for (past days, a daily store); None:
    #: usable.
    waits: str | None = None
    #: The past sessions it reads (M9.1 D4), and what it still waits for once they are kept.
    past_days: int = 0
    then_waits: str | None = None
    #: The earlier sessions of 15-minute candles it reads at the first check of a day.
    past_15: int = 0
    #: Lines switched on in its copy once ``PAST_LINES_DAYS`` past sessions are kept.
    past_lines: tuple[str, ...] = ()


# ---- the pieces the presets are made of --------------------------------------------------------
_AFTER_CLOSE = {"on": "after_close"}
_ALSO_VALUE = {"columns": ["ltp", "change_pct", "value"]}

_BUILDUP = {"oi": "buildup", "window": {"kind": "day"}}
_OI_CHANGE = {"oi": "oi_change_pct", "window": {"kind": "day"}}
_IV_PCT = {"opt": "iv_pct", "underlying": "self"}
_UNUSUAL = {"opt": "unusual"}
_AVERAGE_VOLUME = {"ind": "sma", "p": {"length": 20, "source": "volume"}}
_CLOSE, _VOLUME, _VWAP = {"field": "close"}, {"field": "volume"}, {"field": "vwap"}


def _number(text: str) -> dict:
    return {"num": text}


def _times(factor: str) -> dict:
    """Twenty-candle average volume times ``factor``."""
    return {"math": "mul", "args": [_AVERAGE_VOLUME, _number(factor)]}


def _state(left: dict, name: str) -> dict:
    return {"left": left, "op": "is", "args": {"name": name}}


def _compare(left: dict, op: str, right: dict) -> dict:
    return {"left": left, "op": op, "right": right}


# ---- the dashboards study's presets (design 3.10) ------------------------------------------------
_CHANGE = {"field": "change_pct", "tf": "D"}
_DAY_OPEN, _DAY_HIGH, _DAY_LOW = {"field": "day_open"}, {"field": "day_high"}, {"field": "day_low"}


def _line(cid: str, left: dict, op: str, right: dict, on: bool = True) -> dict:
    return {"id": cid, "on": on, "left": left, "op": op, "right": right}


def _first_5(name: str) -> dict:
    """The high or low of the day's first 5-min candle."""
    return {"field": name, "tf": 5, "at": "first_today"}


#: The opening range: the day's first 5-min candle's high less its low.
_RANGE = {"math": "sub", "args": [_first_5("high"), _first_5("low")]}
_DAY = {"tf": "D"}
_SUPERTREND = {"ind": "supertrend", "p": {"atr_length": 7, "factor": "3"}}


def _study(key: str, name: str, about: str, universe_run: tuple, where: list, order: str,
           waits: str | None = None, **past) -> Preset:  # fmt: skip
    universe, run = universe_run
    return Preset(
        key=key,
        name=name,
        about=about,
        spec={
            "name": name,
            "universe": universe,
            "run": run,
            "where": {"all": where},
            "rank": {"by": _CHANGE, "order": order},
            "alerts": _ALSO_VALUE,
        },
        waits=waits,
        **past,
    )


_FNO = {"kind": "fno_stocks"}
_STUDY: tuple[Preset, ...] = (
    _study(
        "orb_follow_up", "Opening-range follow-through, up",
        "F&O stocks whose 5-min close is more than one opening range above the high of the day's "
        "first 5-min candle; the range is that candle's high less its low. The first check that "
        "can match is 09:25. Differs from the usual form of this scan: F&O stocks, the stocks "
        "followed tick by tick, in place of NIFTY 200; each closed 5-min candle is judged, not the "
        "one still forming, so a match never vanishes inside its candle; ranked by the day's % "
        "change against yesterday's close, largest first; shows the LTP, % change and the line's "
        "value. A stock first followed after 09:15 reads Not checked, since its first candle was "
        "not seen.",
        (_FNO, {"on": "close", "tf": 5}),
        [_line("c1", {"field": "close", "tf": 5}, "gt",
               {"math": "add", "args": [_first_5("high"), _RANGE]})],
        "desc",
    ),
    _study(
        "orb_follow_down", "Opening-range follow-through, down",
        "F&O stocks whose 5-min close is more than one opening range below the low of the day's "
        "first 5-min candle; the range is that candle's high less its low. The first check that "
        "can match is 09:25. Differs from the usual form of this scan: F&O stocks in place of "
        "NIFTY 200; each closed 5-min candle is judged, not the one still forming; ranked by the "
        "day's % change with the largest fall first, where the usual form lists the largest rise "
        "first; shows the LTP, % change and the line's value. A stock first followed after 09:15 "
        "reads Not checked, since its first candle was not seen.",
        (_FNO, {"on": "close", "tf": 5}),
        [_line("c1", {"field": "close", "tf": 5}, "lt",
               {"math": "sub", "args": [_first_5("low"), _RANGE]})],
        "asc",
    ),
    _study(
        "open_at_low", "Opened at the low, strong start",
        "F&O stocks that opened at their low of the day so far and above yesterday's close, whose "
        "latest 3-min candle opened at its low and closed higher. The day's open, high and low are "
        "the exchange's, the pre-open price as the open. Differs from the usual form of this scan: "
        "F&O stocks in place of NIFTY 200; the 3-min lines judge each closed candle, not the one "
        "still forming; two lines, yesterday's close above its 200-day average and a 15-day "
        "average volume above 10 lakh, read past days: they are on once the screener keeps 200 "
        "of them and written in switched off until then; the body test, (close - open) / (close - low) of 0.7 or more, is written as "
        "close above open, which finds the same stocks while the 3-min open is its low and stops "
        "meaning the same if that line is switched off; ranked by the day's % change, largest "
        "first.",
        (_FNO, {"on": "close", "tf": 3}),
        [
            _line("c1", _DAY_OPEN, "eq", _DAY_LOW),
            _line("c2", _DAY_OPEN, "gt", {"field": "prev_close"}),
            _line("c3", {"field": "open", "tf": 3}, "eq", {"field": "low", "tf": 3}),
            _line("c4", {"field": "close", "tf": 3}, "gt", {"field": "open", "tf": 3}),
            _line("c5", {"field": "close", **_DAY, "at": {"ago": 1}}, "gt",
                  {"ind": "sma", "p": {"length": 200, "source": "close"}, **_DAY,
                   "at": {"ago": 1}}, on=False),
            _line("c6", {"ind": "sma", "p": {"length": 15, "source": "volume"}, **_DAY}, "gt",
                  _number("1000000"), on=False),
        ],
        "desc",
        past_lines=("c5", "c6"),
    ),
    _study(
        "open_at_high", "Opened at the high, weak start",
        "F&O stocks that opened at their high of the day so far, with more than 5 lakh shares "
        "traded today and a day low above 100 rupees. Checked on the forming day candle at each "
        "15-minute close; the day's open, high, low and volume are the exchange's, the pre-open "
        "included. Differs from the usual form of this scan: F&O stocks during the day in place "
        "of NIFTY 200, whose copy checked after the close comes with that list; ranked by the "
        "day's % change with the largest fall first, where the usual form lists the largest rise "
        "first.",
        (_FNO, {"on": "close", "tf": 15}),
        [
            _line("c1", _DAY_OPEN, "eq", _DAY_HIGH),
            _line("c2", {"field": "volume", **_DAY}, "gt", _number("500000")),
            _line("c3", _DAY_LOW, "gt", _number("100")),
        ],
        "asc",
    ),
    _study(
        "supertrend_turn", "Supertrend turn with volume, hourly confirmed",
        "F&O stocks whose day close crosses above Supertrend 7, 3 (yesterday at or below it), on "
        "volume above the 7-day average, with the 60-min close above its own Supertrend 7, 3. "
        "Differs from the usual form of this scan: F&O stocks in place of every listed stock; no "
        "company-value filter (the usual form asks for more than 1,500 crore), as none is "
        "expected to remove an F&O stock and SUDARSHAN has no source of company values yet; "
        "Supertrend averages the true range Wilder's way, the common charting rule, and a scan "
        "that averages it otherwise can differ slightly; ranked by the day's % change, largest "
        "first.",
        (_FNO, {"on": "close", "tf": 15}),
        [
            _line("c1", {"field": "close", **_DAY, "at": {"ago": 1}}, "lte",
                  {**_SUPERTREND, **_DAY, "at": {"ago": 1}}),
            _line("c2", {"field": "close", **_DAY}, "gt", {**_SUPERTREND, **_DAY}),
            _line("c3", {"field": "volume", **_DAY}, "gt",
                  {"ind": "sma", "p": {"length": 7, "source": "volume"}, **_DAY}),
            _line("c4", {"field": "close", "tf": 60}, "gt", {**_SUPERTREND, "tf": 60}),
        ],
        "desc",
        WAITS_SUPERTREND,
        past_days=49,
        past_15=7,
    ),
    _study(
        "two_day_reversal", "Two-day reversal from an opening low",
        "F&O stocks that opened at the day's low, below the lows of the two days before, and now "
        "trade above the highs of both. Checked on the forming day candle at each 15-minute "
        "close; the day's open and low are the exchange's. Differs from the usual form of this "
        "scan: F&O stocks in place of every listed stock, whose stand-in, a NIFTY 500 copy "
        "checked after the close, comes with that list; no company-value filter (the usual form "
        "asks for more than 200 crore), as none is expected to remove an F&O stock and SUDARSHAN "
        "has no source of company values yet; ranked by the day's % change, largest first.",
        (_FNO, {"on": "close", "tf": 15}),
        [
            _line("c1", _DAY_OPEN, "eq", _DAY_LOW),
            _line("c2", _DAY_OPEN, "lt", {"field": "prev_day_low"}),
            _line("c3", _DAY_OPEN, "lt", {"field": "low", **_DAY, "at": {"ago": 2}}),
            _line("c4", {"field": "close", **_DAY}, "gt", {"field": "prev_day_high"}),
            _line("c5", {"field": "close", **_DAY}, "gt", {"field": "high", **_DAY, "at": {"ago": 2}}),
        ],
        "desc",
        WAITS_THREE_DAYS,
        past_days=2,
    ),
)  # fmt: skip


def _buildup(name: str, state: str, op: str, percent: str, order: str, about: str) -> Preset:
    """A build-up of the day: its state, and open interest moved by at least ``percent``."""
    return Preset(
        key=state,
        name=name,
        about=about,
        spec={
            "name": name,
            "universe": {"kind": "fno_futures"},
            "run": _AFTER_CLOSE,
            "where": {"all": [_state(_BUILDUP, state), _compare(_OI_CHANGE, op, _number(percent))]},
            "rank": {"by": _OI_CHANGE, "order": order},
            "alerts": _ALSO_VALUE,
        },
        followed_run={"on": "close", "tf": 15},
        waits=WAITS_OI,
    )


PRESETS: tuple[Preset, ...] = (
    _buildup(
        "Long build-up", "long_buildup", "gte", "2", "desc",
        "Stock futures with the price up and open interest up 2% or more since yesterday's close.",
    ),
    _buildup(
        "Short build-up", "short_buildup", "gte", "2", "desc",
        "Stock futures with the price down and open interest up 2% or more since yesterday's close.",
    ),
    _buildup(
        "Short covering", "short_covering", "lte", "-2", "asc",
        "Stock futures with the price up and open interest down 2% or more since yesterday's close.",
    ),
    Preset(
        key="iv_extremes",
        name="IV extremes",
        about=(
            "NIFTY 50 and NIFTY BANK when implied volatility is at its 80th percentile or higher, "
            "or at its 20th or lower. India VIX itself is not checked."
        ),
        spec={
            "name": "IV extremes",
            "universe": {"kind": "indices"},
            "run": _AFTER_CLOSE,
            "where": {
                "any": [
                    _compare(_IV_PCT, "gte", _number("80")),
                    _compare(_IV_PCT, "lte", _number("20")),
                ]
            },
            "rank": {"by": _IV_PCT, "order": "desc"},
            "alerts": _ALSO_VALUE,
        },
        waits=WAITS_IV.format(have=0, need=IV_SESSIONS),
    ),
    Preset(
        key="orb_breakout",
        name="ORB breakout",
        about=(
            "Stocks whose 5-min close crosses above the high of the first 15 minutes, on volume "
            "above 1.5 times its 20-candle average. Nothing shows before 09:30, when that range "
            "is complete."
        ),
        spec={
            "name": "ORB breakout",
            "universe": {"kind": "fno_stocks"},
            "run": {"on": "close", "tf": 5},
            "where": {
                "all": [
                    _compare(_CLOSE, "crosses_above", {"ind": "orb_high", "p": {"minutes": 15}}),
                    _compare(_VOLUME, "gt", _times("1.5")),
                ]
            },
        },
    ),
    Preset(
        key="ema_cross_15",
        name="15-min EMA cross",
        about=(
            "Stocks where the 15-min EMA 20 crosses above EMA 50 while RSI 14 is above 50 and the "
            "price is above VWAP."
        ),
        spec={
            "name": "15-min EMA cross",
            "universe": {"kind": "fno_stocks"},
            "run": {"on": "close", "tf": 15},
            "where": {
                "all": [
                    _compare(
                        {"ind": "ema", "p": {"length": 20}},
                        "crosses_above",
                        {"ind": "ema", "p": {"length": 50}},
                    ),
                    _compare({"ind": "rsi", "p": {"length": 14}}, "gt", _number("50")),
                    _compare(_CLOSE, "gt", _VWAP),
                ]
            },
        },
        waits=WAITS_HISTORY_15,
        past_15=6,
    ),
    Preset(
        key="vwap_reclaim",
        name="VWAP reclaim",
        about=(
            "Stocks whose 5-min close crosses above VWAP on volume above its 20-candle average."
        ),
        spec={
            "name": "VWAP reclaim",
            "universe": {"kind": "fno_stocks"},
            "run": {"on": "close", "tf": 5},
            "where": {
                "all": [
                    _compare(_CLOSE, "crosses_above", _VWAP),
                    _compare(_VOLUME, "gt", _AVERAGE_VOLUME),
                ]
            },
        },
    ),
    Preset(
        key="unusual_options",
        name="Unusual option activity",
        about=(
            "NIFTY option strikes near the money that traded at least 3 times their usual pace in "
            "the last 15 minutes, against an average 15 minutes of the hour before. A strike "
            "counts only when at least 1 crore rupees of premium changed hands in those 15 "
            "minutes, the day's volume is above its open interest, and it is at least twice as "
            "fast as the strikes on each side of it, so a rush in the whole chain does not show. "
            "Nothing shows before 10:30, nor on the expiry day. Fastest first."
        ),
        spec={
            "name": "Unusual option activity",
            "universe": {"kind": "options", "underlying": "NIFTY"},
            "run": {"on": "close", "tf": 5},
            "where": {"all": [_compare(_UNUSUAL, "gte", _number("3"))]},
            "rank": {"by": _UNUSUAL, "order": "desc"},
            "alerts": _ALSO_VALUE,
        },
    ),
    Preset(
        key="delivery_spike",
        name="Delivery spike",
        about="Stocks where the share of shares taken for delivery jumps well above its usual level.",
        unavailable=NO_DELIVERY_FILE,
    ),
    Preset(
        key="volume_spike",
        name="Volume spike",
        about=(
            "NIFTY 500 stocks whose volume for the day is at least twice its 20-day average and "
            "that closed above the previous close. Checked after the close."
        ),
        spec={
            "name": "Volume spike",
            "universe": {"kind": "index_list", "id": "NIFTY500"},
            "run": _AFTER_CLOSE,
            "where": {
                "all": [
                    _compare(_VOLUME, "gte", _times("2")),
                    _compare(_CLOSE, "gt", {"field": "prev_close"}),
                ]
            },
            "rank": {"by": {"ind": "rvol", "p": {"length": 20}}, "order": "desc"},
            "alerts": _ALSO_VALUE,
        },
        waits=WAITS_HISTORY_DAYS,
        past_days=20,
        then_waits=WAITS_LIST,
    ),
    *_STUDY,
)  # fmt: skip

_BY_KEY = {item.key: item for item in PRESETS}
#: When a screen that checks once a day does, as its line says it.
_ONCE = {
    "market_open": "at market open",
    "market_close": "at market close",
    "after_close": "after the close",
}
_GROUPS = {
    "fno_stocks": "F&O stocks",
    "fno_futures": "F&O stock futures",
    "index_futures": "Index futures",
    "indices": "Indices",
}


def preset(key: str) -> Preset:
    """The preset called ``key``, or ``Unavailable``."""
    item = _BY_KEY.get(key) if key.__class__ is str else None
    if item is None:
        raise Unavailable(str(key), NOT_IN_LIBRARY)
    return item


def where(stored: dict) -> str:
    """Where and when a checked screen looks: 'F&O stocks · 15-min', 'NIFTY 500 · after the close'."""
    universe, run = stored["universe"], stored["run"]
    kind = universe["kind"]
    if kind == "index_list":
        group = cat.INDEX_LISTS[universe["id"]][0]
    elif kind == "options":
        group = f"{universe['underlying']} option strikes"
    elif kind == "watchlist":
        group = "A watchlist"
    else:
        group = _GROUPS[kind]
    when = _ONCE.get(run["on"]) or cat.TF_WORDS[run["tf"]]
    return f"{group} · {when}"


#: Past sessions kept before a preset's ``past_lines`` are on: the longest average they read, and
#: yesterday.
PAST_LINES_DAYS = 201


def _stored(item: Preset, futures_followed: bool, past_sessions: int) -> dict:
    fields = dict(item.spec)
    if futures_followed and item.followed_run is not None:
        fields["run"] = item.followed_run
    if item.past_lines and past_sessions >= PAST_LINES_DAYS:
        fields["where"] = {
            "all": [
                {**line, "on": line["on"] or line["id"] in item.past_lines}
                for line in fields["where"]["all"]
            ]
        }
    return spec.check(fields)


def use(key: str, *, futures_followed: bool = False, past_sessions: int = 0) -> dict:
    """The fields of a new screen made from a preset: its name, its checked screen, Paused."""
    item = preset(key)
    if item.spec is None:
        raise Unavailable(item.key, item.unavailable)
    stored = _stored(item, futures_followed, past_sessions)
    return {"name": stored["name"], "spec": stored, "status": PAUSED}


def _list_there(item: Preset, lists: Collection[str]) -> bool:
    """Whether the NIFTY list the preset looks at is here: shipped, or given by the owner."""
    universe = (item.spec or {}).get("universe") or {}
    return universe.get("kind") != "index_list" or universe.get("id") in lists


def waits_now(
    item: Preset, recorded: Mapping[str, int] | None = None, lists: Collection[str] = ()
) -> str | None:
    """What a preset waits for now. One that reads yesterday's open interest is usable once the
    day's record holds a session (M9.25); one that reads the IV history once it holds
    ``IV_SESSIONS``; until then each says how far the record has come. One that reads past days
    is usable once ``past_sessions`` of them are kept, and ``sessions_15`` sessions of 15-minute
    candles where it reads those (M9.1 D4: both absent while they are switched off). ``recorded``
    is the store's ``record_counts`` with them; without it the preset waits as listed."""
    if recorded is None or item.waits is None:
        return item.waits
    if (item.past_days or item.past_15) and "past_sessions" in recorded:
        there = (
            recorded["past_sessions"] >= item.past_days
            and recorded.get("sessions_15", 0) >= item.past_15
        )
        if there and item.then_waits == WAITS_LIST and _list_there(item, lists):
            return None
        return item.then_waits if there else PAST_COMING
    if item.waits == WAITS_OI:
        return None if recorded.get("oi_sessions", 0) >= 1 else WAITS_OI
    if item.waits.startswith(WAITS_IV.split("{")[0]):
        have = recorded.get("iv_sessions", 0)
        return None if have >= IV_SESSIONS else WAITS_IV.format(have=have, need=IV_SESSIONS)
    if item.waits == WAITS_HISTORY_DAYS and _list_there(item, lists):
        return WAITS_PAST_ONLY
    return item.waits


def library(
    *,
    futures_followed: bool = False,
    recorded: Mapping[str, int] | None = None,
    lists: Collection[str] = (),
) -> tuple[dict, ...]:
    """The cards of the Library tab, in the order shown. ``lists``: the NIFTY lists there are."""
    cards, past = [], (recorded or {}).get("past_sessions", 0)
    for item in PRESETS:
        waits = waits_now(item, recorded, lists)
        card = {
            "key": item.key,
            "name": item.name,
            "about": item.about,
            "usable": item.spec is not None and waits is None,
        }
        if item.spec is None:
            card.update(where=None, spec=None, reason=item.unavailable)
        else:
            stored = _stored(item, futures_followed, past)
            card.update(where=where(stored), spec=stored, reason=waits)
            if waits == WAITS_LIST:  # the page offers to take its file (M9.2 D4)
                card["list"] = stored["universe"]["id"]
        cards.append(card)
    return tuple(cards)
