"""The owner's books: members, accounts, assets, a manual value and the entries of a tab (M7.18),
over book.Book. Each op reads its arguments, calls one Book method and answers in the contract's
shape; the rules (versions, refusals, the ledger's check) are Book's."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from .. import serialize
from ..amfi import settle_new
from ..core.allocation import mf_class
from ..core.days import day_of_instant, is_day
from ..core.kinds import NAME_MAX
from ..core.money import price_ok
from ..errors import ApiError
from ..resolver import WORDS as RESOLVER_WORDS
from ..resolver import ResolverUnavailable
from ..store import Invalid, NotFound, Refused
from . import op
from .common import OWNER, answer, given, maybe_whole, need, parts, whole, work

WORDS = {
    "manual_only": "Only a value you keep by hand, a fund's NAV or a loan's balance can be set here. A share is priced for you.",
    "value": "Enter the value with a real date and a price above zero.",
    "future": "A value cannot be dated after today.",
    "balance": "Enter the outstanding balance with a real date; 0 once the loan is paid off.",
    "loan_from_tab": "A loan's balance is set from the portfolio it is on. Reload the page.",
    "entry": "The entry was incomplete. Reload the page and enter it again.",
    "scheme": "This fund is not in AMFI's list any more. Search for it again.",
}


def _text(message: Mapping[str, Any], name: str) -> Any:
    return message.get(name)


def _entry(message: Mapping[str, Any]) -> Mapping[str, Any]:
    entry = message.get("entry")
    if not isinstance(entry, Mapping):
        raise Invalid(WORDS["entry"])
    return entry


# ---- members and accounts -----------------------------------------------------------------------
@op("member_create")
async def member_create(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.member_create(
            OWNER, message.get("request_id"), message.get("name"), now=now,
            relation=message.get("relation"),
        ),
        serialize.member,
    )  # fmt: skip


@op("member_update")
async def member_update(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.member_update(
            OWNER, whole(message, "id"), whole(message, "version"),
            given(message, "name", "relation"), now=now,
        ),
        serialize.member,
    )  # fmt: skip


@op("account_create")
async def account_create(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.account_create(
            OWNER, message.get("request_id"), whole(message, "member_id"), message.get("name"),
            message.get("kind"), now=now, broker=message.get("broker"), note=message.get("note"),
        ),
        serialize.account,
    )  # fmt: skip


@op("account_update")
async def account_update(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.account_update(
            OWNER, whole(message, "id"), whole(message, "version"),
            given(message, "name", "kind", "broker", "note"), now=now,
        ),
        serialize.account,
    )  # fmt: skip


# ---- assets and a manual value --------------------------------------------------------------------
@op("asset_create")
async def asset_create(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    more = given(
        message, "name", "symbol", "exchange", "isin", "amfi_code", "unit_label", "asset_class",
        "sector", "mcap", "first_value",
    )  # fmt: skip
    if message.get("tags") is not None:
        more["tags"] = message["tags"]
    if message.get("kind") == "liability":  # M7.19 V2: a loan belongs to a tab
        more["tab_id"] = maybe_whole(message, "tab_id")
        more["version"] = maybe_whole(message, "version")
    if message.get("kind") == "listed":
        more = await _resolved(ctx, more, now)
    if message.get("kind") == "mf":
        more = await _scheme(ctx, more)
    asset = await answer(
        lambda: (
            _kept(book, message.get("kind"), more)
            or book.asset_create(
                OWNER, message.get("request_id"), message.get("kind"), now=now, **more
            )
        ),
        serialize.asset,
    )
    if message.get("kind") == "mf":
        await work(lambda: settle_new(ctx, now))
    return asset


def _kept(book, kind: Any, more: Mapping[str, Any]) -> dict | None:
    """The share or fund that is asked for, when the owner has it already. It is kept once, whichever
    portfolios hold it, so a second portfolio's Add sheet, or the same one's after it was closed
    without saving, gets that one. (Refused as "already in your list", it could not be entered in
    another portfolio at all.)"""
    if kind == "mf" and isinstance(more.get("amfi_code"), str):
        return book.asset_find(OWNER, amfi_code=more["amfi_code"])
    if kind != "listed":
        return None
    # The ISIN says which company it is. A symbol can pass to another one: it counts only when the
    # list of contracts gives no ISIN.
    if more.get("isin"):
        return book.asset_find(OWNER, isin=more["isin"])
    return book.asset_find(OWNER, symbol=more["symbol"])


async def _scheme(ctx, more: dict) -> dict:
    """A fund is what AMFI's list says it is: the Add sheet names it by its scheme code, and its
    name and class come from the list. A name that is given stays."""
    code, store = more.get("amfi_code"), need(ctx)
    if more.get("name") or not isinstance(code, str):
        return more
    scheme = await work(lambda: store.read(OWNER, lambda tx: tx.mf_get(code.strip())))
    if scheme is None:
        raise ApiError(404, "not_found", WORDS["scheme"])
    name = scheme["name"]
    return {
        **more,
        "name": name if len(name) <= NAME_MAX else f"{name[: NAME_MAX - 3].rstrip()}...",
        "asset_class": more.get("asset_class") or mf_class(scheme["category"]),
    }


async def _resolved(ctx, more: dict, now: int) -> dict:
    """A listed share is what the master contract says it is: its instrument key, ISIN, name and
    tick size come from there, and a symbol it does not know is refused in words."""
    resolver = ctx.ensure_resolver()
    if resolver is None:
        raise ApiError(503, "unavailable", RESOLVER_WORDS["unavailable"])
    symbol, exchange = more.get("symbol"), more.get("exchange")
    if not isinstance(symbol, str) or exchange not in ("NSE", "BSE"):
        raise ApiError(400, "bad_request", RESOLVER_WORDS["exchange"])

    def look():
        try:
            return resolver.find(symbol, exchange)
        except ResolverUnavailable as exc:
            raise ApiError(503, "unavailable", str(exc)) from None

    found = await asyncio.get_running_loop().run_in_executor(None, look)
    if found is None:
        raise ApiError(
            404,
            "not_found",
            RESOLVER_WORDS["unknown"].format(symbol=symbol.upper(), exchange=exchange),
        )
    return {
        **more,
        "symbol": found.symbol,
        "exchange": found.exchange,
        "name": more.get("name") or found.name,
        "isin": found.isin,
        "instrument_key": found.key,
        "tick_size_u": found.tick_size_u,
        "resolved_at": now,
    }


@op("asset_update")
async def asset_update(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.asset_update(
            OWNER, whole(message, "id"), whole(message, "version"),
            given(message, "name", "asset_class", "sector", "mcap", "tags"), now=now,
        ),
        serialize.asset,
    )  # fmt: skip


@op("price_point_set")
async def price_point_set(ctx, message):
    """The owner's own value of a manual asset or a fund (its NAV), or the balance of a loan, on a
    day; the last one entered for a day stands. A loan's balance is set from the portfolio it is
    on and from that portfolio's version (M7.19 V2)."""
    book, _ = parts(ctx)
    asset_id, day, price_u, now = (
        whole(message, "id"),
        message.get("day"),
        message.get("price_u"),
        ctx.clock(),
    )
    tab_id, version = maybe_whole(message, "tab_id"), maybe_whole(message, "version")

    def run():
        asset = book.store.read(OWNER, lambda tx: tx.get("asset", asset_id))
        if asset is None:
            raise NotFound()
        if asset["kind"] not in ("manual", "liability", "mf"):
            raise Refused(WORDS["manual_only"])
        # A loan's balance may reach 0 (paid off); a value kept by hand is above zero.
        loan = asset["kind"] == "liability"
        if not (is_day(day) and price_ok(price_u) and (price_u > 0 or loan)):
            raise Invalid(WORDS["balance"] if loan else WORDS["value"])
        if day > day_of_instant(now):
            raise Invalid(WORDS["future"])
        if loan:
            if tab_id is None or version is None:
                raise Invalid(WORDS["loan_from_tab"])
            return book.loan_balance_set(OWNER, asset_id, tab_id, version, day, price_u, now=now)

        def write(tx):
            tx.set_price_point(asset_id, day, price_u, now)
            return {"asset_id": asset_id, "day": day, "price_u": price_u}

        return book.store.write(OWNER, write)

    return await answer(run)


@op("loan_move")
async def loan_move(ctx, message):
    """Put a loan that is on no portfolio (entered before a loan had a tab) on this one."""
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.loan_move(
            OWNER,
            whole(message, "id"),
            whole(message, "tab_id"),
            whole(message, "version"),
            now=now,
        )
    )


# ---- the entries of a tab -------------------------------------------------------------------------
def _saved(found: dict) -> dict:
    return {
        **found,
        "activity": None if found["activity"] is None else serialize.activity(found["activity"]),
    }


@op("activities_list")
async def activities_list(ctx, message):
    book, _ = parts(ctx)
    return await answer(
        lambda: book.activities_list(
            OWNER, whole(message, "id"), before=message.get("before"),
            limit=message.get("limit") or 50, asset_id=maybe_whole(message, "asset"),
        ),
        lambda page: {"items": [serialize.activity(a) for a in page["items"]], "next": page["next"]},
    )  # fmt: skip


@op("activity_create")
async def activity_create(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.activity_create(
            OWNER, whole(message, "id"), whole(message, "version"), _entry(message),
            message.get("request_id"), now=now, dry_run=bool(message.get("dry_run")),
        ),
        _saved,
    )  # fmt: skip


@op("activity_update")
async def activity_update(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.activity_update(
            OWNER, whole(message, "id"), whole(message, "version"), _entry(message),
            now=now, dry_run=bool(message.get("dry_run")),
        ),
        _saved,
    )  # fmt: skip


@op("activity_delete")
async def activity_delete(ctx, message):
    book, _ = parts(ctx)
    now = ctx.clock()
    return await answer(
        lambda: book.activity_delete(
            OWNER, whole(message, "id"), whole(message, "version"), now=now
        )
    )
