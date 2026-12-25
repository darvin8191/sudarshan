"""Splits and bonuses, so that a price alert set before one stops itself (M10.2).

After a 1:2 split a share that closed at ₹2,900 opens near ₹1,450: a level set before it is another
price's, and "crosses below 2,800" would fire on nothing. So an Active or Paused price alert on an
NSE or BSE share, last set before the ex-date, is stopped on the morning of that date with the
reason on its card and one line on Telegram a share: "RELIANCE was split 1:2 on 5 Jan; this alert was
set before it." The owner gives it a new level, or restarts it to keep this one.

* **One source, and no call outside this server.** The portfolio reads Upstox's corporate actions
  each night for the shares the owner holds, has traded, keeps in a tab or on a watchlist
  (``portfolio/corpactions.py``). This service asks the portfolio on 127.0.0.1:5583
  (``portfolio/ops/split_ops.py``), sealed under a purpose of its own (PORTFOLIO_ALERTS_API_INFO,
  principal ``sudarshan-alerts``), after looking up who listens there, as list alerts' reads are.
* **Once a day.** At start, then each day from 08:05, when the nightly read and its catch-up are over;
  every 10 minutes while it cannot be had. The answer reaches a month ahead, so a morning the
  portfolio does not answer still knows that day's ex-date.
* **Not known changes nothing here.** A share the portfolio does not read, a portfolio that is
  switched off, or without SUDARSHAN_PORTFOLIO_INSIGHTS: no alert is touched in the morning.
* **What the feed itself shows is the second check** (``adjusted``, asked by book.py at the first
  trade of a session): when today's previous close is more than 9% from the last price the alert saw
  near the end of the session before, the exchange has adjusted it, as it does for a split or a bonus.
  The alert stops before it is judged, and its words give both figures, since this check cannot know
  what happened.
* **The other kinds look after themselves**: a % move counts from the exchange's adjusted close, a day
  high from today's trades, and an indicator or the previous day's high is not judged on a day its
  history does not match. A future's or an option's own contract is adjusted by the exchange and is
  not handled here.

All but ``SplitsLink``, which holds the last answer in memory, is pure.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any, NamedTuple

import httpx
from cryptography.fernet import Fernet

from sudarshan.alerts import loopback
from sudarshan.alerts.market.grain import rupees
from sudarshan.alerts.market.sessions import AUCTION_SEGMENTS, day_key, key_day
from sudarshan.alerts.market.spec import Alert
from sudarshan.alerts.market.wording import number
from sudarshan.autologin.handoff import seal
from sudarshan.autologin.schedule import IST

log = logging.getLogger("sudarshan.alerts.market")

#: engine.Reason's code for this stop; its ``at`` is then a ``Stopped``.
CODE = "split"
#: The same for a previous close the exchange has adjusted; its ``at`` is then (the last price seen,
#: today's previous close), in paise.
ADJUSTED = "adjusted"
#: Past this many percent apart the two are not one price: the smallest usual bonus, 1:10, moves it
#: by 10%.
APART = 9
#: The last price counts when it was seen this close to the end of its session: the close is that
#: half hour's average, or the closing auction's price.
NEAR_END_MS = 30 * 60_000
SPLIT, BONUS = "split", "bonus"
OP, PRINCIPAL = "splits", "sudarshan-alerts"
TIMEOUT_S, CONNECT_S = 5.0, 1.0
#: The day's read is due from 08:05 IST; one that failed is tried again 10 minutes later.
READ_AT_MIN = 8 * 60 + 5
RETRY_MS = 10 * 60_000


class Split(NamedTuple):
    """One split or bonus: its ex-date (YYYYMMDD) and its ratio as Upstox writes it, if it did."""

    day: int
    kind: str
    ratio: str | None


class Stopped(NamedTuple):
    """What the words of a stopped alert say: the share's name and its split."""

    name: str
    split: Split


#: ISIN -> its splits and bonuses, the earliest ex-date first.
Splits = Mapping[str, tuple[Split, ...]]


class Unread(RuntimeError):
    """The portfolio could not be asked, or its answer could not be read; ``quiet`` when it is only
    switched off."""

    def __init__(self, why: str, quiet: bool = False):
        super().__init__(why)
        self.quiet = quiet


def parse(data: Any) -> dict[str, tuple[Split, ...]]:
    """The portfolio's answer; an event that cannot be read is left out."""
    events = data.get("events") if isinstance(data, Mapping) else None
    if not isinstance(events, list):
        raise Unread("its answer could not be read")
    found: dict[str, set[Split]] = {}
    for event in events:
        if not isinstance(event, Mapping):
            continue
        isin, day, kind, ratio = (event.get(k) for k in ("isin", "ex_day", "kind", "ratio"))
        if not isinstance(isin, str) or kind not in (SPLIT, BONUS) or not _is_day(day):
            continue
        found.setdefault(isin, set()).add(Split(day, kind, ratio if isinstance(ratio, str) else None))
    return {isin: tuple(sorted(splits, key=lambda s: s[:2])) for isin, splits in found.items()}


def _is_day(day: Any) -> bool:
    if type(day) is not int:
        return False
    try:
        key_day(day)
    except ValueError:
        return False
    return True


def since(alert: Alert, splits: Splits, today: int) -> Split | None:
    """The last split or bonus that has taken effect by ``today`` (YYYYMMDD) since a price alert on a
    share was last set, changed or resumed; None when there is none, or it is another kind of alert."""
    if alert.kind != "price" or alert.segment not in AUCTION_SEGMENTS:
        return None
    if alert.status not in ("active", "paused") or alert.since is None:
        return None
    was = day_key(datetime.fromtimestamp(alert.since / 1000, IST).date())
    found = [s for s in splits.get(alert.key.partition("|")[2], ()) if was < s.day <= today]
    return found[-1] if found else None


def adjusted(ref: int | None, seen_at: int | None, end: int | None, close: int | None) -> bool:
    """Whether today's previous close (paise) is another price's than ``ref``, the last one an alert
    saw, at ``seen_at``, in the session before, which ended at ``end``."""
    if not ref or not close or seen_at is None or end is None or seen_at < end - NEAR_END_MS:
        return False
    return abs(ref - close) * 100 > close * APART


def _happened(split: Split) -> str:
    """'split 1:2 on 5 Jan', or 'given a bonus of 1:1 on 5 Jan', after "was"."""
    day = key_day(split.day)
    ratio = f" {split.ratio}" if split.ratio else ""
    what = f"split{ratio}" if split.kind == SPLIT else f"given a bonus{ratio and ' of' + ratio}"
    return f"{what} on {day.day} {day:%b}"


def reason(stopped: Stopped) -> str:
    """The stopped alert's own words, for its card."""
    return (f"{stopped.name} was {_happened(stopped.split)}; this alert was set before it. Set its "
            "level again, or restart it to keep this one")  # fmt: skip


def adjusted_reason(ref: int, close: int) -> str:
    """The card's words when only the prices tell."""
    return (f"It last saw {_rupees(ref)} and today's previous close is {_rupees(close)}, as after a "
            "split or a bonus. Set its level again, or restart it to keep this one")  # fmt: skip


def adjusted_line(name: str, condition: str, ref: int, close: int) -> str:
    return (f"Alert stopped: {name}, {condition}. It last saw {_rupees(ref)} and today's previous "
            f"close is {_rupees(close)}, as after a split or a bonus. Set its level again on the "
            "Alerts page.")  # fmt: skip


def _rupees(paise: int) -> str:
    return number(rupees(paise), "₹")


def line(stopped: Stopped, conditions: list[str]) -> str:
    """The line on Telegram, one a share: which alerts stopped, and what to do."""
    name, happened = stopped.name, _happened(stopped.split)
    if len(conditions) == 1:
        lead, was, level = f"Alert stopped: {name}, {conditions[0]}", "it was set", "its level"
    else:
        lead, was, level = (
            f"{len(conditions)} alerts on {name} stopped", "they were set", "their levels")  # fmt: skip
    return f"{lead}. The share was {happened}, after {was}. Set {level} again on the Alerts page."


class SplitsLink:
    """The splits and bonuses the portfolio keeps, read when due and held in memory."""

    def __init__(self, url: str, client: httpx.AsyncClient, fernet: Fernet, *,
                 refusal: Callable[[str], str | None] = loopback.refusal):  # fmt: skip
        self.url, self.client, self.fernet = url.rstrip("/"), client, fernet
        self._refusal = refusal
        self.splits: Splits = {}
        self.state = "never"
        self._day: date | None = None
        self._retry_at = 0
        self._begun = False

    async def refresh(self, now: int) -> None:
        """Read when due (see the module's words); a read that fails keeps what is held."""
        moment = datetime.fromtimestamp(now / 1000, IST)
        after = moment.hour * 60 + moment.minute >= READ_AT_MIN
        if (self._begun and not (after and self._day != moment.date())) or now < self._retry_at:
            return
        try:
            self.splits = await self.read()
        except Unread as exc:
            self._retry_at = now + RETRY_MS
            self._say(str(exc), exc.quiet)
            return
        self._begun, self._retry_at = True, 0
        self._day = moment.date() if after else None
        self._say("ok")

    async def read(self) -> dict[str, tuple[Split, ...]]:
        refused = self._refusal(self.url)  # the sealed request goes only to our own user's port
        if refused:
            raise Unread(refused)
        try:
            answer = await self.client.post(
                f"{self.url}/v1/{OP}", content=seal(self.fernet, OP, principal=PRINCIPAL, args={}),
                headers={"Content-Type": "application/octet-stream", "Accept": "application/json"},
                timeout=httpx.Timeout(TIMEOUT_S, connect=CONNECT_S),
            )  # fmt: skip
            envelope = answer.json()
        except httpx.HTTPError:
            raise Unread("the portfolio service is not answering") from None
        except ValueError:
            raise Unread("its answer could not be read") from None
        if not isinstance(envelope, dict):
            raise Unread("its answer could not be read")
        if envelope.get("status") != "success":
            if envelope.get("code") == "not_ready":
                raise Unread("SUDARSHAN_PORTFOLIO_INSIGHTS is off", quiet=True)
            raise Unread("it refused the read; restart both services")
        data = envelope.get("data")
        if isinstance(data, dict) and data.get("enabled") is False:
            raise Unread("the portfolio is switched off", quiet=True)
        return parse(data)

    def _say(self, state: str, quiet: bool = False) -> None:
        """A change of state, once."""
        if state == self.state:
            return
        self.state = state
        if state == "ok":
            log.info("splits and bonuses read from the portfolio: %d shares", len(self.splits))
        elif quiet:
            log.info("no splits or bonuses from the portfolio: %s; a price alert stops at one "
                     "only when the previous close shows it", state)  # fmt: skip
        else:
            log.warning("splits and bonuses could not be read from the portfolio: %s", state)
