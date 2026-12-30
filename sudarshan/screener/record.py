"""The day's closing record (M9.25, M9.9, M9.22): what the screener keeps of each session from the
feed's ticks, because Upstox keeps no IV history to read back later.

- ``iv_daily``, one row an underlying (NIFTY and BANKNIFTY, ``catalog.UNDERLYINGS``) at the IV
  instant, five minutes before the cash close (15:25): ``atm_iv`` the mean of the ATM call's and
  put's IV of the nearest monthly expiry at least ``MONTHLY_MIN_SESSIONS`` sessions away (the
  series a rank is worked on), ``near_iv`` the same on the nearest expiry, ``straddle`` the
  nearest expiry's ATM call plus put, ``pcr`` and ``max_pain`` of the ``NEAR_STRIKES`` strikes of
  the nearest expiry nearest the money (not the whole expiry, as the Options page's PCR is), and
  India VIX's last value, written at the OI instant once the cash close has passed.
- ``oi_daily``, one row a followed futures or option contract not expiring that day, at the OI
  instant, five minutes after the F&O close: the last open interest the feed delivered by then,
  with its last price, volume and the frame's time. It is the feed's figure, never the
  exchange's published one. Beside the index sets, the record follows the nearest future of
  every F&O underlying that does not expire that day (``futures_set``, N6.1): the build-up
  board's yesterday, kept whether or not a screen follows them. Each of those futures is kept a
  second time under its underlying (``near:RELIANCE``, ``near_rows``): a contract lives a month
  and its key says nothing once it has expired, and an open interest percentile ranks today
  among months of days.

The instants come from the market clock (``clock.Market.sessions``: the F&O close is 15:40 until
6 Dec 2026 and 15:45 from 7 Dec, so the OI instant is 15:45, then 15:50; a special session's own
closes give its own). A holiday writes nothing. A figure that cannot be measured is NULL with its
reason in ``missed``, never guessed; an instant the service was not running at stays empty.

A day of ``iv_daily`` nobody measured may be worked out later from Upstox's closing prices, for the ATM IV
alone (history/iv_reader.py, D9): its ``source`` is ``CLOSE``, a measured day's is NULL, and it never takes
a measured one's place. What a screen, a preset or the replay check ranks on is the measured days
(``measured``); a place in the year that counts both says how many were worked out.

Pure: frames, listings, sessions and the calendar come in as arguments.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sudarshan.alerts.market.grain import paise

from . import catalog as cat
from . import options
from .types import Why

#: The underlyings recorded (R2).
UNDERLYINGS = cat.UNDERLYINGS
#: PCR and max pain of this many strikes of the nearest expiry, nearest the money (R5).
NEAR_STRIKES = 21
#: The monthly expiry an IV series is worked on is at least this many sessions away (R3).
MONTHLY_MIN_SESSIONS = 2
IV_BEFORE_CASH_MS = 5 * 60_000
OI_AFTER_FO_MS = 5 * 60_000
#: The record's keys are claimed from this long before the IV instant (15:10) ...
CLAIM_BEFORE_IV_MS = 15 * 60_000
#: ... to this long after the OI instant.
CLAIM_AFTER_OI_MS = 60_000
#: An ATM leg counts when its frame came within this long before the instant.
FRESH_MS = 10 * 60_000
#: An instant is measured when the service sees it within this long; later, it was missed.
LATE_MS = 60_000
#: What an ``oi_daily`` key begins with when the row is an underlying's nearest future's, not a
#: contract's (``near_rows``).
NEAR = "near:"
#: ``iv_daily.source`` of a day worked out from closing prices; a measured day has none.
CLOSE = "close"
NOT_RUNNING = "not_running"
NO_PRICE = "no_price"
NO_LISTING = "no_listing"


@dataclass(frozen=True, slots=True)
class Instants:
    iv_at: int
    oi_at: int
    claim_from: int
    claim_until: int
    #: The cash close (India VIX's last value is read by then) and the F&O open (epoch ms).
    cash_end: int
    fo_start: int


def instants(sessions: Mapping[str, Any]) -> Instants | None:
    """The day's instants from its sessions (``clock.Market.sessions``); None on a day without
    an index or an F&O session (a holiday)."""
    cash, fo = sessions.get("NSE_INDEX"), sessions.get("NSE_FO")
    if cash is None or fo is None:
        return None
    iv_at, oi_at = cash.end - IV_BEFORE_CASH_MS, fo.end + OI_AFTER_FO_MS
    return Instants(
        iv_at, oi_at, iv_at - CLAIM_BEFORE_IV_MS, oi_at + CLAIM_AFTER_OI_MS, cash.end, fo.start
    )


def monthly(
    expiries: Iterable[date], today: date, sessions_to: Callable[[date], int]
) -> date | None:
    """The nearest expiry that is the last of its month and at least ``MONTHLY_MIN_SESSIONS``
    sessions away (``sessions_to``: trading days after today up to it)."""
    ordered = sorted({e for e in expiries if e >= today})
    for i, expiry in enumerate(ordered):
        later = ordered[i + 1] if i + 1 < len(ordered) else None
        last_of_month = later is None or (later.year, later.month) != (expiry.year, expiry.month)
        if last_of_month and sessions_to(expiry) >= MONTHLY_MIN_SESSIONS:
            return expiry
    return None


def monthly_legs(
    option_rows: Iterable[Any],
    underlying: str,
    ltp: int,
    today: date,
    sessions_to: Callable[[date], int],
) -> list[Any]:
    """The monthly expiry's ATM strike and one each side (calls and puts) around ``ltp`` (paise):
    the legs the record measures the rank's ATM IV on at 15:25, and so the legs a live IV rank or
    percentile line follows during the session (like with like)."""
    chain = [
        r for r in option_rows
        if r.underlying == underlying and r.expiry and r.expiry >= today and r.strike
    ]  # fmt: skip
    expiry = monthly((r.expiry for r in chain), today, sessions_to) if chain else None
    if expiry is None:
        return []
    rows = [r for r in chain if r.expiry == expiry]
    levels = sorted({r.strike for r in rows})
    at = min(range(len(levels)), key=lambda i: (abs(levels[i] - ltp), i))
    keep = set(levels[max(0, at - 1) : at + 2])
    return sorted((r for r in rows if r.strike in keep), key=lambda r: (r.strike, r.kind))


def monthly_levels(option_rows: Iterable[Any], underlying: str, today: date, sessions_to) -> list:
    """Every strike (paise, ascending) of the underlying's monthly expiry."""
    chain = [
        r for r in option_rows
        if r.underlying == underlying and r.expiry and r.expiry >= today and r.strike
    ]  # fmt: skip
    expiry = monthly((r.expiry for r in chain), today, sessions_to) if chain else None
    return sorted({r.strike for r in chain if r.expiry == expiry}) if expiry else []


def record_set(
    option_rows: Iterable[Any],
    future_rows: Iterable[Any],
    underlying: str,
    ltp: int,
    today: date,
    sessions_to: Callable[[date], int],
) -> list[Any]:
    """The listings recorded for one underlying: the nearest expiry's ``NEAR_STRIKES`` strikes
    around ``ltp`` (paise), the monthly expiry's ATM strike and one each side, and the futures of
    the nearest two expiries."""
    chain = [
        r for r in option_rows
        if r.underlying == underlying and r.expiry and r.expiry >= today and r.strike
    ]  # fmt: skip
    picked: dict[str, Any] = {}
    if chain:
        near = min(r.expiry for r in chain)
        for expiry, side in (
            (near, NEAR_STRIKES // 2),
            (monthly((r.expiry for r in chain), today, sessions_to), 1),
        ):
            if expiry is None:
                continue
            rows = [r for r in chain if r.expiry == expiry]
            levels = sorted({r.strike for r in rows})
            at = min(range(len(levels)), key=lambda i: (abs(levels[i] - ltp), i))
            keep = set(levels[max(0, at - side) : at + side + 1])
            picked |= {r.key: r for r in rows if r.strike in keep}
    futures = sorted(
        (r for r in future_rows if r.underlying == underlying and r.expiry and r.expiry >= today),
        key=lambda r: r.expiry,
    )[:2]
    picked |= {r.key: r for r in futures}
    return sorted(picked.values(), key=lambda r: (r.expiry, r.strike or 0, r.kind))


def futures_set(future_rows: Iterable[Any], today: date) -> list[Any]:
    """The nearest future of each underlying (per exchange) that does not expire ``today`` (N6.1):
    on an expiry day the next month, which is tomorrow's nearest, so tomorrow's build-up board
    has its yesterday; the contract that ends today is never recorded (``measure_oi``)."""
    best: dict[tuple[str, str], Any] = {}
    for r in future_rows:
        under = r.underlying
        if under is None or r.expiry is None or r.expiry <= today:
            continue
        have = best.get((r.exchange, under))
        if have is None or r.expiry < have.expiry:
            best[(r.exchange, under)] = r
    return sorted(best.values(), key=lambda r: (r.exchange, r.underlying))


def _fresh(frame: Mapping[str, Any] | None, at: int, within: int = FRESH_MS) -> bool:
    heard = (frame or {}).get("ts_recv")
    return bool(heard) and 0 <= at - int(heard) <= within


def _chain(name: str, rows: Sequence[Any], frames, spot: int | None, at: int) -> options.Chain:
    strikes: dict[int, dict[str, Any]] = {}
    for r in rows:
        frame = frames.get(r.key)
        if r.kind not in ("CE", "PE") or not _fresh(frame, at):
            continue
        side = "ce" if r.kind == "CE" else "pe"
        row = strikes.setdefault(r.strike, {})
        oi, iv, ltp = frame.get("oi"), frame.get("iv"), paise(frame.get("ltp"))
        row[f"{side}_oi"] = int(oi) if oi else None
        row[f"{side}_iv"] = float(iv) if iv and iv > 0 else None
        row[f"{side}_ltp"] = ltp if ltp and ltp > 0 else None
    return options.Chain(
        name, spot, tuple(options.Strike(k, **v) for k, v in sorted(strikes.items()))
    )


def _near(chain: options.Chain, spot: int | None, count: int = NEAR_STRIKES) -> options.Chain:
    """The ``count`` strikes nearest the money (the chain's strikes are those with a fresh frame)."""
    if spot is None:
        return options.Chain(chain.underlying, spot, ())
    nearest = sorted(chain.strikes, key=lambda s: (abs(s.strike - spot), s.strike))[:count]
    return options.Chain(chain.underlying, spot, tuple(sorted(nearest, key=lambda s: s.strike)))


def _text(value) -> str | None:
    return None if value is None else repr(float(value))


def measure_iv(
    underlying: str,
    listings: Sequence[Any],
    frames: Mapping[str, Mapping[str, Any]],
    spot: int | None,
    at: int,
    today: date,
    sessions_to: Callable[[date], int],
) -> dict[str, Any]:
    """One ``iv_daily`` row (without its session): each figure, or NULL and its reason."""
    missed: dict[str, str] = {}
    out: dict[str, Any] = {"underlying": underlying, "measured_at": at}
    calls_puts = [r for r in listings if r.kind in ("CE", "PE") and r.expiry and r.expiry >= today]
    if not calls_puts:
        missed["all"] = NO_LISTING
        return {**out, "atm_iv": None, "near_iv": None, "straddle": None, "pcr": None,
                "max_pain": None, "expiry": None, "near_expiry": None, "missed": json.dumps(missed)}  # fmt: skip
    near = min(r.expiry for r in calls_puts)
    month = monthly((r.expiry for r in calls_puts), today, sessions_to)
    near_chain = _chain(underlying, [r for r in calls_puts if r.expiry == near], frames, spot, at)
    figures: dict[str, Any] = {}
    figures["near_iv"] = (
        options.atm_iv(near_chain) if spot is not None else Why("no_data", ("spot",))
    )
    figures["straddle"] = options.straddle(near_chain) if spot is not None else figures["near_iv"]
    close = _near(near_chain, spot)
    figures["pcr"] = options.pcr(close)
    figures["max_pain"] = options.max_pain(close)
    if month is None:
        figures["atm_iv"] = Why("no_data", ("monthly",))
    else:
        month_rows = [r for r in calls_puts if r.expiry == month]
        month_chain = _chain(underlying, month_rows, frames, spot, at)
        figures["atm_iv"] = options.atm_iv(month_chain) if spot is not None else figures["near_iv"]
    for name, value in figures.items():
        if isinstance(value, Why):
            missed[name] = NO_PRICE
            value = None
        if name in ("near_iv", "atm_iv", "pcr"):
            out[name] = _text(value)
        else:
            out[name] = None if value is None else int(value)
    out["expiry"] = _day(month)
    out["near_expiry"] = _day(near)
    out["missed"] = json.dumps(missed, sort_keys=True) if missed else None
    return out


def vix_close(frame: Mapping[str, Any] | None, inst: Instants) -> str | None:
    """India VIX's last value by the cash close, when one came in the last ``FRESH_MS`` of the
    session; None otherwise (never a value from before a feed pause)."""
    if not frame or not frame.get("ltp"):
        return None
    heard = int(frame.get("ts_recv") or 0)
    if not inst.cash_end - FRESH_MS <= heard:
        return None
    return repr(float(frame["ltp"]))


def measure_oi(
    listings: Iterable[Any],
    frames: Mapping[str, Mapping[str, Any]],
    inst: Instants,
    today: date,
) -> list[dict[str, Any]]:
    """``oi_daily`` rows (without their session): every followed futures or option contract not
    expiring today with a frame of today's session that carries open interest."""
    rows = []
    for r in listings:
        if r.kind not in ("FUT", "CE", "PE") or r.expiry is None or r.expiry <= today:
            continue
        frame = frames.get(r.key) or {}
        heard, oi = int(frame.get("ts_recv") or 0), frame.get("oi")
        if not oi or not inst.fo_start <= heard <= inst.oi_at:
            continue
        volume = frame.get("vtt")
        rows.append({
            "key": r.key, "oi": int(oi), "close": paise(frame.get("ltp")),
            "volume": int(volume) if volume else None, "at": heard,
        })  # fmt: skip
    return rows


def near_rows(rows: Iterable[Mapping[str, Any]], names: Mapping[str, str]) -> list[dict[str, Any]]:
    """The measured rows of the underlyings' nearest futures again, each under its underlying
    (``names``: a contract's key to it, the ``futures_set`` of the day). An underlying whose
    nearest future has no row that day has none here either, never another month's."""
    return [{**r, "key": NEAR + names[r["key"]]} for r in rows if r["key"] in names]


def near_since(futures: Iterable[Any]) -> dict[str, int]:
    """For each of today's nearest futures (``futures_set``), the first session (YYYYMMDD) its
    stored rows count as its underlying's nearest from: the first day of the month it expires in.
    It became the nearest on the last expiry day, which is in the month before (futures are
    monthly), and that day is not known once its contract has left the master; so the sessions
    from that expiry day to the month's end, five at most, are left unfilled rather than guessed.
    A row from before the last expiry would be next month's open interest."""
    return {
        r.key: r.expiry.year * 10000 + r.expiry.month * 100 + 1
        for r in futures
        if r.expiry is not None
    }


def hundredths(iv: Any) -> int | None:
    """An IV of ``iv_daily`` or of a frame in hundredths of a per cent (1342 for 13.42%), or None. The
    feed's unit is its own (M11.3 has not seen it live) and a worked-out day is a fraction: an index's
    IV is never under 3% nor over 300%, so a figure up to 3 is a fraction and anything above it is
    already per cent, as the Options page reads it (``options/ivYear.ts``)."""
    try:
        value = float(iv)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return round((value * 100 if value <= 3 else value) * 100) or None


def measured(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The rows of ``iv_daily`` the record measured itself, in their order."""
    return [row for row in rows if row.get("source") is None]


def _day(value: date | None) -> int | None:
    return None if value is None else value.year * 10000 + value.month * 100 + value.day


class Book:
    """Which instants of the day are recorded or missed (the service's own memory of it)."""

    def __init__(self) -> None:
        self.session = 0
        self.done: dict[str, str] = {}  # "iv" / "oi" -> "recorded" | NOT_RUNNING

    def start(self, session: int, recorded: Iterable[str] = ()) -> None:
        self.session, self.done = session, dict.fromkeys(recorded, "recorded")

    def due(self, what: str, instant: int, now: int) -> str | None:
        """ "now" to measure at this tick, NOT_RUNNING when the instant passed unseen, None."""
        if what in self.done or now < instant:
            return None
        if now - instant > LATE_MS:
            self.done[what] = NOT_RUNNING
            return NOT_RUNNING
        self.done[what] = "recorded"
        return "now"

    def missed(self) -> dict[str, str]:
        return {what: why for what, why in self.done.items() if why != "recorded"}


__all__ = [
    "Book",
    "Instants",
    "NEAR_STRIKES",
    "UNDERLYINGS",
    "futures_set",
    "hundredths",
    "instants",
    "measure_iv",
    "measure_oi",
    "measured",
    "monthly",
    "record_set",
    "vix_close",
]
