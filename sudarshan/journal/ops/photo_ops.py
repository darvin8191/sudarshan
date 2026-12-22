"""``photo_add``, ``photo_get`` and ``photo_remove`` (M14.4: the pictures on a trade)."""

from __future__ import annotations

import asyncio

from .. import photos
from ..core import kinds
from ..views import done, photo_out
from . import op
from .common import OWNER, choice, need, text, whole, work

REQUEST_ID = 64


def _drawing(ctx) -> asyncio.Lock:
    """One picture is drawn at a time: each takes a few megabytes while it is."""
    return ctx.parts.setdefault("photo_lock", asyncio.Lock())


@op("photo_add")
async def photo_add(ctx, args):
    store = need(ctx)
    trip_id = whole(args, "id", low=1)
    kind = choice(args, "kind", kinds.PHOTO_KINDS)
    encoded = text(args, "image_b64", limit=kinds.PHOTO_SEAL_BYTES)
    request_id = text(args, "request_id", limit=REQUEST_ID, default=None) or None
    async with _drawing(ctx):
        picture = await work(lambda: photos.redrawn(photos.decoded(encoded)))
    now = ctx.clock()
    row = await work(
        lambda: store.write(
            OWNER, lambda tx: photos.add(tx, trip_id, kind, picture, request_id, now)
        )
    )
    return photo_out(row)


@op("photo_get")
async def photo_get(ctx, args):
    store = need(ctx)
    photo_id = whole(args, "id", low=1)
    return await work(lambda: store.read(OWNER, lambda tx: photos.file_of(tx, photo_id)))


@op("photo_remove")
async def photo_remove(ctx, args):
    store = need(ctx)
    photo_id = whole(args, "id", low=1)
    await work(lambda: store.write(OWNER, lambda tx: photos.remove(tx, photo_id)))
    return done(photo_id)
