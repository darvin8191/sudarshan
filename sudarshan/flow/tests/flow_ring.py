"""Order flow's neighbours on this machine, faked on loopback ports, and one running service (D17).

``FakeFeed`` is sudarshan-feed (its ZMQ bus, its claims and the snapshot), ``FakeOpenAlgo`` the
internal push route, ``make_master`` an openalgo.db made with OpenAlgo's own model. ``Ring`` starts the
real ``service.Service`` against them, on a clock the test holds, and talks to it as OpenAlgo's bridge
does: one sealed request to its own API. Nothing leaves 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
import zmq
import zmq.asyncio
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from sudarshan.autologin.handoff import NonceBook, open_sealed, seal
from sudarshan.autologin.schedule import IST
from sudarshan.flow import contract as c
from sudarshan.flow.config import Settings
from sudarshan.flow.service import Service, keys_for

KEYS = keys_for(os.environ["API_KEY_PEPPER"])
#: A Wednesday that trades, before an expiry; the holiday file of a test is empty.
WEDNESDAY = date(2026, 12, 23)

NIFTY = "NSE_FO|101"
BANKNIFTY = "NSE_FO|102"
NIFTY_NEXT = "NSE_FO|201"
#: (symbol, exchange, key, kind, expiry, lot, tick in rupees, name)
MASTER = (
    ("NIFTY29DEC26FUT", "NFO", NIFTY, "FUT", "29-DEC-26", 65, 0.1, "NIFTY"),
    ("NIFTY27JAN27FUT", "NFO", NIFTY_NEXT, "FUT", "27-JAN-27", 65, 0.1, "NIFTY"),
    ("NIFTYNXT5029DEC26FUT", "NFO", "NSE_FO|103", "FUT", "29-DEC-26", 25, 0.1, "NIFTYNXT50"),
    ("BANKNIFTY29DEC26FUT", "NFO", BANKNIFTY, "FUT", "29-DEC-26", 30, 0.2, "BANKNIFTY"),
    ("BANKNIFTY27JAN27FUT", "NFO", "NSE_FO|202", "FUT", "27-JAN-27", 30, 0.2, "BANKNIFTY"),
    ("NIFTY29DEC2625000CE", "NFO", "NSE_FO|301", "CE", "29-DEC-26", 65, 0.05, "NIFTY"),
    ("SBIN", "NSE", "NSE_EQ|INE000A01001", "BE", "", 1, 0.05, "INVENTED BANK"),
    ("SBIN", "NSE", "NSE_EQ|INE000A01002", "EQ", "", 1, 0.05, "INVENTED BANK"),
    ("RELIANCE", "BSE", "BSE_EQ|INE000A01003", "EQ", "", 1, 0.1, "INVENTED OIL"),
    ("NIFTY", "NSE_INDEX", "NSE_INDEX|Nifty 50", "INDEX", "", 1, 0.05, "NIFTY"),
)


def at(clock: str, day: date = WEDNESDAY) -> int:
    """'10:00:01.5' on ``day``, epoch milliseconds."""
    parts = [float(p) for p in clock.split(":")] + [0.0, 0.0]
    midnight = int(datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()) * 1000
    return midnight + round((parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000)


def picture(when: int, price: float, volume: int, *, spread: float = 1.0, traded: int | None = None,
            quantity: int = 65) -> dict[str, Any]:  # fmt: skip
    """A picture whose last price is its ask, so the same price again is bought."""
    return {"ts_recv": when, "ltp": price, "ltt": when - 50 if traded is None else traded,
            "ltq": quantity, "bid": price - spread, "ask": price, "vtt": volume}  # fmt: skip


def make_master(path: Path, rows=MASTER) -> Path:
    from database.symbol import Base, SymToken

    made = create_engine(f"sqlite:///{path}", poolclass=NullPool)
    Base.metadata.drop_all(made, tables=[SymToken.__table__])
    Base.metadata.create_all(made, tables=[SymToken.__table__])
    with Session(made) as session:
        session.add_all(
            SymToken(symbol=s, brsymbol=s, name=name, exchange=e, brexchange=e, token=key,
                     expiry=expiry, strike=0.0, lotsize=lot, instrumenttype=kind, tick_size=tick)
            for s, e, key, kind, expiry, lot, tick, name in rows
        )  # fmt: skip
        session.commit()
    made.dispose()
    return path


async def until(what: Any, within: float = 5.0) -> None:
    """Wait until ``what()`` is true; fails naming it when it never is."""
    end = time.monotonic() + within
    while not what():
        if time.monotonic() > end:
            raise AssertionError(f"never happened within {within} s: {what}")
        await asyncio.sleep(0.005)


class LocalHttp:
    """A tiny HTTP server on 127.0.0.1: ``answer(method, path, headers, body)`` -> (status, body)."""

    def __init__(self, answer: Any):
        self.answer = answer
        self.server: asyncio.Server | None = None
        self.lines: set[Any] = set()

    async def start(self) -> str:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        return f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"

    async def _serve(self, reader: Any, writer: Any) -> None:
        self.lines.add(writer)
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
            method, path, _ = head[0].split(" ")
            headers = {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in head[1:])}
            body = await reader.readexactly(int(headers.get("content-length") or 0))
            status, said = self.answer(method, path, headers, body)
            data = json.dumps(said).encode()
            writer.write(f"HTTP/1.1 {status} X\r\nContent-Length: {len(data)}\r\n"
                         "Connection: close\r\n\r\n".encode() + data)  # fmt: skip
            await writer.drain()
        self.lines.discard(writer)
        writer.close()

    async def close(self) -> None:
        """A line on which nothing is asked is cut: a client cancelled while it connected leaves one
        open, and ``wait_closed`` (Python 3.12) would wait for it for ever."""
        self.server.close()
        closed = asyncio.ensure_future(self.server.wait_closed())
        while not closed.done():
            for writer in list(self.lines):
                writer.transport.abort()
            await asyncio.wait([closed], timeout=0.01)


class FakeFeed:
    """sudarshan-feed: pictures and health on a PUB socket, claims and the snapshot over HTTP."""

    def __init__(self) -> None:
        self.http = LocalHttp(self._answer)
        self.claims: dict[str, dict[str, str]] = {}
        self.calls: list[tuple[str, str]] = []
        self.refuses: tuple[int, dict] | None = None
        self.stands: dict[str, dict] = {}
        self.started_at, self.connected = "2026-12-23T08:00:00", "2026-12-23T08:58:00"

    async def start(self) -> None:
        self.url = await self.http.start()
        self.ctx = zmq.asyncio.Context()
        self.pub = self.ctx.socket(zmq.PUB)
        self.pub.setsockopt(zmq.LINGER, 0)
        self.zmq = f"tcp://127.0.0.1:{self.pub.bind_to_random_port('tcp://127.0.0.1')}"

    def _answer(self, method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict]:
        self.calls.append((method, path))
        if path.startswith("/snapshot"):
            return 200, {"ticks": self.stands}
        client = path.removeprefix("/claims/")
        if self.refuses is not None:
            return self.refuses
        if method == "PUT":
            self.claims[client] = json.loads(body)["keys"]
        else:
            self.claims.pop(client, None)
        return 200, {"ok": True}

    async def health(self, live: bool = True) -> None:
        await self._send("__health__", {
            "service": "sudarshan-feed", "started_at": self.started_at,
            "connected_since": self.connected if live else None, "subscriptions_live": live,
        })  # fmt: skip

    async def send(self, key: str, frame: dict[str, Any]) -> None:
        self.stands[key] = {"key": key, **frame}
        await self._send(key, self.stands[key])

    async def _send(self, topic: str, doc: dict[str, Any]) -> None:
        await self.pub.send_multipart([topic.encode(), json.dumps(doc).encode()])

    async def close(self) -> None:
        self.pub.close(0)
        self.ctx.term()
        await self.http.close()


class FakeOpenAlgo:
    """OpenAlgo's push route: it opens each push with the real key and keeps the updates."""

    def __init__(self) -> None:
        self.http = LocalHttp(self._answer)
        self.nonces = NonceBook(4096)
        self.updates: list[dict[str, Any]] = []
        self.pushes = 0
        self.status = 200

    async def start(self) -> None:
        self.url = await self.http.start()

    def _answer(self, method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict]:
        assert (method, path) == ("POST", c.PUSH_PATH)
        message = open_sealed(KEYS["push"], body, op=c.PUSH_OP, seen=self.nonces,
                              max_bytes=c.SEAL_LIMITS["push"])  # fmt: skip
        assert message["principal"] == c.PRINCIPALS["push"]
        if self.status != 200:
            return self.status, {"status": "error"}
        self.pushes += 1
        for item in message["items"]:
            assert item["event"] == c.EVENT_UPDATE
            self.updates.append(item["data"])
        return 200, {"status": "success", "screens": 1}

    async def close(self) -> None:
        await self.http.close()


class Ring:
    """The feed, OpenAlgo and the service, for ``async with``. ``now`` is the service's clock."""

    def __init__(self, folder: Path, *, now: int = at("10:00"), enabled: bool = True, rows=MASTER):
        self.folder, self.now, self.enabled = folder, now, enabled
        self.feed, self.app = FakeFeed(), FakeOpenAlgo()
        self.service: Service | None = None
        self.task: asyncio.Task | None = None
        self.db = folder / "openalgo.db"
        if rows is not None and not self.db.exists():
            make_master(self.db, rows)

    async def __aenter__(self) -> Ring:
        await self.feed.start()
        await self.app.start()
        try:
            await self.start()
        except BaseException:
            await self.__aexit__()
            raise
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.stop()
        await self.app.close()
        await self.feed.close()

    async def start(self, **settings: Any) -> None:
        """The service, until its API answers; with the feed up, until it follows its instruments."""
        made = Settings(
            enabled=self.enabled, http_port=0, state_dir=self.folder / "state",
            openalgo_url=self.app.url, feed_url=self.feed.url, feed_zmq=self.feed.zmq,
            openalgo_db=self.db, holidays_file=self.folder / "none.txt",
            extra_days_file=self.folder / "none-extra.txt",
            deployed_tag_file=self.folder / "tag", **settings,
        )  # fmt: skip
        self.service = Service(made, KEYS, clock=lambda: self.now, beat_s=0.01)
        self.task = asyncio.create_task(self.service.run())
        await until(lambda: self.service.api.port is not None or self.task.done())
        if self.enabled and self.service.off_reason is None:
            await self.connect()

    async def connect(self) -> None:
        """The bus reaches the service and the feed says it is connected."""
        engine = self.service.engine

        async def heard() -> None:
            while not engine.live:
                await self.feed.health()
                await asyncio.sleep(0.01)

        await asyncio.wait_for(heard(), 5)
        await until(lambda: self.service.feed.topics == set(engine.keys()))
        if engine.keys():  # the claim is put and the pictures that stand were asked for
            await until(lambda: any(call[1].startswith("/snapshot") for call in self.feed.calls))

    async def stop(self) -> None:
        if self.task is not None:
            self.service.stop("test")
            await asyncio.wait_for(self.task, 10)
            self.task = None
            self.feed.calls.clear()

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    async def send(self, key: str, frame: dict[str, Any]) -> None:
        """One picture, taken by the service. Its clock moves to it, with the feed heard until then."""
        self.now = max(self.now, frame["ts_recv"])
        self.service.engine.heard_ms = self.now
        count = self.service.engine.tracks[key].count
        await self.feed.send(key, frame)
        await until(lambda: count.at == frame["ts_recv"])

    async def ask(self, op: str, args: dict[str, Any] | None = None, *, key: Any = None,
                  principal: str = "owner", path: str | None = None) -> dict[str, Any]:  # fmt: skip
        """One sealed request, as OpenAlgo's bridge makes it."""
        body = seal(key or KEYS["api"], op, principal=principal, args=args or {})
        async with httpx.AsyncClient(trust_env=False) as client:
            answer = await client.post(
                f"http://127.0.0.1:{self.service.api.port}/v1/{path or op}", content=body
            )
        return {"http": answer.status_code, **answer.json()}

    async def data(self, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        said = await self.ask(op, args)
        assert said["status"] == "success", said
        return said["data"]
