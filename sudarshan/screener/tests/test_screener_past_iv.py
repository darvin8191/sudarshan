"""NIFTY's and BANKNIFTY's IV of the days before the record began (M9.25, D9): what a day's closing prices
give (vectors/past_iv.json, checked against Black-76 written apart from the code), which expiry it is
of, and Upstox's lists of expired contracts read or refused."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from math import erf, log, sqrt
from pathlib import Path

import past_fakes as pf
import pytest

from sudarshan.alerts.market.sessions import key_day
from sudarshan.screener import record
from sudarshan.screener.history import expired, iv_past
from sudarshan.screener.history.days import Unusable
from sudarshan.screener.types import Why

REPO = Path(__file__).resolve().parents[3]
VECTORS = json.loads((Path(__file__).parent / "vectors" / "past_iv.json").read_text("utf-8"))


def _p(rupees):
    return None if rupees is None else round(rupees * 100)


def _worth(call: bool, forward: float, strike: float, years: float, iv: float) -> float:
    """Black-76 at rate 0, from the textbook: what an option is worth at ``iv``."""

    def normal(x: float) -> float:
        return (1 + erf(x / sqrt(2))) / 2

    d1 = (log(forward / strike) + iv * iv * years / 2) / (iv * sqrt(years))
    worth = forward * normal(d1) - strike * normal(d1 - iv * sqrt(years))
    return worth if call else worth - forward + strike


# ---- the IV of a day -------------------------------------------------------------------------------
@pytest.mark.parametrize("case", VECTORS["days"], ids=lambda c: c["name"])
def test_a_days_iv_from_its_closes(case):
    need = iv_past.Need(case["session"], _p(case["spot"]), date.fromisoformat(case["expiry"]))
    closes = {_p(float(k)): (_p(c), _p(p)) for k, (c, p) in case["closes"].items()}
    found = iv_past.closes_iv(case["underlying"], need, closes)
    row = iv_past.row_of(case["underlying"], need, found)
    assert row["source"] == record.CLOSE and row["expiry"] == int(case["expiry"].replace("-", ""))
    if case["iv"] is None:
        assert isinstance(found, Why) and row["atm_iv"] is None
        assert json.loads(row["missed"]) == {"atm_iv": "no_price"}
        return
    assert found == pytest.approx(case["iv"], abs=5e-7)
    assert float(row["atm_iv"]) == found and row["missed"] is None
    strike, call, put, forward = case["back"]
    years = (need.expiry - key_day(need.session)).days / 365
    assert forward == pytest.approx(strike + call - put)
    assert _worth(True, forward, strike, years, found) == pytest.approx(call, abs=0.005)
    assert _worth(False, forward, strike, years, found) == pytest.approx(put, abs=0.005)


def test_the_solver_and_the_forward_are_openalgos_own(tmp_path):
    """The two answer what services/option_greeks_service.py and services/parity_forward.py do: asked in
    a process of their own, since importing them sets up OpenAlgo's log files."""
    asked = [
        (24000_00, 312_40, 276_15, 24012_35, 14 / 365), (24000_00, 312_40, 1400_00, 24012_35, 14 / 365),
        (24000_00, 990_00, 276_15, 24012_35, 14 / 365), (24000_00, 990_00, 276_15, 24012_35, 1.2),
        (53000_00, 905_55, 672_30, 53041_80, 32 / 365), (24000_00, 45_10, 37_85, 24003_10, 2 / 365),
    ]  # fmt: skip
    code = f"""
import json
from services.option_greeks_service import black76_implied_volatility as solve
from services.parity_forward import ATM_PAIR, checked_forward
out = []
for strike, call, put, spot, years in {asked!r}:
    pair = {{"strike": strike / 100, "ce": {{"ltp": call / 100}}, "pe": {{"ltp": put / 100}}}}
    found = checked_forward([pair], strike / 100, spot / 100, years)
    ivs = [solve(p / 100, found.price, strike / 100, 0.0, years, f) for p, f in ((call, "c"), (put, "p"))]
    out.append([found.price if found.source == ATM_PAIR else None, *ivs])
print("ANSWER" + json.dumps(out))
"""
    env = {**os.environ, "DATABASE_URL": "sqlite:///:memory:", "LOG_LEVEL": "ERROR",
           "LOG_DIR": str(tmp_path / "log")}  # fmt: skip
    ran = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True,
                         timeout=90)  # fmt: skip
    assert ran.returncode == 0, ran.stderr[-600:]
    answer = json.loads(ran.stdout.split("ANSWER")[1])
    for (strike, call, put, spot, years), (ahead, ce, pe) in zip(asked, answer, strict=True):
        found = iv_past.forward(strike, call, put, spot, years)
        assert found == ahead
        if found is not None:
            assert iv_past.implied(call, found, strike, years, "c") == ce
            assert iv_past.implied(put, found, strike, years, "p") == pe


def test_a_price_no_volatility_gives_is_no_iv():
    years = 14 / 365
    assert iv_past.implied(10_00, 24100.0, 24000_00, years, "c") is None, (
        "under its intrinsic value"
    )
    assert iv_past.implied(24100_00, 24100.0, 24000_00, years, "c") is None, "as dear as the index"
    assert iv_past.implied(9000_00, 24000.0, 24000_00, years, "c") is None, "over 300%"


# ---- the expiry it is of -----------------------------------------------------------------------------
@pytest.mark.parametrize("case", VECTORS["series"]["cases"], ids=lambda c: c["name"])
def test_which_expiry_a_past_day_is_ranked_on(case, tmp_path):
    calendar = pf.calendar_at(tmp_path)
    without = case.get("without")
    lists = [
        [date.fromisoformat(d) for d in VECTORS["series"][name] if d != without]
        for name in ("expired", "live")
    ]
    said = {date.fromisoformat(d): weekly for d, weekly in case.get("weekly", {}).items()}
    ends, unsure = iv_past.month_ends(*lists, said)
    assert [d.isoformat() for d in unsure] == case.get("unsure", [])
    sessions = pf.sessions(calendar, 20260901, 20261230)
    day = key_day(case["session"])
    away = iv_past.counter(sessions, calendar.is_trading_day, day)
    found = iv_past.series_of(day, ends, away)
    assert (found and found.isoformat()) == case["expiry"]


def test_with_whole_lists_it_is_the_records_own_choice(tmp_path):
    """Every session of a year, both lists whole: what record.monthly says on the day itself."""
    calendar = pf.calendar_at(tmp_path)
    tuesdays = [d for d in map(date.fromordinal, range(date(2025, 12, 1).toordinal(),
                date(2027, 2, 1).toordinal())) if d.weekday() == 1]  # fmt: skip
    sessions = pf.sessions(calendar, 20251215, 20261222)
    today = date(2026, 12, 23)
    ends, unsure = iv_past.month_ends(
        [d for d in tuesdays if d < today], [d for d in tuesdays if d >= today]
    )
    assert not unsure

    def by_the_calendar(day):
        def count(expiry):
            return sum(calendar.is_trading_day(date.fromordinal(n))
                       for n in range(day.toordinal() + 1, expiry.toordinal() + 1))  # fmt: skip

        return count

    for session in sessions:
        day = key_day(session)
        away = iv_past.counter(sessions, calendar.is_trading_day, day)
        wanted = record.monthly(tuesdays, day, by_the_calendar(day))
        assert iv_past.series_of(day, ends, away) == wanted, session


def test_the_strikes_are_asked_for_from_the_money_out():
    levels = [23900_00, 23950_00, 24000_00, 24050_00]
    assert iv_past.nearest(levels, 24012_35) == [24000_00, 24050_00, 23950_00]
    assert iv_past.nearest(levels, 24025_00) == [24000_00, 24050_00, 23950_00], "the lower of two"
    assert iv_past.nearest(levels, 24975_00) == [24050_00, 24000_00], "past the last strike"
    assert iv_past.nearest([], 24012_35) == []


# ---- Upstox's lists ------------------------------------------------------------------------------------
def _listed(**changes) -> dict:
    row = {"name": "NIFTY", "segment": "NSE_FO", "exchange": "NSE", "expiry": "2025-04-17", "weekly": True,
           "instrument_key": "NSE_FO|47983|17-04-2025", "instrument_type": "PE", "lot_size": 75,
           "strike_price": 20900}  # fmt: skip
    return {**row, **changes}


def _ok(rows) -> dict:
    return {"status": "success", "data": rows}


def test_the_expired_contracts_of_one_expiry():
    call = _listed(instrument_type="CE", instrument_key="NSE_FO|47982|17-04-2025")
    other = _listed(strike_price=20950.0, instrument_key="NSE_FO|47985|17-04-2025")
    found = expired.contracts(_ok([_listed(), call, other]), date(2025, 4, 17))
    assert found.legs == {
        20900_00: ("NSE_FO|47982|17-04-2025", "NSE_FO|47983|17-04-2025"),
        20950_00: (None, "NSE_FO|47985|17-04-2025"),
    }
    assert found.weekly is True and found.levels == [20900_00, 20950_00]
    bare = _listed()
    del bare["weekly"]
    assert expired.contracts(_ok([bare]), date(2025, 4, 17)).weekly is None, "it does not say"
    assert expired.contracts(_ok([_listed(weekly=False)]), date(2025, 4, 17)).weekly is False


@pytest.mark.parametrize("payload", [
    {"status": "error", "errors": []}, {"status": "success"}, _ok([]), _ok(["NSE_FO|1|17-04-2025"]),
    _ok([_listed(instrument_key="NSE_FO|47983")]), _ok([_listed(instrument_key=None)]),
    _ok([_listed(strike_price=None)]), _ok([_listed(strike_price=0)]), _ok([_listed(expiry="2025-04-24")]),
    _ok([_listed(instrument_type="FUT")]),
])  # fmt: skip
def test_a_list_that_cannot_be_read_whole_is_not_used(payload):
    with pytest.raises(Unusable):
        expired.contracts(payload, date(2025, 4, 17))


def test_the_expired_expiries():
    assert expired.expiries(_ok(["2025-04-17", "2024-10-03", "2025-04-17"])) == [
        date(2024, 10, 3), date(2025, 4, 17)]  # fmt: skip
    assert expired.expiries(_ok([])) == []
    for payload in (_ok([None]), _ok(["17-04-2025"]), {"status": "success", "data": {}}, []):
        with pytest.raises(Unusable):
            expired.expiries(payload)
