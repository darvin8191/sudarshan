"""EMA and RSI over candle closes (M10.2 type 3, kind ``indicator``), as TradingView works them. Pure.

No I/O of any kind, as the engine: closes in, figures out, so the service, the replay check and the
golden vectors (tests/vectors/indicators.json) run the same code. Floats, as a chart uses: the
closes are paise, so an EMA is in paise too, and an RSI is 0 to 100.

    ema   ta.ema(close, n): no value for the first n - 1 candles; the n-th is the simple average of
          the first n closes (the seed); then ema = close x a + ema before x (1 - a), a = 2 / (n + 1)
    rsi   ta.rsi(close, n): the rises and the falls from one close to the next, each smoothed
          Wilder's way (ta.rma): the simple average of the first n of them, then
          (average before x (n - 1) + now) / n. RSI = 100 - 100 / (1 + rises / falls); 100 when
          nothing fell, 0 when nothing rose. Its first value is on candle n + 1.

A chart has more candles behind it than this service reads, so its seed is older. What is left of
the seed after k candles is (1 - a) to the power k for an EMA and ((n - 1) / n) to the power k for
an RSI. ``ema_need`` and ``rsi_need`` ask for enough of them to leave under about 0.05% of it, and
``ema_enough`` and ``rsi_enough``, the least a figure is judged on, for under 2%: a seed is a few
percent off the price at most, so that is a few hundredths of a percent of the price.

The screener's EMA (screener/library.py) is seeded with the first close instead, its library's
convention; after the same warm-up the two agree to the same 0.05%.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

#: Lengths the kind takes: a chart's usual ones and room around them.
EMA_LENGTHS = (2, 200)
RSI_LENGTHS = (2, 50)
#: Closed candles asked for, and the least judged on, as multiples of the length, the seed's own
#: included: e^-8 and e^-4 of the seed are left for an EMA, e^-9 and e^-4 for an RSI.
EMA_TIMES, RSI_TIMES = 5, 10
EMA_ENOUGH, RSI_ENOUGH = 3, 5


class Rsi(NamedTuple):
    """The running averages behind an RSI, and the close they stand at."""

    rise: float
    fall: float
    close: float

    @property
    def value(self) -> float:
        if self.fall == 0:
            return 100.0
        if self.rise == 0:
            return 0.0
        return 100.0 - 100.0 / (1.0 + self.rise / self.fall)


def ema_need(length: int) -> int:
    return EMA_TIMES * length


def ema_enough(length: int) -> int:
    return EMA_ENOUGH * length


def rsi_need(length: int) -> int:
    return RSI_TIMES * length


def rsi_enough(length: int) -> int:
    return RSI_ENOUGH * length


def ema_next(before: float, close: float, length: int) -> float:
    """The EMA one candle later."""
    return before + (close - before) * 2.0 / (length + 1)


def ema(closes: Sequence[float], length: int) -> float | None:
    """The EMA at the last close; None while there are fewer than ``length``."""
    if length < 1 or len(closes) < length:
        return None
    value = sum(closes[:length]) / length
    share = 2.0 / (length + 1)
    for close in closes[length:]:
        value += (close - value) * share
    return value


def rsi_next(before: Rsi, close: float, length: int) -> Rsi:
    """The averages one candle later."""
    move = close - before.close
    rise, fall = (move, 0.0) if move > 0 else (0.0, -move)
    return Rsi((before.rise * (length - 1) + rise) / length,
               (before.fall * (length - 1) + fall) / length, close)  # fmt: skip


def rsi(closes: Sequence[float], length: int) -> Rsi | None:
    """The averages at the last close; None while there are fewer than ``length`` + 1."""
    if length < 1 or len(closes) < length + 1:
        return None
    rise = fall = 0.0
    before = closes[0]
    for close in closes[1 : length + 1]:
        move = close - before
        if move > 0:
            rise += move
        else:
            fall -= move
        before = close
    state = Rsi(rise / length, fall / length, before)
    for close in closes[length + 1 :]:
        state = rsi_next(state, close, length)
    return state
