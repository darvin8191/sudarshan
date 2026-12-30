"""M4.15 (E63): the daily chart has no candle of today before today's session has opened.

Upstox's history ends at the last session, and OpenAlgo makes today's daily candle of the quote. On
30 Dec 2026 at 08:55 that was a flat candle of a day nobody had traded yet."""

from __future__ import annotations

from datetime import datetime

import pytest

from broker.upstox.api import data as upstox

QUOTE = {"open": 0, "high": 0, "low": 0, "ltp": 25_148.0, "volume": 0, "oi": 0}
DAY = {"start_ms": 0, "end_ms": 0}


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-30T{clock}:00+05:30")


@pytest.fixture
def days(monkeypatch):
    """The dates of NIFTY's daily candles at a moment of 30 Dec 2026, and how often a quote was asked."""

    def read(clock: str, opens: str | None = "09:15", exchange: str = "NSE_INDEX"):
        now, asked, quoted = _at(clock), [], []

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now if tz else now.replace(tzinfo=None)

        def window(day, exchange_):
            asked.append((day.isoformat(), exchange_))
            return opens and {**DAY, "start_ms": int(_at(opens).timestamp() * 1000)}

        history = [
            [f"2026-12-{day}T00:00:00+05:30", 25_000, 25_100, 24_900, 25_050, 0, 0]
            for day in (29, 28)
        ]
        monkeypatch.setattr(upstox, "datetime", Clock)
        monkeypatch.setattr("database.market_calendar_db.get_effective_session_window", window)
        monkeypatch.setattr(
            upstox, "get_api_response",
            lambda *a, **k: {"status": "success", "data": {"candles": history}},
        )  # fmt: skip
        broker = upstox.BrokerData("token")
        monkeypatch.setattr(broker, "get_quotes", lambda *a: quoted.append(a) or dict(QUOTE))
        frame = broker._fetch_chunk_data(
            "NSE_INDEX|Nifty 50", "days", "1", datetime(2026, 12, 28), datetime(2026, 12, 30),
            "NIFTY", exchange, "D",
        )  # fmt: skip
        found = [
            datetime.fromtimestamp(t, upstox.IST).day for t in sorted(frame["timestamp"].tolist())
        ]
        return found, len(quoted), asked

    return read


@pytest.mark.parametrize("clock", ["00:05", "08:55", "09:14"])
def test_before_the_open_today_has_no_candle_and_no_quote_is_asked(days, clock):
    found, quoted, asked = days(clock)
    assert (found, quoted) == ([28, 29], 0)
    assert asked == [("2026-12-30", "NSE")]  # an index follows its exchange's cash market


@pytest.mark.parametrize("clock", ["09:15", "12:00", "18:00"])
def test_from_the_open_on_today_s_candle_is_made_of_the_quote(days, clock):
    assert days(clock)[:2] == ([28, 29, 30], 1)


def test_a_calendar_that_cannot_say_changes_nothing(days):
    assert days("08:55", opens=None)[:2] == ([28, 29, 30], 1)


def test_another_exchange_is_asked_by_its_own_name(days):
    assert days("08:55", opens="09:00", exchange="MCX")[2] == [("2026-12-30", "MCX")]
