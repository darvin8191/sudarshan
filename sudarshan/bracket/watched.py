"""What only this process knows of a watched position: its hours, its last price, what was told
(M5.20). The record itself is ``record.py``'s, and only that goes to the file. No I/O.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from sudarshan.bracket import contract as c
from sudarshan.bracket.record import Record


@dataclass(frozen=True)
class Session:
    """The instrument's own trading hours on one day, as OpenAlgo gave them."""

    day: str
    start_ms: int | None  # None: it does not trade that day
    end_ms: int | None
    next_start_ms: int | None
    last: bool = False  # the contract stops trading at ``end_ms`` for good
    stopped: bool = False  # it already has

    @classmethod
    def of(cls, value: Any) -> Session | None:
        if not isinstance(value, Mapping) or not value.get("day"):
            return None
        return cls(
            str(value["day"]), c.whole(value.get("start_ms")), c.whole(value.get("end_ms")),
            c.whole(value.get("next_start_ms")), value.get("last") is True,
            value.get("stopped") is True,
        )  # fmt: skip

    def on(self, now_ms: int) -> bool:
        return self.start_ms is not None and self.end_ms is not None and (
            self.start_ms <= now_ms < self.end_ms
        )  # fmt: skip

    def traded(self, price_ms: int | None) -> bool:
        """Whether a price traded in these hours: the feed repeats yesterday's until the first."""
        return price_ms is not None and self.start_ms is not None and price_ms >= self.start_ms


@dataclass
class Watched:
    """A record and what only this process knows of it."""

    record: Record
    session: Session | None = None
    price: float | None = None
    price_ms: int | None = None  # its trade time
    #: When that price came (monotonic); None: it is not to be judged (heard before the feed was
    #: lost, or before the levels were changed on another price). Only a new trade sets it.
    price_at: float | None = None
    compared: str | None = None  # the session day whose books were read since this start
    look_at: float | None = 0.0  # when the books are due to be read (monotonic); None: not due
    look_fails: int = 0
    looks: int = 0  # how many since the exit was sent
    epoch: int = 0  # moves when a claim is taken, answered or let go
    flat_at: float | None = None
    try_at: float = 0.0  # no exit is asked for before this (monotonic)
    tries: int = 0  # exits in a row that closed nothing
    refused_at: float | None = None  # the first of them that was told
    refused_told: float | None = None  # the last
    held_back_at: float | None = None  # since when another exit holds back a level reached
    told: dict[str, float] = field(default_factory=dict)  # what was told, and when
    task: asyncio.Task | None = None
    asked_at: float = 0.0  # when the exit on its way was asked for
    saved_at: float = 0.0
    saving: bool = False  # a trail's write is on its way; the next one waits for it
    unfed: bool = False  # the feed does not send this contract, though it is connected (W9)
    unheard_at: float | None = None  # since when it should have sent a first price (monotonic)
    price_checked: float = 0.0  # when Upstox was last asked for a quiet contract's price
    dirty: bool = False
    fault_at: float | None = None  # when this program last failed on this position (monotonic)
    cannot: str | None = None  # why it is not being watched now, and since when
    cannot_at: float = 0.0
    cannot_ms: int = 0
    cannot_from: float | None = None  # the first cause in a row of them
    cannot_told: bool = False  # this cause
    cannot_ever: bool = False  # any cause since it was last well
