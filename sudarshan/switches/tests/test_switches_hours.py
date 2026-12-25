"""D25: the market hours root's helper keeps, held to the calendar every other service reads.

The helper may import nothing of the app's, so it reads the two day files by itself. These tests give
both readers the same files, awkward ones too, and ask both about every quarter of an hour.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sudarshan.autologin.schedule import IST, TradingCalendar
from sudarshan.switches.root import helper
from sudarshan.switches.root.helper import in_market_hours

DEPLOY_TOOL = Path(helper.__file__).resolve().parents[2] / "ops" / "deploy" / "sudarshan-deploy"

HOLIDAYS = """\ufeff# NSE holidays
2026-12-25  # Christmas
  2027-01-26 # Republic Day
2027-13-01 # not a date
20270101
"""
EXTRA = """# special sessions
2026-12-26 10:00-11:30  # a Saturday session
2026-12-27  # a Sunday at the usual hours
2026-12-25\t18:00-19:15 # an evening on a holiday
2026-12-28 17:30-18:30 # an evening on a Monday that trades anyway
2026-12-29 25:00-26:00 # a window that is none
2027-01-02 9:05-9:06
2027-01-02 # said again without one
2027-01-03 20:00-24:00
"""


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=IST).timestamp()


@pytest.mark.parametrize(
    ("when", "open_"),
    [
        ("2026-12-23 08:29:59", False),
        ("2026-12-23 08:30:00", True),
        ("2026-12-23 08:59:59", True),
        ("2026-12-23 09:00:00", True),
        ("2026-12-23 12:00:00", True),
        ("2026-12-23 15:44:59", True),
        ("2026-12-23 15:45:00", False),
        ("2026-12-23 20:00:00", False),
        ("2026-12-26 12:00:00", False),  # a Saturday
        ("2026-12-25 12:00:00", False),  # a holiday
    ],
)
def test_half_past_eight_to_a_quarter_to_four_on_a_trading_day(when, open_):
    assert in_market_hours(at(when), HOLIDAYS, "") is open_


def test_the_hours_begin_when_the_deploy_tools_do():
    """A change made at the last minute before the open could restart OpenAlgo into it."""
    (first,) = re.findall(r"\(\( t >= (\d+) && t <= 1600 \)\)", DEPLOY_TOOL.read_text())
    assert helper.SESSION[0] == int(first[:-2]) * 60 + int(first[-2:]) == 8 * 60 + 30
    # the longest there is: OpenAlgo restarted and waited for, and once more on the old line
    longest = 2 * (240 + helper.UNITS["openalgo"].wait_s) + helper.Host().proof_s
    assert longest / 60 < helper.EARLY


def test_every_five_minutes_are_judged_as_the_other_services_judge_the_half_hour_ahead(tmp_path):
    holidays, extra = tmp_path / "nse_holidays.txt", tmp_path / "nse_extra_trading_days.txt"
    holidays.write_text(HOLIDAYS, encoding="utf-8")
    extra.write_text(EXTRA, encoding="utf-8")
    calendar = TradingCalendar(holidays, extra)
    moment, told = datetime(2026, 12, 21, tzinfo=IST), 0
    while moment < datetime(2027, 1, 30, tzinfo=IST):
        ours = in_market_hours(moment.timestamp(), HOLIDAYS, EXTRA)
        ahead = (moment + timedelta(minutes=m) for m in range(0, helper.EARLY + 1, 5))
        assert ours == any(calendar.blocks_test_now(one) for one in ahead), moment
        told += ours
        moment += timedelta(minutes=5)
    assert told > 2_000  # it did say open


def test_no_day_files_close_only_the_weekend():
    assert in_market_hours(at("2026-12-25 12:00:00"), "", "")
    assert not in_market_hours(at("2026-12-27 12:00:00"), "", "")
