"""The saved scans the owner shares with a member (M9.27): what each found at its last check, and
when that check was. A scan is a switch of its own on the member's card (its ref is the scan's id).

OpenAlgo asks the screener and cuts the answer down (``publish/scans.py``): this service sees names,
symbols, the price each had at the check, and what could not be checked, never a condition. Read
when a screen asks, each member's own (``partread.py``). A scan's result is a list made at a time, not a price: the phone says the time, and the
live price beside each symbol comes over the socket like any other (the first rows; the rest keep
the price of the check, with its time).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .contract import LIMITS
from .errors import Invalid
from .fields import count, number, text
from .internal_client import InternalClient
from .listener import Response
from .partread import Pace, PartReader, state_of
from .switches import Switches
from .symbol_map import KEY_RE, Listing, pair_of

KIND = "scan"
#: The scans of a member whose symbols they may follow: the one open and the one just left.
OPEN_KEPT = 2
RUN = ("at", "matches", "entered", "exited", "not_checked")


def scan_of(raw: Any) -> dict[str, Any] | None:
    """A scan as the contract's ``Scan``: named fields only."""
    if (
        not isinstance(raw, dict)
        or type(raw.get("id")) is not int
        or not text(raw.get("name"), 100)
    ):
        return None
    run = raw.get("run")
    made = None
    if isinstance(run, dict) and count(run.get("at")):
        made = {
            **{name: count(run.get(name)) for name in RUN},
            "candle": text(run.get("candle"), 40),
        }
    return {"id": raw["id"], "name": text(raw["name"], 100), "where": text(raw.get("where"), 160),
            "active": raw.get("active") is True, "run": made}  # fmt: skip


def not_checked_of(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    groups = []
    for g in raw.get("groups") or ():
        if isinstance(g, dict) and text(g.get("reason"), 160):
            names = g.get("symbols") if isinstance(g.get("symbols"), list) else []
            groups.append({"reason": text(g["reason"], 160), "count": count(g.get("count")),
                           "symbols": [text(n, 40) for n in names if text(n, 40)]})  # fmt: skip
    return {"count": count(raw.get("count")), "groups": groups}


def row_of(raw: Any, now: int) -> tuple[dict[str, Any], Listing | None] | None:
    """A result as the phone reads it, and the listing its symbol can be followed by."""
    pair = pair_of(raw.get("symbol"), raw.get("exchange")) if isinstance(raw, dict) else None
    if pair is None:
        return None
    key, ltp = raw.get("instrument_key"), number(raw.get("ltp"))
    listing = Listing(*pair, key, pair[0], refreshed_at=now) \
        if isinstance(key, str) and KEY_RE.fullmatch(key) else None  # fmt: skip
    return {"rank": count(raw.get("rank")), "symbol": pair[0], "exchange": pair[1],
            "ltp": ltp if ltp and ltp > 0 else None,
            "change_percent": number(raw.get("change_percent"))}, listing  # fmt: skip


class Scans:
    """The members' shared scans: two routes and a ``viewer_ws.Source``. One event loop."""

    def __init__(self, *, client: InternalClient, symbols: Any, dialect: Any, switches: Switches,
                 clock: Callable[[], int], pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words="scans_down", clock=clock, pace=pace)
        self.symbols, self.dialect = symbols, dialect
        self.switches, self.clock = switches, clock
        self.opened = 0
        self._open: dict[int, dict[int, frozenset[str]]] = {}

    async def route_scans(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id = int(session.member["id"])
        await self.switches.need(member_id, KIND)
        shared = (await self.switches.read(member_id)).get(KIND, {})
        _, data = await self.reader.read(session.member, "scans")
        found = [s for raw in data.get("scans") or () if (s := scan_of(raw)) is not None]
        # asked again here: only the scans this service has switched on for them
        return Response.ok({"state": state_of(data),
                            "scans": [s for s in found if str(s["id"]) in shared]})  # fmt: skip

    async def route_scan(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member_id, ident = int(session.member["id"]), str(args.get("id", ""))
        if not (ident.isascii() and ident.isdigit() and len(ident) <= 10):
            raise Invalid(field="id")
        await self.switches.need(member_id, KIND, ident)
        _, data = await self.reader.read(session.member, "scan", id=int(ident))
        scan, now = scan_of(data.get("scan")), self.clock()
        if scan is not None and scan["id"] != int(ident):
            scan = None
        rows = [r for raw in data.get("rows") or () if (r := row_of(raw, now)) is not None] \
            if scan is not None else []  # fmt: skip
        rows = rows[: LIMITS["scan_rows"]]
        listings = [listing for _, listing in rows if listing is not None]
        self.symbols.put(listings)
        self.opened += 1
        self._remember(member_id, int(ident), frozenset(x.instrument_key for x in listings))
        return Response.ok({"state": state_of(data), "scan": scan, "rows": [r for r, _ in rows],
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
        self.reader.forget(member_id)
        shared = self.switches.kept(member_id).get(KIND, {})
        opened = self._open.get(member_id, {})
        for scan_id in [i for i in opened if str(i) not in shared]:
            del opened[scan_id]

    def health(self) -> dict[str, int]:
        return {"reads": self.reader.reads, "opened": self.opened}
