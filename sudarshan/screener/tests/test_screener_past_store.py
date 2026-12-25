"""Step 8 of screener.db and its queries (history/schema.py, rows.py): on a populated copy forced
back to schema 7, twice, and an instrument's days replaced whole or not at all."""

from __future__ import annotations

import shutil
import socket
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError
from test_screener_forward_store import (
    NOW,
    SESSION,
    FakeSource,
    make_screen,
    opened,  # noqa: F401  (the fixture)
    run_once,
)
from test_screener_upgrade_migration import _dump, _run, _sql

from sudarshan.screener import migrations
from sudarshan.screener import store as store_module
from sudarshan.screener.history import rows, schema
from sudarshan.screener.history.days import Day
from sudarshan.screener.store import OWNER, ScreenerStore, StoreError

KEY = "NSE_EQ|INE002A01018"
TABLES = ("day_candle", "day_read", "chain_day")


def some_days(count: int, close: int = 10_000) -> tuple[Day, ...]:
    return tuple(
        Day(20260101 + i, close, close + 50, close - 50, close + i, 1_000 + i) for i in range(count)
    )


@pytest.fixture
def schema_seven(opened, tmp_path):  # noqa: F811
    """A file an owner has used, forced back to schema 7: screens, runs, entries, members, a
    pause and the day's closing record; the past days' tables and the entry's index level gone."""
    one = make_screen(opened)
    run_once(opened, one, FakeSource({"NSE_EQ|A": 12000, "NSE_EQ|B": 11000}), 4, NOW)
    opened.write(OWNER, lambda tx: tx.pause_open(SESSION, NOW - 60_000, "feed", end=NOW))
    opened.write(
        OWNER, lambda tx: tx.daily_put("oi_daily", [{"key": "NSE_FO|1", "session": 20261027, "oi": 5}])
    )  # fmt: skip
    path = Path(opened.path)
    opened.close()
    store_module.stop()
    copy = tmp_path / "copy" / "screener.db"
    copy.parent.mkdir()
    shutil.copy(path, copy)
    for name in TABLES:
        _sql(copy, f"DROP TABLE {name}")
    _sql(copy, "ALTER TABLE entry DROP COLUMN bench")
    _sql(copy, "PRAGMA user_version = 7")
    return copy


def test_step_eight_on_a_populated_schema_seven_file_keeps_every_row(schema_seven):
    path = schema_seven
    before = _dump(path)
    assert before["entry"] and before["oi_daily"] and not set(TABLES) & set(before)
    status = _run(path, "--status")
    assert status.returncode == 0 and "step 8 MISSING" in status.stdout, status.stdout
    assert _dump(path) == before and _sql(path, "PRAGMA user_version") == [(7,)]

    applied = _run(path)
    assert applied.returncode == 0 and "[OK] step 8" in applied.stdout, applied.stdout
    assert _sql(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    after = _dump(path)
    assert [after.pop(name) for name in TABLES] == [[], [], []], "a day was made up"
    assert [row[:-1] for row in after.pop("entry")] == before.pop("entry")
    assert _sql(path, "SELECT DISTINCT bench FROM entry") == [(None,)], "no level is made up"
    assert after == before, "a row of an earlier table moved"

    again = _run(path)
    assert again.returncode == 0 and "up to date" in again.stdout


def test_step_eight_run_again_keeps_the_days_held(schema_seven):
    path = schema_seven
    held = ScreenerStore(path)
    try:
        held.write(OWNER, lambda tx: rows.replace(tx, KEY, some_days(3)))
        held.write(OWNER, lambda tx: rows.put(tx, rows.Read(KEY, "RELIANCE", rows.OK)))
    finally:
        held.close()
        store_module.stop()
    before = _dump(path)
    _sql(path, "PRAGMA user_version = 7")
    assert _run(path).returncode == 0
    assert _dump(path) == before


def test_step_eight_waits_while_the_service_holds_the_file(schema_seven):
    path = schema_seven
    before = _dump(path)
    with closing(socket.socket()) as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        got = _run(path, port=held.getsockname()[1])
    assert got.returncode == 0 and "sudarshan-screener is running" in got.stdout
    assert _dump(path) == before


def test_step_eight_is_idempotent_ddl_that_belongs_to_no_owner():
    for statement in schema.V8:
        assert "IF NOT EXISTS" in " ".join(statement.split()[:6])
        assert "CHECK" not in statement.upper() and "principal" not in statement
    assert not set(TABLES) & set(migrations.OWNER_TABLES)


def test_an_instruments_days_are_replaced_whole(opened):  # noqa: F811
    first, second = some_days(5), some_days(2, 500)
    opened.write(OWNER, lambda tx: rows.replace(tx, KEY, first))
    opened.write(OWNER, lambda tx: rows.replace(tx, "NSE_EQ|B", some_days(4)))
    assert opened.read(OWNER, lambda tx: rows.days_of(tx, KEY)) == first
    opened.write(OWNER, lambda tx: rows.replace(tx, KEY, second))
    assert opened.read(OWNER, lambda tx: rows.days_of(tx, KEY)) == second
    assert opened.read(OWNER, rows.counts) == {"days": 6, "instruments": 0}
    assert opened.write(OWNER, lambda tx: rows.forget(tx, [KEY])) == 2
    assert opened.read(OWNER, lambda tx: rows.days_of(tx, KEY)) == ()
    assert len(opened.read(OWNER, lambda tx: rows.days_of(tx, "NSE_EQ|B"))) == 4


def test_a_write_that_fails_leaves_the_days_as_they_were(opened):  # noqa: F811
    """The old days go and the new ones come in one transaction: a disk that fails between the two
    (here a day no column takes) never leaves an instrument with half a history."""
    opened.write(OWNER, lambda tx: rows.replace(tx, KEY, some_days(5)))
    broken = (*some_days(3, 700), Day(20260109, 1, 1, 1, None, 1))
    with pytest.raises((StoreError, SQLAlchemyError)):
        opened.write(OWNER, lambda tx: rows.replace(tx, KEY, broken))
    assert opened.read(OWNER, lambda tx: rows.days_of(tx, KEY)) == some_days(5)


def test_a_read_is_kept_and_changed_by_its_key(opened):  # noqa: F811
    read = rows.Read(KEY, "RELIANCE", rows.OK, complete_to=20261222, read_at=5, updated_at=5)
    opened.write(OWNER, lambda tx: rows.put(tx, read))
    assert opened.read(OWNER, rows.reads) == {KEY: read}
    worse = read.with_(state=rows.FAILED, why="no answer", tries=2, next_at=9, usable_from=20260105)
    opened.write(OWNER, lambda tx: rows.put(tx, worse))
    assert opened.read(OWNER, rows.reads) == {KEY: worse}
    assert opened.read(OWNER, rows.counts) == {"days": 0, "instruments": 1}
