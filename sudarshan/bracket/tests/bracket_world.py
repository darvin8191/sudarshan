"""One position, one engine, and a pretend OpenAlgo, for the cases of README.md's table.

The clock is the test's: ``world.pass_time(5)`` moves both clocks and lets the engine beat twice a
second, as the service does. ``Books`` is what the pretend OpenAlgo knows: what is held, whether
an exit is on its way, and how the next exit requests end. The store is the real one unless a test
passes its own.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c
from sudarshan.bracket.engine import Engine
from sudarshan.bracket.store import WatchStore

CE = "NIFTY29DEC2625900CE"
KEY = "NSE_FO|1001"


def at(clock: str, day: str = "2026-12-23") -> int:
    return int(datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=IST).timestamp() * 1000)


def session(day: str = "2026-12-23", start: str = "09:15", end: str = "15:45",
            following: str | None = "2026-12-24", **more: Any) -> dict[str, Any]:  # fmt: skip
    return {
        "day": day,
        "start_ms": at(start, day),
        "end_ms": at(end, day),
        "next_start_ms": at("09:15", following) if following else None,
        "last": False,
        "stopped": False,
        **more,
    }


class Books:
    """What the pretend OpenAlgo answers with."""

    def __init__(self, held: int = 65, product: str = "MIS", book: str = c.LIVE):
        self.held: int | None = held
        self.average = 110.0
        self.price = 110.0
        self.product, self.book = product, book
        self.symbol, self.exchange, self.key = CE, "NFO", KEY
        self.lot, self.tick = 65, 0.05
        self.busy: str | None = None
        self.elsewhere: dict[str, int] = {}
        self.working = ""
        self.exit_filled: int | None = None  # what the exit's own orders filled, when known
        self.session = session()
        self.stage = "on"
        self.logged_in = True
        self.up = True  # OpenAlgo answers at all
        self.readable = True  # its books can be worked out
        self.look_gate: asyncio.Event | None = None
        self.exit_gate: asyncio.Event | None = None
        #: How exits end, in order; when it is empty an exit is sent and fills at once.
        self.outcomes: list[dict[str, Any]] = []
        self.most: int | None = None  # one order carries at most this (L14)
        self.exits: list[dict[str, Any]] = []
        self.looks: list[int] = []

    def facts(self) -> dict[str, Any] | None:
        if self.held is None:
            return None
        return {
            "book": self.book, "exchange": self.exchange, "symbol": self.symbol,
            "product": self.product, "held": self.held, "average": self.average,
            "price": self.price, "busy": self.busy, "elsewhere": dict(self.elsewhere),
            "working": self.working, "exit_filled": self.exit_filled, "key": self.key, "lot": self.lot, "tick": self.tick,
            "session": dict(self.session),
        }  # fmt: skip

    def _base(self) -> dict[str, Any]:
        return {"stage": self.stage, "logged_in": self.logged_in}

    # -- the gateway's three questions ------------------------------------------------------------
    async def look(self, book: str, records: list) -> dict[str, Any]:
        self.looks.append(len(records))
        if self.look_gate is not None:
            await self.look_gate.wait()
        if not self.up:
            return {"outcome": c.UNREACHABLE}
        if not self.logged_in and book == c.LIVE:
            return {"outcome": c.LOGIN, **self._base()}
        if not self.readable:
            return {"outcome": c.UNSIZED, **self._base()}
        return {"outcome": "ok", **self._base(), "positions": [self.facts() for _ in records]}

    async def exit(self, record: Any, claim: Any) -> dict[str, Any]:
        self.exits.append({"leg": claim.leg, "level": claim.level, "price": claim.price,
                           "quantity": claim.quantity, "side": record.side,
                           "book": record.book})  # fmt: skip
        if self.exit_gate is not None:
            await self.exit_gate.wait()
        if not self.up or not isinstance(claim.price, int | float):
            return {"outcome": c.UNREACHABLE}  # the real door refuses a request without a price
        if self.outcomes:
            return {**self._base(), **self.outcomes.pop(0)}
        part = min(claim.quantity, self.most or claim.quantity)
        self.held -= part if self.held > 0 else -part
        return {"outcome": c.SENT, "quantity": part, **self._base()}

    async def ready(self) -> dict[str, Any]:
        return {"outcome": "ok", **self._base()} if self.up else {"outcome": c.UNREACHABLE}


class World:
    """An engine over the real store, its messages, and the two clocks."""

    def __init__(self, tmp_path: Any, books: Books | None = None, *, stage: str = "on",
                 store: Any = None, now: str = "10:00:00"):  # fmt: skip
        self.books = books or Books()
        self.path = tmp_path / "state" / c.DB_FILENAME
        self.store = store or WatchStore(self.path)
        self.now_ms, self.mono_s = at(now), 1000.0
        self.told: list[str] = []
        self.feed_live, self.prices_age = True, 0.2
        self.engine = self._engine(stage)

    def _engine(self, stage: str) -> Engine:
        return Engine(self.store, self.books, self.told.append, stage=stage,
                      clock=lambda: self.now_ms, mono=lambda: self.mono_s)  # fmt: skip

    async def restart(self, stage: str = "on") -> None:
        """The process ends without a word (a crash) and a new one reads the file."""
        for task in list(self.engine._tasks):
            task.cancel()
        await asyncio.gather(*self.engine._tasks, return_exceptions=True)
        self.store.close()
        self.store = WatchStore(self.path)
        self.engine = self._engine(stage)
        await self.engine.load()

    async def settle(self) -> None:
        """Let every task that can go on, go on (the store's thread included)."""
        for _ in range(6):
            await asyncio.sleep(0)
            await self.store.call(lambda: None)

    async def pass_time(self, seconds: float) -> None:
        """Time passes, the feed says it is alive, and the engine beats twice a second."""
        for _ in range(round(seconds * 2)):
            self.now_ms += 500
            self.mono_s += 0.5
            if self.feed_live is not None:
                self.engine.on_feed(self.feed_live, self.prices_age)
            self.engine.beat()
            await self.settle()

    async def tick(self, price: float, at_ms: int | None = None) -> None:
        self.engine.on_price(self.books.key, price, self.now_ms if at_ms is None else at_ms)
        await self.settle()

    async def watch(self, **asked: Any) -> dict[str, Any]:
        """Set the watch from the books as they are, and let the first beat pass."""
        shown = await self.engine.set(self.books.facts(), asked)
        await self.pass_time(0.5)
        return shown

    @property
    def one(self) -> dict[str, Any]:
        return self.engine.state()["watches"][0]

    @property
    def ended(self) -> dict[str, Any]:
        return self.engine.state()["ended"][0]

    def close(self) -> None:
        self.store.close()


TRAIL = {"gap_value": 10, "gap_unit": "points", "start_value": 20, "start_unit": "points"}
