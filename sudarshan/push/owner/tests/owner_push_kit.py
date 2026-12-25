"""Shared by the owner's push tests: phones with keys of their own, a fake push service behind the
real push-only client (in memory, nothing leaves the process), and the service run on a free port.

Everything is invented: every key is made per run, every address is
``https://fcm.googleapis.com/fcm/send/SYNTH-...`` and is answered here.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
from collections import deque
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from push_testkit import b64url, phone_reads, point

from sudarshan.autologin.handoff import seal
from sudarshan.common.push_http import make_http
from sudarshan.push.owner import contract as c
from sudarshan.push.owner.config import Settings
from sudarshan.push.owner.service import Service, keys_for

PEPPER = "synthetic-pepper-for-the-owners-push-tests-0123456789"
KEYS = keys_for(PEPPER)
NOW = 1798000000000  # an invented moment


class Phone:
    """One browser: its address, its two keys, and what it reads out of a push."""

    def __init__(self, n: int = 1, host: str = "fcm.googleapis.com"):
        self.endpoint = f"https://{host}/fcm/send/SYNTH-{n}"
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.secret = os.urandom(16)

    def args(self, public_key: str, **more: Any) -> dict[str, Any]:
        """What the page posts: PushSubscription.toJSON() and the key it subscribed with."""
        return {"endpoint": self.endpoint, "key": public_key, "label": "Chrome on Android",
                "keys": {"p256dh": b64url(point(self.key)), "auth": b64url(self.secret)},
                **more}  # fmt: skip

    def reads(self, body: bytes) -> dict[str, Any]:
        return json.loads(phone_reads(body, self.key, self.secret))


class FakePushService:
    """Answers pushes: each address's queued answers first (a status, or an exception to raise),
    then 201. Keeps every request; ``gate`` holds the answers back while it is set."""

    def __init__(self):
        self.answers: dict[str, deque] = {}
        self.seen: list[httpx.Request] = []
        self.gate: asyncio.Event | None = None
        self.retry_after: str | None = None

    def queue(self, phone: Phone, *answers: Any) -> None:
        self.answers.setdefault(phone.endpoint, deque()).extend(answers)

    def to(self, phone: Phone) -> list[httpx.Request]:
        return [request for request in self.seen if str(request.url) == phone.endpoint]

    def read_by(self, phone: Phone) -> list[dict[str, Any]]:
        return [phone.reads(request.content) for request in self.to(phone)]

    async def handler(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.gate is not None:
            await self.gate.wait()
        waiting = self.answers.get(str(request.url))
        answer = waiting.popleft() if waiting else 201
        if isinstance(answer, Exception):
            raise answer
        headers = {"Retry-After": self.retry_after} if self.retry_after else {}
        return httpx.Response(answer, headers=headers)

    def http(self) -> httpx.AsyncClient:
        return make_http(httpx.MockTransport(self.handler))


class Clock:
    def __init__(self, at: int = NOW):
        self.at = at

    def __call__(self) -> int:
        return self.at


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def settings_for(folder: Path, **more: Any) -> Settings:
    made = {"enabled": True, "http_port": free_port(), "state_dir": Path(folder) / "state",
            "deployed_tag_file": Path(folder) / "deployed_tag", **more}  # fmt: skip
    return Settings(**made)


async def until(check, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "it did not come true in time"
        await asyncio.sleep(0.005)


@contextlib.asynccontextmanager
async def running(settings: Settings, fake: FakePushService | None = None, clock=None):
    """The service in this loop, stopped on the way out."""
    service = Service(settings, KEYS, http=(fake or FakePushService()).http, port_retry_s=0.05)
    if clock is not None:
        service.clock = clock
    task = asyncio.create_task(service.run())
    try:
        await until(lambda: service.state in ("running", "off", "port_taken") or task.done())
        yield service
    finally:
        service.stop("the test is over")
        await asyncio.wait_for(task, 10)


async def call(port: int, op: str, args: dict | None = None, *, purpose: str = "api",
               principal: str = "owner", raw: bytes | None = None) -> tuple[int, dict]:  # fmt: skip
    """One sealed request to the service's port, as the bridge or the alerts make it."""
    blob = raw if raw is not None else seal(KEYS[purpose], op, principal=principal, args=args or {})
    async with httpx.AsyncClient(trust_env=False) as client:
        answer = await client.post(f"http://127.0.0.1:{port}{c.OPS_PREFIX}{op}", content=blob)
        return answer.status_code, answer.json()


async def page(port: int, op: str, args: dict | None = None) -> dict:
    status, body = await call(port, op, args)
    assert status == 200 and body["status"] == "success", body
    return body["data"]


async def put(port: int, *items: dict, principal: str = "sudarshan-alerts") -> dict:
    status, body = await call(port, "put", {"items": list(items)}, purpose="inbox",
                              principal=principal)  # fmt: skip
    assert status == 200, body
    return body["data"]


def item(n: int = 1, kind: str = "orders", *, at: int = NOW, **more: Any) -> dict[str, Any]:
    return {"id": f"{kind}:{n}", "kind": kind, "title": "Order filled", "tag": f"{kind}-{n}",
            "line": f"BUY 65 NIFTY 21 OCT 25900 CE at ₹{100 + n}.45 (MIS, NFO)", "at": at,
            "url": "/orderbook?row=SYNTH-ORDER", **more}  # fmt: skip


async def add_phone(service: Service, phone: Phone, **more: Any) -> dict:
    return await page(service.settings.http_port, "device_put",
                      phone.args(service.vapid.public_key, **more))  # fmt: skip


async def turn_on(service: Service, *kinds: str, hide: bool | None = None) -> dict:
    return await page(service.settings.http_port, "settings_set", {
        "version": service.prefs["version"], "kinds": dict.fromkeys(kinds, True) or None,
        "hide": hide})  # fmt: skip
