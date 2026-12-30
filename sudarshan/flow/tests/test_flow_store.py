"""flow.db: what a restart goes on from, the days kept, the owner's list and the file itself (D17)."""

from __future__ import annotations

import sqlite3
import stat

import pytest

from sudarshan.flow import contract as c
from sudarshan.flow import migrate, migrations
from sudarshan.flow.count import Bar, Gap, Mark
from sudarshan.flow.master import Instrument
from sudarshan.flow.store import FlowStore, StoreError, VersionConflict, Write

FUTURE = Instrument("NSE_FO|1", "NIFTY29DEC26FUT", "NFO", "future", "NIFTY", "2026-12-29", 65, 10,
                    "NIFTY")  # fmt: skip
SHARE = Instrument("NSE_EQ|INE000A01002", "SBIN", "NSE", "share", "INVENTED BANK", None, 1, 5)
MARK = Mark(1585, 1000, 0, 1_000, 2_000, 2_400_050)
BAR = Bar(
    29_699_985, 2_400_050, 2_400_060, 2_399_900, 2_400_000, 65, {4800: [130, 195], 4799: [65, 0]}
)
FORMING = Bar(29_699_986, 2_400_000, 2_400_000, 2_400_000, 2_400_000, 0, {4800: [0, 65]})


@pytest.fixture
def store(tmp_path):
    made = FlowStore(tmp_path / "state" / c.DB_FILENAME)
    yield made
    made.close()


def test_a_day_comes_back_as_it_was_written(store):
    gap = Gap(1_500, 1_900, 45_000, c.FEED_DOWN)
    store.put([Write(20261223, FUTURE, 500, MARK, (BAR,), FORMING, (gap,)),
               Write(20261223, SHARE, None, MARK._replace(last=None))])  # fmt: skip
    kept = store.load(20261223, FUTURE.key)
    assert kept.instrument == FUTURE and kept.row == 500 and kept.mark == MARK
    assert kept.bars == (BAR, FORMING) and kept.forming == FORMING.minute and kept.gaps == (gap,)
    share = store.load(20261223, SHARE.key)
    assert share.instrument == SHARE and share.row is None and share.mark.last is None
    assert share.bars == () and share.forming is None
    assert store.load(20261222, FUTURE.key) is None and store.load(20261223, "NSE_FO|2") is None


def test_the_forming_minute_is_replaced_by_the_closed_one(store):
    store.put([Write(20261223, FUTURE, 500, MARK, (), FORMING)])
    assert store.load(20261223, FUTURE.key).forming == FORMING.minute
    done = FORMING.copy()
    done.cells[4801] = [10, 0]
    store.put([Write(20261223, FUTURE, 500, MARK, (done,))])
    kept = store.load(20261223, FUTURE.key)
    assert kept.bars == (done,) and kept.forming is None


def test_a_write_is_whole_or_not_at_all(store):
    bad = Write(20261223, SHARE, 5, MARK, (Bar(1, 1, 1, 1, None),))  # a price that cannot be kept
    with pytest.raises(StoreError) as refused:
        store.put([Write(20261223, FUTURE, 500, MARK, (BAR,)), bad])
    assert str(refused.value) == c.WORDS["failed"] and "NOT NULL" in refused.value.cause
    assert store.load(20261223, FUTURE.key) is None and store.days() == {}


def test_the_days_kept_are_named_newest_first_and_old_ones_go(store):
    for day in (20261221, 20261222, 20261223):
        store.put([Write(day, FUTURE, 500, MARK, (BAR,), None, (Gap(1, 2, 3, c.RESTART),))])
    store.put([Write(20261222, SHARE, 5, MARK)])
    assert list(store.days()) == [20261223, 20261222, 20261221]
    assert store.days()[20261222] == [SHARE, FUTURE]
    assert store.prune(20261222) == 1
    assert list(store.days()) == [20261223, 20261222]
    with sqlite3.connect(store.path) as conn:
        for table in ("bar", "gap", "day"):
            assert conn.execute(f"SELECT MIN(day) FROM {table}").fetchone() == (20261222,)
    conn.close()


def test_the_owners_list_is_saved_whole_and_only_over_the_version_that_was_read(store):
    assert store.added() == (1, [])
    assert store.set_added(1, [("SBIN", "NSE"), ("RELIANCE", "BSE")]) == 2
    assert store.added() == (2, [("SBIN", "NSE"), ("RELIANCE", "BSE")])
    with pytest.raises(VersionConflict) as refused:
        store.set_added(1, [])
    assert str(refused.value) == c.WORDS["version_conflict"]
    with pytest.raises(StoreError):  # the same one twice: nothing of it is saved
        store.set_added(2, [("SBIN", "NSE"), ("SBIN", "NSE")])
    assert store.added() == (2, [("SBIN", "NSE"), ("RELIANCE", "BSE")])


def test_the_file_is_the_accounts_own_and_uses_the_write_ahead_log(store):
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o640
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o750
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    conn.close()


def test_rows_that_are_not_ours_are_an_answer_not_a_crash(store):
    store.put([Write(20261223, FUTURE, 500, MARK, (BAR,))])
    with sqlite3.connect(store.path) as conn:
        conn.execute("UPDATE bar SET cells = x'02'")
    conn.close()
    with pytest.raises(StoreError) as refused:
        store.load(20261223, FUTURE.key)
    assert str(refused.value) == c.WORDS["failed"]


def test_migrate_says_what_it_would_do_and_does_it(tmp_path, capsys):
    path = tmp_path / c.DB_FILENAME
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "file none, code 1" in capsys.readouterr().out and not path.exists()
    assert migrate.main(["--path", str(path), "--port", "1"]) == 0
    assert "applied: [1]" in capsys.readouterr().out
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "pending: none" in capsys.readouterr().out
    with sqlite3.connect(path) as conn:
        conn.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    conn.close()
    assert migrate.main(["--status", "--path", str(path)]) == 2
    with pytest.raises(migrations.SchemaTooNew) as refused:
        FlowStore(path)
    assert str(refused.value) == c.WORDS["store_newer"]


def test_a_folder_that_cannot_be_written_is_said_in_words(tmp_path):
    (tmp_path / "file").write_text("")
    with pytest.raises(StoreError) as refused:
        FlowStore(tmp_path / "file" / c.DB_FILENAME)
    assert str(refused.value) == c.WORDS["store_failed"]
