"""A made-up feed that also gives the options of two indices, live and expired, priced at an IV of the
test's own (M9.25, D9): what the job works out from their closes can be held against it."""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import parse_qs, unquote

from opengreeks import black76
from past_fakes import BANKNIFTY, NIFTY, FakeFeed, FakeMaster, Reply, governor_says, upstox_says

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.screener.universe import Listing

NAMES = {NIFTY: "NIFTY", BANKNIFTY: "BANKNIFTY"}
#: Strikes every 10 points over all the made-up index ever trades at (1,000 to 1,100).
STRIKES = tuple(range(900, 1210, 10))
CARRY = 0.06


def tuesdays(first: date, last: date) -> list[date]:
    day, out = first, []
    while day <= last:
        if day.weekday() == 1:
            out.append(day)
        day += timedelta(days=1)
    return out


def month_lasts(days) -> list[date]:
    found = {(day.year, day.month): day for day in sorted(days)}
    return sorted(found.values())


def iv_of(name: str, session: int) -> float:
    """The IV the made-up options of a day are priced at: 10% to 25%."""
    return 0.10 + (key_day(session).toordinal() * 37 + len(name)) % 151 / 1000


class OptionFeed(FakeFeed):
    """``today``: which expiries are over. NIFTY's are weekly, BANKNIFTY's monthly."""

    def __init__(self, calendar, *, today: date, since: date = date(2025, 10, 1), **kw):
        super().__init__(calendar, **kw)
        weekly = tuesdays(since, today + timedelta(days=70))
        self.today = today
        self.expiries = {NIFTY: weekly, BANKNIFTY: month_lasts(weekly)}
        #: What Upstox's list of expired expiries does not give (yet), and strikes nobody traded in.
        self.unlisted: set[date] = set()
        self.quiet: set[tuple[str, int, int]] = set()  # (underlying, strike, session)
        #: The pages of the expired contracts asked for, in order; replies for the next of them.
        self.expired_asked: list[tuple] = []
        self.expired_replies: list[Reply | None] = []
        #: (kind of page, key) -> a refusal that stays.
        self.refuses: dict[str, Reply] = {}
        #: Live options' candles come by the ordinary route; asked for them, in order.
        self.live_asked: list[str] = []
        #: Every request as it came: (path below /upstox, query).
        self.targets: list[tuple[str, str]] = []
        self._keys_of: date | None = None
        self._legs: dict[str, tuple] = {}

    # ---- what the options of a day closed at --------------------------------------------------------
    def key(self, name: str, expiry: date, strike: int, kind: str) -> str:
        number = 10_000_000 + expiry.toordinal() % 1000 * 1000 + strike * 2 + (kind == "PE")
        number += 5_000_000 * (name == "BANKNIFTY")
        return f"NSE_FO|{number}"

    def expired_key(self, name: str, expiry: date, strike: int, kind: str) -> str:
        return f"{self.key(name, expiry, strike, kind)}|{expiry:%d-%m-%Y}"

    def option_days(self, name, expiry, strike, kind, first, last) -> list[list]:
        index = next(key for key, called in NAMES.items() if called == name)
        out = []
        for row in super().candles(index, first, min(last, expiry)):
            day = date.fromisoformat(row[0][:10])
            years = (expiry - day).days / 365
            if years <= 0 or (name, strike, day_key(day)) in self.quiet:
                continue
            ahead = row[4] * (1 + CARRY * years)
            worth = black76.black(
                kind[0].lower(), ahead, float(strike), years, 0.0, iv_of(name, day_key(day))
            )
            close = max(round(worth, 2), 0.05)
            out.append([row[0], close, close, close, close, 1200, 7500])
        return out

    def leg_of(self, key: str, over: bool):
        """(underlying, expiry, strike, kind) of a key, expired or live; None for one nobody listed."""
        if self._keys_of != self.today:
            self._keys_of, self._legs = self.today, {}
            for leg in self.legs():
                gone = leg[1] < self.today
                self._legs[self.expired_key(*leg) if gone else self.key(*leg)] = leg
        leg = self._legs.get(key)
        return leg if leg is not None and (leg[1] < self.today) is over else None

    def legs(self):
        for index, name in NAMES.items():
            for expiry in self.expiries[index]:
                for strike in STRIKES:
                    for kind in ("CE", "PE"):
                        yield name, expiry, strike, kind

    # ---- the pages ------------------------------------------------------------------------------------
    def _reply(self, target, headers):
        path = target.path.removeprefix("/upstox")
        parts = path.split("/")
        if path != "/health":
            self.targets.append((path, target.query))
        if path.startswith("/v3/historical-candle/NSE_FO"):
            self.headers.append(headers)
            key, last, first = unquote(parts[3]), parts[6], parts[7]
            self.live_asked.append(key)
            if not self.on:
                return governor_says("off")
            leg = self.leg_of(key, over=False)
            return upstox_says(400) if leg is None else self._candles(*leg, first, last)
        if not path.startswith("/v2/expired-instruments/"):
            return super()._reply(target, headers)
        self.headers.append(headers)
        page, query = parts[3], parse_qs(target.query)
        asked = (page, *(query[k][0] for k in ("instrument_key", "expiry_date") if k in query))
        if page == "historical-candle":
            asked = (page, unquote(parts[4]), parts[7], parts[6])
        self.expired_asked.append(asked)
        if not self.on:
            return governor_says("off")
        if self.expired_replies and (reply := self.expired_replies.pop(0)) is not None:
            return reply
        if page in self.refuses:
            return self.refuses[page]
        if page == "expiries":
            over = [d for d in self.expiries[asked[1]] if d < self.today and d not in self.unlisted]
            return upstox_says(200, {"status": "success", "data": [d.isoformat() for d in over]})
        if page == "option":
            name, expiry = NAMES[asked[1]], date.fromisoformat(asked[2])
            last = expiry in month_lasts(self.expiries[NIFTY])
            rows = [
                {"name": name, "expiry": asked[2], "weekly": not last, "instrument_type": kind,
                 "instrument_key": self.expired_key(name, expiry, strike, kind), "lot_size": 75,
                 "strike_price": float(strike)}
                for strike in STRIKES for kind in ("CE", "PE")
            ]  # fmt: skip
            return upstox_says(200, {"status": "success", "data": rows})
        leg = self.leg_of(asked[1], over=True)
        return upstox_says(400) if leg is None else self._candles(*leg, asked[2], asked[3])

    def _candles(self, name, expiry, strike, kind, first, last) -> Reply:
        rows = self.option_days(
            name, expiry, strike, kind, date.fromisoformat(first), date.fromisoformat(last)
        )
        return upstox_says(200, {"status": "success", "data": {"candles": rows}})

    def candle_keys(self) -> list[str]:
        """The expired contracts whose days were asked for, in order."""
        return [asked[1] for asked in self.expired_asked if asked[0] == "historical-candle"]


class OptionMaster(FakeMaster):
    """The master contract with the options still listed."""

    def __init__(self, feed: OptionFeed):
        super().__init__(stocks=0)
        self.feed, self.reads = feed, 0

    def rows(self, exchange, kinds=None):
        if kinds != ["CE", "PE"]:
            return super().rows(exchange, kinds)
        self.reads += 1
        return [
            Listing(f"{name}{expiry:%d%b%y}{strike}{kind}".upper(), "NFO",
                    self.feed.key(name, expiry, strike, kind), kind, expiry=expiry, strike=strike * 100)
            for name, expiry, strike, kind in self.feed.legs() if expiry >= self.feed.today
        ]  # fmt: skip


__all__ = ["NAMES", "OptionFeed", "OptionMaster", "iv_of", "month_lasts", "tuesdays"]
