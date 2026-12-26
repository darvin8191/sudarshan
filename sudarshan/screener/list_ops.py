"""The two steps of giving a NIFTY list (M9.2 D4): look at it, then keep it once the owner agrees.

``list_check``  the symbols the bridge read out of his file (listfile.py), each looked up in today's
                contract list: how many are there, which are not, what following the list costs.
                Nothing is kept
``list_keep``   the same symbols from the page, with the day the list is of. Everything is checked
                again: what is kept never rests on what the page says it was told

A list is not used when it lacks a tenth of the shipped NIFTY 50 (listfile.holds_nifty50), or when
the contract list has fewer than FOUND_PCT percent of it: that is a file of something else. The page
says, before he agrees, when the file is older than the list that is here.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from sudarshan.autologin.schedule import IST

from . import listfile, lists, universe, words
from .contract import GIVEN_LISTS, WORDS
from .ops import ApiError, op
from .store import StoreError

FOUND_PCT = 80
#: How many of the symbols the contract list lacks are named.
NAMED = 12
#: The oldest day a list may be of.
OLDEST = date(2020, 1, 1)


def card(ctx: Any, list_id: str, today: date) -> dict[str, Any]:
    """One of the three lists as the page shows it, given or not."""
    kept = lists.of(ctx).kept.get(list_id)
    name = GIVEN_LISTS[list_id][0]
    if kept is None:
        return {"id": list_id, "name": name, "as_of": None, "shares": None, "old": False,
                "line": words.NO_LIST}  # fmt: skip
    return {
        "id": list_id, "name": name, "as_of": kept.as_of.isoformat(), "shares": len(kept.symbols),
        "old": kept.old(today),
        "line": words.list_line(len(kept.symbols), kept.as_of, kept.days_old(today), kept.old(today)),
    }  # fmt: skip


def cards(ctx: Any) -> list[dict[str, Any]]:
    return [card(ctx, list_id, today_of(ctx)) for list_id in GIVEN_LISTS]


def today_of(ctx: Any) -> date:
    return datetime.fromtimestamp(ctx.clock() / 1000, IST).date()


def _symbols(args: Mapping[str, Any]) -> tuple[str, ...]:
    try:
        symbols = listfile.checked(args.get("symbols"), args.get("list"))
        listfile.holds_nifty50(symbols, args["list"], universe.read_list("NIFTY50"))
        return symbols
    except listfile.Unusable as unusable:
        raise ApiError.of("bad_request", str(unusable)) from None


async def _looked_up(ctx: Any, symbols: Sequence[str]) -> tuple[list[str], list[str], int]:
    """(the symbols today's contract list has, the ones it has not, how many of the first are no
    F&O stocks), read off the loop."""
    source = ctx.parts.get("source")
    master = getattr(source, "master", None)
    if master is None and ctx.settings.openalgo_db:
        master = universe.Master(ctx.settings.openalgo_db)
    if master is None:
        raise ApiError.of("unavailable", words.LIST_LATER)

    def look() -> tuple[set[str], set[str]]:
        download = master.download()
        if download is not None and download[0] == "downloading":
            raise universe.MasterUnavailable
        cash = master.cash("NSE")
        if not cash:
            raise universe.MasterUnavailable
        futures = {row.underlying for row in master.rows("NFO", ["FUT"]) if row.underlying}
        return set(cash), futures

    try:
        cash, futures = await asyncio.to_thread(look)
    except universe.MasterUnavailable:
        raise ApiError.of("unavailable", words.LIST_LATER) from None
    found = [s for s in symbols if s in cash]
    missing = [s for s in symbols if s not in cash]
    if len(found) * 100 < len(symbols) * FOUND_PCT:
        raise ApiError.of("refused", words.list_strange(len(found), len(symbols)))
    return found, missing, sum(s not in futures for s in found)


def _count(args: Mapping[str, Any], name: str) -> int:
    value = args.get(name, 0)
    return value if value.__class__ is int and 0 <= value <= 10_000 else 0


@op("list_check")
async def list_check(ctx: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    symbols = _symbols(args)
    found, missing, beside = await _looked_up(ctx, symbols)
    list_id = args["list"]
    lines = [n for n in args.get("bad_lines") or () if n.__class__ is int][: listfile.NAMED]
    return {
        "list": list_id,
        "name": GIVEN_LISTS[list_id][0],
        "symbols": list(symbols),
        "found": len(found),
        "missing": missing[:NAMED],
        "lines": words.list_found_lines(
            len(found), missing, NAMED, _count(args, "bad"), lines, _count(args, "repeated")
        ),
        "cost": words.list_cost(len(found), beside, ctx.settings.max_keys),
        "today": today_of(ctx).isoformat(),
        "kept": card(ctx, list_id, today_of(ctx)),
    }


def _day(raw: Any, today: date) -> date:
    try:
        day = date.fromisoformat(raw) if raw.__class__ is str and len(raw) == 10 else None
    except ValueError:
        day = None
    if day is None or not OLDEST <= day <= today:
        raise ApiError.of("bad_request", words.LIST_DAY)
    return day


@op("list_keep")
async def list_keep(ctx: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    symbols = _symbols(args)
    today = today_of(ctx)
    day = _day(args.get("as_of"), today)
    await _looked_up(ctx, symbols)
    if ctx.store is None or "lists" not in ctx.parts:
        raise ApiError.of("unavailable", WORDS["not_answering"])
    list_id = args["list"]
    try:
        await ctx.parts["lists"].keep(ctx.store, lists.Kept(list_id, day, symbols, ctx.clock()))
    except StoreError:
        raise ApiError.of("unavailable", words.LIST_NOT_KEPT) from None
    source = ctx.parts.get("source")
    if source is not None and hasattr(source, "list_given"):
        source.list_given(list_id)  # a screen that looks at it: its instruments are read again
    ctx.screens_changed()
    return {"given": cards(ctx)}


__all__ = ["card", "cards", "list_check", "list_keep"]
