"""The journal's tools against the real journal service on 127.0.0.1 (M17.3, A1): its own store,
its own ops, its own sealed door. Every trade is synthetic."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime

import pytest

from sudarshan.alerts import loopback
from sudarshan.assistant import fmt, journal, ring, scrub
from sudarshan.assistant.tests.ring_fakes import FakeRing, Refused, Running
from sudarshan.journal import service as journal_service
from sudarshan.journal import store as journal_store
from sudarshan.journal.book import Facts, replay_tx, update_trip
from sudarshan.journal.config import Settings
from sudarshan.journal.core.money import u_to_paise
from sudarshan.journal.reports import archive
from sudarshan.journal.store import JournalStore, Scope

OWNER = Scope.owner()
TODAY = date(2026, 11, 9)


def ist_ms(day: int, clock: str) -> int:
    at = datetime.strptime(f"{day} {clock}", "%Y%m%d %H:%M:%S").replace(tzinfo=fmt.IST)
    return int(at.timestamp() * 1000)


NOW = ist_ms(20261109, "16:30:00")


def fill(trade_id, action, price, day, clock, symbol, qty=65, mode="live"):
    return {"mode": mode, "day": day, "trade_id": trade_id, "order_id": f"o-{trade_id}",
            "exchange": "NFO", "symbol": symbol, "instrument_key": "NSE_FO|50001",
            "product": "MIS", "action": action, "qty": qty, "price_u": int(price * 10_000),
            "value_paise": u_to_paise(qty * int(price * 10_000)),
            "exch_ts_ms": ist_ms(day, clock), "order_ts_ms": None, "source": "stream_read"}  # fmt: skip


def trade(store, n, day, buy, sell, clock="10:00:00", symbol="NIFTY25NOV2625000CE", mode="live"):
    """A round trip: 65 bought, and sold 20 minutes later (``sell`` None leaves it open)."""
    h, m, s = (int(x) for x in clock.split(":"))
    rows = [fill(f"b{n}", "BUY", buy, day, clock, symbol, mode=mode)]
    if sell is not None:
        rows.append(
            fill(f"s{n}", "SELL", sell, day, f"{h:02d}:{m + 20:02d}:{s:02d}", symbol, mode=mode)
        )
    store.write(OWNER, lambda tx: tx.fills_upsert(rows, 1))
    store.write(OWNER, lambda tx: replay_tx(tx, mode, {day}, 1, Facts()))  # fmt: skip


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    """The real journal with five live trades, one open, and one of the sandbox's."""
    from sudarshan.vault import JOURNAL_API_INFO, fernet_for

    here = tmp_path_factory.mktemp("journal")
    settings = Settings(enabled=True, state_dir=here / "state", feed_url="http://127.0.0.1:9",
                        portfolio_url="http://127.0.0.1:9", deployed_tag_file=here / "tag")  # fmt: skip
    key = {"api": fernet_for(os.environ["API_KEY_PEPPER"], JOURNAL_API_INFO)}
    svc = journal_service.Service(settings, key, jobs={})
    svc.store = JournalStore(settings.state_dir / journal_store.DB_FILENAME)
    svc.clock = lambda: NOW
    trade(svc.store, 1, 20261102, 100, 112.5)
    trade(svc.store, 2, 20261103, 100, 95, clock="11:00:00")
    trade(svc.store, 3, 20261109, 100, 104, symbol="NIFTY25NOV2625100CE")
    trade(svc.store, 4, 20261109, 50, 50, clock="14:00:00", symbol="NIFTY25NOV2625200CE")
    trade(svc.store, 5, 20261109, 80, None, clock="15:00:00", symbol="NIFTY25NOV2625300CE")
    trade(svc.store, 6, 20261109, 70, 90, symbol="NIFTY25NOV2625400CE", mode="sandbox")
    first = svc.store.read(OWNER, lambda tx: tx.rows("round_trip", close_day=20261102))[0]
    fomo = svc.store.read(OWNER, lambda tx: tx.rows("tag", name="FOMO"))[0]
    svc.store.write(OWNER, lambda tx: update_trip(tx, first["id"], 1, {
        "strategy_override": "Opening drive", "mistakes": [fomo["id"]], "risk_paise": 50_000,
        "notes": "Asha said to hold; call 98765 43210."}, 1))  # fmt: skip
    asyncio.run(archive(svc, "eod", "20261109", "Day report, Mon 9 Nov 2026\nNet +₹260.00", {},
                        NOW, announce=False))  # fmt: skip
    asyncio.run(archive(svc, "weekly", "2026W45", "Week 45 in review", {}, NOW, announce=False))
    running = Running(svc.api)
    yield svc, running, first["id"]
    running.close()
    svc.store.close()
    journal_store.stop()


@pytest.fixture
def asked(book, monkeypatch):
    """Call a tool as the connector does and read its answer."""
    _, running, _ = book
    monkeypatch.setenv("SUDARSHAN_JOURNAL_API_URL", running.url)
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.holder(url))
    monkeypatch.setattr(journal, "now_ms", lambda: NOW)
    monkeypatch.setattr(journal, "today", lambda: TODAY)
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Asha Example",)))
    return lambda tool, **args: json.loads(tool(**args))


def test_the_months_trades_newest_first_each_with_its_result(asked):
    said = asked(journal.journal_trades)
    assert said["read_at"] == "9 Nov 2026, 16:30:00 IST"
    assert said["about"] == ("Closed trades, 1 to 9 Nov 2026 (Live), from SUDARSHAN's journal.")
    assert said["figures"]["closed trades"] == "4 (won 2, lost 2)"  # flat before charges: a loss
    assert said["figures"]["result after est. charges"].startswith("+₹")
    rows = said["rows"]
    assert [r["what"] for r in rows] == [
        "NIFTY 25 NOV 25200 CE", "NIFTY 25 NOV 25100 CE", "NIFTY 25 NOV 25000 CE",
        "NIFTY 25 NOV 25000 CE",
    ]  # fmt: skip
    first = rows[1]
    assert (first["side"], first["product"], first["quantity"]) == ("LONG", "MIS", "65")
    assert first["bought at"] == "₹100.00 on average, 10:00"
    assert first["sold at"] == "₹104.00 on average, 10:20"
    assert first["before charges"] == "+₹260.00" and first["held for"] == "20 min"
    assert first["result"].endswith(" after est. charges") and "strategy" in first
    assert rows[3]["mistakes noted"] == ["FOMO"] and rows[3]["strategy"] == "Opening drive"
    assert rows[3]["bought at"] == "₹100.00 on average, 2 Nov 10:00"
    assert rows[3]["against its planned risk"].endswith("R")


def test_the_open_trades_the_strategys_and_the_sandboxes_own(asked):
    said = asked(journal.journal_trades, status="open", period="last month")
    assert said["about"] == "Open trades now (Live), from SUDARSHAN's journal."
    assert [r["status"] for r in said["rows"]] == ["still open"]
    assert "result" not in said["rows"][0] and "sold at" not in said["rows"][0]
    assert said["notes"] == [
        "An open trade's profit or loss moves with the price: get_position_book has it."
    ]
    assert len(asked(journal.journal_trades, strategy="opening DRIVE")["rows"]) == 1
    sandbox = asked(journal.journal_trades, mode="Sandbox")
    assert "(Sandbox)" in sandbox["about"] and len(sandbox["rows"]) == 1
    assert asked(journal.journal_trades, period="yesterday") == {
        "read_at": "9 Nov 2026, 16:30:00 IST", "rows": [],
        "about": "Closed trades, Sun 8 Nov 2026 (Live), from SUDARSHAN's journal. There are none.",
    }  # fmt: skip


def test_one_trade_in_full_with_its_fills_and_the_owners_words_without_names(asked, book):
    said = asked(journal.journal_trade, trade=book[2])
    assert said["about"] == f"Trade {book[2]} of SUDARSHAN's journal (Live)."
    figures = said["figures"]
    assert figures["before charges"] == "+₹812.50" and figures["planned risk"] == "₹500.00"
    assert figures["his note"] == "a family member said to hold; call [hidden]."
    assert figures["charges, est."].startswith("₹") and "STT" in figures["charges, est."]
    assert [r["fill"] for r in said["rows"]] == ["BUY 65 at ₹100.00", "SELL 65 at ₹112.50"]
    gone = asked(journal.journal_trade, trade=9_999)
    assert gone["available"] is False and gone["words"].endswith(".")


def test_a_day_with_its_trades_and_what_is_still_open(asked):
    said = asked(journal.journal_day)
    assert said["about"] == "Mon 9 Nov 2026 (Live), from SUDARSHAN's journal."
    assert said["figures"]["still open"] == "1 trade" and len(said["rows"]) == 2
    past = asked(journal.journal_day, day="2 Nov")
    assert "still open" not in past["figures"] and len(past["rows"]) == 1
    quiet = asked(journal.journal_day, day="2026-11-08")
    assert quiet["about"].endswith("No trade was closed that day.") and "figures" not in quiet
    assert asked(journal.journal_day, day="2026-11-10")["words"] == "That day has not come yet."


def test_the_statistics_are_the_analytics_pages_own(asked, book):
    said = asked(journal.journal_stats)
    figures = said["figures"]
    assert figures["closed trades"].startswith("4 (won ")
    assert figures["before charges"] == "+₹747.50"  # 812.50 - 325 + 260 + 0
    assert figures["net after charges"].endswith(" est.") and figures["win rate"].endswith("%")
    assert figures["best day"].endswith("on Mon 2 Nov 2026 (1 trade)")
    assert figures["worst day"].endswith("on Tue 3 Nov 2026 (1 trade)")
    named = {(r["by"], r["name"]) for r in said["rows"]}
    assert {("strategy", "Opening drive"), ("strategy", "Manual"), ("mistake", "FOMO"),
            ("how long it was held", "5 to 30 min")} <= named  # fmt: skip
    assert said["notes"] == [
        "Under about 30 trades these figures say little: one trade can turn them."
    ]
    none = asked(journal.journal_stats, period="last week", strategy="No such")
    assert none["about"].endswith("There are none in SUDARSHAN's journal.")


def test_a_reports_own_words_by_its_kind_and_period(asked):
    said = asked(journal.journal_report)
    assert said["about"] == "Day report, Mon 9 Nov 2026, as SUDARSHAN sent it."
    assert said["figures"]["report"] == "Day report, Mon 9 Nov 2026\nNet +₹260.00"
    assert asked(journal.journal_report, kind="week")["about"].startswith(
        "Week in review, week 45 of 2026"
    )
    assert asked(journal.journal_report, kind="day", period="2026-11-02")["words"] == (
        "There is no Day report for that. The newest is Mon 9 Nov 2026."
    )
    assert asked(journal.journal_report, kind="brief")["about"] == (
        "There is no Morning brief in SUDARSHAN's journal yet."
    )
    assert asked(journal.journal_report, kind="week", period="last")["words"] == (
        "Give a week as 2026W45, or leave it out for the newest."
    )


@pytest.mark.parametrize(
    ("tool", "args", "words"),
    [
        (journal.journal_trades, {"mode": "paper"},
         "The mode is one of: live, sandbox, analyze, analyzer."),
        (journal.journal_trades, {"period": "decade"}, None),
        (journal.journal_stats, {"start": "soon"}, None),
        (journal.journal_trade, {"trade": "abc"}, "The trade is a whole number from 1 up."),
        (journal.journal_report, {"kind": "tax"}, None),
    ],
)  # fmt: skip
def test_what_it_cannot_read_is_a_sentence_and_nothing_is_asked(asked, tool, args, words):
    said = asked(tool, **args)
    assert said["available"] is False and said["words"].endswith(".")
    assert words is None or said["words"] == words


def test_the_days_own_figure_says_when_and_how_sure(monkeypatch):
    """The figure of this instant is the day watch's, a job the service above does not run: the
    fake answers as ``day_curve`` does."""
    fake = FakeRing()
    fake.point(monkeypatch, "journal")
    monkeypatch.setattr(journal, "now_ms", lambda: NOW)
    monkeypatch.setattr(journal, "today", lambda: TODAY)
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    fake.answers["journal", "trips"] = []
    fake.answers["journal", "day_curve"] = {
        "day": 20261109, "points": [],
        "best": {"pnl_paise": 412_000, "at_ms": ist_ms(20261109, "11:05:00")},
        "worst": {"pnl_paise": -90_000, "at_ms": ist_ms(20261109, "09:25:00")},
        "now": {"pnl_paise": 260_000, "open_trades": 1, "closed_trades": 2, "fresh": False,
                "waiting": 1, "approximate": True, "at_ms": ist_ms(20261109, "15:29:00")},
    }  # fmt: skip
    said = json.loads(journal.journal_day())
    assert said["figures"] == {
        "still open": "0 trades", "today so far, before charges": "+₹2,600.00 at 15:29",
        "best of the day": "+₹4,120.00 at 11:05", "worst of the day": "−₹900.00 at 09:25",
    }  # fmt: skip
    assert said["notes"] == [
        "That figure waits for a price on 1 open trade.",
        "It is approximate: a carried trade had no previous close to count from.",
    ]
    fake.answers["journal", "trips"] = Refused("off", "The journal is switched off.")
    assert json.loads(journal.journal_day())["words"] == "The journal is switched off."
    fake.close()


def test_a_trade_the_fills_do_not_finish_counts_once_its_result_is_known(monkeypatch):
    """As the journal answers from v0.26.0: a contract held to expiry and a position opened before
    the journal are among the closed trades as soon as what was missing is known, and TRINETRA's
    regime at entry is told where there is one."""
    fake = FakeRing()
    fake.point(monkeypatch, "journal")
    monkeypatch.setattr(journal, "now_ms", lambda: NOW)
    monkeypatch.setattr(journal, "today", lambda: TODAY)
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    one = {"id": 1, "symbol": "NIFTY03NOV2625000CE", "exchange": "NFO", "side": "long",
           "product": "NRML", "mode": "live", "qty_max": 65, "entry_avg_u": 1_000_000,
           "exit_avg_u": 1_250_000, "opened_ms": ist_ms(20261102, "10:00:00"),
           "closed_ms": ist_ms(20261103, "15:30:00"), "gross_paise": 162_500,
           "net_paise": 150_000, "charges_est_paise": 12_500, "hold_s": 106_200}  # fmt: skip
    held = {**one, "status": "expired", "expired_day": 20261103, "settle_level_u": 250_250_000,
            "settle_source": "half_hour", "settle_estimated": True}  # fmt: skip
    before = {**one, "id": 2, "status": "unmatched", "own_open_day": 20260928, "hold_s": None,
              "net_paise": -90_000}  # fmt: skip
    waiting = {**one, "id": 3, "status": "expired", "expired_day": 20261103, "gross_paise": None,
               "net_paise": None, "exit_avg_u": None}  # fmt: skip
    fake.answers["journal", "trips"] = [held, before]
    said = json.loads(journal.journal_trades())
    assert said["figures"] == {
        "closed trades": "2 (won 1, lost 1)", "result after est. charges": "+₹600.00",
    }  # fmt: skip
    first, second = said["rows"]
    assert first["status"] == ("held to its expiry on Tue 3 Nov 2026, settlement value estimated")
    assert first["result"] == "+₹1,500.00 after est. charges"
    assert first["sold at"] == "₹125.00 on average, 3 Nov 15:30" and first["side"] == "LONG"
    assert second["status"] == "the owner gave its opening price"
    assert second["bought at"] == "₹100.00 on average, Mon 28 Sep 2026"
    fake.answers["journal", "trips"] = [waiting]
    (row,) = json.loads(journal.journal_trades(status="expired"))["rows"]
    assert row["status"] == "Ended at expiry, which has no fill: its result is not known here."
    assert "result" not in row and "sold at" not in row

    fake.answers["journal", "trip_get"] = {
        **held, "fills": [], "settlement": {"underlying": "NIFTY"},
        "context": {"instrument": "NIFTY", "known": True, "label": "FII distribution"}}  # fmt: skip
    figures = json.loads(journal.journal_trade(trade=1))["figures"]
    assert figures["contract settled at"] == (
        "NIFTY 25,025.00, the average of the last half hour, an estimate"
    )
    assert figures["TRINETRA at its entry"] == "NIFTY: FII distribution"
    block = {"trips": 2, "wins": 1, "losses": 1, "net_paise": 60_000, "charges_estimated": True}
    fake.answers["journal", "analytics"] = {
        "metrics": block,
        "by_regime": {"rows": [{"name": "FII distribution", "metrics": block}], "without": 1}}  # fmt: skip
    stats = json.loads(journal.journal_stats())
    assert stats["rows"] == [{"by": "TRINETRA's regime at entry", "name": "FII distribution",
                              "trades": "2", "net after charges": "+₹600.00 est."}]  # fmt: skip
    assert stats["notes"][-1] == (
        "1 trade had no fresh reading of TRINETRA at entry: no regime counts them."
    )
    fake.close()


def test_more_trades_than_a_chat_holds_are_counted(monkeypatch):
    fake = FakeRing()
    fake.point(monkeypatch, "journal")
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    one = {"symbol": "SBIN", "exchange": "NSE", "side": "long", "status": "closed", "product": "CNC",
           "qty_max": 10, "net_paise": 100, "opened_ms": NOW, "closed_ms": NOW, "mode": "live",
           "entry_avg_u": 8_000_000, "exit_avg_u": 8_001_000, "charges_actual_paise": 5}  # fmt: skip
    fake.answers["journal", "trips"] = [{**one, "id": n} for n in range(500)]
    said = json.loads(journal.journal_trades(period="all"))
    assert len(said["rows"]) == journal.SHOWN
    assert said["more"].startswith("and at least 475 more. Ask for a shorter period to see them.")
    assert said["figures"]["result after charges"] == "+₹500.00"
    assert said["notes"] == ["The figures above count the newest 500 trades only."]
    fake.close()
