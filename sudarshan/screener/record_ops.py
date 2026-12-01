"""The day's closing record, read (M9.25): ``day_record`` (one row a recorded session of NIFTY or
BANKNIFTY, with the last session's IV rank and percentile against the earlier ones).

It reads only screener.db, off the service's loop (``store.aread``): no OpenAlgo, feed or other
call. It is answered while only the record runs (``SUDARSHAN_SCREENER_RECORD``, the screener off)
as well as while the screener is on.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from . import catalog as cat
from . import options, record
from .ops import ApiError, op
from .store import OWNER, StoreError
from .types import Why

#: The most sessions one answer holds (a year, what a rank reads).
DAYS = 252
WORDS = {
    "underlying": "Pick NIFTY or BANKNIFTY.",
    "unavailable": "The day's record could not be read just now. Try again in a minute.",
    "empty": "Nothing is recorded yet. The record is taken at each close from the next one.",
    "pcr": f"PCR and max pain of the {record.NEAR_STRIKES} strikes nearest the money",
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
        }
        for r in rows
    ]
    ivs = [row["atm_iv"] for row in shown if row["atm_iv"] is not None]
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
