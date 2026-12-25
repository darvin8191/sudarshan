"""The day's option chain, whole, kept once after the close (M9.11, D6).

    GET /v2/option/chain?instrument_key=<index>&expiry_date=<day>   (through the governor)
      -> {"status": "success", "data": [{"expiry", "strike_price", "underlying_spot_price",
          "call_options": {"market_data": {"ltp", "volume", "oi", ...}, "option_greeks": {"iv", ...}},
          "put_options": {...}}, ...]}

Which: NIFTY and BANKNIFTY (record.UNDERLYINGS), each index's next two expiries after today and the
last one of the nearest month. When: in the evening's slot, before the daily candles, so on that
day only: by the next morning Upstox's figures may be the new day's. The governor takes history
requests from 16:05 (20 minutes after the F&O close, 15:45), so the reading is at 16:10.

What is kept, one ``chain_day`` row an index, session and expiry: the spot, the whole chain's open
interest on each side, PCR and max pain worked out from it (options.py), and every strike packed
(``unpack``): last price, open interest, volume and implied volatility of the call and the put, as
Upstox gives them (its implied volatility is in percent). At most MAX_STRIKES a chain and
KEEP_SESSIONS sessions; a chain is about 3 KB, so a year is under 5 MB.

An answer that is no whole chain of that expiry, or has no open interest at all, is refused and
asked again the same evening; a day missed stays missed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import zlib
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import delete, func, insert, select

from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.screener import options, universe
from sudarshan.screener.record import UNDERLYINGS
from sudarshan.screener.store import OWNER
from sudarshan.screener.types import Why

from .days import Unusable
from .governor import BROKEN, NoAnswer
from .settle import MIN_MS, RETRY_MIN

log = logging.getLogger("sudarshan.screener.history")

NEXT_EXPIRIES = 2
MAX_STRIKES = 400
KEEP_SESSIONS = 250
#: The members of a packed strike, in order: the call's figures, then the put's.
PACKED = (
    "strike",
    "ce_ltp",
    "ce_oi",
    "ce_volume",
    "ce_iv",
    "pe_ltp",
    "pe_oi",
    "pe_volume",
    "pe_iv",
)


class Ask(NamedTuple):
    """One chain to keep."""

    underlying: str
    key: str
    expiry: date


def expiries_of(listings: Iterable[Any], underlying: str, today: date) -> list[date]:
    """The next two expiries after ``today`` and the last of the nearest one's month."""
    days = sorted({r.expiry for r in listings
                   if r.underlying == underlying and r.expiry and r.expiry > today})  # fmt: skip
    if not days:
        return []
    month = [day for day in days if (day.year, day.month) == (days[0].year, days[0].month)]
    return sorted({*days[:NEXT_EXPIRIES], month[-1]})


def wanted(master: Any, today: date) -> list[Ask]:
    """Every chain to keep today, from the master contract."""
    keys = {row.symbol: row.key for row in master.rows("NSE_INDEX")}
    listed = master.rows("NFO", ["CE", "PE"])
    return [
        Ask(name, keys[name], expiry)
        for name in UNDERLYINGS
        if name in keys
        for expiry in expiries_of(listed, name, today)
    ]


# ---- the answer, pure ---------------------------------------------------------------------------
def _count(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float) or raw < 0 or raw != raw:
        raise Unusable("an open interest or a volume cannot be read")
    return round(raw)


def _side(raw: Any) -> list[Any]:
    """[last price in paise, open interest, volume, implied volatility] of one option; a price or
    a volatility of 0 is "none", as Upstox writes a contract that did not trade."""
    if raw is None:
        return [None, None, None, None]
    market = raw.get("market_data") if isinstance(raw, dict) else None
    if not isinstance(market, dict):
        raise Unusable("an option has no figures")
    greeks = raw.get("option_greeks")
    iv = greeks.get("iv") if isinstance(greeks, dict) else None
    good = isinstance(iv, int | float) and not isinstance(iv, bool) and 0 < iv < 10_000
    return [paise(market.get("ltp")) or None, _count(market.get("oi")),
            _count(market.get("volume")), float(iv) if good else None]  # fmt: skip


def read(payload: Any, expiry: date) -> tuple[int | None, list[list[Any]]]:
    """(the index's level in paise, the strikes as PACKED names them, lowest first) of an answer;
    ``Unusable`` when it is not the whole chain of ``expiry``."""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list) or payload.get("status") != "success" or not data:
        raise Unusable("the answer holds no chain")
    if len(data) > MAX_STRIKES:
        raise Unusable("the chain has more strikes than any index")
    spot, rows = None, {}
    for row in data:
        if not isinstance(row, dict) or row.get("expiry") != expiry.isoformat():
            raise Unusable("a strike is of another expiry")
        strike = paise(row.get("strike_price"))
        if not strike or strike in rows:
            raise Unusable("a strike cannot be read, or comes twice")
        rows[strike] = [strike, *_side(row.get("call_options")), *_side(row.get("put_options"))]
        spot = spot or paise(row.get("underlying_spot_price")) or None
    strikes = [rows[strike] for strike in sorted(rows)]
    if not any(row[2] or row[6] for row in strikes):
        raise Unusable("the chain has no open interest")
    return spot, strikes


def row_of(ask: Ask, session: int, payload: Any, now: int) -> dict[str, Any]:
    """The ``chain_day`` row of an answer."""
    spot, strikes = read(payload, ask.expiry)
    chain = options.Chain(
        ask.underlying, spot,
        tuple(options.Strike(r[0], ce_oi=r[2], pe_oi=r[6]) for r in strikes),
    )  # fmt: skip
    pcr, pain = options.pcr(chain), options.max_pain(chain)
    packed = zlib.compress(json.dumps(strikes, separators=(",", ":")).encode(), 9)
    return {
        "underlying": ask.underlying, "session": session, "expiry": day_key(ask.expiry),
        "spot": spot, "strikes": len(strikes),
        "ce_oi": sum(r[2] or 0 for r in strikes), "pe_oi": sum(r[6] or 0 for r in strikes),
        "pcr": None if isinstance(pcr, Why) else f"{float(pcr):.4f}",
        "max_pain": None if isinstance(pain, Why) else int(pain),
        "packed": packed, "read_at": now,
    }  # fmt: skip


def unpack(packed: bytes) -> list[dict[str, Any]]:
    """The strikes of a kept chain, lowest first, by the names in PACKED."""
    return [dict(zip(PACKED, row, strict=True)) for row in json.loads(zlib.decompress(packed))]


# ---- the table ------------------------------------------------------------------------------------
def kept(tx: Any, session: int) -> set[tuple[str, int]]:
    """(underlying, expiry) of the chains kept for ``session``."""
    t = tx._t("chain_day")
    found = tx.conn.execute(select(t.c.underlying, t.c.expiry).where(t.c.session == session))
    return {(row[0], row[1]) for row in found}


def put(tx: Any, row: dict[str, Any]) -> None:
    """Keep one chain, and at most KEEP_SESSIONS sessions of them."""
    t = tx._t("chain_day")
    tx.conn.execute(insert(t).prefix_with("OR REPLACE").values(**row))
    oldest = tx.conn.execute(
        select(t.c.session).distinct().order_by(t.c.session.desc()).offset(KEEP_SESSIONS - 1).limit(1)
    ).scalar()  # fmt: skip
    if oldest is not None:
        tx.conn.execute(delete(t).where(t.c.session < oldest))


def of_session(tx: Any, underlying: str, session: int) -> list[dict[str, Any]]:
    """The chains of one index and session, nearest expiry first; ``unpack`` opens ``packed``."""
    t = tx._t("chain_day")
    query = (select(t).where(t.c.underlying == underlying, t.c.session == session)
             .order_by(t.c.expiry))  # fmt: skip
    return [dict(row) for row in tx.conn.execute(query).mappings()]


def facts(tx: Any) -> dict[str, Any]:
    """How much is kept (/health)."""
    t = tx._t("chain_day")
    count, last = tx.conn.execute(
        select(func.count(t.c.session.distinct()), func.max(t.c.session))
    ).one()
    return {"sessions": int(count), "last": last}


# ---- the evening's part of the reader ---------------------------------------------------------------
class Chains:
    """The chains still to keep this evening, one request at a step (reader.Reader asks it first)."""

    def __init__(self, store: Any, governor: Any, master: Any, clock: Callable[[], int]):
        self.store, self.governor, self.master, self.clock = store, governor, master, clock
        self.session = 0
        self.asks: list[Ask] = []
        self._tries: dict[Ask, tuple[int, int]] = {}  # (failures in a row, not before)
        #: No chain is asked for before this: the way there refused the last call (``rest``).
        self._quiet_until = 0
        self.facts: dict[str, Any] = {}

    async def begin(self, session: int) -> None:
        """This evening's list: what the master lists, less what is kept already."""
        if session == self.session or self.master is None:
            return
        try:
            asks = await asyncio.to_thread(wanted, self.master, key_day(session))
        except universe.MasterUnavailable:
            return
        done = await self.store.aread(OWNER, lambda tx: kept(tx, session))
        self.asks = [ask for ask in asks if (ask.underlying, day_key(ask.expiry)) not in done]
        self.session, self._tries, self._quiet_until = session, {}, 0
        self.facts = await self.store.aread(OWNER, facts)

    async def step(self, now: int) -> bool:
        """Ask for the next chain; whether one was asked for. ``NoAnswer`` about the way there
        (governor.WHOLE) is the reader's: it rests the chains (``rest``) and goes on to the
        candles."""
        ask = next((a for a in self.asks if self._tries.get(a, (0, 0))[1] <= now), None)
        if ask is None or now < self._quiet_until:
            return False
        try:
            payload = await self.governor.chain(ask.key, ask.expiry)
            row = await asyncio.to_thread(row_of, ask, self.session, payload, self.clock())
        except NoAnswer as exc:
            if exc.whole:
                raise
            self._failed(ask, exc)
            return True
        except Unusable as exc:
            self._failed(ask, NoAnswer(BROKEN, str(exc)))
            return True

        def keep(tx: Any) -> dict[str, Any]:
            put(tx, row)
            return facts(tx)

        self.facts = await self.store.awrite(OWNER, keep)
        self.asks.remove(ask)
        if not self.asks:
            log.info("kept the day's option chains of %s", ", ".join(UNDERLYINGS))
        return True

    def rest(self, until: int) -> None:
        """No chain before ``until`` (epoch ms); the candles do not wait for it."""
        self._quiet_until = until

    def _failed(self, ask: Ask, exc: NoAnswer) -> None:
        tries = self._tries.get(ask, (0, 0))[0] + 1
        wait = RETRY_MIN[min(tries, len(RETRY_MIN)) - 1] * MIN_MS
        self._tries[ask] = (tries, self.clock() + wait)
        log.warning("the %s option chain of %s was not kept: %s; asked again in %d minutes",
                    ask.underlying, ask.expiry, exc, wait // MIN_MS)  # fmt: skip

    def status(self) -> dict[str, Any]:
        return {**self.facts, "to_keep": len(self.asks), "failed": len(self._tries)}


__all__ = [
    "KEEP_SESSIONS", "MAX_STRIKES", "PACKED", "Ask", "Chains", "expiries_of", "of_session", "put",
    "read", "row_of", "unpack", "wanted",
]  # fmt: skip
