"""What the owner reads on the Screener page (M9.18): reasons, marks, chips and the engine line. Pure.

Plain English in a trader's words: no codes, no status numbers, no protocol terms, plain text only
(a chip's icon is a name for the page to draw). Nothing here reads a clock: every time comes in as
an argument (epoch ms) and is shown in IST. The Telegram line of a digest is composed by sudarshan-alerts from the digest's fields,
never here; what stays on the page, as the market alerts rule says, is the "Not checked" notes, the
pause notice and the reason a run was not told.

    Not checked: warming up (37 of 50 candles so far); no VWAP yet
    Closing auction · price at about 15:30
    Real-time · next check 10:45
    Not checking · the price feed is reconnecting (since 10:41:05)
    New · 10:45        Since Mon        Missing 1 of 2        Pinned        Removed by you
    Exited today: INFY 11:30, TCS 12:15

"Real-time" is said only while ticks arrive, never "Live" (LIVE stays the trading-mode chip).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from sudarshan.alerts.messages import quantity
from sudarshan.autologin.schedule import IST

from . import alerting as al
from . import membership as mem
from . import types as T
from .breadth import Breadth, Count
from .catalog import ROLL_SESSIONS

CENT = Decimal("0.01")
#: How many distinct reasons a "Not checked" line spells out before it counts the rest.
REASONS_SHOWN = 2
#: How many exits the watchlist's "Exited today" line names before it counts the rest.
EXITS_SHOWN = 5

# ---- time ------------------------------------------------------------------------------------------


def _moment(at: int) -> datetime:
    return datetime.fromtimestamp(at / 1000, IST)


def hm(at: int) -> str:
    """'10:45' (IST)."""
    return _moment(at).strftime("%H:%M")


def hms(at: int) -> str:
    """'10:41:05' (IST)."""
    return _moment(at).strftime("%H:%M:%S")


def when(at: int, now: int) -> str:
    """'14:20' today, 'Mon 09:15' within the week, '9 Nov 09:15' further on, with the year if not this."""
    moment, today = _moment(at), _moment(now)
    if moment.date() == today.date():
        return f"{moment:%H:%M}"
    days = (today.date() - moment.date()).days
    if abs(days) < 7:
        return f"{moment:%a %H:%M}"
    year = f" {moment.year}" if moment.year != today.year else ""
    return f"{moment.day} {moment:%b}{year} {moment:%H:%M}"


def day_words(at: int, now: int) -> str:
    """'10:45' today, 'Mon' within the week, '12 Oct' further on (the year if not this one)."""
    moment, today = _moment(at), _moment(now)
    if moment.date() == today.date():
        return f"{moment:%H:%M}"
    if abs((today.date() - moment.date()).days) < 7:
        return f"{moment:%a}"
    year = f" {moment.year}" if moment.year != today.year else ""
    return f"{moment.day} {moment:%b}{year}"


def _count(n: int, one: str, many: str) -> str:
    return f"{quantity(n)} {one if n == 1 else many}"


def _tidy(text: object, limit: int) -> str:
    """A name from the owner's data on one line, printable, cut to ``limit`` characters."""
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(text or "")).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


# ---- why a screen could not judge an instrument ------------------------------------------------------

#: What a missing value is called in "no ... yet".
_NOUNS = {
    "prev_close": "previous close",
    "oi": "open interest",
    "prev_oi": "record of yesterday's open interest",
    "vwap": "VWAP",
    "year_high": "52-week high",
    "year_low": "52-week low",
    "spot": "spot price",
    "iv": "implied volatility",
    "greeks": "Greeks from Upstox",
    "volume": "volume",
    "option price": "option price",
    "India VIX": "India VIX value",
    "opening range": "opening range",
    "index": "index prices",
    "earlier option values": "earlier option values",
    # M9.1 D4
    "last_week": "whole last week among its past days",
    "last_month": "whole last month among its past days",
}
_OI_READINGS = {"buildup": "build-up", "oi_change_pct": "open interest change"}
#: Why an event operand cannot count (M9.13): what the owner can do about each.
_EVENTS_UNKNOWN = {
    "ex_dates": "ex-dates come from the portfolio's nightly read, of the shares you hold and "
    "those on your watchlists",
    "expiry": "it has no expiry; only futures and options do",
    "calendar": "the exchange's holiday list is not on the server",
    "far": "it expires more than 400 days ahead, past the days the screener counts",
}
_TF_WORDS = {"1": "1 minute", "D": "a day", "W": "a week"}
_UNKNOWN = "could not be checked this time"
#: Past days (M9.1 D4): switched off, and what keeps an instrument's from being used while they
#: are on (history/book.py), with what happens next.
PAST_OFF = "needs past days, which are switched off"
_READ_AGAIN = "they are read after the close and before 08:30"
_PAST = {
    "unread": f"its past days are not read yet; {_READ_AGAIN}",
    "none": "Upstox has no past days of it",
    "kind": "past days are kept for shares and indices, not for futures and options",
    "limit": "past days are kept for {} instruments, and it is past them",
    "behind": f"its past days end on {{}}; {_READ_AGAIN}",
    "unread15": f"its 15-minute candles of earlier days are not read yet; {_READ_AGAIN}",
    "behind15": f"its 15-minute candles end on {{}}; {_READ_AGAIN}",
    "unseen": "the screener has no prices of it from {} to {} today, so this line cannot go on from "
    "the candles of earlier days; it does again from tomorrow's first candle",
    # only what is known: why the two closes differ is not (v0.27.0 history review 3)
    "moved": "today's previous close and the stored close do not match; earlier days are used "
    "again once they agree",
    "opened": "today's open is far from the last stored close; earlier days are used again once "
    "the stored days agree with today's prices",
    "listed": "a split, a bonus or rights is listed for it today; earlier days are used again once "
    "the stored days agree with today's prices",
    "apart": "its days before {} do not match the prices after them (a split, a bonus, rights or a "
    "long break); they are used again once Upstox's history agrees",
    "long_ago": "it last traded on {}, too long ago to compare with today",
    "volume": "its earlier volumes count the shares of before a split, and Upstox has not adjusted "
    "them",
}


def _session_words(session: int) -> str:
    """20261218 -> '18 Dec 2026'."""
    day = datetime(session // 10000, session // 100 % 100, session % 100)
    return f"{day.day} {day:%b %Y}"


#: Why a share of NIFTY 100, 200 or 500 has no closing candle today (closes.py).
_NO_CLOSE = {
    "untraded": "it did not trade today",
    "lacking": "Upstox gave no closing prices of it today",
    "unread": "its closing prices are read after the close, at 16:05",
    "off": "its closing prices need Upstox requests through the price feed, which are switched off",
    "failed": "its closing prices could not be read from Upstox today",
}


def _past_reason(what: str, *detail: int) -> str:
    text = _PAST.get(what)
    if text is None or text.count("{}") != len(detail):
        return _UNKNOWN
    if what == "limit":
        return text.format(quantity(*detail))
    if what == "unseen":  # moments of today, not sessions
        return text.format(*(hm(at) for at in detail))
    return text.format(*(_session_words(session) for session in detail))


def _reason(why: T.Why) -> str:
    """The reason as a phrase that follows 'Not checked: ' (no capital, no full stop)."""
    code, detail = why.code, tuple(why.detail)
    try:
        if code == T.WARMING:
            need, have = detail
            return f"warming up ({quantity(have)} of {_count(need, 'candle', 'candles')} so far)"
        if code == T.NO_CANDLE:
            return "no candle to read yet"
        if code == T.NO_DATA:
            (name,) = detail
            if name == "day_open":  # the exchange's day candle has not come (MEDIUM-B5)
                return "the day's open, high and low are not known yet"
            noun = _NOUNS.get(name)
            return f"no {noun} yet" if noun else "a value it needs is not available yet"
        if code == T.ZERO:
            return "a value is zero, so a ratio cannot be worked out"
        if code == T.NOT_A_NUMBER:
            return "the indicator gave no number here"
        if code == T.PAUSED:  # a pause of the feed, or a stop of the screener itself (S14)
            (start,) = detail
            return f"prices did not reach the screener during the {hm(start)} candle"
        if code == T.NO_AUCTION:
            return "no closing auction price yet"
        if code == T.NO_OPTIONS:
            (underlying,) = detail
            shown = _tidy(underlying, 40)
            name = shown if shown and underlying != "self" else "this instrument"
            return f"option strikes of {name} are not followed"
        if code == T.SHORT_STORE:
            have, need = detail
            return f"needs {_count(need, 'stored day', 'stored days')} for a rank, {quantity(have)} so far"
        if code == T.WINDOW_OPEN:
            (minutes,) = detail
            return f"the opening range (first {quantity(minutes)} min) is not complete yet"
        if code == T.OTHER_DAY:
            (reading,) = detail
            label = _OI_READINGS.get(reading, "this value")
            return f"{label} for the day is read from today's candles only"
        if code == T.NO_FEED:
            return "no price from Upstox yet"
        if code == T.NO_CLOSE:
            (kind,) = detail
            return _NO_CLOSE.get(kind, _UNKNOWN)
        if code == T.SHORT_SPAN:
            need, have = detail
            return f"needs {_count(need, 'minute', 'minutes')} of today, {quantity(have)} so far"
        if code == T.NOT_FROM_OPEN:
            (start,) = detail
            return (
                f"the screener first has it at {hm(start)}, so what it stood at just after the "
                "open is not known"
            )
        if code == T.NEAR_STRIKES:
            return "not every strike around the money is followed yet"
        if code == T.BREADTH_SHORT:
            have, total = detail
            if not total:
                return "the F&O stocks are not loaded yet"
            return (
                f"only {quantity(have)} of the {quantity(total)} F&O stocks have a price from the "
                "last 5 minutes"
            )
        if code == T.EXPIRY_DAY:
            return "it expires today, when a strike trades many times its usual volume all day"
        if code == T.ROLLOVER:
            what, away = detail
            if what == "months":
                return "it has no future of this month and the next to compare"
            return (
                f"rollover is counted in the last {ROLL_SESSIONS} sessions before the monthly "
                f"expiry, {_count(away, 'session', 'sessions')} away"
            )
        if code == T.OVER_LIMIT:
            (limit,) = detail
            return (
                f"past the {_count(limit, 'instrument', 'instruments')} the screener can follow "
                "tick by tick"
            )
        if code == T.NO_EVENTS:
            (what,) = detail
            return _EVENTS_UNKNOWN.get(what, _UNKNOWN)
        if code == T.PAST_DAYS:
            return _past_reason(*detail)
        if code == T.NEEDS_HISTORY:
            need, tf, most = detail
            if str(tf) in (T.DAY, T.WEEK):
                kind = "day candle" if str(tf) == T.DAY else "week candle"
                gives = quantity(most) if most else "none"
                return f"{PAST_OFF}: {_count(need, kind, f'{kind}s')}, and today gives {gives}"
            span = _TF_WORDS.get(str(tf)) or f"{quantity(int(tf))} minutes"
            asked = f"{_count(need, 'candle', 'candles')} of {span}"
            if int(tf) % 15 == 0:  # the 15-minute candles of earlier days would carry it on
                return f"{PAST_OFF}: {asked}, and a day gives {quantity(most)}"
            return (
                f"needs {asked}; a day gives {quantity(most)}, and of earlier days only candles "
                "of 15 minutes are kept: use 15, 30 or 60 minutes, or a shorter length"
            )
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return _UNKNOWN


def why_words(why: T.Why) -> str:
    """One reason as a sentence: 'Warming up (37 of 50 candles so far)'."""
    text = _reason(why)
    return text[0].upper() + text[1:]


def not_checked_words(whys: Iterable[T.Why], limit: int = REASONS_SHOWN) -> str:
    """'Not checked: warming up (37 of 50 candles so far); no VWAP yet', the same reason once."""
    reasons = list(dict.fromkeys(_reason(why) for why in whys))
    if not reasons:
        return "Not checked"
    text = "Not checked: " + "; ".join(reasons[:limit])
    if len(reasons) > limit:
        text += f"; and {len(reasons) - limit} more"
    return text


def not_checked_title(count: int) -> str:
    """The results page's expandable row: 'Not checked (12)'."""
    return f"Not checked ({quantity(count)})"


def auction_words(price_at: int) -> str:
    """A closing-auction stock's wait: 'Closing auction · price at about 15:30'."""
    return f"Closing auction · price at about {hm(price_at)}"


# ---- marks ----------------------------------------------------------------------------------------------

#: The keys of a run's ``marks`` (a JSON object): what is true of the run as a whole.
M_REPAIRED, M_LATE, M_WOULD_TELL, M_NOT_LOADED = "repaired", "late", "would_tell", "not_loaded"
#: The run's candle was cut short by the day's end: ``[minutes it holds, minutes of a whole one]``.
M_SHORT = "short"
#: Matches the list could not take at the run: ``{"count", "full", "max_adds"}`` (MEDIUM-2).
M_WAITING = "waiting"
#: A run that counted days to an ex-date (M9.13, v0.18.0): ``{"as_of"}``, when Upstox's corporate
#: actions behind the ex-dates it used were last read (epoch ms), or None when none were in use.
M_EX_DATES = "ex_dates"
EX_DATES_UNREAD = "Ex-dates were not available at this check, so no share was checked on them."
#: A run that had no instrument to judge: the screen's universe is empty or was not built yet
#: (the master contract not loaded, a screen made after the day's build). Every member it holds
#: is "not checked", never a miss, so a gap in the data never empties a list (release review HIGH-3).
NOT_LOADED = "Not checked: the instruments of this screen are not loaded yet"


def run_marks(
    *,
    repaired: bool = False,
    late_at: int | None = None,
    would_tell: bool = False,
    not_loaded: bool = False,
    short: tuple[int, int] | None = None,
) -> dict[str, object]:
    """The ``run.marks`` object: a candle read at the run had been repaired after a pause, the run was
    made late (``late_at``, epoch ms), it would have raised an alert (before alerts are connected),
    it had no instrument to judge (``not_loaded``), or its candle is the day's short last one
    (``short``, scheduler.short_of)."""
    marks: dict[str, object] = {}
    if not_loaded:
        marks[M_NOT_LOADED] = True
    if short is not None:
        marks[M_SHORT] = list(short)
    if repaired:
        marks[M_REPAIRED] = True
    if late_at is not None:
        marks[M_LATE] = late_at
    if would_tell:
        marks[M_WOULD_TELL] = True
    return marks


def mark_words(marks: Mapping[str, object] | None) -> tuple[str, ...]:
    """A run's marks as the History tab shows them, in a fixed order."""
    marks = marks or {}
    out = []
    if marks.get(M_NOT_LOADED):
        out.append(NOT_LOADED[0].lower() + NOT_LOADED[1:])
    short = marks.get(M_SHORT)
    if isinstance(short, (list, tuple)) and len(short) == 2:
        out.append(f"short last candle: {short[0]} of {_count(short[1], 'minute', 'minutes')}")
    if marks.get(M_REPAIRED):
        out.append("repaired after a pause")
    late = marks.get(M_LATE)
    if late is not None:
        try:
            out.append(f"checked late at {hm(int(late))} after a restart")
        except (TypeError, ValueError, OverflowError, OSError):
            out.append("checked late after a restart")
    if marks.get(M_WOULD_TELL):
        out.append("would have raised an alert")
    waiting = marks.get(M_WAITING)
    if isinstance(waiting, Mapping) and isinstance(waiting.get("count"), int) and waiting["count"]:
        more = f"{quantity(waiting['count'])} more matched, waiting"
        if waiting.get("full"):
            out.append(f"{more}: the list is full")
        elif isinstance(waiting.get("max_adds"), int):
            out.append(
                f"{more} for the next check (at most {quantity(waiting['max_adds'])} added a check)"
            )
        else:
            out.append(f"{more} for the next check")
    return tuple(out)


def ex_dates_words(marks: Mapping[str, object] | None) -> str | None:
    """How fresh the ex-dates a run counted were, said beside its results (M9.13, v0.18.0): the
    day and time Upstox's corporate actions behind them were last read, the day always named, so
    the line stays true on a page left open. None for a run that counted no ex-date."""
    found = (marks or {}).get(M_EX_DATES)
    if not isinstance(found, Mapping):
        return None
    at = found.get("as_of")
    try:
        moment = _moment(at) if type(at) is int else None
    except (OverflowError, OSError, ValueError):
        moment = None
    if moment is None:
        return EX_DATES_UNREAD
    return (
        f"Ex-dates last read from Upstox at {moment:%H:%M} on {moment:%a} {moment.day} {moment:%b}."
    )


def row_marks(*, forming: bool = False, repaired: bool = False) -> tuple[str, ...]:
    """What a result row says about the candles its figures came from."""
    out = []
    if forming:
        out.append("forming")
    if repaired:
        out.append("repaired after a pause")
    return tuple(out)


# ---- alerts on the page --------------------------------------------------------------------------------

PAUSED_NOTE = "Alerts paused after the first alert"
RESUME = "Resume"


def alerts_words(policy: al.Policy, *, paused: bool = False) -> str:
    """A screen card's alert line: 'Alerts on', 'Alerts off' or the pause notice."""
    if not policy.on:
        return "Alerts off"
    return PAUSED_NOTE if paused else "Alerts on"


#: What a run's alert line becomes when sudarshan-alerts did not take its digest (MEDIUM-9), by
#: the status it answered: 409 market alerts are off, 403 the request was not accepted, None no
#: answer for the digest's 5 minutes of tries.
UNTOLD = {
    409: "No alert sent: market alerts are switched off on the server",
    403: (
        "No alert sent: market alerts did not accept the screener's request; restart "
        "sudarshan-alerts and sudarshan-screener if it happens again"
    ),
    None: "No alert sent: market alerts did not answer for 5 minutes",
}


def untold_words(status: int | None) -> str:
    """The run's alert line after its digest was dropped."""
    return UNTOLD.get(status, UNTOLD[None])


def told_words(decision: al.Decision, policy: al.Policy) -> str:
    """Why a run did or did not raise an alert, for the History tab (never sent to Telegram)."""
    if decision.why == al.TOLD:
        entered = len(decision.entered) + decision.more_entered
        left = len(decision.exited) + decision.more_exited
        parts = []
        if entered:
            parts.append(f"{quantity(entered)} entered")
        if left:
            parts.append(f"{quantity(left)} left")
        news = ", ".join(parts) if parts else "nothing new"
        return f"Alert raised: {news}; {quantity(decision.matches)} match now"
    if decision.why == al.OFF:
        return "Alerts are off for this screen"
    if decision.why == al.PAUSED:
        return PAUSED_NOTE
    if decision.why == al.FEW:
        return (
            f"No alert: {quantity(decision.matches)} match, {quantity(policy.min_matches)} needed"
        )
    if decision.held:
        return f"No alert: nothing new ({quantity(decision.held)} already told today)"
    return "No alert: nothing new"


# ---- the F&O breadth (M9.9) --------------------------------------------------------------------------------
def two_places(value: Fraction) -> str:
    """'62.44': a share to two places, half up, for a card's figure."""
    return str((Decimal(value.numerator) / value.denominator).quantize(CENT, ROUND_HALF_UP))


def _counts(found: Breadth, names: Sequence[tuple[str, str]]) -> str | None:
    """'128 of 205 above VWAP, 117 above yesterday's close': the second total only when it differs."""
    counts = [(c, tail) for what, tail in names if isinstance(c := found.figures.get(what), Count)]
    parts, of = [], None
    for count, tail in counts:
        whole = "" if count.of == of else f" of {quantity(count.of)}"
        parts.append(f"{quantity(count.n)}{whole} {tail}")
        of = count.of
    return ", ".join(parts) or None


#: What each figure of the line says after its number, a line's half at a time.
_HALVES = (
    (("above_vwap", "above VWAP"), ("above_close", "above yesterday's close")),
    (("long_buildup", "in long build-up"), ("short_buildup", "in short build-up")),
)


def breadth_line(found: Breadth, now: int) -> str:
    """The Screener page's small line: 'F&O breadth at 10:15: 128 of 205 above VWAP, 117 above
    yesterday's close · 34 of 207 in long build-up, 22 in short build-up'. A half that could not be
    counted says why once; one nobody follows is left out."""
    said = []
    for names in _HALVES:
        counted = _counts(found, names)
        if counted is not None:
            said.append(counted)
            continue
        whys = [found.figures[what] for what, _ in names if what in found.figures]
        if whys:
            what = "build-ups" if names[0][0] == "long_buildup" else "prices"
            said.append(f"{what} not counted: {_reason(whys[0])}")
    return f"F&O breadth at {when(found.at, now)}: {' · '.join(said)}"


# ---- the engine line ------------------------------------------------------------------------------------

(
    NOT_ANSWERING,
    SWITCHED_OFF,
    WAITING_MASTER,
    CLOSED,
    FEED_DOWN,
    AUCTION,
    WARMING_UP,
    NO_PRICES,
    REAL_TIME,
) = (
    "not_answering",
    "switched_off",
    "waiting_master",
    "closed",
    "feed_down",
    "auction",
    "warming_up",
    "no_prices",
    "real_time",
)
#: The states in the order they win when more than one is true.
STATES = (
    NOT_ANSWERING,
    SWITCHED_OFF,
    WAITING_MASTER,
    CLOSED,
    FEED_DOWN,
    AUCTION,
    WARMING_UP,
    NO_PRICES,
    REAL_TIME,
)

#: The price feed's condition: ticks arriving, or why they are not.
FEED_OK = "ok"
_FEED_DOWN = {
    "reconnecting": "the price feed is reconnecting",
    "token_rejected": "Upstox refused the price feed's token: put the current Analytics Token "
    "in the feed's token file",
    "no_token": "the price feed has no token: put the Analytics Token in the feed's token file",
    "stopped": "the price feed is stopped: start sudarshan-feed again",
    "silent": "the price feed is not answering: check that sudarshan-feed is running",
    "not_linked": "the screener is not connected to the price feed yet",
}


@dataclass(frozen=True, slots=True)
class Engine:
    """What the page knows about the screener right now."""

    now: int
    #: The service answered the page's last question.
    answering: bool = True
    #: Not switched off on the server.
    enabled: bool = True
    #: Today's master contract is loaded (False only on a trading day that still lacks it).
    master_ready: bool = True
    #: A segment the screens use is trading.
    trading: bool = True
    #: While a closing auction runs: when its price is expected (epoch ms).
    auction_at: int | None = None
    #: FEED_OK, or why ticks are not arriving (a key of the table above; others read as reconnecting).
    feed: str = FEED_OK
    feed_since: int | None = None
    #: Instruments whose history is still loading, out of how many.
    loading: int = 0
    total: int = 0
    #: Instruments no price has arrived for yet.
    without_prices: int = 0
    #: The screens' next check (epoch ms).
    next_at: int | None = None


def engine_state(engine: Engine) -> str:
    """The one state the line shows, by the order in STATES."""
    if not engine.answering:
        return NOT_ANSWERING
    if not engine.enabled:
        return SWITCHED_OFF
    if not engine.master_ready:
        return WAITING_MASTER
    if not engine.trading:
        return CLOSED
    if engine.feed != FEED_OK:
        return FEED_DOWN
    if engine.auction_at is not None:
        return AUCTION
    if engine.loading > 0:
        return WARMING_UP
    if engine.without_prices > 0:
        return NO_PRICES
    return REAL_TIME


def engine_words(engine: Engine) -> str:
    """The line under the Screener header, e.g. 'Real-time · next check 10:45'."""
    state = engine_state(engine)
    then = ""
    if engine.next_at is not None:
        then = f" · next check {when(engine.next_at, engine.now)}"
    if state == NOT_ANSWERING:
        return "The screener is not answering"
    if state == SWITCHED_OFF:
        return "Switched off on the server"
    if state == WAITING_MASTER:
        return "Waiting for today's master contract"
    if state == CLOSED:
        return f"Market closed{then}"
    if state == FEED_DOWN:
        since = f" (since {hms(engine.feed_since)})" if engine.feed_since is not None else ""
        return f"Not checking · {_FEED_DOWN.get(engine.feed, _FEED_DOWN['reconnecting'])}{since}"
    if state == AUCTION:
        return auction_words(engine.auction_at)
    if state == WARMING_UP:
        count = _count(engine.total, "instrument", "instruments")
        return f"Warming up · history loading for {quantity(engine.loading)} of {count}"
    if state == NO_PRICES:
        return f"No prices from Upstox for {_count(engine.without_prices, 'instrument', 'instruments')} yet"
    return f"Real-time{then}"


# ---- the list: what a row says about its age ---------------------------------------------------------------

CHIP_NEW, CHIP_SINCE, CHIP_MISSING, CHIP_PINNED, CHIP_REMOVED = (
    "new",
    "since",
    "missing",
    "pinned",
    "removed",
)
#: Tones, mapped by the page to the D tokens: brand ink on its tint, quiet grey, amber, outlined.
TONE_BRAND, TONE_QUIET, TONE_AMBER, TONE_OUTLINE = "brand", "quiet", "amber", "outline"


@dataclass(frozen=True, slots=True)
class Chip:
    """The small tag on a list row: always an icon and a word, never colour alone."""

    kind: str
    text: str
    #: A lucide icon name.
    icon: str
    tone: str
    #: What a screen reader says.
    name: str
    #: A second line for a row that needs one.
    note: str = ""


def chip(row: mem.Row, *, now: int, last_run: int, grace: mem.Grace, screen: str) -> Chip | None:
    """The chip for a row of a screen's list, or None (a row the owner added, or one that left).

    ``last_run`` is the id of the screen's latest run: a row that entered at it is new.
    """
    by = _tidy(screen, 40) or "this screen"
    if row.status == mem.DISMISSED:
        return Chip(
            CHIP_REMOVED,
            "Removed by you",
            "ban",
            TONE_QUIET,
            f"You removed it from the list; {by} will not add it again while it keeps matching",
        )
    if row.status == mem.EXITED:
        return None
    if row.pinned:
        note = ""
        if row.status == mem.MISSING:
            note = f"Last matched {when(row.last_seen_at, now)}"
        return Chip(
            CHIP_PINNED,
            "Pinned",
            "pin",
            TONE_OUTLINE,
            f"Pinned: stays in the list whatever {by} finds",
            note,
        )
    if not row.added_by_screener:
        return None
    if row.status == mem.MISSING:
        return _missing(row, grace, by)
    entered = f"Entered {_entered(row.first_seen_at, now)} by {by}"
    if row.first_seen_run == last_run:
        return Chip(CHIP_NEW, f"New · {hm(row.first_seen_at)}", "circle-plus", TONE_BRAND, entered)
    since = day_words(row.first_seen_at, now)
    return Chip(CHIP_SINCE, f"Since {since}", "clock", TONE_QUIET, entered)


def _entered(at: int, now: int) -> str:
    """'at 10:45', 'on Mon at 10:45', 'on 12 Oct at 10:45'."""
    if _moment(at).date() == _moment(now).date():
        return f"at {hm(at)}"
    return f"on {day_words(at, now)} at {hm(at)}"


def _missing(row: mem.Row, grace: mem.Grace, by: str) -> Chip:
    base = f"Not matching {by} at the last run"
    if grace.mode == mem.RUNS:
        text = f"Missing {row.misses} of {grace.n}"
        name = f"{base}; {_count(grace.n, 'run is', 'runs are')} allowed before it leaves"
    elif grace.mode == mem.DAY_END:
        text, name = "Missing · leaves at day end", f"{base}; it leaves at the end of the day"
    else:
        text, name = "Missing · stays in list", f"{base}; it stays until you remove it"
    return Chip(CHIP_MISSING, text, "hourglass", TONE_AMBER, name)


def exited_words(exits: Sequence[tuple[str, int]], limit: int = EXITS_SHOWN) -> str:
    """Under a target list: 'Exited today: INFY 11:30, TCS 12:15' (symbol and exit time, in order)."""
    if not exits:
        return ""
    shown = ", ".join(f"{_tidy(symbol, 24)} {hm(at)}" for symbol, at in exits[:limit])
    text = f"Exited today: {shown}"
    if len(exits) > limit:
        text += f" and {len(exits) - limit} more"
    return text


# ---- the dashboard: a card says what it is and why it is or is not live (M9.16) ---------------------------
DASH_CONFLICT = (
    "The dashboard was changed on another screen. Nothing was saved; it shows the latest now, so "
    "repeat the change."
)
DASH_GONE = "That screen is no longer there, so its widget was removed."
DASH_REMOVED = "Removed from the dashboard. The screen and its list are kept."
DASH_NO_SERIES = "No checks yet today."

#: The ways a card describes how its screen is checked.
MODE_INTRADAY, MODE_FORMING_DAY, MODE_AFTER_CLOSE = "intraday", "forming_day", "after_close"
MODE_MARKET_OPEN, MODE_MARKET_CLOSE = "market_open", "market_close"
#: The ways that check once a day.
ONCE_MODES = (MODE_MARKET_OPEN, MODE_MARKET_CLOSE, MODE_AFTER_CLOSE)


def once_words(mode: str, after_close: str) -> str:
    """When a screen that checks once a day does: 'at market open (09:16)', 'at market close',
    'after the close (16:05)'."""
    if mode == MODE_MARKET_OPEN:
        return "at market open (09:16)"
    return "at market close" if mode == MODE_MARKET_CLOSE else f"after the close ({after_close})"


def mode_words(mode: str, tf: int | None, after_close: str) -> str:
    """'5-min closes', 'Forming day candle · each 15-min close', 'After the close (16:05)', 'At
    market open (09:16)'."""
    if mode in ONCE_MODES:
        said = once_words(mode, after_close)
        return said[0].upper() + said[1:]
    if mode == MODE_FORMING_DAY:
        return f"Forming day candle · each {tf}-min close"
    return f"{tf}-min closes"


def waits_words(tf: T.TF, need: int, most: int) -> str:
    """Why a screen cannot judge yet: it needs more candles than today gives."""
    return f"{why_words(T.Why(T.NEEDS_HISTORY, (need, str(tf), most)))}."


def kept_words(tf: T.TF, need: int, kept: int) -> str:
    """Why a screen cannot judge even with past days (M9.1 D4): it needs more than are kept."""
    kind = "day candles" if tf == T.DAY else "week candles"
    return f"Needs {quantity(need)} {kind}, and {quantity(kept)} are kept. Use a shorter length."


def rests_words(on: bool, sessions: int, kept: int) -> dict[str, str]:
    """What a line on minute candles rests on, said under the candle chips where it is built:
    ``quarter`` for candles of 15 minutes and the sizes made of them, ``other`` for the rest.
    ``sessions`` earlier sessions of 15-minute candles are read so far, of the ``kept``."""
    afresh = "Candles of this size start afresh each morning"
    if not on:
        return {
            "quarter": "Past days are switched off on the server, so each morning this line starts "
            "from that day's own candles.",
            "other": f"{afresh}.",
        }
    if sessions >= kept:
        quarter = (
            f"For shares and indices it goes on from the 15-minute candles of the last {kept} "
            "sessions, so it is ready at the day's first candle. A share first followed during the "
            "day starts from that day's own candles."
        )
    elif sessions:
        quarter = (
            "For shares and indices it goes on from the 15-minute candles of earlier days: "
            f"{_count(sessions, 'session is', 'sessions are')} read so far, of the {kept} kept. "
            "The rest is read after the close and before 08:30."
        )
    else:
        quarter = (
            "The 15-minute candles of earlier days are not read yet; they are read after the "
            "close and before 08:30. Until then this line starts from the day's own candles."
        )
    other = (
        f"{afresh}: earlier days are kept in candles of 15 minutes. For a line that is ready at "
        "the day's first candle, pick 15, 30 or 60 minutes."
    )
    return {"quarter": quarter, "other": other}


def coming_words(tf: T.TF, need: int, have: int) -> str:
    """Why a screen cannot judge yet though past days are on: the 15-minute candles of earlier days
    its line needs are still being read (``have`` candles of its size so far)."""
    asked = f"Needs {_count(need, 'candle', 'candles')} of {quantity(int(tf))} minutes"
    return (
        f"{asked}, and {quantity(have)} are read so far. The rest is read after the close and "
        "before 08:30."
    )


def series_words(points: Sequence[tuple[int, int]]) -> str:
    """For a screen reader: 'Matches at each check today: 0, 2, 3, 5, 7; latest 7 at 11:15.'"""
    if not points:
        return DASH_NO_SERIES
    shown = ", ".join(str(matches) for _, matches in points)
    at, matches = points[-1]
    return f"Matches at each check today: {shown}; latest {matches} at {hm(at)}."


def paused_add_words(used: int, limit: int) -> str:
    return (
        f"Added Paused: {used} of {limit} screens already check through the day. Pause one to "
        "start this."
    )


def over_keys_words(total: int, limit: int, rolls: int = 0) -> str:
    """A screen refused at save for the key limit (GA7.3): which limit, and how far over; ``rolls``
    are the futures only its Rollover line adds, said because its list does not show them."""
    extra = ""
    if rolls:
        noun = "is a future" if rolls == 1 else "are futures"
        extra = f"{quantity(rolls)} of them {noun} for its Rollover line. "
    return (
        f"With this screen the screener would follow {quantity(total)} instruments tick by tick, "
        f"{quantity(total - limit)} over its limit of {quantity(limit)}. {extra}Pause another "
        "screen, or choose a smaller list for this one."
    )


def list_missing_words(name: str, shipped: list[str]) -> str:
    """A screen on a NIFTY list that is not here: refused when it is saved or resumed, never left
    to run on nothing."""
    have = ", ".join([*shipped, "the F&O stocks"])
    return (
        f"{name} cannot be used yet: its list of stocks is not here. Give its file on the Library "
        f"tab, under NIFTY lists, or choose {have} or one of your watchlists."
    )


# ---- a NIFTY list the owner gives (M9.2 D4) ----------------------------------------------------------
NO_LIST = "No list yet."
LIST_LATER = (
    "Today's contract list is not here yet, so the shares could not be looked up. It loads after "
    "the day's login; give the file again then. Nothing was kept."
)
LIST_DAY = "Pick the day you downloaded the list: today or an earlier day. Nothing was kept."
LIST_NOT_KEPT = "The list could not be kept just now. Try again in a minute."
_CHANGES = "NSE changes the index in March and September"


def day_of(day: date) -> str:
    """'26 Dec 2026'."""
    return f"{day.day} {day:%b %Y}"


def list_line(shares: int, as_of: date, days: int, old: bool) -> str:
    """What a list is and of when it is; one that is old says so, and what to do."""
    line = f"{_count(shares, 'share', 'shares')}, list of {day_of(as_of)}."
    if not old:
        return line
    return f"{line} It is {quantity(days)} days old, and {_CHANGES}: give the new file."


def list_strange(found: int, total: int) -> str:
    return (
        f"Only {quantity(found)} of the {quantity(total)} symbols in this file are NSE shares on "
        "today's contract list, so it is not used. Download the list again from the index's page."
    )


def list_found_lines(
    found: int, missing: Sequence[str], named: int, bad: int, lines: Sequence[int], repeated: int
) -> list[str]:
    """What was read out of the owner's file, and what was not."""
    out = [f"{_count(found, 'share is', 'shares are')} on today's contract list."]
    if missing:
        names, more = ", ".join(missing[:named]), len(missing) - named
        rest = f" and {quantity(more)} more" if more > 0 else ""
        out.append(
            f"Not on it, so not looked at until {'it is' if len(missing) == 1 else 'they are'}: "
            f"{names}{rest}."
        )
    if bad:
        at = ", ".join(str(n) for n in lines)
        where = f" ({'line' if len(lines) == 1 else 'lines'} {at}{' and more' if bad > len(lines) else ''})"
        out.append(
            f"{_count(bad, 'line', 'lines')} without a readable symbol left out{where if at else ''}."
        )
    if repeated:
        out.append(f"{_count(repeated, 'line repeats', 'lines repeat')} a share; it counts once.")
    return out


def list_cost(shares: int, beside: int, max_keys: int) -> list[str]:
    """What a screen on the list costs, said before it is kept: ``beside`` of its shares are no
    F&O stocks, whose earlier days are read anyway."""
    first = (
        "A screen on this list checks once a day, after the close (16:05), on day and week candles. "
        "Its shares are not followed tick by tick"
    )
    if shares > max_keys:
        first += (
            f": the screener follows {quantity(max_keys)} instruments at most, and your other "
            "screens need them"
        )
    out = [f"{first}."]
    if beside:
        out.append(
            f"{_count(beside, 'share is no F&O stock', 'shares are no F&O stocks')}: while a screen "
            "uses the list, the evening's reading of earlier days takes up to half an hour longer. "
            "The first check that can judge them all is the day after."
        )
    return out


def paused_keys_words(total: int, limit: int) -> str:
    return (
        f"Added Paused: with it the screener would follow {quantity(total)} instruments tick by "
        f"tick, {quantity(total - limit)} over its limit of {quantity(limit)}. Pause another "
        "screen to start this."
    )


def _as_of(at: int | None, now: int) -> str:
    return f" · matches as of {when(at, now)}" if at else ""


def card_line_words(
    kind: str,
    *,
    reason: str | None,
    engine_line: str,
    run_at: int | None,
    now: int,
    after_close: str,
    next_at: int | None = None,
    mode: str = MODE_AFTER_CLOSE,
) -> str:
    """The sentence under a card's head (design 3.6): the card's own for a screen that is stopped,
    paused or checked once a day (kind ``after_close``, which ``mode`` words); the engine line's own
    words, as they are, for the rest."""
    if kind == "stopped":
        return f"Stopped · {reason}" if reason else "Stopped"
    if kind == "paused":
        return f"Paused · not checking{_as_of(run_at, now)}"
    if kind == "after_close":
        return f"Checks {once_words(mode, after_close)}{_as_of(run_at, now)}"
    if kind == "closed":
        return f"{engine_line}{_as_of(run_at, now)}"
    if kind == "checking":  # a count card: checks arrive, no prices tick
        return f"Checking · next check {when(next_at, now)}" if next_at else "Checking"
    return engine_line


DASH_ROWS = "Show 5, 10 or 20 rows."
DASH_KIND = "Pick a table or a count."
DASH_SORT = (
    "Sort by the day's change, the price, the time it entered or one of the screen's values, "
    "up or down."
)
DASH_VALUES = "Pick up to two of the screen's values, each once."
DASH_ORDER = "The order could not be read. Open the dashboard again, then repeat the move."
DASH_WHEN = "Pick when to check: during the day, or after the close."
DASH_WHEN_DAY_ONLY = "Only a screen that reads day candles alone can choose when it checks."
DASH_PICK = "Pick a screen or a preset to add."
DASH_NOTHING = "Pick what to change on the widget."
