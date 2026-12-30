"""Alerts that cannot be judged, told once (M10.2). Pure: the runtime steps it every second.

The market is open and the price feed is up, and still an Active alert can have nothing to be judged
on: its position's books cannot be read, one of an index's options is silent, its earlier candles are
not there. Its card says so at once, and the page's head line counts it. Once that has lasted
``TELL_MS`` the owner is told on Telegram as well, since he counts on the alert, and once more when it is
judged again:

- one message for one cause, naming how many alerts it holds up, never one per alert;
- at most one such pair per cause a day: a later stretch stands on the cards and in the head line;
- judged again means for ``BACK_MS`` without a break, so a flicker is no news.

A cause is the code of the card's reason. Reasons that turn into each other are one cause
(``FAMILIES``), and each index's option chain is one of its own. A reason with nothing missing is no
cause (``NO_CAUSE``): no trade or no bid in the market yet, or the alert's own rule, such as a volume
spike's warming up. Time counts only inside the alert's session with the feed up: a pause of the feed has
messages of its own (words.pause_started).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import NamedTuple

from sudarshan.alerts.market import chain, conditions, figures, ownyear, volume
from sudarshan.alerts.market.kinds import MODULES, position

#: Not judged for this long, in the session: told. Judged again for this long: told.
TELL_MS, BACK_MS = 5 * 60_000, 60_000
#: The most one step counts: the clock job steps every second.
MOST_PASSED_MS = 5_000
#: The feed has sent nothing at all for the instrument; an alert on a bid or an ask that is not there.
NO_PRICES, NO_QUOTE = "no_prices", "no_quote"

NO_CAUSE = frozenset({
    NO_QUOTE, conditions.WAITING_OPEN, conditions.WAITING_VWAP, conditions.UNREACHABLE,
    figures.OI_UNREACHABLE, volume.WARMING, volume.WARMING_LATE, volume.SHORT_HISTORY,
})  # fmt: skip
#: The option chain's reasons that are the index's own; the others hold up every chain alike.
_OF_AN_INDEX = frozenset({chain.UNREAD, chain.FIRST, chain.LATE, chain.EMPTY, chain.NO_INDEX})
FAMILIES: Mapping[str, str] = {
    **dict.fromkeys((position.UNREAD, position.FAILED), "books"),
    **dict.fromkeys((position.DOUBT, position.BEHIND, position.UNCLEAR, position.MISSING), "held"),
    **dict.fromkeys((position.ORDERS_DOWN, position.ORDERS_OFF), "orders"),
    # the earlier candles, all read from OpenAlgo's history
    **{module.UNREAD: "history" for name, module in MODULES.items()
       if name != position.NAME and name not in chain.KINDS},
    volume.WAITING_AVERAGE: "history",
    # an index's own IV: its year is the screener's record's; what is one index's own is below
    **dict.fromkeys(ownyear.OF_THE_RECORD, "record"),
}  # fmt: skip


def cause_of(symbol: str, code: str) -> str | None:
    """The cause a card's reason counts under; None for a reason with nothing missing."""
    if code in NO_CAUSE:
        return None
    if code in ownyear.OF_AN_INDEX:
        return f"iv {symbol}"
    return f"chain {symbol}" if code in _OF_AN_INDEX else FAMILIES.get(code, code)


class News(NamedTuple):
    """One message to send, or, with no alerts, a cause that is over with nobody left to tell of."""

    cause: str
    #: Judged again; False: not judged.
    again: bool
    alerts: tuple[int, ...] = ()
    #: Since when they were not judged (the first of them), and since when they are again.
    since: int = 0
    back: int = 0


class _Run(NamedTuple):
    cause: str
    since: int
    spent: int


class Unjudged:
    def __init__(self) -> None:
        #: Cause -> the session it was last told in; and the alerts whose second message is still owed,
        #: with since when each was not judged. market.db keeps both across a restart.
        self.days: dict[str, int] = {}
        self.owed: dict[str, dict[int, int]] = {}
        self._runs: dict[int, _Run] = {}
        #: Alert -> since when it is judged without a break.
        self._judged: dict[int, int] = {}
        self._today = self._at = 0

    def step(
        self, now: int, today: int, found: Mapping[int, str | None], active: Collection[int]
    ) -> list[News]:
        """``found``: each alert whose session is open -> the cause that holds it up, or None while it
        is judged. ``active``: every Active alert, of a closed session too."""
        passed, self._at = min(max(0, now - self._at), MOST_PASSED_MS), now
        if today != self._today:
            self._today = today
            self._runs.clear()
            self._judged.clear()
        for gone in self._runs.keys() - set(active):
            del self._runs[gone]
        for alert_id, cause in found.items():
            if cause is None:
                self._runs.pop(alert_id, None)
                self._judged.setdefault(alert_id, now)
                continue
            self._judged.pop(alert_id, None)
            run = self._runs.get(alert_id)
            if run is not None and run.cause != cause and alert_id in self.owed.get(run.cause, ()):
                run = None  # what he was told of is over: this one has five minutes of its own
            since, spent = (now, 0) if run is None else (run.since, run.spent + passed)
            self._runs[alert_id] = _Run(cause, since, spent)
        return self._over(now, active) + self._lasting(found)

    def _over(self, now: int, active: Collection[int]) -> list[News]:
        news = []
        for cause, named in list(self.owed.items()):
            left = {alert_id: since for alert_id, since in named.items() if alert_id in active}
            backs = [self._judged.get(alert_id, now) for alert_id in left]
            if any(now - back < BACK_MS for back in backs):
                self.owed[cause] = left
                continue
            del self.owed[cause]
            news.append(News(cause, True, tuple(left), min(left.values()), max(backs))
                        if left else News(cause, True))  # fmt: skip
        return news

    def _lasting(self, found: Mapping[int, str | None]) -> list[News]:
        news, held_up = [], {}
        for alert_id, run in self._runs.items():
            if alert_id in found:
                held_up.setdefault(run.cause, {})[alert_id] = run
        for cause, runs in held_up.items():
            if self.days.get(cause) == self._today or max(r.spent for r in runs.values()) < TELL_MS:
                continue
            for other, named in list(self.owed.items()):  # told of now under this cause instead
                if other != cause and named.keys() & runs.keys():
                    self.owed[other] = {i: s for i, s in named.items() if i not in runs}
            self.days[cause] = self._today
            self.owed[cause] = {alert_id: run.since for alert_id, run in runs.items()}
            news.append(News(cause, False, tuple(runs), min(r.since for r in runs.values())))
        return news
