"""How a screen's own entries moved after they entered (M9.20, GA7.7 and GA7.8). Pure.

An entry is membership's ENTERED: a match that became a member at a run, with the price that run
recorded (the last price at the check) and the screen's conditions at the time (``rule_of``).
BACK, STILL, the first run's baseline and a match that waited for room in the list are not
entries; neither is anything a superseded run judged. ``runs.record`` keeps one ``entry`` row for
each, in the run's own transaction.

Nothing here reads the database, the clock or the feed: every input is an argument.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from typing import Any

#: What changes what a screen matches: where it looks, when it checks and its conditions. Its
#: name, rank, list and alerts do not.
RULE_FIELDS = ("universe", "run", "where")
RULE_CHARS = 16


def rule_of(spec: Mapping[str, Any]) -> str:
    """The screen's conditions as one short id: the first 16 hex characters of sha256 over the
    canonical JSON of its universe, its run and its conditions."""
    canonical = json.dumps(
        {name: spec.get(name) for name in RULE_FIELDS}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:RULE_CHARS]


def entry_rows(
    changes: Iterable[Any],
    *,
    screen_id: int,
    run_id: int,
    session: int,
    tf: str,
    candle: tuple[int, int],
    ran_at: int,
    rule: str,
    entered: str,
) -> list[dict[str, Any]]:
    """The ``entry`` rows of a run: one for each change whose event is ``entered`` (membership's
    ENTERED), with the price the run recorded for it."""
    return [
        {
            "screen_id": screen_id,
            "run_id": run_id,
            "session": session,
            "key": change.row.key,
            "symbol": change.row.symbol,
            "exchange": change.row.exchange,
            "tf": tf,
            "candle_start": candle[0],
            "candle_end": candle[1],
            "ran_at": ran_at,
            "price": change.row.entry_price,
            "rule": rule,
        }
        for change in changes
        if change.event == entered
    ]


__all__ = ["RULE_FIELDS", "entry_rows", "rule_of"]
