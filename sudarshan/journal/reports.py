"""The day report and the morning brief: built, archived, and announced to the report desk (JB7,
M15.1, M15.2, M15.10; design 3.5 and 3.6 as amended by cross-design Y8 and Y22).

* **Words** come from ``core/words.py`` (pure, its vectors W): the day report from the day's close
  (``jobs/day.py``), the trips closed that day by strategy and the close check; the brief from the
  day's sessions, Upstox's funds and positions through the portfolio's journal purpose, the
  previous trading day's close and the kill switch.
* **The archive** keeps one row per kind and period (``report``: ``YYYYMMDD`` for these two, the
  form the Reports page reads). A rebuild of a period replaces its text and its build time.
* **Announced once a build** (review M2). A build is announced unless the report was announced
  already, or it was and that was a part period (built on request before its time) and this
  build is the whole: so the Build button never stops the scheduled report from going, and the
  same build never goes twice. The row is claimed in the transaction that decides, and the line
  is written inside it before the claim commits (v0.23.0 audit d): a line that could not be
  written takes the claim back with it, so a fault after the build announces on the retry, and
  a stop leaves no claim without its line.
* **The announcement** is one line in the journal's spool for the alerts' report desk
  (``ops/events.py``): its id, src ``journal``, kind ``report``, the report's id, its kind and the
  sha256 of its file, never its text (Y8). The id names the announcement, not the build:
  ``report-<id>-<made>-part`` or ``report-<id>-<made>-whole``, ``<made>`` being when the row was
  made (v0.25.0 review L1: a journal.db put back with its id counter, by a rollback or a restore,
  must never give a new report the id of a line the spool already holds). So a try after a stop
  that left the line without its claim writes the same line again, which the spool takes as there
  already. The desk asks for the text and the file with the delivery purpose and tells the
  outcome back (``delivery``).
* **Telegram Markdown**: the text the desk sends goes through OpenAlgo's /notify in Markdown, so
  under the delivery purpose ``_``, ``*``, a backquote and ``[`` are escaped (a strategy name
  ``my_orb`` would otherwise turn into formatting); the archive and the page keep the plain text.

The report files (PDF, PNG) are the renderer's (JB8): until it is in, a report is text and its
file fields are empty.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from sudarshan.ops.events import JOURNAL_SPOOL, read_events, record

from .core import daywatch as day_rule
from .core import kinds, words
from .core.metrics import strategy_of
from .core.money import ist_clock, ist_day, to_date, to_day
from .openalgo_ro import RecordsUnavailable, records_for
from .portfolio import PortfolioUnavailable, link_for
from .risk_ro import risk_for
from .schedule import register_job, schedule_for
from .signals_ro import brief_trinetra
from .store import Scope

log = logging.getLogger("sudarshan.journal")

OWNER = Scope.owner()
QTY_SCALE = 1_000_000
MARKDOWN = str.maketrans({"_": "\\_", "*": "\\*", "`": "\\`", "[": "\\["})
NOT_READ_LINE = (
    "Upstox's positions could not be read at the close: realised is from the journal's own "
    "trades, before charges, and unrealised is not known."
)
#: The message about reports kept but never sent (a notice: never listed on the Reports page).
UNSENT_KIND = "unsent"
#: A report announced this soon after the oldest line the spool still holds is not judged: its
#: line may have been let go when the spool was kept short (``ops/events.py``, KEEP_LINES).
UNSENT_MARGIN_MS = 60_000
#: After a read or a write of that look that failed, it is tried again this long after.
UNSENT_RETRY_S = 60.0
#: While that look keeps failing, its cause is logged at most this often (epoch ms).
UNSENT_LOG_EVERY_MS = 600_000


def markdown_safe(text: str) -> str:
    """The text as Telegram's Markdown shows it word for word."""
    return text.translate(MARKDOWN)


def clock_text(ms: int | None) -> str | None:
    if ms is None:
        return None
    h, m, _ = ist_clock(ms)
    return f"{h:02d}:{m:02d}"


def spool_of(service: Any) -> Any:
    """The spool the report desk reads: the journal's state folder (JOURNAL_SPOOL's own
    folder on the server)."""
    return service.settings.state_dir / JOURNAL_SPOOL.name


async def _thread(fn):
    return await asyncio.get_running_loop().run_in_executor(None, fn)


# ---- the archive and the announcement ------------------------------------------------------
async def archive(service: Any, kind: str, period_key: str, text: str, rows: Mapping[str, Any],
                  now: int, announce: bool = True, create: bool = True,
                  partial: bool = False) -> tuple[int | None, bool]:  # fmt: skip
    """Keep the report of ``kind`` for ``period_key`` (a rebuild replaces the text and the build
    time) and, with ``announce``, announce this build to the desk when it is due
    (``announce_once``; ``partial`` says it is a part period). ``create`` False only rewrites a
    row already kept. Returns the report's id (None when nothing was kept) and whether it was
    new."""
    values = {"kind": kind, "period_key": period_key, "built_ms": now, "text": text,
              "rows": dict(rows)}  # fmt: skip

    def write(tx):
        have = tx.rows("report", kind=kind, period_key=period_key)
        if have:
            tx.touch("report", have[0]["id"], {"text": text, "rows": dict(rows), "built_ms": now},
                     now)  # fmt: skip
            return have[0]["id"], False
        if not create:
            return None, False
        made = tx.insert("report", values, now)
        return made["id"], True

    report_id, new = await _thread(lambda: service.store.write(OWNER, write))
    if report_id is not None and announce:
        await announce_once(service, report_id, kind, None, partial, now)
    return report_id, new


class _NoLine(Exception):
    """The spool line could not be written: the claim beside it is rolled back."""


async def announce_once(service: Any, report_id: int, kind: str, sha256: str | None,
                        partial: bool, now: int) -> bool:  # fmt: skip
    """Announce this build of a report to the desk when it is due (review M2): never announced
    yet, or last announced as a part period and this build is the whole one. The row is marked
    in the transaction that decides (two builds at once announce once), and the spool line is
    written inside it before the mark commits (v0.23.0 audit d): a line that could not be
    written rolls the mark back (the next build or retry announces), and a stop between the two
    leaves the line without the mark, never the mark without the line; the retry's line has the
    same id, so it is not written twice. True when a line was written."""

    def claim(tx):
        row = tx.get("report", report_id)
        if row is None:
            return False
        before = (row.get("announced_ms"), bool(row.get("announced_partial")))
        if before[0] is not None and not (before[1] and not partial):
            return False
        tx.touch("report", report_id, {"announced_ms": now, "announced_partial": partial}, now)
        if not announce_report(service, report_id, kind, row["built_ms"], sha256, partial,
                               row["created_at"]):  # fmt: skip
            raise _NoLine
        return True

    try:
        return await _thread(lambda: service.store.write(OWNER, claim))
    except _NoLine:
        return False


def announce_report(service: Any, report_id: int, kind: str, built_ms: int,
                    sha256: str | None, partial: bool, made_ms: int | None = None,
                    corrected_ms: int | None = None) -> bool:  # fmt: skip
    """One line in the spool for the report desk: ids only, never the text (Y8). Its id names
    the announcement, the part period's or the whole's (at most one of each per report), never
    the build, so the same announcement made again is the same line (``record`` keeps one).

    ``made_ms`` is when the report's row was made (its ``created_at``), and both callers here pass
    it: the id is then ``report-<id>-<made_ms>-part`` or ``-whole``. The row's id alone can name
    two reports (v0.25.0 review L1): a deploy's rollback, or a restore from a backup, puts
    journal.db back with its id counter and leaves the spool as it is, so the next report took
    the id of a line already there, ``record`` kept that old line (which the desk had settled),
    and the new report was never sent. Without ``made_ms`` the id keeps its old form.

    ``corrected_ms`` (v0.25.0): the announcement of a day report's correction made then
    (``announce_correction``), ``report-<id>-<made_ms>-fix-<corrected_ms>``: one line per
    correction, so the desk sends the corrected report once more, and the same correction never
    twice."""
    made = "" if made_ms is None else f"{made_ms}-"
    which = "part" if partial else "whole"
    if corrected_ms is not None:
        which = f"fix-{corrected_ms}"
    event_id = f"report-{report_id}-{made}{which}"
    done = record(
        spool_of(service),
        kind="report",
        event_id=event_id,
        at=built_ms / 1000,
        run=event_id,
        src="journal",
        report=str(report_id),
        report_kind=kind,
        sha256=sha256 or "",
    )
    if not done:
        log.warning("a %s report was kept but its line for the report desk could not be written",
                    kind)  # fmt: skip
    return done


# ---- the day report --------------------------------------------------------------------------
def _by_strategy(trips: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for trip in trips:
        name = strategy_of(trip)
        row = found.setdefault(name, {"name": name, "net_paise": 0, "trades": 0})
        row["net_paise"] += int(trip["net_paise"] or 0)
        row["trades"] += 1
    return sorted(found.values(), key=lambda r: (-r["net_paise"], r["name"]))


def held_to_expiry(trips: list[Mapping[str, Any]]) -> dict[str, int]:
    """The contracts held to their expiry among a report's trades, as ``words.at_expiry_line``
    says them."""
    ended = [t for t in trips if t.get("expired_day") is not None]
    return {"contracts": len(ended), "net_paise": sum(int(t["net_paise"] or 0) for t in ended),
            "estimated": sum(1 for t in ended if t.get("settle_estimated"))}  # fmt: skip


def when_text(ms: int, day: int) -> str:
    """An instant in the report of ``day``: its clock, and its date when it is another day."""
    clock, of = clock_text(ms) or "", ist_day(ms)
    return clock if of == day else f"{clock} on {words.day_label(of)}"


def _close_check(close: Mapping[str, Any], more: int) -> tuple[dict | None, str | None]:
    """The words' close check, and a line of its own when the check did more than add fills."""
    if close.get("reconciled_at") is None:
        return None, None
    note = close.get("reconcile_note") or ""
    if note.startswith("The close check agreed"):
        return {"state": "agreed"}, None
    if more and note.endswith(f"found {words.plural(more, 'more fill', 'more fills')}; the "
                              "journal is corrected."):  # fmt: skip
        return {"state": "found", "more": more}, None
    return None, note or None


def eod_text(day: int, close: Mapping[str, Any], trips: list[Mapping[str, Any]], more: int,
             check_at: str | None, left_out: Mapping[str, int] | None = None,
             minutes: list[Mapping[str, Any]] | None = None) -> str:  # fmt: skip
    """The day report's words from the day's close and the trips closed that day; ``left_out``
    what the trade count leaves out (positions not seen opened, contracts ended at expiry);
    ``minutes`` the day's recorded P&L (N12.5): its best, its worst and the minutes under water,
    from the journal's own figure, said on a line of its own when anything was recorded."""
    check, extra = _close_check(close, more)
    kill = close.get("kill_switch")
    corrected = close.get("correction_note") if close.get("corrected_at") is not None else None
    text = words.eod(
        day,
        int(close.get("realised_paise") or 0),
        int(close.get("unrealised_paise") or 0),
        int(close.get("charges_est_paise") or 0),
        int(close.get("trades_closed") or 0),
        int(close.get("wins") or 0),
        int(close.get("losses") or 0),
        int(close.get("flats") or 0),
        by_strategy=_by_strategy(trips),
        carried=[
            {"label": f"{p['symbol']} {p['product']}".strip(), "qty": p["qty"]}
            for p in close.get("positions_overnight") or []
        ],  # fmt: skip
        kill_switch=None if kill is None else kill == "on",
        daily_lock_at=close.get("daily_lock"),
        fills_recorded=int(close.get("fills_live") or 0),
        check_at=None if check or extra else check_at,
        close_check=check,
        left_out=left_out,
        positions_read=close.get("read_at") is not None,  # review L1
        corrected_at=when_text(close["corrected_at"], day) if corrected else None,
        at_expiry=held_to_expiry(trips),
    )
    lines = [text]
    best, worst = day_rule.extremes(minutes or [])
    path = words.day_path_line(best, worst, day_rule.under_water_minutes(minutes or []))
    if path:
        lines.append(path)
    if close.get("read_at") is None:
        lines.append(NOT_READ_LINE)
    if extra:
        lines.append(extra)
    if corrected:  # v0.25.0: the evening read's correction, last, as it came last
        lines.append(corrected)
    return "\n".join(lines)


def eod_inputs(tx: Any, day: int) -> tuple | None:
    """What the day report of ``day`` is built from, read in ``tx``: its close, the trips closed
    that day, the close check's fills, what the trade count leaves out and the day's recorded
    P&L; None when the day has no close."""
    close = tx.day_close_get("live", day)
    if close is None:
        return None
    trips = tx.trips_page("live", finished=True, from_day=day, to_day=day, limit=100_000)
    more = sum(1 for f in tx.fills_of("live", day=day) if f["source"] == "close_reconcile")
    return close, trips, more, tx.left_out("live", day, day), tx.day_minutes("live", day)


def eod_draft(day: int, found: tuple, check_at: str | None) -> tuple[str, dict[str, Any]]:
    """The day report's text and the counts its archive row keeps, from ``eod_inputs``."""
    close, trips, more, aside, minutes = found
    text = eod_text(day, close, trips, more, check_at, aside, minutes)
    return text, {"trades": len(trips), "fills_live": close.get("fills_live"), "more": more}


def rewrite_eod(tx: Any, day: int, now: int, check_at: str | None) -> dict[str, Any] | None:
    """The day report of ``day`` kept already, rewritten in ``tx`` from its close as it stands in
    that transaction (the evening read's correction: the close and the report in one write).
    Nothing is announced; None when no day report or no close is kept."""
    have = tx.rows("report", kind="eod", period_key=str(day))
    found = eod_inputs(tx, day)
    if not have or found is None:
        return None
    text, rows = eod_draft(day, found, check_at)
    values: dict[str, Any] = {"text": text, "rows": rows, "built_ms": now}
    if found[0].get("reconciled_at") is not None:
        values["reconciled_at"] = found[0]["reconciled_at"]
    tx.touch("report", have[0]["id"], values, now)
    return tx.get("report", have[0]["id"])


def refigure_day(tx: Any, day: int, now: int) -> bool:
    """A trade that ended on ``day`` was given its result after the day was closed (its
    settlement value was found or typed, or its opening price typed): work the close's figures
    out again, as the close check does, and rewrite the day report kept in the archive, saying
    when and why. Nothing is sent: the owner reads it on the Reports page. True when the report
    changed."""
    from .jobs.day import recount

    close, have = tx.day_close_get("live", day), tx.rows("report", kind="eod", period_key=str(day))
    if close is None:
        return False
    values = recount(tx, day)
    if any(close.get(name) != value for name, value in values.items()):
        tx.day_close_put("live", day, values, now)
    if not have:
        return False
    check_at = None if close.get("reconciled_at") else ""
    if eod_draft(day, eod_inputs(tx, day), check_at)[0] == have[0]["text"]:
        return False
    tx.day_close_put("live", day, {"corrected_at": now,
                                   "correction_note": words.eod_finished(when_text(now, day))},
                     now)  # fmt: skip
    return rewrite_eod(tx, day, now, check_at) is not None


async def announce_correction(service: Any, now: int) -> bool | None:
    """Announce every day report's correction the evening read left due
    (``report.correction_due``), whichever day it was made on (v0.25.0 review 2, L1: only a
    catch-up of the same day announced it, so one whose line could not be written before
    midnight never reached Telegram): one line each for the report desk, which sends the
    corrected report once more, and each due mark cleared in the transaction that writes its
    line. A line that cannot be written leaves its mark, so the next try announces it (False);
    None when no correction is due, True once each is announced. The line is dated when it is
    written: the desk sends nothing older than a day, and a correction a later night's catch-up
    announces is not that old to it."""

    def claim(tx):
        due = tx.corrections_due()
        if not due:
            return None
        written = True
        for row in due:
            if announce_report(service, row["id"], "eod", now, None, False, row["created_at"],
                               corrected_ms=int(row["correction_due"])):  # fmt: skip
                tx.touch("report", row["id"], {"correction_due": None}, now)
            else:
                written = False
        return written

    return await _thread(lambda: service.store.write(OWNER, claim))


async def build_eod(service: Any, day: int, now: int, announce: bool = True,
                    create: bool = True, partial: bool = False) -> int | None:  # fmt: skip
    """Build (or rebuild) the day report of ``day`` from its close; None when there is none.
    ``create`` False (the close check) only rewrites a day report already kept, so one that is
    yet to be built is still announced when it is. ``partial``: built on request before the
    day's close job, so the job's build is still announced."""
    found = await _thread(lambda: service.store.read(OWNER, lambda tx: eod_inputs(tx, day)))
    if found is None:
        return None
    close = found[0]
    check_at = clock_text(schedule_for(service).check_at(to_date(day)))
    text, rows = eod_draft(day, found, check_at)
    report_id, _ = await archive(service, "eod", str(day), text, rows, now, announce, create,
                                 partial)  # fmt: skip
    if report_id is not None and close.get("reconciled_at") is not None:
        await _thread(lambda: service.store.write(OWNER, lambda tx: tx.touch(
            "report", report_id, {"reconciled_at": close["reconciled_at"]}, now)))  # fmt: skip
    return report_id


async def report_switch(service: Any, name: str) -> bool:
    settings = await _thread(lambda: service.store.read(OWNER, lambda tx: tx.settings()))
    return bool(settings.get(name, True))


# ---- the morning brief -----------------------------------------------------------------------
def _span(plan: Any, day: date, segments: tuple[str, ...]) -> tuple[int, int] | None:
    from sudarshan.alerts.market import sessions

    found = sessions.sessions_of(day, trading_day=plan.trading(day),
                                 window=plan.calendar.day_window(day))  # fmt: skip
    spans = [s for key, s in found.items() if key in segments]
    return (min(s.start for s in spans), max(s.end for s in spans)) if spans else None


def _holiday_ahead(plan: Any, day: date) -> int | None:
    after = day + timedelta(days=1)
    return to_day(after) if after.weekday() < 5 and not plan.trading(after) else None


async def brief_inputs(service: Any, day: int, now: int) -> dict[str, Any]:
    """What the brief says, gathered: sessions, expiry, funds, overnight positions, yesterday,
    the kill switch, TRINETRA's readings (J3). A part that cannot be read is said as not read,
    never guessed."""
    plan = schedule_for(service)
    d = to_date(day)
    cash, fno = _span(plan, d, ("NSE_EQ", "NSE_INDEX")), _span(plan, d, ("NSE_FO",))
    special = plan.calendar.day_window(d) is not None and not (
        d.weekday() < 5 and d not in plan.calendar.holidays()
    )
    out: dict[str, Any] = {"day": day}
    if special:
        start = min(x[0] for x in (cash, fno) if x)
        end = max(x[1] for x in (cash, fno) if x)
        out.update(kind="muhurat", window=f"{clock_text(start)}-{clock_text(end)}")
    else:
        out.update(kind="normal", hours=f"{clock_text(cash[0])}-{clock_text(cash[1])}"
                   if cash else None, fno_close=clock_text(fno[1]) if fno else None)  # fmt: skip
    try:
        names = await _thread(lambda: records_for(service).index_expiry_names(day))
    except RecordsUnavailable:
        names = []
    if names:
        out["expiry_label"] = " and ".join(names)
    out["holiday_ahead_day"] = _holiday_ahead(plan, d)
    link = link_for(service)
    try:
        funds = await link.funds()
        if funds.get("state") == "ok" and isinstance(funds.get("data"), Mapping):
            out["funds_available_paise"] = funds["data"].get("available_paise")
    except PortfolioUnavailable:
        pass
    overnight = None
    try:
        answer = await link.positions()
        if answer.get("state") == "ok" and isinstance(answer.get("data"), list):
            overnight = answer["data"]
    except PortfolioUnavailable:
        pass
    previous = plan.base.previous_trading_day(d)

    def read(tx):
        close = tx.day_close_get("live", to_day(previous)) if previous else None
        return close

    close = await _thread(lambda: service.store.read(OWNER, read))
    if overnight is not None:
        keys = [r.get("instrument_key") for r in overnight if isinstance(r, Mapping)]
        try:
            listings = await _thread(lambda: records_for(service).instruments(keys))
        except RecordsUnavailable:
            listings = {}
        out["overnight"] = [
            {"label": (listings[r["instrument_key"]].symbol if r.get("instrument_key") in
                       listings else str(r.get("name") or r.get("instrument_key") or "")),
             "qty": int(r["overnight_qty_u"]) // QTY_SCALE}
            for r in overnight
            if isinstance(r, Mapping) and isinstance(r.get("overnight_qty_u"), int)
            and r["overnight_qty_u"]
        ]  # fmt: skip
    elif close is not None:
        out["overnight"] = [{"label": p["symbol"], "qty": p["qty"]}
                            for p in close.get("positions_overnight") or []]  # fmt: skip
    if close is not None:
        out["yesterday"] = {
            "trades": int(close.get("trades_closed") or 0),
            "net_paise": int(close.get("realised_paise") or 0)
            + int(close.get("unrealised_paise") or 0),
        }
    risk = await _thread(lambda: risk_for(service).state(day))
    out["kill_switch"] = risk.kill_switch if risk.read else None
    # J3: TRINETRA's two lines, or its freshness sentence; nothing while the view is off
    trinetra = await brief_trinetra(service)
    if trinetra is not None:
        out["trinetra"] = trinetra
    return out


async def build_brief(service: Any, day: int, now: int, announce: bool = True,
                      partial: bool = False) -> int:  # fmt: skip
    """Build (or rebuild) the morning brief of ``day``; ``partial``: built on request before its
    time, so the scheduled brief is still announced."""
    inputs = await brief_inputs(service, day, now)
    text = words.brief(**inputs)
    report_id, _ = await archive(service, "brief", str(day), text, {"inputs": inputs}, now,
                                 announce, partial=partial)  # fmt: skip
    return report_id


# ---- claims left without their line (v0.23.0 audit d, left open in v0.24.0) ------------------
def unsent_claims(rows: list[Mapping[str, Any]], lined: set[int], oldest_ms: int | None,
                  ) -> list[Mapping[str, Any]]:  # fmt: skip
    """The reports claimed for the desk whose line it never got. Before v0.24.0 the claim was
    committed first and the line written after, so a stop between the two (a restart, a crash,
    a power cut) left a report read as announced and never sent, and nothing told the owner;
    v0.24.0 writes the line inside the claim's transaction and v0.25.0 syncs it first, so none is
    made now. A report counts when it is claimed (``announced_ms``), the desk never told an
    outcome for it (``ready``), no line of the spool names it, and it was claimed after the
    oldest line the spool holds (``oldest_ms``; None: the spool holds none, so nothing can be
    told apart, and nothing is judged). Pure."""
    if oldest_ms is None:
        return []
    return [
        row for row in rows
        if row.get("announced_ms") is not None
        and row.get("status") == "ready"
        and row.get("kind") in (*kinds.REPORT_KINDS, *kinds.NOTICE_KINDS)
        and row.get("kind") != UNSENT_KIND
        and int(row["id"]) not in lined
        and int(row["announced_ms"]) >= oldest_ms + UNSENT_MARGIN_MS
    ]  # fmt: skip


def _lined(events: list[Any]) -> tuple[set[int], int | None]:
    """The reports the spool's lines name, and when its oldest report line was made (epoch ms;
    None when it holds none)."""
    reported = [e for e in events if e.kind == "report"]
    lined = {int(e.fact("report")) for e in reported if e.fact("report").isdecimal()}
    return lined, int(min(e.at for e in reported) * 1000) if reported else None


async def tell_unsent(service: Any, now: int) -> int:
    """Find the reports claimed but never sent (``unsent_claims``) and, in one transaction,
    mark each not sent with the reason the Reports page shows, keep one message naming them all
    and announce it to the desk: told once on Telegram. A line that cannot be written rolls all
    of it back, to be found again. Returns how many were found.

    The claims are read before the spool (v0.25.0 review M1): a claim committed before that read
    had its line on the disk before it committed, so the spool read after it holds the line. Read
    the other way round, a report another job announced between the two reads (the brief's late
    build at a start, a day level) was found claimed with no line, marked not sent and named in
    the message, while the desk sent it. The write then decides again from its own rows and a
    spool read inside its transaction: the store thread runs the journal's writes one at a time,
    so no claim commits while it decides."""
    spool = spool_of(service)
    claimed = await _thread(lambda: service.store.read(OWNER, lambda tx: tx.rows(
        "report", status="ready")))  # fmt: skip
    lined, oldest_ms = _lined(await _thread(lambda: read_events(spool)))
    if not unsent_claims(claimed, lined, oldest_ms):
        return 0

    def write(tx):
        found = unsent_claims(tx.rows("report", status="ready"), *_lined(read_events(spool)))
        if not found:
            return 0  # each one's line, or the desk's outcome, came meanwhile
        for row in found:
            told = [*(row.get("delivery") or []),
                    {"channel": "telegram", "status": "not_sent", "reason": words.UNSENT_REASON,
                     "at": now}][-10:]  # fmt: skip
            tx.touch("report", row["id"], {"status": "not_sent", "delivery": told,
                                           "told_ms": now}, now)  # fmt: skip
        order = sorted(found, key=lambda row: (row["built_ms"], row["id"]))
        text = words.unsent(ist_day(now), [(row["kind"], row["period_key"]) for row in order])
        made = tx.insert("report", {"kind": UNSENT_KIND, "period_key": f"{now}",
                                    "built_ms": now, "text": text,
                                    "rows": {"reports": [row["id"] for row in found]}},
                         now)  # fmt: skip
        tx.touch("report", made["id"], {"announced_ms": now, "announced_partial": False}, now)
        if not announce_report(service, made["id"], UNSENT_KIND, now, None, False,
                               made["created_at"]):  # fmt: skip
            raise _NoLine
        return len(found)

    try:
        told = await _thread(lambda: service.store.write(OWNER, write))
    except _NoLine:
        raise RuntimeError("the message about reports not sent could not be written") from None
    if told == 1:
        log.warning("1 report was kept but never sent (a stop as it was handed to Telegram); it "
                    "is marked not sent on the Reports page and the owner is told once")  # fmt: skip
    elif told:
        log.warning("%d reports were kept but never sent (a stop as each was handed to Telegram); "
                    "each is marked not sent on the Reports page and the owner is told once",
                    told)  # fmt: skip
    return told


async def unsent_job(service: Any) -> None:
    """Once at each start: ``tell_unsent``. A read or a write that fails (the message's line
    cannot be written, say) is tried again a minute later, for as long as it fails; its cause is
    logged with the traceback at most once in UNSENT_LOG_EVERY_MS, with how many tries failed
    since the last line (v0.25.0 review L5: a full traceback every minute). Once it has looked,
    the job ends."""
    said, quiet = None, 0
    while True:
        try:
            await tell_unsent(service, service.clock())
            return
        except Exception:
            now = service.clock()
            if said is None or now - said >= UNSENT_LOG_EVERY_MS:
                log.exception("the reports never sent could not be looked for; it is tried again "
                              "every minute%s", f" ({words.plural(quiet, 'more try', 'more tries')} "
                              "failed since the last line)" if quiet else "")  # fmt: skip
                said, quiet = now, 0
            else:
                quiet += 1
        await asyncio.sleep(UNSENT_RETRY_S)


# ---- the jobs --------------------------------------------------------------------------------
async def brief_job(service: Any, today: int, now: int, late: bool) -> str:
    if not await report_switch(service, "brief_on"):
        return "the morning brief is switched off"
    report_id = await build_brief(service, today, now)
    return f"brief {report_id} kept"


def register_jobs() -> None:
    register_job("brief", brief_job)
    from .service import job

    job("unsent")(unsent_job)  # once at each start, then it ends
