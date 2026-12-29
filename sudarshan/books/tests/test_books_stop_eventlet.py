"""The watch of the scalping terminal's stops under a real eventlet hub (M6.9, v0.29.0): a late read and
the wait for a feed never stop the worker, and two greenlets on one stop send one close and tell the
owner once.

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
from approvals_world import KEY, LOT, refusal
from stop_watch import hold_and_watch

import eventlet.event
import eventlet.patcher
import restx_api  # noqa: F401
from services import scalping_risk_monitor_service as service
from sudarshan.books import stop_done, stop_told

stop_done.LOOKS_S, stop_done.EVERY_S = (0.05,), 0.05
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

# 2. two greenlets work on it at the same moment, refused, and then not
upstox.down = set()
state = dict(monitor._states[watch.key])
def both():
    upstox.on = {{"place": [lambda: time.sleep(0.3)]}}
    work = lambda: monitor._exit_and_after(watch.key, dict(state), "sl", 100.0)
    pair = [eventlet.spawn(work) for _ in "ab"]
    for each in pair:
        each.wait()
upstox.says = [refusal(), refusal()]
both()
said["refused"] = [watch.set(), world.net(), len(watch.told)]
world.sent_now()
upstox.says = []
both()
said["closed"] = [watch.set(), world.net(), world.sent_now(), len(watch.told)]

# and the record of what he was told, asked by greenlets and by real threads at once
hits, told = stop_told.Hits(), []
def fail():
    for _each in range(200):
        first = stop_told._Kept(0.0, 0.0, 100.0, 0.0)
        if hits.failed(("a stop",), stop_told.REFUSED, first, 1.0):
            told.append(1)
threads = [eventlet.patcher.original("threading").Thread(target=fail) for _ in range(4)]
for each in threads:
    each.start()
pool = eventlet.GreenPool(20)
for _ in range(20):
    pool.spawn(fail)
pool.waitall()
for each in threads:
    while each.is_alive():
        eventlet.sleep(0.01)
said["told"] = len(told)

# and a close that Upstox does not answer: told by the prices that come meanwhile, the hub running
watch = hold_and_watch(world, "auto")
monitor._dispatch_exit = types.MethodType(service.ScalpingRiskMonitor._dispatch_exit, monitor)
stop_told.WAIT_S = 0.2
answer = eventlet.event.Event()
upstox.on = {{"place": [answer.wait]}}
until = time.monotonic() + 60
while not watch.told and time.monotonic() < until:
    watch.tick()
    eventlet.sleep(0.01)
for _each in range(5):
    watch.tick()
    eventlet.sleep(0.01)
said["out"] = [len(watch.told), "has not answered its close" in watch.told[0]]
answer.send()
until = time.monotonic() + 60
while len(watch.told) < 2 and time.monotonic() < until:
    eventlet.sleep(0.01)
said["after"] = [watch.set(), world.net(), len(watch.told)]

# 3. taken by Upstox and not filled: looked at again and again, the hub runs, and rejected it is set again
watch = hold_and_watch(world, "auto")
monitor._dispatch_exit = types.MethodType(service.ScalpingRiskMonitor._dispatch_exit, monitor)
upstox.fills = [0]
world.sent_now()
watch.tick()
said["looked"] = [others_ran(lambda: eventlet.sleep(1.0)) >= 10, watch.set(), world.net()]
watch.tick()  # a price meanwhile sends nothing beside it
upstox.orders[-1].update(status="rejected", pending_quantity=0)
until = time.monotonic() + 60
while watch.key not in monitor._states and time.monotonic() < until:
    eventlet.sleep(0.01)
said["looked"] += [world.sent_now(), watch.set(), world.net()]

# 4. started before the feed is there: it waits, the hub runs, and a stop saved ends the wait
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


def test_two_greenlets_on_one_stop_send_one_close_and_tell_him_once(said):
    assert said["refused"] == [True, 65, 1]
    assert said["closed"] == [
        False,
        0,
        [["SELL", 65, "MARKET"]],
        2,
    ]  # and that it has gone after all
    assert said["told"] == 1


def test_a_close_that_is_not_answered_is_told_once_while_it_is_out(said):
    assert said["out"] == [1, True]
    assert said["after"] == [False, 0, 2]


def test_a_close_that_is_looked_after_leaves_the_hub_running(said):
    assert said["looked"] == [True, False, 65, [["SELL", 65, "MARKET"]], True, 65]


def test_the_wait_for_a_feed_leaves_the_hub_running_and_hears_a_stop_that_is_saved(said):
    assert said["waits"] >= 10
    assert said["heard"] == [False, ["NIFTY31DEC3025900CE"]]


NO_FEED = """
import sys
if {patched}:
    import eventlet
    eventlet.monkey_patch()
import json, os, socket, threading, time
sys.path.insert(0, {repo!r})
from services import websocket_client as feeds

feeds.WebSocketClient.CONNECT_TIMEOUT_SECONDS = 0.1
with socket.socket() as free:
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]


def open_after(clients):
    for _each in range(clients):
        try:
            feeds.get_websocket_client("a key", port=port)
        except ConnectionError:
            pass
    time.sleep(0.5)
    return [len(os.listdir("/proc/self/fd")), len(threading.enumerate())]


said = [open_after(2), open_after(10)]
beside = []
other = threading.Thread(target=lambda: beside.append(True))  # the server's own hub still turns
other.start()
other.join(5)
print("SAID " + json.dumps([*said, beside]), flush=True)
os._exit(0)
"""


@pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="counts what the process has open")
@pytest.mark.parametrize("patched", [True, False], ids=["eventlet", "real threads"])
def test_a_feed_that_is_not_there_costs_nothing_however_often_it_is_asked_for(tmp_path, patched):
    """The watch asks for a new client every minute while there is none. Under eventlet each left a
    descriptor open for good: over a weekend with no broker login, all the process may have."""
    env = {
        "PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "LOG_DIR": str(tmp_path),
        "API_KEY_PEPPER": "d" * 64, "APP_KEY": "2" * 48, "LOG_TO_FILE": "False",
        "DATABASE_URL": f"sqlite:///{tmp_path}/a.db",
    }  # fmt: skip
    done = subprocess.run(
        [sys.executable, "-c", NO_FEED.format(repo=str(REPO), patched=patched)],
        capture_output=True, text=True, timeout=120, env=env, cwd=tmp_path,
    )  # fmt: skip
    line = next((each for each in done.stdout.splitlines() if each.startswith("SAID ")), None)
    assert line, done.stderr[-4000:]
    few, many, beside = json.loads(line.removeprefix("SAID "))
    assert many == few and beside == [True]
