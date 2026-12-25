"""LEGS.md's tables of cases are the tested ones: every row by name, in the same order, and what
it says is cancelled (M5.20, N10.4), sent (M11.7) or told (M6.9) is what the tests hold."""

from __future__ import annotations

import json
from pathlib import Path

from leftover_table import CASES
from test_books_convert import ANSWERS
from test_books_legs import STOPS

DOC = Path(__file__).resolve().parents[1] / "LEGS.md"


def rows(heading: str = "### The table of cases") -> list[list[str]]:
    text = DOC.read_text(encoding="utf-8")
    table = text.split(heading)[1].split("\n### ")[0]
    lines = [line for line in table.splitlines() if line.startswith("| ")][1:]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]


def test_the_document_and_the_tests_hold_one_table():
    assert [row[0] for row in rows()] == [case.name for case in CASES]


def test_each_row_says_whether_something_is_cancelled_and_left():
    for row, case in zip(rows(), CASES, strict=True):
        _name, cancelled, left = row
        assert (cancelled == "nothing") == (not case.cancel), case.name
        assert (left == "") == (not case.left), case.name


def test_where_a_set_of_legs_stops_is_the_tested_table():
    said = [(name, int(sent)) for name, sent, _words in rows("### Where a set stops")]
    assert said == [(name, sent) for name, _fates, sent, _states, _why, _at in STOPS]


def test_what_each_answer_of_a_conversion_becomes_is_the_tested_table():
    said = [
        (name, told, exits != "go") for name, told, exits in rows("### What each answer becomes")
    ]
    assert said == [(name, told, held) for name, _fate, _lag, told, _code, held in ANSWERS]


def test_what_is_to_be_confirmed_is_what_the_code_assumes():
    """The list the owner's side compares with Upstox's page names each thing the one function takes
    for granted, and no Live use is suggested before it."""
    from broker.upstox.api import convert_api

    text = DOC.read_text(encoding="utf-8")
    listed = text.split("### To confirm from Upstox's documentation before `on`")[1].split(
        "\n### "
    )[0]
    call = convert_api._upstox_conversion("T", "I", "D", "BUY", 65)
    assert f"`{call.method} {call.url}`" in listed
    assert all(f"`{name}`" in listed for name in call.body)
    done = '{"status": "success", "data": {"status": "complete"}}'
    assert done in listed and call.is_done(json.loads(done))
    assert "until then use `off` or `sandbox`" in " ".join(listed.split())
    # v0.27.0 review 2: the address is the documentation's own, and is no longer in doubt
    confirmed = listed.split("Still taken for granted")[0]
    assert f"`{call.method} {call.url}`" in confirmed and "(singular)" in confirmed
    assert all(f"`{name}`" in confirmed for name in call.body)


def test_the_waits_the_document_names_are_the_code_s():
    from sudarshan.books import legs

    text = DOC.read_text(encoding="utf-8")
    for name, words in (
        ("FILL_S", "10 seconds"),
        ("SETTLE_S", "3 seconds"),
        ("SENDS_FOR_S", "45 s"),
    ):
        assert f"`legs.{name}`" in text and words in text
        assert int(words.split()[0]) == getattr(legs, name)
    assert legs.SAME_LEGS_S == 120 and "within two minutes" in text


def test_the_three_settings_are_named_as_the_code_reads_them():
    from sudarshan.books import order_flags

    text = DOC.read_text(encoding="utf-8")
    assert all(f"`{name}`" in text for name in order_flags.FEATURES)
