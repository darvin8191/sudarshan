"""M5.20: the server watch's deploy half. Its unit is taken by the deploy tool's own policy and
installed from the release with the other ring units; its record's version is logged before it
starts; its /health on 127.0.0.1:5587 is asked after the start; its record is in every backup by
the ring's rule; its one switch ships off; and the server watch of the ring tells it down only
while the owner has it on."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest
from test_deploy_journal_ops import policy

from sudarshan.alerts import notices
from sudarshan.bracket import contract, flag
from sudarshan.ops.watch import checks
from sudarshan.vault import keys

REPO = Path(__file__).resolve().parents[3]
SYSTEMD = REPO / "sudarshan/ops/systemd"
DEPLOY = REPO / "sudarshan/ops/deploy"
README = (REPO / "sudarshan/README.md").read_text(encoding="utf-8")
UNIT = "sudarshan-bracket.service"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the deploy tool is bash")
bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


@bash
def test_the_unit_passes_the_deploy_tools_own_policy(tmp_path):
    done = policy(SYSTEMD / UNIT, UNIT)
    assert done.stdout.strip() == "ACCEPTED", done.stdout + done.stderr
    worse = tmp_path / UNIT
    worse.write_text((SYSTEMD / UNIT).read_text().replace("NoNewPrivileges=yes", ""))
    assert policy(worse, UNIT).stdout.splitlines()[-1] == "REFUSED"


def test_the_unit_reaches_this_server_only_and_writes_its_own_folder():
    unit = (SYSTEMD / UNIT).read_text(encoding="utf-8")
    for line in ("IPAddressDeny=any", "IPAddressAllow=localhost", "StateDirectory=sudarshan-bracket",
                 "StateDirectoryMode=0700", "User=sudarshan"):  # fmt: skip
        assert f"\n{line}\n" in unit, line
    assert contract.STATE_DIR == "/var/lib/sudarshan-bracket"


def test_the_deploy_tool_asks_its_health_on_its_own_port():
    text = (DEPLOY / "sudarshan-deploy").read_text(encoding="utf-8")
    assert re.search(r"\nring_port\(\) \{[^}]*sudarshan-bracket\.service\) echo 5587 ;;", text)
    assert contract.PORT == 5587 == checks.SERVICES["bracket"]
    # ring_status runs sudarshan/<service>/migrate.py --status for sudarshan-<service>
    assert (REPO / "sudarshan/bracket/migrate.py").is_file()
    # the feed's key for this client is one the deploy makes for every install
    assert contract.FEED_CLIENT in text


def test_one_switch_shipped_off():
    lines = [
        line.split("#", 1)[0].split()
        for line in (DEPLOY / "openalgo-env.conf").read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert [words for words in lines if words[0] == flag.ENV] == [["SUDARSHAN_BRACKET", "off"]]


def test_switched_off_and_down_is_nobodys_message():
    assert checks.SWITCH_KEY["bracket"] == "watch"
    label, means = notices._SERVICES["bracket"]
    assert label == "server watch" and "set stop orders at Upstox" in means


def test_the_readme_says_what_the_code_does():
    assert "| 5587 | `sudarshan-bracket` (M5.20" in README
    for info in (keys.BRACKET_API_INFO, keys.BRACKET_INTERNAL_INFO):
        assert f"`{info.decode()}` | {contract.SEAL_BYTES // 1024} KiB |" in README
        assert info in keys.PURPOSES
