"""The outbox's channel "On this phone" (D13), second half: the channel at work, against the real
sudarshan-push in the same loop with a fake push service behind it. Telegram gets the same messages
with it and without it, and a phone service that is off, absent or stuck delays nothing."""

from __future__ import annotations

import asyncio
import sys
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from alerts_fakes import (
    API_KEY,
    OWNER,
    FakeOpenAlgo,
    FakeProxy,
    RunningClock,
    ist,
    update,
    wait_until,
)
from test_alerts_phone import firing

from sudarshan.alerts import phone
from sudarshan.alerts.notices import NoticeDesk
from sudarshan.alerts.owner import Owner
from sudarshan.alerts.phone import PhoneOutlet
from sudarshan.alerts.service import AlertService
from sudarshan.alerts.store import Store
from sudarshan.ops import events
from sudarshan.push.owner import contract, inbox
from sudarshan.tasks import cancel_and_wait
from sudarshan.tests.fdwatch import FdWatch

PUSH = Path(__file__).resolve().parents[2] / "push"
sys.path[:0] = [str(PUSH / "tests"), str(PUSH / "owner" / "tests")]
import owner_push_kit as kit  # noqa: E402

AT = ist(2026, 10, 21, 10, 0)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(phone, "GATHER_S", 0.02)
    monkeypatch.setattr(phone, "RETRY_S", (0.05, 0.05))


def outlet_to(port: int, clock=None) -> PhoneOutlet:
    url = f"http://127.0.0.1:{port}{contract.OPS_PREFIX}{contract.PUT}"
    clock = clock or RunningClock(AT)
    return PhoneOutlet(url, kit.KEYS["inbox"], clock=lambda: clock().timestamp())


class Going:
    """The outlet's own task, stopped on the way out."""

    def __init__(self, outlet: PhoneOutlet):
        self.outlet = outlet

    async def __aenter__(self) -> PhoneOutlet:
        self.task = asyncio.create_task(self.outlet.run())
        return self.outlet

    async def __aexit__(self, *exc) -> None:
        await cancel_and_wait(self.task)


def ms(clock) -> int:
    return int(clock().timestamp() * 1000)


def test_a_fill_a_firing_and_a_notice_reach_the_phone_once(tmp_path, settings_for, fast):
    """The whole way: an order update from OpenAlgo's stream, Telegram, the inbox, the phone."""

    async def scenario():
        clock, fake, mine = RunningClock(AT), kit.FakePushService(), kit.Phone(1)
        async with (
            FakeProxy() as proxy, FakeOpenAlgo() as notify,
            kit.running(kit.settings_for(tmp_path), fake, lambda: ms(clock)) as push,
        ):  # fmt: skip
            await kit.add_phone(push, mine)
            await kit.turn_on(push, "orders", "market", hide=False)
            async with Going(outlet_to(push.settings.http_port, clock)) as out:
                svc = AlertService(settings_for(proxy, notify), clock=clock, phone=out,
                                   owner_reader=lambda: Owner(OWNER, API_KEY))  # fmt: skip
                task = asyncio.create_task(svc.run())
                await wait_until(lambda: proxy.subscribed)
                await proxy.push(update("77", "complete"))
                await wait_until(lambda: len(fake.seen) == 1 and len(notify.bodies) == 1)
                alert, fire, said = firing()
                out.market(alert, SimpleNamespace(claim=fire.claim, at=ms(clock)), said)
                # The outlet keeps a firing's id until its send has ended. Offered again before
                # that, the repeat is dropped there and never reaches the service, whose count
                # below would then wait for nothing: wait until nothing is waiting first.
                await wait_until(lambda: len(fake.seen) == 2 and out.health()["waiting"] == 0)
                out.market(alert, SimpleNamespace(claim=fire.claim, at=ms(clock)), said)
                await wait_until(lambda: push.counts["repeat"] == 1)
                svc.stop("test")
                await asyncio.wait_for(task, 10)
                assert svc.phone.health() == {"state": "on", "waiting": 0, "offered": 3, "dropped": 0,
                                              "failed": 0}  # fmt: skip
        fill, alerted = fake.read_by(mine)
        assert fill["title"] == f"Order filled · {contract.BRAND}"
        assert fill["body"] == "BUY 65 NIFTY 21 OCT 25900 CE at ₹123.45 (MIS, NFO)"
        assert fill["url"] == "/orderbook?row=77"
        assert alerted["title"].startswith("NIFTY crossed above") and len(fake.seen) == 2

    asyncio.run(scenario())


def test_telegram_gets_the_same_messages_with_the_channel_and_without_it(settings_for, fast):
    async def texts(out) -> list[str]:
        async with FakeProxy() as proxy, FakeOpenAlgo() as notify:
            svc = AlertService(settings_for(proxy, notify), clock=lambda: AT, phone=out,
                               owner_reader=lambda: Owner(OWNER, API_KEY))  # fmt: skip
            task = asyncio.create_task(svc.run())
            await wait_until(lambda: proxy.subscribed)
            key = "with" if out else "without"
            await proxy.push(update(f"{key}-1", "complete"))
            await wait_until(lambda: len(notify.bodies) == 1)
            await proxy.push(update(f"{key}-2", "rejected", rejection_reason="No funds"))
            await wait_until(lambda: len(notify.bodies) == 2)
            svc.stop("test")
            await asyncio.wait_for(task, 10)
            return notify.messages

    async def scenario():
        assert await texts(None) == await texts(outlet_to(9))

    asyncio.run(scenario())


async def stuck_server():
    """A program that takes a request and never answers it."""
    held = []

    async def hold(reader, writer):
        held.append(writer)
        await reader.read(1 << 16)

    server = await asyncio.start_server(hold, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1], held


def test_a_phone_service_that_never_answers_delays_nothing(settings_for, fast, monkeypatch):
    monkeypatch.setattr(phone, "TIMEOUT_S", 30.0)

    async def scenario():
        server, port, held = await stuck_server()
        async with FakeProxy() as proxy, FakeOpenAlgo() as notify:
            async with Going(outlet_to(port)) as out:
                svc = AlertService(settings_for(proxy, notify), clock=RunningClock(AT), phone=out,
                                   owner_reader=lambda: Owner(OWNER, API_KEY))  # fmt: skip
                task = asyncio.create_task(svc.run())
                await wait_until(lambda: proxy.subscribed)
                await proxy.push(update("1", "complete"))
                await wait_until(lambda: held and len(notify.bodies) == 1)  # stuck from here on
                for n in range(2, 6):
                    began = time.monotonic()
                    await proxy.push(update(str(n), "complete"))
                    await wait_until(lambda n=n: len(notify.bodies) == n)
                    assert time.monotonic() - began < 1.0, "Telegram waited for the phone"
                assert len(held) == 1, "one post at a time"
                began = time.monotonic()
                svc.stop("test")
                await asyncio.wait_for(task, 10)
            assert time.monotonic() - began < 5.0, "and the stop did not wait for it either"
        server.close()
        for writer in held:
            writer.close()

    asyncio.run(scenario())


def test_switched_off_lets_go_and_asks_no_more_than_now_and_then(tmp_path, monkeypatch):
    async def scenario():
        clock = RunningClock(AT)
        async with kit.running(kit.settings_for(tmp_path, enabled=False)) as push:
            asked = []
            handler = push.api._route
            push.api._route = lambda *a: asked.append(a[1]) or handler(*a)
            async with Going(outlet_to(push.settings.http_port, clock)) as out:
                out.market_pause("Market alerts paused since 10:00:00 IST: x.", ms(clock))
                await wait_until(lambda: out.state == phone.SWITCHED_OFF)
                for n in range(20):
                    out.market_pause(f"Market alerts paused since 10:00:{n:02d} IST: x.", ms(clock))
                await asyncio.sleep(0.1)
                assert len(asked) == 1 and out.health()["waiting"] == 0
                out._quiet_until = 0.0  # OFF_S later it is asked again
                out.market_pause("Market alerts paused since 10:01:00 IST: x.", ms(clock))
                await wait_until(lambda: len(asked) == 2)

    asyncio.run(scenario())


def test_a_service_that_comes_back_gets_what_is_still_news_and_nothing_old(tmp_path):
    async def scenario():
        clock, fake, mine = RunningClock(AT), kit.FakePushService(), kit.Phone(1)
        settings = kit.settings_for(tmp_path)
        async with kit.running(settings, fake, lambda: ms(clock)) as push:
            await kit.add_phone(push, mine)
            await kit.turn_on(push, "market", hide=False)
        async with Going(outlet_to(settings.http_port, clock)) as out:
            alert, _fire, said = firing()
            out.market(alert, SimpleNamespace(claim="old", at=ms(clock) - 6 * 60_000), said)
            out.market(alert, SimpleNamespace(claim="new", at=ms(clock)), said)
            await wait_until(lambda: out.stats["failed"] >= 2)
            assert out.state == phone.DOWN and out.stats["dropped"] == 1, "five minutes is history"
            async with kit.running(settings, fake, lambda: ms(clock)):
                await wait_until(lambda: len(fake.seen) == 1)
            assert out.stats["offered"] == 1

    asyncio.run(scenario())


def test_what_waits_is_bounded_and_a_message_that_cannot_be_worded_costs_nothing(caplog):
    async def scenario():
        out = outlet_to(9)
        alert, _fire, said = firing()
        for n in range(phone.WAITING_MAX + 30):
            out.market(alert, SimpleNamespace(claim=str(n), at=1), said)
        assert out.health()["waiting"] == phone.WAITING_MAX and out.stats["dropped"] == 30
        out.market(None, None, {})
        out.report(None, 1, "x")
        out.notices([None], AT)

    asyncio.run(scenario())
    assert "could not be worded" in caplog.text


def test_a_notice_goes_to_the_phone_when_telegrams_rules_let_it_go(tmp_path):
    """Telegram's quiet market hours are the phone's too: an install waits for the close, a failure
    goes at once; and a notice Telegram has to be tried twice for is offered with one id."""

    async def scenario():
        clock = SimpleNamespace(at=AT)
        spool = tmp_path / "events.jsonl"
        for kind, facts in (
            ("installed", {"tag": "v0.26.0"}),
            ("backup_failed", {"cause": "disk"}),
        ):
            assert events.record(spool, kind=kind, event_id=f"{kind}-1", at=AT.timestamp(), run=kind,
                                 src="deploy" if kind == "installed" else "backup", **facts)  # fmt: skip
        offered, sent = [], []

        class Recorder:
            def notices(self, batch, now):
                offered.append([event.kind for event in batch])

        async def send(text: str) -> str:
            sent.append(text)
            return "sent"

        store = Store(tmp_path / "alerts.db")
        market = SimpleNamespace(open=True)
        desk = NoticeDesk([spool], store, send, lambda: True, lambda: clock.at,
                          market_open=lambda now: market.open, phone=Recorder())  # fmt: skip
        for _ in range(3):
            await desk.sweep()
            clock.at += timedelta(seconds=30)
        assert offered == [["backup_failed"]] and len(sent) == 1
        market.open = False
        for _ in range(4):
            await desk.sweep()
            clock.at += timedelta(seconds=40)
        assert offered == [["backup_failed"], ["installed"]] and len(sent) == 2
        store.close()

    asyncio.run(scenario())


def test_the_key_goes_only_to_a_port_this_account_holds(monkeypatch, caplog):
    async def scenario():
        out = outlet_to(9)
        monkeypatch.setattr(phone.loopback, "holder", lambda *a, **k: phone.loopback.OTHER)
        posted = []

        class Client(httpx.AsyncClient):
            async def post(self, *args, **kwargs):
                posted.append(args)

        async with Client() as client:
            message = inbox.message("market", "t", "l", key="k", at_ms=ms(RunningClock(AT)))
            assert await out._post(client, [message]) == inbox.AGAIN and posted == []

    asyncio.run(scenario())


def test_many_posts_leave_no_descriptor_behind(tmp_path):
    async def scenario():
        clock, fake, mine = RunningClock(AT), kit.FakePushService(), kit.Phone(1)
        async with kit.running(kit.settings_for(tmp_path), fake, lambda: ms(clock)) as push:
            await kit.add_phone(push, mine)
            await kit.turn_on(push, "market")
            async with Going(outlet_to(push.settings.http_port, clock)) as out:
                alert, _fire, said = firing()
                watch = None
                for n in range(60):
                    out.market(alert, SimpleNamespace(claim=str(n), at=ms(clock)), said)
                    await wait_until(lambda n=n: out.stats["offered"] == n + 1)
                    if n == 5:
                        watch = FdWatch()
                await asyncio.sleep(0.2)
                watch.assert_clean()

    asyncio.run(scenario())
