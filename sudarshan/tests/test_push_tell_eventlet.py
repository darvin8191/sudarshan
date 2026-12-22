"""``tell`` under eventlet (D13): a phone service that takes a request and never answers holds
nothing up. The caller has its answer at once, the hub keeps running, and Telegram's messages, on
the same pool, go out as they always did. In a subprocess, because ``monkey_patch()`` cannot be
undone; the first test shows the measurement would catch a blocked hub."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip(
    "eventlet", reason="eventlet is installed by the production installer, not by pyproject"
)

REPO = Path(__file__).resolve().parents[2]
PREAMBLE = """
import eventlet
eventlet.monkey_patch()

import json, os, sys, time
sys.path.insert(0, {repo!r})
os.environ.update({{
    "API_KEY_PEPPER": "f" * 64, "APP_KEY": "test-only-app-key-" + "0" * 32,
    "DATABASE_URL": "sqlite:///" + os.path.join(os.getcwd(), "openalgo-test.db"),
    "LOG_DIR": os.path.join(os.getcwd(), "log"), "LOG_TO_FILE": "False",
}})
for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
    del os.environ[name]
import dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False
dotenv.main.load_dotenv = dotenv.load_dotenv

# no connection to anywhere but this machine, a proxy on it included
from eventlet.greenio import base as greenio
real_connect = greenio.GreenSocket.connect
allowed = set()

def connect(self, address):
    if isinstance(address, tuple) and (address[0] != "127.0.0.1" or address[1] not in allowed):
        raise OSError("refused by the test: " + repr(address))
    return real_connect(self, address)

greenio.GreenSocket.connect = connect
ticks = []

def ticker():
    while True:
        ticks.append(time.monotonic())
        eventlet.sleep(0.02)

eventlet.spawn(ticker)
eventlet.sleep(0.1)

def widest_gap(start, end):
    inside = [start] + [t for t in ticks if start < t < end] + [end]
    return max(b - a for a, b in zip(inside, inside[1:]))
"""


def run(body: str, tmp_path) -> dict:
    script = PREAMBLE.format(repo=str(REPO)) + textwrap.dedent(body)
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=90, cwd=tmp_path
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_blocking_wait_would_be_seen(tmp_path):
    result = run(
        """
        import eventlet.patcher
        start = time.monotonic()
        eventlet.patcher.original("time").sleep(0.7)
        print(json.dumps({"gap": widest_gap(start, time.monotonic())}))
        """,
        tmp_path,
    )
    assert result["gap"] >= 0.7


def test_a_stuck_phone_service_holds_up_neither_the_caller_nor_telegram(tmp_path):
    result = run(
        """
        listener = eventlet.listen(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        allowed.add(port)
        os.environ["SUDARSHAN_PUSH_API_URL"] = f"http://127.0.0.1:{port}"
        held = []

        def accept():
            while True:
                held.append(listener.accept()[0])  # taken, and never answered

        eventlet.spawn(accept)
        from services.telegram_alert_service import alert_executor
        from sudarshan.push.owner import tell

        calls, start = [], time.monotonic()
        for n in range(5):
            began = time.monotonic()
            taken = tell.tell("automation", "An alert was not sent", f"line {n}", key=str(n))
            calls.append((time.monotonic() - began, taken))
        while not held and time.monotonic() - start < 5:
            eventlet.sleep(0.01)
        # the post is stuck from here: Telegram's messages go on the same pool
        sent = []
        asked = time.monotonic()
        for n in range(20):
            alert_executor.submit(lambda: sent.append(time.monotonic() - asked))
        while len(sent) < 20 and time.monotonic() - asked < 5:
            eventlet.sleep(0.01)
        while tell.OUTLET._working and time.monotonic() - start < 10:
            eventlet.sleep(0.02)
        ended = time.monotonic()
        later = tell.tell("automation", "An alert was not sent", "after", key="after")
        eventlet.sleep(0.3)
        print(json.dumps({
            "slowest_call": max(c[0] for c in calls), "taken": [c[1] for c in calls],
            "posts": len(held), "telegram": max(sent), "held_s": ended - start,
            "gap": widest_gap(start, ended), "later": later, "after": len(held),
        }))
        """,
        tmp_path,
    )
    assert result["taken"] == [True] * 5 and result["posts"] == 1, "one post, one worker"
    assert result["telegram"] < 0.5, "Telegram did not wait for the phone"
    assert result["held_s"] < 5.0 and result["gap"] < 0.6, "and the hub ran on"
    assert result["later"] is False and result["after"] == 1, "quiet for a minute after it"
