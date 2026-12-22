"""OpenAlgo's own messages for the owner's phone (D13, sudarshan/push/owner/tell.py): the caller
never waits, one job at a time on the pool Telegram's messages use, nothing told twice or left
behind, and a phone service that is off, absent or stuck costs that one job a moment, once a minute.
Eventlet's half is in test_push_tell_eventlet.py."""

from __future__ import annotations

import ast
import asyncio
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from sudarshan.push.owner import contract, inbox, tell
from sudarshan.push.owner.service import Service, keys_for
from sudarshan.push.owner.tell import Outlet

PUSH = Path(__file__).resolve().parents[1] / "push"
sys.path[:0] = [str(PUSH / "tests"), str(PUSH / "owner" / "tests")]
from owner_push_kit import FakePushService, Phone, settings_for  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def message(n: int = 1, **more) -> dict:
    made = inbox.message("automation", "An alert was not sent", "ORB: it came 45 s late.",
                         key=f"k{n}", at_ms=int(time.time() * 1000), **more)  # fmt: skip
    assert made is not None
    return made


def until(check, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "it did not come true in time"
        time.sleep(0.001)


class Jobs:
    """A pool that runs its jobs when the test says so."""

    def __init__(self):
        self.waiting: list = []

    def submit(self, job) -> None:
        self.waiting.append(job)

    def run(self) -> None:
        while self.waiting:
            self.waiting.pop(0)()


def test_the_caller_only_leaves_it_and_one_job_sends_what_waits():
    jobs, posted = Jobs(), []
    outlet = Outlet(jobs.submit, lambda batch: posted.append(batch) or inbox.TAKEN)
    assert all(outlet.put(message(n)) for n in range(25))
    assert posted == [] and len(jobs.waiting) == 1, "one job, however many wait"
    jobs.run()
    assert [len(batch) for batch in posted] == [10, 10, 5]
    assert outlet.put(message(26)) and len(jobs.waiting) == 1, "and the next starts a new one"


@pytest.mark.parametrize("outcome", [inbox.OFF, inbox.AGAIN, inbox.REFUSED])
def test_after_off_or_a_failure_nothing_is_offered_for_a_minute(outcome):
    jobs, clock, posted = Jobs(), [100.0], []
    outlet = Outlet(jobs.submit, lambda batch: posted.append(batch) or outcome, lambda: clock[0])
    for n in range(15):
        outlet.put(message(n))
    jobs.run()
    assert len(posted) == 1, "what waited is let go: Telegram has it"
    clock[0] += tell.QUIET_S - 1
    assert outlet.put(message(99)) is False and jobs.waiting == []
    clock[0] += 2
    assert outlet.put(message(100)) is True and len(jobs.waiting) == 1


def test_a_failure_of_the_job_or_of_the_pool_never_reaches_the_caller(monkeypatch, caplog):
    def broken(_job):
        raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(tell, "OUTLET", Outlet(broken, lambda batch: inbox.TAKEN))
    assert tell.tell("automation", "t", "l", key="1") is False
    jobs = Jobs()

    def bug(_batch):
        raise ValueError("a bug")

    monkeypatch.setattr(tell, "OUTLET", Outlet(jobs.submit, bug))
    assert tell.tell("automation", "t", "l", key="2") is True
    jobs.run()
    assert tell.tell("no such kind", "t", "l", key="3") is False
    assert "could not be offered" in caplog.text


def test_what_waits_is_bounded_and_the_newest_stay():
    jobs, posted = Jobs(), []
    outlet = Outlet(jobs.submit, lambda batch: posted.extend(batch) or inbox.TAKEN)
    made = [message(n) for n in range(tell.WAITING_MAX + 7)]
    for each in made:
        outlet.put(each)
    jobs.run()
    assert posted == made[7:]


def test_many_threads_at_once_lose_nothing_and_never_run_two_jobs(monkeypatch):
    monkeypatch.setattr(tell, "WAITING_MAX", 5000)  # more than the 960 of this test
    busy, most, sent, lock = [0], [0], [], threading.Lock()

    def post(batch):
        with lock:
            busy[0] += 1
            most[0] = max(most[0], busy[0])
        time.sleep(0.0005)
        with lock:
            busy[0] -= 1
            sent.extend(each["id"] for each in batch)
        return inbox.TAKEN

    with ThreadPoolExecutor(5) as pool:
        outlet = Outlet(pool.submit, post)
        start = threading.Barrier(16)

        def caller(who: int) -> None:
            start.wait()
            for n in range(60):
                outlet.put(message(who * 1000 + n))

        threads = [threading.Thread(target=caller, args=(who,)) for who in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        until(lambda: len(sent) >= 16 * 60)
    assert most[0] == 1 and len(sent) == len(set(sent)) == 16 * 60


def test_a_message_that_comes_as_the_job_ends_is_not_left_behind():
    """Under gthread callers are real threads. A put between the job's last look and its end sees a
    job at work and starts none: the end is decided under the lock the put takes, so that cannot
    be (with the flag cleared outside it, this test finds messages nobody sends)."""
    sent, looked = [], threading.Event()

    def post(batch):
        sent.extend(each["id"] for each in batch)
        looked.set()
        return inbox.TAKEN

    with ThreadPoolExecutor(5) as pool:
        outlet = Outlet(pool.submit, post)
        for n in range(200):
            looked.clear()
            outlet.put(message(2 * n))
            assert looked.wait(5)
            time.sleep((n % 8) * 0.0001)  # now the job looks again, finds nothing and ends
            outlet.put(message(2 * n + 1))
            until(lambda n=n: len(sent) == 2 * n + 2)


def test_it_goes_to_the_inbox_and_the_phone_gets_it(tmp_path, monkeypatch):
    """The real post, sealed from this server's pepper, against the real service."""
    fake, mine = FakePushService(), Phone(1)
    settings = settings_for(tmp_path)
    monkeypatch.setenv("SUDARSHAN_PUSH_API_URL", f"http://127.0.0.1:{settings.http_port}")
    client = httpx.Client(trust_env=False)
    monkeypatch.setattr(tell, "get_httpx_client", lambda: client)
    held: dict = {}

    async def serve() -> None:
        service = held["service"] = Service(
            settings, keys_for(os.environ["API_KEY_PEPPER"]), http=fake.http
        )
        held["loop"] = asyncio.get_running_loop()
        await service.run()

    thread = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
    thread.start()

    def on_loop(op: str, args: dict) -> dict:
        service = held["service"]
        asked = asyncio.run_coroutine_threadsafe(service.handlers[op](args, "owner"), held["loop"])
        return asked.result(10)

    try:
        until(lambda: getattr(held.get("service"), "state", "") == "running")
        assert tell._post([message(1)]) == inbox.TAKEN, "taken, and not sent: its kind is off"
        key = held["service"].vapid.public_key
        on_loop("device_put", mine.args(key))
        on_loop("settings_set", {"version": 1, "kinds": {"automation": True}, "hide": False})
        assert tell._post([message(2, url="/automation")]) == inbox.TAKEN
        until(lambda: len(fake.seen) == 1)
        (got,) = fake.read_by(mine)
        assert got["title"] == f"An alert was not sent · {contract.BRAND}"
        assert (got["body"], got["url"]) == ("ORB: it came 45 s late.", "/automation")
        assert tell._post([message(2)]) == inbox.TAKEN and len(fake.seen) == 1, "once"
    finally:
        held["loop"].call_soon_threadsafe(held["service"].stop)
        thread.join(15)
    assert tell._post([message(3)]) == inbox.AGAIN, "nobody listens: nothing is posted"
    client.close()


def test_a_failed_login_is_told_and_a_test_of_it_is_not(monkeypatch):
    from blueprints import sudarshan_autologin as autologin

    told = []
    monkeypatch.setattr(tell, "tell", lambda *args, **more: told.append((args, more)) or True)
    text = (
        "सुदर्शन / SUDARSHAN\nUpstox auto-login failed. Could not reach Upstox. "
        "Will try again at 08:45."
    )
    autologin._tell_phone({"kind": "scheduled", "run_id": "r1"}, text)
    autologin._tell_phone({"kind": "test", "run_id": "r2"}, text)
    autologin._tell_phone({"kind": "scheduled"}, "")
    ((args, more),) = told
    assert args == (
        "server",
        "Upstox login failed",
        "Could not reach Upstox. Will try again at 08:45.",
    )
    assert more["url"] == "/autologin" and more["urgent"] is True and more["key"] == "autologin:r1"


def test_an_automation_notice_goes_after_telegrams_and_whatever_became_of_it(monkeypatch):
    from sudarshan.automation import telegram

    order = []
    notices = telegram.Notices(send=lambda text: order.append(("telegram", text)),
                               phone=lambda *args: order.append(("phone", args)))  # fmt: skip
    assert notices.tell(3, "late", "ORB: it came late.") is True
    assert order == [
        ("telegram", "ORB: it came late."),
        ("phone", (3, "late", "ORB: it came late.")),
    ]
    assert notices.tell(3, "late", "ORB: again.") is False and len(order) == 2, "a minute's one"

    def broken(_text):
        raise RuntimeError("the pool is closing")

    notices = telegram.Notices(send=broken, phone=lambda *args: order.append(("phone", args)))
    assert notices.tell(4, "late", "x") is False and order[-1] == ("phone", (4, "late", "x"))
    told = []
    monkeypatch.setattr(tell, "tell", lambda *args, **more: told.append((args, more)))
    telegram._to_phone(3, "late", "ORB: it came late.")
    telegram._to_phone(3, "switched", "ORB is Stopped. Changed from Telegram.")
    assert [args[1] for args, _ in told] == ["An alert was not sent", "Automation notice"]
    assert told[0][1]["tag"] != told[1][1]["tag"] and "ORB" not in told[0][0][1]


def test_the_app_never_talks_to_a_push_service():
    """Point 6 of D13: in OpenAlgo's process only the bridge and this module know the feature, and
    neither imports the sender or names a push service."""
    for name in ("sudarshan/push/owner/tell.py", "sudarshan/push/owner/inbox.py"):
        source = (REPO / name).read_text(encoding="utf-8")
        named = {
            alias.name
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.ImportFrom | ast.Import)
            for alias in node.names
        }
        assert not named & {"PushSender", "make_http", "webpush", "Vapid", "Subscription"}, name
        assert "https://" not in source and "googleapis" not in source, name
