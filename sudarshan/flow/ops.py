"""The ops of order flow's sealed local API (D17): one function an op, on the service's engine.

``run(service, op, args)`` checks the arguments and answers the page's shapes; a refusal is ``Refused``
in the owner's words. What is counted today comes from memory; a past day and the owner's list go
through the store's one thread.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.flow import contract as c
from sudarshan.flow.engine import (
    Engine,
    forming_of,
    now_of,
    sums,
    wire,
    wire_instrument,
)
from sudarshan.flow.store import StoreError, VersionConflict

#: A whole second since 1970 a page may ask from.
_SECONDS = 10**11


class Refused(Exception):
    """An op that is not done, in the owner's words; ``code`` is one of ``contract.ERROR_STATUS``."""

    def __init__(self, code: str, word: str, field: str | None = None):
        super().__init__(c.WORDS[word])
        self.code, self.message, self.field = code, c.WORDS[word], field


async def run(service: Any, op: str, args: Mapping[str, Any]) -> dict[str, Any]:
    return await {
        "instruments_get": instruments_get,
        "instruments_set": instruments_set,
        "bars": bars,
        "watch": watch,
    }[op](service, args)


async def instruments_get(service: Any, _args: Mapping[str, Any]) -> dict[str, Any]:
    return listed(service.engine)


def listed(engine: Engine) -> dict[str, Any]:
    items = [
        {**wire_instrument(ident, engine.found.get(ident)), **engine.standing(ident),
         "fixed": ident in c.NEAR}
        for ident in engine.ids()
    ]  # fmt: skip
    return {"version": engine.version, "max": c.MAX_ADDED, "items": items}


async def instruments_set(service: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    """The owner's whole list anew. What was in it stays without a question; what is new must be a
    share, a future or an option in today's list of instruments."""
    engine: Engine = service.engine
    version, items = args.get("version"), args.get("items")
    if isinstance(version, bool) or not isinstance(version, int) or not isinstance(items, list):
        raise Refused("bad_request", "bad_request")
    if len(items) > c.MAX_ADDED:
        raise Refused("refused", "full", "items")
    wanted: list[tuple[str, str]] = []
    for item in items:
        pair = _pair(item)
        if pair in wanted:
            raise Refused("refused", "twice", "items")
        wanted.append(pair)
    if version != engine.version:
        raise Refused("version_conflict", "version_conflict")
    near = {(i.symbol, i.exchange) for name in c.NEAR if (i := engine.found.get(name))}
    for pair in wanted:
        if pair in engine.added:
            continue
        if pair in near:
            raise Refused("refused", "near", "items")
        if not await service.listed(*pair):
            raise Refused("refused", "not_listed", "items")
    try:
        await service.save_list(version, wanted)
    except VersionConflict:
        raise Refused("version_conflict", "version_conflict") from None
    except StoreError:
        raise Refused("unavailable", "not_saved") from None
    return listed(engine)


def _pair(item: Any) -> tuple[str, str]:
    symbol = item.get("symbol") if isinstance(item, Mapping) else None
    exchange = item.get("exchange") if isinstance(item, Mapping) else None
    if not isinstance(symbol, str) or not isinstance(exchange, str):
        raise Refused("bad_request", "bad_request", "items")
    symbol, exchange = symbol.strip().upper(), exchange.strip().upper()
    if exchange.endswith("_INDEX"):
        raise Refused("refused", "index", "items")
    if exchange not in c.EXCHANGES:
        raise Refused("refused", "exchange", "items")
    if not c.SYMBOL.fullmatch(symbol):
        raise Refused("bad_request", "bad_request", "items")
    return symbol, exchange


def _ident(engine: Engine, args: Mapping[str, Any]) -> str:
    """The instrument asked about: one of the list, or one with days still kept."""
    ident = args.get("id")
    if not isinstance(ident, str) or (ident not in c.NEAR and c.named(ident) is None):
        raise Refused("bad_request", "bad_request", "id")
    if ident not in engine.ids() and not engine.days_of(ident):
        raise Refused("not_found", "not_followed", "id")
    return ident


async def bars(service: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    """An instrument's day: every minute since the open, or those after ``after`` (epoch seconds of
    the last closed one a page has). Without ``day`` it is today from its open on, else the last
    day kept."""
    engine: Engine = service.engine
    ident = _ident(engine, args)
    day, after = _day(args.get("day")), args.get("after")
    if after is None:
        after = -1
    if isinstance(after, bool) or not isinstance(after, int) or not -1 <= after <= _SECONDS:
        raise Refused("bad_request", "bad_request", "after")
    today, days = day_key(engine.day), engine.days_of(ident)
    if day is None:
        day = today if _on(engine, ident) or not days else days[0]
    standing = engine.standing(ident)
    head = {
        "id": ident,
        "day": key_day(day).isoformat(),
        "today": engine.day.isoformat(),
        "days": [key_day(each).isoformat() for each in days],
        **standing,
    }
    track = engine.track_of(ident) if day == today else None
    if track is not None:
        found = [wire(bar) for bar in track.bars if bar.minute * 60 > after]
        return {**head, "instrument": wire_instrument(ident, track.instrument), **now_of(track),
                "bars": found + forming_of(track)}  # fmt: skip
    instrument = engine.instrument_on(ident, day)
    if instrument is None:
        if day != today:
            raise Refused("not_found", "no_day", "day")
        return {**head, "instrument": wire_instrument(ident, engine.found.get(ident)),
                **sums(None, None, ()), "forming": None, "bars": []}  # fmt: skip
    try:
        kept = await service.store.call(service.store.load, day, instrument.key)
    except StoreError as exc:
        service.say("read", "a kept day could not be read (%s)", exc.cause)
        raise Refused("unavailable", "failed") from None
    if kept is None:  # it went while it was asked for
        raise Refused("not_found", "no_day", "day")
    return {**head, "instrument": wire_instrument(ident, kept.instrument),
            **sums(kept.mark, kept.row, kept.gaps), "forming": None,
            "bars": [wire(bar) for bar in kept.bars if bar.minute * 60 > after]}  # fmt: skip


def _on(engine: Engine, ident: str) -> bool:
    """Whether today is the day to show: its session has begun, or something is counted."""
    track = engine.track_of(ident)
    return track is not None and track.span is not None and engine.clock() >= track.span[0]


def _day(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, str) and c.DAY.fullmatch(value):
        try:
            return day_key(date.fromisoformat(value))
        except ValueError:
            pass
    raise Refused("bad_request", "bad_request", "day")


async def watch(service: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    """An open page holds its instrument for LEASE_S, or lets go (``id`` null). The answer is the
    instrument as it is now: the forming minute, and the last one closed (``prev``)."""
    engine: Engine = service.engine
    screen = args.get("screen")
    if not isinstance(screen, str) or not re.fullmatch(c.SCREEN, screen):
        raise Refused("bad_request", "bad_request", "screen")
    if args.get("id") is None:
        engine.hold(screen, None)
        return {"id": None, "lease_s": c.LEASE_S}
    ident = _ident(engine, args)
    engine.hold(screen, ident)
    track = engine.track_of(ident)
    base = {"id": ident, "lease_s": c.LEASE_S, "day": engine.day.isoformat(),
            **engine.standing(ident)}  # fmt: skip
    if track is None:
        return base
    prev = track.bars[-1].minute * 60 if track.bars else None
    return {**base, **now_of(track), "prev": prev, "bars": forming_of(track)}
