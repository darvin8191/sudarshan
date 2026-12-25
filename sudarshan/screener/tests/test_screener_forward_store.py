"""M9.20 GA7.7a: each entry kept with its price and the conditions it was made under (step 6).

``runs.record`` writes one ``entry`` row for each ENTERED change, in the run's own transaction, and
none for a match back inside its grace, one that matched again, the day's first run's baseline, a
match that waited for room in the list, or a superseded run. Step 6 is tried on a populated file
forced back to schema 5 through the upgrade script, as ``migrate_all.py`` runs it.
"""

from __future__ import annotations

import shutil
import socket
from contextlib import closing
from pathlib import Path

import pytest
from screener_helpers import ms
from test_screener_runs import (
    NOW,
    SESSION,
    SPEC,
    FakeSource,
    due_for,
    judge_all,
    make_screen,
    run_once,
)
from test_screener_runs import opened as opened  # noqa: F401  (the fixture)
from test_screener_upgrade_migration import _dump, _run, _sql

from sudarshan.alerts.market.sessions import key_day, sessions_of
from sudarshan.screener import forward, migrations, spec
from sudarshan.screener import scheduler as sch
from sudarshan.screener import store as store_module
from sudarshan.screener.runs import record
from sudarshan.screener.store import DAY_MS, OWNER, ScreenerStore


def entries(opened, screen_id: int):  # noqa: F811
    return opened.read(OWNER, lambda tx: tx.entries_of(screen_id, 0))


# ---- the rule --------------------------------------------------------------------------------
def test_the_rule_is_the_conditions_only_and_sixteen_hex_characters():
    stored = spec.check(SPEC)
    rule = forward.rule_of(stored)
    assert len(rule) == 16 and int(rule, 16) >= 0
    for name, value in (
        ("name", "Renamed"),
        ("rank", {"by": {"field": "close", "tf": 15}, "order": "asc"}),
        ("target", {"list_id": 9}),
        ("alerts", {"on": False}),
    ):
        assert forward.rule_of(spec.check({**SPEC, name: value})) == rule, f"{name} moved the rule"
    for name, value in (
        ("universe", {"kind": "fno_futures"}),
        ("run", {"on": "close", "tf": 5}),
        ("where", {**SPEC["where"], "right": {"num": "101"}}),
    ):
        assert forward.rule_of(spec.check({**SPEC, name: value})) != rule, f"{name} kept the rule"
    shuffled = dict(reversed(list(stored.items())))
    assert forward.rule_of(shuffled) == rule, "the order of the fields moved the rule"


# ---- what a run writes -----------------------------------------------------------------------
def test_an_entry_is_kept_with_the_runs_price_rule_candle_and_time(opened):  # noqa: F811
    screen = make_screen(opened)
    report = run_once(opened, screen, FakeSource({"NSE_EQ|A": 12000, "NSE_EQ|B": 11000}), 4, NOW)
    found = entries(opened, screen["id"])
    assert sorted(e["key"] for e in found) == ["NSE_EQ|A", "NSE_EQ|B"]
    first = next(e for e in found if e["key"] == "NSE_EQ|A")
    boundary = due_for(screen, 4).boundary
    assert first == {
        **first,
        "screen_id": screen["id"], "run_id": report.run_id, "session": SESSION,
        "symbol": "AAA", "exchange": "NSE", "tf": "15", "candle_start": boundary.start,
        "candle_end": boundary.end, "ran_at": NOW, "price": 12000,
        "rule": forward.rule_of(screen["spec"]), "exits": None, "measured_at": None,
    }  # fmt: skip
    assert "principal" not in first
    assert len(opened.read(OWNER, lambda tx: tx.entries_open(session=SESSION))) == 2


def test_back_still_and_the_first_runs_baseline_write_no_entry(opened):  # noqa: F811
    screen = make_screen(opened)
    run_once(opened, screen, FakeSource({"NSE_EQ|A": 12000}), 4, NOW)
    # STILL: A matches again
    run_once(opened, screen, FakeSource({"NSE_EQ|A": 12100}), 5, NOW + 900_000)
    # a miss inside the grace, then BACK: recorded "in" for the page, but no entry
    run_once(opened, screen, FakeSource({"NSE_EQ|A": 9000}), 6, NOW + 1_800_000)
    back = run_once(opened, screen, FakeSource({"NSE_EQ|A": 12200}), 7, NOW + 2_700_000)
    changes = opened.read(OWNER, lambda tx: tx.run_changes(back.run_id))
    assert [(c["key"], c["change"]) for c in changes] == [("NSE_EQ|A", "in")]
    assert [e["run_id"] for e in entries(opened, screen["id"])] == [1]

    # the next day's first run records every match "in" (the replay's baseline): A was carried
    later = SESSION + 1
    sessions = sessions_of(key_day(later), trading_day=True)
    sch_screen = sch.Screen(screen["id"], screen["version"], "close", 15, frozenset({"NSE_EQ"}))
    boundary = sch.boundaries(sch_screen, sessions)[0]
    due = sch.Due(sch.RunKey(screen["id"], screen["version"], later, "15", 0), sch_screen,
                  boundary, False)  # fmt: skip
    judged = judge_all(screen, FakeSource({"NSE_EQ|A": 12300, "NSE_EQ|B": 11000}), 4)
    first = opened.write(
        OWNER,
        lambda tx: record(
            tx, tx.screen(screen["id"]), tx.state(screen["id"]), due, judged, boundary.at
        ),
    )
    changes = opened.read(OWNER, lambda tx: tx.run_changes(first.run_id))
    assert {c["key"] for c in changes if c["change"] == "in"} == {"NSE_EQ|A", "NSE_EQ|B"}
    kept = entries(opened, screen["id"])
    assert [(e["key"], e["session"]) for e in kept] == [("NSE_EQ|B", later), ("NSE_EQ|A", SESSION)]


def test_a_match_that_waits_for_room_and_a_superseded_run_write_no_entry(opened):  # noqa: F811
    screen = make_screen(opened, {**SPEC, "target": {"list_id": 7, "max_adds_per_run": 1}})
    report = run_once(
        opened, screen, FakeSource({"NSE_EQ|A": 12000, "NSE_EQ|B": 13000, "NSE_EQ|C": 11000}), 4,
        NOW,
    )  # fmt: skip
    assert report.entered == 1 and len(report.waiting) == 2
    assert [e["key"] for e in entries(opened, screen["id"])] == ["NSE_EQ|B"], "a waiting match"

    other = make_screen(opened)
    judged = judge_all(other, FakeSource({"NSE_EQ|A": 12000}), 4)
    due = due_for(other, 4)
    opened.write(OWNER, lambda tx: tx.screen_change(other["id"], 1, {"name": "renamed"}, NOW))
    stale = opened.write(
        OWNER,
        lambda tx: record(tx, tx.screen(other["id"]), tx.state(other["id"]), due, judged, NOW),
    )
    assert stale.status == "superseded" and entries(opened, other["id"]) == []


def test_entries_are_pruned_with_the_runs_and_an_exit_is_written_once(opened):  # noqa: F811
    screen = make_screen(opened)
    run_once(opened, screen, FakeSource({"NSE_EQ|A": 12000}), 4, NOW)
    old = NOW - 120 * DAY_MS
    base = {k: v for k, v in entries(opened, screen["id"])[0].items() if k != "id"}
    opened.write(
        OWNER,
        lambda tx: tx.entries_put([{**base, "run_id": 999, "ran_at": old, "session": 20260701}]),
    )
    assert len(entries(opened, screen["id"])) == 2
    counts = opened.write(OWNER, lambda tx: tx.prune(NOW, keep_run_days=100))
    assert counts["entry"] == 1 and [e["ran_at"] for e in entries(opened, screen["id"])] == [NOW]

    entry_id = entries(opened, screen["id"])[0]["id"]
    measured = {"1": {"p": 12100, "at": NOW + 900_000}, "close": {"why": "paused"}}
    opened.write(OWNER, lambda tx: tx.entry_exits_put(entry_id, measured, NOW + 10))
    opened.write(OWNER, lambda tx: tx.entry_exits_put(entry_id, {"1": {"why": "late"}}, NOW + 20))
    kept = entries(opened, screen["id"])[0]
    assert kept["exits"] == measured and kept["measured_at"] == NOW + 10
    assert opened.read(OWNER, lambda tx: tx.entries_open(session=SESSION)) == []
    assert opened.read(OWNER, lambda tx: tx.entries_open(before=SESSION + 1)) == []


# ---- step 6 ----------------------------------------------------------------------------------
def test_step_six_is_idempotent_ddl_and_notes_when_entries_began(tmp_path):
    for statement in migrations.V6:
        assert "IF NOT EXISTS" in " ".join(statement.split()[:6])
        assert "CHECK" not in statement.upper()
    assert "entry" in migrations.OWNER_TABLES and "exits" in store_module.JSON_COLUMNS
    made = ScreenerStore(tmp_path / "screener.db")
    try:
        assert 6 in made.applied
        since = made.read(OWNER, lambda tx: tx.meta_get(migrations.ENTRIES_SINCE))
        assert since is not None and int(since) > ms("2026-01-01", "00:00")
    finally:
        made.close()
        store_module.stop()
    path = tmp_path / "screener.db"
    indexes = {r[1] for r in _sql(path, "PRAGMA index_list(entry)")}
    assert {"entry_screen", "entry_open"} <= indexes


@pytest.fixture
def schema_five(opened, tmp_path):  # noqa: F811
    """A file an owner has used, forced back to schema 5: two screens, their runs, members, a
    pause and the outbox, with the entry table and its note gone."""
    one = make_screen(opened)
    run_once(opened, one, FakeSource({"NSE_EQ|A": 12000, "NSE_EQ|B": 11000}), 4, NOW)
    run_once(opened, one, FakeSource({"NSE_EQ|A": 12000}), 5, NOW + 900_000)
    two = make_screen(opened, {**SPEC, "name": "Other", "target": None})
    run_once(opened, two, FakeSource({"NSE_EQ|C": 13000}), 4, NOW)
    opened.write(OWNER, lambda tx: tx.pause_open(SESSION, NOW - 60_000, "feed", end=NOW))
    path = Path(opened.path)
    opened.close()  # the fixture's teardown closes it again, which changes nothing
    store_module.stop()
    copy = tmp_path / "copy" / "screener.db"
    copy.parent.mkdir()
    shutil.copy(path, copy)
    _sql(copy, "DROP TABLE entry")
    _sql(copy, "DELETE FROM meta WHERE name = ?", migrations.ENTRIES_SINCE)
    _sql(copy, "PRAGMA user_version = 5")
    return copy


def test_a_populated_schema_five_file_gets_step_six_and_keeps_every_row(schema_five):
    path = schema_five
    before = _dump(path)
    assert "entry" not in before and sum(len(rows) for rows in before.values()) > 10
    status = _run(path, "--status")
    assert status.returncode == 0 and "step 6 MISSING" in status.stdout, status.stdout
    assert "Migration needed." in status.stdout
    assert _dump(path) == before and _sql(path, "PRAGMA user_version") == [(5,)]

    applied = _run(path)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert "[OK] step 6" in applied.stdout and "Migration complete." in applied.stdout
    assert _sql(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    after = _dump(path)
    assert after.pop("entry") == [], "entries were made up for the runs before"
    noted = [row for row in after["meta"] if row[0] == migrations.ENTRIES_SINCE]
    assert len(noted) == 1
    after["meta"] = [row for row in after["meta"] if row[0] != migrations.ENTRIES_SINCE]
    assert after == before, "a row of an earlier table moved"

    again = _run(path)
    assert again.returncode == 0 and "up to date" in again.stdout
    kept = _dump(path)
    assert (
        kept["entry"] == []
        and [r for r in kept["meta"] if r[0] == migrations.ENTRIES_SINCE] == noted
    )
    assert "Up to date. Nothing to do." in _run(path, "--status").stdout


def test_step_six_waits_while_the_service_holds_the_file(schema_five):
    path = schema_five
    before = _dump(path)
    with closing(socket.socket()) as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        got = _run(path, port=held.getsockname()[1])
    assert got.returncode == 0 and "sudarshan-screener is running" in got.stdout
    assert _dump(path) == before and _sql(path, "PRAGMA user_version") == [(5,)]
