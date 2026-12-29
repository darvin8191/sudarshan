"""D13: the sudarshan-push service end to end, against a push service that lives in this process:
what reaches a phone, at most once, never late, and what one phone's trouble costs the others."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import socket
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from owner_push_kit import (
    KEYS,
    NOW,
    Clock,
    FakePushService,
    Phone,
    add_phone,
    call,
    free_port,
    item,
    page,
    put,
    running,
    settings_for,
    turn_on,
    until,
)

from sudarshan.push.owner import contract as c
from sudarshan.push.owner import service as module
from sudarshan.push.owner.store import PushStore, mark_of
from sudarshan.tests.fdwatch import falls_to

SETTLE = 0.15  # long enough for a push that should not happen to have happened


def run(coroutine):
    return asyncio.run(coroutine)


# ---- off, and on with nothing chosen


def test_switched_off_it_makes_nothing_and_answers_as_off(tmp_path):
    async def go():
        settings = settings_for(tmp_path, enabled=False)
        fake = FakePushService()
        async with running(settings, fake) as service:
            port = settings.http_port
            for op in ("state", "settings_set", "device_put", "device_remove", "test"):
                assert await page(port, op) == {"enabled": False, "message": c.WORDS["off"]}
            assert await put(port, item()) == {"enabled": False, "message": c.WORDS["off"]}
            async with httpx.AsyncClient(trust_env=False) as client:
                health = (await client.get(f"http://127.0.0.1:{port}/health")).json()
            assert (health["service"], health["push"], health["state"]) == (
                "sudarshan-push", "off", "off")  # fmt: skip
            assert service.store is None
        assert not settings.state_dir.exists(), "no record and no key while it is off"
        assert fake.seen == []

    run(go())


def test_nothing_is_sent_until_the_owner_turns_a_kind_on(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            port = settings.http_port
            state = await add_phone(service, phone)
            assert [kind["on"] for kind in state["kinds"]] == [False] * 6 and state["hide"] is True
            assert await put(port, *(item(n, k.name) for n, k in enumerate(c.KINDS))) == {
                "taken": 0
            }
            await asyncio.sleep(SETTLE)
            assert fake.seen == []
            await turn_on(service, "orders")
            assert await put(port, item(1), item(2, "market")) == {"taken": 1}
            await until(lambda: len(fake.seen) == 1)

    run(go())


# ---- one message


def test_a_fill_reaches_the_phone_as_the_locked_phone_may_show_it(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders", "market")
            await put(settings.http_port, item(1, at=NOW - 60_000),
                      item(1, "market", title="NIFTY crossed above 26,000.00", line="now 26,003.15",
                           url="/market-alerts?alert=7"))  # fmt: skip
            await until(lambda: service.counts["sent"] == 2)
            order, alert = fake.read_by(phone)
            assert order["title"] == "Order filled · सुदर्शन · SUDARSHAN"
            assert order["body"] == c.HIDDEN and order["url"] == "/orderbook?row=SYNTH-ORDER"
            assert order["at"] == NOW - 60_000
            # Hide details is on from the start, and what he watches is his too: the alert says
            # what kind of message it is and nothing of the instrument or the level.
            assert alert["title"] == "Market alert · सुदर्शन · SUDARSHAN"
            assert alert["body"] == c.HIDDEN and alert["url"] == "/market-alerts?alert=7"
            assert "NIFTY" not in str(alert) and "26,0" not in str(alert)
            first, second = fake.to(phone)
            # What is left of its life, not the whole of it: 29 of 30 minutes, 5 of 5.
            assert first.headers["ttl"] == "1740" and second.headers["ttl"] == "300"
            assert first.headers["urgency"] == "high" and "topic" not in first.headers
            state = await page(settings.http_port, "state")
            sent = {kind["kind"]: kind["last_sent_ms"] for kind in state["kinds"]}
            assert sent["orders"] == NOW and sent["server"] is None
            assert state["phones"][0]["last_ok_ms"] == NOW

    run(go())


def test_the_details_go_once_he_shows_them_and_what_waits_is_dropped_when_he_hides_them(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            port = settings.http_port
            await add_phone(service, phone)
            await turn_on(service, "orders", hide=False)
            await put(port, item(1))
            await until(lambda: service.counts["sent"] == 1)
            assert "NIFTY 21 OCT 25900 CE at ₹101.45" in fake.read_by(phone)[0]["body"]
            fake.queue(phone, 503)  # the next one waits in the lane, details and all
            await put(port, item(2))
            await until(lambda: _refused(service))
            assert len(_lane(service).waiting) == 1
            await turn_on(service, hide=True)
            assert len(_lane(service).waiting) == 0

    run(go())


def _lane(service):
    return next(iter(service.lanes.values()))


def _refused(service, times: int = 1) -> bool:
    """The push service has said no that often, and the lane has settled what that means."""
    return _lane(service).failures == times and not _lane(service).busy


def test_turning_a_kind_off_drops_what_waits_of_it(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            port = settings.http_port
            await add_phone(service, phone)
            await turn_on(service, "orders", "market")
            fake.queue(phone, 503)
            await put(port, item(1), item(2), item(1, "market"))
            await until(lambda: _refused(service))
            await page(port, "settings_set", {"version": service.prefs["version"],
                                              "kinds": {"orders": False}})  # fmt: skip
            assert [m.kind for m in _lane(service).waiting.values()] == ["market"]

    run(go())


# ---- at most once, never late


def test_the_same_message_is_sent_once_however_often_it_comes(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            assert await put(settings.http_port, item(1), item(1)) == {"taken": 1}
            assert await put(settings.http_port, item(1)) == {"taken": 0}
            await until(lambda: service.counts["sent"] == 1)
        # A restart, and OpenAlgo or the alerts posting it again after it.
        again = dataclasses.replace(settings, http_port=free_port())
        async with running(again, fake, Clock(NOW + 5000)) as service:
            assert await put(again.http_port, item(1)) == {"taken": 0}
            assert service.counts["repeat"] == 1
            await asyncio.sleep(SETTLE)
        assert len(fake.seen) == 1

    run(go())


def test_a_message_too_old_for_its_kind_is_not_sent(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders", "market", "server")
            old = NOW - 6 * 60_000
            assert await put(settings.http_port, item(1, "market", at=old), item(2, at=old),
                             item(3, "server", at=NOW - 13 * 3_600_000)) == {"taken": 1}  # fmt: skip
            await until(lambda: service.counts["sent"] == 1)
            assert service.counts["late"] == 2 and len(fake.seen) == 1

    run(go())


def test_a_price_alert_that_waited_past_its_life_is_dropped_not_sent_as_if_new(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "market")
            fake.queue(phone, 503)
            await put(settings.http_port, item(1, "market"))
            await until(lambda: _refused(service))
            clock.at += 5 * 60_000 + 1  # Google was down for five minutes
            _lane(service)._wake.set()
            await until(lambda: service.counts["late"] == 1)
            assert len(_lane(service).waiting) == 0 and len(fake.seen) == 1

    run(go())


def test_a_clock_ahead_does_not_lengthen_a_life(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, phone)
            await turn_on(service, "market")
            await put(settings.http_port, item(1, "market", at=NOW + 3_600_000))
            await until(lambda: len(fake.seen) == 1)
            assert fake.seen[0].headers["ttl"] == "300"

    run(go())


# ---- a push service in trouble


@pytest.mark.parametrize("trouble", [429, 503, httpx.ConnectError("refused")])
def test_one_that_said_no_is_tried_again(tmp_path, monkeypatch, trouble):
    monkeypatch.setattr(module, "HOLD_S", (0.05,))

    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            fake.queue(phone, trouble)
            await put(settings.http_port, item(1, at=service.clock()))
            await until(lambda: service.counts["sent"] == 1)
            assert len(fake.seen) == 2 and _lane(service).failures == 0

    run(go())


@pytest.mark.parametrize("trouble", [httpx.ReadTimeout("slow"), httpx.RemoteProtocolError("cut")])
def test_one_that_may_have_arrived_is_never_sent_twice(tmp_path, monkeypatch, trouble):
    monkeypatch.setattr(module, "HOLD_S", (0.05,))

    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            fake.queue(phone, trouble)
            await put(settings.http_port, item(1, at=service.clock()))
            await until(lambda: service.counts["not_sent"] == 1)
            await asyncio.sleep(SETTLE)
            assert len(fake.seen) == 1, "sent again after an answer that never came"
            await put(settings.http_port, item(2, at=service.clock()))  # the next one goes
            await until(lambda: service.counts["sent"] == 1)

    run(go())


def test_a_newer_state_takes_the_place_of_one_that_waits(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            fake.queue(phone, 503)
            await put(settings.http_port, item(1, title="Order part filled", tag="order-1"))
            await until(lambda: _refused(service))
            await put(settings.http_port, item(2, title="Order filled", tag="order-1"))
            clock.at += 3000
            _lane(service)._wake.set()
            await until(lambda: service.counts["sent"] == 1)
            await asyncio.sleep(SETTLE)
            assert [body["title"].split(" ·")[0] for body in fake.read_by(phone)] == [
                "Order part filled", "Order filled"]  # the first was refused  # fmt: skip

    run(go())


def test_the_pause_a_push_service_asks_for_is_kept(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        fake.retry_after = "120"
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            fake.queue(phone, 429)
            await put(settings.http_port, item(1))
            await until(lambda: _refused(service))
            assert _lane(service).hold_until == NOW + 120_000

    run(go())


def test_a_dead_subscription_is_removed_and_its_lane_with_it(tmp_path):
    async def go():
        settings, fake, dead, alive = settings_for(tmp_path), FakePushService(), Phone(1), Phone(2)
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, dead)
            await add_phone(service, alive)
            await turn_on(service, "orders")
            fake.queue(dead, 410)
            await put(settings.http_port, item(1))
            await until(lambda: list(service.lanes) == [mark_of(alive.endpoint)])
            await until(lambda: len(fake.to(alive)) == 1)
            state = await page(settings.http_port, "state")
            assert [phone["mark"] for phone in state["phones"]] == [mark_of(alive.endpoint)]
            await put(settings.http_port, item(2))
            await until(lambda: len(fake.to(alive)) == 2)
            assert len(fake.to(dead)) == 1
        with sqlite3.connect(settings.state_dir / c.DB_FILENAME) as raw:
            assert raw.execute("SELECT COUNT(*) FROM device").fetchone() == (1,)

    run(go())


def test_a_push_service_that_hangs_holds_nobody_up(tmp_path):
    """The alerts have their answer at once, and another phone its message, while one phone's
    push service does not answer."""

    async def go():
        settings, fake, stuck, fine = settings_for(tmp_path), FakePushService(), Phone(1), Phone(2)
        never = asyncio.Event()

        async def handler(request):
            if str(request.url) == stuck.endpoint:
                await never.wait()
            return await FakePushService.handler(fake, request)

        fake.handler = handler
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, stuck)
            await add_phone(service, fine)
            await turn_on(service, "orders")
            began = time.monotonic()
            for n in range(4):
                assert await put(settings.http_port, item(n)) == {"taken": 1}
            assert time.monotonic() - began < 1.0
            await until(lambda: len(fake.to(fine)) == 4)
            assert fake.to(stuck) == []
            never.set()

    run(go())


def test_a_phone_that_keeps_failing_says_so_until_one_arrives(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "HOLD_S", (0.0,))

    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            fake.queue(phone, 403, 403, 403)
            for n in range(3):
                await put(settings.http_port, item(n))
            await until(lambda: service.counts["not_sent"] == 3)
            (shown,) = (await page(settings.http_port, "state"))["phones"]
            assert shown["words"] == "The last 3 messages could not be delivered to this phone."
            await put(settings.http_port, item(9))
            await until(lambda: service.counts["sent"] == 1)
            (shown,) = (await page(settings.http_port, "state"))["phones"]
            assert shown["words"] is None

    run(go())


# ---- the page's ops


def test_only_a_subscription_made_with_the_owners_own_key_is_taken(tmp_path):
    """A family phone's subscription is made with the family's key: it is refused here, so a
    member's phone can never be put on the owner's list, by accident or otherwise."""

    async def go():
        settings = settings_for(tmp_path)
        async with running(settings, clock=Clock()) as service:
            port, family_key = settings.http_port, "B" + "A" * 86
            status, body = await call(port, "device_put", Phone().args(family_key))
            assert (status, body["message"]) == (400, c.WORDS["other_key"])
            for args, words in (
                (
                    Phone(host="example.invalid").args(service.vapid.public_key),
                    "known notification",
                ),
                ({**Phone().args(service.vapid.public_key), "keys": None}, "subscription"),
                ({**Phone().args(service.vapid.public_key), "replaces": "x"}, "could not be read"),
            ):
                status, body = await call(port, "device_put", args)
                assert status == 400 and words in body["message"], body
            assert service.lanes == {}

    run(go())


def test_a_phone_is_in_the_list_by_its_mark_and_never_by_its_address(tmp_path):
    async def go():
        settings, phone = settings_for(tmp_path), Phone()
        async with running(settings, clock=Clock()) as service:
            state = await add_phone(service, phone)
            assert state["key"] == service.vapid.public_key
            assert state["phones"] == [{"mark": mark_of(phone.endpoint), "label": "Chrome on Android",
                                        "added_ms": NOW, "seen_ms": NOW, "last_ok_ms": None,
                                        "words": None}]  # fmt: skip
            assert "SYNTH" not in repr(state)
            new = Phone(2)
            state = await add_phone(service, new, replaces=mark_of(phone.endpoint))
            assert [p["mark"] for p in state["phones"]] == [mark_of(new.endpoint)]
            assert list(service.lanes) == [mark_of(new.endpoint)]
            gone = await page(settings.http_port, "device_remove", {"mark": mark_of(new.endpoint)})
            assert gone["phones"] == [] and service.lanes == {}
            assert gone["removed"] == [mark_of(new.endpoint)] and state["removed"] == []
            again = await page(settings.http_port, "device_remove", {"mark": mark_of(new.endpoint)})
            assert again["phones"] == []  # taken out already: no error

    run(go())


def test_the_test_says_what_the_push_service_said(tmp_path):
    async def go():
        settings, fake, phone, clock = settings_for(tmp_path), FakePushService(), Phone(), Clock()
        async with running(settings, fake, clock) as service:
            await add_phone(service, phone)  # with every kind off: the test is his own tap
            args = {"mark": mark_of(phone.endpoint)}
            sent = await page(settings.http_port, "test", args)
            assert sent["sent"] is True and sent["words"].startswith("Sent at ")
            (shown,) = fake.read_by(phone)
            assert shown["kind"] == "test" and shown["body"] == c.TEST_LINE and shown["renotify"]
            assert fake.seen[0].headers["ttl"] == "60"
            fake.queue(phone, 503)
            failed = await page(settings.http_port, "test", args)
            assert (failed["sent"], failed["words"]) == (
                False, "Not sent: Google's notification service is having trouble; try again later.")  # fmt: skip
            fake.queue(phone, 410)
            gone = await page(settings.http_port, "test", args)
            assert gone == {
                "sent": False,
                "at_ms": NOW,
                "words": c.WORDS["test_gone"],
                "gone": True,
            }
            assert service.lanes == {}
            assert (await page(settings.http_port, "test", args))["gone"] is True

    run(go())


@pytest.mark.parametrize("args", [
    {}, {"version": 1}, {"version": "1", "hide": True}, {"version": True, "hide": True},
    {"version": 1, "kinds": {"trinetra": True}}, {"version": 1, "kinds": {"orders": 1}},
    {"version": 1, "kinds": []}, {"version": 1, "hide": "yes"},
])  # fmt: skip
def test_a_setting_that_cannot_be_read_changes_nothing(tmp_path, args):
    async def go():
        settings = settings_for(tmp_path)
        async with running(settings, clock=Clock()) as service:
            status, body = await call(settings.http_port, "settings_set", args)
            assert (status, body["code"]) == (400, "bad_request")
            assert service.prefs["version"] == 1

    run(go())


def test_an_older_page_does_not_overwrite_a_newer_change(tmp_path):
    async def go():
        settings = settings_for(tmp_path)
        async with running(settings, clock=Clock()) as service:
            await turn_on(service, "orders")
            status, body = await call(settings.http_port, "settings_set",
                                      {"version": 1, "kinds": {"market": True}})  # fmt: skip
            assert (status, body["code"], body["message"]) == (
                409, "version_conflict", c.WORDS["version_conflict"])  # fmt: skip
            assert service.prefs["kinds"]["market"] is False

    run(go())


# ---- what cannot be opened keeps it off in words


def test_a_record_that_cannot_be_opened_keeps_it_off_in_words(tmp_path):
    async def go():
        settings = settings_for(tmp_path)
        settings.state_dir.mkdir()
        (settings.state_dir / c.DB_FILENAME).write_bytes(b"not a database, " * 64)
        async with running(settings) as service:
            assert await page(settings.http_port, "state") == {
                "enabled": False, "message": c.WORDS["store_failed"]}  # fmt: skip
            assert service.health()["push"] == "off"

    run(go())


def test_a_key_that_cannot_be_read_keeps_it_off_and_is_not_replaced(tmp_path):
    async def go():
        settings = settings_for(tmp_path)
        settings.state_dir.mkdir()
        key = settings.state_dir / c.VAPID_PRIVATE
        key.write_text("not a key")
        async with running(settings):
            answer = await page(settings.http_port, "state")
            assert answer["message"] == c.WORDS["key_failed"]
        assert key.read_text() == "not a key"

    run(go())


def test_phones_from_another_key_are_forgotten_at_the_start(tmp_path):
    async def go():
        settings, phone = settings_for(tmp_path), Phone()
        async with running(settings, clock=Clock()) as service:
            await add_phone(service, phone)
        (settings.state_dir / c.VAPID_PRIVATE).unlink()  # README's way to make a new key
        again = dataclasses.replace(settings, http_port=free_port())
        async with running(again, clock=Clock()) as service:
            assert service.lanes == {} and (await page(again.http_port, "state"))["phones"] == []

    run(go())


def test_a_taken_port_is_said_and_tried_again(tmp_path, caplog):
    async def go():
        settings = settings_for(tmp_path)
        with socket.socket() as other:
            other.bind(("127.0.0.1", settings.http_port))
            other.listen(1)
            async with running(settings) as service:
                await until(lambda: service.state == "port_taken")
                other.close()
                await until(lambda: service.state == "running")
                assert (await page(settings.http_port, "state"))["hide"] is True

    caplog.set_level(logging.INFO, logger="sudarshan.push.owner")
    run(go())
    told = [r.getMessage() for r in caplog.records if "is taken" in r.getMessage()]
    assert len(told) == 1 and "Telegram is not affected" in told[0]


def test_a_record_that_stops_taking_writes_costs_the_record_not_the_message(tmp_path):
    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            with sqlite3.connect(settings.state_dir / c.DB_FILENAME) as raw:
                raw.execute("DROP TABLE message")
            assert await put(settings.http_port, item(1), item(1)) == {"taken": 1}
            assert await put(settings.http_port, item(1)) == {"taken": 0}  # memory stands in
            await until(lambda: service.counts["sent"] == 1)

    run(go())


# ---- the log and the descriptors


def test_no_log_line_holds_an_address_a_key_or_a_line_at_any_level(tmp_path, caplog, monkeypatch):
    monkeypatch.setattr(module, "HOLD_S", (0.0,))
    caplog.set_level(logging.DEBUG)

    async def go() -> list[str]:
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders", hide=False)
            fake.queue(phone, 201, 503, 403, httpx.ConnectError(f"no route to {phone.endpoint}"),
                       httpx.ReadTimeout(f"no answer from {phone.endpoint}"), 403, 403, 403, 201)  # fmt: skip
            for n in range(5):
                await put(settings.http_port, item(n))
            await put(settings.http_port, {"id": "SECRET-ID", "line": "SECRET-LINE"})
            await until(lambda: service.counts["sent"] >= 1 and service.counts["not_sent"] >= 3)
            with sqlite3.connect(settings.state_dir / c.DB_FILENAME) as raw:
                raw.execute("DROP TABLE device")
            await call(settings.http_port, "device_put", Phone(5).args(service.vapid.public_key))
            fake.queue(phone, 410)
            await page(settings.http_port, "test", {"mark": mark_of(phone.endpoint)})
            keys = phone.args("")["keys"]
            return ["SYNTH", keys["p256dh"], keys["auth"], "NIFTY", "SECRET", "Order filled",
                    mark_of(phone.endpoint), service.vapid.public_key]  # fmt: skip

    secrets = run(go())
    lines = [f"{r.getMessage()} {r.args} {r.exc_text or ''}" for r in caplog.records
             if not r.name.startswith("asyncio")]  # fmt: skip
    assert len(lines) > 10
    for line in lines:
        for secret in secrets:
            assert secret not in line, (secret, line)


@pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="counts /proc/self/fd (Linux)")
def test_starts_stops_and_sends_leave_no_descriptor_or_task_behind(tmp_path):
    async def life(n: int) -> None:
        settings, fake, phone = settings_for(tmp_path / str(n)), FakePushService(), Phone(n)
        async with running(settings, fake) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            await put(settings.http_port, *(item(k, at=service.clock()) for k in range(4)))
            await until(lambda: service.counts["sent"] == 4)
            await page(settings.http_port, "device_remove", {"mark": mark_of(phone.endpoint)})

    async def go() -> None:
        await life(0)
        before, tasks = len(os.listdir("/proc/self/fd")), len(asyncio.all_tasks())
        for n in range(1, 9):
            await life(n)
        assert await falls_to(lambda: len(os.listdir("/proc/self/fd")), before) <= before
        assert len(asyncio.all_tasks()) == tasks

    run(go())


def test_a_stop_ends_at_once_with_a_push_that_never_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "STOP_WAIT_S", 0.2)

    async def go():
        settings, fake, phone = settings_for(tmp_path), FakePushService(), Phone()
        fake.gate = asyncio.Event()  # never set
        async with running(settings, fake, Clock()) as service:
            await add_phone(service, phone)
            await turn_on(service, "orders")
            await put(settings.http_port, item(1), item(2))
            await until(lambda: len(fake.seen) == 1)
            began = time.monotonic()
        assert time.monotonic() - began < 3.0

    run(go())


# ---- the listener


def test_each_seal_opens_its_own_ops_and_nothing_else(tmp_path):
    async def go():
        settings = settings_for(tmp_path)
        async with running(settings, clock=Clock()):
            port = settings.http_port
            # The side that writes messages cannot read or change the phones, and the page's
            # side cannot write a message; nor may a wrong principal use the right key.
            for op, purpose, principal in (
                ("state", "inbox", "sudarshan-alerts"), ("device_put", "inbox", "openalgo"),
                ("put", "api", "owner"), ("state", "api", "sudarshan-family"),
                ("put", "inbox", "sudarshan-family"), ("put", "inbox", "owner"),
            ):  # fmt: skip
                status, body = await call(port, op, {}, purpose=purpose, principal=principal)
                assert status == 403, (op, purpose, body)
            status, _ = await call(port, "state", raw=b"x" * 40)
            assert status == 403
            status, _ = await call(port, "state", raw=b"x" * (c.SEAL_LIMITS["api"] + 1))
            assert status == 413
            status, _ = await call(port, "nothing")
            assert status == 404
            status, _ = await call(port, "put", {"items": [item()] * (c.PUT_MAX + 1)},
                                   purpose="inbox", principal="openalgo")  # fmt: skip
            assert status == 400

    run(go())


def test_a_seal_is_good_once_and_a_browser_is_refused(tmp_path):
    from sudarshan.autologin.handoff import seal

    async def go():
        settings = settings_for(tmp_path)
        async with running(settings, clock=Clock()):
            blob = seal(KEYS["api"], "state", principal="owner", args={})
            assert (await call(settings.http_port, "state", raw=blob))[0] == 200
            assert (await call(settings.http_port, "state", raw=blob))[0] == 403
            async with httpx.AsyncClient(trust_env=False) as client:
                url = f"http://127.0.0.1:{settings.http_port}"
                fresh = seal(KEYS["api"], "state", principal="owner", args={})
                refused = await client.post(f"{url}/v1/state", content=fresh,
                                            headers={"Origin": "https://example.invalid"})  # fmt: skip
                assert refused.status_code == 403
                assert (await client.get(f"{url}/v1/state")).status_code == 405

    run(go())


def test_the_record_is_opened_by_the_service_alone(tmp_path):
    """What the store keeps is what the page's marks are made of; a second opener sees it."""

    async def go():
        settings, phone = settings_for(tmp_path), Phone()
        async with running(settings, clock=Clock()) as service:
            await add_phone(service, phone)
        store = PushStore(settings.state_dir / c.DB_FILENAME)
        try:
            assert [device.endpoint for device in store.devices()] == [phone.endpoint]
        finally:
            store.close()

    run(go())
