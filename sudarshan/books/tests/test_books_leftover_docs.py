"""LEGS.md's table of cases is the tested one: every row by name, in the same order, and what it
says is cancelled is what the tests hold (M5.20, N10.4)."""

from __future__ import annotations

from pathlib import Path

from leftover_table import CASES

DOC = Path(__file__).resolve().parents[1] / "LEGS.md"


def rows() -> list[list[str]]:
    text = DOC.read_text(encoding="utf-8")
    table = text.split("### The table of cases")[1].split("### Defaults")[0]
    lines = [line for line in table.splitlines() if line.startswith("| ")][1:]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]


def test_the_document_and_the_tests_hold_one_table():
    assert [row[0] for row in rows()] == [case.name for case in CASES]


def test_each_row_says_whether_something_is_cancelled_and_left():
    for row, case in zip(rows(), CASES, strict=True):
        _name, cancelled, left = row
        assert (cancelled == "nothing") == (not case.cancel), case.name
        assert (left == "") == (not case.left), case.name


def test_the_three_settings_are_named_as_the_code_reads_them():
    from sudarshan.books import order_flags

    text = DOC.read_text(encoding="utf-8")
    assert all(f"`{name}`" in text for name in order_flags.FEATURES)
