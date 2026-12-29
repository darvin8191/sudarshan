"""The ops of the sealed local API (M9.1, design 6.3): what the /screener page asks the service.

Each op is an ``async def (ctx, args)`` registered in ``ops.REGISTRY``; ``ctx`` is the service
(``settings``, ``store``, ``clock``, ``parts``). Every store call goes through ``store.read`` or
``store.write`` and so runs on the store thread; an op never writes SQLite from the loop (S13).
A refused request is an ``ApiError`` whose message is the owner's sentence and whose ``field``
names the line of the screen it is about (``SpecError``).

The answers take the shapes the page's ``frontend/src/sudarshan/screener/types.ts`` reads
(``ScreenerState``, ``ScreenRow``, ``Results``, ``ResultRow``, ``RunRow``, ``Preview``,
``PresetCard``, ``UniverseOption``, ``Today``, ``MemberRow``); every sentence in them is built
by ``words.py`` and shown as it came.

Live facts (whether the market trades, the feed's condition, loading counts) come from the
runtime's parts when they are registered (SV5: ``ctx.parts["engine"]`` answering
``engine_facts(now)``, ``ctx.parts["source"]`` answering a preview); without them the engine line
is built from the sessions and the store alone, which is what a service without a feed link can
honestly say.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from sudarshan.alerts.market.sessions import day_key, epoch_ms, key_day, sessions_of
from sudarshan.autologin.schedule import IST
from sudarshan.portfolio.imports.csvutil import BOM, plain_or_guarded

from . import alerting as al
from . import catalog as cat
from . import chains, events, lists, presets, rollover, scheduler, spec, words
from . import membership as mem
from . import runs as runs_module
from .contract import EVENT_STATE, MEMBERSHIP_ACTIONS, SCREEN_ACTIONS, WORDS
from .history.m15 import KEEP_SESSIONS as KEPT_SESSIONS_15
from .history.reader import past_sessions, sessions_15  # M9.1 D4
from .operand import SpecError
from .ops import ApiError, op
from .store import OWNER, NotFound, StoreError, Tx, VersionConflict
from .types import DAY

log = logging.getLogger("sudarshan.screener")

SEGMENTS_OF = {
    "fno_stocks": frozenset({"NSE_EQ", "NSE_EQ+auction"}),
    "index_list": frozenset({"NSE_EQ", "NSE_EQ+auction"}),
    "fno_futures": frozenset({"NSE_FO"}),
    "index_futures": frozenset({"NSE_FO"}),
    "options": frozenset({"NSE_FO"}),
    "indices": frozenset({"NSE_INDEX"}),
    "watchlist": frozenset({"NSE_EQ", "NSE_EQ+auction", "NSE_FO", "NSE_INDEX"}),
}
UNIVERSE_LABELS = {
    "fno_stocks": "F&O stocks",
    "fno_futures": "Stock futures",
    "index_futures": "Index futures",
    "indices": "Indices",
    "options": "Option strikes",
    "index_list": "NIFTY list",
    "watchlist": "A watchlist",
}
NOT_FOLLOWED = "Checked after the close only: this list is not followed tick by tick."
VALUES_GONE = "Values are kept for 7 days; the list for 100 days."
PREVIEW_WAITS = "Preview needs the screener's price feed, which is not connected yet."
MEMBER_MOVED = (
    "This instrument changed with the latest check. Nothing was saved; look at it again, then "
    "repeat the change."
)
RUNS_PAGE = 30
RUNS_PAGE_MAX = 200
VALUE_COLUMNS = 2


# ---- helpers ---------------------------------------------------------------------------------------
def _store(ctx):
    if ctx.store is None:
        raise ApiError.of("unavailable", WORDS["not_answering"])
    return ctx.store


def _int(args: Mapping[str, Any], name: str, *, required: bool = True) -> int | None:
    value = args.get(name)
    if value is None:
        if required:
            raise ApiError.of("bad_request", WORDS["unreadable"])
        return None
    if value.__class__ is not int or value < 0:
        raise ApiError.of("bad_request", WORDS["unreadable"])
    return value


def _spec(raw, ctx=None) -> tuple[dict, Any]:
    try:
        built = spec.build(raw)
    except SpecError as exc:
        raise ApiError.of("refused", exc.message, exc.field) from None
    _list_there(built[0], ctx)
    return built


def _list_there(stored: Mapping[str, Any], ctx=None) -> None:
    """A screen on a NIFTY list that is not here (NIFTY 100, 200 and 500 until the owner gives
    their files) is refused in words when it is saved, previewed or resumed: Active, its universe
    could never be built."""
    where = stored["universe"]
    if where["kind"] != "index_list":
        return
    there = lists.of(ctx).there()
    if where["id"] not in there:
        names = [cat.INDEX_LISTS[k][0] for k in cat.INDEX_LISTS if k in there]
        raise ApiError.of(
            "refused", words.list_missing_words(cat.INDEX_LISTS[where["id"]][0], names), "universe"
        )


def _moved(ctx) -> None:
    """The active screens or what they look at changed: the feed job rebuilds the universes and
    the claims at its next tick, not at the next midnight (release review HIGH-2)."""
    changed = getattr(ctx, "screens_changed", None)
    if callable(changed):
        changed()


def _translate(call):
    """Run a store call; the store's own refusals become the contract's codes."""
    try:
        return call()
    except NotFound as exc:
        raise ApiError.of("not_found", str(exc)) from None
    except VersionConflict as exc:
        raise ApiError.of("version_conflict", str(exc)) from None
    except StoreError as exc:
        raise ApiError.of("unavailable", str(exc)) from None


def sched_screen(row: Mapping[str, Any]) -> scheduler.Screen:
    stored = row["spec"]
    run = stored["run"]
    tf = run.get("tf", DAY)
    return scheduler.Screen(
        row["id"],
        row["version"],
        run["on"],
        tf if isinstance(tf, int) else 0,
        SEGMENTS_OF.get(stored["universe"]["kind"], frozenset({"NSE_EQ"})),
        row.get("updated_at") or 0,  # every change moves the version (store.screen_change)
    )


def _sessions(ctx, now: int):
    """Today's sessions from the calendar (an empty mapping when today does not trade)."""
    today = datetime.fromtimestamp(now / 1000, IST).date()
    calendar = ctx.ensure_calendar()
    return sessions_of(
        today, trading_day=calendar.is_trading_day(today), window=events.day_window(calendar, today)
    )


def _session_key(now: int) -> int:
    return day_key(datetime.fromtimestamp(now / 1000, IST).date())


def _sessions_on(ctx, day):
    calendar = ctx.ensure_calendar()
    return sessions_of(
        day, trading_day=calendar.is_trading_day(day), window=events.day_window(calendar, day)
    )


def waits_for(
    ctx, rows: Iterable[Mapping[str, Any]]
) -> Callable[[scheduler.Screen], scheduler.Waits] | None:
    """What the run loop asks of the screens' members, for the next check to read a held 15:30
    check as its hold's end (review N8): the same ``waits_of`` the runner uses, over the live
    source's members. None without a source (nothing is held then)."""
    source = ctx.parts.get("source")
    if source is None or not hasattr(source, "members"):
        return None
    by_id = {row["id"]: row for row in rows}
    printed_at = getattr(source, "printed_at", None) or (lambda member: 0)

    def waits(screen: scheduler.Screen) -> scheduler.Waits:
        row = by_id.get(screen.id)
        if row is None:
            return scheduler.NO_WAITS
        members = source.members(row["spec"]["universe"])
        return scheduler.waits_of(members, printed_at, getattr(source, "follows", None))

    return waits


def next_check(
    ctx,
    now: int,
    active: Sequence[scheduler.Screen],
    sessions,
    waits: Callable[[scheduler.Screen], scheduler.Waits] | None = None,
) -> int | None:
    """When the active screens check next: today, or the next trading day's first check
    ("Market closed · next check Mon 09:30"); None with no active screen. A check held for its
    prints or an index's closing value reads as the moment its hold ends (``waits``)."""
    if not active:
        return None
    found = scheduler.next_at(active, sessions, now, waits)
    if found is None:
        found = scheduler.next_trading_boundary(
            active, now, sessions_of=lambda day: _sessions_on(ctx, day)
        )
    return found


def engine_of(
    ctx, now: int, active: Sequence[scheduler.Screen], sessions=None, waits=None
) -> words.Engine:
    """The runtime's facts when it has them, else sessions and store; the next check either way
    (MEDIUM-3)."""
    facts = ctx.parts.get("engine")
    sessions = _sessions(ctx, now) if sessions is None else sessions
    base: dict[str, Any] = {"now": now, "enabled": ctx.enabled}
    if facts is not None and hasattr(facts, "engine_facts"):
        base.update(facts.engine_facts(now))
    else:
        base["trading"] = any(s.start <= now < s.end for s in sessions.values())
        base["feed"] = "not_linked"  # no feed link registered: never claim real time (rule 7)
    base["next_at"] = next_check(ctx, now, active, sessions, waits)
    return words.Engine(**{k: v for k, v in base.items() if k in words.Engine.__dataclass_fields__})


def engine_line(
    ctx, now: int, active: Sequence[scheduler.Screen], sessions=None, waits=None
) -> dict[str, Any]:
    """The line under the header, e.g. 'Real-time · next check 10:45'."""
    engine = engine_of(ctx, now, active, sessions, waits)
    state = words.engine_state(engine)
    return {
        "state": state,
        "line": words.engine_words(engine),
        "real_time": state == words.REAL_TIME,
        "next_at": engine.next_at,
    }


def _change_pct(ltp, cp) -> float | None:
    if not isinstance(ltp, int) or not isinstance(cp, int) or not cp:
        return None
    value = (Decimal(ltp) - Decimal(cp)) * 100 / Decimal(cp)
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def _label(operand: Mapping[str, Any]) -> str:
    if "field" in operand:
        return (
            cat.FIELDS[operand["field"]].words
            if operand["field"] in cat.FIELDS
            else operand["field"]
        )
    if "ind" in operand:
        return str(operand["ind"]).upper()
    if "oi" in operand:
        found = cat.OI.get(operand["oi"])
        if found is not None and not found.windowed:
            return found.words
        return "OI" if operand["oi"] == "buildup" else "OI change"
    if "opt" in operand:
        found = operand["opt"]
        return cat.opt_label(found, operand.get("side", "")) if found in cat.OPT else str(found)
    if "event" in operand:
        spec = cat.EVENTS.get(operand["event"])
        return spec.words if spec else "days"
    if "breadth" in operand:
        found = cat.BREADTH.get(operand["breadth"])
        return found.words if found else "breadth"
    if "math" in operand:
        return "value"
    return ""


def _clauses(node) -> list[dict]:
    if isinstance(node, dict) and "id" in node and "left" in node:
        return [node]
    out = []
    if isinstance(node, dict):
        for key in ("all", "any", "none"):
            for child in node.get(key, ()):
                out.extend(_clauses(child))
        if "not" in node:
            out.extend(_clauses(node["not"]))
    return out


def values_text(
    stored: Mapping[str, Any], found: Mapping[str, Any] | None, only: Sequence[str] | None = None
) -> str:
    """'RSI 61.2 · OI +4.1%': the first two clause values of a match, labelled (``only``: the
    clauses a dashboard widget chose, in its order)."""
    if not found:
        return ""
    parts = []
    clauses = _clauses(stored.get("where"))
    if only:
        by_id = {c["id"]: c for c in clauses}
        clauses = [by_id[i] for i in only if i in by_id]
    for clause in clauses:
        value = found.get(clause["id"])
        if isinstance(value, dict) and value.get("l") is not None:
            left = clause["left"]
            of_oi = cat.OI.get(left.get("oi"))
            # a share is said in percent, so it is never read as a count
            share = "breadth" in left or (of_oi is not None and not of_oi.windowed)
            parts.append(f"{_label(left)} {value['l']}{'%' if share else ''}".strip())
        if len(parts) == VALUE_COLUMNS:
            break
    return " · ".join(parts)


def run_row(run: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "id": run["id"],
        "screen_id": run["screen_id"],
        "at": run["candle_end"],
        "candle": f"{words.hm(run['candle_start'])} to {words.hm(run['candle_end'])}",
        "matches": run["matched"],
        "entered": run["entered"],
        "exited": run["exited"],
        "missing": run["missing"],
        "not_checked": run["not_checked"],
        "status": run["status"],
        "marks": list(words.mark_words(run.get("marks"))),
        "alerts": (run.get("marks") or {}).get("alerts"),
    }


def _chip_of(row: Mapping[str, Any], *, now: int, last_run: int, grace: mem.Grace, screen: str):
    found = mem.Row(**{n: row[n] for n in mem.Row.__dataclass_fields__ if n in row})
    chip = words.chip(found, now=now, last_run=last_run, grace=grace, screen=screen)
    return asdict(chip) if chip is not None else None


def result_rows(
    stored: Mapping[str, Any],
    screen_name: str,
    run: Mapping[str, Any] | None,
    changes: Sequence[Mapping[str, Any]],
    values: Mapping[str, Any],
    members: Sequence[Mapping[str, Any]],
    now: int,
    value_clauses: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(rows, not_checked) of a run: every instrument that matched, best ranked first, with its
    membership chip; the not-checked count, its reasons and its groups (runs.not_checked_of)."""
    grace = mem.Grace.of((stored.get("target") or {}).get("grace"))
    order = (stored.get("rank") or {}).get("order", "desc")
    by_key = {m["key"]: m for m in members}
    entries = {c["key"]: c for c in changes if c["change"] == "in"}
    # members matching now that this run did not list as "in" (a later run of the day): keep them
    for member in members:
        if member["status"] == mem.ACTIVE and member["key"] not in entries:
            entries[member["key"]] = {
                "key": member["key"],
                "symbol": member["symbol"],
                "exchange": member["exchange"],
            }

    def best(entry: Mapping[str, Any]) -> tuple:
        """As the screen ranks (MEDIUM-2): the run's own rank value, else the member's score."""
        found = values.get(entry["key"]) or {}
        rank = found["_rank"] if "_rank" in found else (by_key.get(entry["key"]) or {}).get("score")
        return mem.best_first(rank, entry["symbol"], entry["key"], order)

    ranked = sorted(entries.values(), key=best)
    rows = []
    for position, change in enumerate(ranked, start=1):
        found = values.get(change["key"]) or {}
        member = by_key.get(change["key"])
        rows.append(
            {
                "member_id": member["id"] if member else None,
                "key": change["key"],
                "symbol": change["symbol"],
                "exchange": change["exchange"],
                "rank": position,
                "values": values_text(stored, found, value_clauses),
                "forming": bool(found.get("_forming")),
                "chip": _chip_of(
                    member,
                    now=now,
                    last_run=run["id"] if run else 0,
                    grace=grace,
                    screen=screen_name,
                )
                if member
                else None,
                "ltp": found.get("_ltp"),
                "change_pct": _change_pct(found.get("_ltp"), found.get("_cp")),
            }
        )
    return rows, runs_module.not_checked_of(run, changes, values)


def screen_row(
    tx: Tx, row: Mapping[str, Any], now: int, session: int, next_at: int | None
) -> dict[str, Any]:
    state = tx.state(row["id"]) or {}
    latest = tx.latest_run(row["id"])
    entered_today = sum(
        r["entered"]
        for r in tx.runs_page(row["id"], None, 400)
        if r["session"] == session and r["status"] == "done"
    )
    target = row["spec"].get("target") or {}
    list_id = state.get("list_id") or target.get("list_id") or 0
    added = sum(
        1
        for m in tx.memberships(screen_id=row["id"], list_id=list_id)
        if m["added_by_screener"] and m["in_list"]
    )
    return {
        "id": row["id"],
        "version": row["version"],
        "name": row["name"],
        "status": row["status"],
        "status_reason": row.get("status_reason"),
        "where": presets.where(row["spec"]),
        "spec": row["spec"],
        "matches": latest["matched"] if latest else 0,
        "entered_today": entered_today,
        "added_count": added,
        "target_name": state.get("list_name")
        or (target.get("create_name") if target and not list_id else None),
        "list_id": list_id or None,
        "next_check": f"next check {words.when(next_at, now)}"
        if next_at and row["status"] == "active"
        else None,
        "last_run_id": latest["id"] if latest else 0,
        "alerts": words.alerts_words(
            al.Policy.of(row["spec"].get("alerts")), paused=bool(state.get("alerts_paused"))
        ),
        "alerts_paused": bool(state.get("alerts_paused")),
        # runs that raised an alert he has not looked at (GA7.6); opening the screen clears them
        "unseen_alerts": tx.alerts_unseen().get(row["id"], 0),
        "updated_at": row["updated_at"],
    }


# ---- the ops -----------------------------------------------------------------------------------------
#: How often the engine line is looked at for a change to push (the page's line follows it).
ENGINE_TICK_S = 1.0


async def run_engine_push(service, *, tick_s: float = ENGINE_TICK_S) -> None:
    """The job: the engine line pushed to an open page whenever it changes
    (``sudarshan_screener_state``, design 4.5), so it never stays "Real-time" after the feed
    stops or the market closes while the page is open (release review MEDIUM-3)."""
    last: dict[str, Any] | None = None
    while True:
        try:
            last = engine_push(service, last)
        except StoreError:
            log.warning("the engine line could not be read for the page")
        except Exception:
            log.exception("the engine line push failed")
        await asyncio.sleep(tick_s)


def engine_push(service, last: dict[str, Any] | None) -> dict[str, Any]:
    """One look at the engine line: a push is queued when it differs from ``last``."""
    now = service.clock()
    sessions = _sessions(service, now)
    rows = service.store.read(
        OWNER, lambda tx: [r for r in tx.screens() if r["status"] == "active"]
    )
    line = engine_line(
        service, now, [sched_screen(r) for r in rows], sessions, waits_for(service, rows)
    )
    if last is None or (line["state"], line["line"]) != (last["state"], last["line"]):
        payload = {"_event": EVENT_STATE, "engine": line, "screens": [], "removed": []}
        service.store.write(
            OWNER, lambda tx: tx.outbox_add("push", "engine", payload, now, coalesce=True)
        )
    return line


@op("state")
async def state(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    now = ctx.clock()
    store = _store(ctx)
    sessions = _sessions(ctx, now)
    session = _session_key(now)

    def read(tx: Tx):
        screens = tx.screens()
        active = [sched_screen(r) for r in screens if r["status"] == "active"]
        waits = waits_for(ctx, screens)
        rows = []
        for row in screens:
            next_at = (
                scheduler.next_at([sched_screen(row)], sessions, now, waits)
                if row["status"] == "active"
                else None
            )
            rows.append(screen_row(tx, row, now, session, next_at))
        newest = tx.runs_page_all(1)
        return rows, active, (newest[0]["id"] if newest else 0), waits

    rows, active, last_run_id, waits = _translate(lambda: store.read(OWNER, read))
    intraday = sum(1 for r in rows if r["status"] == "active" and r["spec"]["run"]["on"] == "close")
    return {
        "enabled": True,
        "engine": engine_line(ctx, now, active, sessions, waits),
        "screens": rows,
        "limits": {
            "active": ctx.settings.max_active,
            "active_used": intraday,
            "max_keys": ctx.settings.max_keys,
        },
        "last_run_id": last_run_id,
        "server_time": now,
        "past": past_state(ctx),
    }


def past_state(ctx) -> dict[str, Any]:
    """Whether the days before today are kept, and what a line on minute candles rests on (M9.1
    D4): the page says it where the candles of a condition are picked."""
    held = sessions_15(ctx)
    return {
        "on": held is not None,
        "sessions_15": held or 0,
        "words": words.rests_words(held is not None, held or 0, KEPT_SESSIONS_15),
    }


def _summary(ctx, tx: Tx, row: Mapping[str, Any], now: int) -> dict[str, Any]:
    sessions = _sessions(ctx, now)
    next_at = (
        scheduler.next_at([sched_screen(row)], sessions, now, waits_for(ctx, [row]))
        if row["status"] == "active"
        else None
    )
    return screen_row(tx, row, now, _session_key(now), next_at)


def _target_of(stored: Mapping[str, Any]) -> tuple:
    """Which list a screen feeds, as the owner chose it: an existing list, a new one by name,
    or none."""
    target = stored.get("target") or {}
    return target.get("list_id"), target.get("create_name")


def _within_limit(ctx, tx: Tx, screen_id: int | None) -> None:
    """Refuse a screen that would make more than the limit check during the day at once
    (SUDARSHAN_SCREENER_MAX_ACTIVE), for a create, a resume and an edit alike (MEDIUM-8)."""
    busy = sum(
        1
        for r in tx.screens()
        if r["id"] != screen_id and r["status"] == "active" and r["spec"]["run"]["on"] == "close"
    )
    if busy >= ctx.settings.max_active:
        raise ApiError.of(
            "refused",
            f"Up to {ctx.settings.max_active} screens can check during the day at once. "
            "Pause one, or make this one run after the close.",
            "run",
        )


def _same_universe(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return {k: v for k, v in a.items() if v is not None} == {
        k: v for k, v in b.items() if v is not None
    }


def _needs_of(stored: Mapping[str, Any]) -> list[dict]:
    """The indices and option windows a screen's lines read (chains.needs)."""
    from .runtime import plan_of

    plan = plan_of(stored)
    return chains.needs(plan, stored["universe"]) if plan is not None else []


async def over_keys(
    ctx, stored: Mapping[str, Any], screen_id: int | None
) -> tuple[int, int] | None:
    """(the instruments the screener would follow, its limit) when this screen, Active beside
    the others, would pass ``SUDARSHAN_SCREENER_MAX_KEYS``: its universe and the indices and
    option windows its lines read (chains.needs) are counted. None when it would not, when it
    adds no instrument (another Active screen already looks at the same ones), or when the count
    cannot be worked out now (no price source in this process, the master being downloaded, a
    list that cannot be read): a save is never refused on a guess, and a run past the limit
    still says "Not checked: past the N instruments" (GA7.3)."""
    source = ctx.parts.get("source")
    count = getattr(source, "keys_with", None)
    if not callable(count) or ctx.store is None:
        return None
    from .runtime import plan_of

    try:
        # awaited on the store thread: the loop seals bars and makes runs meanwhile (v0.20.0
        # server review: this was the last store read an op made on the loop for the key limit)
        others = await ctx.store.aread(
            OWNER,
            lambda tx: [
                r["spec"] for r in tx.screens() if r["status"] == "active" and r["id"] != screen_id
            ],
        )
        specs = chains.with_needs((s["universe"], plan_of(s)) for s in others)
        mine = chains.with_needs([(stored["universe"], plan_of(stored))])
        total = await count(specs, mine)
        limit = ctx.settings.max_keys
        if total is None or total <= limit:
            return None
        without = await count(specs)
    except StoreError:
        return None
    if without is not None and without >= total:
        return None
    return total, limit


async def _within_keys(ctx, stored: Mapping[str, Any], screen_id: int | None) -> None:
    over = await over_keys(ctx, stored, screen_id)
    if over is not None:
        rolls = await _rolls(ctx, stored)
        raise ApiError.of("refused", words.over_keys_words(*over, rolls), "universe")


async def _rolls(ctx, stored: Mapping[str, Any]) -> int:
    """How many futures a screen's Rollover line adds to its own list (0: it has no such line)."""
    extra = [s for s in _needs_of(stored) if s["kind"] == rollover.ROLL]
    if not extra:
        return 0
    count = ctx.parts["source"].keys_with
    both, alone = await count([stored["universe"], *extra]), await count([stored["universe"]])
    return max(0, both - alone) if both is not None and alone is not None else 0


@op("create")
async def create(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    stored, _plan = _spec(args.get("spec"), ctx)
    status = args.get("status", "active")
    if status not in ("active", "paused"):
        raise ApiError.of("bad_request", WORDS["unreadable"])
    request_id = args.get("request_id")
    if request_id is not None and (
        request_id.__class__ is not str or not 0 < len(request_id) <= 64
    ):
        raise ApiError.of("bad_request", WORDS["unreadable"])
    now = ctx.clock()
    store = _store(ctx)
    if status == "active":
        # a resend of a save already made is answered with the screen, never refused
        resent = request_id is not None and _translate(
            lambda: store.read(OWNER, lambda tx: tx.screen_by_request(request_id))
        )
        if not resent:
            await _within_keys(ctx, stored, None)

    def make(tx: Tx):
        if request_id is not None:
            have = tx.screen_by_request(request_id)
            if have is not None:
                return _summary(ctx, tx, have, now)
        if status == "active" and stored["run"]["on"] == "close":
            _within_limit(ctx, tx, None)
        return _summary(
            ctx, tx, tx.screen_insert(stored["name"], stored, status, now, request_id), now
        )

    made = _translate(lambda: store.write(OWNER, make))
    _moved(ctx)
    return made


@op("update")
async def update(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    version = _int(args, "version")
    action = args.get("action")
    if action not in SCREEN_ACTIONS:
        raise ApiError.of("bad_request", WORDS["unreadable"])
    stored = _spec(args.get("spec"), ctx)[0] if action == "edit" else None
    now = ctx.clock()
    store = _store(ctx)
    if action in ("edit", "resume"):
        # the key limit, for a screen that would start following instruments or follow others:
        # an Active screen whose universe stays as it is adds nothing and is never refused
        held = _translate(lambda: store.read(OWNER, lambda tx: tx.screen(screen_id)))
        if held is not None and held["version"] == version:
            wanted = stored or held["spec"]
            starts = action == "resume" and held["status"] != "active"
            if starts:
                _list_there(wanted, ctx)
            moves = (  # a new universe, or lines that read another index or option window
                action == "edit"
                and held["status"] == "active"
                and (
                    not _same_universe(held["spec"]["universe"], wanted["universe"])
                    or _needs_of(held["spec"]) != _needs_of(wanted)
                )
            )
            if starts or moves:
                await _within_keys(ctx, wanted, screen_id)

    def change(tx: Tx):
        before = tx.screen(screen_id)
        if before is not None and before["version"] == version:
            status = "active" if action == "resume" else before["status"]
            run_on = (stored or before["spec"])["run"]["on"]
            counted = before["status"] == "active" and before["spec"]["run"]["on"] == "close"
            if action in ("edit", "resume") and status == "active" and run_on == "close":
                if (
                    not counted
                ):  # it would start checking during the day: the same limit as a create
                    _within_limit(ctx, tx, screen_id)
        if action == "edit":
            row = tx.screen_change(
                screen_id, version, {"spec": stored, "name": stored["name"]}, now
            )
            if before is not None and _target_of(before["spec"]) != _target_of(stored):
                # a new target list, or none: the list made for the old target is not this
                # screen's any more (MEDIUM-10); its rows and items stay where they are
                tx.state_put(screen_id, now, list_id=None, list_name=None)
        elif action in ("pause", "resume"):
            row = tx.screen_change(
                screen_id, version, {"status": "active" if action == "resume" else "paused"}, now
            )
        else:
            row = tx.screen_change(screen_id, version, {}, now)  # the version moves with the state
            tx.state_put(screen_id, now, alerts_paused=(action == "alerts_off"))
        return _summary(ctx, tx, row, now)

    changed = _translate(lambda: store.write(OWNER, change))
    if action in ("edit", "pause", "resume"):
        _moved(ctx)
    return changed


@op("delete")
async def delete(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    remove_added = bool(args.get("remove_added"))
    now = ctx.clock()
    store = _store(ctx)

    def remove(tx: Tx):
        row = tx.screen(screen_id)
        if row is None:
            raise NotFound()
        state_row = tx.state(screen_id) or {}
        list_id = state_row.get("list_id") or (row["spec"].get("target") or {}).get("list_id") or 0
        left = 0
        if remove_added and list_id:
            # the list sync takes out what the screener put in and no other screen still wants;
            # the answer counts exactly those (release review HIGH-6)
            others = {
                m["key"]
                for m in tx.memberships(list_id=list_id)
                if m["screen_id"] != screen_id and m["status"] in (mem.ACTIVE, mem.MISSING)
            }
            for found in tx.memberships(screen_id=screen_id, list_id=list_id):
                if not found["added_by_screener"]:
                    continue
                if found["status"] in (mem.ACTIVE, mem.MISSING):
                    gone = {**found, "status": mem.EXITED, "pinned": False, "exited_at": now}
                    tx.membership_put(screen_id, list_id, gone, now)
                if found["in_list"] and found["key"] not in others:
                    left += 1
            tx.outbox_add(
                "list_sync",
                f"{screen_id}:{list_id}",
                {"screen_id": screen_id, "list_id": list_id, "create_name": None},
                now,
                coalesce=True,
            )
        tx.screen_remove(screen_id, now)
        return {"deleted": screen_id, "removed_from_list": left}

    deleted = _translate(lambda: store.write(OWNER, remove))
    _moved(ctx)
    return deleted


@op("preview")
async def preview(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    if "spec" in args:
        stored, plan = _spec(args.get("spec"), ctx)
    else:
        screen_id = _int(args, "screen_id")
        store = _store(ctx)
        row = _translate(lambda: store.read(OWNER, lambda tx: tx.screen(screen_id)))
        if row is None:
            raise ApiError.of("not_found", WORDS["gone"])
        stored, plan = _spec(row["spec"], ctx)
    source = ctx.parts.get("source")
    if source is not None and hasattr(source, "preview"):
        return {**await source.preview(plan, stored, ctx.clock()), "spec": stored}
    return {
        "label": PREVIEW_WAITS,
        "count": 0,
        "first": [],
        "not_checked": {"count": 0, "reasons": []},
        "needs": {str(tf): count for tf, count in plan.need.items()},
        "spec": stored,
    }


@op("results")
async def results(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    now = ctx.clock()
    store = _store(ctx)

    def read(tx: Tx):
        row = tx.screen(screen_id)
        if row is None:
            raise NotFound()
        state_row = tx.state(screen_id) or {}
        latest = tx.latest_run(screen_id)
        list_id = state_row.get("list_id") or (row["spec"].get("target") or {}).get("list_id") or 0
        members = tx.memberships(screen_id=screen_id, list_id=list_id)
        values = tx.run_values(latest["id"]) if latest else {}
        changes = tx.run_changes(latest["id"]) if latest else []
        rows, not_checked = result_rows(
            row["spec"], row["name"], latest, changes, values, members, now
        )
        return {
            "screen_id": screen_id,
            "run": run_row(latest),
            "rows": rows,
            "not_checked": not_checked,
            # M9.13 (v0.18.0): how fresh the run's ex-dates were, when it counted days to one
            "ex_dates": words.ex_dates_words(latest.get("marks") if latest else None),
        }

    return _translate(lambda: store.read(OWNER, read))


@op("runs")
async def runs(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    before = _int(args, "before", required=False)
    limit = min(_int(args, "limit", required=False) or RUNS_PAGE, RUNS_PAGE_MAX)
    store = _store(ctx)

    def read(tx: Tx):
        if tx.screen(screen_id) is None:
            raise NotFound()
        page = tx.runs_page(screen_id, before, limit)
        return {"runs": [run_row(r) for r in page], "more": len(page) == limit}

    return _translate(lambda: store.read(OWNER, read))


@op("run")
async def run(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    run_id = _int(args, "id")
    now = ctx.clock()
    store = _store(ctx)

    def read(tx: Tx):
        found = tx.run(run_id)
        if found is None:
            raise ApiError.of("not_found", "This check is no longer in the history.")
        screen = tx.screen(found["screen_id"])
        stored = screen["spec"] if screen else {"where": None}
        values = tx.run_values(run_id)
        own = tx.run_changes(run_id)
        changes = [c for c in own if c["change"] == "not_checked"] + _match_set(tx, found, values)
        rows, not_checked = result_rows(
            stored, screen["name"] if screen else "", found, changes, values, [], now
        )
        return {
            "screen_id": found["screen_id"],
            "run": run_row(found),
            "rows": rows,
            "not_checked": not_checked,
            "values_note": None if values or not rows else VALUES_GONE,
        }

    return _translate(lambda: store.read(OWNER, read))


def _match_set(tx: Tx, run: Mapping[str, Any], values: Mapping[str, Any]) -> list[dict]:
    """A past run's whole match set as "in" rows (MEDIUM-1): from its values while they are
    kept (every match has its own), else replayed from the day's first run, which records every
    match, and the later runs' changes up to this one."""
    hits = {
        k: v
        for k, v in values.items()
        if k != runs_module.NOT_CHECKED_KEY and "_not_checked" not in v
    }
    if hits and all("_symbol" in v for v in hits.values()):
        return [
            {"key": k, "symbol": v["_symbol"], "exchange": v["_exchange"], "change": "in"}
            for k, v in hits.items()
        ]
    held: dict[str, dict] = {}
    for change in tx.session_changes(run["screen_id"], run["session"], run["id"]):
        if change["change"] == "in":
            held[change["key"]] = change
        elif change["change"] == "out":
            held.pop(change["key"], None)
    return list(held.values())


@op("runs_since")
async def runs_since(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    after = _int(args, "after", required=False) or 0
    limit = min(_int(args, "limit", required=False) or RUNS_PAGE, RUNS_PAGE_MAX)
    store = _store(ctx)
    page = _translate(lambda: store.read(OWNER, lambda tx: tx.runs_since(after, limit)))
    return {"runs": [run_row(r) for r in page], "more": len(page) == limit}


def member_row(tx: Tx, found: Mapping[str, Any], now: int) -> dict[str, Any]:
    screen = tx.screen(found["screen_id"])
    stored = screen["spec"] if screen else {}
    latest = tx.latest_run(found["screen_id"])
    grace = mem.Grace.of((stored.get("target") or {}).get("grace"))
    return {
        **found,
        "chip": _chip_of(
            found,
            now=now,
            last_run=latest["id"] if latest else 0,
            grace=grace,
            screen=screen["name"] if screen else "",
        ),
    }


@op("membership")
async def membership(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    list_id = _int(args, "list", required=False)
    screen_id = _int(args, "screen", required=False)
    if list_id is None and screen_id is None:
        raise ApiError.of("bad_request", WORDS["unreadable"])
    now = ctx.clock()
    store = _store(ctx)

    def read(tx: Tx):
        # a deleted screen's rows are kept for the history, never shown as its chips
        live = {s["id"] for s in tx.screens()}
        return [
            member_row(tx, r, now)
            for r in tx.memberships(screen_id, list_id)
            if r["screen_id"] in live
        ]

    rows = _translate(lambda: store.read(OWNER, read))
    return {"rows": rows}


@op("membership_update")
async def membership_update(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    member_id = _int(args, "id")
    version = _int(args, "version")
    action = args.get("action")
    if action not in MEMBERSHIP_ACTIONS:
        raise ApiError.of("bad_request", WORDS["unreadable"])
    now = ctx.clock()
    store = _store(ctx)
    move = {"pin": mem.pin, "unpin": mem.unpin, "dismiss": mem.dismiss, "restore": mem.restore}[
        action
    ]

    def change(tx: Tx):
        found = tx.membership(member_id)
        if found is None:
            raise NotFound()
        row = mem.Row(**{n: found[n] for n in mem.Row.__dataclass_fields__ if n in found})
        moved = move(row)
        if moved is None:
            raise ApiError.of("refused", _refusal(action, row))
        fields = {
            n: getattr(moved, n) for n in ("status", "pinned", "misses", "hits", "missing_session")
        }
        try:
            out = tx.membership_change(member_id, version, fields, now)
        except VersionConflict:  # a check moved the row since the page read it (LOW-7)
            raise ApiError.of("version_conflict", MEMBER_MOVED) from None
        if found["list_id"]:
            tx.outbox_add(
                "list_sync",
                f"{found['screen_id']}:{found['list_id']}",
                {"screen_id": found["screen_id"], "list_id": found["list_id"], "create_name": None},
                now,
                coalesce=True,
            )
        return member_row(tx, out, now)

    return _translate(lambda: store.write(OWNER, change))


def _refusal(action: str, row: mem.Row) -> str:
    if action == "restore":
        return "Only an instrument you removed can be restored."
    if action == "pin":
        return f"{row.symbol} is not in the list any more, so it cannot be pinned."
    return f"{row.symbol} is not in the list any more."


async def recorded(ctx) -> dict[str, int] | None:
    """The day's record's sessions a preset waits for (M9.25), read off the loop, and the past
    sessions kept, of days and of 15-minute candles (M9.1 D4, absent while they are switched off);
    None when the store cannot say (the presets then wait as listed)."""
    if ctx.store is None:
        return None
    try:
        found = await ctx.store.aread(OWNER, lambda tx: tx.record_counts())
    except StoreError:
        return None
    past = past_sessions(ctx)
    if past is None:
        return found
    return {**found, "past_sessions": past, "sessions_15": sessions_15(ctx) or 0}


@op("presets")
async def presets_op(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    followed = ctx.settings.max_keys >= 700
    found = await recorded(ctx)
    there = lists.of(ctx).there()
    cards = presets.library(futures_followed=followed, recorded=found, lists=there)
    return {"presets": list(cards)}


@op("universes")
async def universes(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    from . import list_ops

    options: list[dict[str, Any]] = []
    cards = list_ops.cards(ctx) if ctx is not None else []
    for kind in cat.UNIVERSES:
        if kind == "options":
            for underlying in cat.UNDERLYINGS:
                options.append(
                    {
                        "kind": kind,
                        "underlying": underlying,
                        "label": f"{underlying} option strikes",
                        "note": None,
                    }
                )
        elif kind == "index_list":
            there, given = lists.of(ctx).there(), {c["id"]: c["line"] for c in cards}
            for list_key, (name, followed) in cat.INDEX_LISTS.items():
                if list_key not in there:
                    continue  # its list is not here: not offered, and refused when saved
                options.append(
                    {
                        "kind": kind,
                        "id": list_key,
                        "label": name,
                        "note": None if followed else f"{NOT_FOLLOWED} {given.get(list_key, '')}",
                    }
                )
        elif kind == "watchlist":
            continue  # the page offers the owner's own lists from its watchlist API
        else:
            options.append({"kind": kind, "label": UNIVERSE_LABELS.get(kind, kind), "note": None})
    return {"universes": options, "given": cards}


@op("today")
async def today(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    """The dashboard's card: each screen's day (entered, exited, matches now) and the latest
    entries and exits. Read in a few queries whatever the number of runs (release review HIGH-4):
    the counts from the runs, the changes from the membership rows, so a member only missing in
    its grace never reads as left and the day's first run never lists carried members as new."""
    now = ctx.clock()
    session = _session_key(now)
    start = epoch_ms(key_day(session), 0)
    store = _store(ctx)

    def read(tx: Tx):
        names = {r["id"]: r["name"] for r in tx.screens()}
        screens = [
            {
                "id": row["screen_id"],
                "name": names[row["screen_id"]],
                "entered": row["entered"],
                "exited": row["exited"],
                "matches": row["matched"],
            }
            for row in tx.session_totals(session)
            if row["screen_id"] in names
        ]
        recent: list[dict[str, Any]] = []
        for row in tx.memberships():
            name = names.get(row["screen_id"])
            if name is None:
                continue
            seen = {"symbol": row["symbol"], "exchange": row["exchange"], "screen": name}
            if row["first_seen_at"] >= start:
                recent.append({**seen, "kind": "entered", "at": row["first_seen_at"]})
            if row["status"] == mem.EXITED and (row["exited_at"] or 0) >= start:
                recent.append({**seen, "kind": "exited", "at": row["exited_at"]})
        recent.sort(key=lambda item: item["at"], reverse=True)
        return {
            "screens": screens,
            "recent": recent[:20],
            # runs that raised an alert and were not opened since, of the screens still there
            "unseen_alerts": sum(n for sid, n in tx.alerts_unseen().items() if sid in names),
            "session": session,
        }

    return _translate(lambda: store.read(OWNER, read))


@op("alerts_seen")
async def alerts_seen(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    """The owner opened his alerts (GA7.6): a screen's (``screen_id``) or every screen's, up to
    the run he was shown (``through``), so an alert that came after stays new. Answers how many
    were marked and how many are still not looked at."""
    screen_id = _int(args, "screen_id", required=False)
    through = _int(args, "through", required=False)
    now = ctx.clock()
    store = _store(ctx)

    def mark(tx: Tx):
        if screen_id is not None and tx.screen(screen_id) is None:
            raise NotFound()
        seen = tx.alerts_seen(now, screen_id, through)
        names = {r["id"] for r in tx.screens()}
        left = sum(n for sid, n in tx.alerts_unseen().items() if sid in names)
        return {"seen": seen, "unseen_alerts": left}

    return _translate(lambda: store.write(OWNER, mark))


# ---- a run's results as a file (M9.16, GA7.5) ----------------------------------------------------------
CSV_COLUMNS = ("Rank", "Symbol", "Exchange", "Price at the run", "Change %", "Values", "Candle")
_NOT_SLUG = re.compile(r"[^A-Za-z0-9]+")
SLUG_MAX = 24


def csv_name(screen_name: str, screen_id: int, at: int) -> str:
    """``SUDARSHAN_Screener_<screen>_<YYYY-MM-DD>_<HHMM>.csv``: ASCII whatever the screen is
    called (a name with no Latin letter or digit becomes ``screen<id>``), the candle's close in
    IST, as the portfolio's exports name theirs."""
    slug = _NOT_SLUG.sub("-", screen_name or "").strip("-")[:SLUG_MAX].strip("-")
    moment = datetime.fromtimestamp(at / 1000, IST)
    return f"SUDARSHAN_Screener_{slug or f'screen{screen_id}'}_{moment:%Y-%m-%d_%H%M}.csv"


def _rupees(paise) -> str:
    if paise.__class__ is not int:
        return ""
    return f"{'-' if paise < 0 else ''}{abs(paise) // 100}.{abs(paise) % 100:02d}"


def csv_text(
    name: str, run: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], not_checked: Mapping
) -> str:
    """The file: who made it and which run, the matches as the screen ranks them, then what was
    not checked, grouped. Plain numbers (rupees with two decimals, a percentage without its
    sign), a text cell that a spreadsheet would run as a formula written as text
    (``csvutil.plain_or_guarded``: a fall stays a number), CRLF lines and a byte-order mark, as
    every SUDARSHAN export."""
    moment = datetime.fromtimestamp(run["at"] / 1000, IST)
    lines: list[Sequence[str]] = [
        ("सुदर्शन SUDARSHAN", "Screener results"),
        (name, f"{moment:%Y-%m-%d}", f"{run['candle']} candle (IST)"),
        (),
        ("Matches", str(run["matches"])),
        ("Not checked", str(not_checked["count"])),
        *((mark,) for mark in run["marks"]),
        (),
        CSV_COLUMNS,
    ]
    for row in rows:
        change = row["change_pct"]
        lines.append(
            (
                str(row["rank"]),
                row["symbol"],
                row["exchange"],
                _rupees(row["ltp"]),
                "" if change is None else f"{change:.2f}",
                row["values"] or "",
                "forming" if row["forming"] else "closed",
            )
        )
    if not rows:
        lines.append(("Nothing matched at this check.",))
    if not_checked["groups"]:
        lines += [(), ("Not checked", "Instruments", "First names")]
        lines += [
            (g["reason"], str(g["count"]), ", ".join(g["symbols"])) for g in not_checked["groups"]
        ]
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\r\n").writerows(
        [[plain_or_guarded(cell) for cell in line] for line in lines]
    )
    return BOM + out.getvalue()


@op("run_csv")
async def run_csv(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    """One run's results as a file for the phone to keep: ``{filename, text}``. The rows are the
    run's own (what ``run`` answers): the prices of the run, never the prices now."""
    found = await run(ctx, args)
    store = _store(ctx)
    screen = _translate(lambda: store.read(OWNER, lambda tx: tx.screen(found["screen_id"])))
    name = screen["name"] if screen else f"Screen {found['screen_id']}"
    return {
        "filename": csv_name(name, found["screen_id"], found["run"]["at"]),
        "text": csv_text(name, found["run"], found["rows"], found["not_checked"]),
    }
