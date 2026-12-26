"""A made-up price feed for the past days' tests: its /health and its request governor, giving
daily and 15-minute candles of invented shares, and doing what a real one does on a bad day: slow,
refusing, answering half, cutting the connection, dying. It listens on 127.0.0.1 only."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.autologin.schedule import IST, TradingCalendar
from sudarshan.screener.universe import Listing

NIFTY = "NSE_INDEX|Nifty 50"
BANKNIFTY = "NSE_INDEX|Nifty Bank"
VIX = "NSE_INDEX|India VIX"
#: Invented holidays beside the weekends: Friday 25 December and a Monday long before.
HOLIDAYS = ("2026-12-25", "2026-03-02", "2025-12-25")


def ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=IST).timestamp()) * 1000


def calendar_at(folder: Path, holidays=HOLIDAYS, extra: str = "") -> TradingCalendar:
    closed, opened = folder / "holidays.txt", folder / "extra.txt"
    closed.write_text("\n".join(holidays) + "\n", encoding="utf-8")
    opened.write_text(extra, encoding="utf-8")
    return TradingCalendar(closed, opened)


class FakeMaster:
    """OpenAlgo's master contract, as much of it as the universes read."""

    def __init__(self, stocks: int = 3, indices=(NIFTY, BANKNIFTY, VIX), expiries=None):
        #: Option expiries by underlying (none: no chain is asked for).
        self.expiries: dict[str, tuple[date, ...]] = expiries or {}
        names = {NIFTY: "NIFTY", BANKNIFTY: "BANKNIFTY", VIX: "INDIAVIX"}
        self.status: tuple[str, str | None] | None = ("success", "1")
        self.index_rows = [Listing(names[key], "NSE_INDEX", key, "INDEX") for key in indices]
        self.stocks = {f"SHARE{n:03d}": f"NSE_EQ|INE{n:03d}A01010" for n in range(stocks)}

    def ready(self) -> bool:
        return True

    def download(self):
        return self.status

    def rows(self, exchange: str, kinds=None):
        if exchange == "NSE_INDEX":
            return self.index_rows
        assert exchange == "NFO"
        if kinds == ["CE", "PE"]:
            return [
                Listing(f"{name}{day:%d%b%y}".upper() + f"{strike}{kind}", "NFO",
                        f"NSE_FO|{name}{day}{strike}{kind}", kind, expiry=day, strike=strike * 100)
                for name, days in self.expiries.items() for day in days
                for strike in (25_900, 26_000) for kind in kinds
            ]  # fmt: skip
        assert kinds == ["FUT"]
        return [
            Listing(f"{name}29DEC26FUT", "NFO", f"NSE_FO|{n}", "FUT", expiry=date(2026, 12, 29))
            for n, name in enumerate(self.stocks)
        ]

    def cash(self, exchange: str = "NSE"):
        return {name: Listing(name, "NSE", key, "EQ") for name, key in self.stocks.items()}


@dataclass
class Split:
    """``old`` shares became ``new`` on ``ex``; what Upstox's history makes of it."""

    ex: int
    new: int
    old: int
    prices: bool = True
    volumes: bool = True
    #: Whether its 15-minute candles were adjusted too, prices and volumes.
    prices_15: bool = True
    volumes_15: bool = True


@dataclass
class Reply:
    status: int = 200
    body: bytes = b"{}"
    headers: dict[str, str] = field(default_factory=dict)
    delay_s: float = 0.0
    #: Send this many bytes of the body and cut the connection.
    cut_at: int | None = None


def governor_says(reason: str, status: int = 503, retry: int | None = 60) -> Reply:
    headers = {"X-Sudarshan-Reason": reason, "X-Sudarshan-Waited-Ms": "0"}
    if retry is not None:
        headers["Retry-After"] = str(retry)
    return Reply(status, json.dumps({"error": "in words"}).encode(), headers)


def upstox_says(status: int, payload=None, **kw) -> Reply:
    body = json.dumps(payload if payload is not None else {"status": "error"}).encode()
    return Reply(status, body, {"X-Sudarshan-Waited-Ms": "3"}, **kw)


class FakeFeed:
    """``replies`` answer the next requests in turn; then ``answer`` does (the whole history)."""

    def __init__(self, calendar: TradingCalendar, *, on: bool = True, published: int = 20261222):
        self.calendar, self.on = calendar, on
        #: The last session Upstox has published.
        self.published = published
        self.listed_from: dict[str, int] = {}
        self.splits: dict[str, Split] = {}
        self.replies: deque[Reply] = deque()
        self.answer: Callable[[str, date, date], Reply] = self.whole
        self.asked: list[tuple[str, str, str]] = []
        #: The same for the 15-minute candles, asked for beside the daily ones.
        self.replies_15: deque[Reply] = deque()
        self.answer_15: Callable[[str, date, date], Reply] = self.whole_15
        self.asked_15: list[tuple[str, str, str]] = []
        #: Sessions Upstox has no 15-minute candle of, for anybody.
        self.without_15: set[int] = set()
        self.headers: list[dict[str, str]] = []
        self.polls = 0
        self._server: asyncio.Server | None = None
        self.port = 0

    async def __aenter__(self) -> FakeFeed:
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Dead: nothing listens on the port any more (``start`` brings it back on the same)."""
        server, self._server = self._server, None
        if server is not None:
            server.close()
            await server.wait_closed()

    @property
    def listens(self) -> bool:
        return self._server is not None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    # ---- the history it knows ------------------------------------------------------------------
    def candles(self, key: str, first: date, last: date) -> list[list]:
        """Upstox's rows, newest first: prices that wander a little, made from the key alone."""
        seed, out, day = sum(key.encode()) * 7919, [], last
        split = self.splits.get(key)
        while day >= first:
            session = day_key(day)
            if session < self.listed_from.get(key, 0):
                break
            if session <= self.published and self.calendar.is_trading_day(day):
                step = (seed + day.toordinal() * 48271) % 2003
                close = 100_000 + step * 5  # 1,000.00 to 1,100.15: never a jump
                volume = 0 if key.startswith("NSE_INDEX") else 10_000 + step
                if split is not None:
                    if session < split.ex and split.prices:
                        close = close * split.old // split.new
                    elif session >= split.ex:
                        close = close * split.old // split.new
                    if session >= split.ex or split.volumes:
                        volume = volume * split.new // split.old
                out.append([
                    f"{day}T00:00:00+05:30", close / 100, (close + 500) / 100,
                    (close - 500) / 100, close / 100, volume, 0,
                ])  # fmt: skip
            day -= timedelta(days=1)
        return out

    def whole(self, key: str, first: date, last: date) -> Reply:
        rows = self.candles(key, first, last)
        return upstox_says(200, {"status": "success", "data": {"candles": rows}})

    def candles_15(self, key: str, first: date, last: date) -> list[list]:
        """The same days in quarter hours, newest first: up from the day's low in the first one to
        its high in the second, then to the day's close, the volume in 25 parts."""
        split, out = self.splits.get(key), []
        for stamp, _o, high, low, close, volume, _oi in self.candles(key, first, last):
            day, session = stamp[:10], day_key(date.fromisoformat(stamp[:10]))
            if session in self.without_15:
                continue
            up = vol = 1.0
            if split is not None and session < split.ex:
                factor = split.new / split.old
                up = (factor if split.prices else 1.0) / (factor if split.prices_15 else 1.0)
                vol = (factor if split.volumes_15 else 1.0) / (factor if split.volumes else 1.0)
            low, high, close = (round(p * up, 2) for p in (low, high, close))
            each = int(volume * vol) // 25
            for k in reversed(range(25)):
                at = 9 * 60 + 15 + 15 * k
                path = [low, low, low, low] if k == 0 else [close, close, close, close]
                if k == 1:
                    path = [low, high, low, close]
                out.append([f"{day}T{at // 60:02d}:{at % 60:02d}:00+05:30", *path, each, 0])
        return out

    def whole_15(self, key: str, first: date, last: date) -> Reply:
        rows = self.candles_15(key, first, last)
        return upstox_says(200, {"status": "success", "data": {"candles": rows}})

    def half(self, key: str, first: date, last: date, newer: bool = True) -> Reply:
        """Whole JSON, half the days: the newer half, or the older one."""
        rows = self.candles(key, first, last)
        middle = len(rows) // 2
        kept = rows[:middle] if newer else rows[middle:]
        return upstox_says(200, {"status": "success", "data": {"candles": kept}})

    # ---- the server ----------------------------------------------------------------------------
    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
            target = urlsplit(head[0].split(" ")[1])
            headers = {
                name.lower(): value.strip()
                for name, _, value in (line.partition(":") for line in head[1:] if line)
            }
            reply = self._reply(target, headers)
            if reply.delay_s:
                await asyncio.sleep(reply.delay_s)
            fields = {"Content-Length": str(len(reply.body)), "Connection": "close",
                      "Content-Type": "application/json", **reply.headers}  # fmt: skip
            lines = [f"HTTP/1.1 {reply.status} X", *(f"{k}: {v}" for k, v in fields.items())]
            body = reply.body if reply.cut_at is None else reply.body[: reply.cut_at]
            writer.write("\r\n".join(lines).encode() + b"\r\n\r\n" + body)
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    def _reply(self, target, headers: dict[str, str]) -> Reply:
        if target.path == "/health":
            self.polls += 1
            return Reply(200, json.dumps({"rest": {"enabled": self.on}}).encode())
        self.headers.append(headers)
        if target.path.startswith("/upstox/v2/option/chain"):
            query = parse_qs(target.query)
            key, expiry = query["instrument_key"][0], query["expiry_date"][0]
            self.asked.append((key, "chain", expiry))
        else:
            parts = target.path.split("/")  # /upstox/v3/historical-candle/KEY/days/1/TO/FROM
            key, last, first = unquote(parts[4]), parts[7], parts[8]
            if parts[5:7] == ["minutes", "15"]:
                self.asked_15.append((key, first, last))
                if not self.on:
                    return governor_says("off")
                if self.replies_15:
                    return self.replies_15.popleft()
                return self.answer_15(key, date.fromisoformat(first), date.fromisoformat(last))
            assert parts[5:7] == ["days", "1"]
            self.asked.append((key, first, last))
        if not self.on:
            return governor_says("off")
        if self.replies:
            return self.replies.popleft()
        if self.asked[-1][1] == "chain":
            return self.chain(key, date.fromisoformat(expiry))
        return self.answer(key, date.fromisoformat(first), date.fromisoformat(last))

    def chain(self, key: str, expiry: date) -> Reply:
        return upstox_says(200, {"status": "success", "data": chain_rows(expiry, 40)})

    def keys(self) -> list[str]:
        """The instruments asked for, in order."""
        return [key for key, *_ in self.asked]


def chain_rows(expiry: date, strikes: int, spot: float = 26_012.35) -> list[dict]:
    """An option chain as Upstox writes one: open interest thickest at the money."""
    out = []
    for n in range(strikes):
        strike = 26_000.0 + (n - strikes // 2) * 50
        far = abs(n - strikes // 2)

        def side(kind: str, factor: int, strike=strike, far=far) -> dict:
            return {
                "instrument_key": f"NSE_FO|{kind}{strike:.0f}",
                "market_data": {"ltp": round(400.05 / (1 + far), 2), "volume": 1000 * (40 - far % 40),
                                "oi": 750 * factor * (60 - far % 60), "close_price": 1.0,
                                "bid_price": 1.0, "bid_qty": 75, "ask_price": 1.05, "ask_qty": 75,
                                "prev_oi": 0},
                "option_greeks": {"vega": 1.2, "theta": -3.4, "gamma": 0.0008, "delta": 0.5,
                                  "iv": 11.42, "pop": 50.0},
            }  # fmt: skip

        out.append({
            "expiry": expiry.isoformat(), "pcr": 1.0, "strike_price": strike,
            "underlying_key": NIFTY, "underlying_spot_price": spot,
            "call_options": side("CE", 2), "put_options": side("PE", 3),
        })  # fmt: skip
    return out


def sessions(calendar: TradingCalendar, first: int, last: int) -> list[int]:
    """Every session from ``first`` to ``last``."""
    out, day = [], key_day(first)
    while day <= key_day(last):
        if calendar.is_trading_day(day):
            out.append(day_key(day))
        day += timedelta(days=1)
    return out
