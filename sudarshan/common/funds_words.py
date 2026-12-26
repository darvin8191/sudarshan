"""A funds figure that was not read is said in a sentence, never shown as 0.00 (M3.1).

Upstox's funds service is closed from midnight to 5:30. OpenAlgo's plugin answers then with its
five figures at "0.00", which its session check and outside callers rest on, and with
``service_closed`` beside them. Every other read that failed answers with nothing at all. Neither
is a balance. The Dashboard says the same two sentences
(frontend/src/sudarshan/dashboard/fundsWords.ts).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

#: Beside the zeros of an answer given while the service is closed (broker/upstox/api/funds.py).
CLOSED_MARK = "service_closed"
CLOSED = "Upstox's funds service is closed from midnight to 5:30. Your funds show again after that."
NOT_READ = (
    "Your funds could not be read just now. Look in the Upstox app, or try again in a minute."
)

#: What /funds shows, and what /pnl shows; ``shown`` adds up the first two of each.
FUNDS = ("availablecash", "collateral", "utiliseddebits")
PNL = ("m2mrealized", "m2munrealized")


def _figure(answer: Any, key: str) -> float | None:
    """One figure of a funds answer, or None where the answer has none to read."""
    data: Any = answer.get("data") if isinstance(answer, Mapping) else None
    try:
        value = float(data[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def not_given(answer: Any, keys: Sequence[str] = FUNDS) -> str | None:
    """Why none of these figures can be shown, or None where at least one can be.

    ``answer`` is the funds call's own, {"status": ..., "data": {...}}. One that says itself that
    it failed is left to the caller, which has its own words for that.
    """
    if not isinstance(answer, Mapping) or answer.get("status") != "success":
        return None
    data = answer.get("data")
    if isinstance(data, Mapping) and data.get(CLOSED_MARK):
        return CLOSED
    return NOT_READ if all(_figure(answer, key) is None for key in keys) else None


def shown(answer: Any, keys: Sequence[str], names: Sequence[str]) -> list[tuple[str, float]]:
    """The figures the answer has, each under its name, and last the total of the first two.

    A figure that is missing is left out, and so is a total that would need it.
    """
    figures = [_figure(answer, key) for key in keys]
    first, second = figures[:2]
    figures.append(None if first is None or second is None else first + second)
    return [(name, value) for name, value in zip(names, figures, strict=True) if value is not None]
