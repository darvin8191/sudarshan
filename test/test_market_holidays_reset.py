"""A calendar correction that fails part-way leaves the calendar as it was (SUDARSHAN M3.7).

upgrade/migrate_market_holidays.py runs on every deploy. It used to delete the
whole calendar and seed it again, and M3.7 made that one transaction, so a
failure after the delete could not leave the years not yet seeded empty: no
holidays, no Muhurat session, every closed day treated as an open one.

Upstream 2.0.3.2 replaced that reset with correct_2026_calendar, which deletes
only rows still exactly as the first 2026 calendar shipped them and adds the
corrected ones. The promise M3.7 made holds for it, and is pinned here: its
deletes and its adds are one transaction, so a failure after the deletes rolls
them back.
"""

from datetime import date

import pytest
from sqlalchemy.orm import Session, scoped_session, sessionmaker

import database.market_calendar_db as mc
from database.engine_factory import create_db_engine


@pytest.fixture
def calendar(tmp_path, monkeypatch):
    """The calendar on its own scratch file, seeded with the current calendar."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'openalgo.db').as_posix()}")
    held = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))
    monkeypatch.setattr(mc, "engine", engine)
    monkeypatch.setattr(mc, "db_session", held)
    # Swapped by hand: monkeypatch reads the old value with getattr, and a
    # query property read on the declarative base itself raises.
    previous_query = mc.Base.__dict__["query"]
    mc.Base.query = held.query_property()
    try:
        mc.Base.metadata.create_all(engine)
        mc.clear_market_calendar_cache()
        mc.seed_holidays_2025()
        mc.seed_holidays_2026()
        yield engine
    finally:
        mc.clear_market_calendar_cache()
        mc.Base.query = previous_query
        held.remove()
        engine.dispose()


def _first_calendar():
    """Turn the seeded calendar into the one the December 2025 release shipped."""
    for day in mc._CORRECTED_DATES:
        for holiday in mc.Holiday.query.filter_by(holiday_date=date.fromisoformat(day)).all():
            mc.HolidayExchange.query.filter_by(holiday_id=holiday.id).delete()
            mc.db_session.delete(holiday)
    for day, (description, kind, closed, opened) in mc._V1_ONLY_ENTRIES.items():
        info = {
            "date": day,
            "description": description,
            "holiday_type": kind,
            "closed": list(closed),
            "open": [{"exchange": e, "start_time": s, "end_time": t} for e, s, t in opened],
        }
        mc._add_holiday(info, int(day[:4]))
    mc.db_session.commit()
    mc.clear_market_calendar_cache()


def _rows(engine):
    """Every holiday and exchange row, ids included, as the tables hold them."""
    with Session(engine) as session:
        holidays = {
            (h.id, h.holiday_date, h.description, h.holiday_type, h.year)
            for h in session.query(mc.Holiday)
        }
        exchanges = {
            (e.id, e.holiday_id, e.exchange_code, e.is_open, e.start_time, e.end_time)
            for e in session.query(mc.HolidayExchange)
        }
    return holidays, exchanges


def _calendar(engine):
    """What the calendar says, without row ids: one entry per holiday."""
    with Session(engine) as session:
        return sorted(
            (
                h.holiday_date,
                h.description,
                h.holiday_type,
                h.year,
                sorted(
                    (e.exchange_code, e.is_open, e.start_time, e.end_time)
                    for e in session.query(mc.HolidayExchange).filter(
                        mc.HolidayExchange.holiday_id == h.id
                    )
                ),
            )
            for h in session.query(mc.Holiday)
        )


def test_a_correction_that_fails_after_its_deletes_leaves_the_calendar_as_it_was(
    calendar, monkeypatch
):
    _first_calendar()
    before = _rows(calendar)
    assert before[0] and before[1]
    seen = {}

    def fails_after_the_deletes(info, year):
        # The deletes have already run, in the transaction the correction holds open.
        seen["first-calendar rows left"] = sum(
            1 for holiday in mc.Holiday.query.all() if mc._is_first_calendar_row(holiday)
        )
        raise RuntimeError("injected failure after the deletes")

    monkeypatch.setattr(mc, "_add_holiday", fails_after_the_deletes)

    assert mc.correct_2026_calendar() is None
    assert seen == {"first-calendar rows left": 0}
    assert _rows(calendar) == before


def test_a_correction_that_succeeds_holds_the_whole_current_calendar(calendar):
    current = _calendar(calendar)
    _first_calendar()
    assert _calendar(calendar) != current
    assert mc.correct_2026_calendar()
    assert _calendar(calendar) == current
