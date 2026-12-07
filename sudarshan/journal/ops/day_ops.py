"""``day_curve``, ``day_levels_get`` and ``day_levels_set`` (N12.3, M16.6): the day's recorded P&L
and the levels it is told at.

* ``day_curve`` answers today's kept minutes, the day's best and worst, and the figure of this
  instant as the day watch holds it (``daywatch.py``). A read of a record, never market data.
* The levels live in the owner's settings document (one version with the report settings):
  ``day_loss_paise``, ``day_profit_paise``, ``day_giveback_pct`` and
  ``day_giveback_floor_paise``. None is set until the owner types one, and nothing is sent to
  Telegram while none is set. A level is a positive sum: the loss level is typed as the size of
  the loss. "Gave back" needs its share and its floor together.
* After a change the day watch reads the levels at once, so a new level is judged on the next
  figure and not a minute later.

Owner only, as every route of the journal's bridge; the write needs the app's CSRF token there.
"""

from __future__ import annotations

from typing import Any

from ..core import daywatch as rule
from ..core import kinds
from ..core.money import ist_day
from ..daywatch import LEVEL_KEYS as KEYS
from ..daywatch import MODE, daywatch_for
from ..errors import ApiError
from ..views import done
from . import op
from .common import OWNER, need, whole, work

LEVEL_MIN_PAISE = 100
LEVEL_MAX_PAISE = 10**13
BOTH = (
    "Gave back needs both boxes: the share of the best, and the sum the best must pass first. "
    "Fill both, or clear both."
)


def levels_of(settings: dict[str, Any]) -> dict[str, Any]:
    """The four levels out of the settings document, under the rule's names."""
    return {name: settings.get(key) for name, key in KEYS.items()}


@op("day_curve")
async def day_curve(ctx, args):
    store = need(ctx)
    now = ctx.clock()
    today = ist_day(now)
    rows = await work(lambda: store.read(OWNER, lambda tx: tx.day_minutes(MODE, today)))
    watch = ctx.parts.get("daywatch")
    best, worst = rule.extremes(rows)
    figure = None
    if watch is not None and watch.day == today:
        best = watch.state.get("best") or best
        worst = watch.state.get("worst") or worst
        last = watch.state.get("last")
        if last is not None:
            figure = {name: last[name] for name in ("pnl_paise", "open_trades", "closed_trades",
                                                    "fresh", "waiting", "approximate", "at_ms")}  # fmt: skip
    mark = lambda point: point and {"pnl_paise": point[0], "at_ms": point[1]}  # noqa: E731
    return {
        "day": today,
        "points": [
            {"minute": r["minute"], "pnl_paise": r["pnl_paise"], "complete": r["complete"]}
            for r in rows
        ],
        "best": mark(best),
        "worst": mark(worst),
        "now": figure,
    }


@op("day_levels_get")
async def day_levels_get(ctx, args):
    store = need(ctx)
    today = ist_day(ctx.clock())

    def read(tx):
        return tx.settings(), tx.day_levels_spoken(today)

    settings, spoken = await work(lambda: store.read(OWNER, read))
    return {
        **levels_of(settings),
        "version": settings["version"],
        "spoken": [name for name in kinds.LEVEL_NAMES if name in spoken],
    }


@op("day_levels_set")
async def day_levels_set(ctx, args):
    store = need(ctx)
    version = whole(args, "version", low=0)
    changes: dict[str, Any] = {}
    for name, key in KEYS.items():
        if name not in args:
            continue
        if args[name] is None:
            changes[key] = None
        elif name == "giveback_pct":
            changes[key] = whole(args, name, low=rule.GIVEBACK_MIN, high=rule.GIVEBACK_MAX)
        else:
            changes[key] = whole(args, name, low=LEVEL_MIN_PAISE, high=LEVEL_MAX_PAISE)
    now = ctx.clock()

    def write(tx):
        current = {k: v for k, v in tx.settings().items() if k != "version"}
        after = {**current, **changes}
        if (after["day_giveback_pct"] is None) != (after["day_giveback_floor_paise"] is None):
            raise ApiError(422, "refused", BOTH, "giveback_pct")
        return tx.settings_save(after, version, now)["version"]

    new_version = await work(lambda: store.write(OWNER, write))
    if ctx.enabled and "daywatch" in ctx.parts:
        await daywatch_for(ctx).sync()
    return done(None, new_version, None)
