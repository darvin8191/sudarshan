"""The alert service's settings file (M10.1, cross-design R3): the release ships a settings list,
so an install makes /etc/sudarshan/alerts.env with market alerts switched OFF and the owner's own
value is kept. Before this list shipped no deploy ever made the file, and switching market alerts
on meant making it by hand with the right owner and mode."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from test_deploy_calendar import Box, whole_tool
from test_deploy_notices import install_box
from test_deploy_screener_ops import env_values, serve_units

REPO = Path(__file__).resolve().parents[3]
LIST = REPO / "sudarshan/ops/deploy/alerts-env.conf"
UNIT = "sudarshan-alerts.service"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the deploy tool is bash")


def serve_list(box: Box, tag: str = "v1.0.1") -> None:
    url = f"https://raw.githubusercontent.com/{box.OWNER_REPO}/{tag}/sudarshan/ops/deploy/alerts-env.conf"
    box.serve(url, LIST.read_bytes())


def test_the_list_ships_market_alerts_off_with_no_old_value():
    """Off is the default in code too (market/config.py). No old value: a line already in the
    file is the owner's, so a deploy never switches market alerts on or off by itself."""
    words = [
        line.split()
        for line in LIST.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert words == [["SUDARSHAN_MARKET_ALERTS", "off"]]
    from sudarshan.alerts.market.config import market_on

    assert market_on({}) is False and market_on({"SUDARSHAN_MARKET_ALERTS": "off"}) is False
    assert "alerts-env.conf" in (REPO / "sudarshan/alerts/README.md").read_text(encoding="utf-8")


@whole_tool
def test_an_install_makes_the_alerts_file_with_market_alerts_off(tmp_path):
    box = install_box(tmp_path)
    serve_units(box, "v1.0.1", UNIT)
    serve_list(box)
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    env_file = box.etc / "alerts.env"
    assert env_file.is_file() and stat.S_IMODE(env_file.stat().st_mode) == 0o640
    assert env_values(env_file) == {"SUDARSHAN_MARKET_ALERTS": "off"}
    assert f"ring: made {env_file}\n" in done.stdout


@whole_tool
def test_the_owners_switch_and_his_other_lines_stay_through_a_deploy(tmp_path):
    box = install_box(tmp_path)
    serve_units(box, "v1.0.1", UNIT)
    serve_list(box)
    env_file = box.etc / "alerts.env"
    env_file.write_text("# mine\nSUDARSHAN_ORDER_ALERTS_CANCELS=all\nSUDARSHAN_MARKET_ALERTS=on\n")
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert env_values(env_file) == {
        "SUDARSHAN_ORDER_ALERTS_CANCELS": "all",
        "SUDARSHAN_MARKET_ALERTS": "on",
    }
    assert "settings: SUDARSHAN_MARKET_ALERTS left alone: the owner chose its value" in done.stdout
    assert env_file.read_text().startswith("# mine\n") and "ring: made" not in done.stdout
