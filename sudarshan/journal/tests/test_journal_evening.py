"""The evening read's correction (v0.25.0): the 22:00 catch-up read today's trades once more and
recorded a fill the day's figures had not counted, but rewrote neither the close nor the day
report (v0250-server's "left open"). The read now works out again the close's figures that follow
from the fills (counts, charges, realised when the positions were not read), as the close check
does, and rewrites the day report in the same write, saying it was corrected and when. A report
already announced whose figures changed is sent once more, as a correction; never twice for the
same correction and never when no figure changed.

Review 2 (M1): it decided from what that one read found new, so a fill another read recorded
after 16:05 (the read after a fill, Check now, a restart), or this read before a stop, left the
day at the 16:05 figures. It decides from the figures now, and counts the fills recorded after
the close check. (L1): a correction left due is announced by any later catch-up, not only one of
the same day. Against fakes on 127.0.0.1; values synthetic."""

from __future__ import annotations

import json
import sqlite3

import pytest
from journal_fakes import trade_row
from test_journal_capture import DAY, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_capture import rig as rig  # noqa: F401  (a fixture)
from test_journal_jobs import answer_positions, live_rows, position, record
from test_journal_reports import close_the_day, day_fills_estimate, kept, spool

from sudarshan.journal import migrations, reports, store
from sudarshan.journal.core import words
from sudarshan.journal.jobs import catchup, check, day
from sudarshan.journal.schedule import JobFailed
from sudarshan.journal.store import JournalStore, Scope

OWNER = Scope.owner()
CHECK = ist_ms(DAY, "16:05:00")
EVENING = ist_ms(DAY, "22:00:00")
LATER = ist_ms(DAY, "22:15:00")
NOTHING = {"state": "ok", "read_at": 1, "note": None, "total_pages": 1, "total_records": 0,
           "rows": []}  # fmt: skip


def closed(rig):
    return rig.svc.store.read(OWNER, lambda tx: tx.day_close_get("live", DAY))


def checked(rig, rows):
    """The close check at 16:05, which saw ``rows`` only."""
    rig.answer_trades(rows)
    rig.now = CHECK
    scenario(rig, lambda: check.check_day(rig.svc, DAY, rig.now, False))


def evening(rig, rows, at=EVENING):
    """The 22:00 catch-up, Upstox listing ``rows`` for today; nothing in the history to fill."""
    rig.answer_trades(rows)
    rig.portfolio.answers["historical_trades"] = NOTHING
    rig.portfolio.answers["pnl_report"] = {"state": "ok", "read_at": 1, "rows": [],
                                           "page_size": 5000, "charges": {}}  # fmt: skip
    rig.portfolio.answers["holdings"] = {"state": "ok", "read_at": 1, "note": None, "data": []}
    rig.now = at
    return scenario(rig, lambda: catchup.catch_up(rig.svc, DAY, at, False))


def test_a_fill_the_evening_read_finds_corrects_the_close_and_the_day_report(rig):
    """The day's third fill (a buy carried overnight) was recorded neither live nor by the close
    check. At 22:00 the read found it: on the old code the close kept its estimate of charges and
    the day report its text, said as checked and agreed. Now the estimate is worked out again
    and the report rewritten in the same write, its title and its last line saying it was
    corrected at 22:00 and what the read found; it changed a figure of a report already sent,
    so it goes once more, as a correction."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    before = closed(rig)
    (report,) = kept(rig, "eod")
    assert report["text"].endswith("the close check agreed.")
    assert len(spool(rig)) == 1

    line = evening(rig, live_rows())
    row = closed(rig)
    assert row["charges_est_paise"] == day_fills_estimate(rig) > before["charges_est_paise"]
    assert (row["trades_closed"], row["wins"]) == (before["trades_closed"], before["wins"])
    assert row["corrected_at"] == EVENING
    note = ("Corrected at 22:00: 1 more fill was recorded after the close check; the figures "
            "above count it.")  # fmt: skip
    assert row["correction_note"] == note
    (report,) = kept(rig, "eod")
    lines = report["text"].splitlines()
    assert lines[1] == "Mon 9 Nov · Day report · corrected at 22:00"
    assert lines[-1] == note
    assert f"est. {words.rupees(row['charges_est_paise'])})" in report["text"]
    assert report["built_ms"] == EVENING and report["correction_due"] is None
    first, again = spool(rig)
    assert first.id == f"report-{report['id']}-{report['created_at']}-whole"
    assert again.id == f"report-{report['id']}-{report['created_at']}-fix-{EVENING}"
    assert (again.fact("report"), again.fact("report_kind")) == (str(report["id"]), "eod")
    assert round(again.at * 1000) == EVENING
    assert "day report rewritten, sent again as a correction" in line


def test_a_trade_the_evening_read_closes_is_counted_with_realised_taken_again(rig):
    """With Upstox's positions not read at the close, realised is the journal's own trades: only
    the day's buy was recorded by 16:05, the 22:00 read found its sell. The trade is counted,
    its realised taken again and said in the report, as the close check would have."""
    record(rig, live_rows()[:1])
    answer_positions(rig, [], state="unavailable")
    rig.now = ist_ms(DAY, "15:45:00")
    scenario(rig, lambda: day.close_day(rig.svc, DAY, rig.now, False))
    checked(rig, live_rows()[:1])
    assert (closed(rig)["trades_closed"], closed(rig)["realised_paise"]) == (0, 0)
    evening(rig, live_rows()[:2])
    row = closed(rig)
    trips = rig.svc.store.read(OWNER, lambda tx: tx.trips_page(
        "live", status="closed", from_day=DAY, to_day=DAY, limit=100))  # fmt: skip
    assert (row["trades_closed"], row["wins"], row["losses"]) == (1, 1, 0)
    assert row["realised_paise"] == sum(t["gross_paise"] for t in trips) > 0
    assert row["read_at"] is None
    (report,) = kept(rig, "eod")
    assert "Trades 1 · won 1, lost 0" in report["text"] and "No trades today" not in report["text"]
    assert report["rows"]["trades"] == 1
    assert len(spool(rig)) == 2  # the correction, once


def test_a_fill_that_changes_no_figure_is_said_in_the_report_and_not_sent_again(rig):
    """A commodity fill the estimate does not price, opening a trade still open: the report says
    the read found it, and nothing goes to Telegram a second time, its figures being the same."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    before = closed(rig)
    commodity = trade_row("m1", "mo1", key="MCX_FO|40001", symbol="CRUDEOIL 19NOV26 FUT",
                          product="D", side="BUY", qty=1, price_u=60_000_000,
                          at=ist_ms(DAY, "18:10:00"))  # fmt: skip
    line = evening(rig, [*live_rows()[:2], commodity])
    row = closed(rig)
    assert [row[k] for k in catchup.FIGURES] == [before[k] for k in catchup.FIGURES]
    assert row["corrected_at"] == EVENING
    (report,) = kept(rig, "eod")
    last = report["text"].splitlines()[-1]
    assert last.startswith("Corrected at 22:00: 1 more fill was recorded after the close check")
    assert report["correction_due"] is None
    assert len(spool(rig)) == 1
    assert "its figures unchanged" in line


def test_a_correction_whose_line_cannot_be_written_is_announced_by_the_retry_once(rig, monkeypatch):
    """The correction itself is kept whatever happens to its line: the run fails and is asked
    again, and the retry, whose read finds nothing new, announces the correction it left due.
    A run after that sends nothing more."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    real = reports.record
    refused: list[str] = []

    def no_line_for_a_correction(path, **fields):
        if "-fix-" in fields["event_id"] and not refused:
            refused.append(fields["event_id"])
            return False
        return real(path, **fields)

    monkeypatch.setattr(reports, "record", no_line_for_a_correction)
    with pytest.raises(JobFailed) as caught:
        evening(rig, live_rows())
    assert str(caught.value).startswith(catchup.UNSAID)
    (report,) = kept(rig, "eod")
    assert closed(rig)["corrected_at"] == EVENING  # the correction is kept
    assert report["correction_due"] == EVENING and len(spool(rig)) == 1
    evening(rig, live_rows(), at=LATER)  # the retry: nothing new read, the correction announced
    (report,) = kept(rig, "eod")
    assert report["correction_due"] is None
    assert [e.id for e in spool(rig)][1:] == refused  # the same correction, by its own time
    evening(rig, live_rows(), at=LATER + 60_000)
    assert len(spool(rig)) == 2


def test_no_close_kept_nothing_corrected_and_the_day_report_switched_off_not_sent(rig):
    """Without the day's close nothing is corrected (the close counts the fill when it is made);
    with the day report switched off, a correction is made and not sent."""
    line = evening(rig, live_rows()[:1])
    assert closed(rig) is None and kept(rig, "eod") == []
    assert "correction: the day's close is not kept yet" in line

    close_the_day(rig, rows=live_rows()[:2])

    def switch_off(tx):
        current = tx.settings()
        tx.settings_save({"eod_on": False}, current["version"], 1)

    rig.svc.store.write(OWNER, switch_off)  # the owner turns the day report off after it went
    evening(rig, live_rows(), at=LATER)
    assert closed(rig)["corrected_at"] == LATER
    # No close check ran: there is no moment to count the fills from, and the line says no count.
    assert closed(rig)["correction_note"] == (
        "Corrected at 22:15: the figures above are worked out again from the fills the journal "
        "holds now."
    )
    (report,) = kept(rig, "eod")
    assert report["correction_due"] is None and len(spool(rig)) == 1


def test_the_close_check_still_sends_nothing_again_and_a_build_adds_no_line(rig):
    """Only the evening read's correction goes again: the close check rewrites the report and
    sends nothing (Y22), and a Build of a report announced whole adds no line."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows())
    assert closed(rig)["corrected_at"] is None
    assert len(spool(rig)) == 1
    rig.now = ist_ms(DAY, "18:00:00")
    scenario(rig, lambda: reports.build_eod(rig.svc, DAY, rig.now))
    assert len(spool(rig)) == 1


# ---- review 2: the figures decide, whichever read recorded the fill ----------------------------
NOTE_ONE = ("Corrected at {}: 1 more fill was recorded after the close check; the figures above "
            "count it.")  # fmt: skip


def slow_trades(rig, rows, ms):
    """Upstox's list of the day's trades, answered ``ms`` after it was asked: the clock moves on
    meanwhile, as it does on the server."""

    def answer(args):
        rig.now += ms
        return {"state": "ok", "read_at": rig.now, "note": None, "data": rows}

    rig.portfolio.answers["trades_day"] = answer


def test_a_fill_another_read_recorded_after_the_check_is_corrected_at_22_00(rig):
    """M1, the reviewer's probe: the 16:05 check saw two fills; at 18:00 the read after a fill
    (or Check now, or a restart) recorded the third, so the 22:00 read found nothing new. On the
    old code the close kept the 16:05 estimate and the report said "the close check agreed",
    never corrected. The figures decide now: corrected, said, and sent once as a correction; a
    later run with nothing moved writes and sends nothing."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    before = closed(rig)
    rig.now = ist_ms(DAY, "18:00:00")
    record(rig, live_rows())
    line = evening(rig, live_rows())
    assert "today: 3 rows, 0 new" in line
    row = closed(rig)
    assert row["charges_est_paise"] == day_fills_estimate(rig) > before["charges_est_paise"]
    assert row["corrected_at"] == EVENING
    assert row["correction_note"] == NOTE_ONE.format("22:00")
    (report,) = kept(rig, "eod")
    lines = report["text"].splitlines()
    assert lines[1] == "Mon 9 Nov · Day report · corrected at 22:00"
    assert lines[-1] == NOTE_ONE.format("22:00")
    made = f"report-{report['id']}-{report['created_at']}"
    assert [e.id for e in spool(rig)] == [f"{made}-whole", f"{made}-fix-{EVENING}"]
    assert "sent again as a correction" in line

    evening(rig, live_rows(), at=LATER)
    assert closed(rig)["corrected_at"] == EVENING and len(spool(rig)) == 2


def test_a_stop_between_the_reads_write_and_the_correction_is_corrected_by_the_retry(
    rig, monkeypatch
):
    """M1, the reviewer's second probe: the 22:00 read recorded the third fill and the service
    stopped before the correction. The retry's read finds nothing new; on the old code the day
    stayed at the 16:05 figures for good."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    before = closed(rig)
    real = catchup.correct_today

    async def stopped(*args, **kwargs):
        raise RuntimeError("the service stopped here")

    monkeypatch.setattr(catchup, "correct_today", stopped)
    with pytest.raises(RuntimeError):
        evening(rig, live_rows())
    assert len(rig.fills()) == 3 and closed(rig)["corrected_at"] is None
    monkeypatch.setattr(catchup, "correct_today", real)

    evening(rig, live_rows(), at=LATER)
    row = closed(rig)
    assert row["charges_est_paise"] == day_fills_estimate(rig) > before["charges_est_paise"]
    assert (row["corrected_at"], row["correction_note"]) == (LATER, NOTE_ONE.format("22:15"))
    (report,) = kept(rig, "eod")
    assert report["correction_due"] is None
    assert spool(rig)[-1].id == f"report-{report['id']}-{report['created_at']}-fix-{LATER}"


def test_the_checks_own_fills_are_not_counted_again_however_long_its_read_takes(rig):
    """The day is marked checked at the check's write, when its figures are worked out, not at
    the job's start: Upstox answered the check's read two seconds after the job began, so the
    fill that read found was recorded after the start. Counted from the start, the 22:00 line
    would say 2 fills were recorded after the check; one was, at 18:00."""
    close_the_day(rig, rows=live_rows()[:1])
    slow_trades(rig, live_rows()[:2], 2_000)
    rig.now = CHECK
    scenario(rig, lambda: check.check_day(rig.svc, DAY, CHECK, False))
    assert closed(rig)["reconciled_at"] == CHECK + 2_000
    rig.now = ist_ms(DAY, "18:00:00")
    record(rig, live_rows())

    evening(rig, live_rows())
    assert closed(rig)["correction_note"] == NOTE_ONE.format("22:00")
    assert len(spool(rig)) == 2


@pytest.mark.parametrize("later", [20261110, 20261114], ids=["the next trading day", "a Saturday"])
def test_a_correction_left_due_is_announced_by_a_later_nights_run(rig, monkeypatch, later):
    """L1, the reviewer's probe: the correction's line could not be written at 22:00 nor by a
    retry before midnight, and only a catch-up of the same day announced it, so the corrected
    report never reached Telegram. Any later run announces it now, a day without trading too:
    once, by its own correction time, dated when it is written (the desk sends nothing a day
    old)."""
    close_the_day(rig, rows=live_rows()[:2])
    checked(rig, live_rows()[:2])
    real = reports.record
    monkeypatch.setattr(reports, "record", lambda path, **fields: (
        False if "-fix-" in fields["event_id"] else real(path, **fields)))  # fmt: skip
    with pytest.raises(JobFailed):
        evening(rig, live_rows())
    monkeypatch.setattr(reports, "record", real)
    (report,) = kept(rig, "eod")
    assert report["correction_due"] == EVENING and len(spool(rig)) == 1

    at = ist_ms(later, "22:00:00")
    rig.answer_trades([])
    rig.now = at
    scenario(rig, lambda: catchup.catch_up(rig.svc, later, at, False))
    (report,) = kept(rig, "eod")
    assert report["correction_due"] is None
    first, again = spool(rig)
    assert again.id == f"report-{report['id']}-{report['created_at']}-fix-{EVENING}"
    assert round(again.at * 1000) == at
    rig.now = at + 60_000
    scenario(rig, lambda: catchup.catch_up(rig.svc, later, rig.now, False))
    assert len(spool(rig)) == 2


def test_step_eight_adds_the_correction_columns_to_a_kept_journal(tmp_path):
    """journal.db forced back to step 7 with a day's close and its report in it: the new columns
    come empty, and the rows keep what they said."""
    path = tmp_path / store.DB_FILENAME
    engine = store.engine(path)
    try:
        migrations.migrate(engine, migrations.STEPS[:7])
    finally:
        engine.dispose()
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO day_close (principal, mode, day, realised_paise, charges_est_paise, "
            "trades_closed, created_at, updated_at) VALUES ('owner', 'live', ?, 81250, 8779, 1, "
            "5, 5)", (DAY,),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO report (principal, kind, period_key, built_ms, text, rows, announced_ms, "
            "created_at, updated_at) VALUES ('owner', 'eod', ?, 5, 'x', ?, 5, 5, 5)",
            (str(DAY), json.dumps({"trades": 1})),
        )
    opened = JournalStore(path, now=1)
    try:
        assert opened.applied == [n for n, _ in migrations.STEPS if n > 7]  # 8 and every later one
        close = opened.read(OWNER, lambda tx: tx.day_close_get("live", DAY))
        assert (close["corrected_at"], close["correction_note"]) == (None, None)
        assert (close["realised_paise"], close["trades_closed"]) == (81_250, 1)
        (report,) = opened.read(OWNER, lambda tx: tx.rows("report"))
        assert report["correction_due"] is None and report["announced_ms"] == 5
    finally:
        opened.close()
        store.stop()
