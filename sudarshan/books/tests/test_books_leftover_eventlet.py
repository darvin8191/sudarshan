"""The leftover cancel under a real eventlet hub (M5.20, N10.4): one claim however greenlets and
real threads meet, and a slow Upstox never stops the worker. In a subprocess, because
``monkey_patch()`` is global and cannot be undone (CLAUDE.md, "It cannot be caught locally")."""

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
import json, sys, time
sys.path.insert(0, {repo!r})
import eventlet.patcher
real = eventlet.patcher.original("threading")

from sudarshan.books import leftover_cancel, leftover_rule as rule, leftover_books as books

ticks = []
def ticker():
    while True:
        ticks.append(time.monotonic())
        eventlet.sleep(0.01)
eventlet.spawn(ticker)

# 1. one claim, forty greenlets and four real threads at once
won = []
def take():
    if leftover_cancel.CLAIMS.take("live", "S"):
        won.append(1)
threads = [real.Thread(target=take) for _ in range(4)]
pool = eventlet.GreenPool(40)
for each in threads:
    each.start()
for _ in range(40):
    pool.spawn(take)
pool.waitall()
deadline = time.monotonic() + 5
while any(each.is_alive() for each in threads) and time.monotonic() < deadline:
    eventlet.sleep(0.01)
stuck = sum(each.is_alive() for each in threads)

# 2. two questions over a slow Upstox: one cancel, and the hub keeps running
o, f = rule.Order, rule.Fill
def book():
    eventlet.sleep(0.2)  # a read of Upstox: cooperative network I/O
    return books.Books({{"MIS": 0}}, [
        o("E", "BUY", "market", "MIS", 65, 65, "complete", 1, 1, "app"),
        o("K", "SELL", "stop", "MIS", 65, 0, "working", 2, 2, "app"),
        o("T", "SELL", "limit", "MIS", 65, 65, "complete", 3, 9, "app"),
    ], [f("E", "BUY", "MIS", 65, 1), f("T", "SELL", "MIS", 65, 9)], {{}}, frozenset({{"MIS"}}))
sent = []
class Pipe:
    def read(self, exchange, symbol):
        return book()
    def sourced(self, found, order_ids):
        return found
    def cancel(self, order_id):
        eventlet.sleep(0.3)
        sent.append(order_id)
        return True, 200
leftover_cancel._now = lambda: 10
start = time.monotonic()
said = list(eventlet.GreenPool(2).starmap(
    lambda *a: leftover_cancel._handle("live", "NFO", "X", None, Pipe()), [(), ()]))
end = time.monotonic()
gaps = [b - a for a, b in zip(ticks, ticks[1:]) if start < b < end]
print(json.dumps({{"won": len(won), "stuck": stuck, "sent": sent,
    "said": sorted(r["outcome"] for a in said for r in a["results"]),
    "worst_gap": max(gaps), "took": end - start}}))
"""


def test_one_claim_and_a_hub_that_keeps_running(tmp_path):
    env = {
        "PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path),
        "API_KEY_PEPPER": "d" * 64, "APP_KEY": "2" * 48, "LOG_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite:///{tmp_path}/a.db", "LOG_TO_FILE": "False",
        "SANDBOX_DATABASE_URL": f"sqlite:///{tmp_path}/s.db",
    }  # fmt: skip
    done = subprocess.run(
        [sys.executable, "-c", SCRIPT.format(repo=str(REPO))],
        capture_output=True, text=True, timeout=120, env=env, cwd=tmp_path,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    said = json.loads(done.stdout.strip().splitlines()[-1])
    assert said["won"] == 1 and said["stuck"] == 0
    assert said["sent"] == ["K"] and said["said"] == ["asked_before", "cancelled"]
    assert said["took"] < 2.0  # side by side, not one behind the other
    assert said["worst_gap"] < 0.25
