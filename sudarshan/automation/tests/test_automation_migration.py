"""upgrade/migrate_sudarshan_automation.py on a missing, a partial and a populated file (A1).

Each case runs the script as migrate_all.py does, in a process of its own, against a file forced
into the state being tested. --status changes nothing, not even by creating the file.
"""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "upgrade" / "migrate_sudarshan_automation.py"
TABLES = {"auto_strategy", "auto_state", "auto_alert"}
CLAIMS = {"ux_auto_alert_claim", "ux_auto_strategy_contract", "ux_auto_strategy_token"}


def _run(path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "SUDARSHAN_AUTOMATION_DB": str(path)}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _names(path: Path, kind: str) -> set[str]:
    with closing(sqlite3.connect(path)) as db, db:
        rows = db.execute("SELECT name FROM sqlite_master WHERE type = ?", (kind,))
        return {row[0] for row in rows}


def _populated(path: Path) -> None:
    """A file as the app makes it, with a strategy, its state and two alert lines."""
    assert _run(path).returncode == 0
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO auto_strategy (id, name, token_sha256, state, mode, contract_key, product)"
            " VALUES (1, 'ORB', 'h1', 'active', 'sandbox', 'NFO:NIFTY:FUT', 'MIS')"
        )
        db.execute(
            "INSERT INTO auto_state (strategy_id, last_target, alerts_today) VALUES (1, 1, 7)"
        )
        for claim in ("100|-|long:", "160|-|flat:"):
            db.execute(
                "INSERT INTO auto_alert (strategy_id, received_ms, claim, verdict)"
                " VALUES (1, 5, ?, 'sent')",
                (claim,),
            )


def _back_to_an_older_schema(path: Path) -> None:
    """Forced back: no ``no_entry_before_stop_min`` column, no claim index, no state table."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP INDEX ux_auto_alert_claim")
        db.execute("DROP INDEX ux_auto_strategy_contract")
        db.execute("ALTER TABLE auto_strategy DROP COLUMN no_entry_before_stop_min")
        db.execute("ALTER TABLE auto_alert DROP COLUMN tv_delay_ms")


def test_status_on_a_missing_file_changes_nothing(tmp_path):
    path = tmp_path / "db" / "sudarshan_automation.db"
    done = _run(path, "--status")
    assert done.returncode == 0, done.stderr
    assert "MISSING" in done.stdout and "Migration needed." in done.stdout
    assert not path.exists() and not path.parent.exists()


def test_a_missing_file_is_created_whole_and_a_second_run_changes_nothing(tmp_path):
    path = tmp_path / "db" / "sudarshan_automation.db"
    done = _run(path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert TABLES <= _names(path, "table") and CLAIMS <= _names(path, "index")
    before = path.read_bytes()
    assert "Up to date. Nothing to do." in _run(path, "--status").stdout
    again = _run(path)
    assert again.returncode == 0 and "[OK]" not in again.stdout
    assert path.read_bytes() == before


def test_a_populated_file_forced_back_is_completed_and_keeps_its_rows(tmp_path):
    path = tmp_path / "sudarshan_automation.db"
    _populated(path)
    _back_to_an_older_schema(path)
    told = _run(path, "--status")
    assert "auto_strategy.no_entry_before_stop_min" in told.stdout.replace(" ", "")
    assert "ux_auto_alert_claim" in told.stdout and "Migration needed." in told.stdout
    assert "ux_auto_alert_claim" not in _names(path, "index")  # --status changed nothing
    done = _run(path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert CLAIMS <= _names(path, "index")
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute(
            "SELECT name, state, no_entry_before_stop_min FROM auto_strategy"
        ).fetchall() == [("ORB", "active", 15)]  # the new column takes its default
        assert db.execute("SELECT last_target, alerts_today FROM auto_state").fetchall() == [(1, 7)]
        assert db.execute("SELECT count(*), max(tv_delay_ms) FROM auto_alert").fetchone() == (
            2,
            None,
        )
        # and the claim holds again
        try:
            db.execute(
                "INSERT INTO auto_alert (strategy_id, received_ms, claim, verdict)"
                " VALUES (1, 6, '100|-|long:', 'claimed')"
            )
            raise AssertionError("a second line for one alert was accepted")
        except sqlite3.IntegrityError:
            pass
    assert "Up to date. Nothing to do." in _run(path, "--status").stdout


def test_a_file_of_v0_25_gains_this_releases_columns_and_keeps_its_rows(tmp_path):
    """Schema 1 to 2 (C6): three columns of ``auto_state``, null for a strategy that has had no
    alert while the market was closed, and of ``auto_strategy`` ``set_ms``, null for one made before,
    and the two of a deleted one: null, so no strategy of an older file reads as deleted."""
    path = tmp_path / "sudarshan_automation.db"
    _populated(path)
    added = [
        ("auto_state", "unsent_target"), ("auto_state", "unsent_ms"),
        ("auto_state", "told_closed_ms"), ("auto_strategy", "set_ms"),
        ("auto_strategy", "deleted_ms"), ("auto_strategy", "deleted_name"),
    ]  # fmt: skip
    with closing(sqlite3.connect(path)) as db, db:
        for table, column in added:
            db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    told = _run(path, "--status").stdout.replace(" ", "")
    assert all(f"{table}.{column}MISSING" in told for table, column in added)
    done = _run(path)
    assert done.returncode == 0, done.stdout + done.stderr
    with closing(sqlite3.connect(path)) as db, db:
        row = "SELECT last_target, alerts_today, unsent_target, unsent_ms, told_closed_ms FROM auto_state"
        assert db.execute(row).fetchall() == [(1, 7, None, None, None)]
        kept = db.execute(
            "SELECT name, state, set_ms, deleted_ms, deleted_name FROM auto_strategy"
        ).fetchall()
        assert kept == [("ORB", "active", None, None, None)]
    assert "Up to date. Nothing to do." in _run(path, "--status").stdout


def test_a_share_named_two_ways_gets_one_key_and_a_taken_key_is_left(tmp_path):
    """M12.10: ``NFO:M&M:FUT`` (named in the form) and ``NFO:M_M:FUT`` (from the chart) were two
    keys, so two strategies could own one contract."""
    path = tmp_path / "sudarshan_automation.db"
    _populated(path)
    rows = [
        (2, "NFO:M&M:FUT", "active"), (3, "NSE:BAJAJ-AUTO", "stopped"),
        (4, "NFO:NAM-INDIA:FUT", "active"), (5, "NFO:NAM_INDIA:FUT", "active"),
    ]  # fmt: skip
    with closing(sqlite3.connect(path)) as db, db:
        for row_id, key, state in rows:
            db.execute(
                "INSERT INTO auto_strategy (id, name, token_sha256, state, mode, contract_key,"
                " product) VALUES (?, ?, ?, ?, 'sandbox', ?, 'MIS')",
                (row_id, f"S{row_id}", f"h{row_id}", state, key),
            )
    told = _run(path, "--status").stdout
    assert "3 in the old spelling" in told and "Migration needed." in told
    done = _run(path)
    assert done.returncode == 0 and "Brought 2 contract key(s) to one spelling" in done.stdout
    with closing(sqlite3.connect(path)) as db, db:
        got = db.execute("SELECT id, contract_key, state FROM auto_strategy ORDER BY id").fetchall()
    assert got == [
        (1, "NFO:NIFTY:FUT", "active"), (2, "NFO:M_M:FUT", "active"),
        (3, "NSE:BAJAJ_AUTO", "stopped"),
        (4, "NFO:NAM-INDIA:FUT", "active"),  # strategy 5 owns that key: nothing is stopped for it
        (5, "NFO:NAM_INDIA:FUT", "active"),
    ]  # fmt: skip


def test_a_partial_file_from_an_interrupted_run_is_completed(tmp_path):
    path = tmp_path / "sudarshan_automation.db"
    _populated(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE auto_state")
    done = _run(path)
    assert done.returncode == 0 and "Created auto_state" in done.stdout
    assert TABLES <= _names(path, "table")
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("SELECT count(*) FROM auto_alert").fetchone() == (2,)


def test_rows_that_break_a_claim_are_reported_and_never_deleted(tmp_path):
    path = tmp_path / "sudarshan_automation.db"
    _populated(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP INDEX ux_auto_alert_claim")
        db.execute(
            "INSERT INTO auto_alert (strategy_id, received_ms, claim, verdict)"
            " VALUES (1, 6, '100|-|long:', 'sent')"
        )
    done = _run(path)
    assert done.returncode == 1
    assert "[FAIL] ux_auto_alert_claim cannot be made" in done.stdout
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("SELECT count(*) FROM auto_alert").fetchone() == (3,)


def test_it_is_registered_and_required():
    text = (REPO / "upgrade" / "migrate_all.py").read_text()
    assert re.search(r'\("migrate_sudarshan_automation\.py", "[^"]+"\)', text)
    required = text.split("REQUIRED_MIGRATIONS = frozenset(")[1].split(")")[0]
    assert '"migrate_sudarshan_automation.py"' in required


def test_the_output_names_no_path_outside_the_checkout(tmp_path):
    done = _run(tmp_path / "x.db")
    assert str(tmp_path) not in done.stdout and "SUDARSHAN_AUTOMATION_DB" in done.stdout
