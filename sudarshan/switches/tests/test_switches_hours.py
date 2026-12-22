"""D25: the market hours root's helper keeps, held to the calendar every other service reads.

The helper may import nothing of the app's, so it reads the two day files by itself. These tests give
both readers the same files, awkward ones too, and ask both about every quarter of an hour.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from sudarshan.autologin.schedule import IST, TradingCalendar
from sudarshan.switches.root.helper import in_market_hours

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
        ("2026-12-23 08:59:59", False),
        ("2026-12-23 09:00:00", True),
        ("2026-12-23 12:00:00", True),
        ("2026-12-23 15:44:59", True),
        ("2026-12-23 15:45:00", False),
        ("2026-12-23 20:00:00", False),
        ("2026-12-26 12:00:00", False),  # a Saturday
        ("2026-12-25 12:00:00", False),  # a holiday
    ],
)
def test_nine_to_a_quarter_to_four_on_a_trading_day(when, open_):
    assert in_market_hours(at(when), HOLIDAYS, "") is open_


def test_every_quarter_of_an_hour_is_judged_as_the_other_services_judge_it(tmp_path):
    holidays, extra = tmp_path / "nse_holidays.txt", tmp_path / "nse_extra_trading_days.txt"
    holidays.write_text(HOLIDAYS, encoding="utf-8")
    extra.write_text(EXTRA, encoding="utf-8")
    calendar = TradingCalendar(holidays, extra)
    moment, told = datetime(2026, 12, 21, tzinfo=IST), 0
    while moment < datetime(2027, 1, 30, tzinfo=IST):
        ours = in_market_hours(moment.timestamp(), HOLIDAYS, EXTRA)
        assert ours == calendar.blocks_test_now(moment), moment
        told += ours
        moment += timedelta(minutes=5)
    assert told > 2_000  # it did say open


def test_no_day_files_close_only_the_weekend():
    assert in_market_hours(at("2026-12-25 12:00:00"), "", "")
    assert not in_market_hours(at("2026-12-27 12:00:00"), "", "")
