"""The server watch on the real ``sudarshan-feed`` (M5.20): its claims API with a client key, its
quota, its ZMQ bus and its health, over a fake Upstox socket that sends Upstox's own protobuf. The
other tests fake the feed; this one holds the two services' shapes together.
"""

from __future__ import annotations

import asyncio
import secrets

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket import service as service_module
from sudarshan.bracket.tests.bracket_ring import Ring, now_ms, until
from sudarshan.feed import service as feed_service
from sudarshan.feed.client_auth import auth_headers
from sudarshan.feed.config import Settings as FeedSettings
from sudarshan.feed.protocol import pb2
from sudarshan.feed.service import FeedService
from sudarshan.feed.subscriptions import QUOTAS
from sudarshan.feed.tests import feed_fakes

KEY, LONGER = "NSE_FO|1001", "NSE_FO|10017"


class RealFeed:
    """The real feed service, held by a ``Ring`` in place of its fake one."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path / "feed"
        self.tmp.mkdir()
        self.upstox = feed_fakes.FakeUpstox()

    async def start(self) -> None:
        await self.upstox.__aenter__()
        (self.tmp / "token").write_text(feed_fakes.TOKEN + "\n")
        (self.tmp / "keys.txt").write_text("ltpc NSE_INDEX|Nifty 50\n")
        await self.run()

    async def run(self) -> None:
        self.service = FeedService(FeedSettings.from_env({
            "SUDARSHAN_UPSTOX_TOKEN_FILE": str(self.tmp / "token"),
            "SUDARSHAN_FEED_KEYS": str(self.tmp / "keys.txt"),
            "SUDARSHAN_FEED_STATE_DIR": str(self.tmp / "state"),
            "SUDARSHAN_NSE_HOLIDAYS_FILE": str(self.tmp / "none.txt"),
            "SUDARSHAN_NSE_EXTRA_DAYS_FILE": str(self.tmp / "none-extra.txt"),
            "SUDARSHAN_UPSTOX_API_BASE": self.upstox.api_base,
            "SUDARSHAN_FEED_HTTP_PORT": getattr(self, "http_port", "0"),
            "SUDARSHAN_FEED_ZMQ_PORT": getattr(self, "zmq_port", "0"),
            "SUDARSHAN_FEED_ALWAYS_ON": "1",
            "SUDARSHAN_FEED_CLIENTS_DIR": str(self.tmp / "clients"),
            "SUDARSHAN_DEPLOYED_TAG_FILE": str(self.tmp / "tag"),
        }))  # fmt: skip
        self.task = asyncio.create_task(self.service.run())
        await until(lambda: self.service.http is not None and self.service.pub is not None)
        self.zmq, self.url = self.service.pub.endpoint, f"http://127.0.0.1:{self.service.http_port}"
        self.http_port, self.zmq_port = str(self.service.http_port), self.zmq.rsplit(":", 1)[1]
        await until(lambda: self.service.health()["subscriptions_live"], 15)

    async def stop(self) -> None:
        self.service.stop("the test")
        await asyncio.wait_for(self.task, 15)

    async def restart(self) -> None:
        await self.stop()
        await self.run()

    async def health(self, live) -> None:
        return None  # the real one says it itself

    def subscribed(self) -> set[str]:
        return {key for socket in self.upstox.requests[-1:] for sent in socket
                if sent["method"] in ("sub", "change_mode")
                for key in sent["data"]["instrumentKeys"]}  # fmt: skip

    async def price(self, key: str, ltp: float, ltt="now") -> None:
        at = now_ms() if ltt == "now" else ltt
        tick = pb2.Feed(ltpc=pb2.LTPC(ltp=ltp, ltt=at, ltq=65, cp=100.0))
        await self.upstox.sockets[-1].send(feed_fakes.response({key: tick}))

    async def close(self) -> None:
        await self.stop()
        await self.upstox.__aexit__()


@pytest.fixture
def ring(tmp_path, monkeypatch):
    """A Ring over the real feed, with the key files the deploy makes: this client's, another's and
    OpenAlgo's own, which is the one that closes the feed's reads (v0.26.0)."""
    clients = tmp_path / "feed" / "clients"
    monkeypatch.setenv("SUDARSHAN_FEED_CLIENTS_DIR", str(clients))
    monkeypatch.setattr(feed_service, "HEALTH_EVERY_S", 0.1)
    monkeypatch.setattr(feed_service, "BACKOFF_BASE_S", 0.05)
    monkeypatch.setattr(service_module, "BEAT_S", 0.05)
    made = Ring(tmp_path)
    made.feed = RealFeed(tmp_path)
    clients.mkdir()
    for name in (c.FEED_CLIENT, "sudarshan-alerts", "sudarshan-app"):
        (clients / name).write_text(secrets.token_urlsafe(32) + "\n")
        (clients / name).chmod(0o640)
    return made


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 90))


def test_w1_a_claim_at_the_real_feed_brings_its_prices_and_the_stop_goes(ring):
    async def case():
        async with ring:
            await ring.start()
            await ring.set(stop=90)
            await until(lambda: KEY in ring.feed.subscribed(), 10)
            claims = ring.feed.service.subs.claims
            assert claims[c.FEED_CLIENT]["keys"] == {KEY: "ltpc"}
            assert QUOTAS[c.FEED_CLIENT] >= c.MAX_OPEN, "every watched position fits the quota"
            await ring.watching()
            await ring.feed.price(LONGER, 10)  # another contract whose key begins the same
            await ring.feed.price(KEY, 80, ltt=now_ms() - 26 * 3_600_000)  # yesterday's last price
            await ring.feed.price(KEY, 95)
            await asyncio.sleep(0.4)
            assert ring.books.exits == []
            await ring.feed.price(KEY, 89.5)
            await until(lambda: ring.books.exits, 10)
            assert (ring.books.exits[0]["leg"], ring.books.exits[0]["price"]) == ("stop", 89.5)
            await until(lambda: c.FEED_CLIENT not in ring.feed.service.subs.claims, 10)

    run(case())


def test_w2_the_price_that_stands_at_the_real_feed_is_read_when_the_watch_is_set(ring):
    """An option that rarely trades: its last trade came before the watch, and none comes after."""

    async def case():
        async with ring:
            await ring.start()
            claimed = await ring.client.put(
                f"{ring.feed.url}/claims/sudarshan-alerts", json={"keys": {KEY: "ltpc"}},
                headers=auth_headers("sudarshan-alerts"),
            )  # fmt: skip
            assert claimed.status_code == 200, claimed.text
            await until(lambda: KEY in ring.feed.subscribed(), 10)
            await ring.feed.price(KEY, 95)
            await until(lambda: KEY in ring.feed.service.store.ticks, 10)
            await ring.set(stop=90)
            engine = ring.service.engine
            await until(lambda: [engine.code(w) for w in engine.open.values()] == ["watching"], 10)
            assert [w.price for w in engine.open.values()] == [95], "read, not sent"

    run(case())


def test_e71_a_price_the_feed_kept_from_before_never_fires_a_new_watch(ring):
    """The same contract traded twice a day: the first watch's target went at 121, nobody followed
    the contract for a while, and the second trade's watch is set with the market at 100. The feed
    still keeps the 121, a price of today's session: the second watch waits for a price of its own.
    """

    async def case():
        async with ring:
            await ring.start()
            await ring.set(target=120)
            await until(lambda: KEY in ring.feed.subscribed(), 10)
            await ring.feed.price(KEY, 121)
            await until(lambda: ring.books.exits, 10)
            await until(lambda: c.FEED_CLIENT not in ring.feed.service.subs.claims, 10)
            assert ring.feed.service.store.ticks[KEY]["ltp"] == 121, "kept, as it has to be"
            ring.books.held, ring.books.price = 65, 100  # bought again
            asked = len(ring.feed.upstox.requests[-1])
            await ring.set(target=120)
            await until(lambda: len(ring.feed.upstox.requests[-1]) > asked, 10)
            engine = ring.service.engine
            await until(lambda: engine.keys() and not engine.keys_changed.is_set(), 10)
            await asyncio.sleep(0.5)
            assert len(ring.books.exits) == 1, "fired on the price of the trade before"
            assert [w.price for w in engine.open.values()] == [None]
            await ring.feed.price(KEY, 100)  # Upstox says the price that stands on a subscribe
            await until(lambda: [w.price for w in engine.open.values()] == [100], 10)
            await asyncio.sleep(0.2)
            assert len(ring.books.exits) == 1
            await ring.feed.price(KEY, 120.5)
            await until(lambda: len(ring.books.exits) == 2, 10)
            assert (ring.books.exits[1]["leg"], ring.books.exits[1]["price"]) == ("target", 120.5)

    run(case())


def test_w1_the_real_feed_restarting_is_said_and_the_claim_comes_back(ring):
    async def case():
        async with ring:
            await ring.start()
            await ring.set(stop=90)
            await ring.watching()
            await ring.feed.stop()
            engine = ring.service.engine
            engine.feed_heard -= 60  # a minute without a word from it
            shown = (await ring.state())["watches"][0]["status"]
            assert shown["code"] == "feed_down" and "not connected" in shown["text"]
            await ring.feed.run()
            await until(lambda: KEY in ring.feed.subscribed(), 15)
            assert (await ring.watching())["status"]["code"] == "watching"

    run(case())


def test_w7_the_real_feed_refusing_the_claim_is_said(ring, tmp_path):
    async def case():
        async with ring:
            (tmp_path / "feed" / "clients" / c.FEED_CLIENT).write_text("not a key\n")
            await ring.start()
            await ring.set(stop=90)
            await until(lambda: ring.service.engine.claim_refused, 10)
            shown = (await ring.state())["watches"][0]["status"]
            assert shown["code"] == "claim" and "did not take this contract" in shown["text"]

    run(case())
