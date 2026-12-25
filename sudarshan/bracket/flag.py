"""Whether the server may watch a position and close it: ``SUDARSHAN_BRACKET`` (M5.20).

- ``off`` (the default): no route answers as anything but switched off, no page shows it, and the
  service ``sudarshan-bracket`` opens nothing and follows no price.
- ``sandbox``: only a sandbox position is watched, whatever is in the file.
- ``on``: Live positions too.

OpenAlgo reads it on every request; the service reads it at start from OpenAlgo's ``.env``, and
hears from OpenAlgo with every answer, so a stage lowered while the service runs stops it acting at
the next request. Any other value reads as ``off``. Pure but for the environment lookup: no log
line here, because the service must not load OpenAlgo's logging module (its importer's settings).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

ENV = "SUDARSHAN_BRACKET"
OFF, SANDBOX, ON = "off", "sandbox", "on"
STAGES = (OFF, SANDBOX, ON)


def read(raw: str | None) -> str:
    """The stage a written value means: one of the three, else ``off``."""
    value = str(raw or "").strip().strip("'\"").lower()
    return value if value in STAGES else OFF


def stage(env: Mapping[str, str] | None = None) -> str:
    """The stage set in ``env`` (this process's environment by default)."""
    return read((os.environ if env is None else env).get(ENV))


def session_facts() -> dict[str, str]:
    """What the page's session facts carry (blueprints/auth.py): the stage, and nothing at all
    while the watch is off, so the answer is then what it was before this existed."""
    now = stage()
    return {} if now == OFF else {"server_watch": now}


def covers(stage_now: str, book: str) -> bool:
    """Whether the server may watch, and close, a position in ``book`` at this stage."""
    if book == "live":
        return stage_now == ON
    if book == "sandbox":
        return stage_now in (SANDBOX, ON)
    return False
