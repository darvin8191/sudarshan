"""NIFTY's and BANKNIFTY's own IV in its last year, for the IV rank alert (M10.2, D9, kinds/iv_rank.py).

    the screener's closing record -> the year's days, once a day (IvYears, sealed, on this server)
    OpenAlgo's master contract    -> the month-end the record ranks on -> the five strikes nearest the
                                     money (ivstrikes.py) -> their keys, claimed with the alerts' own
    once a second                 -> today's IV against the year (IvWatch.table = Market.ivs)

**Like with like.** The record's figure of a day is the mean of the ATM call's and put's IV, of the
nearest month-end at least two sessions away (screener/record.py). Today's is the same figure of the same
expiry from the feed's frames, by the screener's own functions.

What a reading and a year are, and the words, are ownyear.py's.

**When it is judged**, as the put-call ratio is: once a second inside the index's session, on both options'
latest frames. An option counts once it has sent a frame since it is followed and since the price feed
last paused, and for 2 minutes after its last one: at the money of the month-end one is silent for
seconds, not minutes, and an older IV is another moment's.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime

import httpx
from cryptography.fernet import Fernet

from sudarshan.alerts import loopback
from sudarshan.alerts.market.chains import ChainWatch
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.ownyear import (
    FAILED,
    MIN_SESSIONS,
    NO_INDEX,
    NO_LIST,
    REFUSED,
    UNREAD,
    WORDS,
    YEAR_OFF,
    YEAR_UNREAD,
    Own,
    Reading,
    Unread,
    parse,
    set_from,
    too_few,
)
from sudarshan.autologin.handoff import seal
from sudarshan.autologin.schedule import IST

log = logging.getLogger("sudarshan.alerts.market")

OP, PRINCIPAL = "iv_year", "sudarshan-alerts"
TIMEOUT_S, CONNECT_S = 5.0, 1.0
#: The year is read again each day from 08:35, when the screener's morning reads are over; one that
#: failed 10 minutes later; and by an owner's change when the last read is this old.
READ_AT_MIN = 8 * 60 + 35
RETRY_MS = 10 * 60_000
OLD_MS = 5 * 60_000
#: The last read is used for three days at most: a year that lacks the last session or two is still one.
KEEP_MS = 3 * 24 * 3_600_000


class IvYears:
    """The two years, read when due and held in memory."""

    def __init__(self, url: str, client: httpx.AsyncClient, fernet: Fernet, *,
                 refusal: Callable[[str], str | None] = loopback.refusal):  # fmt: skip
        self.url, self.client, self.fernet = url.rstrip("/"), client, fernet
        self._refusal = refusal
        self.years: dict[str, Own | Waiting] = {}
        #: Whether the screener still reads days before the record.
        self.filling = False
        self.state = "never"
        self._off = False
        self._day: date | None = None
        self._begun = False
        self._read_at = self._retry_at = 0

    def of(self, symbol: str) -> Own | Waiting | str:
        """An index's year, or the code of why there is none."""
        found = self.years.get(symbol)
        return found if found is not None else YEAR_OFF if self._off else YEAR_UNREAD

    async def refresh(self, now: int, *, newer: bool = False) -> None:
        """Read when due (see above), or, with ``newer``, when the last read is OLD_MS old. A read that
        fails keeps what is held, for KEEP_MS."""
        moment = datetime.fromtimestamp(now / 1000, IST)
        after = moment.hour * 60 + moment.minute >= READ_AT_MIN
        due = not self._begun or (after and self._day != moment.date())
        if newer:
            due = due or now - self._read_at >= OLD_MS
        elif now < self._retry_at:
            return
        if not due:
            return
        try:
            self.years, self.filling = await self.read(now)
        except Unread as exc:
            self._retry_at, self._off = now + RETRY_MS, exc.off
            if exc.off or self._read_at < now - KEEP_MS:
                self.years = {}
            self._say(str(exc), exc.off)
            return
        self._begun, self._retry_at, self._read_at, self._off = True, 0, now, False
        self._day = moment.date() if after else None
        self._say("ok")

    async def read(self, now: int) -> tuple[dict[str, Own | Waiting], bool]:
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
            raise Unread("the screener service is not answering") from None
        except ValueError:
            raise Unread("its answer could not be read") from None
        if not isinstance(envelope, dict) or envelope.get("status") != "success":
            raise Unread("it refused the read; restart both services")
        data = envelope.get("data")
        if isinstance(data, dict) and data.get("enabled") is False:
            raise Unread("the screener and its daily record are switched off", off=True)
        return parse(data, now), isinstance(data, dict) and data.get("filling") is True

    async def refusal(self, symbol: str, now: int, is_trading_day) -> str | None:
        """Why an alert on ``symbol``'s own IV cannot be set now, for the owner; None when it can."""
        name = symbol.strip().upper()
        await self.refresh(now, newer=True)
        found = self.of(name)
        if found.__class__ is Own:
            return None
        if found.__class__ is Waiting:
            today = datetime.fromtimestamp(now / 1000, IST).date()
            return too_few(
                name, found.detail, set_from(today, found.detail, is_trading_day), self.filling
            )
        return WORDS["off" if found == YEAR_OFF else "unread"].format(name=name)

    def _say(self, state: str, quiet: bool = False) -> None:
        """A change of state, once."""
        if state == self.state:
            return
        self.state = state
        if state == "ok":
            held = ", ".join(f"{name} {len(year.closes)} sessions" if year.__class__ is Own
                             else f"{name} {year.detail} of {MIN_SESSIONS}"
                             for name, year in self.years.items())  # fmt: skip
            log.info("the IV of the last year read from the screener: %s", held)
        else:
            log.log(logging.INFO if quiet else logging.WARNING,
                    "the IV of the last year could not be read from the screener: %s", state)  # fmt: skip


class IvWatch(ChainWatch):
    """Today's IV of the indices with an IV rank alert, as ChainWatch follows a put-call ratio's options:
    the month-end's strikes nearest the money, placed again when the money reaches their outermost."""

    READING, UNREAD, FAILED = Reading, UNREAD, FAILED

    def __init__(self, read_rows, spawn, years: Callable[[str], Own | Waiting | str], sessions_to):
        super().__init__(read_rows, spawn)
        #: ``years(symbol)``: IvYears.of; ``sessions_to(day, expiry)``: trading days after the one up to
        #: the other.
        self._years, self._sessions_to = years, sessions_to

    def _listed(self, symbol: str, today: date) -> tuple:
        from sudarshan.alerts.market import ivstrikes  # the screener's modules, off the loop

        rows = self._read_rows(symbol)
        return ivstrikes.month_end(rows, symbol, today, lambda day: self._sessions_to(today, day))

    def _one(self, symbol: str, frames, now: int, since: int, opens: int):
        year = self._years(symbol)
        if year.__class__ is not Own:  # nothing to place it in: its options are not followed
            self._windows.pop(symbol, None)
            return year
        rows = self._rows.get(symbol)
        if rows is None:
            return NO_LIST if symbol in self._retry else UNREAD
        from sudarshan.alerts.market import ivstrikes  # loaded with the rows, off the loop

        spot = self._spot(symbol, frames, now, opens)
        if spot is None:
            return NO_INDEX
        window = self._windows.get(symbol)
        if window is None or ivstrikes.outgrown(window, spot):
            window = self._windows[symbol] = ivstrikes.place(rows[1], symbol, spot)
        if self.refused:
            return REFUSED
        for leg in window.legs:
            self._followed.setdefault(leg.key, now)
        return ivstrikes.read(window, frames, spot, now, since, year)
