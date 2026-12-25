"""One run of one screen (M9.14, M9.15, design 3.7): evaluate in slices, then record it whole.

``evaluate`` judges every member of the screen's universe at the boundary with the pure engine,
25 instruments a slice with a yield to the loop between slices, so the feed's ticks keep flowing
while a run is made (tick lag under 50 ms). It reads candles and context through a ``Source`` the
runtime provides (SV5); a test provides a fake.

``record`` writes the run in one IMMEDIATE transaction on the store thread, only while the screen
is still at the version the run was evaluated on: the ``run`` row, its changes (``in``, ``out``,
``not_checked`` per instrument), the values of its matches, the membership transitions
(membership.apply_run), the alert marks and the outbox rows for the list sync, the digest and the
push. A screen edited meanwhile gets a ``superseded`` row and nothing else changes. A screen with
no target list keeps its membership under list 0 (never synced): transitions and alerts work the
same either way. A run with no instrument to judge (an empty universe, or one not built yet)
records the members the screen holds as not checked and changes nothing else: "not checked" is
never "missed", so a gap in the data never empties the owner's list.

Not-checked instruments are kept compact (GA7.4): one ``run_value`` row a run
(``NOT_CHECKED_KEY``) holds them grouped by their reason in words, each group with its count and
its first few names, and no ``run_change`` row is written for them. A run of 200 instruments
warming up is then one row, not 400, at every candle close. Rows written before stay readable
(``not_checked_of``).

Rewind (3.8): the session's first run of a screen records every match as ``in``; later runs record
differences, so the page replays them.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Protocol

from . import alerting as al
from . import catalog as cat
from . import digests, forward, scheduler, words
from . import membership as mem
from .engine import ENGINE_VERSION, Context, Subject, judge
from .scheduler import Due
from .store import OWNER, Tx, VersionConflict
from .types import HIT, MISS, NO_FEED, NOT_CHECKED, Outcome, Plan, Why

SLICE = 25
#: The most a slice may take before the loop has its turn, whatever it still holds (seconds): well
#: inside the 50 ms the loop may ever be held, with room for the instrument it is in the middle of.
SLICE_S = 0.015
#: The ``run_value`` row of a run's not-checked instruments, grouped (no instrument key has a "*").
NOT_CHECKED_KEY = "*not_checked"
#: The names a group keeps; its count carries the rest.
GROUP_NAMES = 5
#: The groups a run keeps: past them the smallest are counted together, so the row stays small
#: however many reasons a run has.
GROUPS_KEPT = 12
OTHER_REASONS = "Not checked: other reasons"
#: Membership rows of a screen without a target watchlist live under this list id.
NO_LIST = 0


class Member(NamedTuple):
    """One instrument of a universe, as the store's ``universe_member`` row names it."""

    key: str
    symbol: str
    exchange: str
    segment: str
    cas: bool = False


class Source(Protocol):
    """What a run reads: the runtime's live bars and stores (SV5), or a test's fake."""

    def members(self, universe: Mapping[str, Any]) -> Sequence[Member]: ...

    def subject(self, member: Member, plan: Plan, boundary: int) -> Subject | Why | None:
        """The instrument's candles and facts at the boundary; None when no price has come yet,
        or the reason it cannot be judged yet (a ``Why``)."""
        ...

    def context(self, boundary: int, session: int) -> Context: ...

    def prices(self, member: Member) -> tuple[int | None, int | None]:
        """(last price, previous close) in paise, for the entry price and the digest."""
        ...


@dataclass(frozen=True, slots=True)
class Judged:
    member: Member
    outcome: Outcome
    #: (last price, previous close) in paise at the run.
    prices: tuple[int | None, int | None] = (None, None)


@dataclass(frozen=True, slots=True)
class Report:
    """What a recorded run came to, for the log, the push and the tests."""

    run_id: int
    run_key: str
    status: str
    matched: int = 0
    entered: int = 0
    exited: int = 0
    missing: int = 0
    not_checked: int = 0
    told: bool = False
    why: str = ""
    list_id: int = NO_LIST
    changes: tuple[mem.Change, ...] = ()
    waiting: tuple[str, ...] = ()
    marks: Mapping[str, Any] = field(default_factory=dict)


async def evaluate(
    plan: Plan,
    members: Sequence[Member],
    source: Source,
    ctx: Context,
    *,
    slice_size: int = SLICE,
    yielder: Callable[[], Any] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[Judged]:
    """Judge every member at ``ctx.boundary``; a yield to the loop after each slice: ``slice_size``
    members, or fewer once they have taken ``SLICE_S``. The loop also takes the ticks, and late in
    the day 25 futures with an hour's candles took 55 ms of it on their own (v0.26.0)."""
    out: list[Judged] = []
    since, began = 0, clock()
    for member in members:
        subject = source.subject(member, plan, ctx.boundary)
        if subject is None:
            outcome = Outcome(NOT_CHECKED, (Why(NO_FEED),))
        elif isinstance(subject, Why):  # the source knows why it cannot be judged yet
            outcome = Outcome(NOT_CHECKED, (subject,))
        else:
            # each instrument its own indicator memo: one memo for the run gave every
            # instrument after the first the first one's moving averages, RSI and the rest
            # (engine.Reading: "never for another"), and failed the run with an IndexError
            # when two instruments held a different number of candles
            outcome = judge(plan, subject, ctx, {})
        out.append(Judged(member, outcome, source.prices(member)))
        since += 1
        if len(out) < len(members) and (since >= slice_size or clock() - began >= SLICE_S):
            if yielder is not None:
                yielder()
            await asyncio.sleep(0)
            since, began = 0, clock()
    return out


def _row_of(found: Mapping[str, Any]) -> mem.Row:
    fields = {name: found[name] for name in mem.Row.__dataclass_fields__ if name in found}
    return mem.Row(**fields)


def _row_dict(row: mem.Row) -> dict[str, Any]:
    return {name: getattr(row, name) for name in mem.Row.__dataclass_fields__}


def _results(judged: Iterable[Judged], rows: Mapping[str, mem.Row]) -> list[mem.Result]:
    results = []
    named = set()
    for item in judged:
        kind = item.outcome.kind
        named.add(item.member.key)
        results.append(
            mem.Result(
                item.member.key,
                item.member.symbol,
                item.member.exchange,
                kind,
                item.outcome.rank,
                item.prices[0],
            )
        )
    for key, row in rows.items():  # left the universe: a miss (membership.apply_run's rule)
        if key not in named and row.status != mem.EXITED:
            results.append(mem.Result(key, row.symbol, row.exchange, MISS))
    return results


def ranked_hits(judged: Iterable[Judged], order: str) -> list[Judged]:
    """The run's matches, best ranked first as the screen ranks, ties by symbol (MEDIUM-2)."""
    return sorted(
        (j for j in judged if j.outcome.kind == HIT),
        key=lambda j: mem.best_first(j.outcome.rank, j.member.symbol, j.member.key, order),
    )


def hit_values(item: Judged) -> dict[str, Any]:
    """What a match's run_value row keeps: its clause values, the prices at the run, whether it
    was read from a forming candle, and its name and rank value, so the run's whole match set
    can be shown ranked from its values alone (MEDIUM-1, MEDIUM-2)."""
    rank = item.outcome.rank
    return {
        **dict(item.outcome.values or {}),
        "_ltp": item.prices[0],
        "_cp": item.prices[1],
        "_forming": item.outcome.forming,
        "_symbol": item.member.symbol,
        "_exchange": item.member.exchange,
        "_rank": None if rank is None else str(rank),
    }


def not_checked_groups(found: Iterable[tuple[str, str]]) -> list[dict[str, Any]]:
    """(symbol, reason in words) pairs as groups, the largest first: ``reason``, ``count`` and
    the first ``GROUP_NAMES`` symbols in name order."""
    names: dict[str, list[str]] = {}
    for symbol, reason in found:
        names.setdefault(reason, []).append(symbol)
    groups = [
        {"reason": reason, "count": len(symbols), "symbols": sorted(symbols)[:GROUP_NAMES]}
        for reason, symbols in names.items()
    ]
    groups.sort(key=lambda g: (-g["count"], g["reason"]))
    if len(groups) > GROUPS_KEPT:  # many reasons of a few instruments each: the rest as one
        rest = groups[GROUPS_KEPT - 1 :]
        folded = sorted(symbol for g in rest for symbol in names[g["reason"]])
        groups[GROUPS_KEPT - 1 :] = [
            {"reason": OTHER_REASONS, "count": len(folded), "symbols": folded[:GROUP_NAMES]}
        ]
    return groups


def judged_groups(judged: Iterable[Judged]) -> list[dict[str, Any]]:
    """The not-checked instruments of a run, grouped by their reason in words."""
    return not_checked_groups(
        (j.member.symbol, words.not_checked_words(j.outcome.why))
        for j in judged
        if j.outcome.kind == NOT_CHECKED
    )


def not_checked_of(
    run: Mapping[str, Any] | None,
    changes: Iterable[Mapping[str, Any]],
    values: Mapping[str, Any],
) -> dict[str, Any]:
    """What a run could not judge, for the page: ``count``, ``reasons`` (the groups' own, at most
    ``words.REASONS_SHOWN``) and ``groups``. Read from the run's grouped row; from the rows of a
    run recorded before the groups (one change and one value an instrument), grouped the same
    way; and once the values are gone (7 days), the run's own count with no reason."""
    kept = values.get(NOT_CHECKED_KEY)
    if isinstance(kept, Mapping) and isinstance(kept.get("groups"), list):
        groups = [dict(g) for g in kept["groups"]]
    else:
        groups = not_checked_groups(
            (c["symbol"], text)
            for c in changes
            if c["change"] == "not_checked"
            and isinstance(text := (values.get(c["key"]) or {}).get("_not_checked"), str)
        )
    count = sum(g["count"] for g in groups)
    if not count:
        count = sum(1 for c in changes if c["change"] == "not_checked") or int(
            (run or {}).get("not_checked") or 0
        )
    return {
        "count": count,
        "reasons": [g["reason"] for g in groups[: words.REASONS_SHOWN]],
        "groups": groups,
    }


def _changes(
    judged: Sequence[Judged],
    applied: mem.Applied,
    rows: Mapping[str, mem.Row],
    first_run: bool,
    order: str = "desc",
) -> list[dict[str, Any]]:
    """The run_change rows: in and out per instrument, ranked for the page. An instrument not
    checked gets no row (its group is in the run's values) and is never an "out"."""
    out: dict[str, dict[str, Any]] = {}
    ranked = {item.member.key: index for index, item in enumerate(ranked_hits(judged, order))}
    for item in judged:
        key, kind = item.member.key, item.outcome.kind
        if kind == HIT and first_run:
            out[key] = _change(item.member, "in", ranked.get(key))
    members = {item.member.key: item.member for item in judged}
    for change in applied.changes:
        row = change.row
        member = members.get(change.key) or Member(row.key, row.symbol, row.exchange, "")
        if change.event in (mem.EV_ENTERED, mem.EV_BACK):
            out[change.key] = _change(member, "in", ranked.get(change.key))
        elif change.event == mem.EV_MISSING:
            out[change.key] = _change(member, "out", None)
        elif change.event == mem.EV_EXITED:
            before = rows.get(change.key)
            if before is not None and before.status == mem.ACTIVE:
                out[change.key] = _change(member, "out", None)
    return list(out.values())


def _change(member: Member, change: str, rank: int | None) -> dict[str, Any]:
    return {
        "key": member.key,
        "symbol": member.symbol,
        "exchange": member.exchange,
        "change": change,
        "rank": rank,
    }


def record(
    tx: Tx,
    screen: Mapping[str, Any],
    state: Mapping[str, Any] | None,
    due: Due,
    judged: Sequence[Judged],
    now: int,
    *,
    repaired: bool = False,
    push: bool = True,
    ex_dates: Mapping[str, Any] | None = None,
    bench: int | None = None,
) -> Report:
    """Write one evaluated run inside ``tx`` (a write transaction on the store thread).

    ``screen`` and ``state`` are the rows as read in this transaction; ``due`` names the boundary
    and the version the run judged. A screen that moved on gets a superseded row only.
    ``ex_dates``: for a run that counted days to an ex-date, ``{"as_of"}`` of the ex-dates it used
    (``words.M_EX_DATES``, v0.18.0). ``bench``: NIFTY 50's level now, kept with each entry
    (M9.20 D4); None: not known.
    """
    spec = screen["spec"]
    run_key = str(due.key)
    base = {
        "screen_id": screen["id"],
        "screen_version": due.key.version,
        "run_key": run_key,
        "session": due.key.session,
        "candle_start": due.boundary.start,
        "candle_end": due.boundary.end,
        "ran_at": now,
        "status": "done",
        "engine_version": ENGINE_VERSION,
    }
    try:
        run = tx.run_insert(base)
    except VersionConflict:
        run = tx.run_insert({**base, "status": "superseded"})
        return Report(run["id"], run_key, "superseded")
    if run["status"] != "done" or run["ran_at"] != now:  # recorded before this attempt
        return Report(run["id"], run_key, run["status"])

    target = spec.get("target")
    state = state or {}
    list_id = (state.get("list_id") if target else None) or (target or {}).get("list_id") or NO_LIST
    if not judged:  # an empty universe, or one not built: nothing was judged (HIGH-3)
        return _not_loaded(tx, screen, due, run, list_id, now, push=push)
    grace = mem.Grace.of((target or {}).get("grace"))
    max_adds = (target or {}).get("max_adds_per_run", cat.DEFAULT_MAX_ADDS)
    order = (spec.get("rank") or {}).get("order", "desc")
    rows = {r["key"]: _row_of(r) for r in tx.memberships(screen_id=screen["id"], list_id=list_id)}
    items = (
        {k: bool(v["added_by_screener"]) for k, v in tx.list_items(list_id).items()}
        if list_id != NO_LIST
        else {}
    )
    first_run = _first_of_session(tx, screen["id"], run["id"], due.key.session)
    last = due.boundary.tf == "after_close" or due.last
    applied = mem.apply_run(
        rows,
        _results(judged, rows),
        mem.Run(run["id"], due.boundary.end, due.key.session, due.key.version, last=last),
        grace,
        items=items,
        max_adds=max_adds,
        order=order,
        free=mem.free_slots(rows.values(), items) if list_id != NO_LIST else mem.LIST_MAX,
    )
    for row in applied.rows.values():
        tx.membership_put(screen["id"], list_id, _row_dict(row), now)
    # each entry with the price the run recorded and the conditions it was made under (M9.20)
    tx.entries_put(
        forward.entry_rows(
            applied.changes,
            screen_id=screen["id"],
            run_id=run["id"],
            session=due.key.session,
            tf=due.boundary.tf,
            candle=(due.boundary.start, due.boundary.end),
            ran_at=now,
            rule=forward.rule_of(spec),
            entered=mem.EV_ENTERED,
            bench=bench,
        )
    )

    changes = _changes(judged, applied, rows, first_run, order)
    tx.run_changes_put(run["id"], changes)
    values: dict[str, dict[str, Any]] = {
        j.member.key: hit_values(j) for j in judged if j.outcome.kind == HIT
    }
    groups = judged_groups(judged)
    if groups:
        values[NOT_CHECKED_KEY] = {"groups": groups}
    tx.run_values_put(run["id"], values)

    counts = {
        "matched": sum(1 for j in judged if j.outcome.kind == HIT),
        "entered": sum(1 for c in applied.changes if c.event == mem.EV_ENTERED),
        "exited": sum(1 for c in applied.changes if c.event == mem.EV_EXITED),
        "missing": sum(1 for c in applied.changes if c.event == mem.EV_MISSING),
        "not_checked": sum(1 for j in judged if j.outcome.kind == NOT_CHECKED),
    }

    # alerts (M9.18): whether this run is worth telling
    policy = al.Policy.of(spec.get("alerts"))
    entered, exited = al.named(applied.changes)
    late_at = now if due.late else None
    facts = al.Facts(due.key.session, due.key.k, counts["matched"], entered, exited, late_at)
    told = {
        key: al.Told(row["session"], row["told"], row["last_run"])
        for key, row in tx.told(screen["id"], due.key.session).items()
    }
    decision = al.decide(policy, facts, told, paused=bool(state.get("alerts_paused")))
    marks = words.run_marks(
        repaired=repaired, late_at=late_at, short=scheduler.short_of(due.boundary)
    )
    if ex_dates is not None:
        marks[words.M_EX_DATES] = dict(ex_dates)
    if applied.waiting:  # matches the list could not take this run (MEDIUM-2)
        marks[words.M_WAITING] = {
            "count": len(applied.waiting),
            "full": applied.blocked == mem.FULL,
            "max_adds": max_adds,
        }
    marks["alerts"] = words.told_words(decision, policy)
    tx.run_finish(run["id"], marks, **counts)
    if decision.tell:
        tx.run_tell(run["id"])  # an alert not looked at yet, for the Dashboard card (GA7.6)
        tx.mark_told(
            screen["id"],
            due.key.session,
            {key: (item.count, item.last) for key, item in decision.told.items()},
        )
        prices = {j.member.key: j.prices for j in judged}
        payload = digests.build(
            screen_id=screen["id"],
            screen_name=screen["name"],
            run_key=run_key,
            at=due.boundary.end,
            session=due.key.session,
            decision=decision,
            prices=prices,
            candle=(due.boundary.start, due.boundary.end),
        )
        tx.outbox_add("digest", run_key, payload, now)
    state_fields: dict[str, Any] = {"last_run_key": run_key, "last_run_at": now}
    if decision.pause:
        state_fields["alerts_paused"] = True
    tx.state_put(screen["id"], now, **state_fields)

    # side effects for the list and the page
    if target and (applied.changes or target.get("create_name")):
        tx.outbox_add(
            "list_sync",
            f"{screen['id']}:{list_id}",
            {
                "screen_id": screen["id"],
                "list_id": list_id,
                "create_name": target.get("create_name"),
            },
            now,
            coalesce=True,
        )
    if push:
        tx.outbox_add(
            "push",
            run_key,
            {**_push(screen, run, due, counts, applied.changes, marks), "alert": decision.tell},
            now,
        )
    return Report(
        run["id"],
        run_key,
        "done",
        **counts,
        told=decision.tell,
        why=decision.why,
        list_id=list_id,
        changes=applied.changes,
        waiting=applied.waiting,
        marks=marks,
    )


#: The most entries and exits a run's push names (the counts carry the rest): a push is one
#: sealed request of at most 16 KiB, refused before it is sent if larger (release review LOW-2).
PUSH_NAMES = 40


def _push(
    screen: Mapping[str, Any],
    run: Mapping[str, Any],
    due: Due,
    counts: Mapping[str, int],
    changes: Sequence[mem.Change],
    marks: Mapping[str, Any],
) -> dict[str, Any]:
    """The ``sudarshan_screener_run`` push for an open page: the run's counts and changes, at
    most PUSH_NAMES of each named."""
    entered = [c for c in changes if c.event == mem.EV_ENTERED]
    exited = [c for c in changes if c.event == mem.EV_EXITED]
    return {
        "screen_id": screen["id"],
        "run_id": run["id"],
        "run_key": str(due.key),
        "at": due.boundary.end,
        "candle": f"{words.hm(due.boundary.start)} to {words.hm(due.boundary.end)}",
        "counts": {
            "matches": counts["matched"],
            **{k: v for k, v in counts.items() if k != "matched"},
        },
        "entered": [
            {"symbol": c.row.symbol, "exchange": c.row.exchange, "member_id": None}
            for c in entered[:PUSH_NAMES]
        ],
        "exited": [
            {"symbol": c.row.symbol, "exchange": c.row.exchange} for c in exited[:PUSH_NAMES]
        ],
        "more_entered": max(0, len(entered) - PUSH_NAMES),
        "more_exited": max(0, len(exited) - PUSH_NAMES),
        "marks": list(words.mark_words(marks)),
    }


def _not_loaded(
    tx: Tx,
    screen: Mapping[str, Any],
    due: Due,
    run: Mapping[str, Any],
    list_id: int,
    now: int,
    *,
    push: bool,
) -> Report:
    """A run with no instrument to judge: the screen's universe is empty or was not built (the
    master contract not loaded yet, a screen made after the day's build). Every member the screen
    holds is recorded "not checked", never missed: no membership moves, no list change is queued
    and no alert is decided, so a data gap never empties the owner's list (design 3.4)."""
    held = [
        r
        for r in tx.memberships(screen_id=screen["id"], list_id=list_id)
        if r["status"] in (mem.ACTIVE, mem.MISSING)
    ]
    if held:
        groups = not_checked_groups((r["symbol"], words.NOT_LOADED) for r in held)
        tx.run_values_put(run["id"], {NOT_CHECKED_KEY: {"groups": groups}})
    counts = {"matched": 0, "entered": 0, "exited": 0, "missing": 0, "not_checked": len(held)}
    marks = words.run_marks(
        late_at=now if due.late else None, not_loaded=True, short=scheduler.short_of(due.boundary)
    )
    tx.run_finish(run["id"], marks, **counts)
    tx.state_put(screen["id"], now, last_run_key=str(due.key), last_run_at=now)
    if push:
        tx.outbox_add("push", str(due.key), _push(screen, run, due, counts, (), marks), now)
    return Report(
        run["id"],
        str(due.key),
        "done",
        **counts,
        why=words.M_NOT_LOADED,
        list_id=list_id,
        marks=marks,
    )


def _first_of_session(tx: Tx, screen_id: int, run_id: int, session: int) -> bool:
    """No other done run of the screen in this session (the rewind's whole-set run)."""
    for row in tx.runs_page(screen_id, run_id, 50):
        if row["session"] == session and row["status"] == "done":
            return False
        if row["session"] < session:
            break
    return True


__all__ = [
    "GROUP_NAMES",
    "NOT_CHECKED_KEY",
    "NO_LIST",
    "SLICE",
    "SLICE_S",
    "Judged",
    "Member",
    "Report",
    "Source",
    "evaluate",
    "hit_values",
    "judged_groups",
    "not_checked_groups",
    "not_checked_of",
    "ranked_hits",
    "record",
]
