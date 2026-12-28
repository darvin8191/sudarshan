"""What Upstox's FII and DII answers mean (D24): units, days, sides, and a shape nobody knows."""

from __future__ import annotations

from datetime import date

import pytest
import upstox_answers as up

from sudarshan.market import mapping
from sudarshan.market.mapping import Cash, Open


def test_the_fii_page_sample_is_read_as_it_stands():
    got = mapping.rows(up.body(stock_futures=[up.FII_SAMPLE]), ["stock_futures"], False)
    assert got == {"stock_futures": {"2026-04-30": (Open("all", 4021980, 3223174),)}}
    assert mapping.sides(got["stock_futures"]["2026-04-30"]) == [
        {"name": "all", "long": 4021980, "short": 3223174, "share": 55.51}
    ]


def test_an_amount_is_crore_or_rupees_by_its_size_the_same_for_both_of_a_record():
    crore = mapping.rows(up.body(cash=[up.FII_SAMPLE]), ["cash"], False)
    assert crore == {"cash": {"2026-04-30": Cash(23109.75, 24642.52)}}
    rupees = {**up.DII_SAMPLE, "time_stamp": up.at("2026-12-22", "21:30")}
    assert mapping.rows(up.body(cash=[rupees]), ["cash"], False) == {
        "cash": {"2026-12-22": Cash(852.35, 723.46)}
    }
    # one amount just under the line and one over it: the record is in rupees, both of it
    edge = {**rupees, "buy_amount": 99_999_999.0, "sell_amount": 2e9}
    assert mapping.rows(up.body(cash=[edge]), ["cash"], False) == {
        "cash": {"2026-12-22": Cash(10.0, 200.0)}
    }


def test_the_day_is_the_day_in_india_whatever_the_hour_of_the_stamp():
    for clock in ("00:00", "05:29", "21:30", "23:59"):
        record = {**up.cash("2026-12-22", 10.0, 5.0), "time_stamp": up.at("2026-12-22", clock)}
        assert list(mapping.rows(up.body(cash=[record]), ["cash"], False)["cash"]) == ["2026-12-22"]


def test_calls_and_puts_come_apart_where_they_are_filled_and_together_where_they_are_not():
    apart = up.options("2026-12-22", 5, 3, 4, 6)
    assert mapping.rows(up.body(index_options=[apart]), ["index_options"], False) == {
        "index_options": {"2026-12-22": (Open("calls", 5, 3), Open("puts", 4, 6))}
    }
    together = up.futures("2026-12-22", 9, 9)
    assert mapping.rows(up.body(index_options=[together]), ["index_options"], False) == {
        "index_options": {"2026-12-22": (Open("all", 9, 9),)}
    }


@pytest.mark.parametrize("missing", ["buy_amount", "sell_amount", "time_stamp"])
def test_a_record_without_a_figure_is_left_out_never_read_as_zero(missing):
    whole, broken = up.cash("2026-12-21", 5.0, 4.0), up.cash("2026-12-22", 5.0, 4.0)
    del broken[missing]
    for odd in (broken, {**broken, missing: None}, {**broken, missing: "n/a"}):
        got = mapping.rows(up.body(cash=[odd, whole]), ["cash"], False)
        assert got == {"cash": {"2026-12-21": Cash(5.0, 4.0)}}


def test_a_day_of_zeros_or_before_the_first_day_says_nothing():
    records = [
        up.cash("2026-12-22", 0, 0),
        up.cash("2026-03-31", 5, 4),
        up.cash("2026-04-01", 5, 4),
    ]
    assert mapping.rows(up.body(cash=records), ["cash"], False) == {
        "cash": {"2026-04-01": Cash(5.0, 4.0)}
    }


def test_an_answer_of_another_shape_is_unreadable_and_its_names_can_be_logged():
    for answer in (None, [], {}, {"data": "none"}, {"data": [up.FII_SAMPLE]}):
        assert mapping.rows(answer, ["cash"], False) == {"cash": None}
    renamed = {"data": {up.CASH: [{"date": "2026-12-22", "net": 12345.678}]}}
    assert mapping.rows(renamed, ["cash"], False) == {"cash": None}
    said = mapping.shape_of(renamed, "cash")
    assert "date" in said and "net" in said and "12345" not in said
    assert mapping.rows({"data": {"cash": [up.FII_SAMPLE]}}, ["cash"], False) == {"cash": None}
    # nothing yet for the days asked is not a wrong shape, however that is written
    for data in ({}, None, []):
        assert mapping.rows({"data": data}, ["cash"], False) == {"cash": {}}
    assert mapping.rows({"data": {up.CASH: []}}, ["cash"], False) == {"cash": {}}


def test_a_kind_named_another_way_is_unreadable_alone_and_a_day_of_zeros_is_not():
    answer = up.fii_days()
    answer["data"][up.INDEX_FUT] = [{"time_stamp": up.at("2026-12-22"), "longContracts": 5}]
    answer["data"][up.STOCK_OPT] = [up.futures("2026-12-22", 0, 0)]
    got = mapping.rows(answer, ["cash", *mapping.FO_KINDS], False)
    assert got["index_futures"] is None and got["stock_options"] == {}
    assert len(got["cash"]) == 7 and "2026-12-22" in got["index_options"]
    assert "longContracts" in mapping.shape_of(answer, "index_futures")


def test_months_are_named_by_their_month():
    got = mapping.rows(up.months(300_000.0, 310_000.0, "2026-10", "2026-11"), ["cash"], True)
    assert got == {"cash": {"2026-10": Cash(3e5, 3.1e5), "2026-11": Cash(3e5, 3.1e5)}}
    # the first and the last day of a month both name it, whatever the hour
    for stamp in (up.at("2026-11-01"), up.at("2026-11-30", "23:59")):
        record = {**up.cash("2026-11-01", 3e5, 3.1e5), "time_stamp": stamp}
        assert list(mapping.rows(up.body(cash=[record]), ["cash"], True)["cash"]) == ["2026-11"]


def test_what_a_request_asks():
    assert mapping.params(["cash", "index_futures"], False, date(2026, 12, 1)) == {
        "data_type": "NSE_EQ|CASH,NSE_FO|INDEX_FUTURES", "interval": "1D", "from": "2026-12-01",
    }  # fmt: skip
    assert mapping.params(["cash"], True, date(2026, 11, 30))["interval"] == "1M"
