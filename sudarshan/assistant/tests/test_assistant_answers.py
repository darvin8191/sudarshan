"""How an answer is written for a chat (M17.3, A0): figures with their unit, days in words, at
most a screenful of rows with "and N more", and never a number for what is not known."""

from __future__ import annotations

import json
from datetime import date

import pytest

from sudarshan.assistant import answer, days, fmt
from sudarshan.assistant.answer import NotNow

NOW = 1_797_927_125_000  # 22 Dec 2026, 13:42:05 IST
TODAY = date(2026, 12, 22)


@pytest.mark.parametrize(
    ("said", "want"),
    [
        (fmt.rupees(18_240_000), "₹1,82,400.00"),
        (fmt.rupees(18_240_050, signed=True), "+₹1,82,400.50"),
        (fmt.rupees(-5), "−₹0.05"),
        (fmt.rupees(0, signed=True), "₹0.00"),
        (fmt.rupees(None), None),
        (fmt.rupees(True), None),
        (fmt.money(1_23_45_678.9), "₹1,23,45,678.90"),
        (fmt.money(float("nan")), None),
        (fmt.price(1_125_000), "₹112.50"),
        (fmt.price(835_125), "₹83.5125"),  # a currency price keeps its four places
        (fmt.price(240_500_000, sign=""), "24,050.00"),  # an index is points
        (fmt.quantity(1300), "1,300"),
        (fmt.quantity(-65), "−65"),
        (fmt.percent("54.7600"), "54.76%"),
        (fmt.percent("-0.004", signed=True), "0.00%"),
        (fmt.percent("2.5", signed=True), "+2.50%"),
        (fmt.percent("none"), None),
        (fmt.ratio("1.8512"), "1.85"),
        (fmt.ratio(1.2, signed=True, unit="R"), "+1.20R"),
        (fmt.count(1, "trade"), "1 trade"),
        (fmt.count(1300, "trade"), "1,300 trades"),
        (fmt.stamp(NOW), "22 Dec 2026, 13:42:05 IST"),
        (fmt.stamp(0), None),
        (fmt.when(NOW, TODAY), "13:42"),
        (fmt.when(NOW - 86_400_000, TODAY), "21 Dec 13:42"),
        (fmt.when(NOW - 365 * 86_400_000, TODAY), "22 Dec 2025 13:42"),
        (fmt.day(20261109), "Mon 9 Nov 2026"),
        (fmt.day(20261109, TODAY), "Mon 9 Nov"),
        (fmt.day(20261399), None),
        (fmt.held(45), "45 s"),
        (fmt.held(1_400), "23 min"),
        (fmt.held(7_800), "2 h 10 min"),
        (fmt.held(3 * 86_400), "3 days"),
        (fmt.held(-1), None),
    ],
)
def test_a_figure_is_written_with_its_unit_or_not_at_all(said, want):
    assert said == want


def test_what_is_not_known_is_left_out_and_never_a_nought():
    said = answer.reading(
        "The day.", now_ms=NOW, figures={"net": "₹0.00", "beta": None, "tags": [], "note": ""},
        rows=[{"trade": 1, "result": None}], notes=[None, "One note."],
    )  # fmt: skip
    assert json.loads(answer.text(said)) == {
        "read_at": "22 Dec 2026, 13:42:05 IST", "about": "The day.", "figures": {"net": "₹0.00"},
        "rows": [{"trade": 1}], "notes": ["One note."],
    }  # fmt: skip


def rows_of(n: int, width: int = 10) -> list[dict]:
    return [{"trade": i, "what": "x" * width} for i in range(n)]


@pytest.mark.parametrize(
    ("rows", "extra", "want_rows", "want_more"),
    [
        (rows_of(3), {}, 3, None),
        (rows_of(25), {}, 25, None),
        (rows_of(37), {}, 25, "and 12 more. Ask for a shorter period."),
        (rows_of(25), {"total": 1300}, 25, "and 1,275 more. Ask for a shorter period."),
        (rows_of(25), {"total": 500, "at_least": True}, 25,
         "and at least 475 more. Ask for a shorter period."),
        (rows_of(0), {}, 0, None),
    ],
)  # fmt: skip
def test_rows_stop_at_a_screenful_and_say_how_many_are_left(rows, extra, want_rows, want_more):
    said = answer.reading("The trades.", now_ms=NOW, rows=rows, hint="Ask for a shorter period.",
                          **extra)  # fmt: skip
    got = json.loads(answer.text(said))
    assert len(got["rows"]) == want_rows and got.get("more") == want_more
    assert not any(name.startswith("_") for name in got)


def test_wide_rows_are_left_out_until_the_answer_fits_and_the_figures_stay():
    said = answer.reading("The trades.", now_ms=NOW, figures={"net": "₹1.00"},
                          rows=rows_of(25, 2_000), hint="Ask for less.")  # fmt: skip
    text = answer.text(said)
    got = json.loads(text)
    assert len(text) <= answer.MAX_CHARS and got["figures"] == {"net": "₹1.00"}
    assert 1 <= len(got["rows"]) < 25
    assert got["more"] == f"and {25 - len(got['rows'])} more. Ask for less."


def test_a_service_that_is_off_is_an_answer_with_one_sentence():
    said = answer.not_now("The journal is switched off on the server.", now_ms=NOW)
    assert json.loads(answer.text(said)) == {
        "read_at": "22 Dec 2026, 13:42:05 IST", "available": False,
        "words": "The journal is switched off on the server.",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("asked", "want"),
    [
        ("today", TODAY), ("", TODAY), (None, TODAY), ("Yesterday", date(2026, 12, 21)),
        ("2026-11-09", date(2026, 11, 9)), ("20261109", date(2026, 11, 9)),
        ("9 Nov 2026", date(2026, 11, 9)), ("9 november", date(2026, 11, 9)),
        ("28 Dec", date(2025, 12, 28)),  # not come yet this year: the one just gone
    ],
)  # fmt: skip
def test_a_day_is_read_as_a_person_writes_it(asked, want):
    assert days.day(asked, TODAY) == want


@pytest.mark.parametrize("asked", ["2026-13-01", "31 Feb", "next week", "9/11/2026"])
def test_a_day_it_cannot_read_says_how_to_write_one(asked):
    with pytest.raises(NotNow) as caught:
        days.day(asked, TODAY)
    assert caught.value.words == days.HOW


@pytest.mark.parametrize(
    ("asked", "first", "last", "words"),
    [
        (("today", None, None), TODAY, TODAY, "Tue 22 Dec 2026"),
        (("week", None, None), date(2026, 12, 21), TODAY, "21 to 22 Dec 2026"),
        (("last_week", None, None), date(2026, 12, 14), date(2026, 12, 20), "14 to 20 Dec 2026"),
        (("month", None, None), date(2026, 12, 1), TODAY, "1 to 22 Dec 2026"),
        ((None, None, None), date(2026, 12, 1), TODAY, "1 to 22 Dec 2026"),
        (("last month", None, None), date(2026, 11, 1), date(2026, 11, 30), "1 to 30 Nov 2026"),
        (("year", None, None), date(2026, 4, 1), TODAY, "1 Apr to 22 Dec 2026"),
        (("all", None, None), None, TODAY, "everything up to 22 Dec 2026"),
        (("month", "28 Nov", "2026-12-04"), date(2026, 11, 28), date(2026, 12, 4),
         "28 Nov to 4 Dec 2026"),
        (("month", "2025-12-30", None), date(2025, 12, 30), TODAY, "30 Dec 2025 to 22 Dec 2026"),
    ],
)  # fmt: skip
def test_a_period_is_days_and_the_words_for_them(asked, first, last, words):
    assert days.span(*asked, TODAY) == (first, last, words)


def test_the_financial_year_starts_on_the_april_before():
    assert days.span("year", None, None, date(2027, 2, 15)).first == date(2026, 4, 1)


def test_a_period_it_cannot_read_and_one_that_ends_before_it_starts():
    with pytest.raises(NotNow, match="The period is one of: today, yesterday, week"):
        days.span("decade", None, None, TODAY)
    with pytest.raises(NotNow, match="The first day comes after the last one"):
        days.span(None, "2026-12-04", "2026-12-01", TODAY)
