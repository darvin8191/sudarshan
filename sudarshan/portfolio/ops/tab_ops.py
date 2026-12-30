"""A tab as the phone reads and arranges it (M7.23, M7.25, M7.30): the tab itself, its view, its
performance, its layout and its saved views, over views.Views, book.Book and layout.py."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from .. import __version__, layout, serialize
from ..config import switch_on
from ..core.kinds import SWITCH_NAMES
from ..store import NotFound, Refused, VersionConflict
from . import op
from .common import OWNER, answer, caller, given, maybe_whole, parts, scope_now, warmed, whole
from .upstox_ops import FAMILY_NEVER

log = logging.getLogger(__name__)

#: The Upstox row of the dashboard card when the holdings could not be read at all.
UPSTOX_NOT_READ = "Upstox holdings could not be read. Open Portfolio to try again."
#: ...and while the read is still going: Upstox is slow, and the service is waiting for it.
UPSTOX_READING = "Upstox is slow to answer. SUDARSHAN is still reading your account."
#: How long the summary waits for the Upstox part before it answers with the tabs' part alone. The
#: bridge gives a read 3 seconds (core/kinds.TIMEOUTS_S), and the views and the price book have
#: used some of them, so the wait is a third of the whole.
UPSTOX_WAIT_S = 1.0
#: The account's mutual funds in the summary (D27) are the ones the reader holds: a NAV moves once a
#: day, so they are asked again after half an hour, and nothing here ever waits for them.
FUNDS_FRESH_S = 1800


async def _upstox_row(ctx, scope=OWNER, principal: str = "owner") -> dict[str, Any]:
    """The Upstox row as the reader gives it; a failure is the row saying it was not read. The part
    has passed the scope's mask, so a field the mask took (a member with quantities hidden loses
    the note) is read as absent: the row says what the mask allows, never "not read"."""
    try:
        extra = {} if principal == "owner" else {"principal": principal}
        book = await ctx.ensure_upstox().book(["holdings"], **extra)
        part = serialize.out(scope, book)["holdings"]
        return {
            "state": part.get("state"),
            "read_at": part.get("read_at"),
            "note": part.get("note"),
            "holdings": part.get("data") or [],
            "mutual_funds": _funds_kept(ctx, scope, principal),
        }
    except Exception:
        # The card still shows the owner's own tabs; the Upstox row says it was not read.
        log.exception("The dashboard card could not read the Upstox holdings")
        return {"state": "unavailable", "read_at": None, "note": UPSTOX_NOT_READ, "holdings": []}


def _funds_kept(ctx, scope, principal: str) -> dict[str, Any] | None:
    """The mutual funds at Upstox beside the shares (D27): the part as the reader holds it, and a
    read of its own on the way when that is old or was never made, for the next ask. None when
    it holds none. A slow or refused read of them never holds the shares back, and is said on the
    Upstox tab, not here."""
    reader = ctx.ensure_upstox()
    kept = getattr(reader, "kept", None)
    if kept is None:
        return None
    part, out = kept("mutual_funds"), ctx.part("summary_reads", lambda _store: {})
    old = part is None or ctx.clock() - (part["read_at"] or 0) > FUNDS_FRESH_S * 1000
    if old and "mutual_funds" not in out:
        extra = {} if principal == "owner" else {"principal": principal}
        read = asyncio.ensure_future(reader.book(["mutual_funds"], FUNDS_FRESH_S, **extra))
        out["mutual_funds"] = read

        def done(task) -> None:
            out.pop("mutual_funds", None)
            if not task.cancelled() and task.exception() is not None:
                log.warning("The mutual funds at Upstox could not be read for the summary.")

        read.add_done_callback(done)
    if part is None or part["data"] is None:
        return None
    return serialize.out(scope, serialize.masked(part, FAMILY_NEVER))


async def _upstox_within(ctx, scope=OWNER, principal: str = "owner") -> dict[str, Any]:
    """The Upstox row, or a row that says it is still being read once ``UPSTOX_WAIT_S`` has gone.
    The read itself goes on (the reader keeps its answer for the phone's next ask), so a slow
    Upstox costs the card one line and never the owner's own tabs."""
    # The reads that went on past the wait are held (one at a time) so that nothing drops them
    # half way, and a summary asked while one is out joins it instead of starting another.
    # One read per scope: a family member's row is masked, the owner's is not, and they never
    # share a task (the reader's own memory still makes them one Upstox call).
    key = (scope.principal, scope.tab_ids, scope.mask, principal)
    out: dict = ctx.part("summary_reads", lambda _store: {})
    task = out.get(key)
    if task is None or task.done():
        task = asyncio.ensure_future(_upstox_row(ctx, scope, principal))
        out[key] = task
        task.add_done_callback(
            lambda done, key=key: out.pop(key, None) if out.get(key) is done else None
        )
    try:
        return await asyncio.wait_for(asyncio.shield(task), UPSTOX_WAIT_S)
    except TimeoutError:
        return {"state": "reading", "read_at": None, "note": UPSTOX_READING, "holdings": []}


# ---- state, summary and the tab -----------------------------------------------------------------
@op("state")
async def state(ctx, message):
    _, views = parts(ctx)
    now, scope = ctx.clock(), scope_now()
    found = await answer(lambda: views.state(scope, now=now, version=__version__))
    if caller().purpose == "owner":  # phase P7: which of its views the page may offer
        found["switches"] = {name: switch_on(ctx, name) for name in SWITCH_NAMES}
    return found


@op("summary")
async def summary(ctx, message):
    """The dashboard card (M3.11): the pinned custom tabs with their live-math inputs, and the
    Upstox tab's holdings as the reader last read them (its five seconds of memory, the service's
    own budget), so the card prices every row from the same ticks. When Upstox cannot be read the
    row carries the reader's state and sentence, never a failure of the whole card. A slow Upstox
    is waited for only ``UPSTOX_WAIT_S``: after that the row is state ``reading`` and the phone
    asks ``upstox_book`` (which has its own, longer time) for the figures."""
    await warmed(ctx)
    _, views = parts(ctx)
    now, scope, who = ctx.clock(), scope_now(), caller()
    found = await answer(lambda: views.summary(scope, now=now))
    entries = found.get("entries") if isinstance(found, dict) else None
    system = next((e for e in entries or () if e["tab"]["system"]), None)
    if system is not None:
        # A member's entries are masked each by its own tab's share (L6): the Upstox row too.
        about = scope if who.access is None else who.access.scope_about({system["tab"]["id"]})
        system["upstox"] = await _upstox_within(ctx, about, who.principal)
    return found if who.access is None else who.access.by_tab(found)


@op("tab_create")
async def tab_create(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    more = given(message, "name_alt", "icon", "colour")
    return await answer(
        lambda: book.tab_create(
            OWNER, message.get("request_id"), message.get("name"), message.get("kind"), now=now,
            pinned=bool(message.get("pinned")), **more,
        ),
        serialize.tab,
    )  # fmt: skip


@op("tab_get")
async def tab_get(ctx, message):
    await warmed(ctx)
    _, views = parts(ctx)
    now, scope = ctx.clock(), scope_now()
    args = given(message, "as_of", "accounts", "classes", "tags", "held")
    args["view"] = maybe_whole(message, "view")
    tab_id = whole(message, "id")
    return await answer(lambda: views.tab_view(scope, tab_id, args, now=now))


@op("tab_update")
async def tab_update(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    changes = given(
        message, "name", "name_alt", "icon", "colour", "position", "pinned", "archived",
        "manual_old_days",
    )  # fmt: skip
    return await answer(
        lambda: book.tab_update(
            OWNER, whole(message, "id"), whole(message, "version"), changes, now=now
        ),
        serialize.tab,
    )


@op("tab_delete")
async def tab_delete(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.tab_delete(
            OWNER,
            whole(message, "id"),
            whole(message, "version"),
            message.get("confirm_name"),
            now=now,
        )
    )


@op("performance")
async def performance(ctx, message):
    await warmed(ctx)
    _, views = parts(ctx)
    now = ctx.clock()
    scope = scope_now()
    return await answer(lambda: views.performance(scope, whole(message, "id"), now=now))


# ---- layout --------------------------------------------------------------------------------------
@op("layout_get")
async def layout_get(ctx, message):
    book, _ = parts(ctx)
    tab_id = whole(message, "id")

    def run(tx):
        tab = tx.get("tab", tab_id)
        if tab is None:
            raise NotFound()
        return layout.layout_state(tx, tab)

    return await answer(lambda: book.store.read(OWNER, run))


@op("layout_set")
async def layout_set(ctx, message):
    book, _ = parts(ctx)
    tab_id, version, now = whole(message, "id"), whole(message, "version"), ctx.clock()

    def run(tx):
        tab = tx.get("tab", tab_id)
        if tab is None:
            raise NotFound()
        wanted = message.get("spec")
        spec = (
            layout.defaults_for(tab["kind"])
            if wanted is None
            else layout.clean_spec(wanted, tab["kind"])
        )
        tx.layout_save(tab["id"], version, spec, now)
        return layout.layout_state(tx, tab)

    return await answer(lambda: book.store.write(OWNER, run))


# ---- saved views -----------------------------------------------------------------------------------
@op("view_list")
async def view_list(ctx, message):
    book, _ = parts(ctx)
    tab_id = whole(message, "id")

    def run(tx):
        if tx.get("tab", tab_id) is None:
            raise NotFound()
        return {"views": layout.views_of(tx, tab_id)}

    return await answer(lambda: book.store.read(OWNER, run))


def _taken(tx, tab_id: int, name: str, except_id: int | None = None) -> bool:
    return any(
        v["name"].casefold() == name.casefold() and v["id"] != except_id
        for v in tx.rows("saved_view", "id", tab_id=tab_id)
    )


@op("view_create")
async def view_create(ctx, message):
    book, _ = parts(ctx)
    tab_id, now = whole(message, "id"), ctx.clock()

    def run(tx):
        tab = tx.get("tab", tab_id)
        if tab is None:
            raise NotFound()
        name = layout.view_name(message.get("name"))
        spec = layout.clean_view(message.get("spec"), tab["kind"])
        same = next(
            (v for v in layout.views_of(tx, tab_id) if v["name"].casefold() == name.casefold()),
            None,
        )
        if same is not None:
            if same["spec"] == spec:  # the same view sent again: the one already made
                return same
            raise Refused(layout.WORDS["name_taken"])
        if tx.count("saved_view", tab_id=tab_id) >= layout.MAX_VIEWS:
            raise Refused(layout.WORDS["views_full"])
        row = tx.insert(
            "saved_view",
            {
                "tab_id": tab_id,
                "name": name,
                "spec": spec,
                "is_default": bool(message.get("is_default")),
            },
            now,
        )
        if row["is_default"]:
            layout.only_default(tx, tab_id, row["id"], now)
        return layout.view_of(row)

    return await answer(lambda: book.store.write(OWNER, run))


@op("view_update")
async def view_update(ctx, message):
    book, _ = parts(ctx)
    view_id, version, now = whole(message, "id"), whole(message, "version"), ctx.clock()

    def run(tx):
        row = layout.one_view(tx, view_id)
        if row["version"] != version:
            raise VersionConflict("version_conflict_item")
        tab = tx.get("tab", row["tab_id"])
        values: dict[str, Any] = {}
        if "name" in message:
            values["name"] = layout.view_name(message["name"])
            if _taken(tx, row["tab_id"], values["name"], view_id):
                raise Refused(layout.WORDS["name_taken"])
        if "spec" in message:
            values["spec"] = layout.clean_view(message["spec"], tab["kind"])
        if "is_default" in message:
            values["is_default"] = bool(message["is_default"])
        changed = tx.change("saved_view", view_id, version, values, now)
        if changed["is_default"]:
            layout.only_default(tx, row["tab_id"], view_id, now)
        return layout.view_of(changed)

    return await answer(lambda: book.store.write(OWNER, run))


@op("view_delete")
async def view_delete(ctx, message):
    book, _ = parts(ctx)
    view_id, version = whole(message, "id"), whole(message, "version")

    def run(tx):
        row = layout.one_view(tx, view_id)
        if row["version"] != version:
            raise VersionConflict("version_conflict_item")
        tx.remove("saved_view", view_id)
        return {"id": view_id}

    return await answer(lambda: book.store.write(OWNER, run))
