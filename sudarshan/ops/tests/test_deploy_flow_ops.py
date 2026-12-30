"""D17: order flow's deploy half. Its unit is taken by the deploy tool's own policy and installed from
the release with the other ring units; its record's version is logged before it starts; its /health
on 127.0.0.1:5590 is asked after the start; its record is in every backup by the ring's rule; the
feed's key for it is one every install makes; its one switch ships off; and the server's watch tells
it down only while the owner has it on."""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from test_deploy_calendar import whole_tool
from test_deploy_journal_ops import policy
from test_deploy_notices import install_box
from test_deploy_screener_ops import serve_units, systemctl_log

from sudarshan.alerts import notices
from sudarshan.flow import contract
from sudarshan.ops import backup
from sudarshan.ops.watch import checks
from sudarshan.switches.root import helper
from sudarshan.vault import keys

REPO = Path(__file__).resolve().parents[3]
SYSTEMD = REPO / "sudarshan/ops/systemd"
DEPLOY = REPO / "sudarshan/ops/deploy"
README = (REPO / "sudarshan/README.md").read_text(encoding="utf-8")
UNIT = "sudarshan-flow.service"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the deploy tool is bash")
bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def unit_values(name: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in (SYSTEMD / name).read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            out.setdefault(key, []).append(value)
    return out


@bash
def test_the_unit_passes_the_deploy_tools_own_policy(tmp_path):
    done = policy(SYSTEMD / UNIT, UNIT)
    assert done.stdout.strip() == "ACCEPTED", done.stdout + done.stderr
    worse = tmp_path / UNIT
    worse.write_text((SYSTEMD / UNIT).read_text().replace("NoNewPrivileges=yes", ""))
    assert policy(worse, UNIT).stdout.splitlines()[-1] == "REFUSED"


def test_it_is_closed_in_like_its_sisters_and_reaches_this_server_only():
    unit, sister = unit_values(UNIT), unit_values("sudarshan-signals.service")
    assert unit["ExecStart"] == ["/opt/sudarshan/apps/openalgo/.venv/bin/python -m sudarshan.flow"]
    assert unit["User"] == unit["Group"] == ["sudarshan"]
    assert unit["StateDirectory"] == ["sudarshan-flow"] and unit["StateDirectoryMode"] == ["0750"]
    assert contract.STATE_DIR == "/var/lib/sudarshan-flow"
    assert "ReadWritePaths" not in unit and "EnvironmentFile" not in unit
    assert unit["IPAddressDeny"] == ["any"] and unit["IPAddressAllow"] == ["localhost"]
    hardening = [
        key
        for key in sister
        if key.startswith(("Protect", "Restrict", "Private", "SystemCall", "NoNew", "Lock"))
    ]
    assert len(hardening) >= 15
    for key in hardening:
        assert unit.get(key) == sister[key], key


def test_the_deploy_tool_asks_its_health_makes_its_feed_key_and_logs_its_migrations():
    text = (DEPLOY / "sudarshan-deploy").read_text(encoding="utf-8")
    assert re.search(r"\nring_port\(\) \{[^}]*sudarshan-flow\.service\) echo 5590 ;;", text)
    assert contract.PORT == 5590 == checks.SERVICES["flow"] == helper.UNITS["flow"].port
    clients = re.search(r"\nFEED_CLIENTS=\(([^)]*)\)", text).group(1).split()
    assert contract.FEED_CLIENT in clients and clients[-1] == "sudarshan-app"
    # ring_status runs sudarshan/<service>/migrate.py --status for sudarshan-<service>
    assert (REPO / "sudarshan/flow/migrate.py").is_file()


def test_its_record_is_in_the_nightly_backup(tmp_path):
    folder = tmp_path / "var" / Path(contract.STATE_DIR).name
    folder.mkdir(parents=True)
    (folder / contract.DB_FILENAME).write_bytes(b"x")
    found = backup.Found()
    backup._add_ring(found, replace(backup.Settings.from_env({}), ring_var=tmp_path / "var"))
    assert [source.arc for source in found.sources] == ["ring/sudarshan-flow/flow.db"]
    assert found.skipped == []


def test_one_switch_shipped_off_that_the_features_page_turns_on():
    lines = [
        line.split("#", 1)[0].split()
        for line in (DEPLOY / "openalgo-env.conf").read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert [w for w in lines if w[0] == contract.SWITCH_ENV] == [["SUDARSHAN_ORDER_FLOW", "off"]]
    entry = helper.SWITCHES["order_flow"]
    assert (entry.key, entry.files, entry.units) == (contract.SWITCH_ENV, ("app",), ("flow",))
    assert not helper.UNITS["flow"].held, "it may be turned off in market hours"


def test_switched_off_and_down_is_nobodys_message():
    assert checks.SWITCH_KEY["flow"] == "flow"
    label, means = notices._SERVICES["flow"]
    assert label == "order flow service" and "gap in the day" in means


@whole_tool
def test_an_install_puts_in_the_unit_and_asks_its_health(tmp_path):
    box = install_box(tmp_path)
    serve_units(box, "v1.0.1", UNIT)
    box.serve(
        f"http://127.0.0.1:{contract.PORT}/health",
        json.dumps({"state": "off", "flow": "off", "release": "v1.0.1"}).encode(),
    )
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.units / UNIT).read_bytes() == (SYSTEMD / UNIT).read_bytes()
    calls = systemctl_log(box)
    assert f"restart {UNIT}" in calls and f"enable {UNIT}" in calls
    assert f"http://127.0.0.1:{contract.PORT}/health" in box.requests()
    assert "WARNING" not in done.stdout


def test_the_readme_says_what_the_code_does():
    (port,) = [line for line in README.splitlines() if line.startswith("| 5590 |")]
    assert "`sudarshan-flow`" in port and "GET /health" in port
    (package,) = [line for line in README.splitlines() if line.startswith("| `flow/` |")]
    assert "`sudarshan-flow`" in package and contract.SWITCH_ENV in package
    for name, info in (("api", keys.FLOW_API_INFO), ("push", keys.FLOW_PUSH_INFO)):
        assert contract.PURPOSES[name] == info.decode() and info in keys.PURPOSES
        (row,) = [line for line in README.splitlines() if f"| `{info.decode()}` |" in line]
        assert row.rstrip().endswith(f"| {contract.SEAL_LIMITS[name] // 1024} KiB |")
