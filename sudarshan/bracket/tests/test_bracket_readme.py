"""README.md's table of cases and the tests stay in step: every row has a test named after its id
(``test_p4_...``), and every test that names an id names a row."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
README = (HERE.parent / "README.md").read_text(encoding="utf-8")
ROW = re.compile(r"^\| ([SPLWTMR][0-9]{1,2}) \| ", re.MULTILINE)
#: Where the tests are: this folder, the app's own folders for the routes and for real threads.
FILES = [
    *HERE.glob("test_bracket_*.py"),
    HERE.parents[1] / "tests" / "test_bracket_bridge.py",
    HERE.parents[2] / "test" / "test_gthread_sudarshan_bracket.py",
]
NAMED = re.compile(r"def test_([splwtmr][0-9]{1,2})_")


def _named() -> set[str]:
    found = set()
    for path in FILES:
        if path.exists():
            found |= {name.upper() for name in NAMED.findall(path.read_text(encoding="utf-8"))}
    return found


def test_the_table_lists_each_case_once():
    rows = ROW.findall(README)
    assert len(rows) == len(set(rows)) and len(rows) > 40


def test_every_row_of_the_table_has_a_test_and_every_test_a_row():
    rows = set(ROW.findall(README))
    assert sorted(rows - _named()) == [], "rows of README.md with no test"
    assert sorted(_named() - rows) == [], "tests that name no row"
