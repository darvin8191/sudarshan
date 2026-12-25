"""The ``breadth`` op and its push (M9.9): the F&O breadth as the Screener page's small line shows it,
and as a dashboard card can read it.

``GET /sudarshan/screener/api/breadth`` answers ``payload``: ``at`` (the minute's close it was read at,
epoch ms), ``line`` (the sentence the page shows, null when there is nothing to show) and ``figures``,
one for each of the catalogue's names in its order: ``what``, ``label``, and either ``n``, ``of``,
``total`` and ``pct`` (a decimal string) or ``why`` in words. A figure whose instruments no Active
screen follows is not in it: the line never follows an instrument for its own sake.

The job sends the same payload as ``sudarshan_screener_breadth`` once a minute, when that minute is
sealed, and through the closing prints after the cash close, only when it changed. It is worked out
from the bars in memory (a few ms for every F&O stock and future) and its push is written on the
store thread, awaited, so the loop is never held.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from . import breadth, words
from . import catalog as cat
from .bars import CLOSE_CHECK_MS, MINUTE_MS
from .contract import EVENT_BREADTH
from .ops import op
from .store import OWNER, StoreError

log = logging.getLogger("sudarshan.screener")

TICK_S = 1.0
#: After the cash close the last closing prints are in by its window's end; one more look after.
SETTLED_MS = MINUTE_MS


def payload(found: breadth.Breadth | None, now: int) -> dict[str, Any]:
    """The answer and the push for one reading; nothing to show is a null ``line``."""
    figures: list[dict[str, Any]] = []
    for what, spec in cat.BREADTH.items():
        figure = found.figures.get(what) if found is not None else None
        if figure is None:
            continue
        shown: dict[str, Any] = {"what": what, "label": spec.words}
        if isinstance(figure, breadth.Count):
            shown |= {"n": figure.n, "of": figure.of, "total": figure.total,
                      "pct": words.two_places(figure.share)}  # fmt: skip
        else:
            shown["why"] = words.why_words(figure)
        figures.append(shown)
    return {
        "at": found.at if figures else None,
        "line": words.breadth_line(found, now) if figures else None,
        "figures": figures,
    }


def reading(ctx: Any, now: int) -> dict[str, Any]:
    source = ctx.parts.get("source")
    read = getattr(source, "breadth_now", None)
    return payload(read(now) if callable(read) else None, now)


@op("breadth")
async def breadth_op(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    return reading(ctx, ctx.clock())


async def tick(service, last: tuple | None) -> tuple | None:
    """One look: the payload is pushed when a minute was sealed since ``last`` and what it says
    changed. ``last`` is (the minute looked at, the payload last pushed)."""
    source, now = service.parts.get("source"), service.clock()
    session = source.market.sessions.get("NSE_EQ") if source is not None else None
    if session is None:
        return last
    minute = (now - CLOSE_CHECK_MS) // MINUTE_MS
    over = max(session.end, prints_until(source)) + CLOSE_CHECK_MS + SETTLED_MS
    if now >= over or (last is not None and last[0] == minute):
        return last
    found = reading(service, now)
    if found["line"] is not None and (last is None or found != last[1]):
        body = {"_event": EVENT_BREADTH, **found}
        await service.store.awrite(
            OWNER, lambda tx: tx.outbox_add("push", "breadth", body, now, coalesce=True)
        )
        return minute, found
    return minute, last[1] if last is not None else None


def prints_until(source: Any) -> int:
    """The last moment a closing print may still move the day's last minute (epoch ms; 0: none)."""
    ends = (getattr(s, "auction_until", None) for s in source.market.sessions.values())
    return max((end for end in ends if end), default=0)


async def run_breadth(service, *, tick_s: float = TICK_S) -> None:
    """The job: ``tick`` every second; a failure is said once in the journal and tried again."""
    if service.store is None:
        return
    last: tuple | None = None
    failed = False
    while True:
        try:
            last = await tick(service, last)
            failed = False
        except StoreError:
            log.warning("the F&O breadth could not be queued for the page")
        except Exception:
            if not failed:
                log.exception("the F&O breadth could not be worked out")
            failed = True
        await asyncio.sleep(tick_s)


__all__ = ["payload", "reading", "run_breadth", "tick"]
