"""A member's own small list (M8.15 v1.1): names and prices only, where the owner switched it on.

A member may keep up to ``LIMITS["own_symbols"]`` shares and indices of their own beside the lists
the owner shares. The list is theirs: it is kept in family.db (names and an instrument key, market
data; no price, and nothing of the owner's), nobody else's phone shows it, and it goes with them
when they are removed. It is off until the owner switches it on for that member, and a list whose
switch is off or has ended shows nothing and follows nothing, though it is kept for later.

* **Finding a symbol** (``GET /symbols?q=``): OpenAlgo's sealed part ``symbols`` looks in today's
  contract list for shares and indices by symbol or name, never a future or an option, and answers
  only a member its own note gives the list to. A search is kept ten minutes, and a member makes at
  most ``SEARCHES_A_MINUTE``.
* **Adding one** asks the same part for that exact symbol again, so a phone cannot put a name or a
  key of its own making on the list.
* **Prices** come over the socket like any other list's: the rows are a ``viewer_ws.Source``. The
  feed's capacity rules hold for them as they are, and they come last in the claim
  (``Dialect.wanted``): a member's own list never takes a place from the account's positions or
  from a list the owner shared.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

from .contract import LIMITS
from .errors import FamilyError, Invalid
from .internal_client import InternalClient, listed_row
from .listener import Response
from .portfolio_client import Refusal
from .switches import Switches
from .symbol_map import KEY_RE, listing_of, pair_of

log = logging.getLogger("sudarshan.family")

KIND, REF = "own_list", "own"
#: The exchanges an own list takes: shares and indices, which do not expire.
EXCHANGES = frozenset({"NSE", "BSE", "NSE_INDEX", "BSE_INDEX"})
SEARCHES_A_MINUTE = 30
SEARCH_KEEP_MS = 10 * 60_000
SEARCHES_KEPT = 64


def shown(row: Mapping[str, Any]) -> dict[str, Any]:
    """A row as the phone reads it (the contract's ``ListRow``): never its key."""
    return {"symbol": row["symbol"], "exchange": row["exchange"], "name": row["name"]}


class OwnLists:
    """The members' own lists: their routes and what the socket may follow. One event loop."""

    def __init__(self, store: Any, client: InternalClient, symbols: Any, switches: Switches, *,
                 clock: Callable[[], int], monotonic: Callable[[], float] = time.monotonic):  # fmt: skip
        self.store, self.client, self.symbols = store, client, symbols
        self.switches, self.clock, self.mono = switches, clock, monotonic
        self.rows: dict[int, list[dict[str, Any]]] = {}
        self.dialect: Any = None  # seated by parts.install
        self._found: dict[str, tuple[int, list[dict[str, Any]]]] = {}
        self._asked: dict[int, deque[float]] = {}
        self.counts = {"searches": 0, "changes": 0}

    # ---- the rows ----
    async def _load(self, member_id: int) -> list[dict[str, Any]]:
        found = await self.store.read(
            lambda tx: tx.rows("own_symbol", "added_at,symbol", member_id=member_id)
        )
        self._keep(member_id, found)
        return self.rows[member_id]

    def _keep(self, member_id: int, found: list[dict[str, Any]]) -> None:
        now, before = self.clock(), self.rows.get(member_id)
        self.symbols.put(x for row in found if (x := listing_of(row, now)) is not None)
        self.rows[member_id] = found
        if before != found and self.dialect is not None:
            self.dialect.settle_member(member_id)

    async def _allowed(self, member_id: int) -> None:
        await self.switches.need(member_id, KIND, REF)

    def _answer(self, member_id: int) -> Response:
        return Response.ok({"rows": [shown(r) for r in self.rows.get(member_id, [])],
                            "most": LIMITS["own_symbols"]})  # fmt: skip

    async def route_own_list(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self._allowed(member_id)
        await self._load(member_id)
        return self._answer(member_id)

    async def route_own_add(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self._allowed(member_id)
        pair = pair_of(args.get("symbol"), args.get("exchange"))
        if pair is None or pair[1] not in EXCHANGES:
            raise Invalid("own_unknown", field="symbol")
        rows = await self._load(member_id)
        if any((r["symbol"], r["exchange"]) == pair for r in rows):
            return self._answer(member_id)  # it is there: a second tap changes nothing
        if len(rows) >= LIMITS["own_symbols"]:
            raise FamilyError("limit", "own_full")
        hits = await self._ask(session.member, pairs=[{"symbol": pair[0], "exchange": pair[1]}])
        row = next((h for h in hits if (h["symbol"], h["exchange"]) == pair), None)
        if row is None:
            raise Invalid("own_unknown", field="symbol")
        now = self.clock()

        def write(tx: Any) -> list[dict[str, Any]]:
            # Counted in the write itself, so two phones of one member cannot pass the limit.
            if tx.row("own_symbol", member_id=member_id, symbol=pair[0], exchange=pair[1]) is None:
                if tx.count("own_symbol", member_id=member_id) >= LIMITS["own_symbols"]:
                    raise FamilyError("limit", "own_full")
                tx.insert("own_symbol", {
                    "member_id": member_id, "symbol": pair[0], "exchange": pair[1],
                    "instrument_key": row["instrument_key"], "name": row["name"],
                    "added_at": now})  # fmt: skip
            return tx.rows("own_symbol", "added_at,symbol", member_id=member_id)

        self._keep(member_id, await self.store.write(write))
        self.counts["changes"] += 1
        return self._answer(member_id)

    async def route_own_remove(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self._allowed(member_id)
        pair = pair_of(args.get("symbol"), args.get("exchange"))
        if pair is None:
            raise Invalid(field="symbol")

        def write(tx: Any) -> list[dict[str, Any]]:
            tx.delete("own_symbol", member_id=member_id, symbol=pair[0], exchange=pair[1])
            return tx.rows("own_symbol", "added_at,symbol", member_id=member_id)

        self._keep(member_id, await self.store.write(write))
        self.counts["changes"] += 1
        return self._answer(member_id)

    # ---- the search ----
    async def _ask(self, member: Mapping[str, Any], **what: Any) -> list[dict[str, Any]]:
        """The rows OpenAlgo's part ``symbols`` answers, each one this list could hold."""
        try:
            data = await self.client.part("symbols", member, **what)
        except Refusal as exc:
            if exc.state == "not_shared":
                raise FamilyError("not_shared") from None
            raise FamilyError("busy", "search_down") from None
        if data.get("loaded") is not True:
            raise FamilyError("busy", "search_down")
        out = []
        hits = data.get("hits")
        for raw in hits if isinstance(hits, list) else ():
            row = listed_row(raw)
            if row is None or row["exchange"] not in EXCHANGES:
                continue
            if not isinstance(row["instrument_key"], str) or not KEY_RE.fullmatch(
                row["instrument_key"]
            ):
                continue
            name = row["name"]
            name = name.strip()[:100] if isinstance(name, str) and name.strip() else row["symbol"]
            out.append({**row, "name": name})
        return out[: LIMITS["search_hits"]]

    def _pace(self, member_id: int) -> None:
        now, asked = self.mono(), self._asked.setdefault(member_id, deque())
        while asked and now - asked[0] >= 60.0:
            asked.popleft()
        if len(asked) >= SEARCHES_A_MINUTE:
            raise FamilyError("busy", "search_busy")
        asked.append(now)

    async def route_symbols(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self._allowed(member_id)
        text = " ".join(str(args.get("q") or "").split())[: LIMITS["search_max"]]
        if sum(ch.isalnum() for ch in text) < LIMITS["search_min"]:
            raise Invalid("search_short", field="q")
        wanted, now = text.casefold(), self.clock()
        kept = self._found.get(wanted)
        if kept is None or not 0 <= now - kept[0] < SEARCH_KEEP_MS:
            self._pace(member_id)
            kept = (now, await self._ask(session.member, q=text))
            self.counts["searches"] += 1
            self._found.pop(wanted, None)
            self._found[wanted] = kept
            while len(self._found) > SEARCHES_KEPT:
                del self._found[next(iter(self._found))]
        return Response.ok({"hits": [shown(h) for h in kept[1]]})

    # ---- viewer_ws.Source ----
    def keys(self, member_id: int) -> set[str]:
        if not self.switches.on(member_id, KIND):
            return set()
        return {r["instrument_key"] for r in self.rows.get(member_id, ())}

    def known(self, member_id: int) -> bool:
        return self.switches.known(member_id) and (
            member_id in self.rows or not self.switches.on(member_id, KIND)
        )

    async def ensure(self, member: Mapping[str, Any]) -> None:
        member_id = int(member["id"])
        if not self.switches.known(member_id):
            await self.switches.read(member_id)
        if member_id not in self.rows and self.switches.on(member_id, KIND):
            await self._load(member_id)

    def forget(self, member_id: int) -> None:
        """A member's switches changed: what was read is read again when it is next asked for."""
        self.rows.pop(member_id, None)

    def health(self) -> dict[str, int]:
        return {**self.counts, "members": len(self.rows)}
