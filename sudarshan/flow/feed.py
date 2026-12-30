"""Order flow's link to sudarshan-feed: pictures and health in, its claim out (D17).

    sudarshan-feed  ZMQ PUB 127.0.0.1:5581  -> SUB here: ``__health__`` and each instrument's key
                    HTTP    127.0.0.1:5580  <- PUT/DELETE /claims/sudarshan-flow, GET /snapshot

No new Upstox socket: the feed holds the one for every ring service, and this client claims at most
ten keys (two near futures and eight of the owner's) in ``full``, the mode with the day's volume and
the quotes. ZMQ matches topics by prefix, so a frame's topic is compared whole before its payload is
read. After a claim the picture that stands now is read once for each key: an option that rarely
trades sends none by itself, and counting starts at the first picture.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Iterable
from typing import Any

import httpx
import zmq
import zmq.asyncio

from sudarshan.feed.client_auth import auth_headers
from sudarshan.flow import contract as c
from sudarshan.flow.engine import Engine

log = logging.getLogger("sudarshan.flow")

HEALTH = "__health__"
MODE = "full"
DRAIN = 256
RCVHWM = 20_000
HTTP_TIMEOUT_S = 5.0
#: The claim is put again this often (the feed forgets one after seven days), and when it restarted.
RENEW_S = 600.0
#: How long the pictures that stand wait for the feed's first word on itself (it comes every 5 s).
HEARD_S = 7.0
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
        self._said: dict[str, float] = {}

    async def aclose(self) -> None:
        await self.client.aclose()
        if not self.sock.closed:
            self.sock.close(0)
        if not self.ctx.closed:
            self.ctx.term()

    # ---- pictures and health -------------------------------------------------------------------
    def follow(self, keys: Iterable[str]) -> None:
        want = frozenset(keys)
        for key in want - self.topics:
            self.sock.subscribe(key.encode())
        for key in self.topics - want:
            self.sock.unsubscribe(key.encode())
        self.topics = want

    async def run_pictures(self) -> None:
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
            self.engine.on_health(doc)
        elif topic in self.topics:
            self.engine.on_picture(topic, doc)

    # ---- the claim -----------------------------------------------------------------------------
    async def run_claims(self) -> None:
        """Put the claim when the instruments change or the feed restarted, and renew it."""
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
            self._say("refused", "the price feed refused order flow's claim (%s)", exc)
            self.engine.on_claims(refused=True)
            return False
        except FeedUnreachable:
            self._say("down", "the price feed is not answering; order flow waits for it")
            return False
        self.engine.on_claims(refused=False)
        with contextlib.suppress(TimeoutError):  # whether the picture that stands is of now
            await asyncio.wait_for(self.engine.heard.wait(), HEARD_S)
        for key, picture in (await self.snapshot(keys)).items():
            if isinstance(picture, dict):
                self.engine.on_picture(key, picture, standing=True)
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
    """Drop this client's claim while order flow is switched off; tried a few times, then left to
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
