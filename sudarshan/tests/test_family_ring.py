"""v0.27.0: how the family's publisher asks a SUDARSHAN service on this server (``publish/ring.py``),
and the parts made of what a service answers. The reads it may ask are named one by one; nothing
that writes, sends or orders is among them, and the family process holds none of these keys.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from family_bridge_app import reset_users
from family_part_kit import (
    MEMBER,
    OTHER,
    ask,
    data_of,
    give,
    opened,
    privacy_of,
    refused,
    ring_service,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "family" / "tests"))

from family_shapes import assert_shape, names_in  # noqa: E402

from sudarshan.alerts import loopback  # noqa: E402
from sudarshan.family import contract  # noqa: E402
from sudarshan.family.publish import ring  # noqa: E402

AT = 1_763_265_600_000


@pytest.fixture(scope="module", autouse=True)
def _users():
    reset_users()


@pytest.fixture
def world(monkeypatch, tmp_path):
    with opened(monkeypatch, tmp_path, []) as made:
        yield made


# ---- the reader -------------------------------------------------------------------------------------
def test_only_named_reads_can_be_asked_and_none_of_them_writes():
    writes = re.compile(r"create|update|delete|set|put|add|remove|save|clear|send|order|place|run$|"
                        r"apply|import|undo|pause|resume|mark|test|export")  # fmt: skip
    for name, ops in ring.READS.items():
        assert name in ring.SERVICES and ops
        for op in ops:
            assert not writes.search(op), (name, op)
    for name, op in (("screener", "screen_delete"), ("screener", "run"), ("risk", "state"),
                     ("journal", "note_set"), ("portfolio", "goal_update")):  # fmt: skip
        with pytest.raises(ValueError):
            ring.ask(name, op)


def test_a_read_is_sealed_for_its_service_as_the_owners_own_page_asks(world, monkeypatch):
    with ring_service(monkeypatch, "screener") as screener:
        screener.answers["runs"] = {"runs": []}
        assert ring.ask("screener", "runs", {"id": 7, "limit": 1}) == {"runs": []}
        assert screener.calls == [("runs", {"id": 7, "limit": 1})] and screener.refused == []


@pytest.mark.parametrize("answer", [b"", b"not json", b"[]", (500, {"status": "error"}),
                                    (200, {"status": "success", "data": []}),
                                    (200, {"status": "error", "error": {"code": "refused"}})])  # fmt: skip
def test_an_answer_that_is_not_one_is_down(world, monkeypatch, answer):
    with ring_service(monkeypatch, "screener") as screener:
        screener.answers["state"] = answer
        with pytest.raises(ring.Down):
            ring.ask("screener", "state")


def test_switched_off_nobody_there_or_another_program_on_the_port(world, monkeypatch):
    with ring_service(monkeypatch, "screener") as screener:
        screener.off = "The screener is switched off on the server."
        with pytest.raises(ring.Off):
            ring.ask("screener", "state")
        sent = len(screener.calls)
        monkeypatch.setattr(loopback, "holder", lambda url, *a, **k: loopback.OTHER)
        with pytest.raises(ring.Down):
            ring.ask("screener", "state")
        assert len(screener.calls) == sent  # nothing went to a port somebody else holds
    monkeypatch.undo()
    monkeypatch.setenv("SUDARSHAN_SCREENER_API_URL", "http://127.0.0.1:1")
    with pytest.raises(ring.Down):
        ring.ask("screener", "state")


def test_the_address_is_always_this_server(monkeypatch):
    for name, service in ring.SERVICES.items():
        monkeypatch.setenv(f"SUDARSHAN_{service.setting}_API_URL", "http://example.invalid:80")
        assert ring.url_of(name) == f"http://127.0.0.1:{service.port}"
        monkeypatch.setenv(f"SUDARSHAN_{service.setting}_HTTP_PORT", "6001")
        assert ring.url_of(name) == "http://127.0.0.1:6001"


def test_the_addresses_and_keys_are_the_bridges_own(monkeypatch):
    """The publisher asks each service where its own bridge does, under the same purpose."""
    import blueprints.sudarshan_journal as journal
    import blueprints.sudarshan_portfolio as portfolio
    import blueprints.sudarshan_screener as screener
    import blueprints.sudarshan_signals as signals

    for name, own in (("journal", journal), ("portfolio", portfolio), ("screener", screener),
                      ("signals", signals)):  # fmt: skip
        setting = ring.SERVICES[name].setting
        for port in (None, "6102"):
            if port:
                monkeypatch.setenv(f"SUDARSHAN_{setting}_HTTP_PORT", port)
            assert ring.url_of(name) == own._service_url(), name
        sealed = ring.SERVICES[name].seal.get().encrypt(b"x")
        assert own._fernet().decrypt(sealed) == b"x", name


# ---- the shared scans (M9.27) ---------------------------------------------------------------------------
def screen(ident: int, **over) -> dict:
    """A saved scan as the screener's ``state`` answers it, the owner's method and all."""
    return {"id": ident, "version": 3, "name": f"Scan {ident}", "status": "active",
            "where": "F&O stocks · 15-min", "spec": {"where": {"all": ["the owner's method"]}},
            "matches": 2, "target_name": "My list", "alerts": "on", "last_run_id": 9, **over}  # fmt: skip


def run(ident: int = 9, status: str = "done") -> dict:
    return {"id": ident, "screen_id": 7, "at": AT, "candle": "10:15 to 10:30", "matches": 2,
            "entered": 1, "exited": 0, "missing": 0, "not_checked": 3, "status": status,
            "marks": ["would have raised an alert"], "alerts": "Telegram"}  # fmt: skip


def found(n: int, **over) -> dict:
    return {"member_id": 1, "key": f"NSE_EQ|HIT{n}", "symbol": f"HIT{n}", "exchange": "NSE",
            "rank": n, "values": "RSI 71.2", "chip": {"text": "added"}, "ltp": 10_050 + n,
            "change_pct": 1.25, "forming": False, **over}  # fmt: skip


@pytest.fixture
def screener(world, monkeypatch):
    with ring_service(monkeypatch, "screener") as fake:
        fake.answers["state"] = {"enabled": True, "screens": [screen(7), screen(8), screen(9)]}
        fake.answers["runs"] = lambda args: {"runs": [run(12, "failed"), run(11)]}
        fake.answers["results"] = lambda args: {
            "screen_id": args["id"], "run": run(), "rows": [found(1), found(2, ltp=None, change_pct=None)],
            "not_checked": {"count": 3, "reasons": ["Not checked: warming up"], "groups": [
                {"reason": "Not checked: warming up", "count": 3,
                 "symbols": ["ACC", "BEL", "CIPLA", "DLF", "EIL", "FACT"], "keys": ["NSE_EQ|1"]}]},
            "ex_dates": None}  # fmt: skip
        yield fake


HIDDEN = {"spec", "target_name", "alerts", "marks", "values", "chip", "member_id", "version", "keys",
          "forming", "last_run_id"}  # fmt: skip


def test_the_scans_listed_are_the_ones_the_note_gives_with_their_last_finished_check(
    world, screener
):
    give("scan", "7")
    give("scan", "9")
    give("scan", "8", member=MEMBER + 1)
    answer = data_of(ask(world.client, "scans"))
    assert_shape(answer, "InternalScans")
    assert [s["id"] for s in answer["scans"]] == [7, 9]
    assert answer["scans"][0]["run"]["at"] == AT  # the failed one before it is not an answer
    assert not names_in(answer) & HIDDEN and "method" not in str(answer)
    assert {args.get("id") for op, args in screener.calls if op == "runs"} == {7, 9}


def test_one_scan_is_its_rows_in_rupees_and_what_was_not_checked(world, screener):
    give("scan", "7")
    answer = data_of(ask(world.client, "scan", id=7))
    assert_shape(answer, "InternalScan")
    assert answer["scan"]["name"] == "Scan 7" and answer["scan"]["run"]["not_checked"] == 3
    assert answer["rows"] == [
        {"rank": 1, "symbol": "HIT1", "exchange": "NSE", "instrument_key": "NSE_EQ|HIT1",
         "ltp": 100.51, "change_percent": 1.25},
        {"rank": 2, "symbol": "HIT2", "exchange": "NSE", "instrument_key": "NSE_EQ|HIT2",
         "ltp": None, "change_percent": None}]  # fmt: skip
    group = answer["not_checked"]["groups"][0]
    assert group == {"reason": "Not checked: warming up", "count": 3,
                     "symbols": ["ACC", "BEL", "CIPLA", "DLF", "EIL"]}  # fmt: skip
    assert not names_in(answer) & HIDDEN


def test_a_scan_the_note_does_not_give_is_refused_before_the_screener_is_asked(world, screener):
    give("scan", "7")
    refused(ask(world.client, "scan", id=8), 403, "not_shared")
    assert screener.calls == []


def test_a_scan_the_owner_deleted_is_gone_and_its_results_are_not_asked_for(world, screener):
    give("scan", "70")
    answer = data_of(ask(world.client, "scan", id=70))
    assert (answer["state"], answer["scan"], answer["rows"]) == ("ok", None, [])
    assert [op for op, _ in screener.calls] == ["state"]


def test_the_screener_off_or_silent_is_said_as_a_state(world, screener):
    give("scan", "7")
    screener.off = "Off."
    for op, fields in (("scans", {}), ("scan", {"id": 7})):
        answer = data_of(ask(world.client, op, **fields))
        assert answer["state"] == "off"
    screener.off, screener.answers["state"] = None, b"not json"
    assert data_of(ask(world.client, "scans")) == {"state": "down", "scans": []}
    assert data_of(ask(world.client, "scan", id=7))["state"] == "down"


def test_a_long_result_is_cut_to_what_a_phone_takes(world, screener):
    give("scan", "7")
    screener.answers["results"] = lambda args: {"run": run(), "rows": [found(n) for n in range(300)],
                                                "not_checked": {"count": 0}}  # fmt: skip
    answer = data_of(ask(world.client, "scan", id=7))
    assert len(answer["rows"]) == contract.LIMITS["scan_rows"]
    assert answer["not_checked"] == {"count": 0, "groups": []}


# ---- the journal and one day's report (M14.9, M16.14) -------------------------------------------------
def trip(net: int, day: int, charges: int = 1_000, **over) -> dict:
    """A closed trade as the journal counts one, with what only its owner may read."""
    return {"symbol": "OWNERS-SYMBOL", "net_paise": net, "gross_paise": net + charges,
            "charges_paise": charges, "charges_actual_paise": None, "charges_modelled": True,
            "close_day": day, "strategy": "Owner's method", "note": "why I took it",
            "qty": 4_321, **over}  # fmt: skip


@pytest.fixture
def journal(world, monkeypatch):
    """The journal, answering ``analytics`` with its own counting of these trades."""
    from sudarshan.journal.core import metrics

    trades = [trip(50_000, 20261116), trip(-20_000, 20261116), trip(10_000, 20261117),
              trip(0, 20261117), trip(5_000, 20261118, charges=0, charges_modelled=False)]  # fmt: skip

    def analytics(args):
        rows = [t for t in trades
                if args.get("from", 0) <= t["close_day"] <= args.get("to", 99_999_999)]  # fmt: skip
        return {"metrics": metrics.compute(rows), "calendar": metrics.calendar(rows),
                "by_strategy": metrics.blocks(rows, "strategy"), "equity": {"points": [1, 2]},
                "beta": None}  # fmt: skip

    with ring_service(monkeypatch, "journal") as fake:
        fake.answers["analytics"] = analytics
        yield fake


OWNERS_OWN = ("OWNERS-SYMBOL", "method", "4321", "why I", "largest", "by_strategy", "equity")


def test_the_journal_is_counts_and_no_money_at_the_level_the_owner_starts_with(world, journal):
    give("journal", "trades", level="restricted")
    answer = data_of(ask(world.client, "journal", period="month"))
    assert_shape(answer, "InternalJournal")
    assert answer["totals"] == {"trades": 5, "won": 3, "lost": 1, "flat": 1, "won_percent": 75.0}
    assert answer["money"] is None
    assert answer["days"] == [
        {"day": 20261116, "trades": 2, "won": 1, "net_paise": None},
        {"day": 20261117, "trades": 2, "won": 1, "net_paise": None},
        {"day": 20261118, "trades": 1, "won": 1, "net_paise": None}]  # fmt: skip
    assert journal.calls == [("analytics", {"mode": "live", "period": "month"})]
    said = str(answer)
    assert not [word for word in (*OWNERS_OWN, "50000", "45000", "3000") if word in said]


def test_the_money_comes_only_with_the_level_that_says_so(world, journal):
    give("journal", "trades", level="view")
    answer = data_of(ask(world.client, "journal", period="fy"))
    assert_shape(answer, "InternalJournal")
    assert answer["money"] == {"net_paise": 45_000, "gross_paise": 49_000, "charges_paise": 4_000,
                               "charges_estimated": True, "charges_missing": 1}  # fmt: skip
    assert [d["net_paise"] for d in answer["days"]] == [30_000, 10_000, 5_000]
    assert not [word for word in OWNERS_OWN if word in str(answer)]


def test_one_days_report_is_that_day_alone(world, journal):
    give("journal", "trades", level="view")
    answer = data_of(ask(world.client, "journal", day=20261116))
    assert (answer["totals"]["trades"], answer["money"]["net_paise"]) == (2, 30_000)
    assert [d["day"] for d in answer["days"]] == [20261116]
    assert journal.calls == [("analytics", {"mode": "live", "from": 20261116, "to": 20261116})]
    none = data_of(ask(world.client, "journal", day=20261115))
    assert none["totals"] == {"trades": 0, "won": 0, "lost": 0, "flat": 0, "won_percent": None}


@pytest.mark.parametrize("bad", [{}, {"period": "month", "day": 20261116}, {"day": 20261340},
                                 {"day": 1}, {"period": "all"}, {"day": "20261116"}])  # fmt: skip
def test_the_journal_takes_a_period_or_a_day_and_nothing_else(world, journal, bad):
    give("journal", "trades")
    refused(ask(world.client, "journal", **bad), 400, "unreadable")
    assert journal.calls == []


def test_the_journal_off_or_silent_is_a_state_and_never_zero_trades(world, journal):
    give("journal", "trades")
    journal.off = "Off."
    answer = data_of(ask(world.client, "journal", period="today"))
    assert answer == {"state": "off", "totals": None, "money": None, "days": []}
    journal.off, journal.answers["analytics"] = None, b"not json"
    assert data_of(ask(world.client, "journal", period="today"))["state"] == "down"


# ---- the goals (M7.34) ------------------------------------------------------------------------------------
def goal(ident: int, **over) -> dict:
    """A goal as the portfolio's ``goals_list`` answers it, with what only its owner may read."""
    return {"id": ident, "member_id": 1, "name": f"Goal {ident}", "name_alt": None,
            "target_paise": 10_000_000, "target_day": 20301231, "rate_bp": 1_050,
            "tab_ids": [4, 5], "fixed_paise": None, "archived": False, "version": 2,
            "value_now_paise": 4_217_391, "progress_pct": "42.1739", "months_left": 48,
            "required_monthly_paise": 77_700, "on_track": False, "gone_tab_ids": [],
            "problem": None, **over}  # fmt: skip


@pytest.fixture
def portfolio(world, monkeypatch):
    with ring_service(monkeypatch, "portfolio") as fake:
        fake.answers["goals_list"] = {"as_of": AT, "goals": [
            goal(3), goal(4), goal(5, archived=True),
            goal(6, problem="Its figures could not be worked out.", progress_pct="0.0000",
                 value_now_paise=0, required_monthly_paise=0, months_left=0)]}  # fmt: skip
        yield fake


def test_the_goals_are_the_ones_the_note_gives_each_at_its_own_level(world, portfolio):
    give("goal", "3", level="restricted")
    give("goal", "4", level="view")
    give("goal", "5", level="view")  # archived since
    give("goal", "6", level="view", member=MEMBER + 1)
    answer = data_of(ask(world.client, "goals"))
    assert_shape(answer, "InternalGoals")
    first, second = answer["goals"]
    # without the amounts the share reached is left out too (v0.27.0: it gives the target away)
    assert (first["id"], first["percent"], first["months_left"]) == (3, None, 48)
    amounts = ("value_paise", "target_paise", "monthly_paise")
    assert [first[a] for a in amounts] == [None, None, None]
    assert second["percent"] == 42.2
    assert [second[a] for a in amounts] == [4_217_391, 10_000_000, 77_700]
    assert not names_in(answer) & {"tab_ids", "rate_bp", "member_id", "fixed_paise", "archived",
                                   "version", "value_now_paise"}  # fmt: skip


def test_a_goal_that_could_not_be_worked_out_says_so_and_has_no_figure(world, portfolio):
    give("goal", "6", level="view")
    (found,) = data_of(ask(world.client, "goals"))["goals"]
    assert found["problem"] is True and found["partial"] is False
    assert {found[k] for k in ("percent", "months_left", "on_track", "value_paise")} == {None}


def test_the_portfolios_goals_switched_off_are_off_and_not_a_fault(world, portfolio):
    """The portfolio answers a feature that is switched off with ``not_ready``, not with an answer
    that says it is off."""
    give("goal", "3")
    portfolio.answers["goals_list"] = (501, {"status": "error", "error": {
        "code": "not_ready", "message": "Not ready."}})  # fmt: skip
    assert data_of(ask(world.client, "goals")) == {"state": "off", "goals": []}
    portfolio.answers["goals_list"] = (400, {"status": "error", "error": {
        "code": "bad_request", "message": "No."}})  # fmt: skip
    assert data_of(ask(world.client, "goals")) == {"state": "down", "goals": []}


# ---- the member's own privacy, at the publisher too (family review of v0.27.0, finding 7) ----------
@pytest.mark.parametrize(
    ("choice", "totals", "money", "day"),
    [
        ({"pnl": False}, {"trades": 5, "won": None, "lost": None, "flat": None,
                          "won_percent": None}, False,
         {"day": 20261116, "trades": 2, "won": None, "net_paise": None}),
        ({"qty": False}, {"trades": 5, "won": None, "lost": None, "flat": None,
                          "won_percent": None}, False,
         {"day": 20261116, "trades": 2, "won": None, "net_paise": None}),
        ({"orders": False}, {"trades": None, "won": None, "lost": None, "flat": None,
                             "won_percent": 75.0}, True,
         {"day": 20261116, "trades": None, "won": None, "net_paise": 30_000}),
        ({"pnl": False, "orders": False}, {"trades": None, "won": None, "lost": None,
                                           "flat": None, "won_percent": None}, False, None),
        ({"noted": False}, {"trades": None, "won": None, "lost": None, "flat": None,
                            "won_percent": None}, False, None),
    ],
    ids=["P&L hidden", "quantities hidden", "orders hidden", "both hidden", "no note"],
)  # fmt: skip
def test_the_publisher_masks_the_journal_by_the_members_own_privacy(
    world, journal, choice, totals, money, day
):
    """The member's P&L and Orders privacy was applied in the family service only, so a figure
    was masked once. The publisher now cuts by OpenAlgo's own note of it, before the seal, with
    the money switch on. Fails on the old code: every figure left OpenAlgo."""
    privacy_of(MEMBER, **choice)
    give("journal", "trades", level="view")
    answer = data_of(ask(world.client, "journal", period="month"))
    assert_shape(answer, "InternalJournal")
    assert answer["totals"] == totals
    assert (answer["money"] is not None) == money
    assert (answer["days"][0] if answer["days"] else None) == day
    if money:
        assert answer["money"]["charges_missing"] is None  # how many: a count of trades


def test_another_members_privacy_is_their_own(world, journal):
    privacy_of(MEMBER, pnl=False)
    give("journal", "trades", level="view")
    give("journal", "trades", level="view", member=OTHER)
    mine = data_of(ask(world.client, "journal", period="month"))
    theirs = data_of(ask(world.client, "journal", period="month", member_id=OTHER))
    assert mine["money"] is None and theirs["money"]["net_paise"] == 45_000


def test_the_publisher_hides_a_goals_figures_with_the_members_pnl(world, portfolio):
    privacy_of(MEMBER, pnl=False)
    give("goal", "4", level="view")
    (found,) = data_of(ask(world.client, "goals"))["goals"]
    assert (found["name"] != "", found["months_left"]) == (True, 48)
    assert {found[k] for k in ("percent", "on_track", "value_paise", "target_paise",
                               "monthly_paise")} == {None}  # fmt: skip


# ---- the household's net worth (M7.41) --------------------------------------------------------------------
def closed_at(cash: int = 5_000) -> dict:
    """The portfolio's ``networth_close``, with the names and parts only its owner may read."""
    return {"day": 20261224, "net_paise": 95_000 + cash, "parts": [
        {"key": "shares", "tab_id": None, "name": "OWNERS-SHARES", "net_paise": 30_000},
        {"key": "cash", "tab_id": None, "name": "OWNERS-CASH", "net_paise": cash},
        {"key": "tab", "tab_id": 4, "name": "OWNERS-TAB", "net_paise": 65_000}]}  # fmt: skip


def test_the_household_total_is_asked_at_its_close_and_leaves_as_one_figure(world, portfolio):
    """Through the real ask: with the read not named in ``ring.READS`` a member's total would be
    down for ever, and only on a server."""
    portfolio.answers["networth_close"] = closed_at()
    assert ask(world.client, "household").status_code == 403  # no switch, nothing asked
    assert portfolio.calls == []
    give("household", "total")
    privacy_of(MEMBER, funds=False)
    answer = data_of(ask(world.client, "household"))
    assert_shape(answer, "InternalHousehold")
    assert portfolio.calls == [("networth_close", {})] and "OWNERS" not in str(answer)
    assert (answer["total_paise"], answer["with_cash"]) == (95_000, False)
    privacy_of(MEMBER)
    answer = data_of(ask(world.client, "household"))
    assert (answer["total_paise"], answer["with_cash"]) == (100_000, True)
    privacy_of(MEMBER, pnl=False)
    assert data_of(ask(world.client, "household"))["total_paise"] is None


# ---- TRINETRA's reading of the market (M13.7) --------------------------------------------------------------
def reading(module: str, instrument: str, **over) -> dict:
    return {"module": module, "instrument": instrument, "state": "TREND_UP", "label": "Trending up",
            "bias": "bull", "score": 71.5, "confidence": 0.82, "since_ms": AT - 60_000,
            "as_of_ms": AT, "valid_until_ms": None, "horizon": "intraday", "quality": "ok",
            "levels": {"trigger": 25_000.5, "invalid": 24_800, "target": 26_000},
            "inputs": [{"name": "OWNERS-INPUT", "value": "1"}], "why": {"en": "OWNERS-REASON"},
            "lapsed": False, "sessions": 2, "published_ms": AT, "doc_seq": 9, **over}  # fmt: skip


@pytest.fixture
def trinetra(world, monkeypatch):
    with ring_service(monkeypatch, "signals") as fake:
        fake.answers["state"] = {
            "now_ms": AT, "lang": "hi", "notes": [], "alerts": [{"title": "OWNERS-ALERT"}],
            "freshness": {"status": "fresh", "words": "TRINETRA", "published_ms": AT,
                          "fresh_until_ms": AT + 1, "colour": True, "clock_ok": True},
            "readings": [reading("gap_bias", "NIFTY", label="Gap up"),
                         reading("regime", "BANKNIFTY", bias="bear", label="Range"),
                         reading("regime", "NIFTY"), reading("swing_eod", "NIFTY")]}  # fmt: skip
        yield fake


def test_the_market_reading_is_the_regime_alone_and_never_a_reason(world, trinetra):
    refused(ask(world.client, "regime"), 403, "not_shared")
    assert trinetra.calls == []
    give("regime", "market")
    answer = data_of(ask(world.client, "regime"))
    assert_shape(answer, "InternalRegime")
    assert [(r["instrument"], r["label"], r["bias"]) for r in answer["rows"]] == [
        ("NIFTY", "Trending up", "bull"), ("BANKNIFTY", "Range", "bear")]  # fmt: skip
    assert (answer["fresh"], answer["read_at"]) == ("fresh", AT)
    said = str(answer)
    assert not [w for w in ("OWNERS", "71.5", "0.82", "25000", "24800", "26000") if w in said]
    assert trinetra.calls == [("state", {})]


@pytest.mark.parametrize("label", ["NIFTY above 25000", "Buy 24800 CE", "Trending up 71.5",
                                   "x" * 40, "Sell INFY", "", None, 7, "Trending  up!"])  # fmt: skip
def test_a_label_that_is_not_the_known_words_alone_is_left_out(world, trinetra, label):
    """The family review's suspicion: TRINETRA's 40-character label went on as free text, so a
    level, a score or a symbol written into it would have reached a member."""
    trinetra.answers["state"]["readings"] = [reading("regime", "NIFTY", label=label)]
    give("regime", "market")
    (row,) = data_of(ask(world.client, "regime"))["rows"]
    assert (row["instrument"], row["label"], row["bias"]) == ("NIFTY", None, "bull")


@pytest.mark.parametrize("label", ["Trending up", "Range bound", "FII distribution",
                                   "Risk-off", "sideways"])  # fmt: skip
def test_a_label_made_of_the_known_words_is_passed_as_written(world, trinetra, label):
    trinetra.answers["state"]["readings"] = [reading("regime", "NIFTY", label=label)]
    give("regime", "market")
    (row,) = data_of(ask(world.client, "regime"))["rows"]
    assert row["label"] == label


def test_a_reading_that_lapsed_or_was_never_there_is_no_line(world, trinetra):
    give("regime", "market")
    state = trinetra.answers["state"]
    state["readings"] = [reading("regime", "NIFTY", lapsed=True), reading("regime", "FINNIFTY")]
    assert data_of(ask(world.client, "regime"))["rows"] == []
    state["readings"], state["freshness"] = [reading("regime", "NIFTY")], {"status": "never"}
    answer = data_of(ask(world.client, "regime"))
    assert (answer["fresh"], answer["rows"]) == ("never", [])
    trinetra.off = "The TRINETRA view is switched off."
    assert data_of(ask(world.client, "regime"))["state"] == "off"
