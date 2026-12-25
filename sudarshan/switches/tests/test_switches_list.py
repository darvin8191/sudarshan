"""D25: what may be on root's list, held to the code.

The list is the wall (README, "What a stolen or borrowed phone could do"): these tests read every
on-or-off setting a release ships and every stage in the code, and fail when one of them is in
neither list, or when a switch of the list is one that order code or a guard reads.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from sudarshan.switches import catalogue, check
from sudarshan.switches.root import helper

REPO = Path(__file__).resolve().parents[3]
README = (REPO / "sudarshan" / "switches" / "README.md").read_text(encoding="utf-8")
CHANGED_HERE = {entry.key for entry in helper.SWITCHES.values()}
ON_THE_SERVER = {entry.key for entry in catalogue.FIXED.values()}
WHAT_TO_DO = (
    " is a new on-or-off setting. Decide where it belongs: a feature that only reads or tells may go "
    "on root's list (SWITCHES in sudarshan/switches/root/helper.py, with its words in catalogue.py); "
    "anything that can send, change or cancel an order, or changes a guard, goes in FIXED "
    "(catalogue.py) and is changed on the server."
)


def python_files(*folders: str):
    for folder in folders:
        for path in (REPO / folder).rglob("*.py"):
            if "tests" not in path.parts and "switches" not in path.parts:
                yield path


def shipped_settings() -> dict[str, str]:
    """KEY -> the value a release ships, of every settings list."""
    found = {}
    for path in (REPO / "sudarshan" / "ops" / "deploy").glob("*-env.conf"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if words := line.split("#", 1)[0].split():
                found[words[0]] = words[1].strip("'\"").lower()
    return found


def stages_in_the_code() -> dict[str, str]:
    """Every setting a module reads as off, sandbox or on, or as off or on."""
    found = {}
    for path in python_files("sudarshan", "blueprints", "services", "utils"):
        text = path.read_text(encoding="utf-8")
        if re.search(r'^OFF, (?:SANDBOX, )?ON = "off", (?:"sandbox", )?"on"', text, re.M):
            for key in re.findall(r'^[A-Z_]+ = "(SUDARSHAN_[A-Z0-9_]+)"', text, re.M):
                found[key] = str(path.relative_to(REPO))
    return found


def test_no_setting_is_in_both_lists():
    assert not CHANGED_HERE & ON_THE_SERVER
    assert len(CHANGED_HERE) == len(helper.SWITCHES) and len(ON_THE_SERVER) == len(catalogue.FIXED)


def test_every_on_or_off_setting_a_release_ships_is_in_one_of_them():
    shipped = shipped_settings()
    assert len(shipped) > 15 and shipped["SUDARSHAN_RISK_GUARD"] == "sandbox"
    for key, value in shipped.items():
        if value in ("off", "on", "sandbox"):
            assert key in CHANGED_HERE | ON_THE_SERVER, key + WHAT_TO_DO


def test_every_stage_in_the_code_is_in_one_of_them_and_none_with_a_sandbox_is_changed_here():
    found = stages_in_the_code()
    assert {"SUDARSHAN_RISK_GUARD", "SUDARSHAN_AUTOMATION", "SUDARSHAN_GTT_PROTECT",
            "SUDARSHAN_CANCEL_ALL_EVERY_OPEN", "SUDARSHAN_REVERSAL_FROM_FILLS"} <= set(found)  # fmt: skip
    for key, where in found.items():
        assert key in CHANGED_HERE | ON_THE_SERVER, f"{key} ({where}){WHAT_TO_DO}"
    for key, value in shipped_settings().items():
        assert not (value == "sandbox" and key in CHANGED_HERE), key


def test_no_order_code_and_no_guard_reads_a_switch_of_the_list():
    """What makes the list safe: not one of them reaches the code that sends an order."""
    folders = ("services", "restx_api", "broker", "sandbox", "subscribers", "database", "utils",
               "sudarshan/guard", "sudarshan/books", "sudarshan/automation", "sudarshan/bracket",
               "sudarshan/assistant", "sudarshan/autologin", "sudarshan/vault")  # fmt: skip
    looked = 0
    for path in python_files(*folders):
        text = path.read_text(encoding="utf-8", errors="replace")
        looked += 1
        for key in CHANGED_HERE:
            assert key not in text, f"{path.relative_to(REPO)} reads {key}"
    assert looked > 300


def test_every_switch_is_off_in_its_own_code():
    """A missing line is read as off by root and by the page, so it must be off for the feature."""
    from sudarshan.alerts.config import Settings as alerts
    from sudarshan.journal.config import Settings as journal
    from sudarshan.portfolio.config import Settings as portfolio
    from sudarshan.screener.config import Settings as screener

    assert alerts.from_env({}).sandbox is False
    assert journal.from_env({}).enabled is False and journal.from_env({}).tax is False
    assert portfolio.from_env({}).enabled is False
    assert screener.from_env({}).enabled is False


def test_a_need_is_one_root_can_look_for():
    for name, entry in helper.SWITCHES.items():
        for need in entry.needs:
            assert need in ("token", "letterbox", "family_set_up", *helper.SWITCHES), (name, need)
        assert entry.files and set(entry.files) <= set(helper.FILES), name
        assert entry.units and set(entry.units) <= set(helper.UNITS), name
        assert entry.proof is None or entry.proof[0] in entry.units, name


def test_no_name_of_the_list_could_be_a_path_or_a_command():
    for name, entry in helper.SWITCHES.items():
        assert re.fullmatch(r"[a-z_]{3,30}", name)
        assert re.fullmatch(r"SUDARSHAN_[A-Z0-9_]{3,40}", entry.key)


# ---- the README ---------------------------------------------------------------------------------------


def test_the_readmes_table_is_the_list():
    table = README.split("## The list", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| ([^|]+) \| `([A-Z0-9_]+)` \| ([^|]+) \|", table, re.M)
    assert [(title, key) for title, key, _files in rows] == sorted(
        ((catalogue.SWITCHES[name].title, entry.key) for name, entry in helper.SWITCHES.items()),
        key=lambda row: [key for _t, key, _f in rows].index(row[1]),
    )
    for _title, key, files in rows:
        (entry,) = [one for one in helper.SWITCHES.values() if one.key == key]
        for name in entry.files:
            assert ("OpenAlgo's `.env`" if name == "app" else f"`{name}.env`") in files, key


def test_the_readme_names_what_is_never_on_it():
    never = README.split("## Never on the list", 1)[1].split("\n## ", 1)[0]
    for key in ON_THE_SERVER:
        if key.startswith("SUDARSHAN_") and any(
            entry.key == key and entry.part for entry in catalogue.FIXED.values()
        ):
            assert f"`{key}`" in never, key


def test_the_install_is_four_commands_that_bring_every_file():
    """The README is the one place they are read, so nothing else can hold them right."""
    steps = README.split("## Installing it, once", 1)[1].split("\n**After a release.**", 1)[0]
    commands = re.findall(r"```sh\n\s*(.+?)\n\s*```", steps, re.S)
    assert len(commands) == 4
    files = {"helper.py", *check.UNITS}
    there = {path.name for path in (REPO / "sudarshan/switches/root").iterdir() if path.is_file()}
    assert there == {"__init__.py", *files}
    for name in files:
        assert name in commands[0] and name in commands[1], name
    assert str(check.PROGRAM) in commands[1] and "/etc/systemd/system/" in commands[1]
    assert commands[2] == f"sudo systemctl enable --now {' '.join(check.UNITS)}"
    assert commands[3].endswith("python -m sudarshan.switches.check")
    for command in commands:
        done = subprocess.run(["bash", "-n"], input=command, text=True, capture_output=True)
        assert (done.returncode, done.stderr) == (0, ""), command


def test_no_command_for_the_server_is_anywhere_but_in_the_readme():
    """The review, 6: not in the app's code, not in what its page is made of."""
    page = REPO / "frontend/src/sudarshan/system/switches"
    files = [*(REPO / "sudarshan/switches").glob("*.py"), *page.glob("*.tsx"), *page.glob("*.ts"),
             REPO / "blueprints/sudarshan_switches.py"]  # fmt: skip
    looked = [path for path in files if ".test." not in path.name]
    assert len(looked) > 12
    for path in looked:
        assert not re.search(r"\bsudo\b|systemctl (?:start|enable|restart)", path.read_text()), path


def test_what_the_password_is_for_is_all_that_is_said_of_it():
    """The review, 7: how else a sign-in could be had is nothing for a public repository."""
    places = {"sudarshan/switches/README.md": "The account password is asked at every change",
              "blueprints/sudarshan_switches.py": "The password is asked at every change; the list is what",
              "sudarshan/STATUS.md": "the account password at every change (the list is what protects)"}  # fmt: skip
    for name, says in places.items():
        text = (REPO / name).read_text(encoding="utf-8")
        assert says in text, name
        if name.endswith("STATUS.md"):
            (text,) = [line for line in text.splitlines() if line.startswith("| M20.8 |")]
        assert not re.search(r"login code|authenticator", text), name


def test_nothing_in_the_folder_names_an_address_an_account_or_a_person():
    """The repository is public."""
    for path in (REPO / "sudarshan" / "switches").rglob("*"):
        if path.suffix in (".py", ".md", ".path", ".service", ".timer"):
            text = path.read_text(encoding="utf-8")
            for found in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
                assert found.startswith("127.0.0.1"), f"{path.name}: {found}"
            assert not re.search(r"[A-Za-z0-9._-]+@[a-z0-9-]+\.(?:com|in|org)\b", text), path.name


@pytest.mark.parametrize("name", sorted(catalogue.SWITCHES))
def test_every_switch_says_what_it_does(name):
    said = catalogue.SWITCHES[name]
    assert 3 < len(said.title) < 45 and 40 < len(said.what) < 260
