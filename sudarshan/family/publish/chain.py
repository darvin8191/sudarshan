"""The contracts of an index's option chain (M11.12): the publisher's side.

From today's contract list only: the index's own row (what the phone follows for the spot), the
expiries still trading, and for the one asked about each listed strike with its call and its put,
by name and instrument key. No price, no open interest and no broker call: the figures come to the
family service over the price feed, on the read-only Analytics Token, and the owner's own chain
page (which reads Upstox on his daily token) is not touched by any of this.

Answered only for an index whose chain the owner switched on for that member. ``loaded`` is false
while OpenAlgo has no contract list; an index with nothing trading has no expiry and no strikes.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

from . import Grant, Unreadable
from .symbols import row

KIND = "chain"
#: The derivatives exchange of each index the owner can share.
EXCHANGE_OF = {"NIFTY": "NFO", "BANKNIFTY": "NFO", "FINNIFTY": "NFO", "MIDCPNIFTY": "NFO",
               "SENSEX": "BFO"}  # fmt: skip
#: The expiries offered: the next weeks, and the months after them.
EXPIRIES = 6
ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
NOTHING: dict[str, Any] = {"loaded": True, "exchange": None, "spot": None, "lot_size": None,
                           "expiries": [], "expiry": None, "strikes": []}  # fmt: skip


def _stops(expiries: list[str], exchange: str) -> dict[str, int]:
    """When each expiry's contracts stop trading (epoch ms): the watchlists' one rule. Each of
    these underlyings is an index, whose contracts stop earlier than a stock's."""
    from sudarshan.watchlists import dynamic, sessions

    closes = sessions.closes(expiries, exchange)
    return {e: dynamic.close_ms(e, closes, index=True, exchange=exchange) for e in expiries}


def _leg(found: Any) -> dict[str, Any] | None:
    token = getattr(found, "token", None)
    return {"symbol": found.symbol, "instrument_key": token} if token else None


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    from sudarshan.options import mapping
    from sudarshan.watchlists import master, search

    index, wanted = fields["index"], fields.get("expiry")
    grant.need(KIND, index)
    if wanted is not None and not ISO.fullmatch(wanted):
        raise Unreadable("expiry")
    exchange = EXCHANGE_OF[index]
    ix = master.shared().index()
    if ix is None:
        return {**NOTHING, "loaded": False}
    listed = mapping.listing_of(ix, exchange, index)
    if listed is None:
        return dict(NOTHING)
    stops, now = _stops(listed["expiries"], exchange), int(time.time() * 1000)
    live = [e for e in listed["expiries"] if stops[e] > now]
    home = next((r for r in ix.cash.get(search.key_of(listed["symbol"]), ())
                 if r.exchange == listed["underlying_exchange"]), None)  # fmt: skip
    if not live or home is None:
        return dict(NOTHING)
    # Any expiry still trading may be asked for; one that is over, or never was, has no strikes.
    expiry = live[0] if wanted is None else wanted if wanted in live else None
    target = mapping.target_of(ix, exchange, index, expiry) if expiry else None
    ladder = target.ladder if target is not None else {}
    lots = {getattr(r, "lotsize", None) for r in ladder.values()} - {None}
    strikes = [{"strike": strike, "call": _leg(ladder[strike, "CE"]) if (strike, "CE") in ladder else None,
                "put": _leg(ladder[strike, "PE"]) if (strike, "PE") in ladder else None}
               for strike in sorted({strike for strike, _ in ladder})]  # fmt: skip
    return {"loaded": True, "exchange": exchange, "spot": row(home),
            "lot_size": min(lots) if lots else None,
            "expiries": [{"date": e, "stops_at": stops[e]} for e in live[:EXPIRIES]],
            "expiry": expiry, "strikes": strikes}  # fmt: skip
