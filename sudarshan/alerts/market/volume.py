"""Volume spikes (M10.2 type 4, kind ``volume``), two ways. Pure.

No I/O of any kind, as the engine and figures.py: every input is an argument, every answer a
return value, so the service and the golden vectors (tests/vectors/volume.json) run the same code.
Both ways judge the feed's own day volume (``vtt``, the shares or contracts traded today).

The window way: the last W minutes against the session's usual.

    volume now = the day volume now - the day volume at the start of the minute W - 1 minutes
                 back (the minute now counts as one of the W)
    usual      = the mean of the EARLIER windows of W minutes that end where this one starts

It is met when the volume now is at least K times the usual, the usual is above 0 and the volume
now is at least the floor. With W = 5 at 09:50:20 the window starts at 09:46:00 and the usual is
the mean of the six windows from 09:16:00 to 09:46:00.

What it needs is the day volume at the start of each minute, kept from the first figure seen
inside the session (``Marks``). A minute with no frame traded nothing, so its start is the last
figure seen before it. The start of the minute of the first figure is not known (the figure
came inside it), so nothing is judged until (EARLIER + 1) x W whole minutes lie after that
minute's start: "Warming up until 09:50" for a first figure at 09:15 and W = 5. Figures from
before the session's start (the pre-open auction's frames) are never kept, and the auction's
volume, already in the day volume at the open, is in no difference of two starts. A service that
starts again has no marks, and neither has a key after a pause in checking (the volume traded
inside the pause would land in the minute of the first frame after it): both warm up again.

The day way: the day volume against the mean daily volume of the last N complete sessions,
which no tick carries: the runtime reads them from OpenAlgo's history once a session and hands
them in. It is met when the day volume reaches K times that average.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

#: The frame field both ways judge.
SOURCE = "vtt"
WINDOW, DAY = "window", "day"
#: No day volume in the frame yet (absent, 0 or not a number).
WAITING_VOLUME = "waiting_volume"
#: The window way has too few minutes behind it; the alert's detail is when it has enough.
WARMING = "warming_up"
#: It would have enough only after today's session has ended.
WARMING_LATE = "warming_late"
#: The day way has no earlier sessions' volume yet; the detail is the days asked for.
WAITING_AVERAGE = "waiting_average"
#: Fewer than MIN_DAYS earlier sessions exist, or none of them traded.
SHORT_HISTORY = "short_history"
#: The windows in minutes.
WINDOWS = (1, 5, 15, 30, 60)
#: The usual is the mean of this many earlier windows.
EARLIER = 6
#: Typed multiples, one decimal: from 1.1 to 100 times.
TIMES_RANGE = (Decimal("1.1"), Decimal(100))
FLOOR_MAX = 10_000_000_000
#: The day way: N from 5 to 60 sessions, and an average needs at least MIN_DAYS of them.
DAYS_RANGE = (5, 60)
MIN_DAYS = 5
MINUTE_MS = 60_000
#: Starts kept per key: enough for the longest window.
KEEP = (EARLIER + 1) * max(WINDOWS)
#: An edge no value reaches.
NEVER = 1 << 62


class Marks(NamedTuple):
    """One key's day volume at the start of each minute, since its first figure of the session."""

    #: When the first figure was seen (epoch ms), and the minute it was in (epoch minutes).
    since_at: int
    since: int
    #: The minute of the last figure, and that figure.
    minute: int
    last: int
    #: ``starts[-1 - j]`` is the day volume at the start of minute ``minute - j``; the newest
    #: KEEP of them, and none for ``since`` itself.
    starts: tuple[int, ...] = ()


class Warming(NamedTuple):
    """Not judged yet: enough minutes lie behind at ``until`` (epoch ms)."""

    until: int


class Judged(NamedTuple):
    """The volume of the last W minutes, the edge it must reach, and the usual (rounded)."""

    value: int
    up: int
    usual: int


def day_volume(frame) -> int | None:
    """The frame's day volume; None when it carries none (absent, 0, or not a finite number)."""
    value = frame.get(SOURCE)
    if value.__class__ not in (int, float) or not math.isfinite(value) or value <= 0:
        return None
    return round(value) or None


def keep(marks: Marks | None, at: int, volume: int, opened: int) -> Marks | None:
    """The marks after one more figure, seen at ``at`` (epoch ms) in a session that started at
    ``opened``. A figure from before the session's start is not kept. A day volume lower than
    the last cannot be compared with it (a feed that started again): the marks start again from
    it. A figure of an earlier minute than the last changes nothing."""
    if at < opened:
        return marks
    minute = at // MINUTE_MS
    if marks is None or volume < marks.last:
        return Marks(at, minute, minute, volume)
    if minute < marks.minute:
        return marks
    if minute == marks.minute:
        return marks._replace(last=volume)
    starts = (marks.starts + (marks.last,) * (minute - marks.minute))[-KEEP:]
    return Marks(marks.since_at, marks.since, minute, volume, starts)


def after_pause(marks: Marks | None, pauses) -> Marks | None:
    """None when a pause in checking (clock.Pause) reaches past the marks' first figure: the
    minutes inside it were not seen, so the key warms up again from the next figure."""
    if marks is None:
        return None
    for pause in pauses:
        if pause.end is None or pause.end > marks.since_at:
            return None
    return marks


def ready_at(marks: Marks, minutes: int) -> int:
    """When a window of ``minutes`` can first be judged on these marks (epoch ms)."""
    return (marks.since + (EARLIER + 1) * minutes) * MINUTE_MS


def judge(marks: Marks, at: int, minutes: int, times: Decimal, floor: int = 0):
    """The window way at ``at`` on marks that hold the figure of ``at`` (``keep`` first): a
    ``Judged``, or a ``Warming`` while too few minutes lie behind."""
    until = ready_at(marks, minutes)
    need = (EARLIER + 1) * minutes
    if at < until or len(marks.starts) < need:
        return Warming(until)
    start = marks.starts[-minutes]
    behind = start - marks.starts[-need]
    value = marks.last - start
    if behind <= 0:  # nothing traded in the earlier windows: no usual, so nothing to reach
        return Judged(value, NEVER, 0)
    usual = Decimal(behind) / EARLIER
    up = int((usual * times).to_integral_value(ROUND_CEILING))
    return Judged(value, max(up, floor, 1), int(usual.to_integral_value(ROUND_HALF_UP)))


def average(volumes, days: int) -> tuple[int, int] | None:
    """(the mean of the last ``days`` daily volumes, how many it took), oldest first in
    ``volumes``; fewer are taken when fewer exist, and None under MIN_DAYS or with no volume."""
    taken = [v for v in volumes if v.__class__ is int and v >= 0][-days:]
    if len(taken) < MIN_DAYS or not sum(taken):
        return None
    mean = (Decimal(sum(taken)) / len(taken)).to_integral_value(ROUND_HALF_UP)
    return int(mean), len(taken)


def day_edge(mean: int, times: Decimal) -> int:
    """The day volume that is ``times`` the average, rounded up."""
    return max(int((Decimal(mean) * times).to_integral_value(ROUND_CEILING)), 1)


def ratio(value: int, base: int) -> str:
    """'4.1' for 245600 on 59900: one decimal, cut and never rounded up, no trailing zero."""
    if base <= 0:
        return ""
    cut = (Decimal(value) / base).quantize(Decimal("0.1"), ROUND_DOWN)
    return format(cut.normalize(), "f")


def snap_times(text) -> str | None:
    """What the form shows, and the service stores, for a typed multiple: one decimal at most and
    no trailing zero ("3" is "3", "2.50" is "2.5", "2.55" is "2.6"). None: not a plain number."""
    if isinstance(text, int | float) and not isinstance(text, bool):
        text = str(text)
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
