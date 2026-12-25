"""A year of the assistant's calls for the owner's records (M17.9, U8). Offline; made-up values."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from sudarshan.assistant import calls

REPO = Path(__file__).resolve().parents[3]
ENTRY = {
    "ts": "2027-03-31 18:29:59", "jti": "jti-secret", "client_id": "oac_1", "scope": "read:account",
    "tool": "journal_trades", "params_hash": "0123456789abcdef", "duration_ms": 12,
    "outcome": "success", "request_ip": "203.0.113.7",
}  # fmt: skip
NEW_YEAR = datetime(2027, 1, 1, tzinfo=calls._IST).timestamp()


@pytest.fixture
def log(tmp_path, monkeypatch):
    from database import oauth_db

    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    monkeypatch.setattr(oauth_db, "get_client", lambda client_id: SimpleNamespace(
        client_name="Claude") if client_id == "oac_1" else None)  # fmt: skip
    return tmp_path / calls.FOLDER


def lines(log: Path, year: int) -> list[dict]:
    return [json.loads(raw) for raw in (log / f"{year}.jsonl").read_text("utf-8").splitlines()]


def test_a_call_is_one_line_in_the_file_of_its_year_in_india(log, monkeypatch):
    for at in (NEW_YEAR - 1, NEW_YEAR):
        monkeypatch.setattr(calls.time, "time", lambda at=at: at)
        calls.keep(ENTRY)
    calls.keep({**ENTRY, "client_id": "gone", "outcome": "busy"})
    assert [line["at"] for line in lines(log, 2026)] == [NEW_YEAR - 1]
    assert lines(log, 2027) == [
        {"at": NEW_YEAR, "client": "Claude", "tool": "journal_trades", "args": "0123456789abcdef",
         "outcome": "success"},
        {"at": NEW_YEAR, "client": "An AI app", "tool": "journal_trades",
         "args": "0123456789abcdef", "outcome": "busy"},
    ]  # fmt: skip
    kept = (log / "2027.jsonl").read_text("utf-8")
    assert "jti" not in kept and "203.0.113.7" not in kept and "oac_1" not in kept


def test_a_kept_line_as_the_pack_shows_it():
    line = {"at": NEW_YEAR + 0.4, "client": "Claude", "tool": "risk_state", "args": "ab"}
    for outcome, words in (("success", "answered"), ("error", "failed"),
                           ("bad_arguments", "not understood"), ("order_placement_off",
                                                                 "order placement off")):  # fmt: skip
        assert calls.row({**line, "outcome": outcome}) == dict(zip(calls.COLUMNS, (
            "2027-01-01T00:00:00+05:30", "Claude", "risk_state", "ab", words), strict=True))  # fmt: skip


@pytest.mark.parametrize(
    ("given", "shown"),
    [("  Claude \n app", "Claude app"), (None, "An AI app"), ("=1+1", "1+1"), ("@-=", "An AI app"),
     ("x" * 80, "x" * 60)],
)  # fmt: skip
def test_an_apps_name_is_its_own_text_on_one_line_and_never_a_formula(given, shown):
    assert calls.app_name(given) == shown


def test_a_line_that_cannot_be_kept_changes_nothing_and_is_logged(log, monkeypatch, caplog):
    log.write_text("a file where the folder should be")
    with caplog.at_level(logging.ERROR):
        calls.keep(ENTRY)
    assert "could not be kept" in caplog.text


def test_an_app_that_cannot_be_looked_up_still_leaves_its_line(log, monkeypatch, caplog):
    from database import oauth_db

    def broken(client_id):
        raise OSError("the database is away")

    monkeypatch.setattr(oauth_db, "get_client", broken)
    calls.keep(ENTRY)
    (path,) = log.iterdir()
    assert json.loads(path.read_text("utf-8"))["client"] == "An AI app"


def test_a_years_file_never_grows_past_what_the_pack_reads(log, monkeypatch):
    from sudarshan.journal.jobs import fypack

    assert calls.YEAR_MAX_BYTES <= fypack.DIARY_BYTES_MAX
    monkeypatch.setattr(calls.time, "time", lambda: NEW_YEAR)
    monkeypatch.setattr(calls, "YEAR_MAX_BYTES", 200)
    for _ in range(5):
        calls.keep(ENTRY)
    assert len(lines(log, 2027)) == 2


def test_the_journal_reads_them_without_any_of_openalgo():
    """The journal is a process of its own: OpenAlgo's logging, imported there, would load all of
    its .env and take over the service's log."""
    script = (
        "import sys; import sudarshan.assistant.calls; "
        "print([m for m in sys.modules if m.split('.')[0] in ('utils', 'database', 'flask')])"
    )
    done = subprocess.run(
        [sys.executable, "-W", "ignore", "-c", script],
        cwd=REPO, capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
    assert done.stdout.strip() == "[]"
