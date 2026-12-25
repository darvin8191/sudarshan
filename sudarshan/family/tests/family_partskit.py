"""A running family service for the parts' tests (v0.26.0): empty books from a fake portfolio,
OpenAlgo's sealed doors faked (``family_planekit.FakeOpenAlgo``), and the price feed faked too or
at a port nothing listens on. Every server binds an ephemeral port on 127.0.0.1.

``switch`` is what the owner's page does: the switch goes to the service's admin door, and once the
service confirms it OpenAlgo's note has it too, as the real bridge writes it.
"""

from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from family_net import ask, fast_hasher, keys, running, sealed, settings
from family_planekit import (
    MONDAY,
    VIEWER,
    Clock,
    FakeFeed,
    FakeOpenAlgo,
    FakePortfolio,
    books_answer,
    ist,
    signed_in,
)
from websockets.asyncio.client import connect

from sudarshan.family import contract
from sudarshan.family.books import PlaneKeys
from sudarshan.family.service import FamilyService

CSRF = "t" * 43


def dead_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def until(check, seconds: float = 5.0) -> None:
    async with asyncio.timeout(seconds):
        while not check():
            await asyncio.sleep(0.01)


async def next_of(sock: Any, kind: str, seconds: float = 5.0, where: Any = None) -> dict:
    """The next message of ``kind`` a phone's socket is sent (``where``: and that passes it)."""
    async with asyncio.timeout(seconds):
        while True:
            message = json.loads(await sock.recv())
            if message.get("type") == kind and (where is None or where(message)):
                return message


class PartsWorld:
    def __init__(self, root: Path, *, feed: bool = False, books: dict | None = None,
                 at: int | None = None, **more: Any):  # fmt: skip
        self.root, self.more = root, more
        self.clock = Clock(ist(MONDAY, 10) if at is None else at)
        self.feed = FakeFeed() if feed else None
        self.books = books or {}

    async def __aenter__(self) -> PartsWorld:
        portfolio_key, internal_key = Fernet(Fernet.generate_key()), Fernet(Fernet.generate_key())
        self.portfolio = FakePortfolio(portfolio_key, books_answer(self.books, self.clock))
        self.openalgo = FakeOpenAlgo(internal_key)
        purl, ourl = await self.portfolio.start(), await self.openalgo.start()
        if self.feed is not None:
            feed_url, feed_zmq = await self.feed.start()
        else:
            port = dead_port()
            feed_url, feed_zmq = f"http://127.0.0.1:{port}", f"tcp://127.0.0.1:{port}"
        made = settings(self.root, portfolio_url=purl, openalgo_url=ourl, feed_url=feed_url,
                        feed_zmq=feed_zmq, **self.more)  # fmt: skip
        self.service = FamilyService(made, keys(), hasher=fast_hasher(), clock=self.clock, jobs={},
                                     data_plane=PlaneKeys(portfolio_key, internal_key))  # fmt: skip
        self._running = running(self.service)
        await self._running.__aenter__()
        self.port = self.service.listener.port
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._running.__aexit__(*exc)
        finally:
            await self.openalgo.close()
            await self.portfolio.close()
            if self.feed is not None:
                await self.feed.close()

    @property
    def plane(self) -> Any:
        return self.service.plane

    async def member(self, privacy: dict | None = None, role: str = "viewer") -> tuple[int, str]:
        """An active member signed in on a phone: their id and the phone's Cookie header."""
        row, cookie = await signed_in(self.service, privacy or VIEWER, self.clock(), role=role)
        return row["id"], cookie

    # ---- the owner ----
    async def admin(self, op: str, **fields: Any) -> tuple[int, dict]:
        status, _, answer = await ask(self.port, "POST", f"{contract.ADMIN_PREFIX}{op}",
                                      body=sealed(self.service.keys.admin, op, **fields))  # fmt: skip
        return status, answer

    async def switch(self, member_id: int, kind: str, ref: str, level: str = "view",
                     **more: Any) -> dict:  # fmt: skip
        status, answer = await self.admin("share_set", kind=kind, ref=ref, level=level,
                                          member_id=member_id, **more)  # fmt: skip
        assert status == 200, answer
        self.openalgo.switched[(member_id, kind, ref)] = level
        return answer["data"]

    async def switch_off(self, share: dict) -> None:
        self.openalgo.switched.pop((share["member_id"], share["kind"], share["ref"]), None)
        status, answer = await self.admin("share_remove", id=share["id"], version=share["version"])
        assert status == 200, answer

    # ---- a phone ----
    async def get(self, path: str, cookie: str) -> tuple[int, dict]:
        status, _, answer = await ask(self.port, "GET", f"{contract.VIEWER_PREFIX}{path}",
                                      headers={"Cookie": cookie})  # fmt: skip
        return status, answer

    async def post(
        self, path: str, cookie: str, csrf: bool = True, **body: Any
    ) -> tuple[int, dict]:
        headers = {"Cookie": f"{cookie}; {contract.CSRF_COOKIE}={CSRF}",
                   "Content-Type": "application/json"}  # fmt: skip
        if csrf:
            headers[contract.CSRF_HEADER] = CSRF
        status, _, answer = await ask(self.port, "POST", f"{contract.VIEWER_PREFIX}{path}",
                                      body=json.dumps(body).encode(), headers=headers)  # fmt: skip
        return status, answer

    async def phone(self, cookie: str) -> Any:
        """The phone's socket, open and authenticated."""
        sock = await connect(f"ws://127.0.0.1:{self.port}{contract.WS_PATH}",
                             additional_headers={"Cookie": cookie})  # fmt: skip
        await sock.send(json.dumps({"action": "authenticate", "family": True}))
        assert (await next_of(sock, "auth"))["status"] == "success"
        return sock

    @staticmethod
    async def follow(sock: Any, *pairs: tuple[str, str]) -> None:
        await sock.send(json.dumps({"action": "subscribe", "symbols": [
            {"symbol": s, "exchange": e} for s, e in pairs]}))  # fmt: skip
