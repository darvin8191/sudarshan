"""The watcher's link to sudarshan-feed: ticks and health in, its claim out (M5.20).

    sudarshan-feed  ZMQ PUB 127.0.0.1:5581  -> SUB here: ``__health__`` and each position's key
                    HTTP    127.0.0.1:5580  <- PUT/DELETE /claims/sudarshan-protect, GET /snapshot

No new Upstox socket: the feed holds the one for every ring service, and this client claims at
most 40 keys in ``ltpc`` under the name the feed keeps for it (``contract.FEED_CLIENT``, quota 50).
ZMQ matches topics by prefix, so a frame's topic is compared whole before its payload is read.

A price's moment is the exchange's own trade time (``ltt``). A frame without one is handed on
without one, and the engine then judges nothing on it: the feed repeats the last known price, and
only the trade time tells today's from yesterday's.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Iterable
from typing import Any

import httpx
import zmq
import zmq.asyncio

from sudarshan.bracket import contract as c
from sudarshan.bracket.engine import Engine
from sudarshan.feed.client_auth import auth_headers

log = logging.getLogger("sudarshan.bracket")

HEALTH = "__health__"
MODE = "ltpc"
DRAIN = 256
RCVHWM = 20_000
HTTP_TIMEOUT_S = 5.0
#: The claim is put again this often, and when the feed restarted.
RENEW_S = 600.0
RETRY_S = (2.0, 5.0, 15.0, 30.0, 60.0)
SAY_EVERY_S = 600.0


class FeedRefused(Exception):
    """The feed refused the claim (over a quota or a cap, a bad key, a missing client key)."""


class FeedUnreachable(Exception):
    """The feed did not answer."""


class FeedLink:
    """One ZMQ SUB and one HTTP client to the feed, and the two jobs over them."""

    def __init__(self, zmq_endpoint: str, http_url: str, engine: Engine):
        self.http_url, self.engine = http_url.rstrip("/"), engine
        self.client = httpx.AsyncClient(timeout=HTTP_TIMEOUT_S, trust_env=False)
        self.ctx = zmq.asyncio.Context()
        self.sock = self.ctx.socket(zmq.SUB)
        self.sock.setsockopt(zmq.LINGER, 0)
        self.sock.setsockopt(zmq.RCVHWM, RCVHWM)
        self.sock.connect(zmq_endpoint)  # the feed binds; a SUB connects and reconnects itself
        self.sock.subscribe(HEALTH.encode())
        self.topics: frozenset[str] = frozenset()
        self.started_at: str | None = None
        self._said: dict[str, float] = {}

    async def aclose(self) -> None:
        await self.client.aclose()
        if not self.sock.closed:
            self.sock.close(0)
        if not self.ctx.closed:
            self.ctx.term()

    # ---- ticks and health ----------------------------------------------------------------------
    def follow(self, keys: Iterable[str]) -> None:
        want = frozenset(keys)
        for key in want - self.topics:
            self.sock.subscribe(key.encode())
        for key in self.topics - want:
            self.sock.unsubscribe(key.encode())
        self.topics = want

    async def run_ticks(self) -> None:
        """Frames as they come, a burst at most DRAIN at a time, then the loop's other work."""
        while True:
            frames = [await self.sock.recv_multipart()]
            while len(frames) < DRAIN and int(self.sock.get(zmq.EVENTS)) & zmq.POLLIN:
                frames.append(await self.sock.recv_multipart())
            for frame in frames:
                self._frame(frame)
            await asyncio.sleep(0)

    def _frame(self, frame: list[bytes]) -> None:
        if len(frame) != 2:
            return
        try:
            topic, doc = frame[0].decode(), json.loads(frame[1])
        except (UnicodeDecodeError, ValueError):
            return
        if not isinstance(doc, dict):
            return
        if topic == HEALTH:
            self.health(doc)
        elif topic in self.topics:
            self.engine.on_price(topic, doc.get("ltp"), doc.get("ltt"))

    def health(self, doc: dict[str, Any]) -> None:
        age = doc.get("last_message_age_s")
        age = float(age) if isinstance(age, int | float) and not isinstance(age, bool) else None
        self.engine.on_feed(doc.get("subscriptions_live") is True, age)
        started = doc.get("started_at")
        if isinstance(started, str) and started != self.started_at:
            if self.started_at is not None:
                self.engine.keys_changed.set()  # the feed restarted: put the claim again
            self.started_at = started

    # ---- the claim -----------------------------------------------------------------------------
    async def run_claims(self) -> None:
        """Put the claim when the positions change or the feed restarted, renew it, and read the
        price that stands now for each key: an option that rarely trades sends none by itself."""
        tries = 0
        while True:
            wait = RENEW_S if tries == 0 else RETRY_S[min(tries, len(RETRY_S)) - 1]
            try:
                await asyncio.wait_for(self.engine.keys_changed.wait(), wait)
            except TimeoutError:
                pass
            self.engine.keys_changed.clear()
            tries = 0 if await self.claim() else tries + 1

    async def claim(self) -> bool:
        keys = self.engine.keys()
        self.follow(keys)
        try:
            if keys:
                await self._call("PUT", {"keys": dict.fromkeys(sorted(keys), MODE)})
            else:
                await self._call("DELETE", None)
        except FeedRefused as exc:
            self._say("refused", "the price feed refused the server watch's claim (%s)", exc)
            self.engine.on_claims((), refused=True)
            return False
        except FeedUnreachable:
            self._say("down", "the price feed is not answering; the server watch waits for it")
            return False
        self.engine.on_claims(keys)
        for key, tick in (await self.snapshot(keys)).items():
            # E71: only a price that stands now. The feed keeps a key's last tick after nobody
            # follows it any more, and a watch started an hour later was judged on it: the
            # target of the second trade of the day fired at once, on the first one's price.
            if isinstance(tick, dict) and tick.get("current") is True:
                self.engine.on_price(key, tick.get("ltp"), tick.get("ltt"))
        return True

    async def snapshot(self, keys: Iterable[str]) -> dict[str, Any]:
        wanted = sorted(keys)
        if not wanted:
            return {}
        try:
            answer = await self.client.get(
                f"{self.http_url}/snapshot", params={"keys": ",".join(wanted)},
                headers=auth_headers(c.FEED_CLIENT), follow_redirects=False,
            )  # fmt: skip
            ticks = answer.json().get("ticks") if answer.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return {}
        if answer.status_code == 401:  # the claim's key was good a moment ago
            self._say("prices", "the price feed did not say the prices that stand now (its key)")
        return ticks if isinstance(ticks, dict) else {}

    async def _call(self, method: str, body: Any) -> None:
        try:
            answer = await self.client.request(
                method, f"{self.http_url}/claims/{c.FEED_CLIENT}", json=body,
                headers=auth_headers(c.FEED_CLIENT), follow_redirects=False,
            )  # fmt: skip
        except httpx.HTTPError as exc:
            raise FeedUnreachable("the price feed did not answer") from exc
        if answer.status_code in (400, 401, 409):
            try:
                said = answer.json().get("error")
            except (ValueError, AttributeError):
                said = None
            raise FeedRefused(str(said or "no reason given"))
        if answer.status_code not in (200, 204) and not (
            method == "DELETE" and answer.status_code == 404
        ):
            raise FeedUnreachable(f"the price feed answered {answer.status_code}")

    def _say(self, kind: str, message: str, *args: Any) -> None:
        now = time.monotonic()
        if now - self._said.get(kind, -SAY_EVERY_S - 1.0) >= SAY_EVERY_S:
            self._said[kind] = now
            log.warning(message, *args)


async def release_claim(http_url: str) -> bool:
    """Drop this client's claim while the watch is switched off; tried a few times, then left to
    lapse by itself at the feed."""
    url = f"{http_url.rstrip('/')}/claims/{c.FEED_CLIENT}"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_S, trust_env=False) as client:
        for wait in (0.0, *RETRY_S):
            await asyncio.sleep(wait)
            try:
                answer = await client.delete(url, headers=auth_headers(c.FEED_CLIENT))
            except httpx.HTTPError:
                continue
            if answer.status_code in (200, 204, 404):
                return True
    return False
