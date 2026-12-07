"""The futures the build-up board follows (M11.11, N6.3): the nearest future still trading of
every underlying the master lists on NFO, and of the index underlyings on BFO.

Read from the master and the calendar, as the expiries are (``snapshot.listing``): Upstox is never
asked, so it is not market data and needs no sign-in of the day. Index futures come first, then
the stocks by name. A contract whose last session has ended is left out, so on the evening of an
expiry day the next month is the nearest.

The board's ticks ride the phone's one pooled connection to OpenAlgo's proxy, so the list is held
to ``CAP`` contracts, the size the phone's watchlist already follows; what does not fit is counted
in ``left_out`` and said on the board, never dropped in silence. No thread, timer or cache here.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sudarshan.options import words

#: The most contracts the board follows at once (the watchlist's own cap on one phone).
CAP = 250
#: Every future on NFO; on BFO only an index's (SENSEX, BANKEX): its stock futures barely trade.
EXCHANGES = ("NFO", "BFO")


_IST = timezone(timedelta(hours=5, minutes=30))


def now_ms() -> int:
    return int(time.time() * 1000)


def _closes(dates: set[str], exchange: str) -> dict[str, int]:
    from sudarshan.watchlists import sessions

    return sessions.closes(dates, exchange)


def _indices() -> frozenset[str]:
    from sudarshan.watchlists import sessions

    return sessions.index_underlyings()


def nearest(ix, now: int, indices, closes_of=None) -> list[dict]:
    """One row an underlying and exchange: its nearest future that still trades at ``now``.

    A row is marked ``rolled`` when the underlying's earlier contract stopped today: from that
    close to the next the last session's record holds the contract that stopped and no figure
    for this one, and the board says so (v0.22.0 server review L5)."""
    from sudarshan.watchlists import dynamic

    closes_of = closes_of or _closes
    by_exchange: dict[str, list] = {exchange: [] for exchange in EXCHANGES}
    for name, dated in ix.futures.items():
        index = name in indices
        for iso, row in dated:
            if row.exchange == "NFO" or (row.exchange == "BFO" and index):
                by_exchange[row.exchange].append((name, index, iso, row))
    out = []
    today = datetime.fromtimestamp(now / 1000, _IST).date().isoformat()
    for exchange, found in by_exchange.items():
        closes = closes_of({iso for _, _, iso, _ in found}, exchange) if found else {}
        first: dict[str, tuple] = {}
        rolled: set[str] = set()
        for name, index, iso, row in found:
            if dynamic.close_ms(iso, closes, index=index, exchange=exchange) <= now:
                if iso == today:
                    rolled.add(name)
                continue
            if name not in first or iso < first[name][2]:
                first[name] = (name, index, iso, row)
        for name, index, iso, row in first.values():
            out.append({"symbol": row.symbol, "exchange": exchange, "underlying": name,
                        "expiry": iso, "index": index} | ({"rolled": True} if name in rolled
                                                          else {}))  # fmt: skip
    out.sort(key=lambda each: (not each["index"], each["underlying"], each["exchange"]))
    return out


def listing() -> dict:
    """``{"state", "words", "futures", "left_out", "now"}`` for the board."""
    from sudarshan.watchlists import master  # not at import: the bridge loads no master

    ix = master.shared().index()
    if ix is None:
        return {"state": "unavailable", "words": words.FUTURES_NOT_LOADED, "futures": [],
                "left_out": 0, "now": now_ms()}  # fmt: skip
    now = now_ms()
    rows = nearest(ix, now, _indices())
    if not rows:
        return {"state": "none", "words": words.NO_FUTURES, "futures": [], "left_out": 0,
                "now": now}  # fmt: skip
    return {"state": "ok", "words": None, "futures": rows[:CAP],
            "left_out": max(0, len(rows) - CAP), "now": now}  # fmt: skip
