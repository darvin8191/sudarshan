"""Net worth's ops (M7.41), the owner's alone: none is a family op.

``networth`` answers the parts now, the figures at the service's prices and the lines over time. It
reads three parts of the Upstox account, its holdings, its mutual funds and its funds, through the
reader (its memory, its budget, its words). ``networth_close`` is the family's figure at the newest full close: it asks
Upstox nothing, and it is what OpenAlgo passes on to a member the owner switched the total on for.
"""

from __future__ import annotations

from .. import networth
from . import op
from .common import answer, parts, scope_now, warmed
from .risk_ops import settings_of
from .upstox_ops import _max_age


@op("networth")
async def networth_now(ctx, message):
    _, views = parts(ctx)
    scope, age = scope_now(), _max_age(message)
    book = await ctx.ensure_upstox().book(["holdings", "mutual_funds", "funds"], age)
    await warmed(ctx)
    now = ctx.clock()

    def run(tx):
        found = networth.report(views, tx, book, now)
        return {**found, "settings_version": settings_of(tx)["version"]}

    return await answer(lambda: views.store.read(scope, run))


@op("networth_close")
async def networth_close(ctx, message):
    _, views = parts(ctx)
    scope, now, member = scope_now(), ctx.clock(), message.get("member")
    return await answer(
        lambda: views.store.read(scope, lambda tx: networth.closing(views, tx, now, member))
    )
