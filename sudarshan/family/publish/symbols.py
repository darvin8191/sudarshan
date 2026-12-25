"""The shares and indices a member may put on their own small list (M8.15): the publisher's side.

``q`` searches today's contract list as the owner's own search does (``watchlists/search.py``: the
symbol first, then the company's name), cut to shares and indices: a future or an option is never
answered, whatever is typed. ``pairs`` resolves exact symbols, which is how the family service
checks a symbol before it keeps it. Either way a row is the contract's ``InternalRow`` and nothing
else: public market data, no figure and nothing the owner holds, follows or keeps.

Answered only for a member whose own list the owner switched on. ``loaded`` is false while OpenAlgo
has no contract list (the morning before the day's login): nothing could be looked up, which is
not the same as nothing found.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from ..contract import LIMITS
from . import Grant, Unreadable

KIND, REF = "own_list", "own"
EXCHANGES = ("NSE", "BSE", "NSE_INDEX", "BSE_INDEX")
GROUPS = ("indices", "stocks")
MAX_PAIRS = LIMITS["own_symbols"]


def row(found: Any) -> dict[str, Any]:
    """A row of the contract list as the contract's ``InternalRow``."""
    return {"symbol": found.symbol, "exchange": found.exchange,
            "instrument_key": getattr(found, "token", None) or None,
            "name": getattr(found, "name", None) or None,
            "tick_size": getattr(found, "tick_size", None),
            "lot_size": getattr(found, "lotsize", None)}  # fmt: skip


def _index() -> Any:
    from sudarshan.watchlists import master  # not at import: the bridge loads no master

    return master.shared().index()


def _searched(index: Any, text: str) -> list[Any]:
    from sudarshan.watchlists import search

    now, out = int(time.time() * 1000), []
    for group in GROUPS:
        # No dated contract is answered, so which expiries are an index's is never asked.
        found = search.search(index, text, now_ms=now, segment=group,
                              limit=LIMITS["search_hits"], indices=frozenset())  # fmt: skip
        out += [r for _, r in found.hits if r.exchange in EXCHANGES]
    place: dict[str, int] = {}
    for r in out:
        place.setdefault(r.symbol, len(place))
    out.sort(key=lambda r: (place[r.symbol], r.exchange.startswith("BSE")))  # NSE's row first
    return out[: LIMITS["search_hits"]]


def _named(index: Any, symbol: Any, exchange: Any) -> Any | None:
    from sudarshan.watchlists import search

    if not isinstance(symbol, str) or exchange not in EXCHANGES:
        return None
    return next((r for r in index.cash.get(search.key_of(symbol), ())
                 if r.symbol == symbol and r.exchange == exchange), None)  # fmt: skip


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    grant.need(KIND, REF)
    text, pairs = fields.get("q"), fields.get("pairs")
    if (text is None) == (pairs is None):
        raise Unreadable("one of q and pairs")
    index = _index()
    if index is None:
        return {"loaded": False, "hits": []}
    if pairs is not None:
        if not 0 < len(pairs) <= MAX_PAIRS:
            raise Unreadable("pairs")
        found = [_named(index, p.get("symbol"), p.get("exchange")) for p in pairs]
    else:
        text = " ".join(text.split())
        if not LIMITS["search_min"] <= len(text) <= LIMITS["search_max"]:
            raise Unreadable("q")
        found = _searched(index, text)
    return {"loaded": True, "hits": [row(r) for r in found if r is not None]}
