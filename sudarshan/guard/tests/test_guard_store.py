"""The risk database: defaults, whole versions, invalidation after commit, locks, audit (M5.13)."""

from __future__ import annotations

import dataclasses
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

from sudarshan.guard import schema, store
from sudarshan.guard.store import KillSwitchState, RiskSettings, RiskStore
from sudarshan.tests.fdwatch import FdWatch

WAIT = 10
JOIN_S = 120  # generous: a commit's fsync can stall for seconds while the disk is busy


def test_a_new_file_has_every_guard_off_and_the_switch_off(risk_store):
    settings = risk_store.settings()
    assert settings == RiskSettings()
    assert not settings.guards_on
    assert settings.daily_loss_limit is None  # never a figure SUDARSHAN picked
    assert settings.confirm_phrase == "STOP"
    assert risk_store.state() == KillSwitchState()
    assert risk_store.path.exists()


def test_the_columns_default_to_the_values_the_code_uses(tmp_path):
    """The file's own defaults (what the migration writes) equal the dataclass defaults."""
    path = tmp_path / "r.db"
    RiskStore(path).settings()
    db = sqlite3.connect(path)
    try:
        row = db.execute("SELECT * FROM risk_settings WHERE id = 1")
        names = [column[0] for column in row.description]
        values = dict(zip(names, row.fetchone(), strict=True))
    finally:
        db.close()
    for name, default in schema.DEFAULTS.items():
        assert values[name] == default, name
        assert getattr(RiskSettings(), name) == default, name


def test_settings_are_one_immutable_version(risk_store):
    settings = risk_store.settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.band_on = True  # type: ignore[misc]
    saved = risk_store.save_settings("owner", band_on=True, band_opt_pct=25.0)
    assert (saved.band_on, saved.band_opt_pct, saved.updated_by) == (True, 25.0, "owner")
    assert saved.updated_at is not None and saved.updated_at.tzinfo is not None
    assert settings.band_on is False  # the version read before is unchanged
    assert risk_store.settings() == saved


def test_a_name_that_is_not_a_setting_is_refused(risk_store):
    with pytest.raises(ValueError):
        risk_store.save_settings("owner", order_mode="auto")
    with pytest.raises(ValueError):
        risk_store.save_state(analyze_mode=True)


def test_the_kill_switch_round_trips(risk_store):
    since = datetime(2026, 10, 27, 5, 12, 30, tzinfo=UTC)
    saved = risk_store.save_state(
        on=True,
        since=since,
        surface="telegram",
        actor="owner",
        activation_id="ks-1",
        exit_all=True,
        running=True,
        report_json='{"steps": [{"step": "drain", "ok": true}]}',
    )
    assert saved.on and saved.since == since and saved.running and saved.exit_all
    assert saved.report == {"steps": [{"step": "drain", "ok": True}]}
    assert RiskStore(risk_store.path).state() == saved  # as another process reads it


def test_a_read_that_raced_a_write_is_returned_but_never_cached(risk_store):
    """Barrier-synchronised: the read loads the old row, the write commits, then the read ends."""
    risk_store.settings()
    risk_store._cache.clear()
    loaded, resume = threading.Event(), threading.Event()
    original = risk_store._load_settings

    def slow_load():
        version = original()
        loaded.set()
        assert resume.wait(WAIT)
        return version

    risk_store._load_settings = slow_load
    seen = {}
    reader = threading.Thread(target=lambda: seen.setdefault("read", risk_store.settings()))
    reader.start()
    assert loaded.wait(WAIT)
    risk_store._load_settings = original
    risk_store.save_settings("owner", size_on=True)  # commits, then invalidates
    resume.set()
    reader.join(WAIT)
    assert seen["read"].size_on is False  # its own caller gets what it read
    assert risk_store.settings().size_on is True  # but that was never cached


def test_a_day_is_locked_once_and_keeps_its_first_figure(risk_store):
    assert risk_store.day_lock("live", "2026-10-27") is None
    first = risk_store.lock_day("live", "2026-10-27", -4100.0, 4000.0)
    again = risk_store.lock_day("live", "2026-10-27", -5200.0, 4000.0)
    assert again == first and again.figure == -4100.0
    assert risk_store.day_lock("sandbox", "2026-10-27") is None
    assert risk_store.day_lock("live", "2026-10-28") is None


def test_refusals_within_a_minute_share_one_row(risk_store, monkeypatch):
    now = [datetime(2026, 10, 27, 5, 0, tzinfo=UTC)]
    monkeypatch.setattr(store, "utcnow", lambda: now[0])
    for _ in range(3):
        risk_store.audit("order_refused", "first words", merge_key="ks|api|NIFTY")
        now[0] += timedelta(seconds=20)
    risk_store.audit("order_refused", "other symbol", merge_key="ks|api|BANKNIFTY")
    now[0] += timedelta(seconds=61)
    risk_store.audit("order_refused", "a minute on", merge_key="ks|api|NIFTY")
    rows = risk_store.history()
    assert [(row.summary, row.count) for row in rows] == [
        ("a minute on", 1),
        ("other symbol", 1),
        ("first words", 3),
    ]


def test_old_rows_are_pruned_at_most_once_a_day(risk_store, monkeypatch):
    now = [datetime(2025, 3, 31, 5, 0, tzinfo=UTC)]
    monkeypatch.setattr(store, "utcnow", lambda: now[0])
    risk_store.audit("ks_on", "old")
    now[0] = datetime(2026, 10, 27, 5, 0, tzinfo=UTC)
    deletes = []
    original = risk_store._session

    def counting():
        session = original()
        execute = session.execute

        def spy(statement, *args, **kwargs):
            if statement.__class__.__name__ == "Delete":
                deletes.append(statement)
            return execute(statement, *args, **kwargs)

        session.execute = spy
        return session

    monkeypatch.setattr(risk_store, "_session", counting)
    risk_store.audit("ks_off", "new")
    risk_store.audit("ks_on", "newer")
    assert len(deletes) == 1
    assert [row.summary for row in risk_store.history()] == ["newer", "new"]


def _ist(*at) -> datetime:
    return datetime(*at, tzinfo=store.IST)


@pytest.mark.parametrize(
    ("now", "floor"),
    [
        (_ist(2026, 12, 23, 4, 0), _ist(2025, 4, 1)),
        (_ist(2027, 3, 31, 23, 59, 59), _ist(2025, 4, 1)),
        (_ist(2027, 4, 1), _ist(2026, 4, 1)),
        (datetime(2027, 3, 31, 18, 30, tzinfo=UTC), _ist(2026, 4, 1)),  # midnight in India
        (datetime(2027, 3, 31, 18, 29, tzinfo=UTC), _ist(2025, 4, 1)),
        (_ist(2028, 2, 29, 12, 0), _ist(2026, 4, 1)),
        (_ist(2028, 3, 31, 23, 59, 59), _ist(2026, 4, 1)),
        (_ist(2028, 4, 1), _ist(2027, 4, 1)),
    ],
)
def test_the_history_is_kept_for_its_financial_year_and_the_whole_next(now, floor):
    assert store.audit_floor(now) == floor


def _fill(risk_store, monkeypatch, rows) -> None:
    """``(when, kind, words)`` rows, written without the clean-up."""
    monkeypatch.setattr(risk_store, "_prune", lambda now: None)
    for at, kind, said in rows:
        monkeypatch.setattr(store, "utcnow", lambda at=at: at)
        risk_store.audit(kind, said)
    monkeypatch.undo()


def _kept(risk_store) -> list[str]:
    with closing(sqlite3.connect(risk_store.path)) as db:
        return [row[0] for row in db.execute("SELECT summary FROM risk_audit ORDER BY id")]


def test_a_line_goes_when_the_year_after_its_own_is_over(risk_store, monkeypatch):
    """The first year's lines (from November 2026) stay through March 2028; until v0.26.0 each
    went after 90 days, so the records pack of April 2027 would have begun in January."""
    _fill(
        risk_store,
        monkeypatch,
        [
            (_ist(2026, 11, 4, 10, 0), "ks_on", "first year"),
            (_ist(2027, 3, 31, 23, 59), "order_refused", "its last minute"),
            (_ist(2027, 4, 1, 0, 0), "ks_off", "second year"),
        ],
    )
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2028, 3, 31, 23, 58))
    risk_store.audit("settings_changed", "the last day")
    assert _kept(risk_store) == ["first year", "its last minute", "second year", "the last day"]
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2028, 4, 1, 0, 1))
    risk_store.audit("settings_changed", "the new year")
    assert _kept(risk_store) == ["second year", "the last day", "the new year"]


def test_the_records_pack_of_4_april_finds_the_whole_year(risk_store, monkeypatch):
    from sudarshan.journal import risk_ro
    from sudarshan.journal.core.money import to_day

    _fill(
        risk_store,
        monkeypatch,
        [
            (_ist(2026, 11, 4, 10, 0), "ks_on", "November"),
            (_ist(2027, 1, 5, 10, 0), "order_refused", "January"),
            (_ist(2027, 3, 31, 15, 0), "daily_lock", "the last session"),
        ],
    )
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2027, 4, 1, 9, 15))
    risk_store.audit("order_refused", "the new year's first line, which cleans up")
    reader = risk_ro.RiskReader(risk_store.path)
    first, last = to_day(datetime(2026, 4, 1).date()), to_day(datetime(2027, 3, 31).date())
    said = [line["summary"] for line in risk_ro.history(reader, first, last)]
    assert said == ["November", "January", "the last session"]


def test_the_clean_up_goes_a_few_at_a_time_and_lets_others_write_between(risk_store, monkeypatch):
    """250 old lines in batches of 100: three transactions, none deleting more, and another
    writer gets in between two of them."""
    _fill(
        risk_store,
        monkeypatch,
        [(_ist(2024, 5, 2, 10, 0), "order_refused", f"old {n}") for n in range(250)],
    )
    monkeypatch.setattr(store, "PRUNE_BATCH", 100)
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2026, 12, 23, 10, 0))
    left, wrote = [], []

    def between(seconds):
        left.append(len(_kept(risk_store)))
        with closing(sqlite3.connect(risk_store.path, timeout=0)) as db, db:  # nothing is held
            db.execute("UPDATE risk_state SET ks_actor = 'another writer' WHERE id = 1")
        wrote.append(seconds)

    monkeypatch.setattr(store.time, "sleep", between)
    risk_store.audit("ks_on", "now")
    assert left == [151, 51] and wrote == [0, 0]
    assert _kept(risk_store) == ["now"]


def test_a_large_clean_up_is_spread_over_the_lines_that_follow(risk_store, monkeypatch):
    """No order waits behind it: a pass ends after ``PRUNE_BATCHES`` batches and the next line
    written goes on, until none is left; then it rests until the next day."""
    _fill(
        risk_store,
        monkeypatch,
        [(_ist(2024, 5, 2, 10, 0), "order_refused", f"old {n}") for n in range(50)],
    )
    monkeypatch.setattr(store, "PRUNE_BATCH", 10)
    monkeypatch.setattr(store, "PRUNE_BATCHES", 2)
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2026, 12, 23, 10, 0))
    counts = []
    for n in range(4):
        risk_store.audit("ks_on", f"new {n}")
        counts.append(sum(said.startswith("old") for said in _kept(risk_store)))
    assert counts == [30, 10, 0, 0]
    passes = []
    monkeypatch.setattr(risk_store, "_prune_some", lambda now: passes.append(now) or True)
    risk_store.audit("ks_on", "the same day")
    assert passes == []


def test_a_script_that_never_stops_cannot_push_out_the_owners_own_lines(risk_store, monkeypatch):
    """Refused orders are capped, the oldest going first; the kill switch's and the settings'
    lines beside them, older than all of them, stay for their two years."""
    monkeypatch.setattr(store, "AUDIT_MAX_ORDER_ROWS", 20)
    own = [
        (_ist(2026, 11, 4, 10, 0), "ks_on", "on"),
        (_ist(2026, 11, 4, 10, 5), "ks_off", "off"),
        (_ist(2026, 11, 5, 10, 0), "settings_changed", "a limit"),
        (_ist(2026, 11, 6, 10, 0), "daily_lock", "the day locked"),
    ]
    kinds = ("order_refused", "guard_error", "guard_unavailable")
    orders = [(_ist(2026, 12, 1, 10, 0), kinds[n % 3], f"refused {n}") for n in range(30)]
    _fill(risk_store, monkeypatch, own + orders)
    monkeypatch.setattr(store, "AUDIT_MAX_ORDER_ROWS", 20)
    monkeypatch.setattr(store, "utcnow", lambda: _ist(2026, 12, 23, 10, 0))
    risk_store.audit("order_refused", "refused last")
    assert _kept(risk_store) == [
        "on", "off", "a limit", "the day locked",
        *(f"refused {n}" for n in range(11, 30)), "refused last",
    ]  # fmt: skip


def test_a_clean_up_that_breaks_is_tried_again_and_the_line_is_written(risk_store, monkeypatch):
    def broken(now):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(risk_store, "_prune_some", broken)
    risk_store.audit("ks_on", "written")
    assert _kept(risk_store) == ["written"] and risk_store._pruned_on is None


def test_history_is_newest_first_and_bounded(risk_store):
    for n in range(5):
        risk_store.audit("settings_changed", f"change {n}", detail={"n": n})
    rows = risk_store.history(limit=2)
    assert [(row.summary, row.detail) for row in rows] == [
        ("change 4", {"n": 4}),
        ("change 3", {"n": 3}),
    ]
    assert len(risk_store.history(limit=0)) == 1


def test_history_is_in_the_order_things_happened_not_the_order_they_were_written(
    risk_store, monkeypatch
):
    """A kill switch's row is written when its report is saved but stamped with the moment it
    went on (review of v0.6.1, LOW 4): a refusal written during its clear-up happened after it
    and is listed above it."""
    now = [datetime(2026, 10, 27, 5, 10, 30, tzinfo=UTC)]
    monkeypatch.setattr(store, "utcnow", lambda: now[0])
    risk_store.audit("order_refused", "refused at 10:40:30")
    now[0] = datetime(2026, 10, 27, 5, 11, 0, tzinfo=UTC)
    risk_store.audit("ks_on", "on since 10:40:00", at=datetime(2026, 10, 27, 5, 10, tzinfo=UTC))
    assert [row.summary for row in risk_store.history()] == [
        "refused at 10:40:30",
        "on since 10:40:00",
    ]


def test_first_use_from_two_threads_at_once_builds_one_engine(tmp_path):
    fresh = RiskStore(tmp_path / "r.db")
    start = threading.Barrier(4)
    seen, errors = [], []

    def first_use():
        start.wait(WAIT)
        try:
            seen.append(fresh.settings())
        except Exception as exc:  # pragma: no cover - the failure being guarded
            errors.append(exc)

    threads = [threading.Thread(target=first_use) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(JOIN_S)
        assert not thread.is_alive()
    assert not errors and len(seen) == 4
    assert fresh._engine is not None
    fresh.dispose()


def test_a_table_another_creator_makes_between_check_and_create_is_no_failure(
    tmp_path, monkeypatch
):
    """Another first use (a thread here, or a service) makes each table just before this one's
    CREATE reaches it. A check followed by a CREATE then fails on every table, and one retry
    does not cover four; a statement that makes a table only when it is missing never fails.
    (Seen once as "table daily_locks already exists" with four threads at once under load.)"""
    path = tmp_path / "r.db"
    other = create_engine(f"sqlite:///{path}", poolclass=NullPool)
    made = []

    def first_by_the_other(conn, cursor, statement, parameters, context, executemany):
        named = re.match(r"\s*CREATE TABLE (?:IF NOT EXISTS )?(\w+)", statement)
        if named and named.group(1) not in made:
            made.append(named.group(1))
            schema.Base.metadata.tables[named.group(1)].create(other, checkfirst=True)

    real = store.create_db_engine

    def watched(url, **options):
        engine = real(url, **options)
        event.listen(engine, "before_cursor_execute", first_by_the_other)
        return engine

    monkeypatch.setattr(store, "create_db_engine", watched)
    fresh = RiskStore(path)
    try:
        assert fresh.settings() == RiskSettings()
        assert fresh.state() == KillSwitchState()
    finally:
        fresh.dispose()
        other.dispose()
    assert sorted(made) == sorted(schema.Base.metadata.tables)  # it raced every table


def test_many_operations_hold_no_file_open(risk_store):
    """NullPool: each operation opens and closes its own connection (FD hygiene)."""
    risk_store.settings()
    if not os.path.isdir("/proc/self/fd"):
        pytest.skip("needs /proc")
    watch = FdWatch()
    for n in range(100):
        risk_store.save_settings("owner", burst_n=10 + n)
        risk_store.state()
        risk_store.audit("settings_changed", "x", merge_key="k")
    watch.assert_clean()


def test_the_single_row_tables_give_every_not_null_column_a_default():
    from sudarshan.guard import schema

    for name in ("risk_settings", "risk_state"):
        table = schema.Base.metadata.tables[name]
        bare = [c.name for c in table.columns if not c.nullable and c.server_default is None]
        assert bare == [] or bare == ["id"], (name, bare)
