"""Upstox and the sandbox as legs placed together meet them (M11.7).

Only Upstox's HTTP client, its instrument list, the owner's login and the clock are stand-ins:
everything from ``legs.place`` to the request that would leave this machine is the code under test.
Nothing here opens a connection (``leftover_world.no_outside`` refuses one).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
from leftover_world import (
    API_KEY,
    REAL_ORDER_BOOK,
    TOKEN,
    USER,
    Response,
    no_outside,
    order_mode,
)

import restx_api  # noqa: F401 - first, as app.py does: services.place_order_service imports it back
from sudarshan.books import surface_exits

#: The real reader of Upstox's books: the suite's conftest stands in for it unless a test says so.
REAL_BOOK = surface_exits.upstox_book

LOT = 65
_IST = timezone(timedelta(hours=5, minutes=30))
LONG_CE, SHORT_CE = "NIFTY29DEC2625900CE", "NIFTY29DEC2626000CE"
#: A session before that expiry. The sandbox refuses a contract that has stopped trading, so it
#: judges these on this day and not on the day the tests happen to run.
TRADING = datetime(2026, 12, 22, 11, 0, tzinfo=_IST)
LONG_PE, SHORT_PE = "NIFTY29DEC2625700PE", "NIFTY29DEC2625800PE"
TOKENS = {symbol: f"NSE_FO|{1001 + n}" for n, symbol in enumerate(
    (LONG_CE, SHORT_CE, LONG_PE, SHORT_PE))}  # fmt: skip
SYMBOLS = {token: symbol for symbol, token in TOKENS.items()}

#: What becomes of a leg's order at Upstox.
FILLS = "fills"
RESTS = "rests"  # taken, waits for its price
REFUSED = "refused"  # Upstox answers no at once
REJECTED = "rejected"  # taken, then rejected in the order book
TIMES_OUT = "times out"  # it may have gone: the reply never came
NO_ID = "no id"  # a success that names no order
UNSEEN = "unseen"  # taken, and the order book never lists it
PART = "part"  # half fills, the rest waits
CUT = "cut"  # half fills, the rest is cancelled
LESS = "less"  # ends as complete with half the quantity
MARGIN = "RMS:Margin Exceeds,Required:14250.00, Available:9120.55"


class Clock:
    """Time that passes only when the code under test sleeps."""

    def __init__(self):
        self.now, self.slept = 100.0, []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Upstox:
    """Upstox's answers, and every order it was sent, in the order they came."""

    def __init__(self, clock: Clock):
        self.clock = clock
        self.fate: dict[str, str] = {}  # symbol -> one of the words above; it fills when absent
        self.fills_after: dict[str, float] = {}  # symbol -> seconds until it fills
        self.posts: list[dict] = []
        self.rows: list[dict] = []
        self.book_fails = False
        self.on_post = None  # (payload) -> None, before the answer
        self.reads = 0
        self.held: dict[str, int] = {}  # symbol -> carried from yesterday in NRML, as a row
        self.positions_fail = False

    def post(self, url, headers=None, content=None, **kwargs):
        assert url == "https://api-hft.upstox.com/v3/order/place", url
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        sent = json.loads(content)
        symbol = SYMBOLS[sent["instrument_token"]]
        self.posts.append({**sent, "symbol": symbol})
        if self.on_post is not None:
            self.on_post(sent)
        fate = self.fate.get(symbol, FILLS)
        if fate == REFUSED:
            answer = Response(400, {"status": "error", "errors": [
                {"errorCode": "UDAPI1150", "message": "The order was refused by Upstox"}]})  # fmt: skip
            return answer
        if fate == TIMES_OUT:
            raise httpx.ReadTimeout("The read operation timed out")
        if fate == NO_ID:
            return Response(200, {"status": "success", "data": {}})
        order_id = f"2612230000{len(self.posts):02d}"
        if fate != UNSEEN:
            self.rows.append({"id": order_id, "sent": sent, "fate": fate, "at": self.clock.now,
                              "symbol": symbol})  # fmt: skip
        return Response(200, {"status": "success", "data": {"order_ids": [order_id]}})

    def _row(self, row: dict) -> dict:
        wanted = int(row["sent"]["quantity"])
        fate = row["fate"]
        if fate == FILLS and self.clock.now - row["at"] < self.fills_after.get(row["symbol"], 0):
            fate = RESTS
        half = wanted // 2
        filled = {FILLS: wanted, PART: half, CUT: half, LESS: half}.get(fate, 0)
        placed = datetime.fromtimestamp(time.time() - row.get("ago", 0), _IST)
        return {
            "order_id": row["id"], "instrument_token": row["sent"]["instrument_token"],
            "exchange_timestamp": placed.strftime("%Y-%m-%d %H:%M:%S"),
            "exchange": "NFO", "product": row["sent"]["product"], "quantity": wanted,
            "transaction_type": row["sent"]["transaction_type"], "filled_quantity": filled,
            "average_price": 102.4 if filled else 0,
            "status": {FILLS: "complete", LESS: "complete", REJECTED: "rejected",
                       CUT: "cancelled"}.get(fate, "open"),
            "status_message": MARGIN if fate == REJECTED else None,
        }  # fmt: skip

    def get(self, url, headers=None, **kwargs):
        if url.endswith("/v2/portfolio/short-term-positions"):
            # The risk layer's read, and the one that tells a leg that closes from one that adds.
            if self.positions_fail:
                raise httpx.ReadTimeout("The read operation timed out")
            rows = [
                {"instrument_token": TOKENS[symbol], "exchange": "NFO", "tradingsymbol": symbol,
                 "product": "D", "quantity": quantity, "overnight_quantity": quantity,
                 "day_buy_quantity": 0, "day_sell_quantity": 0, "average_price": 100.0,
                 "last_price": 101.0}
                for symbol, quantity in self.held.items()
            ]  # fmt: skip
            return Response(200, {"status": "success", "data": rows})
        assert url.endswith("/v2/order/retrieve-all"), url
        assert kwargs.get("timeout"), "the order book is read with no limit"
        self.reads += 1
        if self.book_fails:
            raise httpx.ReadTimeout("The read operation timed out")
        return Response(200, {"status": "success", "data": [self._row(row) for row in self.rows]})

    def __getattr__(self, name):
        if name in ("put", "delete", "request"):
            raise AssertionError(f"legs placed together never send a {name}")
        raise AttributeError(name)

    @property
    def sent(self) -> list[tuple[str, str]]:
        """(side, symbol) of every order, as it came."""
        return [(each["transaction_type"], each["symbol"]) for each in self.posts]


def owner(
    monkeypatch, *, analyze: bool, mode: str | None = "auto", token: str | None = TOKEN
) -> None:
    """The account, its API key, its Upstox login and which mode the app is in."""
    from services import place_order_service

    monkeypatch.setattr("database.settings_db.get_analyze_mode", lambda: analyze)
    monkeypatch.setattr(place_order_service, "get_analyze_mode", lambda: analyze)
    monkeypatch.setattr("database.auth_db.get_api_key_for_tradingview", lambda user: API_KEY)
    monkeypatch.setattr("database.auth_db.get_auth_token_broker", lambda key: (token, "upstox"))
    order_mode(monkeypatch, mode)


def _common(monkeypatch) -> Clock:
    from sudarshan.books import legs

    clock = Clock()
    no_outside(monkeypatch)
    monkeypatch.setattr(legs, "_clock", clock)
    monkeypatch.setattr(legs, "_sleep", clock.sleep)
    monkeypatch.setattr(legs, "_now", lambda: 1_766_400_000.0 + clock.now)
    monkeypatch.setattr(legs, "RUNS", legs.Runs())
    monkeypatch.setattr(
        legs, "_contract",
        lambda symbol, exchange: SimpleNamespace(lotsize=LOT, tick_size=0.05)
        if symbol in TOKENS and exchange == "NFO" else None,
    )  # fmt: skip
    return clock


def live(monkeypatch, mode: str | None = "auto") -> Upstox:
    """Upstox behind the real Upstox module, the setting on, the app in Live. ``mode``: as
    ``leftover_world.order_mode``."""
    import broker.upstox.api.order_api as order_api
    from sudarshan.books import order_flags

    world = Upstox(_common(monkeypatch))
    monkeypatch.setenv("BROKER_API_KEY", "test-only")
    monkeypatch.setenv(order_flags.LEGS_TOGETHER, "on")
    monkeypatch.setattr(order_api, "get_order_book", REAL_ORDER_BOOK)
    monkeypatch.setattr(order_api, "get_httpx_client", lambda: world)
    monkeypatch.setattr(order_api, "get_token", lambda symbol, exchange: TOKENS.get(symbol))
    monkeypatch.setattr(order_api, "get_br_symbol", lambda symbol, exchange: symbol)
    monkeypatch.setattr(surface_exits, "upstox_book", REAL_BOOK)  # which way a leg trades
    order_api._POSITION_BOOK.invalidate(TOKEN)  # no other test's positions are read here
    monkeypatch.setattr(order_api, "apply_rate_limit", lambda category: None)
    owner(monkeypatch, analyze=False, mode=mode)
    return world


def sandbox(monkeypatch, prices: dict[str, float]) -> Clock:
    """The sandbox's own order manager and tables, at these last prices; the setting at its
    sandbox stage, the app in Analyze mode."""
    from database.sandbox_db import (
        SandboxFunds,
        SandboxOrders,
        SandboxPositions,
        SandboxTrades,
        db_session,
        init_db,
    )
    from sandbox.execution_engine import ExecutionEngine
    from sudarshan.books import order_flags

    clock = _common(monkeypatch)
    monkeypatch.setenv(order_flags.LEGS_TOGETHER, "sandbox")
    owner(monkeypatch, analyze=True)
    monkeypatch.setattr("services.sandbox_service.get_user_id_from_apikey", lambda key: USER)
    monkeypatch.setattr(
        ExecutionEngine, "_fetch_quote",
        lambda self, symbol, exchange: {
            "ltp": prices[symbol], "bid": prices[symbol], "ask": prices[symbol]},
    )  # fmt: skip
    monkeypatch.setattr("sandbox.position_manager._now_ist", lambda: TRADING)
    init_db()
    db_session.remove()
    for model in (SandboxOrders, SandboxTrades, SandboxPositions, SandboxFunds):
        model.query.filter_by(user_id=USER).delete()
    db_session.commit()
    db_session.remove()
    return clock


def list_contracts() -> None:
    """The four contracts in OpenAlgo's own instrument list, which the sandbox asks."""
    from database import symbol as master

    master.init_db()
    drop_contracts()
    for symbol, token in TOKENS.items():
        master.db_session.add(master.SymToken(
            symbol=symbol, brsymbol=symbol, name="NIFTY", exchange="NFO", brexchange="NSE_FO",
            token=token, expiry="29-DEC-26", strike=float(symbol[12:17]), lotsize=LOT,
            instrumenttype=symbol[-2:], tick_size=0.05,
        ))  # fmt: skip
    master.db_session.commit()


def drop_contracts() -> None:
    from database import symbol as master

    master.SymToken.query.filter(master.SymToken.symbol.in_(list(TOKENS))).delete()
    master.db_session.commit()
    master.db_session.remove()


def leg(symbol: str, action: str, **more) -> dict:
    return {"exchange": "NFO", "symbol": symbol, "action": action, "quantity": LOT,
            "product": "NRML", "pricetype": "MARKET", "price": 0, **more}  # fmt: skip


#: A bought call against a sold one, picked sold leg first: the bought one goes first all the same.
SPREAD = [leg(SHORT_CE, "SELL"), leg(LONG_CE, "BUY")]
#: Four legs: two bought, two sold.
CONDOR = [leg(SHORT_CE, "SELL"), leg(LONG_CE, "BUY"), leg(SHORT_PE, "SELL"), leg(LONG_PE, "BUY")]


def asked(legs: list[dict], request: str = "request-0001", **more) -> dict:
    return {"request": request, "mode": "live", "legs": legs, **more}
