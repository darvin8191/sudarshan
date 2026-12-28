"""Legs placed together under a real eventlet hub (M11.7): one claim however greenlets and real
threads meet, and the waits between looks never stop the worker. In a subprocess, because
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

from sudarshan.books import legs

ticks = []
def ticker():
    while True:
        ticks.append(time.monotonic())
        eventlet.sleep(0.01)
eventlet.spawn(ticker)

def legs_of(bought="A", sold="B"):
    return [legs.Leg("NFO", name, side, 65, "NRML", "MARKET", 0.0)
            for name, side in ((bought, "BUY"), (sold, "SELL"))]

# 1. one claim, forty greenlets and four real threads at once
won, refused = [], []
def take(n):
    run = legs.Run("request-%04d" % n, "live", legs_of(), at=1.0)
    try:
        if legs.RUNS.begin(run, again=False) is None:
            won.append(run)
    except legs.Refused:
        refused.append(n)
threads = [real.Thread(target=take, args=(100 + n,)) for n in range(4)]
pool = eventlet.GreenPool(40)
for each in threads:
    each.start()
for n in range(40):
    pool.spawn(take, n)
pool.waitall()
deadline = time.monotonic() + 5
while any(each.is_alive() for each in threads) and time.monotonic() < deadline:
    eventlet.sleep(0.01)
stuck = sum(each.is_alive() for each in threads)
legs.RUNS.end(won[0])

# 2. a set whose bought leg fills after 1.2 s: the hub keeps running through the waits
class Pipe:
    api_key = token = ""
    def __init__(self, fills_after):
        self.sent, self.began, self.fills_after = [], time.monotonic(), fills_after
    def send(self, order):
        eventlet.sleep(0.05)
        self.sent.append(order["symbol"])
        return True, {{"orderid": order["symbol"]}}, 200
    def look(self, wanted):
        filled = time.monotonic() - self.began > self.fills_after
        return {{i: legs._seen("complete" if filled else "open", q if filled else 0, q, 1.0, "")
                 for i, q in wanted.items()}}
# A set here writes to the error log: this Pipe has no broker whose books say whether a leg closes a
# position. The first such line loads Flask and its kin (116 modules, 0.3 s from a cold disk), which
# the app has loaded long before, so one set goes before the one that is timed.
first = legs.Run("request-9998", "live", legs_of("C", "D"), at=9998.0)
legs.RUNS.begin(first, again=True)
legs._place_all(first, Pipe(0))
legs.RUNS.end(first)
pipe, run = Pipe(1.2), legs.Run("request-9999", "live", legs_of(), at=9999.0)
legs.RUNS.begin(run, again=True)
start = time.monotonic()
stopped = legs._place_all(run, pipe)
end = time.monotonic()
gaps = [b - a for a, b in zip(ticks, ticks[1:]) if start < b < end]
print(json.dumps({{"won": len(won), "refused": len(refused), "stuck": stuck, "sent": pipe.sent,
    "stopped": stopped, "states": [leg.state for leg in run.legs],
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
    assert (said["won"], said["refused"], said["stuck"]) == (1, 43, 0)
    assert said["sent"] == ["A", "B"] and said["stopped"] == ["", None]
    assert said["states"] == ["filled", "filled"] and 1.2 <= said["took"] < 6
    assert said["worst_gap"] < 0.25
