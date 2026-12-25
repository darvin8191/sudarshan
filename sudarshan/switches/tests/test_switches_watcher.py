"""D25: whether the watcher runs is asked of systemd, seldom, and without holding anybody up."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from sudarshan.switches import state, watcher
from sudarshan.switches.root import helper
from sudarshan.tests.fdwatch import FdWatch

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def systemctl(tmp_path, monkeypatch):
    """``systemctl(script)``: a program of the test's own in systemctl's place."""
    monkeypatch.setattr(watcher, "_last", None)

    def put(script: str) -> Path:
        path = tmp_path / "systemctl"
        path.write_text(f"#!/bin/sh\necho \"$*\" >> '{tmp_path}/asked'\n{script}\n")
        path.chmod(0o755)
        monkeypatch.setattr(helper, "SYSTEMCTL", str(path))
        return tmp_path / "asked"

    return put


@pytest.mark.parametrize(
    ("status", "says"), [(0, True), (3, False), (4, False), (1, None), (127, None)]
)
def test_the_answer_is_systemds(systemctl, status, says):
    asked = systemctl(f"exit {status}")
    assert watcher.runs() is says
    assert asked.read_text() == "is-active --quiet sudarshan-switches.path\n"


def test_a_machine_without_systemd_does_not_say(monkeypatch, tmp_path):
    monkeypatch.setattr(watcher, "_last", None)
    monkeypatch.setattr(helper, "SYSTEMCTL", str(tmp_path / "none"))
    assert watcher.runs() is None


def test_it_is_asked_once_a_quarter_of_a_minute_however_often_the_page_reads(
    systemctl, monkeypatch
):
    asked = systemctl("exit 0")
    assert [watcher.runs() for _ in range(50)] == [True] * 50
    assert len(asked.read_text().splitlines()) == 1
    later = time.monotonic() + watcher.KEEP_S + 1
    monkeypatch.setattr(watcher.time, "monotonic", lambda: later)
    systemctl("exit 3")
    assert watcher.runs() is False and len(asked.read_text().splitlines()) == 2


def test_one_that_hangs_is_ended_and_nothing_of_it_is_left(systemctl):
    systemctl("exec sleep 60")
    watch, began = FdWatch(), time.monotonic()
    assert watcher.ask(wait_s=0.3) is None
    assert time.monotonic() - began < 2
    with pytest.raises(ChildProcessError):
        os.waitpid(-1, os.WNOHANG)  # no child of this process is left
    watch.assert_clean()


def test_it_is_what_the_page_asks():
    assert state.Seen().watched is watcher.runs and state.WATCHER == watcher.WATCHER


def test_the_apps_one_worker_serves_the_others_meanwhile(tmp_path):
    """Under eventlet, the production worker: a wait inside C would stop every request, an order's
    too. In a process of its own, because monkey_patch() cannot be undone."""
    pytest.importorskip("eventlet")
    slow = tmp_path / "systemctl"
    slow.write_text("#!/bin/sh\nexec sleep 60\n")
    slow.chmod(0o755)
    code = f"""
        import eventlet
        eventlet.monkey_patch()
        import time
        from sudarshan.switches import watcher
        from sudarshan.switches.root import helper
        helper.SYSTEMCTL = {str(slow)!r}
        ticks = []
        def tick():
            while True:
                ticks.append(time.monotonic())
                eventlet.sleep(0.02)
        eventlet.spawn(tick)
        eventlet.sleep(0)
        said = watcher.ask(wait_s=1.0)
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        print(said, len(ticks) > 15, max(gaps) < 0.5)
    """
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=REPO, text=True,
                          capture_output=True, timeout=60)  # fmt: skip
    assert done.stdout.split() == ["None", "True", "True"], done.stdout + done.stderr
