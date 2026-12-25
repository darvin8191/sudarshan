"""The server watch's lines to its neighbours, one at a time: what a failed request means, what a
frame may and may not do, and who may talk to the service (M5.20)."""

from __future__ import annotations

import asyncio
import json
import secrets
import socket
from types import SimpleNamespace

import httpx
import pytest

from sudarshan.alerts import loopback
from sudarshan.autologin.handoff import seal
from sudarshan.bracket import contract as c
from sudarshan.bracket import feed as feed_module
from sudarshan.bracket import gateway as gateway_module
from sudarshan.bracket import orders as orders_module
from sudarshan.bracket import telling
from sudarshan.bracket.api import BracketApi
from sudarshan.bracket.feed import FeedLink, release_claim
from sudarshan.bracket.gateway import Gateway
from sudarshan.bracket.orders import OrderStream, matters
from sudarshan.bracket.record import Claim, Record
from sudarshan.bracket.telling import Teller
from sudarshan.bracket.tests.bracket_ring import KEYS, FakeFeed, FakeProxy, LocalHttp, until
from sudarshan.bracket.words import REFUSALS

RECORD = Record("live", "NFO", "NIFTY29DEC2625900CE", "NRML", "long", "NSE_FO|1001", 65, 0.05, 65,
                110.0, stop=90.0)  # fmt: skip
CLAIM = Claim("stop", 90.0, 89.5, 65, 1, "token", held=65)
SENT = {"status": "success", "data": {"outcome": c.SENT, "quantity": 65}}


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 30))


# ---- what a failed exit request means ------------------------------------------------------------
@pytest.mark.parametrize(("answer", "exit_reads", "look_reads"), [
    ((200, SENT), c.SENT, c.SENT),
    ((403, {}), c.UNREACHABLE, c.UNREACHABLE),  # refused at the door: nothing was read or sent
    ((429, {}), c.UNREACHABLE, c.UNREACHABLE),
    ((400, {}), c.UNREACHABLE, c.UNREACHABLE),
    ((500, {}), c.UNCONFIRMED, c.UNREACHABLE),  # it took the request, then failed: nobody can say
    ((503, {"status": "error"}), c.UNCONFIRMED, c.UNREACHABLE),
    ((502, b"<html>bad gateway</html>"), c.UNCONFIRMED, c.UNREACHABLE),
    ((200, b"<html>not ours</html>"), c.UNCONFIRMED, c.UNREACHABLE),
    ((200, {"status": "success", "data": {}}), c.UNCONFIRMED, c.UNREACHABLE),
    ((302, {}), c.UNCONFIRMED, c.UNREACHABLE),
    (None, c.UNCONFIRMED, c.UNREACHABLE),  # the connection closed without an answer
])  # fmt: skip
def test_l9_only_a_request_that_surely_never_went_reads_as_not_sent(answer, exit_reads, look_reads):
    async def case():
        asked = []

        async def reply(method, path, headers, body):
            asked.append(path)
            return answer

        app = LocalHttp(reply)
        gateway = Gateway(await app.start(), KEYS["internal"])
        try:
            assert (await gateway.exit(RECORD, CLAIM))["outcome"] == exit_reads
            assert asked == [f"{c.INTERNAL_PREFIX}/exit"], "asked once, whatever came back"
            assert (await gateway.look("live", [RECORD]))["outcome"] == look_reads
        finally:
            await gateway.aclose()
            await app.close()

    run(case())


def test_l9_an_exit_not_answered_in_time_is_not_confirmed(monkeypatch):
    monkeypatch.setattr(gateway_module, "EXIT_TIMEOUT_S", 0.2)

    async def case():
        async def never(*args):
            await asyncio.sleep(30)

        app = LocalHttp(never)
        gateway = Gateway(await app.start(), KEYS["internal"])
        try:
            assert (await gateway.exit(RECORD, CLAIM))["outcome"] == c.UNCONFIRMED
        finally:
            await gateway.aclose()
            await app.close()

    run(case())


def test_w4_nobody_there_or_another_program_there_is_sent_nothing(monkeypatch):
    async def case():
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        gateway = Gateway(f"http://127.0.0.1:{port}", KEYS["internal"])
        app = LocalHttp(None)
        held = Gateway(await app.start(), KEYS["internal"])
        try:
            assert await gateway.exit(RECORD, CLAIM) == {"outcome": c.UNREACHABLE}
            real = loopback.refusal
            monkeypatch.setattr(loopback, "refusal", lambda url: "held by another user's program")
            assert await held.exit(RECORD, CLAIM) == {"outcome": c.UNREACHABLE}
            monkeypatch.setattr(loopback, "refusal", real)
        finally:
            await gateway.aclose()
            await held.aclose()
            await app.close()

    run(case())


# ---- prices --------------------------------------------------------------------------------------
class Ear:
    """An engine that only remembers what the feed's link told it."""

    def __init__(self, *keys: str):
        self.wanted = frozenset(keys)
        self.keys_changed = asyncio.Event()
        self.prices, self.feeds, self.claims = [], [], []

    def keys(self):
        return self.wanted

    def on_price(self, key, price, at_ms):
        self.prices.append((key, price, at_ms))

    def on_feed(self, live, age):
        self.feeds.append((live, age))

    def on_claims(self, keys, refused=False):
        self.claims.append((frozenset(keys), refused))


def linked(case):
    """Run ``case(feed, ear, link)`` with a fake feed and the real link to it."""

    async def whole():
        feed = FakeFeed()
        await feed.start()
        ear = Ear("NSE_FO|1001")
        link = FeedLink(feed.zmq, feed.url, ear)
        try:
            await case(feed, ear, link)
        finally:
            await link.aclose()
            await feed.close()

    run(whole())


def test_a_frame_is_judged_by_its_whole_topic_and_carries_its_trade_time():
    async def case(feed, ear, link):
        link.follow(ear.keys())
        frame = lambda topic, doc: link._frame([topic.encode(), json.dumps(doc).encode()])  # noqa: E731
        frame("NSE_FO|1001", {"ltp": 90, "ltt": 5})
        frame("NSE_FO|10017", {"ltp": 1, "ltt": 5})  # ZMQ matches by prefix; this is not ours
        frame("NSE_FO|1001", {"ltp": 91})  # no trade time: handed on without one
        frame("NSE_FO|1001", [1, 2])
        link._frame([b"NSE_FO|1001"])
        link._frame([b"NSE_FO|1001", b"not json"])
        link._frame([b"\xff\xfe", b"{}"])
        assert ear.prices == [("NSE_FO|1001", 90, 5), ("NSE_FO|1001", 91, None)]

    linked(case)


def test_w1_the_feeds_own_health_says_whether_it_is_connected():
    async def case(feed, ear, link):
        for doc, heard in (
            ({"subscriptions_live": True, "last_message_age_s": 1.5}, (True, 1.5)),
            ({"subscriptions_live": False, "last_message_age_s": None}, (False, None)),
            ({"subscriptions_live": "yes"}, (False, None)),  # only a plain true is a yes
            ({"last_message_age_s": True}, (False, None)),
        ):
            link.health(doc)
            assert ear.feeds[-1] == heard

    linked(case)


def test_the_claim_is_put_read_back_and_put_again_after_the_feed_restarted(monkeypatch):
    async def case(feed, ear, link):
        feed.stands = {"NSE_FO|1001": {"ltp": 95, "ltt": 7}, "NSE_FO|9": "odd"}
        jobs = [asyncio.create_task(link.run_claims()), asyncio.create_task(link.run_ticks())]
        try:
            ear.keys_changed.set()
            await until(lambda: ear.claims)
            assert feed.claims == {c.FEED_CLIENT: {"NSE_FO|1001": "ltpc"}}
            await until(lambda: ear.prices == [("NSE_FO|1001", 95, 7)])  # the one that stands now
            await until(lambda: _beats(feed, ear))
            feed.claims.clear()
            feed.started_at = "2026-12-23T11:00:00"  # it restarted and forgot every claim
            await feed.health()
            await until(lambda: feed.claims)
            ear.wanted = frozenset()
            ear.keys_changed.set()
            await until(lambda: not feed.claims)
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)

    def _beats(feed, ear):
        asyncio.ensure_future(feed.health())
        return ear.feeds

    linked(case)


def test_the_claim_and_the_price_that_stands_are_both_asked_with_this_clients_key(
    monkeypatch, tmp_path
):
    """Since v0.26.0 the feed says no price to a client that shows no key: an option that rarely
    trades would have none here until its next trade."""
    monkeypatch.setenv("SUDARSHAN_FEED_CLIENTS_DIR", str(tmp_path))

    async def case(feed, ear, link):
        feed.key = secrets.token_urlsafe(32)
        feed.stands = {"NSE_FO|1001": {"ltp": 95, "ltt": 7}}
        assert await link.claim() is False and ear.claims == [(frozenset(), True)]
        (tmp_path / c.FEED_CLIENT).write_text(feed.key + "\n")
        assert await link.claim() is True
        assert ear.prices == [("NSE_FO|1001", 95, 7)]
        assert await release_claim(feed.url) is True and feed.claims == {}

    linked(case)


def test_w7_a_claim_the_feed_refuses_is_said_and_asked_again(monkeypatch):
    monkeypatch.setattr(feed_module, "RETRY_S", (0.05,))

    async def case(feed, ear, link):
        for status in (400, 401, 409):
            feed.refuses = (status, {"error": "over the quota"})
            ear.claims.clear()
            assert await link.claim() is False
            assert ear.claims == [(frozenset(), True)]
        feed.refuses = (500, {})  # the feed is ill, not unwilling: nothing is concluded
        ear.claims.clear()
        assert await link.claim() is False and ear.claims == []
        job = asyncio.create_task(link.run_claims())
        try:
            ear.keys_changed.set()
            await until(lambda: len([m for m, _ in feed.calls if m == "PUT"]) >= 6)
            feed.refuses = None
            await until(lambda: ear.claims and ear.claims[-1] == (ear.keys(), False))
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    linked(case)


def test_the_claim_is_let_go_while_the_watch_is_off(monkeypatch):
    monkeypatch.setattr(feed_module, "RETRY_S", (0.01, 0.01))

    async def case(feed, ear, link):
        feed.claims[c.FEED_CLIENT] = {"NSE_FO|1001": "ltpc"}
        assert await release_claim(feed.url) is True and feed.claims == {}
        assert await release_claim(feed.url) is True, "nothing held is let go too"
        assert await release_claim("http://127.0.0.1:9") is False

    linked(case)


# ---- the order stream ----------------------------------------------------------------------------
@pytest.mark.parametrize(("message", "counts"), [
    ({"order_status": "open", "filled_quantity": 0}, False),  # a new stop, a trigger moved
    ({"order_status": "trigger pending"}, False),
    ({"order_status": "open", "filled_quantity": 65}, True),
    ({"order_status": "complete", "filled_quantity": 65}, True),
    ({"order_status": "cancelled", "filled_quantity": 0}, True),
    ({"order_status": "rejected"}, True),
    ({"order_status": "open", "filled_quantity": "odd"}, True),
])  # fmt: skip
def test_only_an_order_that_can_have_changed_what_is_held_reads_the_books(message, counts):
    assert matters(message) is counts


class Desk:
    """An engine as the order stream sees it."""

    def __init__(self) -> None:
        self.wants, self.orders_up, self.back, self.heard = True, False, 0, []

    def wants_orders(self) -> bool:
        return self.wants

    def on_orders_back(self) -> None:
        self.back += 1

    def on_order(self, book, exchange, symbol) -> None:
        self.heard.append((book, exchange, symbol))


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(orders_module, "IDLE_S", 0.05)
    monkeypatch.setattr(orders_module, "RETRY_S", (0.05,))


def streamed(case):
    async def whole():
        proxy, desk = FakeProxy(), Desk()
        await proxy.start()
        stream = OrderStream(proxy.url, desk, lambda: SimpleNamespace(api_key="a made-up key"))
        job = asyncio.create_task(stream.run())
        try:
            await case(proxy, desk)
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            await proxy.close()

    run(whole())


def test_w6_the_stream_is_held_only_while_a_position_is_watched(quick):
    async def case(proxy, desk):
        desk.wants = False
        await asyncio.sleep(0.2)
        assert proxy.heard == []
        desk.wants = True
        await until(lambda: desk.orders_up)
        assert desk.back == 1, "the books are read once after every connect"
        await proxy.order(exchange="NFO", symbol="A", order_status="complete")
        await proxy.order(exchange="NFO", symbol="A", order_status="open")
        await proxy.order(exchange="NFO", symbol="B", order_status="cancelled", mode="analyze")
        await until(lambda: len(desk.heard) == 2)
        assert desk.heard == [("live", "NFO", "A"), ("sandbox", "NFO", "B")]
        await proxy.drop()
        await until(lambda: desk.back == 2)
        desk.wants = False
        await until(lambda: not desk.orders_up and not proxy.clients)

    streamed(case)


@pytest.mark.parametrize("refused", ["auth", "ack"])
def test_a_sign_in_or_subscription_refused_is_tried_again(quick, refused):
    async def case(proxy, desk):
        good_auth, good_ack = proxy.auth, proxy.ack
        if refused == "auth":
            proxy.auth = {"type": "auth", "status": "error", "code": "AUTHENTICATION_ERROR"}
        else:
            proxy.ack = {"type": "subscribe_orders", "status": "error"}
        await until(lambda: len(proxy.heard) >= 4)
        assert desk.back == 0 and not desk.orders_up
        proxy.auth, proxy.ack = good_auth, good_ack
        await until(lambda: desk.orders_up)

    streamed(case)


# ---- Telegram ------------------------------------------------------------------------------------
def test_messages_go_in_order_wait_out_a_fault_and_are_never_sent_twice(monkeypatch):
    monkeypatch.setattr(telling, "BETWEEN_S", 0.0)
    monkeypatch.setattr(telling, "RETRY_S", (0.01,))

    async def case():
        answers = [telling.RETRY, telling.RETRY, "sent", "unconfirmed", "refused"]
        tried = []

        async def send(text):
            tried.append(text)
            return answers.pop(0) if answers else "sent"

        teller = Teller(send)
        job = asyncio.create_task(teller.run())
        for text in ("one", "two", "three", "four"):
            teller.tell(text)
        await until(lambda: not teller.waiting)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        assert tried == ["one", "one", "one", "two", "three", "four"]

    run(case())


def test_a_message_that_could_not_go_for_long_is_dropped_not_told_late(monkeypatch):
    monkeypatch.setattr(telling, "KEPT_S", 0.05)
    monkeypatch.setattr(telling, "RETRY_S", (0.02,))

    async def case():
        async def send(text):
            return telling.RETRY

        teller = Teller(send)
        for n in range(telling.KEPT_AT_MOST + 5):
            teller.tell(str(n))
        assert len(teller.waiting) == telling.KEPT_AT_MOST and teller.waiting[0][1] == "5"
        job = asyncio.create_task(teller.run())
        await until(lambda: not teller.waiting)
        await teller.flush(0.1)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        assert teller.stats == {"sent": 0, "dropped": telling.KEPT_AT_MOST + 5}

    run(case())


# ---- the service's own door ----------------------------------------------------------------------
class Counter:
    """What the API serves, counting what got through."""

    off: str | None = None

    def __init__(self) -> None:
        self.ops: list[tuple[str, dict]] = []

    def off_message(self):
        return self.off

    def health(self):
        return {"service": c.SERVICE}

    async def op(self, name, args):
        self.ops.append((name, args))
        if args.get("break"):
            raise RuntimeError("a failure no one planned for")
        return {"done": name}


def served(case):
    async def whole():
        desk = Counter()
        api = BracketApi(desk, KEYS["api"])
        await api.start(0)
        async with httpx.AsyncClient(
            trust_env=False, base_url=f"http://127.0.0.1:{api.port}"
        ) as client:
            try:
                await case(desk, api, client)
            finally:
                await api.close()

    run(whole())


def sealed(op: str, key: str = "api", principal: str = c.API_PRINCIPAL, **fields) -> bytes:
    return seal(KEYS[key], op, principal=principal, **({"args": {}} | fields))


def test_the_door_opens_only_to_this_apps_seal_once_for_the_op_it_names():
    async def case(desk, api, client):
        blob = sealed("state")
        assert (await client.post("/v1/state", content=blob)).json()["data"] == {"done": "state"}
        for path, body, status in (
            ("/v1/state", blob, 403),  # the same request again
            ("/v1/remove", sealed("state"), 403),
            ("/v1/state", sealed("state", key="internal"), 403),
            ("/v1/state", sealed("state", principal="someone"), 403),
            ("/v1/state", b"no token at all", 403),
            ("/v1/state", b"x" * (c.SEAL_BYTES + 1), 413),
            ("/v1/state", sealed("state", args=[1]), 400),
            ("/v1/nothing", sealed("nothing"), 404),
            ("/", b"", 404),
        ):
            answer = await client.post(path, content=body)
            assert answer.status_code == status, (path, answer.text)
        assert (await client.get("/v1/state")).status_code == 405
        assert (await client.post("/health", content=b"")).status_code == 405
        assert (await client.get("/health")).json() == {"service": c.SERVICE}
        browser = await client.post(
            "/v1/state", content=sealed("state"), headers={"Origin": "https://example.invalid"}
        )
        assert browser.status_code == 403
        assert desk.ops == [("state", {})]

    served(case)


def test_a_failure_inside_is_a_sentence_and_the_door_stays_open():
    async def case(desk, api, client):
        broke = await client.post("/v1/set", content=sealed("set", args={"break": 1}))
        assert broke.status_code == 500 and broke.json()["message"] == REFUSALS["failed"]
        desk.off = REFUSALS["store_failed"]
        off = await client.post("/v1/set", content=sealed("set"))
        assert off.json()["data"] == {"enabled": False, "message": REFUSALS["store_failed"]}
        for raw in (b"nonsense\r\n\r\n", b"POST /v1/state HTTP/1.1\r\n\r\n",
                    b"GET /health\r\n\r\n", b"POST /v1/state HTTP/1.1\r\nContent-Length: x\r\n\r\n"):  # fmt: skip
            reader, writer = await asyncio.open_connection("127.0.0.1", api.port)
            writer.write(raw)
            first = await reader.readline()
            assert first.split()[1] in (b"400", b"411"), first
            writer.close()
            await writer.wait_closed()
        assert (await client.get("/health")).status_code == 200

    served(case)
