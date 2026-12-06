"""Volume in the last minutes against the session's usual (M10.2 type 4a). Pure.

No I/O of any kind, as the engine and figures.py: every input is an argument, every answer a
return value, so the service and the golden vectors (tests/vectors/volume.json) run the same code.
The engine, the words and the form come in later PRs; nothing calls this yet.

What an alert of this kind judges, from the feed's own day volume (``vtt``: ticks only, no REST):

    recent = the day volume now - the day volume at the window's start (X minutes ago)
    usual  = (the day volume at the window's start - the day volume at the session's first
              figure) x X / (the minutes from that first figure to the window's start)

It fires when ``recent`` is at least N times ``usual``: "volume in the last 15 minutes is 3 times
the session's usual". The usual counts from the first figure seen in the session, so the volume
of the pre-open auction (already in the day volume at the open) and a late start both stay out of
it, and a message can say from when it counts. Nothing is judged until the window has a figure at
or before its start and the usual has at least two windows behind it (``MIN_WINDOWS``): a usual
taken from a minute or two of trading is no usual at all.

Samples are (when in epoch ms, day volume) pairs, oldest first, the session's first figure kept
as the first pair, and at most one pair per ``SAMPLE_MS`` after it (``keep``): a key that ticks
ten times a second holds about 360 pairs for an hour's window, not 36,000. A window's start is
the newest pair at or before it, so it is up to ``SAMPLE_MS`` early: the window is that much
longer, never shorter.

Type 4b (against the volume of earlier sessions) needs their volume, which no tick carries: later.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

#: No day volume in the frame yet (absent, 0 or not a number).
WAITING_VOLUME = "waiting_volume"
#: No figure at or before the window's start yet: the window is not X minutes long yet.
WAITING_WINDOW = "waiting_window"
#: The usual has fewer than MIN_WINDOWS windows behind it, or no volume in them.
WAITING_USUAL = "waiting_usual"
#: The windows the form offers, in minutes.
WINDOWS = (5, 15, 30, 60)
#: The usual needs this many windows of trading behind the window's start.
MIN_WINDOWS = 2
#: One sample pair per this many ms at most (the session's first figure is always kept).
SAMPLE_MS = 10_000
#: Typed multiples: from 1.5 to 20 times the usual, one decimal.
TIMES_RANGE = (Decimal("1.5"), Decimal(20))
MINUTE_MS = 60_000


class Sample(NamedTuple):
    at: int
    volume: int


class Judged(NamedTuple):
    """What one figure means to an alert: the volume of the last ``minutes`` (the value), the
    edge it must reach (``up``), the usual it was worked from (per window, rounded up), and the
    session's first figure the usual counts from."""

    value: int
    up: int
    usual: int
    since: Sample


def day_volume(frame) -> int | None:
    """The frame's day volume; None when it carries none (absent, 0, or not a finite number)."""
    value = frame.get("vtt")
    if value.__class__ not in (int, float) or not math.isfinite(value) or value <= 0:
        return None
    return round(value) or None


def keep(samples: tuple[Sample, ...], at: int, volume: int, horizon_ms: int) -> tuple[Sample, ...]:
    """The pairs after one more figure: the first figure kept, one pair per SAMPLE_MS after it,
    and none older than needed for a window of ``horizon_ms`` (the newest pair at or before the
    horizon stays: it is that window's start). The caller starts them again at each session
    (``keep((), ...)``). A day volume lower than the last pair's cannot be compared with it (a
    feed that started again): the pairs start again from it. A figure older than the last pair
    changes nothing."""
    if not samples or volume < samples[-1].volume:
        return (Sample(at, volume),)
    if at - samples[-1].at < SAMPLE_MS:
        return samples
    first, rest = samples[0], [*samples[1:], Sample(at, volume)]
    edge = at - horizon_ms
    while len(rest) > 1 and rest[1].at <= edge:
        rest.pop(0)
    return (first, *rest)


def window_start(samples: tuple[Sample, ...], at: int, minutes: int) -> Sample | None:
    """The newest pair at or before ``minutes`` before ``at``; None when there is none."""
    edge = at - minutes * MINUTE_MS
    found = None
    for sample in samples:
        if sample.at > edge:
            break
        found = sample
    return found


def judge(samples: tuple[Sample, ...], at: int, volume: int, minutes: int, times: Decimal):
    """The alert's figure at ``at`` with the day volume ``volume`` (the pairs before it in
    ``samples``): a ``Judged``, or the waiting code when it cannot be judged yet."""
    start = window_start(samples, at, minutes)
    if start is None:
        return WAITING_WINDOW
    first = samples[0]
    behind = start.at - first.at
    traded = start.volume - first.volume
    if behind < MIN_WINDOWS * minutes * MINUTE_MS or traded <= 0:
        return WAITING_USUAL
    usual = Decimal(traded) * minutes * MINUTE_MS / behind
    up = int((usual * times).to_integral_value(ROUND_CEILING))
    return Judged(volume - start.volume, max(up, 1), int(usual.to_integral_value(ROUND_CEILING)),
                  first)  # fmt: skip


def snap_times(text) -> str | None:
    """What the form shows, and the service stores, for a typed multiple: one decimal at most and
    no trailing zero ("3" is "3", "2.50" is "2.5", "2.55" is "2.6"). None: not a plain number."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or any(ch not in "0123456789." for ch in text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return format(number.quantize(Decimal("0.1"), ROUND_HALF_UP).normalize(), "f")


def in_range(times: Decimal) -> bool:
    low, high = TIMES_RANGE
    return low <= times <= high
