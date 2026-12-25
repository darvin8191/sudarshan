"""How a screen's own entries moved after they entered (M9.20, GA7.7 and GA7.8). Pure.

An entry is membership's ENTERED: a match that became a member at a run, with the price that run
recorded (the last price at the check) and the screen's conditions at the time (``rule_of``).
BACK, STILL, the first run's baseline and a match that waited for room in the list are not
entries; neither is anything a superseded run judged. ``runs.record`` keeps one ``entry`` row for
each, in the run's own transaction.

The exits (``exits``, GA7.7b) are measured from the screener's own 1-minute bars of the entry's day,
never from REST or history, on the entry's own grid (the screen's candles of N minutes, as
``candles.aggregate`` builds them with the day's pauses). For each horizon:

1. after h candles the horizon ends at ``T = candle_end + h x N``, and its exit is the close of
   the candle that ends at T: its last trade, carried from the last trade before when that candle
   had none. "close" ends at the instrument's session end: its segment's, or an expiring
   contract's own stop (``sessions.expiry_close``: from 7 Dec 2026 an index contract stops at
   15:30 on its expiry day). The day's last candle holds a closing auction's print and, from 7 Dec
   2026, an index's closing value (bars.py puts each in the cash session's last minute);
2. ``after_close``: T is after the session end, or the check itself came at or after it;
3. ``late``: T is not after the check (a late check after a restart): an exit is never earlier
   than the price it is measured from;
4. ``paused``: a pause over GAP_S (the feed's, the service's, or the instrument's own gap) touched
   the time from the check to T, or the exit candle is UNVERIFIED;
5. ``no_price``: the run recorded no price; a screen that checks after the close (timeframe
   ``after_close``) is ``next_day`` at every horizon (its exits need the next days' prices);
   A screen that checks at market close is the same; one that checks at market open is judged on
   the day's first minute, so its candles are of 1 minute (``candle_minutes``);
6. ``no_bars``: no bar of the day at or before T is kept (the day's bars were cleared first);
7. with ``now`` (today), a horizon whose candle is not closed yet is ``pending``, never measured
   and never stored. A candle is closed SETTLED_MS after its end; the day's last one also waits for
   the last moment its closing print may come.

The move is (exit - price) / price x 100 as a Decimal, two places, half up.

While past days are kept (M9.20 D4) each entry has the sessions after it too, 1, 2, 3 and 5 of them
(``history/after.py``), and NIFTY 50 over the same span beside every horizon: from its level at the
check (``entry.bench``) to its level at the horizon's end (``with_index`` for the day's own).

The report (``report``, GA7.8a) counts a screen's entries in the chosen sessions: those made under
its current conditions, or every one with ``show_all`` (S3). Per horizon: how many were measured,
rose, fell and stayed unchanged (by the move as shown, two places), the average, the median and
the middle half (``statistics.quantiles``, inclusive), and how many were not measured, by reason,
or wait for their candle. Under 10 measured it gives counts only; 10 to 29 are a rough guide
(S2). A horizon no check of the day can reach (3 candles of 240 minutes: ``out_of_day``) says that,
in place of a bare "None measured". It is a price move (a rise is +), with no buy or sell reading,
and says so.

Nothing here reads the database, the clock or the feed: every input is an argument.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sudarshan.alerts.market.clock import Pause, paused_during, within
from sudarshan.alerts.market.sessions import AUCTION, Session, expiry_close, key_day, segment_of
from sudarshan.autologin.schedule import IST
from sudarshan.regimes import index_derivative

from .bars import Bar
from .candles import aggregate
from .events import contract_expiry
from .history import after  # M9.20 D4: the next sessions, and the index beside them
from .types import AFTER_CLOSE as AFTER_THE_CLOSE  # the run; AFTER_CLOSE below is a reason
from .types import MARKET_CLOSE, MARKET_OPEN, UNVERIFIED

#: What changes what a screen matches: where it looks, when it checks and its conditions. Its
#: name, rank, list and alerts do not.
RULE_FIELDS = ("universe", "run", "where")
RULE_CHARS = 16
#: The horizons, in the order the page shows them: after 1, 3, 5 and 10 candles, and the close.
HORIZONS = ("1", "3", "5", "10", "close")
CANDLES = {"1": 1, "3": 3, "5": 5, "10": 10}
LATE, AFTER_CLOSE, PAUSED, NO_PRICE, NO_BARS, NEXT_DAY = (
    "late", "after_close", "paused", "no_price", "no_bars", "next_day",
)  # fmt: skip
#: Why a horizon was not measured, in the order the page lists them.
REASONS = (LATE, AFTER_CLOSE, PAUSED, NO_PRICE, NO_BARS, NEXT_DAY)
#: ... and why a session after the entry was not (M9.20 D4).
SESSION_REASONS = (NO_PRICE, after.SPLIT, after.NO_DAYS)
#: Today's horizon whose candle has not closed yet: answered, never stored.
PENDING = "pending"
#: The longest usual session in minutes: futures and options from 7 Dec 2026, 09:15 to 15:45.
DAY_MIN = 390
#: A candle counts as closed this long after its end: the seal's 5 s and the feed job's write of
#: the sealed minute after it (a second's tick), so its last minute is in the store.
SETTLED_MS = 10_000
MINUTE_MS = 60_000
CENT = Decimal("0.01")


def rule_of(spec: Mapping[str, Any]) -> str:
    """The screen's conditions as one short id: the first 16 hex characters of sha256 over the
    canonical JSON of its universe, its run and its conditions."""
    canonical = json.dumps(
        {name: spec.get(name) for name in RULE_FIELDS}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:RULE_CHARS]


def entry_rows(
    changes: Iterable[Any],
    *,
    screen_id: int,
    run_id: int,
    session: int,
    tf: str,
    candle: tuple[int, int],
    ran_at: int,
    rule: str,
    entered: str,
    bench: int | None = None,
) -> list[dict[str, Any]]:
    """The ``entry`` rows of a run: one for each change whose event is ``entered`` (membership's
    ENTERED), with the price the run recorded for it, and NIFTY 50's level then (``bench``)."""
    return [
        {
            "screen_id": screen_id,
            "run_id": run_id,
            "session": session,
            "key": change.row.key,
            "symbol": change.row.symbol,
            "exchange": change.row.exchange,
            "tf": tf,
            "candle_start": candle[0],
            "candle_end": candle[1],
            "ran_at": ran_at,
            "price": change.row.entry_price,
            "rule": rule,
            "bench": bench,
        }
        for change in changes
        if change.event == entered
    ]


# ---- the exits (GA7.7b) ----------------------------------------------------------------------
def bars_of(rows: Iterable[Mapping[str, Any]]) -> list[Bar]:
    """``bar_today`` rows as bars, oldest first."""
    found = [
        Bar(r["start"], r["o"], r["h"], r["l"], r["c"], r["v"],
            r["oi"] if r.get("oi") is not None else -1, r.get("atp") or 0, r.get("flags") or 0,
            r.get("last_trade") or r["start"])
        for r in rows
    ]  # fmt: skip
    return sorted(found, key=lambda bar: bar.start)


def session_end(key: str, symbol: str, grid: Session) -> int:
    """When the instrument stops trading on the grid's day: its segment's end, or an expiring
    contract's own stop on its expiry day, whichever is earlier."""
    segment = segment_of(key)
    expiry = contract_expiry(symbol, segment)
    if expiry is None or expiry != grid.key:
        return grid.end
    stop = expiry_close(segment, key_day(expiry), index=index_derivative(symbol))
    return grid.end if stop is None else min(grid.end, stop)


def print_until(key: str, sessions: Mapping[str, Session]) -> int | None:
    """The last moment a closing print may still change the day's last candle of ``key``: a cash
    stock's auction print or an index's closing value; None when none can come."""
    segment = segment_of(key)
    grid, auction = sessions.get(segment), sessions.get(segment + AUCTION)
    found = [
        at
        for at in (auction.auction_until if auction else None, grid.close_until if grid else None)
        if at
    ]
    return max(found) if found else None


def move(price: int, exit_price: int) -> Decimal:
    """The move from ``price`` to ``exit_price`` in percent, two places half up (never -0.00)."""
    found = ((Decimal(exit_price) - Decimal(price)) * 100 / Decimal(price)).quantize(
        CENT, ROUND_HALF_UP
    )
    return found if found else CENT * 0


def candle_minutes(tf: str) -> int | None:
    """The minutes of the candles an entry's horizons are counted in, from its run's timeframe
    label (``RunKey.tf``): None for a run on the finished day, which has none."""
    if tf == MARKET_OPEN:
        return 1
    return int(tf) if tf.isdigit() else None


def _all(why: str) -> dict[str, dict[str, Any]]:
    return {horizon: {"why": why} for horizon in HORIZONS}


def exits(
    entry: Mapping[str, Any],
    bars: Sequence[Bar],
    grid: Session | None,
    *,
    end: int | None = None,
    pauses: Sequence[Pause] = (),
    now: int | None = None,
    until: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Each horizon's exit of one entry (the module notes): ``{"p": paise, "at": T}`` measured,
    else ``{"why": reason}``. ``bars`` are the instrument's bars of the entry's day, ``grid`` its
    segment's session that day, ``end`` its own end (``session_end``), ``pauses`` the day's pauses
    that apply to it (the shared ones and its own gaps), ``now`` the moment for today's entries
    (None once the day is over) and ``until`` the last moment its closing print may come."""
    minutes = candle_minutes(str(entry.get("tf")))
    if minutes is None:
        return _all(NEXT_DAY)
    price = entry.get("price")
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        return _all(NO_PRICE)
    if grid is None:
        return _all(NO_BARS)
    end = grid.end if end is None else end
    ran_at = int(entry["ran_at"])
    if ran_at >= end:
        return _all(AFTER_CLOSE)
    held = within(tuple(pauses), grid.start, end) if pauses else ()
    out = {}
    for horizon in HORIZONS:
        at = (
            end
            if horizon == "close"
            else entry["candle_end"] + CANDLES[horizon] * minutes * MINUTE_MS
        )
        out[horizon] = _one(at, ran_at, end, bars, grid, minutes, held, now, until)
    return out


def _one(at, ran_at, end, bars, grid, minutes, held, now, until) -> dict[str, Any]:
    if at > end:
        return {"why": AFTER_CLOSE}
    if at <= ran_at:
        return {"why": LATE}
    if now is not None:
        settled = at + SETTLED_MS
        if at == end and until is not None:
            settled = max(settled, until + SETTLED_MS)
        if now < settled:
            return {"why": PENDING}
    if held and paused_during(held, ran_at, at):
        return {"why": PAUSED}
    candles, _forming = aggregate(bars, minutes, grid, at, held)
    last = candles[-1] if candles else None
    if last is not None and last.start < at <= last.end:  # the exit candle traded
        if last.flags & UNVERIFIED:
            return {"why": PAUSED}
        return {"p": last.c, "at": at}
    before = [bar for bar in bars if bar.end <= at]  # carried from the last trade before it
    if not before:
        return {"why": NO_BARS}
    return {"p": before[-1].c, "at": at}


#: An index bar this old at a horizon's end does not say where the index stood then.
BENCH_AGE_MS = 3 * MINUTE_MS


def with_index(
    entry: Mapping[str, Any], found: dict[str, dict[str, Any]], bench: Sequence[Bar]
) -> dict[str, dict[str, Any]]:
    """``found`` with NIFTY 50's level at each measured horizon (``b``), from its bars of the day
    (M9.20 D4); nothing is added for an entry whose run noted no level of it."""
    if entry.get("bench") is None or not bench:
        return found
    ends = [bar.end for bar in bench]
    out = {}
    for name, exit_ in found.items():
        place = bisect_right(ends, exit_["at"]) - 1 if "p" in exit_ else -1
        near = place >= 0 and exit_["at"] - ends[place] < BENCH_AGE_MS
        out[name] = {**exit_, "b": bench[place].c} if near else exit_
    return out


def pending(found: Mapping[str, Mapping[str, Any]]) -> bool:
    """Whether a horizon still waits for its candle: such exits are answered, never stored."""
    return any(value.get("why") == PENDING for value in found.values())


# ---- the report (GA7.8a) ---------------------------------------------------------------------
#: The periods the owner may pick, in sessions; the one shown first.
PERIODS = (10, 30, 100)
DEFAULT_PERIOD = 30
#: The newest entries the answer lists one by one.
ROWS_SHOWN = 50
#: Under FEW measured a horizon gives counts only; under PLAIN it is a rough guide (S2).
FEW, PLAIN = 10, 30
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WORDS = {
    "title": "How entries moved after they entered",
    "caution": (
        "Not a backtest: this screen's own entries as they happened, measured from the price at "
        "its check, before charges and slippage. Past moves do not say what comes next."
    ),
    "day_screen": (
        "This screen checks once a day, after the close. Its entries need the days after them, "
        "and past days are switched off."
    ),
    "close_screen": (
        "This screen checks once a day, at market close. Its entries need the next days' prices, "
        "which come in a later release."
    ),
    "rough": "Few entries: a rough guide only.",
    # M9.20 D4: what the session horizons are
    "sessions": (
        "After 1, 2, 3 and 5 sessions: to that day's close; a holiday is no session. NIFTY 50 is "
        "measured from the same moment to the same close."
    ),
    # v0.27.0 history review 5, 6: what the session horizons leave out, said where they are read
    "not_traded": (
        "A share that did not trade on a day is taken at its last close before it; so is one that "
        "no longer trades under its old code after a split or a merger, which then shows no move. "
        "Dividends are not added back."
    ),
    "after_close": (
        "This screen checks after the close: its entries are measured from that day's closing "
        "price, which could no longer be bought by then."
    ),
}


def _notes(tf: str) -> list[str]:
    """What the session horizons do not show, under their own sentence: for a screen that checks
    after the close, where its entries are measured from; for every screen, a day without a
    trade and dividends."""
    first = [WORDS["after_close"]] if tf == AFTER_THE_CLOSE else []
    return [*first, WORDS["not_traded"]]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _day(session: int, year: bool = False) -> str:
    found = key_day(session)
    text = f"{found.day} {MONTHS[found.month - 1]}"
    return f"{text} {found.year}" if year else text


def _span(first: int, last: int) -> str:
    """'2 Oct to 20 Nov 2026'; one day alone, '20 Nov 2026'."""
    if first == last:
        return _day(last, True)
    return f"{_day(first, first // 10000 != last // 10000)} to {_day(last, True)}"


def _text(value: Decimal) -> str:
    found = value.quantize(CENT, ROUND_HALF_UP)
    return str(found if found else CENT * 0)


def out_of_day(key: str, minutes: int | None) -> bool:
    """Whether the day is always over before a horizon ends: even from the day's first check, at
    its first candle's close, in the longest usual session (``DAY_MIN``). ``minutes`` is the
    horizon's own length, ``horizon``'s."""
    if key == "close" or minutes is None:
        return False
    return minutes + minutes // CANDLES[key] > DAY_MIN


def note(n: int) -> str | None:
    """What a horizon's sample allows (S2): counts only, a rough guide, or nothing to add."""
    if n < FEW:
        return "None measured." if n == 0 else f"{n} measured: too few to work out a rate."
    return WORDS["rough"] if n < PLAIN else None


def beside(pairs: Sequence[tuple[Decimal, Decimal]]) -> dict[str, Any]:
    """NIFTY 50 over the same spans (M9.20 D4): of the entries whose index level is known at both
    ends, its average move and how many did better than it."""
    n = len(pairs)
    average = _text(sum((index for _, index in pairs), Decimal(0)) / n) if n >= FEW else None
    return {"n": n, "average": average, "ahead": sum(1 for own, index in pairs if own > index)}


def _index_move(entry: Mapping[str, Any], found: Mapping[str, Any]) -> Decimal | None:
    bench = entry.get("bench")
    return move(bench, found["b"]) if bench and found.get("b") else None


def horizon(key: str, minutes: int | None, entries: Sequence[Mapping[str, Any]]) -> dict:
    """One horizon's figures over ``entries`` (each with ``price`` and ``exits``)."""
    moves: list[Decimal] = []
    pairs: list[tuple[Decimal, Decimal]] = []
    next_days = key in after.KEYS
    missed = dict.fromkeys(SESSION_REASONS if next_days else REASONS, 0)
    waiting = 0
    for entry in entries:
        found = (entry.get("exits") or {}).get(key) or {"why": PENDING}
        if "p" in found:
            moves.append(move(entry["price"], found["p"]))
            if (index := _index_move(entry, found)) is not None:
                pairs.append((moves[-1], index))
        elif found.get("why") in missed:
            missed[found["why"]] += 1
        else:
            waiting += 1
    n = len(moves)
    figures = {"average": None, "median": None, "p25": None, "p75": None}
    if n >= FEW:
        quartiles = statistics.quantiles(moves, n=4, method="inclusive")
        figures = {
            "average": _text(sum(moves, Decimal(0)) / n),
            "median": _text(statistics.median(moves)),
            "p25": _text(quartiles[0]),
            "p75": _text(quartiles[2]),
        }
    return {
        "key": key,
        "minutes": minutes,
        **({"sessions": int(key[1:])} if next_days else {}),
        "n": n,
        "rose": sum(1 for m in moves if m > 0),
        "fell": sum(1 for m in moves if m < 0),
        "flat": sum(1 for m in moves if m == 0),
        **figures,
        "missed": missed,
        "pending": waiting,
        "note": _never(key, minutes) if not n and out_of_day(key, minutes) else note(n),
        **({"index": beside(pairs)} if pairs else {}),
    }


def _never(key: str, minutes: int) -> str:
    n = CANDLES[key]
    return (
        f"Never measured: the day is over before {_plural(n, 'candle', 'candles')} of "
        f"{minutes // n} minutes {'passes' if n == 1 else 'pass'} after a check."
    )


def _row(entry: Mapping[str, Any], keys: Sequence[str]) -> dict[str, Any]:
    exits = entry.get("exits") or {}
    moves, index, waiting = {}, {}, []
    for key in keys:
        found = exits.get(key) or {"why": PENDING}
        moves[key] = str(move(entry["price"], found["p"])) if "p" in found else None
        if "p" in found and (beside_it := _index_move(entry, found)) is not None:
            index[key] = str(beside_it)
        if found.get("why") == PENDING:
            waiting.append(key)
    return {
        "entry_id": entry["id"],
        "session": entry["session"],
        "at": entry["ran_at"],
        "symbol": entry["symbol"],
        "exchange": entry["exchange"],
        "price": entry["price"],
        "moves": moves,
        **({"index": index} if index else {}),
        "pending": waiting,
    }


def report(
    entries: Sequence[Mapping[str, Any]],
    *,
    screen_id: int,
    rule: str,
    tf: str,
    days: int,
    show_all: bool,
    period_from: int,
    counting_since: int | None,
    now: int,
    past_days: bool = False,
) -> dict[str, Any]:
    """The After entry answer (the module notes) for ``entries``, the screen's entries of the
    period newest first, each with its exits (today's worked out by the caller): ``rule`` and
    ``tf`` are the screen's now, ``period_from`` the first session of the period, and
    ``counting_since`` the session the file began keeping entries. With ``past_days`` the exits
    hold the session horizons too (history/after.py); a screen that checks after the close has
    those alone."""
    earlier = sum(1 for e in entries if e["rule"] != rule)
    counted = list(entries) if show_all else [e for e in entries if e["rule"] == rule]
    current = [e["session"] for e in entries if e["rule"] == rule]
    rule_since = min(current) if earlier and current else None
    days_of = sorted({e["session"] for e in counted})
    minutes = candle_minutes(tf)
    keys = (() if past_days and minutes is None else HORIZONS) + (after.KEYS if past_days else ())
    horizons = [
        horizon(key, CANDLES[key] * minutes if minutes and key in CANDLES else None, counted)
        for key in keys
    ]
    if minutes is None and not past_days:
        sample = WORDS["close_screen" if tf == MARKET_CLOSE else "day_screen"]
    elif not counted:
        sample = (
            f"No entries yet since its conditions changed. Earlier: {earlier} more."
            if earlier and not show_all
            else f"No entries yet in the last {days} sessions."
        )
    elif earlier and not show_all:
        sample = (
            f"From {_plural(len(counted), 'entry', 'entries')} since its conditions changed "
            f"({_day(rule_since or days_of[0])}). Earlier: {earlier} more."
        )
    else:
        sample = (
            f"From {_plural(len(counted), 'entry', 'entries')} on "
            f"{_plural(len(days_of), 'session', 'sessions')}, {_span(days_of[0], days_of[-1])}."
        )
    if (minutes or past_days) and counting_since and period_from < counting_since:
        sample += f" Entries are kept from {_day(counting_since, True)}."
    # The day too, as the ex-dates line says it, so a tab left open over a weekend never reads
    # Friday's figures as worked out this morning (v0.18.0 review L6).
    moment = datetime.fromtimestamp(now / 1000, IST)
    worked = f"{moment:%H:%M} on {moment:%a} {moment.day} {moment:%b}"
    return {
        "screen_id": screen_id,
        "days": days,
        "all": show_all,
        "tf": "after_close" if minutes is None else str(minutes),
        "from_session": days_of[0] if days_of else None,
        "to_session": days_of[-1] if days_of else None,
        "sessions": len(days_of),
        "entries": len(counted),
        "counting_since": counting_since,
        "rule_since": rule_since,
        "earlier": earlier,
        "horizons": horizons,
        "rows": [_row(entry, keys) for entry in counted[:ROWS_SHOWN]],
        "words": {
            "title": WORDS["title"],
            "sample": sample,
            "caution": WORDS["caution"],
            "line": f"Worked out at {worked} from "
            + (
                "the screener's own prices and the days' closes."
                if past_days
                else "the screener's own prices."
            ),
            **({"sessions": WORDS["sessions"], "notes": _notes(tf)} if past_days else {}),
        },
    }


__all__ = [
    "AFTER_CLOSE", "HORIZONS", "LATE", "NEXT_DAY", "NO_BARS", "NO_PRICE", "PAUSED", "PENDING",
    "PERIODS", "REASONS", "RULE_FIELDS", "bars_of", "entry_rows", "exits", "horizon", "move",
    "note", "pending", "print_until", "report", "rule_of", "session_end",
]  # fmt: skip
