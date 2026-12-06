"""A special session (Muhurat trading, a weekend session) is judged on its own times.

The screener read the day's own window as ``calendar.windows()``, guarded by ``hasattr``: the
trading calendar has no such method (it answers ``day_window(day)``), and the tests' own fake
calendars did, so the tests passed and a real special session was run as a full usual day:
checks from 09:20 on a day that opens in the afternoon, the opening range of 09:15, the day's
record at the usual instants. Here every reader is given the real ``TradingCalendar``."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from screener_helpers import hms, ms
from test_screener_feed_runtime import FakeFeed
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.screener import check, config, forward_job, record, runner, screen_ops
from sudarshan.screener import store as store_module
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import ScreenerStore

SPECIAL, USUAL = date(2026, 12, 13), date(2026, 12, 14)  # a Sunday session, and the Monday after
NOW = ms("2026-12-13", "13:00")


@pytest.fixture
def calendar(tmp_path):
    (tmp_path / "extra.txt").write_text("2026-12-13 14:05-15:40  # a special session\n")
    return TradingCalendar(tmp_path / "no-holidays.txt", tmp_path / "extra.txt")


def _spans(sessions) -> tuple[str, str]:
    return hms(sessions["NSE_FO"].start), hms(sessions["NSE_FO"].end)


def test_every_reader_of_the_days_sessions_takes_the_special_sessions_own_window(
    calendar,
    tmp_path,
    master_fixture,  # noqa: F811
):
    usual = _spans(
        runner.Runner(None, None, lambda: NOW, calendar).sessions(ms("2026-12-14", "08:00"))
    )
    assert usual == ("09:15:00", "15:45:00")
    # the run loop
    own = _spans(runner.Runner(None, None, lambda: NOW, calendar).sessions(NOW))
    assert own[1] == "15:40:00" and own[0] > "14:00:00", own
    # the live source (bars, the engine line, the day's record)
    store = ScreenerStore(tmp_path / "screener.db")
    try:
        source = LiveSource(
            store, FakeFeed(), master_fixture, config.Settings.from_env({}), lambda: NOW, calendar
        )
        source.new_day(NOW)
        assert _spans(source.market.sessions) == own
        found = record.instants(source.market.sessions)
        assert hms(found.oi_at) == "15:45:00", "five minutes after the session's own F&O close"
    finally:
        store.close()
        store_module.stop()
    # the ops' words, the After entry job and the replay check
    ctx = SimpleNamespace(ensure_calendar=lambda: calendar)
    assert _spans(screen_ops._sessions_on(ctx, SPECIAL)) == own
    assert _spans(forward_job.sessions_on(calendar, SPECIAL)) == own
    assert _spans(check.market_for(SPECIAL, calendar, frozenset(), NOW).sessions) == own
    assert _spans(check.market_for(USUAL, calendar, frozenset(), NOW).sessions) == usual
