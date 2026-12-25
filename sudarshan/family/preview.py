"""What one member sees, shown to the owner (D33, M20.6): "See what they see" on the member's sheet.

The owner's page asks the sealed admin op ``preview`` for one screen's read at a time and is answered
what that member's own phone would be: by the viewer routes' own classes, on the member's row as it
is now, through the same doors, with the same shares, switches and masks. No rule of what a member
sees is written here.

It is a look and nothing else:

* **Who.** Only the admin door asks it: OpenAlgo's owner bridge, under the owner's own session. It is
  no viewer route, and nothing a family phone carries opens it.
* **What.** The reads of ``PREVIEW_OPS`` (``contract.py``), each named there. ``Viewing.screens``
  has those handlers and no other, so there is no write here to pass on: every other op is refused
  in words.
* **No sign-in.** The handlers are given a stand-in (``stand_in``) that is in no table: no session,
  no cookie, no code is made, and none of the member's is read or moved. Their "last seen" is theirs.
* **Nothing of the member's phone moves.** A viewing has its own memory of the books, the lists and
  the parts, its own pace, and sockets' rules with no socket behind them. What the member's phone
  follows, how often it may ask and what it is told stay as they were. The option chain is left out
  for this reason: its prices come only while a phone has it open.
* **One member.** A viewing is of one member id, and its memory goes with it.
* **It is written down.** The first look of a viewing is one line of the audit (``previewed``), written
  before anything is answered; without the line there is no answer. A viewing ends after ten
  minutes without a look.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from . import audit, goals, household, journal, regime, viewer_ws
from .books import Books
from .chart import Charts
from .contract import PREVIEW_OPS, VIEWER_OPS, parse_fields
from .errors import FamilyError, Invalid, NotFound
from .listener import Response
from .ownlist import OwnLists
from .partread import READS_A_MINUTE, Pace
from .scans import Scans
from .sessions import Session
from .switches import Switches
from .viewer_api import me_of
from .watchlists import Watchlists

VIEWING_MS = 600_000
#: How often a viewing nobody looks at any more is looked for.
SWEEP_S = 60.0
#: What one viewing may ask in a minute. OpenAlgo's sealed doors count what is asked for a member,
#: 120 a minute: with the 30 their own phone may cost there, a look never takes from them.
LOOKS_A_MINUTE = 60
MAX_ARGS = 1000
#: In the place of a session's hash, and no session's: a hash is 64 hex.
STAND_IN = "preview"
FIELDS = {op.name: tuple(f.name for f in parse_fields(op.req)) for op in VIEWER_OPS}


def stand_in(member: dict[str, Any], now: int) -> Session:
    """What a read route is given in the place of a checked session: the member's row as read now,
    and a row of no table for the two times ``me`` shows."""
    row = {"id_hash": STAND_IN, "member_id": member["id"], "device_label": "", "ip_hash": None,
           "created_at": now, "last_seen_at": now, "absolute_expires_at": now,
           "idle_expires_at": now}  # fmt: skip
    return Session(STAND_IN, member, row)


def fields_of(op: str, raw: Any) -> dict[str, str]:
    """The op's own fields out of the page's JSON text, as a phone's query string carries them."""
    if raw is None:
        return {}
    try:
        found = json.loads(raw) if isinstance(raw, str) and len(raw) <= MAX_ARGS else None
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise Invalid(field="args")
    given = {name: found[name] for name in FIELDS[op] if found.get(name) is not None}
    if not all(type(value) in (str, int) for value in given.values()):
        raise Invalid(field="args")
    return {name: str(value) for name, value in given.items()}


async def _no_socket(_hashed: str) -> FamilyError:
    return FamilyError("signed_out")


class Viewing:
    """One member as the owner looks at them: the viewer's read routes over a memory of its own."""

    def __init__(self, plane: Any, service: Any, member_id: int):
        clock, symbols = service.clock, plane.symbols
        self.member_id, self.at = member_id, clock()
        self.pace = Pace(LOOKS_A_MINUTE, "part_busy")
        books = Books(plane.portfolio, plane.market, clock=clock)
        books.after_read.append(
            lambda _member, part, kept: viewer_ws.name_rows(symbols, part, kept, clock())
        )
        # the sockets' rules of what a member may follow, with no socket: it tells nobody anything
        dialect = viewer_ws.Dialect(judge=_no_socket, symbols=symbols, books=books)
        dialect.feed = plane.feed
        self.switches = switches = Switches(service.store, clock=clock)
        lists = Watchlists(service.store, plane.internal, symbols, clock=clock)
        own = OwnLists(service.store, plane.internal, symbols, switches, clock=clock,
                       pace=self._parts_pace())  # fmt: skip
        doors = {"client": plane.internal, "switches": switches, "clock": clock,
                 "pace": self._parts_pace()}  # fmt: skip
        scans = Scans(symbols=symbols, dialect=dialect, **doors)
        charts = Charts(http=plane.http, feed_url=service.settings.feed_url,
                        etc_dir=service.settings.etc_dir, symbols=symbols, dialect=dialect,
                        market=plane.market, **doors)  # fmt: skip
        # the candles are the market's and nobody's own: those already read serve here too
        charts.bars, charts.history = plane.charts.bars, plane.charts.history
        dialect.sources += [books, lists, own, scans]
        parts = {"journal": journal.Journal(**doors), "goals": goals.Goals(**doors),
                 "regime": regime.Regimes(**doors), "household": household.Household(**doors)}  # fmt: skip

        async def me(_request: Any, _args: dict, session: Session) -> Any:
            found = me_of(session, await switches.read(member_id))
            found["member"]["handle"] = found["member"]["handle"] or ""  # they have not joined yet
            return Response.ok(found)

        def now(route: Any) -> Any:
            """A list the owner shared or took back a moment ago is seen so."""

            async def run(request: Any, args: dict, session: Session) -> Any:
                lists.changed()
                return await route(request, args, session)

            return run

        self.screens = {
            "me": me,
            "market": dialect.route_market,
            "summary": books.route_summary,
            "book": books.route_book,
            "portfolio": books.route_portfolio,
            "portfolio_tab": books.route_portfolio_tab,
            "watchlists": now(lists.route_watchlists),
            "watchlist": now(lists.route_watchlist),
            "own_list": own.route_own_list,
            "chart": charts.route,
            "scans": scans.route_scans,
            "scan": scans.route_scan,
            **{name: part.route for name, part in parts.items()},
        }
        for part in (charts, scans, *parts.values()):  # a switch changed: nothing read before it
            switches.on_change.append(part.forget)
        self._closers = (books.close, lists.close)

    @staticmethod
    def _parts_pace() -> Pace:
        return Pace(READS_A_MINUTE, "part_busy")

    async def close(self) -> None:
        for close in self._closers:
            await close()


class Previews:
    """The owner's looks, used from the service's one event loop."""

    def __init__(self, plane: Any, service: Any):
        self.plane, self.service = plane, service
        self._open: dict[int, Viewing] = {}
        self._lock = asyncio.Lock()

    async def look(self, args: dict[str, Any]) -> dict[str, Any]:
        """The admin op ``preview``: one read, as the member's phone would be answered."""
        member_id, op = args.get("member_id"), args.get("look")
        if type(member_id) is not int or not 0 < member_id < 2**31:
            raise Invalid(field="member_id")
        if op not in PREVIEW_OPS:
            raise FamilyError("forbidden", "preview_only")
        fields = fields_of(op, args.get("args"))
        async with self._lock:
            member = await self.service.store.read(lambda tx: tx.member(member_id))
            if member is None or member["status"] == "removed":
                raise NotFound("member_gone")
            if member["status"] == "suspended":
                raise FamilyError("forbidden", "preview_suspended")
            now = self.service.clock()
            viewing = await self._viewing(member_id, now)
        viewing.pace.take(member_id)
        try:
            answer = await viewing.screens[op](None, fields, stand_in(member, now))
        except FamilyError as exc:
            raise exc.spoken(member.get("language")) from None
        # the answer's data alone: a header a route might set (a cookie) stays here
        data = answer.payload.get("data") if isinstance(answer.payload, dict) else None
        if data is None:
            raise FamilyError("failed")
        return {"member_id": member_id, "data": data}

    async def _viewing(self, member_id: int, now: int) -> Viewing:
        await self._forget_old(now)
        viewing = self._open.get(member_id)
        if viewing is None:
            await self.service.store.write(
                lambda tx: audit.record(tx, at=now, actor=audit.OWNER, kind="previewed",
                                        member_id=member_id)
            )  # fmt: skip
            viewing = self._open[member_id] = Viewing(self.plane, self.service, member_id)
        viewing.at = now
        return viewing

    async def _forget_old(self, now: int) -> None:
        for old in [v for v in self._open.values() if not 0 <= now - v.at < VIEWING_MS]:
            del self._open[old.member_id]
            await old.close()

    async def run(self) -> None:
        """The plane's piece ``preview``: what a viewing read does not outlive it, also when the
        owner does not look again."""
        while True:
            await asyncio.sleep(SWEEP_S)
            async with self._lock:
                await self._forget_old(self.service.clock())

    async def close(self) -> None:
        opened, self._open = list(self._open.values()), {}
        for viewing in opened:
            await viewing.close()


def install(plane: Any, service: Any) -> Previews:
    """Seat the look at the admin door. Called once, after the parts (``books.install``)."""
    previews = Previews(plane, service)
    service.doors.ops["preview"] = previews.look
    plane.parts["preview"] = previews.run
    plane.closers.append(previews.close)
    return previews
