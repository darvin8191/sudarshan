"""bracket.db and the settings (M5.20): who may read the file, what survives a crash, a file from
another release, and a start that is refused in words."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket import migrate, migrations, service, store
from sudarshan.bracket.config import ConfigError, Settings
from sudarshan.bracket.record import ASKED, Claim, Record
from sudarshan.bracket.rules import Trail

REPO = Path(__file__).resolve().parents[3]
posix = pytest.mark.skipif(os.name != "posix", reason="file modes")


def record(**more) -> Record:
    return Record(**{
        "book": "live", "exchange": "NFO", "symbol": "NIFTY29DEC2625900CE", "product": "NRML",
        "side": "long", "instrument_key": "NSE_FO|1001", "lot": 65, "tick": 0.05, "quantity": 65,
        "average": 110.0, "stop": 90.0, "trail": Trail(5.0, "points", 10.0, "percent", 5.0, 11.0),
        "set_ms": 1, "changed_ms": 1, **more,
    })  # fmt: skip


@pytest.fixture
def opened(tmp_path):
    made = store.WatchStore(tmp_path / "state" / c.DB_FILENAME)
    yield made
    made.close()


@posix
def test_the_folder_and_the_file_are_the_owners_alone(tmp_path, monkeypatch):
    old = os.umask(0)  # the loosest umask there is
    try:
        path = tmp_path / "state" / c.DB_FILENAME
        store.WatchStore(path).close()
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        path.chmod(0o644)  # a copy put back by hand
        store.WatchStore(path).close()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        os.umask(old)


def test_every_write_is_on_the_disk_before_it_is_answered(opened):
    with opened.writer.begin() as conn:
        assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 2  # FULL
        assert str(conn.exec_driver_sql("PRAGMA journal_mode").scalar()).lower() == "wal"


def test_a_record_comes_back_as_it_was_written(opened):
    claim = Claim("trail", 95.05, 95.0, 65, 5, "token", ASKED, 65)
    first = record(claim=claim, state="exiting", stop_now=95.05, best=100.05, trailing=True)
    first.id = opened.insert(first)
    opened.say(first.id, 7, "The server started to watch this position.")
    found = opened.load(0)[0]
    assert found == record(
        id=first.id, claim=claim, state="exiting", stop_now=95.05, best=100.05, trailing=True,
        happened=[{"at_ms": 7, "text": "The server started to watch this position."}],
    )  # fmt: skip


def test_s7_two_open_records_of_one_position_cannot_be_written(opened):
    first = record()
    first.id = opened.insert(first)
    with pytest.raises(store.AlreadyWatched):
        opened.insert(record())
    opened.insert(record(product="MIS"))
    first.state, first.end_code, first.ended_ms = "ended", "removed", 9
    opened.save(first)
    opened.insert(record())  # the position may be watched again
    assert len(opened.load(0)) == 3 and len(opened.load(10)) == 2


def test_what_ended_long_ago_is_forgotten_with_its_history(opened):
    now = store.ENDED_KEEP_MS * 3
    for ended_ms in (now - store.ENDED_KEEP_MS - 1, now - 10):
        old = record(state="ended", end_code="done", ended_ms=ended_ms)
        opened.say(opened.insert(old), 1, "line")
    opened.say(opened.insert(record()), 1, "line")
    assert opened.prune(now) == 1 and len(opened.load(0)) == 2
    for n in range(store.HISTORY_KEEP + 5):
        opened.say(3, n, f"line {n}")
    kept = opened.load(0)[-1].happened
    assert len(kept) == store.HISTORY_KEEP and kept[-1]["text"] == f"line {n}"


def test_writes_land_in_the_order_they_were_handed_over(opened):
    async def case():
        first = record()
        first.id = await opened.call(opened.insert, first.copy())
        waits = []
        for quantity in range(1, 60):
            first.quantity = quantity
            waits.append(opened.submit(opened.save, first.copy()))
        await asyncio.gather(*waits)
        return opened.load(0)[0].quantity

    assert asyncio.run(case()) == 59


# ---- the file's version --------------------------------------------------------------------------
def test_r8_a_file_of_a_newer_release_is_left_alone(tmp_path, capsys):
    path = tmp_path / c.DB_FILENAME
    made = sqlite3.connect(path)
    made.execute(f"PRAGMA user_version = {migrations.LATEST + 1}")
    made.commit()
    made.close()
    with pytest.raises(migrations.SchemaTooNew):
        store.WatchStore(path)
    assert migrate.main(["--status", "--path", str(path)]) == 2
    assert migrate.main(["--path", str(path), "--port", "9"]) == 2
    made = sqlite3.connect(path)
    assert made.execute("PRAGMA user_version").fetchone() == (migrations.LATEST + 1,)
    assert made.execute("SELECT count(*) FROM sqlite_master").fetchone() == (0,)
    made.close()
    assert "newer release" in capsys.readouterr().out


def test_the_deploys_question_changes_nothing_and_the_steps_run_twice(tmp_path, capsys):
    path = tmp_path / "state" / c.DB_FILENAME
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert not path.exists() and "file none" in capsys.readouterr().out
    assert migrate.main(["--path", str(path), "--port", "9"]) == 0
    assert "applied: [1]" in capsys.readouterr().out
    assert migrate.main(["--path", str(path), "--port", "9"]) == 0
    assert "nothing to do" in capsys.readouterr().out
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "pending: none" in capsys.readouterr().out


# ---- the settings --------------------------------------------------------------------------------
def test_s1_no_setting_at_all_is_off_with_this_servers_addresses(tmp_path):
    settings = Settings.from_env({})
    assert (settings.stage, settings.enabled, settings.http_port) == ("off", False, 5587)
    assert settings.state_dir == Path("/var/lib/sudarshan-bracket")
    assert Settings.from_env({"SUDARSHAN_BRACKET": "sandbox"}).stage == "sandbox"


@pytest.mark.parametrize("name", ["OPENALGO_URL", "PROXY_URL", "FEED_URL", "FEED_ZMQ"])
@pytest.mark.parametrize("value", ["http://example.invalid", "ftp://127.0.0.1", "nonsense"])
def test_an_address_off_this_server_is_refused(name, value):
    with pytest.raises(ConfigError, match="on this server"):
        Settings.from_env({f"SUDARSHAN_BRACKET_{name}": value})


def test_a_setting_it_cannot_use_ends_it_with_status_2(tmp_path, monkeypatch, caplog):
    (tmp_path / ".env").write_text("API_KEY_PEPPER = 'abc'\n")
    monkeypatch.setenv("SUDARSHAN_OPENALGO_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("SUDARSHAN_BRACKET_HTTP_PORT", "seventy")
    monkeypatch.setattr(service, "setup_logging", lambda level=None: None)
    assert service.main() == 2
    assert "sudarshan-bracket cannot run" in caplog.text


# ---- what the process loads ----------------------------------------------------------------------
def test_the_service_loads_neither_the_app_nor_its_order_code():
    """The watcher holds no broker token and sends no order: it must not even have the code to."""
    script = (
        "import sys; import sudarshan.bracket.service; "
        "bad = [m for m in sys.modules if m.split('.')[0] in ('flask', 'app', 'extensions', "
        "'blueprints', 'broker', 'restx_api', 'eventlet') or m in ('utils.logging', "
        "'services.place_order_service', 'sudarshan.bracket.sender', 'sudarshan.books')]; "
        "print(sorted(bad))"
    )
    done = subprocess.run([sys.executable, "-c", script], cwd=REPO, capture_output=True, text=True,
                          timeout=60, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})  # fmt: skip
    assert done.stdout.strip() == "[]", done.stdout + done.stderr
