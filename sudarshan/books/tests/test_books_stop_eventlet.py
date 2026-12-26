"""The watch of the scalping terminal's stops under a real eventlet hub (M6.9, v0.29.0): a late read and
the wait for a feed never stop the worker, and two greenlets on one stop send one close.

In a subprocess, because ``monkey_patch()`` is global and cannot be undone (CLAUDE.md, "It cannot be
caught locally"). The world is the one of the other tests (`approvals_world.py`), on databases of its own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip(
    "eventlet", reason="eventlet is installed by the production installer, not by pyproject"
)

REPO = Path(__file__).resolve().parents[3]

SCRIPT = """
import eventlet
eventlet.monkey_patch()
import json, sys, time, types
sys.path[:0] = [{repo!r}, {tests!r}]

import pytest
import approvals_world
from approvals_world import KEY, LOT
from stop_watch import hold_and_watch

import restx_api  # noqa: F401
from services import scalping_risk_monitor_service as service

ticks, said = [], {{}}
def ticker():
    while True:
        ticks.append(1)
        eventlet.sleep(0.01)

def others_ran(call):  # how often another greenlet had its turn meanwhile: 100 a second at most
    before = len(ticks)
    call()
    return len(ticks) - before

world = approvals_world.Live(pytest.MonkeyPatch())
upstox, monitor = world.upstox, service.ScalpingRiskMonitor()
watch = hold_and_watch(world, "auto")
eventlet.spawn(ticker)
eventlet.sleep(0.05)

# 1. the positions answer after a second, and then not at all: the stop stays, the hub runs
upstox.on = {{"positions": [lambda: time.sleep(1.0)]}}
upstox.down = {{"positions"}}
said["late"] = others_ran(watch.tick)
said["stayed"] = [watch.set(), world.net(), world.sent_now()]

# 2. two greenlets work on it at the same moment
upstox.down = set()
state = dict(monitor._states[watch.key])
upstox.on = {{"place": [lambda: time.sleep(0.3)]}}
both = [eventlet.spawn(monitor._exit_worker, watch.key, dict(state), "sl", 100.0) for _ in "ab"]
for each in both:
    each.wait()
said["closed"] = [watch.set(), world.net(), world.sent_now()]

# 3. started before the feed is there: it waits, the hub runs, and a stop saved ends the wait
watch = hold_and_watch(world, "auto")
service.SYNC_AGAIN_SEC = 3600.0
service.SYNC_AGAIN_AT_MOST_SEC = 3600.0
there = []
def client(_key):
    if not there:
        raise ConnectionError("no feed")
    return watch.feed
import services.websocket_client as feeds
feeds.get_websocket_client = client
monitor._ws, monitor._resolve_api_key = None, lambda: KEY
monitor.request_sync = types.MethodType(service.ScalpingRiskMonitor.request_sync, monitor)
monitor.start()
said["waits"] = others_ran(lambda: eventlet.sleep(1.0))
worker = monitor._sync_thread
there.append(True)
monitor.request_sync()
asked = time.monotonic()
while worker.is_alive() and time.monotonic() - asked < 60:
    eventlet.sleep(0.01)
said["heard"] = [worker.is_alive(), sorted(watch.feed.on)]
monitor.stop()
print("SAID " + json.dumps(said), flush=True)
"""


@pytest.fixture(scope="module")
def said(tmp_path_factory) -> dict:
    home = tmp_path_factory.mktemp("eventlet")
    env = {
        "PATH": os.environ.get("PATH", ""), "HOME": str(home), "LOG_DIR": str(home),
        "API_KEY_PEPPER": "d" * 64, "APP_KEY": "2" * 48, "LOG_TO_FILE": "False",
        "DATABASE_URL": f"sqlite:///{home}/a.db", "SANDBOX_DATABASE_URL": f"sqlite:///{home}/s.db",
        "LOGS_DATABASE_URL": f"sqlite:///{home}/l.db",
        "LATENCY_DATABASE_URL": f"sqlite:///{home}/t.db",
        "HEALTH_DATABASE_URL": f"sqlite:///{home}/h.db",
    }  # fmt: skip
    script = SCRIPT.format(repo=str(REPO), tests=str(Path(__file__).parent))
    done = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, timeout=240, env=env, cwd=home,
    )  # fmt: skip
    line = next((each for each in done.stdout.splitlines() if each.startswith("SAID ")), None)
    assert line, done.stderr[-4000:]
    return json.loads(line.removeprefix("SAID "))


def test_a_read_that_answers_late_or_never_leaves_the_stop_and_the_hub_running(said):
    assert said["stayed"] == [True, 65, []]
    assert said["late"] >= 10


def test_two_greenlets_on_one_stop_send_one_close(said):
    assert said["closed"] == [False, 0, [["SELL", 65, "MARKET"]]]


def test_the_wait_for_a_feed_leaves_the_hub_running_and_hears_a_stop_that_is_saved(said):
    assert said["waits"] >= 10
    assert said["heard"] == [False, ["NIFTY31DEC3025900CE"]]
