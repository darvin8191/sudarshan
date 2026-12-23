"""D25: the report of the install's last step: it says what is wrong, and changes nothing."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from sudarshan.switches import check
from sudarshan.switches.root import helper
from sudarshan.switches.state import WATCHER

ROOT = Path(helper.__file__).resolve().parent
REPO = ROOT.parents[2]


@pytest.fixture
def installed(server):
    """The owner's four steps, done. The program is this test's own account's, taken as root's."""
    server.install()
    ours = server.app / "sudarshan" / "switches" / "root"
    ours.mkdir(parents=True)
    for name in ("helper.py", WATCHER, check.SERVICE):
        shutil.copy(ROOT / name, ours / name)
    for name in (WATCHER, check.SERVICE):
        shutil.copy(ROOT / name, server.root / "units" / name)
    (server.root / "units/multi-user.target.wants" / check.SERVICE).symlink_to("../x")
    server.program = server.root / "sbin-sudarshan-switches"
    shutil.copy(ROOT / "helper.py", server.program)
    server.program.chmod(0o755)
    server.watcher = "active"
    return server


def report(server, root: int | None = None) -> dict[str, bool]:
    seen = server.seen()
    asked = []

    def control(*words):
        asked.append(words)
        assert words[0] == "show", "it only asks"
        return server.watcher if words[-1] == WATCHER else server._control(*words)

    seen.control = control
    before = {path: path.lstat().st_mtime_ns for path in server.root.rglob("*")}
    lines = check.look(seen, server.program, os.geteuid() if root is None else root)
    assert {path: path.lstat().st_mtime_ns for path in server.root.rglob("*")} == before
    assert asked, "it asked systemd"
    return {text: ok for ok, text in lines}


def failing(server) -> list[str]:
    return [text for text, ok in report(server).items() if not ok]


needs_root = pytest.mark.skipif(os.geteuid() != 0, reason="needs root to give a file away")


def test_a_whole_install_passes_every_line(installed):
    lines = report(installed)
    assert all(lines.values()) and len(lines) == 7, lines


def test_a_program_that_is_not_roots_fails(installed):
    lines = report(installed, root=os.geteuid() + 1)
    assert [text for text, ok in lines.items() if not ok] == [
        "Somebody other than root could change the program. Do steps 1 to 3 of the README again."
    ]


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        (lambda s: s.program.unlink(), "The program is not installed."),
        (lambda s: s.program.chmod(0o775), "Somebody other than root could change the program."),
        (lambda s: s.program.write_text("#!/bin/sh\n"), "The program is not this release's."),
        (lambda s: (s.root / "units" / WATCHER).unlink(), "sudarshan-switches.path is not installed."),
        (lambda s: (s.root / "units" / check.SERVICE).write_text("[Service]\n"),
         "sudarshan-switches.service is not this release's."),
        (lambda s: (s.root / "units/multi-user.target.wants" / WATCHER).unlink(),
         "sudarshan-switches.path does not start with the server."),
        (lambda s: setattr(s, "watcher", "failed"), "The watcher is not running."),
        (lambda s: (s.state / "state.json").unlink(), "The program has not run yet."),
        (lambda s: (s.state / "state.json").write_text('{"switches": {"tax": ["off", "on"]}}'),
         "The program last ran as another release's."),
        (lambda s: s.up.update(alerts=False), "The alerts service is not running"),
        pytest.param(lambda s: os.chown(s.asks, 12345, 0), "This account cannot leave a request",
                     marks=needs_root),
    ],
)  # fmt: skip
def test_each_thing_that_can_be_wrong_is_said_with_what_to_do(installed, spoil, says):
    spoil(installed)
    said = failing(installed)
    assert any(text.startswith(says) for text in said), said
    assert all(text.rstrip(".").count(".") >= 1 or ":" in text for text in said), (
        "and the next step"
    )


def test_it_runs_as_the_step_says_and_reports_a_server_without_it(tmp_path):
    """The command itself, on a machine that has none of it: nothing but FAIL lines, no trace."""
    done = subprocess.run(
        [sys.executable, "-m", "sudarshan.switches.check"],
        cwd=REPO, capture_output=True, text=True, timeout=60,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )  # fmt: skip
    lines = done.stdout.splitlines()
    assert done.returncode == 1 and done.stderr == "" and len(lines) == 7
    assert all(line[:6] in ("PASS  ", "FAIL  ") for line in lines)
    assert "FAIL  The program is not installed. Do steps 1 to 3 of the README again." in lines
