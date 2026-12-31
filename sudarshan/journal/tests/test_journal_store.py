"""journal.db (JB1): the file, migrations by user_version, --status, one writer, principals,
versions, request ids and the first-start seeds (design 4.1-4.3)."""

from __future__ import annotations

import ast
import contextlib
import inspect
import re
import socket
import sqlite3
import textwrap
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

import database
from sudarshan.journal import migrate, migrations, store
from sudarshan.journal.store import (
    DB_FILENAME,
    JournalStore,
    NotFound,
    Scope,
    StoreError,
    UnknownPrincipal,
    VersionConflict,
)
from sudarshan.tests.fdwatch import FdWatch

NOW = 1_794_000_000_000
OWNER = Scope.owner()
VIEWER = Scope("viewer")
ALL_STEPS = [number for number, _ in migrations.STEPS]


@pytest.fixture(autouse=True)
def _stop_thread():
    yield
    store.stop()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "state" / DB_FILENAME


@pytest.fixture
def made(path):
    opened = JournalStore(path, now=NOW)
    yield opened
    opened.close()


def raw(path, sql: str, params=()):
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        return conn.execute(sql, params).fetchall()


def snapshot(directory: Path) -> dict:
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in directory.iterdir()}


def _tag(name: str, kind: str = "mistake") -> dict:
    return {"kind": kind, "name": name, "colour": "neutral"}


def _fill(trade_id: str, **more) -> dict:
    return {
        "mode": "live", "day": 20261109, "trade_id": trade_id, "order_id": "o-" + trade_id,
        "exchange": "NFO", "symbol": "NIFTY25NOV2625000CE", "instrument_key": "NSE_FO|1",
        "product": "MIS", "action": "BUY", "qty": 65, "price_u": 1_000_000,
        "value_paise": 650_000, "exch_ts_ms": NOW, "source": "stream_read", **more,
    }  # fmt: skip


# ---- the file and its schema ---------------------------------------------------------------
def test_a_fresh_file_is_private_at_the_latest_version_and_seeded(path, made):
    assert (path.parent.stat().st_mode & 0o777) == 0o700
    assert (path.stat().st_mode & 0o777) == 0o600
    assert raw(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    assert raw(path, "PRAGMA journal_mode") == [("wal",)]
    assert made.applied == ALL_STEPS
    assert made.seeded == {"owner": ["tags", "checklist", "settings"]}
    tags = made.read(OWNER, lambda tx: tx.rows("tag"))
    assert [t["name"] for t in tags] == list(migrations.MISTAKE_TAGS)
    assert {t["kind"] for t in tags} == {"mistake"} and all(t["system"] for t in tags)
    (general,) = made.read(OWNER, lambda tx: tx.rows("playbook"))
    assert general["name"] == "General" and general["rules"] == list(migrations.DEFAULT_CHECKLIST)
    settings = made.read(OWNER, lambda tx: tx.settings())
    assert settings["version"] == 1 and settings["eod_on"] and settings["charges_plan"] == "plus"
    assert settings["capital_base_paise"] is None


def test_running_twice_changes_nothing(path, made):
    made.close()
    again = JournalStore(path, now=NOW + 1)
    assert again.applied == [] and again.seeded == {"owner": []}
    assert again.read(OWNER, lambda tx: tx.count("tag")) == len(migrations.MISTAKE_TAGS)
    assert again.read(OWNER, lambda tx: tx.count("playbook")) == 1
    again.close()


def test_a_populated_copy_forced_back_a_version_is_migrated_without_losing_a_row(path, made):
    made.write(OWNER, lambda tx: tx.insert("fill", _fill("t1"), NOW))
    made.write(OWNER, lambda tx: tx.insert("tag", _tag("Mine"), NOW))
    made.close()
    store.stop()
    before = {t: raw(path, f"SELECT count(*) FROM {t}")[0][0] for t in ("fill", "tag", "playbook")}
    raw(path, "PRAGMA user_version = 0")
    again = JournalStore(path, now=NOW + 1)
    assert again.applied == ALL_STEPS and again.seeded == {"owner": []}
    after = {t: raw(path, f"SELECT count(*) FROM {t}")[0][0] for t in ("fill", "tag", "playbook")}
    assert after == before
    assert raw(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    again.close()


def test_a_later_step_runs_on_a_populated_file_forced_back_to_the_step_before(path, made):
    """A synthetic second step (a column added only when missing) on a file with rows: the rows
    stay and get the column's default; run again, the step finds the column and does nothing."""
    made.write(OWNER, lambda tx: tx.insert("fill", _fill("t1"), NOW))
    made.close()
    store.stop()

    def v2(conn):
        migrations.add_column(conn, "fill", "note", "TEXT NOT NULL DEFAULT ''")

    steps = (*migrations.STEPS, (migrations.LATEST + 1, v2))
    made_engine = store.engine(path)
    try:
        assert migrations.migrate(made_engine, steps) == [migrations.LATEST + 1]
        with made_engine.begin() as conn:
            conn.exec_driver_sql(f"PRAGMA user_version = {migrations.LATEST}")
        assert migrations.migrate(made_engine, steps) == [migrations.LATEST + 1]
    finally:
        made_engine.dispose()
    assert raw(path, "SELECT trade_id, note FROM fill") == [("t1", "")]


def test_a_seed_never_touches_what_the_owner_changed(path, made):
    fomo = made.read(OWNER, lambda tx: tx.rows("tag", name="FOMO"))[0]
    made.write(
        OWNER, lambda tx: tx.change("tag", fomo["id"], 1, {"name": "Fear of missing out"}, NOW)
    )
    last = made.read(OWNER, lambda tx: tx.rows("tag"))[-1]
    made.write(OWNER, lambda tx: tx.remove("tag", last["id"]))
    made.close()
    again = JournalStore(path, now=NOW + 1)
    names = [t["name"] for t in again.read(OWNER, lambda tx: tx.rows("tag"))]
    assert "Fear of missing out" in names and "FOMO" not in names
    assert last["name"] not in names and again.seeded == {"owner": []}
    again.close()


def test_a_file_newer_than_the_code_is_refused_and_left_alone(path, made):
    made.close()
    store.stop()
    raw(path, f"PRAGMA user_version = {migrations.LATEST + 1}")
    before = raw(path, "SELECT count(*) FROM tag")
    with pytest.raises(migrations.SchemaTooNew) as caught:
        JournalStore(path, now=NOW)
    assert str(caught.value) == (
        "Your trade journal was written by a newer release. Install that release again; "
        "nothing was changed."
    )
    assert caught.value.found == migrations.LATEST + 1
    assert raw(path, "PRAGMA user_version") == [(migrations.LATEST + 1,)]
    assert raw(path, "SELECT count(*) FROM tag") == before


def _hold_first(prefix: str, names: set, barrier: threading.Barrier):
    """A cursor hook that holds each named thread at its first statement starting ``prefix``
    for up to half a second, or until all of them have reached theirs: the one holding the write
    lock waits there while the other asks for the lock, which is the race being tested."""
    seen: set = set()

    def hook(conn, cursor, statement, parameters, context, executemany):
        name = threading.current_thread().name
        if name in names and name not in seen and statement.lstrip().startswith(prefix):
            seen.add(name)
            with contextlib.suppress(threading.BrokenBarrierError):
                barrier.wait(timeout=0.5)

    return hook


def _race(*calls):
    results: list = [None] * len(calls)

    def run(n, call):
        try:
            results[n] = call()
        except BaseException as exc:  # noqa: BLE001 - the test reads it
            results[n] = exc

    threads = [
        threading.Thread(target=run, args=(n, call), name=f"race-{n}")
        for n, call in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


def _open(path):
    opened = JournalStore(path, now=NOW)
    try:
        return opened.applied, opened.counts(OWNER)["tag"]
    finally:
        opened.close()


def test_two_openers_of_a_new_file_at_once_both_start(path, monkeypatch):
    """Both reach the first step together: the second waits for the first, then finds it done."""
    monkeypatch.setattr(database, "LOCK_RETRY_BUDGET_S", 3.0)
    hook = _hold_first("CREATE TABLE", {"race-0", "race-1"}, threading.Barrier(2))
    event.listen(Engine, "before_cursor_execute", hook)
    try:
        results = _race(lambda: _open(path), lambda: _open(path))
    finally:
        event.remove(Engine, "before_cursor_execute", hook)
    assert not [r for r in results if isinstance(r, BaseException)], results
    assert sorted(n for r in results for n in r[0]) == ALL_STEPS
    assert raw(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    assert raw(path, "SELECT count(*) FROM tag") == [(len(migrations.MISTAKE_TAGS),)]
    assert raw(path, "SELECT count(*) FROM playbook") == [(1,)]


def test_two_writers_held_at_their_first_write_queue_instead_of_failing(made, monkeypatch):
    monkeypatch.setattr(database, "LOCK_RETRY_BUDGET_S", 3.0)
    hook = _hold_first("INSERT", {"race-0", "race-1"}, threading.Barrier(2))
    event.listen(made.engine, "before_cursor_execute", hook)
    start = time.monotonic()

    def add(name):
        return lambda: made._write_here(OWNER, lambda tx: tx.insert("tag", _tag(name), NOW)["id"])

    try:
        results = _race(add("a"), add("b"))
    finally:
        event.remove(made.engine, "before_cursor_execute", hook)
    assert all(isinstance(r, int) for r in results), results
    assert time.monotonic() - start < 2.5
    assert made.read(OWNER, lambda tx: tx.count("tag")) == len(migrations.MISTAKE_TAGS) + 2


def test_every_call_runs_on_the_one_store_thread_and_stop_shuts_it_down(made):
    names = {
        made.read(OWNER, lambda tx: threading.current_thread().name),
        made.write(OWNER, lambda tx: threading.current_thread().name),
    }
    assert len(names) == 1 and names.pop().startswith(store.THREAD_PREFIX)
    pool = store._pool
    store.stop()
    assert store._pool is None and pool._shutdown  # noqa: SLF001


def test_a_failed_write_leaves_nothing_behind(made):
    def broken(tx):
        tx.insert("tag", _tag("half"), NOW)
        raise RuntimeError("mid-write")

    with pytest.raises(RuntimeError):
        made.write(OWNER, broken)
    assert made.read(OWNER, lambda tx: tx.rows("tag", name="half")) == []


def test_a_record_that_cannot_be_opened_says_so_in_words(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(StoreError) as caught:
        JournalStore(blocker / DB_FILENAME, now=NOW)
    assert str(caught.value) == store.WORDS["opened"]
    assert caught.value.cause and "Error" not in str(caught.value)


def test_the_default_path_follows_the_state_directory(monkeypatch, tmp_path):
    monkeypatch.delenv("SUDARSHAN_JOURNAL_STATE_DIR", raising=False)
    monkeypatch.setenv("STATE_DIRECTORY", f"{tmp_path}:/elsewhere")
    assert store.default_path() == tmp_path / DB_FILENAME
    monkeypatch.setenv("SUDARSHAN_JOURNAL_STATE_DIR", str(tmp_path / "own"))
    assert store.default_path() == tmp_path / "own" / DB_FILENAME
    monkeypatch.delenv("SUDARSHAN_JOURNAL_STATE_DIR")
    monkeypatch.delenv("STATE_DIRECTORY")
    assert store.default_path() == Path("/var/lib/sudarshan-journal") / DB_FILENAME


# ---- migrate --status ------------------------------------------------------------------------
def test_status_of_a_missing_file_makes_nothing(tmp_path, capsys):
    target = tmp_path / "none" / DB_FILENAME
    assert migrate.main(["--status", "--path", str(target)]) == 0
    assert not target.parent.exists()
    out = capsys.readouterr().out
    assert f"version: file none, code {migrations.LATEST}" in out
    assert f"pending: {ALL_STEPS}" in out


def test_status_changes_nothing_in_the_directory(path, made, capsys):
    made.close()
    store.stop()
    before = snapshot(path.parent)
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert snapshot(path.parent) == before
    assert "pending: none" in capsys.readouterr().out


def test_status_of_an_old_file_lists_the_pending_step_and_leaves_it(path, made, capsys):
    made.close()
    store.stop()
    raw(path, "PRAGMA user_version = 0")
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert f"pending: {ALL_STEPS}" in capsys.readouterr().out
    assert raw(path, "PRAGMA user_version") == [(0,)]


def test_step_5_adds_the_recounts_to_a_file_that_holds_trades_and_keeps_them(tmp_path, capsys):
    """A populated file at step 4 (what a v0.11.0 install without this fix would hold): the
    status names step 5 and changes nothing; opening applies it once; what was kept stays."""
    import sqlite3

    where = tmp_path / "old" / store.DB_FILENAME
    where.parent.mkdir()
    engine = store.engine(where)
    try:
        migrations.migrate(engine, migrations.STEPS[:4])
    finally:
        engine.dispose()
    with sqlite3.connect(where) as conn:
        conn.execute(
            "INSERT INTO key_opening (principal, mode, exchange, symbol, product_class, qty, "
            "day, source, read_ms, created_at, updated_at) "
            "VALUES ('owner', 'live', 'NSE', 'ACME', 'carry', 60, 20261109, 'holdings', 1, 1, 1)"
        )
    assert migrate.main(["--status", "--path", str(where)]) == 0
    assert "pending: [5, 6" in capsys.readouterr().out
    assert raw(where, "PRAGMA user_version") == [(4,)]
    assert not raw(where, "SELECT name FROM sqlite_master WHERE name = 'key_recount'")
    opened = JournalStore(where, now=NOW)
    try:
        assert opened.applied[:2] == [5, 6]
        key = ("NSE", "ACME", "carry")
        assert opened.read(OWNER, lambda tx: tx.openings_of("live"))[key]["qty"] == 60
        assert opened.read(OWNER, lambda tx: tx.recounts_of("live")) == {}
        assert opened.write(OWNER, lambda tx: tx.recount_put(
            "live", key, 20261120, 0, "holdings", NOW, NOW)) is True  # fmt: skip
    finally:
        opened.close()
    again = JournalStore(where, now=NOW)  # a second opening runs nothing and loses nothing
    try:
        assert again.applied == []
        assert again.read(OWNER, lambda tx: tx.recounts_of("live")) == {
            ("NSE", "ACME", "carry"): [(20261120, 0)]}  # fmt: skip
    finally:
        again.close()
        store.stop()


def _at_step(where: Path, upto: int) -> None:
    where.parent.mkdir(parents=True)
    engine = store.engine(where)
    try:
        migrations.migrate(engine, migrations.STEPS[:upto])
    finally:
        engine.dispose()


CHARGES_ROWS = (
    # segment, from, to, total, what step 6 must call it
    ("FO", 20260401, 20270331, 123456, "ytd"),  # the year-so-far row the catch-up kept
    ("EQ", 20260401, 20270331, 2222, "ytd"),
    ("FO", 20261109, 20261109, 15320, "day"),
    ("FO", 20261001, 20261031, 99900, "month"),
    ("EQ", 20240201, 20240229, 100, "month"),  # a leap February, whole
    ("EQ", 20250201, 20250228, 100, "month"),
    ("EQ", 20240201, 20240228, 100, "ytd"),  # not the whole of it
    ("EQ", 20261002, 20261031, 100, "ytd"),
)


def _populate_step_5(where: Path) -> None:
    """What a v0.11.0 install holds: a closed trade, its fills, and charges rows of each kind."""
    with contextlib.closing(sqlite3.connect(where)) as conn, conn:
        for segment, start, end, total, _ in CHARGES_ROWS:
            conn.execute(
                "INSERT INTO upstox_charges (principal, segment, financial_year, period_from, "
                "period_to, total_paise, brokerage_paise, read_at, created_at, updated_at) "
                "VALUES ('owner', ?, 2026, ?, ?, ?, 6000, 5, 5, 5)",
                (segment, start, end, total),
            )
        conn.execute(
            "INSERT INTO round_trip (principal, mode, exchange, symbol, product, product_class, "
            "side, qty_max, entry_qty, exit_qty, entry_value_u, exit_value_u, entry_avg_u, "
            "opened_ms, open_day, status, gross_paise, charges_est_paise, net_paise, created_at, "
            "updated_at) VALUES ('owner', 'live', 'NFO', 'NIFTY25NOV2625000CE', 'MIS', "
            "'intraday', 'long', 65, 65, 65, 65000000, 73125000, 1000000, 1, 20261109, 'closed', "
            "81250, 8779, 72471, 1, 1)"
        )


def _order_lookup(where: Path) -> str | None:
    """The index SQLite uses for the query ``Tx.charges_orders_of`` makes, with the order id
    among the columns it searches by; None when it only narrows to the owner and the mode."""
    for row in raw(where, "EXPLAIN QUERY PLAN SELECT * FROM charges_order WHERE "
                          "principal = 'owner' AND mode = 'live' AND order_id IN ('a', 'b')"):  # fmt: skip
        detail = str(row[-1])
        if "order_id" in detail and " INDEX " in detail:
            return detail.split(" INDEX ")[1].split(" ")[0]
    return None


def test_step_6_on_a_populated_step_5_file(tmp_path, capsys):
    """journal.db step 6 (P7 J1) on what a v0.11.0 install holds: ``--status`` names the step
    and changes nothing; opening applies it once; each charges row is called by what it says
    itself, never one default; the trade and every figure of it stay; a second run does nothing."""
    where = tmp_path / "old" / store.DB_FILENAME
    _at_step(where, 5)
    _populate_step_5(where)
    before = snapshot(where.parent)
    assert migrate.main(["--status", "--path", str(where)]) == 0
    said = capsys.readouterr().out
    assert "version: file 5, code" in said and "pending: [6" in said
    assert snapshot(where.parent) == before and raw(where, "PRAGMA user_version") == [(5,)]
    assert "basis" not in {r[1] for r in raw(where, "PRAGMA table_info(upstox_charges)")}

    opened = JournalStore(where, now=NOW)
    try:
        assert opened.applied[0] == 6
        got = raw(where, "SELECT segment, period_from, period_to, total_paise, basis, "
                         "sebi_paise, dp_paise, brokerage_paise FROM upstox_charges")  # fmt: skip
        assert sorted(got) == sorted(
            (seg, a, b, total, basis, None, None, 6000) for seg, a, b, total, basis in CHARGES_ROWS
        )
        assert len({basis for *_, basis in CHARGES_ROWS}) == 3  # mutation: one default for all
        trip = opened.read(OWNER, lambda tx: tx.rows("round_trip"))[0]
        assert (trip["net_paise"], trip["charges_est_paise"], trip["version"]) == (72471, 8779, 1)
        assert trip["charges_actual_paise"] is None and trip["charges_actual_basis"] is None
        assert trip["charges_actual_parts"] is None
        assert raw(where, "SELECT count(*) FROM charges_order") == [(0,)]
        cols = {r[1] for r in raw(where, "PRAGMA table_info(charges_order)")}
        assert {"principal", "created_at", "updated_at"} <= cols
        # Review L2: an order's share is looked up by order id alone; the step makes its index.
        assert _order_lookup(where) == "charges_order_order"
    finally:
        opened.close()
    again = JournalStore(where, now=NOW)
    try:
        assert again.applied == []
    finally:
        again.close()
        store.stop()
    # Forced back and run again on the migrated file: nothing is added twice, nothing rewritten.
    raw(where, "UPDATE upstox_charges SET basis = 'month' WHERE period_from = 20261109")
    raw(where, "PRAGMA user_version = 5")
    third = JournalStore(where, now=NOW)
    try:
        assert third.applied[0] == 6
        assert raw(where, "SELECT basis FROM upstox_charges WHERE period_from = 20261109") == [
            ("month",)
        ]
        assert raw(where, "SELECT count(*) FROM upstox_charges") == [(len(CHARGES_ROWS),)]
        assert _order_lookup(where) == "charges_order_order"
        assert raw(where, "SELECT count(*) FROM sqlite_master WHERE type = 'index' AND "
                          "name = 'charges_order_order'") == [(1,)]  # fmt: skip
    finally:
        third.close()
        store.stop()


def test_step_6_that_fails_part_way_leaves_the_file_at_step_5(tmp_path):
    where = tmp_path / "old" / store.DB_FILENAME
    _at_step(where, 5)
    _populate_step_5(where)

    def broken(conn):
        migrations._v6(conn)
        raise RuntimeError("stopped after the step's last statement")

    engine = store.engine(where)
    try:
        with pytest.raises(RuntimeError):
            migrations.migrate(engine, (*migrations.STEPS[:5], (6, broken)))
    finally:
        engine.dispose()
    assert raw(where, "PRAGMA user_version") == [(5,)]
    assert not raw(where, "SELECT name FROM sqlite_master WHERE name = 'charges_order'")
    assert "basis" not in {r[1] for r in raw(where, "PRAGMA table_info(upstox_charges)")}
    assert "charges_actual_basis" not in {r[1] for r in raw(where, "PRAGMA table_info(round_trip)")}


def test_a_charges_row_written_after_step_6_says_its_own_basis(made):
    row = {"segment": "FO", "financial_year": 2026, "period_from": 20261109,
           "period_to": 20261109, "total_paise": 100, "read_at": NOW}  # fmt: skip
    made.write(OWNER, lambda tx: tx.upstox_charges_put(row, NOW))
    made.write(OWNER, lambda tx: tx.upstox_charges_put(
        {**row, "period_from": 20260401, "period_to": 20270331}, NOW))  # fmt: skip
    got = made.read(OWNER, lambda tx: tx.rows("upstox_charges", order="period_from"))
    assert [r["basis"] for r in got] == ["ytd", "day"]


def test_status_of_a_newer_file_says_so_in_the_owners_words(path, made, capsys):
    made.close()
    store.stop()
    raw(path, f"PRAGMA user_version = {migrations.LATEST + 3}")
    assert migrate.main(["--status", "--path", str(path)]) == 2
    assert migrations.SchemaTooNew.WORDS in capsys.readouterr().out


def test_the_read_only_engine_cannot_write(path, made):
    made.close()
    store.stop()
    engine = store.open_read_only(path)
    try:
        with pytest.raises(Exception), engine.begin() as conn:  # noqa: B017 - any refusal
            conn.exec_driver_sql("INSERT INTO job_run VALUES ('x', 1, 'ok', NULL, 1)")
    finally:
        engine.dispose()
    assert raw(path, "SELECT count(*) FROM job_run") == [(0,)]


def test_applying_migrates_and_refuses_while_the_service_holds_its_port(path, capsys):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        port = held.getsockname()[1]
        assert migrate.main(["--path", str(path), "--port", str(port)]) == 2
        assert not path.exists()
    assert "stop it first" in capsys.readouterr().out
    assert migrate.main(["--path", str(path), "--port", "1"]) == 0
    assert raw(path, "PRAGMA user_version") == [(migrations.LATEST,)]


# ---- principal -------------------------------------------------------------------------------
#: Upkeep, not readers: they touch no one's rows.
UPKEEP = {"close"}


def test_every_public_method_takes_the_scope_first():
    for name, method in inspect.getmembers(JournalStore, inspect.isfunction):
        if name.startswith("_") or name in UPKEEP:
            continue
        assert list(inspect.signature(method).parameters)[:2] == ["self", "scope"], name


def unfiltered(source: str) -> tuple[list[str], int]:
    """The methods in ``source`` that query an owner table without the principal filter, and
    how many methods were checked."""
    bad, checked = [], 0
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("__"):
            continue
        calls = {
            n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            for n in ast.walk(node)
            if isinstance(n, ast.Call)
        }
        if not calls & {"select", "update", "delete", "insert"}:
            continue
        text = ast.unparse(node)
        if any(f"_t('{table}')" in text for table in migrations.SHARED_TABLES):
            if "principal" in text or "_mine(" in text:
                bad.append(node.name)  # the job log belongs to no one
            continue
        checked += 1
        if "_mine(" not in text and "self.who" not in text:
            bad.append(node.name)
    return bad, checked


def test_every_query_of_a_transaction_filters_by_principal():
    """Each Tx method that reads or writes a table does it through ``_mine`` (or names the
    principal itself when it inserts); the job log alone belongs to no one. A new method that
    forgets fails here (mutation target 25)."""
    bad, checked = unfiltered(textwrap.dedent(inspect.getsource(store.Tx)))
    assert bad == [] and checked >= 8


def test_the_principal_check_is_real():
    """Mutation target 25: a Tx method that forgets the filter is caught."""
    leaky = (
        "class Leaky(Tx):\n"
        "    def everyone(self):\n"
        "        t = self._t('fill')\n"
        "        return self.conn.execute(select(t)).all()\n"
    )
    assert unfiltered(leaky) == (["everyone"], 1)


def test_the_store_refuses_anyone_it_was_not_opened_for(made):
    with pytest.raises(UnknownPrincipal):
        made.counts(VIEWER)
    with pytest.raises(UnknownPrincipal):
        made.write(VIEWER, lambda tx: tx.insert("tag", _tag("x"), NOW))


def test_one_principal_never_reads_or_changes_anothers_rows(path):
    both = JournalStore(path, principals=("owner", "viewer"), now=NOW)
    mine = both.write(OWNER, lambda tx: tx.insert("tag", _tag("Mine"), NOW))
    theirs = both.write(VIEWER, lambda tx: tx.insert("tag", _tag("Theirs"), NOW))
    assert both.seeded["viewer"] == ["tags", "checklist", "settings"]  # each has their own
    names = lambda scope: [r["name"] for r in both.read(scope, lambda tx: tx.rows("tag"))]  # noqa: E731
    assert "Mine" in names(OWNER) and "Theirs" not in names(OWNER)
    assert "Theirs" in names(VIEWER) and "Mine" not in names(VIEWER)
    assert both.read(OWNER, lambda tx: tx.get("tag", theirs["id"])) is None
    with pytest.raises(NotFound):
        both.write(OWNER, lambda tx: tx.change("tag", theirs["id"], 1, {"name": "taken"}, NOW))
    assert not both.write(OWNER, lambda tx: tx.remove("tag", theirs["id"]))
    assert not both.write(OWNER, lambda tx: tx.touch("tag", theirs["id"], {"name": "x"}, NOW))
    assert both.read(VIEWER, lambda tx: tx.get("tag", theirs["id"]))["name"] == "Theirs"
    assert both.read(OWNER, lambda tx: tx.get("tag", mine["id"]))["name"] == "Mine"
    both.write(VIEWER, lambda tx: tx.settings_save({"eod_on": False}, 1, NOW))
    assert both.read(OWNER, lambda tx: tx.settings())["eod_on"] is True
    both.close()


def test_every_owner_table_has_a_principal_and_stamps():
    sql = " ".join(migrations.V1)
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n    \)", sql, re.S)
    assert len(tables) == 14
    for table, body in tables:
        if table in migrations.SHARED_TABLES:
            assert "principal" not in body, table
            continue
        assert "principal TEXT NOT NULL" in body, table
        assert "created_at INTEGER NOT NULL" in body and "updated_at" in body, table
    versioned = {t for t, body in tables if "version INTEGER NOT NULL DEFAULT 1" in body}
    assert versioned == store.VERSIONED


def test_no_broker_latency_and_prices_are_price_u():
    """Y29: latency.db keeps no broker answer, so the column is not made. Y31: every price is
    price_u (rupees x 10^4); a column named for a price in paise would lose currency ticks."""
    sql = " ".join(migrations.V1)
    assert "broker_latency" not in sql
    assert not re.search(r"\b\w*(price|avg)\w*_paise\b", sql)
    assert "price_u INTEGER" in sql and "entry_avg_u" in sql


# ---- versions and retried creates ----------------------------------------------------------
def test_a_change_from_a_stale_version_writes_nothing(made):
    row = made.write(OWNER, lambda tx: tx.insert("tag", _tag("T"), NOW))
    made.write(OWNER, lambda tx: tx.change("tag", row["id"], 1, {"name": "T2"}, NOW))
    with pytest.raises(VersionConflict) as caught:
        made.write(OWNER, lambda tx: tx.change("tag", row["id"], 1, {"name": "T3"}, NOW))
    assert str(caught.value) == store.WORDS["version_conflict"]
    after = made.read(OWNER, lambda tx: tx.get("tag", row["id"]))
    assert after["name"] == "T2" and after["version"] == 2


def test_the_service_touch_moves_no_version(made):
    row = made.write(OWNER, lambda tx: tx.insert("tag", _tag("T"), NOW))
    assert made.write(OWNER, lambda tx: tx.touch("tag", row["id"], {"colour": "info"}, NOW))
    after = made.read(OWNER, lambda tx: tx.get("tag", row["id"]))
    assert after["colour"] == "info" and after["version"] == 1


def test_a_retried_create_is_found_by_its_request_id(made):
    row = made.write(OWNER, lambda tx: tx.insert("tag", _tag("T"), NOW, request_id="r-1"))
    assert made.read(OWNER, lambda tx: tx.by_request("tag", "r-1")) == row
    assert "request_id" not in row and "principal" not in row
    with pytest.raises(StoreError):  # the unique index is the net under the check
        made.write(OWNER, lambda tx: tx.insert("tag", _tag("T9"), NOW, request_id="r-1"))


def test_a_trade_id_seen_twice_is_one_fill(made):
    """Mutation target 22: the unique index refuses a second row for the same trade."""
    made.write(OWNER, lambda tx: tx.insert("fill", _fill("t1"), NOW))
    with pytest.raises(StoreError):
        made.write(OWNER, lambda tx: tx.insert("fill", _fill("t1", source="close_reconcile"), NOW))
    made.write(OWNER, lambda tx: tx.insert("fill", _fill("t1", mode="sandbox"), NOW))
    assert made.read(OWNER, lambda tx: tx.count("fill")) == 2


def test_a_tag_name_is_unique_whatever_its_case(made):
    made.write(OWNER, lambda tx: tx.insert("tag", _tag("Mine"), NOW))
    with pytest.raises(StoreError):
        made.write(OWNER, lambda tx: tx.insert("tag", _tag("MINE"), NOW))
    made.write(OWNER, lambda tx: tx.insert("tag", _tag("Mine", kind="label"), NOW))


def test_a_reports_file_never_leaves_in_a_row(made):
    def put(tx):
        return tx.insert(
            "report",
            {"kind": "eod", "period_key": "20261109", "built_ms": NOW, "text": "x",
             "file_bytes": b"%PDF-1.4"},
            NOW,
        )  # fmt: skip

    row = made.write(OWNER, put)
    assert "file_bytes" not in row and row["rows"] == {} and row["delivery"] == []


# ---- the settings document -----------------------------------------------------------------
def test_settings_save_from_their_version_only(made):
    first = made.read(OWNER, lambda tx: tx.settings())
    saved = made.write(
        OWNER, lambda tx: tx.settings_save({"capital_base_paise": 50_000_000}, 1, NOW)
    )
    assert saved["capital_base_paise"] == 50_000_000 and saved["version"] == 2
    assert saved["brief_on"] == first["brief_on"]
    with pytest.raises(VersionConflict):
        made.write(OWNER, lambda tx: tx.settings_save({"eod_on": False}, 1, NOW))
    assert made.read(OWNER, lambda tx: tx.settings())["eod_on"] is True


# ---- the job log -----------------------------------------------------------------------------
def test_the_job_log_keeps_one_row_per_job_and_day(made):
    made.write(OWNER, lambda tx: tx.job_put("eod", 20261109, "failed", "not read", NOW))
    made.write(OWNER, lambda tx: tx.job_put("eod", 20261109, "ok", None, NOW + 1))
    made.write(OWNER, lambda tx: tx.job_put("eod", 20251001, "ok", None, NOW))
    row = made.read(OWNER, lambda tx: tx.job_get("eod", 20261109))
    assert (row["status"], row["at"]) == ("ok", NOW + 1)
    assert made.write(OWNER, lambda tx: tx.job_forget(20260101)) == 1
    assert [r["day"] for r in made.read(OWNER, lambda tx: tx.job_runs())] == [20261109]


# ---- descriptors -----------------------------------------------------------------------------
def test_opening_using_and_closing_leaks_no_descriptors(path):
    JournalStore(path, now=NOW).close()  # warm: the thread, imports, the file itself
    watch = FdWatch()
    for _ in range(15):
        opened = JournalStore(path, now=NOW)
        opened.write(OWNER, lambda tx: tx.rows("tag"))
        opened.read(OWNER, lambda tx: tx.count("fill"))
        opened.close()
        migrate.file_version(path)
    watch.assert_clean()
    store.stop()
    assert not [t for t in threading.enumerate() if t.name.startswith(store.THREAD_PREFIX)]


# ---- step 7 (N12.2): the day's P&L by the minute ----------------------------------------------
MINUTE = {"minute": 631, "pnl_paise": -19_500, "open_trades": 1, "complete": False,
          "high_paise": 26_000, "high_ms": 5, "low_paise": -19_500, "low_ms": 9}  # fmt: skip


def _step_7_tables(where: Path) -> dict:
    return {
        name: {r[1] for r in raw(where, f"PRAGMA table_info({name})")}
        for name in ("day_minute", "day_base")
    }


def test_step_7_on_an_empty_file_twice(path, made):
    """A new file gets both tables with their owner columns; opening it again runs nothing."""
    assert 7 in made.applied and migrations.LATEST >= 7
    tables = _step_7_tables(path)
    for columns in tables.values():
        assert {"principal", "mode", "day", "created_at", "updated_at"} <= columns
    again = JournalStore(path, now=NOW)
    try:
        assert again.applied == [] and _step_7_tables(path) == tables
    finally:
        again.close()


def test_step_7_on_a_populated_step_6_file_and_forced_back(tmp_path, capsys):
    """What a v0.22.0 install holds: ``--status`` names the step and changes nothing; opening
    applies it once and every trade stays; forced back to 6 with rows in the new tables, the
    step runs again and neither loses nor doubles a row."""
    where = tmp_path / "old" / store.DB_FILENAME
    _at_step(where, 5)
    _populate_step_5(where)
    engine = store.engine(where)
    try:
        migrations.migrate(engine, migrations.STEPS[:6])
    finally:
        engine.dispose()
    before = snapshot(where.parent)
    trips = raw(where, "SELECT * FROM round_trip")
    assert trips and migrate.main(["--status", "--path", str(where)]) == 0
    assert "pending: [7" in capsys.readouterr().out
    assert snapshot(where.parent) == before and raw(where, "PRAGMA user_version") == [(6,)]
    assert not raw(where, "SELECT name FROM sqlite_master WHERE name = 'day_minute'")

    opened = JournalStore(where, now=NOW)
    try:
        assert opened.applied == [n for n, _ in migrations.STEPS if n > 6]  # 7 and every later one
        # a later step may add columns, after the ones already there
        kept = [row[: len(trips[0])] for row in raw(where, "SELECT * FROM round_trip")]
        assert kept == trips
        opened.write(OWNER, lambda tx: tx.day_minute_put("live", 20261109, MINUTE, NOW))
        opened.write(OWNER, lambda tx: tx.day_bases_put("live", 20261109, {"NSE_FO|1": 7}, NOW))
    finally:
        opened.close()
        store.stop()
    raw(where, "PRAGMA user_version = 6")
    again = JournalStore(where, now=NOW)
    try:
        assert again.applied == [n for n, _ in migrations.STEPS if n > 6]
        assert again.read(OWNER, lambda tx: tx.day_minutes("live", 20261109)) == [
            {"mode": "live", "day": 20261109, **MINUTE, "created_at": NOW, "updated_at": NOW}
        ]
        assert again.read(OWNER, lambda tx: tx.day_bases("live", 20261109)) == {"NSE_FO|1": 7}
        # a later step may add columns, after the ones already there
        kept = [row[: len(trips[0])] for row in raw(where, "SELECT * FROM round_trip")]
        assert kept == trips
    finally:
        again.close()
        store.stop()


def test_a_minute_written_twice_is_one_row_and_a_previous_close_keeps_its_first(made):
    made.write(OWNER, lambda tx: tx.day_minute_put("live", 20261109, MINUTE, NOW))
    made.write(OWNER, lambda tx: tx.day_minute_put(
        "live", 20261109, {**MINUTE, "pnl_paise": 5, "complete": True}, NOW + 1))  # fmt: skip
    (row,) = made.read(OWNER, lambda tx: tx.day_minutes("live", 20261109))
    assert (row["pnl_paise"], row["complete"]) == (5, True)
    made.write(OWNER, lambda tx: tx.day_bases_put("live", 20261109, {"K": 100}, NOW))
    made.write(OWNER, lambda tx: tx.day_bases_put("live", 20261109, {"K": 999, "L": 3}, NOW))
    assert made.read(OWNER, lambda tx: tx.day_bases("live", 20261109)) == {"K": 100, "L": 3}
    assert made.read(OWNER, lambda tx: tx.day_minutes("sandbox", 20261109)) == []


def test_another_principal_never_reads_the_owners_day(path):
    both = JournalStore(path, principals=("owner", "viewer"), now=NOW)
    try:
        both.write(OWNER, lambda tx: tx.day_minute_put("live", 20261109, MINUTE, NOW))
        both.write(OWNER, lambda tx: tx.day_bases_put("live", 20261109, {"K": 100}, NOW))
        assert both.read(VIEWER, lambda tx: tx.day_minutes("live", 20261109)) == []
        assert both.read(VIEWER, lambda tx: tx.day_bases("live", 20261109)) == {}
        assert both.write(VIEWER, lambda tx: tx.day_minutes_forget(99999999)) == 0
        assert len(both.read(OWNER, lambda tx: tx.day_minutes("live", 20261109))) == 1
    finally:
        both.close()


#: Trades of every kind a v0.25.0 install holds, and what step 9 must say of each: the units held
#: before the journal, and the day an expired one ended at its contract's expiry.
STEP_8_TRIPS = (
    # symbol, status, qty_max, entry_qty, exit_qty, closed_ms, close_day -> held_qty, expired_day
    ("CLOSED", "closed", 65, 65, 65, 9, 20261109, 0, None),
    ("RUNNING", "open", 65, 65, 0, None, None, 0, None),
    ("AT-EXPIRY", "expired", 65, 65, 0, None, 20261118, 0, 20261118),
    ("SOLD-ONLY", "unmatched", 10, 0, 10, 9, 20261110, 10, None),  # opened before, sold whole
    ("ADDED-TO", "unmatched", 90, 25, 90, 9, 20261110, 65, None),  # 25 more bought, all sold
    ("HALF-SOLD", "unmatched", 65, 0, 25, None, None, 65, None),  # still running
    ("NOT-SEEN-CLOSED", "unmatched", 10, 10, 0, 9, 20261120, 0, None),  # opened in sight
)


def test_step_9_says_what_each_kept_trade_held_and_how_it_ended(tmp_path, capsys):
    """journal.db at step 8 with a trade of every kind: ``--status`` changes nothing, the new
    columns are filled from what each row itself says, no figure moves, and no trade has a
    settlement value nobody found. Forced back to 8, the step runs again and what the owner has
    typed since stays."""
    where = tmp_path / "old" / store.DB_FILENAME
    _at_step(where, 8)
    with contextlib.closing(sqlite3.connect(where)) as conn, conn:
        for n, (symbol, status, most, entry, out, closed_ms, close_day, *_) in enumerate(
            STEP_8_TRIPS
        ):
            conn.execute(
                "INSERT INTO round_trip (principal, mode, exchange, symbol, product, "
                "product_class, side, qty_max, entry_qty, exit_qty, entry_value_u, exit_value_u, "
                "entry_avg_u, opened_ms, closed_ms, open_day, close_day, status, net_paise, "
                "created_at, updated_at) VALUES ('owner', 'live', 'NFO', ?, 'NRML', 'carry', "
                "'long', ?, ?, ?, 0, 0, 0, ?, ?, 20261109, ?, ?, ?, 1, 1)",
                (symbol, most, entry, out, n + 1, closed_ms, close_day, status,
                 72_471 if status == "closed" else None),
            )  # fmt: skip
    before, kept = snapshot(where.parent), raw(where, "SELECT * FROM round_trip")
    assert migrate.main(["--status", "--path", str(where)]) == 0
    assert "pending: [9" in capsys.readouterr().out and snapshot(where.parent) == before
    said = "SELECT symbol, held_qty, expired_day FROM round_trip ORDER BY id"
    want = [(row[0], row[7], row[8]) for row in STEP_8_TRIPS]
    opened = JournalStore(where, now=NOW)
    try:
        assert opened.applied == [n for n, _ in migrations.STEPS if n > 8]
        assert raw(where, said) == want
        # step 12 left the trades with no closing instant to be paired again, once (AT-EXPIRY
        # and HALF-SOLD, test_journal_expiry.py); step 13 (E95) leaves every instrument that has
        # a trade, each from its first one
        assert raw(where, "SELECT symbol, from_ms FROM replay_due ORDER BY symbol") == [
            ("ADDED-TO", 5), ("AT-EXPIRY", 3), ("CLOSED", 1), ("HALF-SOLD", 6),
            ("NOT-SEEN-CLOSED", 7), ("RUNNING", 2), ("SOLD-ONLY", 4)]  # fmt: skip
        assert [row[: len(kept[0])] for row in raw(where, "SELECT * FROM round_trip")] == kept
        assert raw(where, "SELECT DISTINCT settle_u, settle_source, settle_estimated, own_open_u "
                          "FROM round_trip") == [(None, None, 0, None)]  # fmt: skip
        opened.write(OWNER, lambda tx: tx.settlement_put(
            "NFO", "NIFTY", 20261118, "owner", 258_734_000, NOW))  # fmt: skip
        opened.write(OWNER, lambda tx: tx.touch("round_trip", 4, {"own_open_u": 984_000}, NOW))
    finally:
        opened.close()
        store.stop()
    raw(where, "PRAGMA user_version = 8")
    again = JournalStore(where, now=NOW)
    try:
        assert again.applied == [n for n, _ in migrations.STEPS if n > 8]
        assert raw(where, said) == want
        found = again.read(OWNER, lambda tx: tx.settlements_of("NFO", "NIFTY", 20261118))
        assert found["owner"]["level_u"] == 258_734_000
        assert again.read(OWNER, lambda tx: tx.get("round_trip", 4))["own_open_u"] == 984_000
    finally:
        again.close()
        store.stop()
