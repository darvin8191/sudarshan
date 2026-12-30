"""The service's neighbours on this machine, faked on loopback ports, and one running service.

``FakeFeed`` is sudarshan-feed (its ZMQ bus and its claims API), ``FakeOpenAlgo`` the sealed
internal routes over a ``bracket_world.Books``, ``FakeProxy`` OpenAlgo's WebSocket proxy. ``Ring``
starts the real ``service.Service`` against them and talks to it as OpenAlgo's bridge does: one
sealed request to its own API. Nothing leaves 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import time
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import httpx
import zmq
import zmq.asyncio
from websockets.asyncio.server import serve

from sudarshan.autologin.handoff import HandoffRejected, NonceBook, open_sealed, seal
from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c
from sudarshan.bracket.config import Settings
from sudarshan.bracket.service import Service, keys_for
from sudarshan.bracket.tests.bracket_world import Books

PEPPER = os.environ["API_KEY_PEPPER"]
KEYS = keys_for(PEPPER)
HOUR_MS = 3_600_000


def now_ms() -> int:
    return int(time.time() * 1000)


def open_now() -> dict[str, Any]:
    """Trading hours that are on at this moment, whatever the time of the test's run."""
    now = now_ms()
    return {"day": datetime.now(IST).date().isoformat(), "start_ms": now - HOUR_MS,
            "end_ms": now + HOUR_MS, "next_start_ms": now + 20 * HOUR_MS, "last": False,
            "stopped": False}  # fmt: skip


async def until(what: Any, within: float = 5.0) -> None:
    """Wait until ``what()`` is true; fails naming it when it never is."""
    end = time.monotonic() + within
    while not what():
        if time.monotonic() > end:
            raise AssertionError(f"never happened within {within} s: {what}")
        await asyncio.sleep(0.01)


class LocalHttp:
    """A tiny HTTP server on 127.0.0.1: ``answer(method, path, headers, body)`` -> (status, body),
    or None to drop the connection without an answer."""

    def __init__(self, answer: Any):
        self.answer = answer
        self.server: asyncio.Server | None = None
        self.busy: set[asyncio.Task] = set()

    async def start(self) -> str:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        return f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"

    async def _serve(self, reader: Any, writer: Any) -> None:
        self.busy.add(asyncio.current_task())
        asyncio.current_task().add_done_callback(self.busy.discard)
        try:
            await self._one(reader, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()  # also when the test drops a request that is still being answered

    async def _one(self, reader: Any, writer: Any) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        method, path, _ = head[0].split(" ")
        headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in head[1:])}
        body = await reader.readexactly(int(headers.get("content-length") or 0))
        found = await self.answer(method, path, headers, body)
        if found is None:
            return
        status, said = found
        data = said if isinstance(said, bytes) else json.dumps(said).encode()
        writer.write(f"HTTP/1.1 {status} X\r\nContent-Length: {len(data)}\r\n"
                     "Connection: close\r\n\r\n".encode() + data)  # fmt: skip
        await writer.drain()

    async def close(self) -> None:
        """A request still being answered is dropped, as when the program behind it dies."""
        self.server.close()
        for task in list(self.busy):
            task.cancel()
        await asyncio.gather(*self.busy, return_exceptions=True)
        await self.server.wait_closed()


class FakeFeed:
    """sudarshan-feed: ticks and health on a PUB socket, claims and the snapshot over HTTP."""

    def __init__(self) -> None:
        self.http = LocalHttp(self._answer)
        self.calls: list[tuple[str, str]] = []
        self.claims: dict[str, dict[str, str]] = {}
        self.refuses: tuple[int, dict] | None = None
        self.stands: dict[str, dict] = {}  # the snapshot
        self.key: str | None = None  # this client's key, when the feed asks for one
        self.started_at = "2026-12-23T08:30:00"

    async def start(self) -> None:
        self.url = await self.http.start()
        self.ctx = zmq.asyncio.Context()
        self.pub = self.ctx.socket(zmq.PUB)
        self.pub.setsockopt(zmq.LINGER, 0)
        self.zmq = f"tcp://127.0.0.1:{self.pub.bind_to_random_port('tcp://127.0.0.1')}"

    async def _answer(self, method: str, path: str, headers: dict, body: bytes) -> Any:
        self.calls.append((method, path))
        if self.key and headers.get("authorization") != f"Bearer {self.key}":
            return 401, {"error": "no valid client key"}  # a price is refused too (v0.26.0)
        if path.startswith("/snapshot"):  # E71: each a price that stands now, unless it says not
            return 200, {"ticks": {key: {"current": True} | tick if isinstance(tick, dict) else tick
                                   for key, tick in self.stands.items()}}  # fmt: skip
        if self.refuses is not None:
            return self.refuses
        name = path.removeprefix("/claims/")
        if method == "DELETE":
            return (204, b"") if self.claims.pop(name, None) is not None else (404, {})
        self.claims[name] = json.loads(body)["keys"]
        return 200, {}

    async def health(self, live: Any = True, age: Any = 0.2) -> None:
        doc = {"subscriptions_live": live, "last_message_age_s": age, "started_at": self.started_at}
        await self.pub.send_multipart([b"__health__", json.dumps(doc).encode()])

    async def price(self, key: str, ltp: Any, ltt: Any = "now") -> None:
        doc = {"ltp": ltp, "ltt": now_ms() if ltt == "now" else ltt}
        await self.pub.send_multipart([key.encode(), json.dumps(doc).encode()])

    async def close(self) -> None:
        await self.http.close()
        self.pub.close(0)
        self.ctx.term()


class FakeOpenAlgo:
    """The sealed internal routes over what ``books`` says; and how a request may go wrong."""

    def __init__(self, books: Books):
        self.books, self.nonces = books, NonceBook(1000)
        self.http = LocalHttp(self._answer)
        self.asked: list[str] = []
        self.wrong: Any = None  # "drop", or a (status, body) to answer with

    async def start(self) -> None:
        self.url = await self.http.start()

    async def _answer(self, method: str, path: str, headers: dict, body: bytes) -> Any:
        op = path.removeprefix(c.INTERNAL_PREFIX + "/")
        try:
            message = open_sealed(KEYS["internal"], body, op=op, seen=self.nonces)
        except HandoffRejected:
            return 403, {}
        self.asked.append(op)
        if self.wrong is not None:
            return None if self.wrong == "drop" else self.wrong
        if op == "ready":
            said = await self.books.ready()
        elif op == "look":
            said = await self.books.look(message["book"], message["positions"])
        else:
            ask = message["position"]
            said = await self.books.exit(
                SimpleNamespace(side=ask["side"], book=message["book"]),
                SimpleNamespace(leg=message["leg"], level=None, price=message["price"],
                                quantity=message["quantity"]),
            )  # fmt: skip
        return 200, {"status": "success", "data": said}

    async def close(self) -> None:
        await self.http.close()


class FakeProxy:
    """OpenAlgo's WebSocket proxy as an order-stream client meets it."""

    def __init__(self) -> None:
        self.heard: list[dict] = []
        self.auth: dict[str, Any] = {"type": "auth", "status": "success"}
        self.ack: dict[str, Any] = {"type": "subscribe_orders", "status": "success"}
        self.clients: set[Any] = set()

    async def start(self) -> None:
        self.server = await serve(self._client, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{next(iter(self.server.sockets)).getsockname()[1]}"

    async def _client(self, ws: Any) -> None:
        self.clients.add(ws)
        try:
            async for raw in ws:
                message = json.loads(raw)
                self.heard.append(message)
                await ws.send(json.dumps(
                    self.auth if message["action"] == "authenticate" else self.ack
                ))  # fmt: skip
        finally:
            self.clients.discard(ws)

    async def order(self, **fields: Any) -> None:
        for ws in list(self.clients):
            await ws.send(json.dumps({"type": "order_update", "mode": "live", **fields}))

    async def drop(self) -> None:
        for ws in list(self.clients):
            await ws.close()

    async def close(self) -> None:
        self.server.close()
        await self.server.wait_closed()


class Ring:
    """Everything the service talks to, and the service itself, started and stopped at will."""

    def __init__(self, tmp_path: Any, books: Books | None = None, **settings: Any):
        self.tmp, self.settings = tmp_path, settings
        self.books = books or Books()
        self.books.session = open_now()
        self.feed, self.openalgo, self.proxy = FakeFeed(), FakeOpenAlgo(self.books), FakeProxy()
        self.told: list[str] = []
        self.service: Service | None = None
        self.task: asyncio.Task | None = None
        self.pulse: asyncio.Task | None = None
        self.live = True

    async def __aenter__(self) -> Ring:
        for part in (self.feed, self.openalgo, self.proxy):
            await part.start()
        self.client = httpx.AsyncClient(trust_env=False)
        self.pulse = asyncio.create_task(self._pulse())
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.stop()
        self.pulse.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.pulse
        await self.client.aclose()
        for part in (self.proxy, self.openalgo, self.feed):
            await part.close()

    async def _pulse(self) -> None:
        """The feed's health frames, quicker than its own five seconds."""
        while True:
            if self.live is not None:
                await self.feed.health(self.live)
            await asyncio.sleep(0.05)

    async def _send(self, text: str) -> str:
        self.told.append(text)
        return "sent"

    async def start(self, stage: str = "on", **more: Any) -> Service:
        settings = Settings(
            stage=stage, http_port=0, state_dir=self.tmp / "state", openalgo_url=self.openalgo.url,
            proxy_url=self.proxy.url, feed_url=self.feed.url, feed_zmq=self.feed.zmq,
            **{**self.settings, **more},
        )  # fmt: skip
        self.service = Service(
            settings, KEYS, send=self._send,
            read_owner=lambda: SimpleNamespace(api_key="a made-up key"), port_retry_s=0.05,
        )  # fmt: skip
        self.task = asyncio.create_task(self.service.run())
        await until(lambda: self.service.api.port or self.service.state == "port_taken")
        return self.service

    async def stop(self) -> None:
        if self.task is not None:
            self.service.stop("the test ended")
            await self.task
            self.task = None

    async def crash(self) -> None:
        """The process is gone without a word: no answer is waited for and nothing is written."""
        engine = self.service.engine

        async def gone(grace_s: float) -> None:
            for task in list(engine._tasks):
                task.cancel()
            await asyncio.gather(*engine._tasks, return_exceptions=True)

        engine.finish = gone
        await self.stop()

    async def ask(self, op: str, *, blob: bytes | None = None, **args: Any) -> httpx.Response:
        body = blob or seal(KEYS["api"], op, principal=c.API_PRINCIPAL, args=args)
        return await self.client.post(
            f"http://127.0.0.1:{self.service.api.port}{c.OPS_PREFIX}{op}", content=body
        )

    async def state(self) -> dict[str, Any]:
        return (await self.ask("state")).json()["data"]

    async def set(self, **asked: Any) -> dict[str, Any]:
        answer = (await self.ask("set", facts=self.books.facts(), asked=asked)).json()
        assert answer["status"] == "success", answer
        return answer["data"]

    async def watching(self) -> dict[str, Any]:
        """The one watch, once the server says it watches (a price has come)."""
        key = self.books.key
        end = time.monotonic() + 8
        while time.monotonic() < end:
            await self.feed.price(key, self.books.price)
            found = (await self.state())["watches"]
            if found and found[0]["status"]["ok"]:
                return found[0]
            await asyncio.sleep(0.05)
        raise AssertionError(f"never watching: {found}")

    async def health(self) -> dict[str, Any]:
        url = f"http://127.0.0.1:{self.service.api.port}{c.HEALTH_PATH}"
        return (await self.client.get(url)).json()
