"""Reports a stop left claimed for the report desk without their line are told once (v0.25.0).

Before v0.24.0 a report's claim (``announced_ms``) was committed and its line for the desk written
after it, so a stop between the two (a restart, a crash, a power cut) left a report read as
announced that the desk never heard of: never sent, and nothing told the owner (v0.23.0 audit d;
v0.24.0 wrote the line inside the claim's transaction, so no new one is made, but the ones left
stayed). At its start the journal now finds them, marks each not sent with its reason (what the
Reports page shows) and tells the owner once, in one message the desk sends. Against the
journal's rig; every value is synthetic.
"""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
from pathlib import Path

import pytest
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_capture import ist_ms, scenario
from test_journal_capture import rig as rig  # noqa: F401  (a fixture)
from test_journal_reports import close_the_day, kept, spool

from sudarshan.journal import reports, service
from sudarshan.journal.core import kinds, words
from sudarshan.journal.store import Scope

OWNER = Scope.owner()


def orphan(rig, kind: str, period_key: str, announced_ms: int, text: str = "x") -> int:
    """A report claimed under the old order, its line never written (what a stop left)."""

    def write(tx):
        made = tx.insert("report", {"kind": kind, "period_key": period_key,
                                    "built_ms": announced_ms, "text": text, "rows": {}},
                         announced_ms)  # fmt: skip
        tx.touch("report", made["id"], {"announced_ms": announced_ms}, announced_ms)
        return made["id"]

    return rig.svc.store.write(OWNER, write)


def row(rig, report_id: int) -> dict:
    return rig.svc.store.read(OWNER, lambda tx: tx.get("report", report_id))


def test_a_report_a_stop_left_claimed_is_marked_and_told_once(rig):  # noqa: F811
    """The day report of 9 Nov went (its line is in the spool). A morning brief and a day's
    loss-level message claimed later have no line: the old code left them read as told, never
    sent, with no word (fails there: no ``tell_unsent``). Now each is marked not sent with the
    reason, one message names both, and it is announced to the desk once."""
    close_the_day(rig)  # the day report, claimed with its line
    (day_report,) = kept(rig, "eod")
    later = ist_ms(20261110, "08:45:00")
    brief = orphan(rig, "brief", "20261110", later)
    level = orphan(rig, "day_level", "20261110-loss-10000", later + 3_600_000)
    rig.now = ist_ms(20261111, "08:30:00")
    found = scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now))
    assert found == 2
    for report_id in (brief, level):
        got = row(rig, report_id)
        assert got["status"] == "not_sent" and got["told_ms"] == rig.now
        assert got["delivery"][-1]["reason"] == words.UNSENT_REASON
    assert row(rig, day_report["id"])["status"] == "ready"  # its line is there: not touched
    (message,) = kept(rig, reports.UNSENT_KIND)
    assert message["text"].splitlines() == [
        "सुदर्शन · SUDARSHAN",
        "Wed 11 Nov · Reports not sent",
        words.UNSENT_LEAD,
        "Morning brief, Tue 10 Nov",
        "Your loss level, Tue 10 Nov",
        words.UNSENT_PAGE,
        words.UNSENT_LEVELS,
    ]
    assert message["announced_ms"] == rig.now and message["rows"] == {"reports": [brief, level]}
    lines = spool(rig)
    assert [(e.fact("report_kind"), e.fact("report")) for e in lines][-1] == (
        reports.UNSENT_KIND, str(message["id"]),
    )  # fmt: skip
    # once: the next start finds nothing more and says nothing more
    assert scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now + 60_000)) == 0
    assert len(spool(rig)) == len(lines) and len(kept(rig, reports.UNSENT_KIND)) == 1


def test_a_report_announced_while_the_job_looks_is_never_called_not_sent(rig, monkeypatch):  # noqa: F811
    """v0.25.0 review M1. At a start the brief's late build (or a day level, or a period's
    catch-up) announces as the job looks: its claim and its line are written in one transaction,
    the line first. The old job read the spool before the claims, so a claim landing between the
    two reads was found claimed with no line: marked not sent and named in "Reports not sent",
    while the desk sent it from its line (fails there: found 1, the brief not_sent, one message).
    Now the claims are read first, and a claim committed before that read had its line on the
    disk already."""
    close_the_day(rig)  # 9 Nov: the day report and its line, the spool's oldest line
    rig.now = ist_ms(20261110, "08:45:00")
    brief, _new = scenario(rig, lambda: reports.archive(
        rig.svc, "brief", "20261110", "brief text", {}, rig.now, announce=False))  # fmt: skip
    real_read = reports.read_events
    landed = []

    def claim(tx):  # announce_once's claim: the row marked, its line written before the commit
        tx.touch("report", brief, {"announced_ms": rig.now, "announced_partial": False}, rig.now)
        return reports.announce_report(rig.svc, brief, "brief", tx.get("report", brief)["built_ms"],
                                       None, False)  # fmt: skip

    def the_brief_is_announced_after_this_read(path):
        got = real_read(path)
        if not landed:  # the brief job's claim, right after the job's first read of the spool
            landed.append(rig.svc.store.write(OWNER, claim))
        return got

    monkeypatch.setattr(reports, "read_events", the_brief_is_announced_after_this_read)
    found = scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now + 5_000))
    monkeypatch.undo()
    assert landed == [True]
    assert (str(brief), "brief") in {(e.fact("report"), e.fact("report_kind")) for e in spool(rig)}
    assert found == 0 and row(rig, brief)["status"] == "ready"
    assert kept(rig, reports.UNSENT_KIND) == []


def test_the_write_decides_again_from_the_spool_as_it_stands(rig, monkeypatch):  # noqa: F811
    """The write reads the spool again inside its own transaction, where no claim can commit (the
    store thread runs the journal's writes one at a time): a report whose line was written after
    the job's look, such as a claim that wrote its line and whose commit then failed, is left
    alone. The competing line lands at the write itself; the old write checked only the row's
    status and claim, and marked it (fails there: found 1, the brief not_sent)."""
    close_the_day(rig)
    brief = orphan(rig, "brief", "20261110", ist_ms(20261110, "08:45:00"))
    real_write = rig.svc.store.write

    def line_first(scope, fn):
        if not line_first.done:  # the job's write: the brief's line lands just before it runs
            line_first.done = True
            assert reports.announce_report(rig.svc, brief, "brief", row(rig, brief)["built_ms"],
                                           None, False)  # fmt: skip
        return real_write(scope, fn)

    line_first.done = False
    monkeypatch.setattr(rig.svc.store, "write", line_first)
    rig.now = ist_ms(20261111, "08:30:00")
    found = scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now))
    assert line_first.done and found == 0
    assert row(rig, brief)["status"] == "ready" and kept(rig, reports.UNSENT_KIND) == []


def test_a_rollback_never_gives_a_new_report_the_line_of_one_it_undid(rig, tmp_path):  # noqa: F811
    """v0.25.0 review L1. A deploy backs up journal.db with the ring stopped, and its rollback
    puts the file back (``ring_db_restore``) but leaves the spool. Here the release that rolls
    back had told the owner of a report left unsent: its message took the next row id, with its
    line. Put back, the counter is back too, so the next report takes that id. The old line id
    named the row by its id alone, so the new report's announcement found "report-3-whole" there
    already: ``record`` kept the old line, which the desk had sent and settled, and the day report
    was never sent, with no word (fails there: no line names the day report). Now the id names the
    row by when it was made as well."""
    close_the_day(rig)
    orphan(rig, "brief", "20261110", ist_ms(20261110, "08:45:00"))
    journal_db = rig.svc.settings.state_dir / "journal.db"
    backup = tmp_path / "deploy-backup.db"
    with contextlib.closing(sqlite3.connect(journal_db)) as live:  # the deploy's copy, ring stopped
        with contextlib.closing(sqlite3.connect(backup)) as copy:
            live.backup(copy)
    rig.now = ist_ms(20261111, "17:30:00")  # the new release starts after the install
    assert scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now)) == 1
    (message,) = kept(rig, reports.UNSENT_KIND)
    (told,) = [e for e in spool(rig) if e.fact("report") == str(message["id"])]

    for side in ("-wal", "-shm", "-journal"):  # the rollback: the file put back, its sides gone
        Path(f"{journal_db}{side}").unlink(missing_ok=True)
    shutil.copyfile(backup, journal_db)
    assert kept(rig, reports.UNSENT_KIND) == []  # the message's row went back; its line did not

    rig.now = ist_ms(20261112, "15:50:00")  # the next report the journal makes
    eod, _new = scenario(rig, lambda: reports.archive(
        rig.svc, "eod", "20261111", "day report text", {}, rig.now))  # fmt: skip
    assert eod == message["id"]  # the counter went back with the file: the same row id
    lines = [e for e in spool(rig) if e.fact("report") == str(eod)]
    assert [(e.id, e.fact("report_kind")) for e in lines] == [
        (told.id, reports.UNSENT_KIND),  # the old line, left as it was (the desk settled it)
        (f"report-{eod}-{row(rig, eod)['created_at']}-whole", "eod"),  # the new report's own
    ]  # fmt: skip


def test_nothing_is_judged_without_a_spool_or_before_its_oldest_line(rig):  # noqa: F811
    """A report claimed before the oldest line the spool still holds may have had its line let
    go when the spool was kept short; with no spool at all nothing can be told apart."""
    early = orphan(rig, "brief", "20261106", ist_ms(20261106, "08:45:00"))
    assert scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now)) == 0  # no spool yet
    close_the_day(rig)
    assert scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now)) == 0  # before its lines
    assert row(rig, early)["status"] == "ready" and kept(rig, reports.UNSENT_KIND) == []


def test_an_unwritten_line_leaves_it_all_to_the_next_start(rig, monkeypatch):  # noqa: F811
    """The message's line could not be written: nothing is marked and no message is kept, so
    the next start finds the same reports and tells them."""
    close_the_day(rig)
    brief = orphan(rig, "brief", "20261110", ist_ms(20261110, "08:45:00"))
    monkeypatch.setattr(reports, "record", lambda *args, **kwargs: False)
    with pytest.raises(RuntimeError):
        scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now))
    assert row(rig, brief)["status"] == "ready" and kept(rig, reports.UNSENT_KIND) == []
    monkeypatch.undo()
    assert scenario(rig, lambda: reports.tell_unsent(rig.svc, rig.now)) == 1


def test_the_unsent_claims_rule():
    lined, oldest = {1}, 1_000_000
    base = {"status": "ready", "kind": "eod", "announced_ms": oldest + 120_000}
    rows = [
        {**base, "id": 1},  # its line is there
        {**base, "id": 2},  # claimed, no line: found
        {**base, "id": 3, "status": "sent"},  # the desk told an outcome
        {**base, "id": 4, "announced_ms": None},  # never claimed
        {**base, "id": 5, "announced_ms": oldest + 30_000},  # too near the oldest line
        {**base, "id": 6, "kind": reports.UNSENT_KIND},  # a message of this rule
        {**base, "id": 7, "kind": "day_level"},  # a day's P&L message is told as well
    ]
    assert [r["id"] for r in reports.unsent_claims(rows, lined, oldest)] == [2, 7]
    assert reports.unsent_claims(rows, lined, None) == []


@pytest.mark.parametrize(
    ("kind", "key", "label"),
    [
        ("eod", "20261109", "Day report, Mon 9 Nov"),
        ("brief", "20261110", "Morning brief, Tue 10 Nov"),
        ("weekly", "2026W46", "Week in review, the week of Mon 9 Nov"),
        ("monthly", "202611", "Monthly statement, November 2026"),
        ("fy", "FY2627", "Tax pack, FY 2026-27"),
        ("day_level", "20261110-profit-500000", "Your profit level, Tue 10 Nov"),
        ("day_level", "20261110-giveback-30", "Your give-back level, Tue 10 Nov"),
        ("eod", "odd", "Day report, odd"),
        ("day_level", "odd", "Report, odd"),
    ],
)
def test_a_report_is_named_as_the_owner_names_it(kind, key, label):
    assert words.report_label(kind, key) == label


def test_the_message_is_a_notice_and_its_job_is_registered():
    """Never listed on the Reports page (a notice kind), and looked for at each start."""
    from sudarshan.journal.jobs import register_all

    assert reports.UNSENT_KIND in kinds.NOTICE_KINDS
    assert reports.UNSENT_KIND not in kinds.REPORT_KINDS
    if "unsent" not in service.JOBS:
        register_all()
    assert service.JOBS["unsent"] is reports.unsent_job


def test_a_look_that_keeps_failing_logs_its_cause_once_in_ten_minutes(rig, monkeypatch, caplog):  # noqa: F811
    """v0.25.0 review L5: the look is tried again every minute for as long as it fails (its
    message's line cannot be written, say), and each try logged its whole traceback. Now the
    cause is logged with its traceback once in 10 minutes, saying how many tries failed since
    the last line (fails there: four lines for four failures)."""
    steps, calls = iter([60_000, 60_000, 60_000, 600_000]), []

    async def look(svc, now):
        calls.append(now)
        step = next(steps, None)
        if step is None:
            return 0
        rig.now += step
        raise OSError("the spool could not be read")

    monkeypatch.setattr(reports, "tell_unsent", look)
    monkeypatch.setattr(reports, "UNSENT_RETRY_S", 0.01)
    with caplog.at_level("ERROR", logger="sudarshan.journal"):
        scenario(rig, lambda: reports.unsent_job(rig.svc))
    said = [r for r in caplog.records if "could not be looked for" in r.getMessage()]
    assert len(calls) == 5 and len(said) == 2 and all(r.exc_info for r in said)
    assert said[0].getMessage().endswith("it is tried again every minute")
    assert said[1].getMessage().endswith("(2 more tries failed since the last line)")


def test_the_job_looks_once_and_ends(rig, monkeypatch):  # noqa: F811
    calls = []

    async def look(svc, now):
        calls.append(now)
        if len(calls) == 1:
            raise OSError("the spool could not be read")
        return 0

    monkeypatch.setattr(reports, "tell_unsent", look)
    monkeypatch.setattr(reports, "UNSENT_RETRY_S", 0.01)
    scenario(rig, lambda: reports.unsent_job(rig.svc))
    assert len(calls) == 2  # the failed look was tried again, then the job ended
