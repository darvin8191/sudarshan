"""The day's closing record, read (M9.25): ``day_record`` (one row a recorded session of NIFTY or
BANKNIFTY, with the last session's IV rank and percentile against the earlier ones; a day worked out
later from closing prices is marked so, and is in neither) and
``oi_record`` (the futures' closing open interest of the session before today, the build-up
board's yesterday, N6.1); and, for the market alerts alone, ``iv_year`` (D9).

They read screener.db off the service's loop (``store.aread``), and ``oi_record`` also today's
master contract off it (OpenAlgo's symbol table, read-only, as the universes are): no OpenAlgo,
feed or other call. Both are answered while only the record runs (``SUDARSHAN_SCREENER_RECORD``,
the screener off) as well as while the screener is on.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from sudarshan.alerts.market.sessions import day_key, key_day, previous_trading_day
from sudarshan.autologin.schedule import IST

from . import catalog as cat
from . import options, record, universe
from .ops import ApiError, op
from .store import OWNER, StoreError
from .types import Why

#: The most sessions one answer holds: the last one, and the year before it a rank reads.
DAYS = 253
#: Where the build-up board's futures come from (``sudarshan/options/futures.py``).
FUTURES_ON = ("NFO", "BFO")
WORDS = {
    "underlying": "Pick NIFTY or BANKNIFTY.",
    "unavailable": "The day's record could not be read just now. Try again in a minute.",
    "empty": "Nothing is recorded yet. The record is taken at each close from the next one.",
    "pcr": f"PCR and max pain of the {record.NEAR_STRIKES} strikes nearest the money",
    "master": (
        "Today's master contract is not available yet, so the record's open interest cannot be "
        "matched to today's futures. Try again in a minute."
    ),
}


def _number(text) -> float | None:
    return None if text is None else float(text)


def _rupees(paise) -> float | None:
    return None if paise is None else paise / 100


def answer(underlying: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The answer for ``rows`` (oldest first): pure, so its vectors need no store."""
    shown = [
        {
            "session": r["session"],
            "atm_iv": _number(r.get("atm_iv")),
            "near_iv": _number(r.get("near_iv")),
            "straddle": _rupees(r.get("straddle")),
            "pcr": _number(r.get("pcr")),
            "max_pain": _rupees(r.get("max_pain")),
            "vix": _number(r.get("vix")),
            "expiry": r.get("expiry"),
            "missed": json.loads(r["missed"]) if r.get("missed") else {},
            #: D9: the ATM IV is worked out from closing prices, not measured at 15:25.
            "worked_out": r.get("source") == record.CLOSE,
        }
        for r in rows
    ]
    # the rank and the words here are of the measured days alone, as a screen's are
    ivs = [r["atm_iv"] for r in shown if r["atm_iv"] is not None and not r["worked_out"]]
    rank = percentile = None
    if ivs:
        found = options.iv_rank(ivs[:-1], ivs[-1])
        rank = None if isinstance(found, Why) else round(found, 1)
        share = options.iv_percentile(ivs[:-1], ivs[-1])
        percentile = None if isinstance(share, Why) else round(float(share), 1)
    if not shown:
        words = WORDS["empty"]
    elif rank is None:
        words = (
            f"IV rank and percentile wait for the IV history: {len(ivs)} of "
            f"{options.MIN_RANK_DAYS} sessions recorded."
        )
    else:
        words = "IV rank and percentile of the last recorded session against the ones before it."
    return {
        "underlying": underlying,
        "rows": shown,
        "iv_rank": rank,
        "iv_percentile": percentile,
        "words": words,
        "pcr_words": WORDS["pcr"],
    }


@op("day_record")
async def day_record(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    underlying = args.get("underlying")
    if underlying not in cat.UNDERLYINGS:
        raise ApiError.of("bad_request", WORDS["underlying"], "underlying")
    if ctx.store is None:
        raise ApiError.of("refused", WORDS["unavailable"])
    try:
        rows = await ctx.store.aread(OWNER, lambda tx: tx.daily("iv_daily", underlying, DAYS))
    except StoreError:
        raise ApiError.of("refused", WORDS["unavailable"]) from None
    return answer(underlying, list(reversed(rows)))


def year_answer(rows: Mapping[str, Sequence[Mapping[str, Any]]], today: int) -> dict[str, Any]:
    """``iv_year``'s days (pure): for each index the last year's sessions before ``today`` that hold an
    ATM IV, oldest first, each [session, the IV in hundredths of a per cent, 1 when it was worked out
    from closing prices]. ``rows``: newest first, as the store gives them."""
    days = {}
    for underlying, found in rows.items():
        held = [
            [row["session"], iv, int(row.get("source") == record.CLOSE)]
            for row in found
            if row["session"] < today and (iv := record.hundredths(row.get("atm_iv"))) is not None
        ]
        days[underlying] = held[: DAYS - 1][::-1]
    return {"days": days}


@op("iv_year")
async def iv_year(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    """The market alerts' one read (M10.2, D9), under their own key: the days NIFTY's and BANKNIFTY's own
    IV rank stands on, and whether the days before the record are still being read (``filling``).
    Public figures only: nothing of the owner's."""
    if ctx.store is None:
        raise ApiError.of("refused", WORDS["unavailable"])
    today = day_key(datetime.fromtimestamp(ctx.clock() / 1000, IST).date())

    def read(tx) -> dict[str, list[dict[str, Any]]]:
        return {u: tx.daily("iv_daily", u, 400) for u in cat.UNDERLYINGS}

    try:
        rows = await ctx.store.aread(OWNER, read)
    except StoreError:
        raise ApiError.of("refused", WORDS["unavailable"]) from None
    filler = (getattr(ctx, "parts", None) or {}).get("past_iv")
    return {**year_answer(rows, today), "filling": filler is not None and filler.filling}


def _day(session: int) -> str:
    """20261204 as "Fri 4 Dec"."""
    found: date = key_day(session)
    return f"{found:%a} {found.day} {found:%b}"


def oi_answer(
    session: int | None,
    expected: int | None,
    rows: Sequence[Mapping[str, Any]],
    listed: Mapping[str, universe.Listing],
) -> dict[str, Any]:
    """The build-up board's yesterday (N6.1), pure. ``session`` is the newest the record holds
    before today and ``expected`` the trading session before today: the rows are answered only
    when the two are the same (an older record would measure several days as one), each joined
    to today's futures (``listed``, by key) for its OpenAlgo symbol; a contract not listed today
    (it has expired since) is left out."""
    shown = []
    if session is not None and session == expected:
        for row in rows:
            listing = listed.get(row["key"])
            if listing is None:
                continue
            shown.append({"symbol": listing.symbol, "exchange": listing.exchange,
                          "oi": int(row["oi"]), "at": row.get("at")})  # fmt: skip
    shown.sort(key=lambda each: (each["exchange"], each["symbol"]))
    if session is None:
        words = WORDS["empty"]
    elif session != expected:
        whose = (
            f"{_day(expected)}'s record" if expected else "The record of the session before today"
        )
        words = f"{whose} is missing: no open interest was recorded at its close."
    else:
        words = f"Open interest at the close of {_day(session)}, the session before today."
    return {"session": session, "expected": expected, "rows": shown, "words": words}


async def _futures_listed(ctx) -> dict[str, universe.Listing]:
    """Today's futures by key, from the master the feed job reads (or the one the settings name),
    off the loop."""
    master = getattr(ctx.parts.get("source"), "master", None)
    if master is None and getattr(ctx.settings, "openalgo_db", None):
        master = universe.Master(ctx.settings.openalgo_db)
    if master is None:
        raise ApiError.of("refused", WORDS["master"])

    def read() -> dict[str, universe.Listing]:
        found = {row.key: row for exchange in FUTURES_ON for row in master.rows(exchange, ["FUT"])}
        # During the morning download the symbol table is emptied and filled again: no futures,
        # or only some, is "not available yet", never "none were recorded" (review L4).
        if not found or (master.download() or ("",))[0] == "downloading":
            raise universe.MasterUnavailable
        return found

    try:
        return await asyncio.to_thread(read)
    except universe.MasterUnavailable:
        raise ApiError.of("refused", WORDS["master"]) from None


@op("oi_record")
async def oi_record(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    """The futures' closing open interest of the session before today, as the build-up board
    measures from it (M11.11): read-only, one read when the board opens and after a reconnect."""
    if ctx.store is None:
        raise ApiError.of("refused", WORDS["unavailable"])
    today = datetime.fromtimestamp(ctx.clock() / 1000, IST).date()
    before = previous_trading_day(today, ctx.ensure_calendar().is_trading_day)
    expected = day_key(before) if before else None

    def read(tx) -> tuple[int | None, list[dict[str, Any]]]:
        session = tx.oi_session_before(day_key(today))
        same = session is not None and session == expected
        return session, tx.oi_rows(session) if same else []

    try:
        session, rows = await ctx.store.aread(OWNER, read)
    except StoreError:
        raise ApiError.of("refused", WORDS["unavailable"]) from None
    listed = await _futures_listed(ctx) if rows else {}
    answer = oi_answer(session, expected, rows, listed)
    if rows and not answer["rows"]:  # recorded, and none is in today's master: it is not whole
        raise ApiError.of("refused", WORDS["master"])
    return answer
