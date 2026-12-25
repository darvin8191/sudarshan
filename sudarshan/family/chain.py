"""The read-only option chain of an index the owner shares (M11.12): the strikes nearest the index,
each with its call and its put: last price, open interest and its change, and the put-call ratio
the phone works out from what is on the screen. Nothing on it can be bought or sold.

* **Which chains**: one switch an index (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX), for one
  member at a time. OpenAlgo's sealed part ``chain`` names the contracts of an expiry from today's
  contract list, on its own note of that switch; it sends no figure.
* **Figures** come from the price feed alone, on the read-only Analytics Token: the ``STRIKES`` rows
  nearest the index are followed on the family's own socket with their open interest
  (``FeedLink.mode_of``), inside the family's share of the feed. The owner's chain page reads Upstox
  on his daily token; nothing here ever does.
* **Change in open interest** is counted from yesterday's close where the feed's request governor
  is on (one read a day for each expiry), and otherwise from the first open interest this service
  saw today. The answer says which (``base``, ``since``) and the phone says it in words.
* **What a member may follow**: the legs of the chains they opened last (``OPEN_KEPT``), while their
  switch is on. Another member's chain is not theirs to follow.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import quote

from .chart import RETRY_MS, Charts, ist_day
from .contract import CHAIN_INDICES
from .errors import FamilyError, Invalid
from .feedlink import MODE, open_interest
from .internal_client import InternalClient, listed_row
from .listener import Response
from .portfolio_client import Refusal
from .switches import Switches
from .symbol_map import KEY_RE, Listing, listing_of, pair_of

log = logging.getLogger("sudarshan.family")

KIND = "chain"
#: The mode a leg is claimed in: the lightest that carries open interest.
LEG_MODE = "option_greeks"
#: The strikes on the screen: the nearest to the index and as many on each side as fit.
STRIKES = 15
#: The chains of a member whose legs they may follow (the one open, and the one just left).
OPEN_KEPT = 2
#: A contract list is asked for again after this long; one that was not there, sooner.
LISTED_KEEP_MS, MISSING_KEEP_MS = 600_000, 15_000
LISTS_KEPT = 48
CHAINS_A_MINUTE = 30
#: The governor's answer for yesterday's open interest, when it gave none: asked again after this.
BEFORE_RETRY_MS = 300_000
ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SIDES = ("call", "put")


@dataclass(frozen=True)
class Contracts:
    """One expiry of an index as OpenAlgo's part named it, each part of it checked here."""

    at: int
    loaded: bool = True
    exchange: str | None = None
    spot: Listing | None = None
    lot_size: int | None = None
    expiries: tuple[dict[str, Any], ...] = ()
    expiry: str | None = None
    #: (strike, the call's listing, the put's), ascending
    strikes: tuple[tuple[float, Listing | None, Listing | None], ...] = ()


@dataclass(frozen=True)
class Opened:
    """The part of a chain one member has on the screen."""

    keys: frozenset[str]
    legs: frozenset[str]


@dataclass
class Before:
    """Yesterday's closing open interest of one expiry's legs, as the governor gave it."""

    at: int
    day: date
    by_key: dict[str, int] = field(default_factory=dict)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value != value:
        return None
    return float(value)


def _leg_of(raw: Any, exchange: str, now: int) -> Listing | None:
    if not isinstance(raw, dict):
        return None
    pair, key = pair_of(raw.get("symbol"), exchange), raw.get("instrument_key")
    if pair is None or not isinstance(key, str) or not KEY_RE.fullmatch(key):
        return None
    return Listing(pair[0], pair[1], key, pair[0], refreshed_at=now)


def contracts_of(data: Mapping[str, Any], now: int) -> Contracts:
    """The part's answer as ``Contracts``: named fields only, and a row that is not whole is left
    out. An index with nothing trading, and a list not loaded, are answers with no strikes."""
    if data.get("loaded") is not True:
        return Contracts(now, loaded=False)
    exchange, row = data.get("exchange"), listed_row(data.get("spot"))
    spot = listing_of(row, now) if row is not None else None
    if exchange not in ("NFO", "BFO") or spot is None:
        return Contracts(now)
    expiries = tuple(
        {"date": e["date"], "stops_at": e["stops_at"]} for e in data.get("expiries") or ()
        if isinstance(e, dict) and isinstance(e.get("date"), str) and ISO.fullmatch(e["date"])
        and type(e.get("stops_at")) is int)  # fmt: skip
    strikes = []
    for raw in data.get("strikes") or ():
        strike = _number(raw.get("strike")) if isinstance(raw, dict) else None
        legs = [_leg_of(raw.get(side), exchange, now) for side in SIDES] if strike else []
        if strike and any(legs):
            strikes.append((strike, *legs))
    lot, expiry = data.get("lot_size"), data.get("expiry")
    return Contracts(now, True, exchange, spot, lot if type(lot) is int and lot > 0 else None,
                     expiries, expiry if isinstance(expiry, str) and ISO.fullmatch(expiry) else None,
                     tuple(sorted(strikes, key=lambda s: s[0])))  # fmt: skip


def nearest(strikes: tuple, price: float, count: int = STRIKES) -> tuple:
    """The ``count`` strikes around the one nearest ``price``, fewer at an end of the ladder."""
    if not strikes:
        return ()
    middle = min(range(len(strikes)), key=lambda i: (abs(strikes[i][0] - price), i))
    first = max(0, min(middle - count // 2, len(strikes) - count))
    return strikes[first : first + count]


class Chains:
    """The chains the members have open: their route and a ``viewer_ws.Source``. One event loop."""

    def __init__(self, *, client: InternalClient, symbols: Any, dialect: Any, feed: Any,
                 charts: Charts, switches: Switches, clock: Callable[[], int],
                 monotonic: Callable[[], float] = time.monotonic):  # fmt: skip
        self.client, self.symbols, self.dialect, self.feed = client, symbols, dialect, feed
        self.charts, self.switches, self.clock, self.mono = charts, switches, clock, monotonic
        self.legs: frozenset[str] = frozenset()
        self.counts = {"opened": 0, "lists": 0, "history": 0}
        self._listed: dict[tuple[int, str, str | None], Contracts] = {}
        self._open: dict[int, dict[tuple[str, str], Opened]] = {}
        self._seen: dict[str, tuple[int, int]] = {}  # leg -> its first open interest today, when
        self._day: date | None = None
        self._before: dict[tuple[str, str], Before] = {}
        self._asked: dict[int, deque[float]] = {}

    # ---- the feed link asks and tells ----
    def mode_of(self, key: str) -> str:
        return LEG_MODE if key in self.legs else MODE

    def tick(self, key: str, data: Mapping[str, Any]) -> None:
        if key in self.legs and type(data.get("oi")) is int:
            self._first(key, data["oi"])

    def _first(self, key: str, oi: int) -> None:
        now = self.clock()
        today = ist_day(now)
        if today != self._day:
            self._day = today
            self._seen.clear()
        self._seen.setdefault(key, (oi, now))

    # ---- the contracts ----
    async def _contracts(
        self, member: Mapping[str, Any], index: str, expiry: str | None
    ) -> Contracts:
        """What OpenAlgo's part names for this member (each member's own answer: another's is
        never theirs, so both halves are asked for every one)."""
        which, now = (int(member["id"]), index, expiry), self.clock()
        kept = self._listed.get(which)
        if kept is not None:
            keep = LISTED_KEEP_MS if kept.strikes else MISSING_KEEP_MS
            if 0 <= now - kept.at < keep and ist_day(kept.at) == ist_day(now):
                return kept
        fields = {"expiry": expiry} if expiry is not None else {}
        try:
            data = await self.client.part(KIND, member, index=index, **fields)
        except Refusal as exc:
            if exc.state == "not_shared":
                raise FamilyError("not_shared") from None
            raise FamilyError("busy", "chain_down") from None
        self.counts["lists"] += 1
        made = contracts_of(data, now)
        self._listed.pop(which, None)
        self._listed[which] = made
        while len(self._listed) > LISTS_KEPT:
            del self._listed[next(iter(self._listed))]
        return made

    # ---- yesterday's open interest ----
    async def _yesterday(self, contracts: Contracts) -> dict[str, int]:
        """Each leg's open interest at yesterday's close, where the governor answers: read once a
        day for each expiry. Empty while it is off or gives none."""
        assert contracts.spot is not None and contracts.expiry is not None
        which, now = (contracts.spot.instrument_key, contracts.expiry), self.clock()
        kept = self._before.get(which)
        if (
            kept is not None
            and kept.day == ist_day(now)
            and (kept.by_key or now - kept.at < BEFORE_RETRY_MS)
        ):
            return kept.by_key
        path = (f"/v2/option/chain?instrument_key={quote(which[0], safe='')}"
                f"&expiry_date={which[1]}")  # fmt: skip
        body, _ = await self.charts.ask(path)
        found: dict[str, int] = {}
        for row in (body.get("data") if isinstance(body, dict) else None) or ():
            for side in ("call_options", "put_options"):
                leg = row.get(side) if isinstance(row, dict) else None
                market = leg.get("market_data") if isinstance(leg, dict) else None
                key = leg.get("instrument_key") if isinstance(leg, dict) else None
                before = _number(market.get("prev_oi")) if isinstance(market, dict) else None
                if isinstance(key, str) and before is not None and before >= 0:
                    found[key] = int(before)
        self.counts["history"] += bool(found)
        self._before[which] = Before(now, ist_day(now), found)
        for old in [k for k, b in self._before.items() if b.day != ist_day(now)]:
            del self._before[old]
        return found

    # ---- the viewer route ----
    def _pace(self, member_id: int) -> None:
        now, asked = self.mono(), self._asked.setdefault(member_id, deque())
        while asked and now - asked[0] >= 60.0:
            asked.popleft()
        if len(asked) >= CHAINS_A_MINUTE:
            raise FamilyError("busy", "chain_down")
        asked.append(now)

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member, index = session.member, args.get("index")
        member_id = int(member["id"])
        if index not in CHAIN_INDICES:
            raise Invalid(field="index")
        await self.switches.need(member_id, KIND, index)
        expiry = args.get("expiry") or None
        if expiry is not None and not (isinstance(expiry, str) and ISO.fullmatch(expiry)):
            raise Invalid("chain_expiry", field="expiry")
        self._pace(member_id)
        contracts = await self._contracts(member, index, expiry)
        if expiry is not None and contracts.expiries and contracts.expiry is None:
            raise Invalid("chain_expiry", field="expiry")
        self.counts["opened"] += 1
        return Response.ok(await self._view(member_id, index, contracts))

    async def _view(self, member_id: int, index: str, contracts: Contracts) -> dict[str, Any]:
        spot, now = contracts.spot, self.clock()
        out: dict[str, Any] = {
            "index": index, "name": spot.name if spot else index, "exchange": contracts.exchange,
            "spot": {"symbol": spot.symbol, "exchange": spot.exchange, "name": spot.name}
            if spot else None,
            "spot_price": None, "lot_size": contracts.lot_size,
            "expiries": list(contracts.expiries), "expiry": contracts.expiry, "rows": [],
            "listed": len(contracts.strikes), "base": "seen", "since": None, "note": None,
            "at": now}  # fmt: skip
        if spot is None or contracts.expiry is None or not contracts.strikes:
            return {**out, "note": "none_listed" if contracts.loaded else "not_loaded"}
        frames = await self.feed.snapshot([spot.instrument_key])
        price = _number((frames.get(spot.instrument_key) or {}).get("ltp"))
        rows = nearest(contracts.strikes, price) if price and price > 0 else ()
        legs = [leg for _, *pair in rows for leg in pair if leg is not None]
        self.symbols.put([spot, *legs])
        self._remember(member_id, (index, contracts.expiry), spot, legs)
        if not rows:  # the index's own price is on its way: the phone asks again when it comes
            return {**out, "note": "no_spot"}
        before = await self._yesterday(contracts)
        frames = await self.feed.snapshot([leg.instrument_key for leg in legs])
        for leg in legs:
            if (oi := open_interest(frames.get(leg.instrument_key))) is not None:
                self._first(leg.instrument_key, oi)
        since = [
            self._seen[leg.instrument_key][1] for leg in legs if leg.instrument_key in self._seen
        ]
        return {**out, "spot_price": price, "base": "close" if before else "seen",
                "since": None if before else min(since, default=None),
                "rows": [{"strike": strike,
                          **{side: self._leg(leg, frames, before)
                             for side, leg in zip(SIDES, pair, strict=True)}}
                         for strike, *pair in rows]}  # fmt: skip

    def _leg(
        self, leg: Listing | None, frames: Mapping[str, Any], before: Mapping[str, int]
    ) -> Any:
        if leg is None:
            return None
        key = leg.instrument_key
        frame = frames.get(key) or {}
        ltp, close = _number(frame.get("ltp")), _number(frame.get("cp"))
        base = before.get(key) if before else (self._seen.get(key) or (None,))[0]
        return {"symbol": leg.symbol, "ltp": ltp if ltp and ltp > 0 else None,
                "close": close if close and close > 0 else None, "oi": open_interest(frame),
                "before": base}  # fmt: skip

    def _remember(self, member_id: int, which: tuple[str, str], spot: Listing,
                  legs: list[Listing]) -> None:  # fmt: skip
        """The member may follow these from now; what they had open before the last one goes."""
        opened = self._open.setdefault(member_id, {})
        keys = frozenset(leg.instrument_key for leg in legs)
        opened.pop(which, None)
        opened[which] = Opened(keys | {spot.instrument_key}, keys)
        while len(opened) > OPEN_KEPT:
            del opened[next(iter(opened))]
        self._count()
        self.dialect.settle_member(member_id)

    def _count(self) -> None:
        self.legs = frozenset().union(
            *(chain.legs for opened in self._open.values() for chain in opened.values())
        )

    # ---- viewer_ws.Source ----
    def keys(self, member_id: int) -> set[str]:
        shared = self.switches.kept(member_id).get(KIND, {})
        found: set[str] = set()
        for (index, _), chain in self._open.get(member_id, {}).items():
            if index in shared:
                found |= chain.keys
        return found

    def known(self, member_id: int) -> bool:
        return self.switches.known(member_id)

    async def ensure(self, member: Mapping[str, Any]) -> None:
        if not self.switches.known(int(member["id"])):
            await self.switches.read(int(member["id"]))

    def forget(self, member_id: int) -> None:
        """The member's switches changed: what is no longer theirs is let go at once."""
        shared = self.switches.kept(member_id).get(KIND, {})
        for which in [w for w in self._listed if w[0] == member_id]:
            del self._listed[which]
        opened = self._open.get(member_id, {})
        for which in [w for w in opened if w[0] not in shared]:
            del opened[which]
        self._count()

    def health(self) -> dict[str, int]:
        return {**self.counts, "legs": len(self.legs)}
