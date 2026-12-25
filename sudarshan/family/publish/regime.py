"""What TRINETRA reads in the market now, as one line for a member (M13.7): the publisher's side.

Read from the TRINETRA view's own service as the owner's page reads it (``ring.py``, op ``state``);
with that service switched off there is nothing to say. What leaves is the market regime of NIFTY and
BANKNIFTY: TRINETRA's own short words for it (only while they are the known words of a reading,
``partmask.label``; else they are left out), which way it leans, since when, and when it was read.

Never its score or confidence, a level, an input, its explanation, an alert, or another of its
readings: a member is shown how the market is read, not a trade.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .. import partmask
from ..contract import REGIME_BIASES, REGIME_FRESH, REGIME_QUALITIES
from ..fields import rows, whole
from . import Grant, ring

KIND, REF = "regime", "market"
MODULE = "regime"
INSTRUMENTS = ("NIFTY", "BANKNIFTY")


def _row(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    if raw.get("bias") not in REGIME_BIASES or raw.get("quality") not in REGIME_QUALITIES:
        return None
    # TRINETRA's label is free text: passed only when it is made of the known words alone.
    return {"instrument": raw["instrument"], "label": partmask.label(raw.get("label")),
            "bias": raw["bias"],
            "quality": raw["quality"], "since": whole(raw.get("since_ms")),
            "as_of": whole(raw.get("as_of_ms"))}  # fmt: skip


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    grant.need(KIND, REF)
    nothing = {"fresh": "never", "read_at": None, "rows": []}
    try:
        found = ring.ask("signals", "state")
    except ring.Off:
        return {"state": "off", **nothing}
    except ring.Down:
        return {"state": "down", **nothing}
    told = found.get("freshness") if isinstance(found.get("freshness"), dict) else {}
    readings = {r["instrument"]: r for r in rows(found.get("readings"))
                if r.get("module") == MODULE and r.get("instrument") in INSTRUMENTS
                and r.get("lapsed") is not True}  # fmt: skip
    if told.get("status") not in REGIME_FRESH or told["status"] == "never":
        return {"state": "ok", **nothing}
    found_rows = (_row(readings[name]) for name in INSTRUMENTS if name in readings)
    return {"state": "ok", "fresh": told["status"], "read_at": whole(told.get("published_ms")),
            "rows": [r for r in found_rows if r is not None]}  # fmt: skip
