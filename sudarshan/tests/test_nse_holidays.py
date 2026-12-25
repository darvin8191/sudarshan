"""M3.7: NSE's 2027 trading holidays in OpenAlgo's market calendar, and what reads them.

``sudarshan/nse_holidays.py`` holds the list; ``database.market_calendar_db.init_db`` adds it at
every start and ``upgrade/migrate_nse_holidays_2027.py`` on an upgrade. Each test runs on a
throwaway calendar holding what an installed server holds: 2025 and 2026, seeded before the list
came. The day files of the ring (the deploy tool's copy of the same list) are tested in
``sudarshan/ops/tests/test_deploy_calendar.py``; here the two lists are held equal.
"""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import scoped_session, sessionmaker

from sudarshan import nse_holidays

REPO = Path(__file__).resolve().parents[2]
SHIPPED_LIST = REPO / "sudarshan" / "ops" / "deploy" / "nse-calendar.conf"
SCRIPT = Path("upgrade") / "migrate_nse_holidays_2027.py"
#: The circular's ten weekdays, written here by hand and not read from the module.
DAYS = [
    date(2027, 1, 26), date(2027, 3, 10), date(2027, 3, 22), date(2027, 3, 26), date(2027, 4, 14),
    date(2027, 4, 15), date(2027, 4, 19), date(2027, 5, 17), date(2027, 6, 16), date(2027, 10, 29),
]  # fmt: skip
#: Its holidays on a Saturday or a Sunday, which close nothing extra.
WEEKENDS = [
    date(2027, 3, 6), date(2027, 5, 1), date(2027, 8, 15), date(2027, 9, 4), date(2027, 10, 2),
    date(2027, 10, 9), date(2027, 10, 30), date(2027, 11, 14), date(2027, 12, 25),
]  # fmt: skip
CLOSED = ("NSE", "BSE", "NFO", "BFO", "CDS", "BCD")
REPUBLIC_DAY = date(2027, 1, 26)
LAXMI_PUJAN = date(2027, 10, 29)


@pytest.fixture
def calendar(tmp_path, monkeypatch):
    """The calendar as a server installed before the list holds it, on its own scratch file."""
    import database.market_calendar_db as mc
    from database.engine_factory import create_db_engine

    engine = create_db_engine(f"sqlite:///{(tmp_path / 'openalgo.db').as_posix()}")
    held = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
    monkeypatch.setattr(mc, "engine", engine)
    monkeypatch.setattr(mc, "db_session", held)
    # Swapped by hand: monkeypatch reads the old value with getattr, and a query property read on
    # the declarative base itself raises.
    previous_query = mc.Base.__dict__["query"]
    mc.Base.query = held.query_property()
    try:
        mc.Base.metadata.create_all(engine)
        mc.clear_market_calendar_cache()
        mc.seed_holidays_2025()
        mc.seed_holidays_2026()
        yield mc
    finally:
        mc.clear_market_calendar_cache()
        mc.Base.query = previous_query
        held.remove()
        engine.dispose()


def _stored(mc, year: int | None = None) -> list[tuple]:
    """(id, day, words, kind, exchanges) of each stored holiday, or of one year's."""
    mc.db_session.remove()
    rows = mc.Holiday.query.order_by(mc.Holiday.holiday_date, mc.Holiday.id).all()
    return [
        (row.id, row.holiday_date, row.description, row.holiday_type, mc._stored_entry(row)[2:])
        for row in rows
        if year is None or row.holiday_date.year == year
    ]


def _enter(mc, day: date, words: str, **kw) -> None:
    """An entry the owner typed on the Holidays page."""
    entry = {"date": day.isoformat(), "description": words, "closed": ["NSE", "NFO"], "open": []}
    mc._add_holiday({**entry, **kw}, day.year)
    mc.db_session.commit()
    mc.clear_market_calendar_cache()


def _take_out(mc, day: date) -> None:
    """What the Holidays page's Delete does."""
    for row in mc.Holiday.query.filter_by(holiday_date=day).all():
        mc.HolidayExchange.query.filter_by(holiday_id=row.id).delete()
        mc.db_session.delete(row)
    mc.db_session.commit()
    mc.clear_market_calendar_cache()


def _hours(mc, day: date, exchange: str) -> tuple[str, str] | None:
    found = mc.get_effective_session_window(day, exchange)
    return found and tuple(
        datetime.fromtimestamp(found[k] / 1000, mc.IST).strftime("%H:%M")
        for k in ("start_ms", "end_ms")
    )


def _ms(day: date, hour: int, minute: int = 0) -> int:
    from database.market_calendar_db import IST

    return int(IST.localize(datetime(day.year, day.month, day.day, hour, minute)).timestamp()) * 1000


# ---- the list ----------------------------------------------------------------------------------
def test_the_list_is_the_circulars_ten_weekdays():
    listed = [date.fromisoformat(day) for day, _name in nse_holidays.LISTS[2027]]
    assert listed == DAYS == sorted(set(DAYS))
    assert all(day.weekday() < 5 for day in DAYS) and all(day.weekday() >= 5 for day in WEEKENDS)
    for name in (name for _day, name in nse_holidays.LISTS[2027]):
        assert name.isascii() and 0 < len(name) <= 150  # the column's width


def test_the_deploy_tools_list_names_the_same_days_in_the_same_words():
    """The ring reads /etc/sudarshan/nse_holidays.txt and OpenAlgo its own calendar: one list."""
    section, found = None, {}
    for line in SHIPPED_LIST.read_text(encoding="utf-8").splitlines():
        if named := re.fullmatch(r"\[(.+)\]", line):
            section = named[1]
        elif entry := re.fullmatch(r"line (\d{4}-\d\d-\d\d)( \d\d:\d\d-\d\d:\d\d)?  # (.+)", line):
            found.setdefault(section, []).append(entry.groups())
    holidays = [(day, words) for day, _hours, words in found["nse_holidays.txt"]]
    for year, listed in nse_holidays.LISTS.items():
        assert [entry for entry in holidays if entry[0].startswith(f"{year}-")] == list(listed)
    # a session whose hours are not known has no line: one would open a usual day's 09:15
    assert all(hours for _day, hours, _words in found["nse_extra_trading_days.txt"])


# ---- an installed server -----------------------------------------------------------------------
def test_an_installed_server_has_no_2027_until_the_app_starts_on_this_release(calendar):
    """The defect the list repairs: a stored calendar is never seeded again, so 26 January was an
    ordinary trading day."""
    assert _stored(calendar, 2027) == []
    assert _hours(calendar, REPUBLIC_DAY, "NFO") == ("09:15", "15:45")
    before = _stored(calendar)
    calendar.init_db()
    assert [row[1] for row in _stored(calendar, 2027)] == DAYS
    assert _hours(calendar, REPUBLIC_DAY, "NFO") is None
    assert [row for row in _stored(calendar) if row[1].year != 2027] == before
    after = _stored(calendar)
    calendar.init_db()  # every later start
    assert _stored(calendar) == after


@pytest.mark.parametrize("day", DAYS, ids=str)
def test_each_day_closes_cash_derivatives_and_currency_and_leaves_mcx_as_it_was(calendar, day):
    mcx, nco = _hours(calendar, day, "MCX"), _hours(calendar, day, "NCO")
    nse_holidays.add(calendar, 2027)
    for exchange in CLOSED:
        assert _hours(calendar, day, exchange) is None and calendar.is_market_holiday(day, exchange)
    assert _hours(calendar, day, "MCX") == mcx == ("09:00", "23:55")  # its list is not out yet
    assert _hours(calendar, day, "NCO") == nco
    for step in (-1, 1):  # the nearest weekdays that are no holiday trade as usual
        near = day + timedelta(days=step)
        while near.weekday() >= 5 or near in DAYS:
            near += timedelta(days=step)
        assert _hours(calendar, near, "NFO") == ("09:15", "15:45")
        assert _hours(calendar, near, "NSE") == ("09:15", "15:30")


def test_weekend_holidays_are_not_listed_and_stay_closed(calendar):
    nse_holidays.add(calendar, 2027)
    stored = {row[1] for row in _stored(calendar, 2027)}
    for day in WEEKENDS:
        assert day not in stored and _hours(calendar, day, "NSE") is None


def test_laxmi_pujan_is_closed_all_day_until_the_sessions_hours_are_known(calendar):
    """No guess: 2026's guessed 18:00 session was a 14:20 one."""
    nse_holidays.add(calendar, 2027)
    assert calendar.get_special_session(LAXMI_PUJAN, "NSE") is None
    assert calendar.get_market_timings_for_date(LAXMI_PUJAN) == []
    (words,) = [row[2] for row in _stored(calendar, 2027) if row[1] == LAXMI_PUJAN]
    assert words == "Diwali Laxmi Pujan (Muhurat session: hours not announced yet)"


# ---- what the owner typed ----------------------------------------------------------------------
def test_an_entry_the_owner_typed_is_left_as_it_is(calendar):
    """The owner's words for a day, and a Muhurat session entered with its hours."""
    _enter(calendar, REPUBLIC_DAY, "Republic Day (office closed)")
    session = [{"exchange": "NSE", "start_time": _ms(LAXMI_PUJAN, 18, 15),
                "end_time": _ms(LAXMI_PUJAN, 19, 15)}]  # fmt: skip
    _enter(calendar, LAXMI_PUJAN, "Muhurat", holiday_type="SPECIAL_SESSION", closed=[], open=session)
    mine = _stored(calendar, 2027)
    steps = nse_holidays.add(calendar, 2027)
    assert [action for action, _day, _name in steps] == ["own", *["add"] * 8, "own"]
    now = _stored(calendar, 2027)
    assert [row for row in now if row[1] in (REPUBLIC_DAY, LAXMI_PUJAN)] == mine
    assert [row[1] for row in now] == DAYS  # no day twice
    assert _hours(calendar, LAXMI_PUJAN, "NSE") == ("18:15", "19:15")


def test_a_day_the_owner_took_out_stays_out(calendar):
    nse_holidays.add(calendar, 2027)
    _take_out(calendar, date(2027, 6, 16))
    before = _stored(calendar)
    calendar.init_db()
    steps = nse_holidays.add(calendar, 2027)
    assert _stored(calendar) == before
    assert ("removed", "2027-06-16", "Muharram") in steps
    assert [action for action, _day, _name in steps].count("there") == 9


# ---- the seed and a failure --------------------------------------------------------------------
def test_an_empty_calendar_is_left_to_openalgos_seed(calendar):
    """One row in the table would stop the seed, and 2025 and 2026 would never come."""
    for row in _stored(calendar):
        _take_out(calendar, row[1])
    assert nse_holidays.plan(calendar, 2027) is None and nse_holidays.add(calendar, 2027) is None
    assert _stored(calendar) == []
    calendar.init_db()  # a new install: the seed, then this list
    assert {row[1].year for row in _stored(calendar)} == {2025, 2026, 2027}
    assert [row[1] for row in _stored(calendar, 2027)] == DAYS


def test_a_failure_part_way_adds_nothing_and_the_next_start_adds_all(calendar, monkeypatch):
    before, real, done = _stored(calendar), calendar._add_holiday, []

    def fails_at_the_sixth(info, year):
        if len(done) == 5:
            raise RuntimeError("the disk is full")
        done.append(info["date"])
        real(info, year)

    monkeypatch.setattr(calendar, "_add_holiday", fails_at_the_sixth)
    assert nse_holidays.add(calendar, 2027) is None
    assert len(done) == 5 and _stored(calendar) == before
    monkeypatch.setattr(calendar, "_add_holiday", real)
    calendar.init_db()
    assert [row[1] for row in _stored(calendar, 2027)] == DAYS


# ---- the upgrade script ------------------------------------------------------------------------
def _script(db_file: Path, *args: str) -> str:
    """The real script from the project root, as migrate_all.py runs it."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=REPO, env=env,
                          capture_output=True, text=True, timeout=120)  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_the_upgrade_script_looks_adds_once_and_keeps_the_owners_rows(calendar, tmp_path):
    db_file = tmp_path / "openalgo.db"
    _enter(calendar, date(2027, 3, 22), "Holi, my own note")
    before = _stored(calendar)

    looked = _script(db_file, "--status")
    assert "Would add 9 holiday(s)." in looked and "+ 2027-01-26  Republic Day" in looked
    assert "2027-03-22  Holi: has an entry of your own, left as it is" in looked
    assert "MCX's own 2027 list is not published yet" in looked
    assert _stored(calendar) == before

    assert "[OK] Added 9 holiday(s)." in _script(db_file)
    added = _stored(calendar)
    assert [row[1] for row in added if row[1].year == 2027] == DAYS
    assert set(before) <= set(added)

    again = _script(db_file)
    assert "[OK] Nothing to change." in again and "+ 2027" not in again
    assert _stored(calendar) == added


@pytest.mark.parametrize("stored", ["no file", "no tables"])
def test_the_upgrade_script_leaves_a_new_install_to_the_app(tmp_path, stored):
    db_file = tmp_path / "new.db"
    if stored == "no tables":
        db_file.write_bytes(b"")
    said = _script(db_file)
    assert "first start" in said or "next starts" in said
    assert db_file.exists() is (stored == "no tables")
    if db_file.exists():
        with closing(sqlite3.connect(db_file)) as db:
            assert db.execute("SELECT count(*) FROM sqlite_master").fetchone() == (0,)


def test_the_script_runs_with_every_upgrade():
    sys.path.insert(0, str(REPO / "upgrade"))
    try:
        import migrate_all
    finally:
        sys.path.remove(str(REPO / "upgrade"))
    names = [name for name, _what in migrate_all.MIGRATIONS]
    assert names.count(SCRIPT.name) == 1
    assert names.index(SCRIPT.name) > names.index("migrate_market_holidays.py")


# ---- expiries around the holidays --------------------------------------------------------------
def _sessions_from(calendar, day: date) -> tuple[int, ...]:
    from sudarshan.screener import events

    return events.ahead(day, lambda d: _hours(calendar, d, "NFO") is not None, reach=60)


def test_the_january_expiry_is_mondays(calendar):
    """The last Tuesday of January 2027 is Republic Day, so the month's contracts expire on Monday
    25 January. Each helper takes the day from the master and its sessions from the calendar."""
    from sudarshan.screener import events, record
    from sudarshan.watchlists import expiry, sessions

    nse_holidays.add(calendar, 2027)
    monday, tuesday = date(2027, 1, 25), REPUBLIC_DAY
    days = _sessions_from(calendar, date(2027, 1, 21))
    assert days[:5] == (20270121, 20270122, 20270125, 20270127, 20270128)
    # sessions to the expiry; a contract still dated the Tuesday counts to the session before it
    assert events.expiry_days(20270125, days) == events.expiry_days(20270126, days) == 2
    # the month's contract is the Monday's, at least two sessions away from the Thursday before
    listed = [monday, date(2027, 2, 2), date(2027, 2, 9), date(2027, 2, 23)]

    def sessions_to(day: date) -> int:
        return sum(1 for d in days if 20270121 < d <= day.year * 10000 + day.month * 100 + day.day)

    assert record.monthly(listed, date(2027, 1, 21), sessions_to) == monday
    # it stops at 15:30 on the Monday, and the holiday has no session of its own to stop in
    assert sessions.closes([monday.isoformat(), tuesday.isoformat()], "NFO") == {}
    assert expiry.stop_ms(monday, index=True) == _ms(monday, 15, 30)
    assert sessions.market_open("NFO", _ms(monday, 15, 29)) is True
    assert sessions.market_open("NFO", _ms(tuesday, 11)) is False


def test_an_expiry_before_two_holidays_in_a_row(calendar):
    """SENSEX's Thursday 15 April 2027 is Ram Navami and the Wednesday before it is Ambedkar
    Jayanti: the week's last session before them is Tuesday 13 April."""
    from sudarshan.screener import events

    nse_holidays.add(calendar, 2027)
    days = _sessions_from(calendar, date(2027, 4, 12))
    assert days[:5] == (20270412, 20270413, 20270416, 20270420, 20270421)
    assert events.expiry_days(20270415, days) == events.expiry_days(20270413, days) == 1


def test_the_day_line_names_the_holiday_and_the_next_session(calendar, monkeypatch):
    """The phone's status row (``instrument_session.today``): Holiday, its name, and Wednesday."""
    from sudarshan import instrument_session

    nse_holidays.add(calendar, 2027)
    monkeypatch.setattr(instrument_session, "_master_expiries", lambda: None)
    facts = instrument_session.today(_ms(REPUBLIC_DAY, 10))
    assert facts["trading_day"] is False
    assert (facts["note"], facts["occasion"]) == ("Holiday", "Republic Day")
    assert facts["next_open"] == _ms(date(2027, 1, 27), 9, 15)
