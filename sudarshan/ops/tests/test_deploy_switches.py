"""D25: the deploy tool and the settings helper of the Features page (sudarshan/switches).

The helper runs as root, so the owner installs it once by hand. Where he has, an install brings it to
the release, read from GitHub at the tag and checked as the tool checks itself; where he has not,
nothing of it is fetched or written. Whatever goes wrong with it, the installed one stays and the
release is installed all the same. It is not started where the owner turned its watcher off. Its
units are the owner's: a release that ships a unit of that name is refused.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import pytest
import test_deploy_calendar as tool
from test_deploy_calendar import _shim, whole_tool
from test_deploy_journal_ops import policy, serve_units, systemctl_log
from test_deploy_notices import install_box, told

REPO = Path(__file__).resolve().parents[3]
HELPER = REPO / "sudarshan" / "switches" / "root" / "helper.py"
OURS = HELPER.read_bytes()
OLD = b"#!/usr/bin/python3 -I\n# sudarshan-switches: the one of the release before\n"
START = "start --no-block sudarshan-switches.service"
UNITS = ("sudarshan-switches.path", "sudarshan-switches.service", "sudarshan-switches.timer")

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the deploy tool is bash")
bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
system_python = pytest.mark.skipif(
    not Path("/usr/bin/python3").exists(), reason="the tool checks the helper with /usr/bin/python3"
)


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A server about to install v1.0.1, whose helper would sit in a folder of the test's own."""
    folder = tmp_path / "sbin"
    folder.mkdir()
    moved = tmp_path / "sudarshan-deploy"
    line = 'SWITCHES_PROGRAM="/usr/local/sbin/sudarshan-switches"'
    text = tool.DEPLOY_TOOL.read_text()
    assert text.count(line) == 1
    moved.write_text(text.replace(line, f'SWITCHES_PROGRAM="{folder / "sudarshan-switches"}"'))
    monkeypatch.setattr(tool, "DEPLOY_TOOL", moved)
    (tmp_path / "box").mkdir()
    box = install_box(tmp_path / "box")
    box.program = folder / "sudarshan-switches"
    box.url = f"https://raw.githubusercontent.com/{box.OWNER_REPO}/v1.0.1/sudarshan/switches/root/helper.py"
    return box


def installed(box, data: bytes = OLD) -> None:
    box.program.write_bytes(data)
    box.program.chmod(0o755)


def run(box) -> str:
    done = box.run()
    assert done.returncode == 0 and box.deployed() == "v1.0.1", done.stdout + done.stderr
    assert [event.kind for event in told(box)] == ["installed"], "never a notice, never a rollback"
    assert os.listdir(box.program.parent) in ([], ["sudarshan-switches"]), (
        "nothing is left beside it"
    )
    return done.stdout


@whole_tool
@system_python
def test_an_installed_helper_is_brought_to_the_release(box):
    installed(box)
    box.serve(box.url, OURS)
    out = run(box)
    assert box.program.read_bytes() == OURS
    assert stat.S_IMODE(box.program.stat().st_mode) == 0o755
    assert "switches: the settings helper is now the one of v1.0.1\n" in out
    assert systemctl_log(box).count(START) == 1, "so the page learns which switches it knows"


@whole_tool
@system_python
@pytest.mark.parametrize("said", ["inactive", "failed"])
def test_where_the_owner_turned_the_watcher_off_it_is_brought_and_not_started(box, said):
    """The review, 7: a start would also take a request that waits."""
    installed(box)
    box.serve(box.url, OURS)
    _shim(
        box.bin,
        "systemctl",
        'echo "$*" >> "${FAKE_WEB}/systemctl"\n'
        f'if [[ "$*" == "is-active "*sudarshan-switches.path ]]; then echo {said}; exit 3; fi\n'
        'if [[ "$1" == "is-active" ]]; then echo active; fi',
    )
    out = run(box)
    assert box.program.read_bytes() == OURS and "is now the one of v1.0.1\n" in out
    assert "is-active --quiet sudarshan-switches.path" in systemctl_log(box)
    assert START not in systemctl_log(box)


@whole_tool
def test_a_server_whose_owner_has_not_installed_it_gets_nothing(box):
    box.serve(box.url, OURS)
    out = run(box)
    assert not box.program.exists() and box.url not in box.requests()
    assert "switches" not in out and START not in systemctl_log(box)


@whole_tool
def test_one_that_is_current_is_left_alone(box):
    installed(box, OURS)
    box.serve(box.url, OURS)
    before = box.program.stat()
    assert "switches" not in run(box)
    assert (box.program.stat().st_ino, box.program.stat().st_mtime_ns) == (
        before.st_ino,
        before.st_mtime_ns,
    )
    assert START not in systemctl_log(box)


@whole_tool
@system_python
@pytest.mark.parametrize(
    ("body", "code", "cut", "says"),
    [
        (b"", "404", False, "could not be fetched"),
        (OURS[: len(OURS) // 2], "200", True, "could not be fetched"),
        (b"<html>a page of the network's</html>\n", "200", False, "did not pass its check"),
        (b"", "200", False, "did not pass its check"),
        (OLD + b"def broken(:\n", "200", False, "did not pass its check"),
        (b"#!/bin/sh\nrm -rf /\n", "200", False, "did not pass its check"),
    ],
    ids=["none", "cut off", "a web page", "empty", "not python", "another program"],
)
def test_the_installed_one_stays_when_the_new_one_is_not_whole(box, body, code, cut, says):
    installed(box)
    box.serve(box.url, body, code, cut)
    out = run(box)
    assert box.program.read_bytes() == OLD and START not in systemctl_log(box)
    assert f"switches: the settings helper of v1.0.1 {says}; the installed one stays\n" in out


@whole_tool
def test_a_link_in_its_place_is_not_written_through(box):
    elsewhere = box.root / "elsewhere"
    elsewhere.write_bytes(OLD)
    box.program.symlink_to(elsewhere)
    box.serve(box.url, OURS)
    run(box)
    assert box.program.is_symlink() and elsewhere.read_bytes() == OLD


@bash
@pytest.mark.parametrize("name", UNITS)
def test_a_release_can_never_replace_the_owners_units(name, tmp_path):
    """Not as root (every ring unit must say User=sudarshan), and not as the ring's user either."""
    ours = REPO / "sudarshan" / "switches" / "root" / name
    assert policy(ours, name).stdout.splitlines()[-1] == "REFUSED"
    harmless = tmp_path / name
    harmless.write_text("[Service]\nUser=sudarshan\nNoNewPrivileges=yes\nExecStart=/bin/true\n")
    assert policy(harmless, name).stdout.splitlines()[-1] == "REFUSED"


@whole_tool
def test_an_install_leaves_the_owners_units_where_they_are(box):
    """They are not units of the tool's own (managed_units), so a release without them removes none."""
    for name in UNITS:
        shutil.copy(HELPER.parent / name, box.units / name)
    serve_units(box, "v1.0.1", "sudarshan-journal.service")
    run(box)
    for name in UNITS:
        assert (box.units / name).read_bytes() == (HELPER.parent / name).read_bytes()
    assert not [line for line in systemctl_log(box) if "switches" in line]


@bash
def test_the_shipped_helper_passes_the_check_itself():
    """What the tool asks of it: its own second line, and python reads it whole."""
    assert OURS.splitlines()[1].startswith(b"# sudarshan-switches:")
    compile(OURS, "helper", "exec")
