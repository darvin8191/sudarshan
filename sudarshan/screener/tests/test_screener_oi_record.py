"""The ``oi_record`` op (M9.25 with M11.11, N6.1): the build-up board's yesterday.

The board measures today's open interest against the trading session before today and no other:
the op answers the futures' rows of the newest recorded session before today only when that is
the session before today, each with today's OpenAlgo symbol, and names the session that is
missing otherwise. Read-only: screener.db on the store thread, the master off the loop, and no
feed or OpenAlgo call. Answered while only the record runs; with both switches off, as off.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from screener_helpers import ms
from test_screener_feed_runtime import FakeFeed
from test_screener_runtime import Calendar
from test_screener_service import FERNET, sealed, settings_for
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.screener import record_ops, universe
from sudarshan.screener import store as store_module
from sudarshan.screener.api import RECORD_OPS, ScreenerApi
from sudarshan.screener.ops import ApiError
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.service import Service
from sudarshan.screener.store import OWNER, ScreenerStore

AT = ms("2026-10-27", "15:44:58")
#: Tue 27 Oct's record: two futures, a NIFTY call, and a future no longer listed today.
TUESDAY = [
    {"key": "NSE_FO|1", "session": 20261027, "oi": 2_400_000, "at": AT},  # RELIANCE30OCT26FUT
    {"key": "NSE_FO|5", "session": 20261027, "oi": 12_000_000, "at": AT + 1500},  # NIFTY30OCT26FUT
    {"key": "NSE_FO|26000", "session": 20261027, "oi": 55_000, "at": AT},  # NIFTY30OCT2625000CE
    {"key": "NSE_FO|999", "session": 20261027, "oi": 10, "at": AT},  # expired since
]


@pytest.fixture
def desk(tmp_path, master_fixture):  # noqa: F811
    """The service as the record alone runs it: the screener off, the store open, the feed job's
    source (a fake feed) registered; the clock and calendar the test's."""
    made: list[Service] = []

    def build(today: str, *, record_only=True, enabled=False, rows=TUESDAY, source=True):
        svc = Service(settings_for(1, SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path)), FERNET, jobs={})
        svc.store = ScreenerStore(tmp_path / "screener.db")
        svc.store.write(OWNER, lambda tx: tx.daily_put("oi_daily", rows))
        svc.enabled, svc.record_only = enabled, record_only
        svc.clock = lambda: ms(today, "10:30")
        svc._calendar = Calendar()
        if source:
            feed = FakeFeed()
            svc.parts["source"] = LiveSource(
                svc.store, feed, master_fixture, svc.settings, svc.clock, Calendar()
            )
        made.append(svc)
        return svc

    yield build
    for svc in made:
        svc.store.close()
    store_module.stop()


@pytest.fixture
def no_network(monkeypatch):
    """Any HTTP call from the op fails the test: the feed and OpenAlgo are never asked."""

    def refuse(*args, **kwargs):
        raise AssertionError("the op made an HTTP call")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)


def ask(svc) -> dict:
    """One sealed oi_record through the API's own gate (the record-only switch included)."""
    server = ScreenerApi(svc, FERNET)
    return asyncio.run(server._route("POST", "/v1/oi_record", sealed("oi_record")))


def test_the_session_before_today_is_answered_with_today_s_symbols(desk, no_network):
    svc = desk("2026-10-28")  # Wednesday: the session before is Tuesday
    got = ask(svc)
    assert got["status"] == "success"
    data = got["data"]
    assert (data["session"], data["expected"]) == (20261027, 20261027)
    assert data["rows"] == [
        {"symbol": "NIFTY30OCT26FUT", "exchange": "NFO", "oi": 12_000_000, "at": AT + 1500},
        {"symbol": "RELIANCE30OCT26FUT", "exchange": "NFO", "oi": 2_400_000, "at": AT},
    ], "futures only, joined to today's master; the call and the expired contract left out"
    assert data["words"] == "Open interest at the close of Tue 27 Oct, the session before today."
    assert svc.parts["source"].feed.claims == [], "the feed was not asked"


def test_a_session_gap_is_named_and_never_read_as_yesterday(desk, no_network):
    """Monday's session before is Friday. The record holds Thursday's newest (Friday's close was
    missed): nothing is answered from it, since Thursday to Monday is not one day's change. A rule
    of "the newest session before today" would answer Thursday's rows as yesterday's."""
    thursday = [{**row, "session": 20261029} for row in TUESDAY]
    svc = desk("2026-11-02", rows=thursday)
    data = ask(svc)["data"]
    assert (data["session"], data["expected"], data["rows"]) == (20261029, 20261030, [])
    assert data["words"] == (
        "Fri 30 Oct's record is missing: no open interest was recorded at its close."
    )


def test_a_weekend_reads_friday_s_record_as_the_session_before_today(desk, no_network):
    friday = [{**row, "session": 20261030} for row in TUESDAY]
    data = ask(desk("2026-10-31", rows=friday))["data"]  # Saturday
    assert (data["session"], data["expected"]) == (20261030, 20261030)
    assert [row["symbol"] for row in data["rows"]] == ["NIFTY30OCT26FUT", "RELIANCE30OCT26FUT"]


def test_today_s_own_record_is_never_the_base(desk, no_network):
    """After 15:50 today's rows are there too; the board still measures from the session before."""
    today = [{**row, "session": 20261028} for row in TUESDAY]
    svc = desk("2026-10-28", rows=[*TUESDAY, *today])
    svc.clock = lambda: ms("2026-10-28", "16:30")
    data = ask(svc)["data"]
    assert data["session"] == 20261027 and len(data["rows"]) == 2


def test_nothing_recorded_yet_is_said_and_no_master_is_read(desk, no_network):
    svc = desk("2026-10-28", rows=[], source=False)  # no master either: it is not needed
    data = ask(svc)["data"]
    assert data == {"session": None, "expected": 20261027, "rows": [],
                    "words": record_ops.WORDS["empty"]}  # fmt: skip


def test_with_both_switches_off_it_answers_off_and_reads_nothing(desk, no_network, monkeypatch):
    svc = desk("2026-10-28", record_only=False, enabled=False)
    monkeypatch.setattr(svc.store, "aread", None)  # any read would fail
    assert ask(svc) == {
        "status": "success",
        "data": {"enabled": False, "message": "The screener is switched off on the server."},
    }


def test_it_is_answered_with_the_screener_on_and_while_the_record_runs_alone(desk, no_network):
    assert "oi_record" in RECORD_OPS
    on = ask(desk("2026-10-28", record_only=False, enabled=True))["data"]
    assert on["session"] == 20261027 and len(on["rows"]) == 2


def test_a_master_that_cannot_be_read_is_said_in_words(desk, no_network, tmp_path):
    svc = desk("2026-10-28", source=False)
    svc.settings = SimpleNamespace(openalgo_db=tmp_path / "missing" / "openalgo.db")
    with pytest.raises(ApiError) as caught:
        ask(svc)
    assert (caught.value.code, caught.value.message) == ("refused", record_ops.WORDS["master"])
    assert caught.value.message.startswith("Today's master contract is not available yet")


@pytest.mark.parametrize("how", ["emptied", "downloading", "other futures"])
def test_during_the_morning_master_download_it_refuses_and_never_answers_no_rows(
        desk, no_network, monkeypatch, how):  # fmt: skip
    """Review L4: while OpenAlgo refills its symbol table the answer had no rows and still said
    "Open interest at the close of ...", which the board reads as nothing recorded."""
    svc = desk("2026-10-28")
    kept = universe.Master.rows
    if how == "emptied":
        monkeypatch.setattr(universe.Master, "rows", lambda self, exchange, kinds=None: [])
    elif how == "downloading":
        monkeypatch.setattr(universe.Master, "download", lambda self: ("downloading", None))
    else:  # filled in part: futures, but none the record holds
        monkeypatch.setattr(universe.Master, "rows", lambda self, exchange, kinds=None: [
            row for row in kept(self, exchange, kinds) if row.key == "NSE_FO|2"])  # fmt: skip
    with pytest.raises(ApiError) as caught:
        ask(svc)
    assert (caught.value.code, caught.value.message) == ("refused", record_ops.WORDS["master"])


def test_the_answer_is_pure_over_its_inputs():
    listed = {"NSE_FO|1": universe.Listing("RELIANCE30OCT26FUT", "NFO", "NSE_FO|1", "FUT")}
    rows = [{"key": "NSE_FO|1", "oi": "7", "at": None}]
    assert record_ops.oi_answer(20261027, 20261027, rows, listed)["rows"] == [
        {"symbol": "RELIANCE30OCT26FUT", "exchange": "NFO", "oi": 7, "at": None}
    ]
    assert record_ops.oi_answer(20261027, None, rows, listed)["words"] == (
        "The record of the session before today is missing: no open interest was recorded at "
        "its close."
    )
