"""The kinds that live in a module each (M10.2, v0.26.0 on), and the one line that registers them.

To add a kind: write its module here with the names ``kindbase.KindModule`` lists, and put it in
``MODULES``. spec.py then checks and stores it, conditions.py asks it for its edges, words.py for
its words, and the runtime reads the earlier candles it ``needs``. On the phone it is a part with
one line in ``frontend/src/sudarshan/alerts/kinds.ts`` and its fields with one in KindFields.tsx. Its
vectors go in ``tests/vectors/<name>.json``. README.md, "Adding a kind of alert".

A module here imports kindbase, grain, sessions, clock, past, chain, ownyear and wording, never spec,
conditions, engine, book or words: those read this registry.
"""

from __future__ import annotations

from sudarshan.alerts.market.kinds import (
    indicator,
    iv_rank,
    max_pain,
    pcr,
    position,
    prev_day,
    vix_rank,
)

MODULES = {
    module.NAME: module
    for module in (indicator, prev_day, position, pcr, max_pain, vix_rank, iv_rank)
}
