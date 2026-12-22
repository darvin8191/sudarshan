"""What a contract is worth at its expiry (core/settle.py): vectors ``settle.json``, worked by
hand, and the properties the rule rests on."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from sudarshan.journal.core import charges, money, settle
from sudarshan.journal.core.pairing import symbol_expiry

VECTORS = json.loads(
    (Path(__file__).parent / "vectors" / "settle.json").read_text(encoding="utf-8")
)


def ids(name):
    return [v["id"] for v in VECTORS[name]]


def trip_of(vector, product="NRML"):
    entry, exit_ = vector.get("entry") or [0, 0], vector.get("exit") or [0, 0]
    return {
        "mode": "live", "exchange": "NFO", "symbol": vector.get("symbol", "NIFTY22DEC2625900CE"),
        "product": product, "product_class": "carry", "side": vector["side"],
        "held_qty": vector.get("held_qty", 0),
        "entry_qty": entry[0], "entry_value_u": entry[0] * entry[1],
        "exit_qty": exit_[0], "exit_value_u": exit_[0] * exit_[1],
    }  # fmt: skip


@pytest.mark.parametrize("row", VECTORS["rules"], ids=[str(r["day"]) for r in VECTORS["rules"]])
def test_each_expiry_day_keeps_the_rule_of_its_own_day(row):
    assert settle.rule_on(row["day"]).basis == row["basis"]


def test_the_rules_are_one_table_in_date_order():
    days = [rule.since for rule in settle.RULES]
    assert days == sorted(set(days))
    assert all(rule.source for rule in settle.RULES)


@pytest.mark.parametrize("row", VECTORS["contracts"], ids=lambda r: r["symbol"])
def test_a_contract_is_read_from_its_symbol(row):
    found = settle.contract_of(row["symbol"])
    if row["underlying"] is None:
        assert found is None
        return
    assert (found.underlying, found.kind, found.strike_u) == (
        row["underlying"], row["kind"], row["strike_u"]
    )  # fmt: skip


@pytest.mark.parametrize("vector", VECTORS["outcomes"], ids=ids("outcomes"))
def test_the_result_of_a_contract_held_to_expiry(vector):
    contract, trip = settle.contract_of(vector["symbol"]), trip_of(vector)
    level = vector["level_u"]
    worth = None if level is None else settle.worth_u(contract, level)
    assert worth == vector["worth_u"]
    found = settle.outcome(trip, worth=worth)
    if vector["gross_paise"] is None:
        assert found is None  # not known is not 0
        assert settle.left_qty(trip) == vector["left_qty"]
        return
    assert found["gross_paise"] == vector["gross_paise"]
    assert found["left_qty"] == vector["left_qty"]
    exercised = settle.exercise(trip, contract, found["left_qty"], worth, vector["day"])
    if vector["exercise_stt_paise"] is None:
        assert exercised is None
        return
    parts, modelled = charges.estimate_order([exercised])
    assert modelled and parts["stt"] == vector["exercise_stt_paise"]


def test_a_holiday_moved_expiry_is_told_by_the_day_it_ended_not_by_its_symbol():
    vector = next(v for v in VECTORS["outcomes"] if v["id"] == "X14")
    assert symbol_expiry(vector["symbol"]) == 20270126 != vector["day"]
    exercised = settle.exercise(trip_of(vector), settle.contract_of(vector["symbol"]), 65,
                                vector["worth_u"], vector["day"])  # fmt: skip
    assert exercised["day"] == 20270125


@pytest.mark.parametrize("vector", VECTORS["openings"], ids=ids("openings"))
def test_a_trade_opened_before_the_journal_is_finished_by_the_owners_opening_price(vector):
    found = settle.outcome(
        trip_of(vector), opened_u=vector["opened_u"], worth=vector.get("worth_u")
    )
    if vector["gross_paise"] is None:
        assert found is None
        return
    exit_avg_u = found.pop("exit_avg_u")
    assert found == {k: vector[k] for k in ("gross_paise", "left_qty", "entry_avg_u")}
    units = vector["held_qty"] + (vector.get("entry") or [0])[0]
    sign = 1 if vector["side"] == "long" else -1  # the averages say the same result
    assert sign * (exit_avg_u - found["entry_avg_u"]) * units // 100 == vector["gross_paise"]


@pytest.mark.parametrize("vector", VECTORS["averages"], ids=ids("averages"))
def test_the_half_hours_average_is_weighted_by_time(vector):
    """Each step is recorded every five seconds, as the feed's ticks are."""
    steps, end = vector["steps"], vector["end_ms"]
    last = vector.get("until_ms", max([end, *(s[0] + 1 for s in steps)]))
    points = []
    for n, (start, price) in enumerate(steps):
        until = steps[n + 1][0] if n + 1 < len(steps) else last
        points += [(ms, price) for ms in range(start, until, 5_000)]
    random.Random(7).shuffle(points)  # the order they are read in does not matter
    found = settle.half_hour(points, end)
    if vector["level_u"] is None:
        assert found is None
        return
    assert found._asdict() == {k: vector[k] for k in ("level_u", "low_u", "high_u", "cover_pct")}


def test_a_silence_is_a_hole_and_not_a_flat_line():
    """One value at the start and one near the end: 28 minutes of nothing between them."""
    assert settle.half_hour([(0, 10_000), (1_700_000, 20_000)], 1_800_000) is None


def test_the_average_never_leaves_the_range_of_its_values():
    rng = random.Random(26)
    for _ in range(200):
        price, points = 259_000_000, []
        for ms in range(-60_000, 1_800_000, rng.choice((1_000, 5_000, 60_000))):
            price += rng.randint(-150_000, 150_000)
            points.append((ms, price))
        found = settle.half_hour(points, 1_800_000)
        assert found.low_u <= found.level_u <= found.high_u


@pytest.mark.parametrize("vector", VECTORS["worthless"], ids=ids("worthless"))
def test_an_option_far_out_of_the_money_needs_no_exact_figure(vector):
    contract = settle.contract_of(vector["symbol"])
    assert settle.surely_worthless(contract, vector["low_u"], vector["high_u"]) is vector["sure"]


def test_an_option_called_worthless_is_worthless_at_every_value_of_the_half_hour():
    rng = random.Random(3)
    for _ in range(500):
        low = rng.randint(200_000_000, 300_000_000)
        high = low + rng.randint(0, 5_000_000)
        strike = rng.randint(200_000_000, 300_000_000)
        contract = settle.Contract("NIFTY", rng.choice(("CE", "PE")), strike)
        if settle.surely_worthless(contract, low, high):
            assert settle.worth_u(contract, low) == settle.worth_u(contract, high) == 0


def test_what_the_buyer_gains_the_writer_loses():
    rng = random.Random(11)
    for _ in range(300):
        contract = settle.Contract("NIFTY", rng.choice(("CE", "PE", "FUT")), None)
        if contract.kind != "FUT":
            contract = contract._replace(strike_u=rng.randint(1, 300_000_000))
        worth = settle.worth_u(contract, rng.randint(1, 300_000_000))
        base = {"entry": [rng.randint(1, 5_000), rng.randint(1, 9_000_000)]}
        long, short = (settle.outcome(trip_of({**base, "side": side}), worth=worth)
                       for side in ("long", "short"))  # fmt: skip
        assert long["gross_paise"] == -short["gross_paise"]


def test_more_closed_than_held_is_not_a_result():
    trip = trip_of({"side": "long", "entry": [65, 1_000_000], "exit": [130, 1_000_000]})
    assert settle.outcome(trip, worth=0) is None
    assert money.u_to_paise(0) == 0
