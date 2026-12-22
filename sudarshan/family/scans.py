"""The saved scans the owner shares with a member (M9.27): what each found at its last check, and
when that check was. A scan is a switch of its own on the member's card (its ref is the scan's id).

OpenAlgo asks the screener and cuts the answer down (``publish/scans.py``): this service sees names,
symbols, the price each had at the check, and what could not be checked, never a condition. Read
when a screen asks, kept ``KEEP_MS`` in memory, each member's own (OpenAlgo's note is asked for
every one). A scan's result is a list made at a time, not a price: the phone says the time, and the
live price beside each symbol comes over the socket like any other (the first rows; the rest keep
the price of the check, with its time).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from typing import Any

from .contract import LIMITS, RING_STATES
from .errors import FamilyError, Invalid
from .internal_client import InternalClient
from .listener import Response
from .portfolio_client import Refusal
from .switches import Switches
from .symbol_map import KEY_RE, Listing, pair_of

log = logging.getLogger("sudarshan.family")

KIND = "scan"
KEEP_MS = 20_000
#: The scans of a member whose symbols they may follow: the one open and the one just left.
OPEN_KEPT = 2
RUN = ("at", "matches", "entered", "exited", "not_checked")


def _count(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _text(value: Any, most: int) -> str:
    return value.strip()[:most] if isinstance(value, str) else ""


def scan_of(raw: Any) -> dict[str, Any] | None:
    """A scan as the contract's ``Scan``: named fields only."""
    if (
        not isinstance(raw, dict)
        or type(raw.get("id")) is not int
        or not _text(raw.get("name"), 100)
    ):
        return None
    run = raw.get("run")
    made = None
    if isinstance(run, dict) and _count(run.get("at")):
        made = {
            **{name: _count(run.get(name)) for name in RUN},
            "candle": _text(run.get("candle"), 40),
        }
    return {"id": raw["id"], "name": _text(raw["name"], 100), "where": _text(raw.get("where"), 160),
            "active": raw.get("active") is True, "run": made}  # fmt: skip


def not_checked_of(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    groups = []
    for g in raw.get("groups") or ():
        if isinstance(g, dict) and _text(g.get("reason"), 160):
            names = g.get("symbols") if isinstance(g.get("symbols"), list) else []
            groups.append({"reason": _text(g["reason"], 160), "count": _count(g.get("count")),
                           "symbols": [_text(n, 40) for n in names if _text(n, 40)]})  # fmt: skip
    return {"count": _count(raw.get("count")), "groups": groups}


def row_of(raw: Any, now: int) -> tuple[dict[str, Any], Listing | None] | None:
    """A result as the phone reads it, and the listing its symbol can be followed by."""
    pair = pair_of(raw.get("symbol"), raw.get("exchange")) if isinstance(raw, dict) else None
    if pair is None:
        return None
    key, ltp = raw.get("instrument_key"), _number(raw.get("ltp"))
    listing = Listing(*pair, key, pair[0], refreshed_at=now) \
        if isinstance(key, str) and KEY_RE.fullmatch(key) else None  # fmt: skip
    return {"rank": _count(raw.get("rank")), "symbol": pair[0], "exchange": pair[1],
            "ltp": ltp if ltp and ltp > 0 else None,
            "change_percent": _number(raw.get("change_percent"))}, listing  # fmt: skip


class Scans:
    """The members' shared scans: two routes and a ``viewer_ws.Source``. One event loop."""

    def __init__(self, *, client: InternalClient, symbols: Any, dialect: Any, switches: Switches,
                 clock: Callable[[], int]):  # fmt: skip
        self.client, self.symbols, self.dialect = client, symbols, dialect
        self.switches, self.clock = switches, clock
        self.counts = {"reads": 0, "opened": 0}
        self._kept: dict[tuple[int, str, int | None], tuple[int, dict[str, Any]]] = {}
        self._open: dict[int, dict[int, frozenset[str]]] = {}

    async def _part(self, member: Mapping[str, Any], op: str, **fields: Any) -> dict[str, Any]:
        which, now = (int(member["id"]), op, fields.get("id")), self.clock()
        kept = self._kept.get(which)
        if kept is not None and 0 <= now - kept[0] < KEEP_MS:
            return kept[1]
        try:
            data = await self.client.part(op, member, **fields)
        except Refusal as exc:
            if exc.state == "not_shared":
                raise FamilyError("not_shared") from None
            raise FamilyError("busy", "scans_down") from None
        self.counts["reads"] += 1
        self._kept[which] = (now, data)
        for old in [k for k, (at, _) in self._kept.items() if now - at >= KEEP_MS]:
            del self._kept[old]
        return data

    @staticmethod
    def _state(data: Mapping[str, Any]) -> str:
        return data["state"] if data.get("state") in RING_STATES else "down"

    async def route_scans(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self.switches.need(member_id, KIND)
        shared = (await self.switches.read(member_id)).get(KIND, {})
        data = await self._part(session.member, "scans")
        found = [s for raw in data.get("scans") or () if (s := scan_of(raw)) is not None]
        # asked again here: only the scans this service has switched on for them
        return Response.ok({"state": self._state(data),
                            "scans": [s for s in found if str(s["id"]) in shared]})  # fmt: skip

    async def route_scan(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id, ident = int(session.member["id"]), str(args.get("id", ""))
        if not (ident.isascii() and ident.isdigit() and len(ident) <= 10):
            raise Invalid(field="id")
        await self.switches.need(member_id, KIND, ident)
        data = await self._part(session.member, "scan", id=int(ident))
        scan, now = scan_of(data.get("scan")), self.clock()
        if scan is not None and scan["id"] != int(ident):
            scan = None
        rows = [r for raw in data.get("rows") or () if (r := row_of(raw, now)) is not None] \
            if scan is not None else []  # fmt: skip
        rows = rows[: LIMITS["scan_rows"]]
        listings = [listing for _, listing in rows if listing is not None]
        self.symbols.put(listings)
        self.counts["opened"] += 1
        self._remember(member_id, int(ident), frozenset(x.instrument_key for x in listings))
        return Response.ok({"state": self._state(data), "scan": scan, "rows": [r for r, _ in rows],
                            "not_checked": not_checked_of(data.get("not_checked"))
                            if scan is not None else None})  # fmt: skip

    def _remember(self, member_id: int, scan_id: int, keys: frozenset[str]) -> None:
        opened = self._open.setdefault(member_id, {})
        before = opened.pop(scan_id, None)
        opened[scan_id] = keys
        while len(opened) > OPEN_KEPT:
            del opened[next(iter(opened))]
        if before != keys:
            self.dialect.settle_member(member_id)

    # ---- viewer_ws.Source ----
    def keys(self, member_id: int) -> set[str]:
        shared = self.switches.kept(member_id).get(KIND, {})
        return {key for scan_id, keys in self._open.get(member_id, {}).items()
                if str(scan_id) in shared for key in keys}  # fmt: skip

    def known(self, member_id: int) -> bool:
        return self.switches.known(member_id)

    async def ensure(self, member: Mapping[str, Any]) -> None:
        if not self.switches.known(int(member["id"])):
            await self.switches.read(int(member["id"]))

    def forget(self, member_id: int) -> None:
        """The member's switches changed: nothing read before it is shown again."""
        for which in [w for w in self._kept if w[0] == member_id]:
            del self._kept[which]
        shared = self.switches.kept(member_id).get(KIND, {})
        opened = self._open.get(member_id, {})
        for scan_id in [i for i in opened if str(i) not in shared]:
            del opened[scan_id]

    def health(self) -> dict[str, int]:
        return dict(self.counts)
