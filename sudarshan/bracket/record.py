"""One watched position: its record, its claim, and what the phone is shown (M5.20). No I/O.

The record is the engine's; the store writes it whole and reads it back after a restart. The
service is one process with one event loop, so the record in memory is the truth and the file its
copy, written in the order things happened (``store.WatchStore.call``: one thread).
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from typing import Any

from sudarshan.bracket import contract as c
from sudarshan.bracket.rules import Levels, Trail, starts_at

#: A claim's life. ``ASKED``: written before the request goes; an answer has not come (or the
#: process ended before one did, R5). ``SENT``: OpenAlgo named an order. ``MAYBE``: it may have.
ASKED, SENT, MAYBE = "asked", "sent", "maybe"
#: How many lines of its history the phone is given.
HISTORY_SHOWN = 8


@dataclass
class Claim:
    """The one claim on a position's exit: taken in the step that decides, written before the
    request goes, let go only when nothing was sent or the books show how it ended."""

    leg: str
    level: float
    price: float
    quantity: int  # what was asked for, then what was sent (a freeze-sized part of it, L14)
    at_ms: int
    token: str  # one use: names this attempt in the log on both sides
    state: str = ASKED
    held: int = 0  # what was held when it was taken
    orders: list[str] = field(default_factory=list)  # the orders OpenAlgo named for it

    def as_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def of(cls, value: Any) -> Claim | None:
        if not isinstance(value, dict):
            return None
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in value.items() if k in known})


@dataclass
class Record:
    """A watched position, as the file holds it."""

    book: str
    exchange: str
    symbol: str
    product: str
    side: str
    instrument_key: str
    lot: int
    tick: float
    quantity: int
    average: float
    stop: float | None = None
    target: float | None = None
    trail: Trail | None = None
    average_now: float | None = None
    stop_now: float | None = None
    best: float | None = None
    trailing: bool = False
    state: str = c.WATCHING
    claim: Claim | None = None
    note: str | None = None
    end_code: str | None = None
    end_text: str | None = None
    set_ms: int = 0
    changed_ms: int = 0
    ended_ms: int | None = None
    version: int = 1
    id: int = 0
    happened: list[dict[str, Any]] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return c.position_key(self.book, self.exchange, self.symbol, self.product)

    @property
    def open(self) -> bool:
        return self.state in c.OPEN_STATES

    def levels(self) -> Levels:
        return Levels(self.side, self.average, self.quantity, self.tick, self.stop, self.target,
                      self.trail, self.stop_now, self.best)  # fmt: skip

    def copy(self) -> Record:
        """What the store writes: a snapshot, so a tick after the hand-over changes nothing in
        it."""
        claim = replace(self.claim) if self.claim is not None else None
        return replace(self, claim=claim, happened=list(self.happened))

    def shown(self) -> dict[str, Any]:
        """The record as the phone reads it: no claim token, no feed key."""
        claim = self.claim
        return {
            "id": self.id,
            "version": self.version,
            "book": self.book,
            "exchange": self.exchange,
            "symbol": self.symbol,
            "product": self.product,
            "side": self.side,
            "quantity": self.quantity,
            "tick": self.tick,
            "average": self.average,
            "average_now": self.average_now,
            "stop": self.stop,
            "target": self.target,
            "trail": self.trail.as_dict() if self.trail else None,
            "stop_now": self.stop_now if self.stop_now is not None else self.stop,
            "best": self.best,
            "trailing": self.trailing,
            "starts_at": starts_at(self.levels()),
            "state": self.state,
            "exit": {
                "leg": claim.leg,
                "level": claim.level,
                "price": claim.price,
                "quantity": claim.quantity,
                "at_ms": claim.at_ms,
                "confirmed": claim.state == SENT,
            }
            if claim is not None
            else None,
            "note": self.note,
            "ended": {"code": self.end_code, "text": self.end_text, "at_ms": self.ended_ms}
            if self.state == c.ENDED
            else None,
            "set_ms": self.set_ms,
            "changed_ms": self.changed_ms,
            "happened": self.happened[-HISTORY_SHOWN:],
        }
