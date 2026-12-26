"""NIFTY 100, 200 and 500 in the watchlist are the lists the owner gave on the Screener page (M9.2
D4): where the file is looked for, and that a list older than 200 days says so over its rows."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from presets_master import snapshot_of
from test_watchlists_presets_bridge import box, client, view  # noqa: F401  (fixtures)
from test_watchlists_typed import SPEC, folders, nse, put  # noqa: F401  (a fixture among them)

from sudarshan.screener import contract, lists
from sudarshan.watchlists.presets import Prepared, entry
from sudarshan.watchlists.presets import typed_lists as typed

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
def given(folders, monkeypatch, tmp_path):
    """The screener's state folder, as OpenAlgo finds it."""
    made = tmp_path / "sudarshan-screener" / lists.FOLDER
    made.mkdir(parents=True)
    monkeypatch.setenv(typed.GIVEN_ENV, str(made.parent))
    return made


def test_the_list_given_to_the_screener_comes_before_the_servers_typed_one(folders, given):
    put(folders, "NIFTY500.txt", "# as of 2026-01-01\nAAA\n")
    assert typed.load(SPEC["nifty500"]).typed.symbols == ("AAA",)
    path = put(given, "NIFTY500.txt", "# as of 2026-09-30\nAAA\nBBB\n")
    assert typed.load(SPEC["nifty500"]).typed.symbols == ("AAA", "BBB")
    path.unlink()
    assert typed.load(SPEC["nifty500"]).typed.symbols == ("AAA",)


def test_only_the_three_lists_the_owner_gives_are_looked_for_there(folders, given):
    for spec in typed.SPECS:
        put(given, spec.file, "# as of 2026-09-30\nZZZ\n")
    found = {s.id for s in typed.SPECS if (got := typed.load(s)) and got.typed.symbols == ("ZZZ",)}
    assert found == {"nifty100", "nifty200", "nifty500"}
    assert {SPEC[i].file.removesuffix(".txt") for i in found} == set(contract.GIVEN_LISTS)


def test_without_the_setting_the_screeners_own_state_folder_is_read(monkeypatch):
    monkeypatch.delenv(typed.GIVEN_ENV, raising=False)
    assert str(typed.given_dir()) == "/var/lib/sudarshan-screener/universes"


@pytest.mark.parametrize("days,old", [(0, False), (200, False), (201, True), (400, True)])
def test_a_list_older_than_200_days_says_so_and_what_to_do(days, old):
    as_of = datetime(2026, 12, 26, 8, 0, tzinfo=IST)
    now = int((as_of + timedelta(days=days)).timestamp() * 1000)
    built = typed.given_members(Prepared(rows=("a",), as_of="2026-12-26", notes=("n",)), now, {})
    assert built.rows == ("a",) and built.notes[-1] == "n" and len(built.notes) == 1 + old
    if old:
        assert f"This list is {days} days old" in built.notes[0]
        assert "Library, NIFTY lists" in built.notes[0]


def test_a_list_with_no_day_says_nothing_of_its_age_and_another_list_never_does():
    assert typed.given_members(Prepared(), 2_000_000_000_000, {}).notes == ()
    assert typed.members(Prepared(as_of="2020-01-01"), 2_000_000_000_000, {}).notes == ()


def test_the_view_says_it_over_the_rows(client, box, folders, given):
    put(given, "NIFTY100.txt", "# as of 2021-03-31\nAAA\nBBB\n")
    box.snap, _ = snapshot_of(nse("AAA", "BBB"), datetime(2026, 11, 9, 8, 40))
    data = view(client, "nifty100").get_json()["data"]
    assert data["lines"][0] == "Built-in list, locked. NIFTY 100 as of 31 Mar 2021: 2 symbols."
    assert "days old, and NSE changes the index in March and September" in data["lines"][1]
    assert entry("nifty100") is not None and entry("nifty200") is None
