"""D13 (M10.6): the deploy half of the owner's phone notifications. The unit is taken by the deploy
tool's own policy and installed from the release with the other ring units; an install makes
/etc/sudarshan/push.env with the one switch OFF and keeps a value of the owner's; the store's
migration status is asked one folder down; /health on 127.0.0.1:5589 is asked after the start; the
store and the signing key are in every backup by the ring's rule; and the unit shows this service,
the only one of the owner's that talks to the notification services, none of his records.
What sudarshan/README.md says is the code's."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from pathlib import Path

import pytest
from test_deploy_calendar import Box, whole_tool
from test_deploy_journal_ops import policy
from test_deploy_notices import install_box
from test_deploy_screener_ops import env_values, serve_units, systemctl_log

from sudarshan.push.owner import config, contract
from sudarshan.vault import keys

REPO = Path(__file__).resolve().parents[3]
SYSTEMD = REPO / "sudarshan/ops/systemd"
DEPLOY = REPO / "sudarshan/ops/deploy"
LIST = DEPLOY / "push-env.conf"
README = (REPO / "sudarshan/README.md").read_text(encoding="utf-8")
UNIT = "sudarshan-push.service"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the deploy tool is bash")
bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def unit_values(name: str = UNIT) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in (SYSTEMD / name).read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            out.setdefault(key, []).append(value)
    return out


def serve_list(box: Box, tag: str = "v1.0.1") -> None:
    raw = f"https://raw.githubusercontent.com/{box.OWNER_REPO}/{tag}/sudarshan/ops/deploy/push-env.conf"
    box.serve(raw, LIST.read_bytes())


# ---- the unit --------------------------------------------------------------------------------------
@bash
def test_the_unit_passes_the_deploy_tools_own_policy(tmp_path):
    done = policy(SYSTEMD / UNIT, UNIT)
    assert done.stdout.strip() == "ACCEPTED", done.stdout + done.stderr
    worse = tmp_path / UNIT
    worse.write_text((SYSTEMD / UNIT).read_text().replace("NoNewPrivileges=yes", ""))
    assert policy(worse, UNIT).stdout.splitlines()[-1] == "REFUSED"


def test_it_is_restarted_squeezed_and_kept_as_the_other_services_are():
    unit, sister = unit_values(), unit_values("sudarshan-signals.service")
    assert unit["ExecStart"] == [
        "/opt/sudarshan/apps/openalgo/.venv/bin/python -m sudarshan.push.owner"
    ]
    assert unit["User"] == unit["Group"] == ["sudarshan"]
    assert unit["Restart"] == ["on-failure"] and unit["RestartSec"] == ["10"]
    assert unit["RestartPreventExitStatus"] == ["2"]
    assert unit["MemoryMax"] == ["192M"] and unit["MemoryHigh"] == ["144M"]
    assert unit["StateDirectory"] == ["sudarshan-push"] and unit["StateDirectoryMode"] == ["0700"]
    assert f"/var/lib/{unit['StateDirectory'][0]}" == contract.STATE_DIR
    assert unit["EnvironmentFile"] == [f"-{contract.SETTINGS_FILE}"]
    # every sandbox line its sister in the ring has, this one has too, with the same value
    hardening = [
        key
        for key in sister
        if key.startswith(("Protect", "Restrict", "Private", "SystemCall", "NoNew", "Lock"))
    ]
    assert len(hardening) >= 15
    for key in hardening:
        if key != "RestartPreventExitStatus":
            assert unit.get(key) == sister[key], key


def test_the_one_service_that_talks_to_others_is_shown_none_of_the_owners_records():
    hidden = " ".join(unit_values()["InaccessiblePaths"]).split()
    assert all(path.startswith("-/") for path in hidden), "one that is absent must not stop it"
    hidden = [path[1:] for path in hidden]
    assert "/opt/sudarshan/apps/openalgo/db" in hidden and "/etc/sudarshan" in hidden
    # every other service's own folder, read from the units, so a new one cannot be forgotten
    folders = {
        f"/var/lib/{name}"
        for unit in SYSTEMD.glob("sudarshan-*.service")
        if unit.name != UNIT
        for value in unit_values(unit.name).get("StateDirectory", [])
        for name in value.split()
    }
    assert "/var/lib/sudarshan-alerts" in folders and folders <= set(hidden), folders - set(hidden)
    # it keeps what it needs: the app folder's .env (one value) and the release's tag
    assert "/opt/sudarshan/apps/openalgo" not in hidden and "/var/lib/sudarshan" not in hidden


def test_it_and_the_familys_service_share_no_account_no_folder_no_port_and_no_key():
    from sudarshan.family import contract as family

    ours, theirs = unit_values(), unit_values("sudarshan-family.service")
    for key in ("User", "Group", "StateDirectory", "EnvironmentFile"):
        assert not set(ours[key]) & set(theirs[key]), key
    assert "-/var/lib/sudarshan-family" in " ".join(ours["InaccessiblePaths"]).split()
    assert "-/etc/sudarshan-family" in " ".join(ours["InaccessiblePaths"]).split()
    assert contract.PORT != family.PORT == 5585
    ours_seals = {keys.PUSH_API_INFO, keys.PUSH_INBOX_INFO}
    theirs_seals = {
        value for name, value in vars(keys).items() if name.startswith("FAMILY_") and "INFO" in name
    }
    assert theirs_seals and not ours_seals & theirs_seals


# ---- the deploy tool ------------------------------------------------------------------------------
def test_the_deploy_tool_asks_its_health_on_its_own_port_and_its_migrations():
    text = (DEPLOY / "sudarshan-deploy").read_text(encoding="utf-8")
    assert re.search(r"\nring_port\(\) \{[^}]*sudarshan-push\.service\) echo 5589 ;;", text)
    assert contract.PORT == 5589
    # ring_status runs sudarshan/<service>/*/migrate.py --status, one folder down
    assert '"sudarshan/${svc}/migrate.py" "sudarshan/${svc}"/*/migrate.py' in text
    assert (REPO / "sudarshan/push/owner/migrate.py").is_file()
    assert re.fullmatch(r"sudarshan(\.[a-z0-9_]+)+\.migrate", "sudarshan.push.owner.migrate")
    # and the ring's backup rule takes /var/lib/sudarshan-*/*.db, push.db included
    assert contract.STATE_DIR.startswith("/var/lib/sudarshan-")
    assert contract.DB_FILENAME.endswith(".db")


def test_the_list_ships_one_switch_off_with_no_old_value():
    words = [
        line.split()
        for line in LIST.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert words == [[contract.SWITCH_ENV, "off"]]
    # off is the default in the code too, and an odd value stops the start instead of being on
    assert config._switch({}, contract.SWITCH_ENV) is False
    assert config._switch({contract.SWITCH_ENV: "off"}, contract.SWITCH_ENV) is False
    with pytest.raises(config.ConfigError):
        config._switch({contract.SWITCH_ENV: "yess"}, contract.SWITCH_ENV)


@whole_tool
def test_an_install_puts_in_the_unit_makes_its_file_off_and_checks_health(tmp_path):
    box = install_box(tmp_path)
    serve_units(box, "v1.0.1", UNIT)
    serve_list(box)
    box.serve(
        f"http://127.0.0.1:{contract.PORT}/health",
        json.dumps({"state": "off", "push": "off", "release": "v1.0.1"}).encode(),
    )
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.units / UNIT).read_bytes() == (SYSTEMD / UNIT).read_bytes()
    calls = systemctl_log(box)
    assert f"restart {UNIT}" in calls and f"enable {UNIT}" in calls
    env_file = box.etc / "push.env"
    assert env_file.is_file() and stat.S_IMODE(env_file.stat().st_mode) == 0o640
    assert env_values(env_file) == {contract.SWITCH_ENV: "off"}
    assert f"http://127.0.0.1:{contract.PORT}/health" in box.requests()
    assert "WARNING" not in done.stdout


@whole_tool
def test_the_owners_switch_stays_on_through_a_deploy(tmp_path):
    box = install_box(tmp_path)
    serve_units(box, "v1.0.1", UNIT)
    serve_list(box)
    env_file = box.etc / "push.env"
    env_file.write_text("# mine\nSUDARSHAN_PUSH=on\n")
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert env_values(env_file) == {contract.SWITCH_ENV: "on"}
    assert env_file.read_text().startswith("# mine\n")


# ---- what the README says -------------------------------------------------------------------------
def test_the_readme_gives_5589_to_it_once_with_its_health():
    rows = [line for line in README.splitlines() if line.startswith("| 5589 |")]
    assert len(rows) == 1 and "`sudarshan-push`" in rows[0] and "GET /health" in rows[0]
    (package,) = [line for line in README.splitlines() if line.startswith("| `push/` |")]
    assert "`sudarshan-push`" in package and f"{contract.SWITCH_ENV}=on" in package
    assert contract.SETTINGS_FILE in package


def test_the_readme_seal_table_names_both_purposes_once_with_their_limits():
    said = {"api": "16 KiB", "inbox": "32 KiB"}
    assert set(contract.PURPOSES) == set(said)
    for name, purpose in contract.PURPOSES.items():
        rows = [line for line in README.splitlines() if f"| `{purpose}` |" in line]
        assert len(rows) == 1, purpose
        assert rows[0].rstrip().endswith(f"| {said[name]} |"), rows[0]
        assert purpose.encode() in keys.PURPOSES
        assert contract.SEAL_LIMITS[name] == int(said[name].split()[0]) * 1024


def test_the_readme_says_where_the_signing_key_is_and_what_a_lost_phone_needs():
    path = f"{contract.STATE_DIR}/{contract.VAPID_PRIVATE}"
    (row,) = [line for line in README.splitlines() if f"`{path}`" in line]
    assert row.startswith("| ") and "Phone notifications page" in row
    lost = README.split("## Signing out every device, and a lost phone", 1)[1].split("\n## ", 1)[0]
    assert "Phone notifications, and Remove" in lost
