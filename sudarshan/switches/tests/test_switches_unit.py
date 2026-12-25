"""D25: the three units the owner installs once, read as systemd reads them.

``sudarshan-switches.service`` is the one unit of SUDARSHAN's that runs as root. The deploy tool installs
no such unit from a release, so these live here and not in ``sudarshan/ops/systemd``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from sudarshan.switches import state
from sudarshan.switches.root import helper

ROOT = Path(helper.__file__).resolve().parent
REPO = ROOT.parents[2]
SERVICE, WATCHER = ROOT / "sudarshan-switches.service", ROOT / "sudarshan-switches.path"
TIMER = ROOT / "sudarshan-switches.timer"
UNITS = REPO / "sudarshan" / "ops" / "systemd"
DEPLOY_TOOL = REPO / "sudarshan" / "ops" / "deploy" / "sudarshan-deploy"
PROGRAM = "/usr/local/sbin/sudarshan-switches"


def directives(path: Path, key: str) -> list[str]:
    pattern = re.compile(rf"^\s*{key}\s*=\s*(.*?)\s*$")
    return [m.group(1) for line in path.read_text().splitlines() if (m := pattern.match(line))]


def test_the_watcher_waits_for_the_one_file_and_starts_the_one_service():
    host = helper.Host()
    assert directives(WATCHER, "PathExists") == [
        str(host.app / helper.REQUEST_DIR / helper.REQUEST_NAME)
    ]
    assert directives(WATCHER, "Unit") == [SERVICE.name]
    assert directives(WATCHER, "WantedBy") == ["multi-user.target"]
    for other in (
        "PathChanged",
        "PathModified",
        "DirectoryNotEmpty",
        "PathExistsGlob",
        "MakeDirectory",
    ):
        assert directives(WATCHER, other) == [], other


def test_turning_the_watcher_off_turns_all_of_it_off():
    """The service and the timer are wanted by the watcher alone, and the timer ends with it."""
    for unit in (SERVICE, TIMER):
        assert directives(unit, "WantedBy") == [WATCHER.name], unit.name
        assert directives(unit, "RequiredBy") == directives(unit, "Also") == []
    assert directives(TIMER, "BindsTo") == directives(TIMER, "After") == [WATCHER.name]


def test_after_the_close_the_same_program_is_started_once_more():
    assert directives(TIMER, "Unit") == [SERVICE.name]
    times = directives(TIMER, "OnCalendar")
    assert times == ["*-*-* 15:46:00 Asia/Kolkata", "*-*-* 20:46:00 Asia/Kolkata"]
    hour, minute = map(int, times[0].split()[1].split(":")[:2])
    assert 0 < hour * 60 + minute - helper.SESSION[1] <= 5
    for other in ("OnBootSec", "OnUnitActiveSec", "OnActiveSec", "Persistent"):
        assert directives(TIMER, other) == [], other


def test_a_run_that_was_killed_is_started_again_and_the_watcher_outlives_it():
    """At the start limit systemd stops the watcher for good, so what the unit does by itself stays
    well below it."""
    assert directives(SERVICE, "Restart") == ["on-failure"]
    again = int(directives(SERVICE, "RestartSec")[0])
    every, most = (int(directives(SERVICE, key)[0])
                   for key in ("StartLimitIntervalSec", "StartLimitBurst"))  # fmt: skip
    assert again == 5 and every / again + 20 < most  # 20 changes an hour is what the page may ask


def test_it_runs_roots_own_copy_on_the_systems_python_and_nothing_else():
    assert directives(SERVICE, "ExecStart") == [f"/usr/bin/python3 -I {PROGRAM}"]
    text = SERVICE.read_text()
    for word in ("ExecStartPre", "ExecStartPost", "ExecStop", "ExecReload", "OnFailure", "Environment",
                 "PassEnvironment", "WorkingDirectory", ".venv", "bash", "/bin/sh"):  # fmt: skip
        assert not re.search(rf"^{re.escape(word)}", text, re.M), word
    assert ".venv" not in text and "sh -c" not in text
    assert directives(SERVICE, "Type") == ["oneshot"]


def test_it_has_no_user_line_because_one_would_take_its_right_to_be_the_apps_account():
    """Seen on systemd 255 with this very unit: ``User=root`` with ``NoNewPrivileges=`` and a filter
    takes CAP_SETUID out, and the helper's first step, acting as the app's account, is refused."""
    assert directives(SERVICE, "User") == [] and directives(SERVICE, "DynamicUser") == []
    assert directives(SERVICE, "Group") == ["sudarshan"]
    assert set(directives(SERVICE, "CapabilityBoundingSet")[0].split()) == {
        "CAP_SETUID", "CAP_SETGID", "CAP_CHOWN",
    }  # fmt: skip


def test_what_it_may_write_is_the_settings_files_and_its_own_records():
    host = helper.Host()
    assert directives(SERVICE, "ProtectSystem") == ["strict"]
    writable = {word.lstrip("-") for word in directives(SERVICE, "ReadWritePaths")[0].split()}
    assert writable == {str(host.etc), str(host.family_etc), str(host.app)}
    assert f"/var/lib/{directives(SERVICE, 'StateDirectory')[0]}" == str(host.state)
    assert directives(SERVICE, "StateDirectoryMode") == ["0750"]
    for name in helper.FILES:
        assert any(str(host.file_path(name)).startswith(f"{folder}/") for folder in writable), name


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("Slice", "sudarshan.slice"), ("NoNewPrivileges", "yes"), ("PrivateTmp", "yes"),
        ("PrivateDevices", "yes"), ("ProtectHome", "yes"), ("ProtectKernelTunables", "yes"),
        ("ProtectKernelModules", "yes"), ("ProtectKernelLogs", "yes"), ("ProtectControlGroups", "yes"),
        ("RestrictNamespaces", "yes"), ("RestrictSUIDSGID", "yes"), ("RestrictRealtime", "yes"),
        ("LockPersonality", "yes"), ("SystemCallFilter", "@system-service"), ("UMask", "0027"),
        ("SystemCallArchitectures", "native"), ("LimitCORE", "0"), ("MemoryMax", "128M"),
        ("IPAddressDeny", "any"), ("IPAddressAllow", "localhost"),
        ("RestrictAddressFamilies", "AF_UNIX AF_INET"),
    ],
)  # fmt: skip
def test_the_rest_of_the_server_is_closed_to_it(key, value):
    assert directives(SERVICE, key) == [value]


def test_it_is_given_the_time_the_slowest_change_takes():
    slowest = 0.0
    for entry in helper.SWITCHES.values():
        waits = sum(helper.UNITS[unit].wait_s for unit in entry.units)
        slowest = max(slowest, 2 * waits + 2 * 240 + helper.Host().proof_s)  # there, and back again
    given = float(directives(SERVICE, "TimeoutStartSec")[0])
    assert given >= slowest
    assert given == state.LONGEST_S, "the page gives a change up when systemd does"


def test_every_service_it_restarts_is_one_a_release_installs():
    shipped = {path.name for path in UNITS.glob("*.service")}
    for unit, known in helper.UNITS.items():
        name = helper.Host(etc=ROOT).unit_name(unit)
        if unit == "openalgo":
            assert name == "openalgo.service"
        elif unit != "push":  # comes with a release of its own
            assert name in shipped
            assert f"{name}) echo {known.port}" in DEPLOY_TOOL.read_text(), name
        assert name in SERVICE.read_text(), f"{name}: started before a cut-off change is judged"


def test_no_unit_is_where_the_deploy_tool_would_install_it():
    assert not list(UNITS.glob("sudarshan-switches*"))


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="needs systemd-analyze")
def test_systemd_accepts_all_three(tmp_path):
    for unit in (SERVICE, WATCHER, TIMER):
        text = (
            unit.read_text()
            .replace(PROGRAM, "/bin/true")
            .replace("/usr/bin/python3 -I", "/usr/bin/env")
        )
        (tmp_path / unit.name).write_text(text)
    done = subprocess.run(
        ["systemd-analyze", "verify", *map(str, sorted(tmp_path.glob("sudarshan-switches.*")))],
        capture_output=True, text=True,
    )  # fmt: skip
    ours = [
        line for line in (done.stdout + done.stderr).splitlines() if "sudarshan-switches" in line
    ]
    assert done.returncode == 0 and ours == [], done.stdout + done.stderr


def test_the_program_reads_none_of_the_apps_code():
    """Only the standard library, and it says so to python: -I leaves the folders of the app out."""
    text = (ROOT / "helper.py").read_text()
    assert text.startswith("#!/usr/bin/python3 -I\n# sudarshan-switches:")
    names = set(re.findall(r"^\s*(?:from|import) ([a-z_]+)", text, re.M))
    import sys

    assert names <= set(sys.stdlib_module_names), names
    for word in ("shell=True", "os.system", "eval(", "exec(", "importlib", "__import__", "pickle"):
        assert word not in text, word


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="needs the system's own python3")
def test_it_runs_on_the_systems_own_python(tmp_path):
    copy = tmp_path / "sudarshan-switches"
    copy.write_bytes((ROOT / "helper.py").read_bytes())
    done = subprocess.run(
        ["/usr/bin/python3", "-I", str(copy), "x"], capture_output=True, text=True
    )
    assert (done.returncode, done.stdout) == (2, ""), done.stderr
    assert "takes no words" in done.stderr
