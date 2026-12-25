"""Results of the trades the fills do not finish (v0.26.0), end to end on the journal's rig: a
contract held to its expiry, from the price feed's own recording, the official close or the owner's
entry; what the day report, the analytics, the monthly statement and the charges make of it, once;
and a trade opened before the journal. Every value is synthetic."""

from __future__ import annotations

import csv
import gzip
import io
import json

import pytest
import sqlalchemy as sa
from journal_fakes import make_openalgo_db, trade_row
from test_journal_capture import DAY, OPT, STOCK, Rig, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_reports import call, kept

from sudarshan.journal import actual, settlement
from sudarshan.journal.book import plan_of
from sudarshan.journal.core import kinds, settle
from sudarshan.journal.core.pairing import unclosed
from sudarshan.journal.core.words import rupees
from sudarshan.journal.errors import ApiError
from sudarshan.journal.jobs import catchup, check, day
from sudarshan.journal.store import Scope

OWNER = Scope.owner()
EXPIRY = 20261222  # Tue 22 Dec 2026: NIFTY's weekly expiry, under the rule of 7 Dec 2026
OPENED = 20261218  # the Friday before
NIFTY = "NSE_INDEX|Nifty 50"
CALL = {"token": "NSE_FO|70001", "symbol": "NIFTY22DEC2625900CE", "exchange": "NFO",
        "expiry": "22-DEC-26", "lotsize": 65, "instrumenttype": "CE", "name": "NIFTY"}  # fmt: skip
PUT = {**CALL, "token": "NSE_FO|70002", "symbol": "NIFTY22DEC2625000PE", "instrumenttype": "PE"}
INDEX = {"token": NIFTY, "symbol": "NIFTY", "exchange": "NSE_INDEX", "name": "NIFTY 50"}


@pytest.fixture
def rig(tmp_path, files):  # noqa: F811
    make_openalgo_db(files / "openalgo.db", symtoken=[CALL, PUT, INDEX])
    made = Rig(tmp_path, files)
    ticks = tmp_path / "ticks"
    ticks.mkdir()
    object.__setattr__(made.svc.settings, "ticks_dir", ticks)
    made.ticks = ticks
    yield made
    made.stop()


def tape(rig, day_, values, key=NIFTY):
    """The feed's recording of ``day_``: ``values`` as (clock, price), each repeated every ten
    seconds until the next one, as the feed's ticks are, other instruments' lines between them."""
    path = rig.ticks / f"{day_ // 10000}-{day_ // 100 % 100:02d}-{day_ % 100:02d}.jsonl.gz"
    lines = []
    for n, (clock, price) in enumerate(values):
        start = ist_ms(day_, clock)
        until = ist_ms(day_, values[n + 1][0]) if n + 1 < len(values) else start + 1
        for ms in range(start, until, 10_000):
            lines.append({"key": "NSE_EQ|OTHER", "ltp": 1.0, "ltt": ms})
            lines.append({"key": key, "ltp": price, "ltt": ms, "ts_recv": ms + 40})
    with gzip.open(path, "wb") as out:
        out.write(b"\n".join(json.dumps(x, separators=(",", ":")).encode() for x in lines) + b"\n")


#: 25,980 for the first 20 minutes and 26,040 for the last 10: the half hour averages 26,000.
HALF_HOUR = [("14:50:00", 25_800.0), ("15:00:00", 25_980.0), ("15:20:00", 26_040.0),
             ("15:30:00", 26_500.0), ("15:40:00", 26_600.0)]  # fmt: skip


def held(rig, contract=CALL, side="BUY", price_u=600_000, product="D", trade="t1"):
    """One lot opened on the Friday before the expiry and still held on it."""
    rig.now = ist_ms(OPENED, "10:06:00")
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": rig.now, "note": None,
                                          "data": []}  # fmt: skip
    rows = [*getattr(rig, "rows", []),
            trade_row(trade, f"o-{trade}", key=contract["token"], symbol=contract["symbol"],
                      product=product, side=side, qty=65, price_u=price_u,
                      at=ist_ms(OPENED, "10:05:00"))]  # fmt: skip
    rig.rows = rows
    rig.answer_trades(rows)
    scenario(rig, rig.capture.read_live)


def position(contract, qty, unrealised):
    return {"instrument_key": contract["token"], "exchange": None, "symbol": None,
            "name": contract["symbol"], "product": "D", "qty_u": qty * 1_000_000,
            "overnight_qty_u": qty * 1_000_000, "day_buy_qty_u": 0, "day_sell_qty_u": 0,
            "avg_price_u": 600_000, "buy_price_u": 0, "sell_price_u": 0,
            "last_price_u": 1_000_000, "close_price_u": None, "multiplier": 1,
            "pnl_paise": unrealised, "realised_paise": 0, "unrealised_paise": unrealised,
            "value_paise": 0}  # fmt: skip


def close(rig, clock="15:50:00", positions=()):
    rig.now = ist_ms(EXPIRY, clock)
    rig.answer_trades([])
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": rig.now, "note": None,
                                          "data": list(positions)}  # fmt: skip
    return scenario(rig, lambda: day.close_day(rig.svc, EXPIRY, rig.now, False))


def checked(rig):
    rig.now = ist_ms(EXPIRY, "16:05:00")
    return scenario(rig, lambda: check.check_day(rig.svc, EXPIRY, rig.now, False))


def night(rig, day_=EXPIRY):
    rig.now = ist_ms(day_, "22:00:00")
    rig.answer_trades([])
    for op, answer in (("holdings", {"state": "ok", "data": []}),
                       ("historical_trades", {"state": "ok", "rows": [], "total_pages": 1}),
                       ("pnl_report", {"state": "ok", "rows": [], "charges": {}})):  # fmt: skip
        rig.portfolio.answers.setdefault(op, answer)
    return scenario(rig, lambda: catchup.catch_up(rig.svc, day_, rig.now, False))


def trips(rig, **equal):
    return rig.svc.store.read(OWNER, lambda tx: tx.rows("round_trip", **equal))


def closing(rig, day_=EXPIRY):
    return rig.svc.store.read(OWNER, lambda tx: tx.day_close_get("live", day_))


def report(rig):
    return kept(rig, "eod")[0]["text"].split("\n")


# ---- from the recording -------------------------------------------------------------------------
def test_an_option_held_to_expiry_has_its_result_at_that_days_close(rig):
    """65 calls of 25,900 bought at 60.00; the last half hour averages 26,000, so each is worth
    100.00: gross 2,600.00. The exercise pays 0.15% of 6,500.00, 9.75: the tax, and no brokerage
    (nobody places an order at an exercise; review rv-money 6)."""
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    line = close(rig, positions=[position(CALL, 65, 260_000)])
    (trip,) = trips(rig)
    assert (trip["status"], trip["close_day"], trip["expired_day"]) == ("expired", EXPIRY, EXPIRY)
    assert trip["closed_ms"] == ist_ms(EXPIRY, "15:30:00")  # an index contract's own stop
    assert (trip["settle_level_u"], trip["settle_u"]) == (260_000_000, 1_000_000)
    assert (trip["settle_source"], trip["settle_estimated"]) == ("half_hour", True)
    assert trip["gross_paise"] == 260_000
    assert trip["net_paise"] == 260_000 - trip["charges_est_paise"]
    detail = call(rig, "trip_get", id=trip["id"])
    parts = detail["charges"]["parts"]
    assert parts["total_paise"] == trip["charges_est_paise"] and parts["stt_paise"] == 975
    assert (detail["entry_avg_u"], detail["exit_avg_u"]) == (600_000, 1_000_000)
    assert detail["settlement"] == {
        "underlying": "NIFTY", "day": EXPIRY, "basis": "half_hour", "left_qty": 65,
        "server_u": 260_000_000, "server_estimated": True, "owner_u": None, "others": 0,
        "exercise_paise": 975, "delivery": False,
    }  # fmt: skip
    assert set(detail["settlement"]) == {f.name for f in kinds.record("Settlement")}
    assert "1 settlement value found, 1 trade finished" in line


def test_the_day_report_counts_the_contract_once_and_carries_nothing_that_is_over(rig):
    """At 15:50 Upstox still lists the contract: its move is in the unrealised figure and stays
    there, the trade is one of the day's, and nothing is carried overnight."""
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig, positions=[position(CALL, 65, 260_000)])
    row, (trip,) = closing(rig), trips(rig)
    assert (row["realised_paise"], row["unrealised_paise"]) == (0, 260_000)
    assert (row["trades_closed"], row["wins"], row["losses"]) == (1, 1, 0)
    assert row["positions_overnight"] == []
    assert row["charges_est_paise"] == 975  # nothing traded: the exercise's tax alone
    said = report(rig)
    assert "Trades 1 · won 1, lost 0" in said and "Carried overnight: none" in said
    assert (f"Held to expiry: 1 contract, net {rupees(trip['net_paise'], True)}, on an estimated "
            "settlement value; Upstox's unrealised above still holds it") in said  # fmt: skip
    assert not any(s.startswith("Not in the trade count") for s in said)
    # the check and the evening read find the same day: nothing is corrected, nothing goes twice
    checked(rig)
    night(rig)
    after = closing(rig)
    assert after["trades_closed"] == 1 and after["corrected_at"] is None


def test_with_positions_unread_the_result_is_in_realised_and_nowhere_else(rig):
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    rig.now = ist_ms(EXPIRY, "15:50:00")
    rig.portfolio.answers["positions"] = {"state": "unavailable", "read_at": None, "note": "x",
                                          "data": None}  # fmt: skip
    scenario(rig, lambda: day.close_day(rig.svc, EXPIRY, rig.now, False))
    row = closing(rig)
    assert (row["realised_paise"], row["unrealised_paise"]) == (260_000, None)
    assert not any("still holds" in s for s in report(rig))


def test_the_analytics_and_the_statement_count_it_once(rig):
    held(rig)
    held(rig, PUT, side="SELL", price_u=300_000, trade="t2")
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    checked(rig)
    net = sum(t["net_paise"] for t in trips(rig))
    found = call(rig, "analytics", **{"from": EXPIRY, "to": EXPIRY})
    assert (found["metrics"]["trips"], found["metrics"]["net_paise"]) == (2, net)
    assert [d["key"] for d in found["calendar"]["days"]] == [str(EXPIRY)]
    assert sum(b["trips"] for b in found["hold"]) == 2
    done = call(rig, "report_build", kind="monthly", period="202612")
    row = next(r for r in kept(rig, "monthly") if r["id"] == done["id"])
    assert row["rows"]["net_paise"] == net and row["rows"]["trades"] == 2
    assert row["rows"]["left_out"] == {"unmatched": 0, "expired": 0, "unclosed": 0}
    assert "Held to expiry: 2 contracts, net " in row["text"]
    assert "on an estimated settlement value for 1 of them" in row["text"]
    rows = list(csv.DictReader(io.StringIO(row["rows"]["csv"])))
    assert sorted(r["Ended by"] for r in rows) == ["expiry", "expiry, estimated value"]
    assert sorted(r["Exit average"] for r in rows) == ["0.00", "100.00"]
    assert call(rig, "family_day", purpose="family", day=EXPIRY)["trades"] == 2


def test_an_option_worthless_at_every_value_of_the_half_hour_is_not_an_estimate(rig):
    """65 puts of 25,000 sold at 30.00 with the half hour never under 25,980: worth nothing
    whatever the exact figure, so the premium is the result and nothing is exercised."""
    held(rig, PUT, side="SELL", price_u=300_000)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    (trip,) = trips(rig)
    assert (trip["side"], trip["settle_u"], trip["gross_paise"]) == ("short", 0, 195_000)
    assert trip["settle_estimated"] is False
    detail = call(rig, "trip_get", id=trip["id"])
    assert detail["settlement"]["exercise_paise"] is None
    assert detail["charges"]["orders"] == 1  # the sale's own order, and nothing else


def test_the_closing_value_after_the_half_hour_is_never_taken(rig):
    """From 7 Dec 2026 the index's close comes from the auction after 15:30: a recording that
    holds only that says nothing of the settlement, and the last value traded is not it."""
    held(rig)
    tape(rig, EXPIRY, [("15:29:50", 25_990.0), ("15:30:00", 26_500.0), ("15:44:00", 26_610.0)])
    line = close(rig)
    (trip,) = trips(rig)
    assert (trip["status"], trip["settle_u"], trip["net_paise"]) == ("expired", None, None)
    assert "1 still to be typed by the owner" in line
    said = report(rig)
    assert "No trades today" in said
    assert ("Not in the trade count: 1 contract that ended at expiry. Type the settlement value "
            "on a trade's sheet and it counts; Upstox's own report has it.") in said  # fmt: skip


# ---- the owner's entry ----------------------------------------------------------------------------
def test_the_owners_value_finishes_every_trade_of_that_underlying_and_day(rig):
    held(rig)
    held(rig, PUT, side="SELL", price_u=300_000, trade="t2")
    close(rig)  # no recording at all
    checked(rig)
    bought, sold = trips(rig)
    assert [t["net_paise"] for t in (bought, sold)] == [None, None]
    asked = call(rig, "trip_get", id=bought["id"])["settlement"]
    assert (asked["server_u"], asked["owner_u"], asked["others"]) == (None, None, 1)
    rig.now = ist_ms(20261223, "18:20:00")
    done = call(rig, "trip_update", id=bought["id"], version=1, settle_level_u=260_734_000)
    assert done["version"] == 2
    bought, sold = trips(rig)
    assert (bought["settle_u"], bought["gross_paise"]) == (1_734_000, 737_100)
    assert (sold["settle_u"], sold["gross_paise"]) == (0, 195_000)
    for trip in (bought, sold):
        assert (trip["settle_source"], trip["settle_estimated"]) == ("owner", False)
    # the expiry day's own report has them, says when and why, and nothing more is sent
    assert closing(rig)["trades_closed"] == 2
    said = report(rig)
    assert said[1].endswith("corrected at 18:20 on Wed 23 Dec")
    assert said[-1] == ("Corrected at 18:20 on Wed 23 Dec: a trade that ended that day has its "
                        "result now; the figures above count it.")  # fmt: skip
    assert kept(rig, "eod")[0]["correction_due"] is None
    # with a result they are among the day's closed trades, and no longer among those waiting
    listed = {s: [t["id"] for t in call(rig, "trips", status=s)] for s in ("closed", "expired")}
    assert sorted(listed["closed"]) == [bought["id"], sold["id"]] and listed["expired"] == []
    # cleared, the trades wait again
    call(rig, "trip_update", id=bought["id"], version=2, settle_level_u=None)
    assert [t["net_paise"] for t in trips(rig)] == [None, None]
    assert (
        len(call(rig, "trips", status="expired")) == 2 and call(rig, "trips", status="closed") == []
    )


def test_the_owners_value_comes_first_and_a_later_look_leaves_it(rig):
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    (trip,) = trips(rig)
    call(rig, "trip_update", id=trip["id"], version=1, settle_level_u=259_500_000)
    checked(rig)
    night(rig)
    (trip,) = trips(rig)
    assert (trip["settle_source"], trip["settle_u"]) == ("owner", 500_000)
    shown = call(rig, "trip_get", id=trip["id"])["settlement"]
    assert (shown["server_u"], shown["owner_u"]) == (260_000_000, 259_500_000)


@pytest.mark.parametrize("level", [0, -5, 2_590_000, 2_590_000_000, 1.5, "25900", True])
def test_a_slip_of_the_finger_is_refused_in_words(rig, level):
    held(rig)
    close(rig)
    (trip,) = trips(rig)
    with pytest.raises(ApiError) as caught:
        call(rig, "trip_update", id=trip["id"], version=1, settle_level_u=level)
    assert caught.value.field == "settle_level_u" and trips(rig)[0]["version"] == 1


def test_a_trade_that_did_not_end_at_expiry_takes_no_settlement_value(rig):
    held(rig)
    (trip,) = trips(rig)
    with pytest.raises(ApiError) as caught:
        call(rig, "trip_update", id=trip["id"], version=1, settle_level_u=260_000_000)
    assert "did not end at its contract's expiry" in str(caught.value)


# ---- what comes later ------------------------------------------------------------------------------
def test_a_fill_found_after_the_close_closes_the_trade_by_the_fill(rig):
    """Sold at 15:20 for 90.00, told late: at 15:50 the trade read as held to expiry; the close
    check's read brings the sale and the trade is closed by it, once, with no trace of the other."""
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    assert trips(rig)[0]["status"] == "expired"
    rig.answer_trades([trade_row("t9", "o9", key=CALL["token"], symbol=CALL["symbol"], product="D",
                                 side="SELL", qty=65, price_u=900_000,
                                 at=ist_ms(EXPIRY, "15:20:00"))])  # fmt: skip
    checked(rig)
    (trip,) = trips(rig)
    assert (trip["status"], trip["gross_paise"]) == ("closed", 195_000)
    assert [trip[k] for k in ("expired_day", "settle_u", "settle_level_u", "settle_source")] == [
        None] * 4  # fmt: skip
    assert closing(rig)["trades_closed"] == 1
    assert call(rig, "trip_get", id=trip["id"])["settlement"] is None


def test_a_replay_gives_the_same_result_again(rig):
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    before = trips(rig)
    from sudarshan.journal.book import replay

    scenario(rig, lambda: replay(rig.svc, "live", [OPENED]))
    after = trips(rig)
    for old, new in zip(before, after, strict=True):
        assert {k: v for k, v in new.items() if k != "updated_at"} == {
            k: v for k, v in old.items() if k != "updated_at"}  # fmt: skip


def test_the_evening_catch_up_finishes_an_expiry_the_journal_was_down_for(rig):
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    line = night(rig, 20261223)
    (trip,) = trips(rig)
    assert (trip["status"], trip["close_day"], trip["gross_paise"]) == ("expired", EXPIRY, 260_000)
    assert "1 settlement value found" in line


def test_an_expiry_of_before_7_december_takes_the_official_close(rig):
    """Wed 25 Nov 2026: the feed's next tick names that day's close (``cp``), 25,120.50, so the
    call of 25,000 bought at 100.00 is worth 120.50. It is the settlement value: no estimate."""
    rig.now = ist_ms(DAY, "10:06:00")
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": 1, "note": None, "data": []}
    rig.answer_trades([trade_row("t1", "o1", key=OPT["token"], product="D", side="BUY", qty=65,
                                 price_u=1_000_000, at=ist_ms(DAY, "10:05:00"))])  # fmt: skip
    scenario(rig, rig.capture.read_live)
    rig.feed.down = False
    rig.feed.ticks[NIFTY] = {"key": NIFTY, "ltp": 25_300.0, "cp": 25_120.5,
                             "ltt": ist_ms(20261126, "15:29:59")}  # fmt: skip
    night(rig, 20261126)
    (trip,) = trips(rig)
    assert (trip["close_day"], trip["settle_source"]) == (20261125, "close")
    assert (trip["settle_u"], trip["settle_estimated"]) == (1_205_000, False)
    assert trip["gross_paise"] == 65 * 2_050


def test_the_portfolios_own_record_answers_for_an_older_nifty_expiry(rig):
    rig.now = ist_ms(DAY, "10:06:00")
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": 1, "note": None, "data": []}
    rig.answer_trades([trade_row("t1", "o1", key=OPT["token"], product="D", side="BUY", qty=65,
                                 price_u=1_000_000, at=ist_ms(DAY, "10:05:00"))])  # fmt: skip
    scenario(rig, rig.capture.read_live)
    rig.portfolio.answers["benchmark_closes"] = lambda args: {
        "state": "ok", "read_at": 1, "note": None, "index": args["index"],
        "closes": [{"day": 20261125, "close_u": 249_000_000}]}  # fmt: skip
    night(rig, 20261221)
    (trip,) = trips(rig)
    assert (trip["settle_source"], trip["settle_u"]) == ("close", 0)
    assert trip["gross_paise"] == -650_000


# ---- the charges Upstox took ---------------------------------------------------------------------
def test_the_exercise_takes_its_part_of_the_expiry_days_actual_charges(rig):
    """Upstox's charges of the two days: 40.00 for the purchase, 21.50 on the expiry day, of
    which 9.75 STT. The expiry day has no order of its own, so all of it is the exercise's, and
    the trade's charges are what Upstox took, to the paisa."""
    held(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    (trip,) = trips(rig)

    def answered(tx):
        assert (EXPIRY, "NFO") in tx.fill_days("live")  # asked for, though nothing was traded
        orders = set()
        for day_, total, parts in ((OPENED, 4_000, {"brokerage_paise": 3_000, "gst_paise": 1_000}),
                                   (EXPIRY, 2_150, {"brokerage_paise": 1_175,
                                                    "stt_paise": 975})):  # fmt: skip
            tx.upstox_charges_put({"segment": "FO", "financial_year": 2026, "period_from": day_,
                                   "period_to": day_, "total_paise": total, "read_at": 1,
                                   **parts}, 1)  # fmt: skip
            orders |= actual.spread_day(tx, day_, "FO", plan_of(tx), 1)
        return actual.apply_trips(tx, actual.trips_of_orders(tx, orders), 1)

    assert rig.svc.store.write(OWNER, answered) == 1
    (after,) = trips(rig)
    assert after["id"] == trip["id"] and after["charges_actual_paise"] == 6_150
    assert after["net_paise"] == 260_000 - 6_150


# ---- a trade opened before the journal ----------------------------------------------------------
def before_journal(rig, held_qty=10, sold=10):
    from test_journal_unseen import answer, holding

    rig.now = ist_ms(DAY, "10:06:00")
    answer(rig, "holdings", [holding(STOCK["token"], held_qty)])
    rig.answer_trades([trade_row("t1", "o1", key=STOCK["token"], symbol="ACME", product="D",
                                 side="SELL", qty=sold, price_u=2_500_000,
                                 at=ist_ms(DAY, "10:05:00"))])  # fmt: skip
    scenario(rig, rig.capture.read_live)
    return trips(rig)[0]


def test_the_owners_opening_price_makes_a_trade_opened_before_the_journal_count(rig):
    trip = before_journal(rig)
    assert (trip["status"], trip["held_qty"], trip["net_paise"]) == ("unmatched", 10, None)
    done = call(rig, "trip_update", id=trip["id"], version=1, own_open_u=2_005_000,
                own_open_day=20260410)  # fmt: skip
    (after,) = trips(rig)
    assert done["version"] == 2 and after["status"] == "unmatched"
    assert after["gross_paise"] == 10 * 49_50  # (250.00 - 200.50) x 10
    assert after["net_paise"] == after["gross_paise"] - after["charges_est_paise"]
    detail = call(rig, "trip_get", id=trip["id"])
    assert (detail["entry_avg_u"], detail["own_open_day"]) == (2_005_000, 20260410)
    found = call(rig, "analytics", **{"from": DAY, "to": DAY})
    assert found["metrics"]["trips"] == 1
    assert [(b["bucket"], b["trips"]) for b in found["hold"] if b["trips"]] == [("over_5d", 1)]
    assert found["heat"] == []  # the hour it was opened at is not known
    aside = rig.svc.store.read(OWNER, lambda tx: tx.left_out("live", DAY, DAY))
    assert aside["unmatched"] == 0
    # a replay keeps the entry and the result; clearing it takes the result away
    from sudarshan.journal.book import replay

    scenario(rig, lambda: replay(rig.svc, "live", [DAY]))
    assert trips(rig)[0]["net_paise"] == after["net_paise"]
    call(rig, "trip_update", id=trip["id"], version=2, own_open_u=None, own_open_day=None)
    assert trips(rig)[0]["net_paise"] is None


@pytest.mark.parametrize(
    ("entry", "field"),
    [({"own_open_u": 2_005_000}, "own_open_day"), ({"own_open_day": 20260410}, "own_open_u"),
     ({"own_open_u": 0, "own_open_day": 20260410}, "own_open_u"),
     ({"own_open_u": 2_005_000, "own_open_day": 20261110}, "own_open_day"),
     ({"own_open_u": 2_005_000, "own_open_day": 20260431}, "own_open_day")],
)  # fmt: skip
def test_an_opening_entry_needs_a_price_and_a_day_that_can_be(rig, entry, field):
    trip = before_journal(rig)
    with pytest.raises(ApiError) as caught:
        call(rig, "trip_update", id=trip["id"], version=1, **entry)
    assert caught.value.field == field and trips(rig)[0]["version"] == 1


def test_a_trade_the_journal_saw_open_takes_no_opening_price(rig):
    held(rig)
    (trip,) = trips(rig)
    with pytest.raises(ApiError) as caught:
        call(rig, "trip_update", id=trip["id"], version=1, own_open_u=1, own_open_day=OPENED)
    assert "saw this trade open" in str(caught.value)


def test_a_contract_opened_before_the_journal_and_held_to_expiry_needs_both(rig):
    """65 calls sold before the journal; 0 bought back; the day's one fill is an add of 65 more.
    The expiry ends all 130, and the result waits for what the first 65 were sold at."""
    from test_journal_unseen import overnight

    rig.now = ist_ms(OPENED, "10:06:00")
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": 1, "note": None,
                                          "data": [overnight(CALL["token"], -65)]}  # fmt: skip
    rig.answer_trades([trade_row("t1", "o1", key=CALL["token"], symbol=CALL["symbol"],
                                 product="D", side="SELL", qty=65, price_u=1_200_000,
                                 at=ist_ms(OPENED, "10:05:00"))])  # fmt: skip
    scenario(rig, rig.capture.read_live)
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    (trip,) = trips(rig)
    assert (trip["status"], trip["held_qty"], trip["expired_day"]) == ("unmatched", 65, EXPIRY)
    assert (trip["settle_u"], trip["net_paise"]) == (1_000_000, None)
    assert not unclosed(trip)
    call(rig, "trip_update", id=trip["id"], version=1, own_open_u=800_000, own_open_day=20261201)
    # sold 65 at 80.00 and 65 at 120.00, all worth 100.00: nothing gained, nothing lost
    assert trips(rig)[0]["gross_paise"] == 0


def test_a_position_part_sold_and_bought_back_is_paired_again_once_after_the_upgrade(rig):
    """Review rv-money 5: 130 calls held before the journal, 65 sold and 65 bought back. Step 9
    could only say such a running trade held at least 65; step 12 leaves its instrument to be
    paired again, and the expiry then ends all 130 of them, not 65."""
    from test_journal_unseen import overnight

    from sudarshan.journal import migrations

    rig.now = ist_ms(OPENED, "10:06:00")
    rig.portfolio.answers["positions"] = {"state": "ok", "read_at": 1, "note": None,
                                          "data": [overnight(CALL["token"], 130)]}  # fmt: skip
    rig.answer_trades([
        trade_row("t1", "o1", key=CALL["token"], symbol=CALL["symbol"], product="D", side="SELL",
                  qty=65, price_u=700_000, at=ist_ms(OPENED, "10:01:00")),
        trade_row("t2", "o2", key=CALL["token"], symbol=CALL["symbol"], product="D", side="BUY",
                  qty=65, price_u=600_000, at=ist_ms(OPENED, "10:05:00")),
    ])  # fmt: skip
    scenario(rig, rig.capture.read_live)
    (trip,) = trips(rig)
    assert (trip["status"], trip["held_qty"], trip["qty_max"]) == ("unmatched", 130, 130)

    def as_step_9_left_it(tx):
        tx.conn.execute(sa.text("UPDATE round_trip SET held_qty = 0"))
        tx.conn.exec_driver_sql(migrations.V9_HELD)
        migrations._v12(tx.conn)

    rig.svc.store.write(OWNER, as_step_9_left_it)
    assert trips(rig)[0]["held_qty"] == 65
    due = rig.svc.store.read(OWNER, lambda tx: tx.replays_due("live"))
    assert due == {("NFO", CALL["symbol"], "carry"): trip["opened_ms"]}
    tape(rig, EXPIRY, HALF_HOUR)
    close(rig)
    (trip,) = trips(rig)
    assert (trip["held_qty"], trip["expired_day"]) == (130, EXPIRY)
    assert settle.left_qty(trip) == 130
    assert rig.svc.store.read(OWNER, lambda tx: tx.replays_due("live")) == {}
    call(rig, "trip_update", id=trip["id"], version=trip["version"], own_open_u=800_000,
         own_open_day=20261201)  # fmt: skip
    # 130 at 80.00 and 65 at 60.00 bought; 65 sold at 70.00 and 130 worth 100.00
    assert trips(rig)[0]["gross_paise"] == (65 * 70 + 130 * 100 - 130 * 80 - 65 * 60) * 100


# ---- the claim ---------------------------------------------------------------------------------------
def test_the_underlying_of_a_contract_expiring_today_is_claimed(rig):
    held(rig)
    rows = trips(rig)
    keys = scenario(rig, lambda: settlement.expiring_keys(rig.svc, rows, EXPIRY))
    assert keys == [NIFTY]
    assert scenario(rig, lambda: settlement.expiring_keys(rig.svc, rows, OPENED)) == []


def test_the_recording_is_read_once_and_only_where_it_must_be(rig, monkeypatch):
    held(rig)
    seen = []
    real = settlement.values_of
    monkeypatch.setattr(settlement, "values_of", lambda *a: seen.append(a[0].name) or real(*a))
    close(rig)
    checked(rig)
    assert seen == ["2026-12-22.jsonl.gz"] * 2  # today's may still grow
    night(rig, 20261223)
    night(rig, 20261224)
    assert len(seen) == 3  # a past day's says no more tomorrow than today


def test_a_cut_recording_is_read_up_to_its_end(rig, tmp_path):
    tape(rig, EXPIRY, HALF_HOUR)
    whole = (rig.ticks / "2026-12-22.jsonl.gz").read_bytes()
    cut = tmp_path / "cut.jsonl.gz"
    cut.write_bytes(whole[: len(whole) - 20])
    end = ist_ms(EXPIRY, "15:30:00")
    found = settlement.values_of(cut, [NIFTY], end - settle.WINDOW_MS, end)
    assert found is not None and found[NIFTY]
    assert settlement.values_of(tmp_path / "none.jsonl.gz", [NIFTY], 0, 1) is None


# ---- a trade that expired before v0.26.0 --------------------------------------------------------
def as_the_old_release_left_it(rig):
    """An expired trade of before v0.26.0 once step 9 has run: the day it expired on, no closing
    instant (that release wrote none) and no result."""
    def run(tx):
        tx.conn.execute(sa.text(
            "UPDATE round_trip SET closed_ms = NULL, gross_paise = NULL, net_paise = NULL, "
            "hold_s = NULL, settle_u = NULL, settle_level_u = NULL, settle_source = NULL, "
            "settle_estimated = 0"))  # fmt: skip
        tx.conn.execute(sa.text("DELETE FROM settlement"))

    rig.svc.store.write(OWNER, run)


def test_an_option_that_expired_before_the_upgrade_takes_its_result_from_the_owners_value(rig):
    """Review rv-money 1: the old release left no closing instant, and a trade without one never
    had a result, whatever value was typed. 65 calls of 25,900 at 60.00, settled at 26,000."""
    held(rig)
    close(rig)  # no recording: the value is not known, the trade waits
    as_the_old_release_left_it(rig)
    (trip,) = trips(rig)
    assert (trip["status"], trip["expired_day"], trip["closed_ms"]) == ("expired", EXPIRY, None)
    call(rig, "trip_update", id=trip["id"], version=trip["version"], settle_level_u=260_000_000)
    (trip,) = trips(rig)
    assert trip["closed_ms"] == ist_ms(EXPIRY, "15:30:00")
    assert (trip["settle_u"], trip["settle_source"]) == (1_000_000, "owner")
    assert trip["gross_paise"] == 260_000
    assert trip["net_paise"] is not None and trip["hold_s"] is not None


def test_an_option_that_expired_before_the_upgrade_is_finished_by_the_nights_look(rig):
    """The same trade with nothing typed: the night's job finds the half hour in the recording."""
    held(rig)
    close(rig)
    as_the_old_release_left_it(rig)
    tape(rig, EXPIRY, HALF_HOUR)
    night(rig)
    (trip,) = trips(rig)
    assert trip["closed_ms"] == ist_ms(EXPIRY, "15:30:00")
    assert (trip["settle_source"], trip["gross_paise"]) == ("half_hour", 260_000)
