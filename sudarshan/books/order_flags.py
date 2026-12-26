"""The settings of four order features, each off until the owner turns it on.

- ``SUDARSHAN_LEFTOVER_CANCEL`` (M5.20, N10.4): when a stop or a target fills and closes a
  position, the other order is cancelled by itself (``sudarshan/books/leftover_cancel.py``).
- ``SUDARSHAN_LEGS_TOGETHER`` (M11.7): the legs picked on the option chain are placed from one
  confirmation (``sudarshan/books/legs.py``).
- ``SUDARSHAN_CONVERT_POSITION`` (M6.9): a position is converted from Intraday to Overnight or
  Delivery (``sudarshan/books/convert.py``).
- ``SUDARSHAN_SCALP_STOP_AT_ONCE`` (M6.9): in Semi-Auto the close of a stop, a target or a trail of the
  scalping terminal goes at once instead of waiting for approval (``sudarshan/books/scalp_stops.py``).

Each takes one of three stages:

- ``off`` (the default): nothing is sent by it and no screen shows it.
- ``sandbox``: only while the app is in Analyze mode, on the sandbox's own orders and positions.
- ``on``: in Live too.

They send, change or cancel orders that were not sent, or that waited, before, so they ship off
(.claude/rules/sudarshan.md, "Feature flags"). A stage is read on every call; any other value
reads as ``off``, with one warning in the log. The settings live in OpenAlgo's ``.env``, where a
release writes them (``sudarshan/ops/deploy/openalgo-env.conf``).
"""

from __future__ import annotations

import os

from utils.logging import get_logger

logger = get_logger(__name__)

LEFTOVER_CANCEL = "SUDARSHAN_LEFTOVER_CANCEL"
LEGS_TOGETHER = "SUDARSHAN_LEGS_TOGETHER"
CONVERT_POSITION = "SUDARSHAN_CONVERT_POSITION"
#: The three that ``LEGS.md`` describes.
FEATURES = (LEFTOVER_CANCEL, LEGS_TOGETHER, CONVERT_POSITION)
SCALP_STOP_AT_ONCE = "SUDARSHAN_SCALP_STOP_AT_ONCE"

OFF, SANDBOX, ON = "off", "sandbox", "on"
STAGES = (OFF, SANDBOX, ON)
#: The two books an order goes to, as ``sudarshan.books.exit_guard`` names them.
LIVE_BOOK, SANDBOX_BOOK = "live", "sandbox"

_warned_about: dict[str, str] = {}


def stage(name: str) -> str:
    """The stage ``name`` is set to in the environment: ``off``, ``sandbox`` or ``on``."""
    raw = os.environ.get(name)
    if raw is None:
        return OFF
    value = raw.strip().strip("'\"").lower()
    if value in STAGES:
        return value
    if value and _warned_about.get(name) != raw:
        _warned_about[name] = raw
        logger.warning(f"{name} has a value it does not know; it stays off")
    return OFF


def covers(name: str, book: str) -> bool:
    """Whether ``name`` may act in ``book`` ("live" or "sandbox") now."""
    now = stage(name)
    if book == LIVE_BOOK:
        return now == ON
    return book == SANDBOX_BOOK and now in (SANDBOX, ON)


def for_page() -> dict[str, str]:
    """The stages of the two features a screen offers, for the session facts the page reads
    (``blueprints/auth.py``). They only decide what is offered: every request is checked again."""
    return {"legs_together": stage(LEGS_TOGETHER), "convert_position": stage(CONVERT_POSITION)}
