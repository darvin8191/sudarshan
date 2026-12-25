"""Futures and options in the owner's own tabs (M7.20; v0.26.0), over ``fo.py``.

``fo_get`` answers a tab's contracts, positions, entries and what is booked; the four writes answer
the same book again (``fo_settle`` the contract alone, since a settlement is no one tab's). All five
are the owner's alone: none is a family op, and nothing here reads or sends an order.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from typing import Any

from .. import fo
from ..core.days import day_of_instant
from ..errors import ApiError
from ..resolver import ResolverUnavailable
from ..store import Tx
from . import op
from .common import OWNER, answer, parts, scope_now, warmed, whole, work

log = logging.getLogger(__name__)
INCOMPLETE = "The request was incomplete. Reload the page."


async def _listed(ctx, pairs: Iterable[tuple[str, str]]) -> Mapping[tuple[str, str], Any]:
    """Today's list of contracts for (exchange, symbol) pairs; none when it cannot be read: an
    entry is then taken with the lot size the owner types, and is priced from a later read."""
    wanted, resolver = list(pairs), ctx.ensure_resolver()
    if not wanted or resolver is None:
        return {}
    try:
        return await asyncio.get_running_loop().run_in_executor(None, resolver.contracts, wanted)
    except ResolverUnavailable:
        log.warning("The list of contracts could not be read; F&O entries are kept without it.")
        return {}


async def _book(ctx, tab_id: int) -> Any:
    """The tab's F&O as it stands: priced by the feed, with the key of any contract that was
    entered while the list could not be read."""
    _, views = parts(ctx)
    store, scope, now = views.store, scope_now(), ctx.clock()
    today = day_of_instant(now)

    def look(tx: Tx):
        live = fo.live_contracts(tx, today)
        return [c["instrument_key"] for c in live if c["instrument_key"]], [
            c for c in live if not c["instrument_key"]
        ]

    keys, unkeyed = await work(lambda: store.read(scope, look))
    if unkeyed:
        found = await _listed(ctx, [(c["exchange"], c["symbol"]) for c in unkeyed])
        new = {c["id"]: found.get((c["exchange"], c["symbol"])) for c in unkeyed}
        new = {contract_id: listing.key for contract_id, listing in new.items() if listing}
        if new:
            await work(lambda: store.write(scope, lambda tx: _keep_keys(tx, new)))
            keys += new.values()
    await warmed(ctx, keys)
    return await answer(
        lambda: store.read(scope, lambda tx: fo.book(tx, tab_id, views.prices, ctx.clock()))
    )


def _keep_keys(tx: Tx, new: Mapping[int, str]) -> None:
    for contract_id, key in new.items():
        tx.fo_known(contract_id, {"instrument_key": key})


@op("fo_get")
async def fo_get(ctx, message):
    return await _book(ctx, whole(message, "id"))


@op("fo_add")
async def fo_add(ctx, message):
    book, _ = parts(ctx)
    tab_id, now = whole(message, "id"), ctx.clock()
    request_id = message.get("request_id")
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 64:
        raise ApiError(400, "bad_request", INCOMPLETE)
    wanted = await work(lambda: fo.contract_of(message.get("contract")))
    pair = (wanted["exchange"], wanted["symbol"])
    listing = (await _listed(ctx, [pair])).get(pair)
    entry = message.get("entry")
    await work(
        lambda: book.store.write(
            OWNER, lambda tx: fo.add(tx, tab_id, request_id, wanted, entry, listing, now)
        )
    )
    return await _book(ctx, tab_id)


@op("fo_change")
async def fo_change(ctx, message):
    book, _ = parts(ctx)
    entry_id, version, now = whole(message, "id"), whole(message, "version"), ctx.clock()
    entry = message.get("entry")
    tab_id = await work(
        lambda: book.store.write(OWNER, lambda tx: fo.change(tx, entry_id, version, entry, now))
    )
    return await _book(ctx, tab_id)


@op("fo_delete")
async def fo_delete(ctx, message):
    book, _ = parts(ctx)
    entry_id, version, now = whole(message, "id"), whole(message, "version"), ctx.clock()
    tab_id = await work(
        lambda: book.store.write(OWNER, lambda tx: fo.remove(tx, entry_id, version, now))
    )
    return await _book(ctx, tab_id)


@op("fo_settle")
async def fo_settle(ctx, message):
    book, _ = parts(ctx)
    contract_id, version, now = whole(message, "id"), whole(message, "version"), ctx.clock()
    if "price_u" not in message:  # null takes the settlement back; nothing at all is a mistake
        raise ApiError(400, "bad_request", INCOMPLETE)
    price_u = message["price_u"]
    return await answer(
        lambda: book.store.write(
            OWNER, lambda tx: fo.settle(tx, contract_id, version, price_u, now)
        ),
        lambda contract: fo.contract_row(contract, now),
    )
