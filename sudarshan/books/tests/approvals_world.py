"""What an approval really does to a position, in Live and in Analyze (M6.9, v0.29.0).

``route_world.Routes`` stands in for both ends of the way. Here the ends are real as far as a machine
without a network can have them, so a test can ask what is held after it, and what is left resting:

- ``Live``: OpenAlgo's own Upstox module, its readers and its place call, over an account at the HTTP
  client (``Upstox``) that keeps raw rows as Upstox sends them. Its positions do not show a fill until
  they are told to; its order book does, or only after some reads (``unlisted_for``).
- ``Analyze``: OpenAlgo's own sandbox engine on the throwaway database.

The price is 100 in both: a limit order or a stop that the price has reached fills as it is placed, any
other one rests. The contract is one lot of 65, far from its expiry, held as NRML, so that no test
depends on the hour or the day it runs in.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import route_world
from route_world import KEY, LOT, OWNER

import broker.upstox.api.order_api as order_api
from services import positionbook_service
from sudarshan.books import kept, surface_exits

#: Taken before any fixture puts a stand-in there.
_REAL = {
    order_api: {
        name: getattr(order_api, name)
        for name in ("get_order_book", "place_order_api", "place_smartorder_api")
    },
    surface_exits: {
        name: getattr(surface_exits, name) for name in ("upstox_book", "upstox_books")
    },
}
_POSITIONS = positionbook_service.get_positionbook  # what the terminal and its stops read
_SANDBOX_CALLS = (
    "sandbox_place_order", "sandbox_place_smart_order", "sandbox_get_positions",
    "sandbox_get_orderbook", "sandbox_get_holdings",
)  # fmt: skip

CONTRACT, NAME = "NIFTY31DEC3025900CE", "NIFTY 25900 CE"
SHARE = "SBIN"
PRICE = 100.0
IST = timezone(timedelta(hours=5, minutes=30), "IST")
TOKENS = {CONTRACT: "NSE_FO|2001", SHARE: "NSE_EQ|INE062A01020"}
LETTER = {"MIS": "I", "NRML": "D", "CNC": "D"}
ENDED = ("complete", "cancelled", "rejected")


def _stamp(ago: float = 0.0) -> str:
    return datetime.fromtimestamp(time.time() - ago, IST).strftime("%Y-%m-%d %H:%M:%S")


def reached(side: str, kind: str, price: float, trigger: float) -> bool:
    """Whether an order fills as it is placed, at ``PRICE``."""
    if kind == "MARKET":
        return True
    if kind == "LIMIT":
        return price <= PRICE if side == "SELL" else price >= PRICE
    return trigger >= PRICE if side == "SELL" else trigger <= PRICE


class Reply:
    """An answer of Upstox's as the shared HTTP client gives it."""

    def __init__(self, status: int, body: dict):
        self.status_code = self.status = status
        self._body, self.text, self.headers = body, json.dumps(body), {}
        self.http_version = "HTTP/1.1"

    def json(self) -> dict:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://x")
            raise httpx.HTTPStatusError("error", request=request, response=self)


def refusal(words: str = "Your order price is out of range", status: int = 400) -> Reply:
    return Reply(status, {"status": "error", "errors": [{"errorCode": "UDAPI1094", "message": words}]})


class Upstox:
    """One account: raw rows, and what reached it."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.rows: list[dict] = []
        self.orders: list[dict] = []
        self.shares: dict[str, int] = {}
        self.sent: list[tuple[str, int, str]] = []  # side, quantity, kind
        self.gtts: list[dict] = []
        self.reads: list[str] = []
        self.timeouts: dict[str, object] = {}  # the limit each kind of read was made with
        self.down: set[str] = set()  # "positions", "orders", "holdings": reads that fail
        self.on: dict[str, list] = {}  # what runs as a call reaches Upstox, one each time
        self.says: list[object] = []  # answers of the next places: a Reply, or an exception
        self.fills: list[int] = []  # how much of the next market orders fills; the rest works on
        self.unlisted_for = 0  # an order is missing from this many reads of the order book

    # -- what is held, and what happened ---------------------------------------------------------
    def hold(self, quantity: int, symbol: str = CONTRACT, product: str = "NRML") -> None:
        """Opened today, and shown by the positions."""
        bought, sold = max(quantity, 0), max(-quantity, 0)
        self.rows = [r for r in self.rows if (r["tradingsymbol"], r["product"])
                     != (symbol, LETTER[product])]  # fmt: skip
        self.rows.append({
            "instrument_token": TOKENS[symbol], "exchange": "NSE" if symbol == SHARE else "NFO",
            "product": LETTER[product], "tradingsymbol": symbol, "quantity": quantity,
            "day_buy_quantity": bought, "day_sell_quantity": sold, "average_price": PRICE,
            "last_price": PRICE, "pnl": 0.0, "buy_price": PRICE, "sell_price": PRICE,
        })  # fmt: skip
        if quantity:
            self.fill("BUY" if quantity > 0 else "SELL", abs(quantity), symbol, product)

    def fill(self, side: str, quantity: int, symbol: str = CONTRACT, product: str = "NRML") -> dict:
        """An order of any app that filled just now: the order book shows it, the positions not."""
        return self._order(side, quantity, symbol, LETTER[product], "MARKET", quantity)

    def _order(self, side, quantity, symbol, letter, kind, filled, price=0.0, trigger=0.0) -> dict:
        resting = "trigger pending" if kind in ("SL", "SL-M") and not filled else "open"
        row = {
            "order_id": f"2612270000{len(self.orders) + 1:02d}", "instrument_token": TOKENS[symbol],
            "exchange": "NSE" if symbol == SHARE else "NFO", "product": letter,
            "tradingsymbol": symbol, "transaction_type": side, "order_type": kind,
            "status": "complete" if filled == quantity else resting, "price": price,
            "trigger_price": trigger, "quantity": quantity, "filled_quantity": filled,
            "pending_quantity": quantity - filled, "order_timestamp": _stamp(),
            "exchange_timestamp": _stamp(), "average_price": PRICE,
        }  # fmt: skip
        self.orders.append(row)
        return row

    def net(self, symbol: str = CONTRACT) -> int:
        """What is truly held: the rows, and every fill they have not taken in."""
        held = sum(r["quantity"] - r["day_buy_quantity"] + r["day_sell_quantity"]
                   for r in self.rows if r["tradingsymbol"] == symbol)  # fmt: skip
        return held + sum(o["filled_quantity"] * (1 if o["transaction_type"] == "BUY" else -1)
                          for o in self.orders if o["tradingsymbol"] == symbol)  # fmt: skip

    def resting(self, symbol: str = CONTRACT) -> list[tuple[str, int, str]]:
        return [
            (o["transaction_type"], o["pending_quantity"], o["order_type"])
            for o in self.orders
            if o["tradingsymbol"] == symbol and o["status"] not in ENDED
        ]

    # -- the HTTP client -------------------------------------------------------------------------------
    def _reached(self, call: str) -> None:
        with self.lock:
            waiting = self.on.get(call)
            run = waiting.pop(0) if waiting else None
        if run:
            run()

    def get(self, url: str, headers=None, timeout=None, **_kwargs) -> Reply:
        kind = next(k for part, k in (("retrieve-all", "orders"), ("short-term", "positions"),
                                      ("long-term", "holdings")) if part in url)  # fmt: skip
        self._reached(kind)
        with self.lock:
            self.reads.append(kind)
            self.timeouts[kind] = timeout
            if kind in self.down:
                raise httpx.ReadTimeout("The read operation timed out")
            if kind == "holdings":
                rows = [{"tradingsymbol": s, "exchange": "NSE", "product": "D", "quantity": q,
                         "instrument_token": TOKENS[s], "average_price": PRICE, "last_price": PRICE,
                         "pnl": 0.0} for s, q in self.shares.items()]  # fmt: skip
            elif kind == "positions":
                rows = [dict(row) for row in self.rows]
            else:
                rows = [
                    {k: v for k, v in row.items() if k != "hidden"}
                    for row in self.orders
                    if not row.get("hidden")
                ]
                for row in self.orders:
                    if row.get("hidden"):
                        row["hidden"] -= 1
        return Reply(200, {"status": "success", "data": rows})

    def post(self, url: str, headers=None, content=None, **_kwargs) -> Reply:
        asked = json.loads(content)
        if url.endswith("/v3/order/gtt/place"):
            self._reached("gtt")
            self.gtts.append(asked)
            data = {"gtt_order_ids": [f"GTT-{len(self.gtts)}"]}
            return Reply(200, {"status": "success", "data": data})
        assert url.endswith("/v3/order/place"), url
        self._reached("place")
        with self.lock:
            side, quantity, kind = (
                asked["transaction_type"], int(asked["quantity"]), asked["order_type"]
            )  # fmt: skip
            self.sent.append((side, quantity, kind))
            says = self.says.pop(0) if self.says else None
            if isinstance(says, Reply):
                return says
            symbol = next(s for s, t in TOKENS.items() if t == asked["instrument_token"])
            price, trigger = float(asked["price"]), float(asked["trigger_price"])
            filled = quantity if reached(side, kind, price, trigger) else 0
            if kind == "MARKET" and self.fills:
                filled = self.fills.pop(0)
            row = self._order(
                side, quantity, symbol, asked["product"], kind, filled, price, trigger
            )
            row["hidden"] = self.unlisted_for
        if isinstance(says, BaseException):
            raise says  # it reached Upstox, and its answer never came
        return Reply(200, {"status": "success", "data": {"order_ids": [row["order_id"]]}})

    def put(self, *_args, **_kwargs):
        raise AssertionError("no change is expected")

    def delete(self, *_args, **_kwargs):
        raise AssertionError("no cancel is expected")


class _World(route_world.Routes):
    """``Routes`` with real ends, one contract more, and the words a test asks with."""

    pipe = ""

    def _ends(self) -> None:
        import services.order_router_service as router
        from database import auth_db

        super()._ends()
        self._list_contract()
        self.monkeypatch.setattr(positionbook_service, "get_positionbook", _POSITIONS)
        # Whose key it is, without the slow hash behind it: nothing here is about the key.
        for module in (auth_db, router):
            self.monkeypatch.setattr(module, "verify_api_key", {KEY: OWNER}.get)

    def _list_contract(self) -> None:
        from database import symbol as master

        master.SymToken.query.filter(master.SymToken.symbol.in_((CONTRACT, SHARE))).delete()
        rows = (
            (CONTRACT, "NFO", "31-DEC-30", 25900.0, LOT, "CE"),
            (SHARE, "NSE", "", 0.0, 1, "EQ"),
        )
        for symbol, exchange, expiry, strike, lot, kind in rows:
            master.db_session.add(master.SymToken(
                symbol=symbol, brsymbol=symbol, name=symbol[:5], exchange=exchange,
                brexchange=exchange, token=TOKENS[symbol], expiry=expiry, strike=strike,
                lotsize=lot, instrumenttype=kind, tick_size=0.05, contract_value=1.0,
            ))  # fmt: skip
        master.db_session.commit()
        master.db_session.remove()

    @classmethod
    def rest(cls) -> None:
        from database import symbol as master
        from database.scalping_db import db_session as stops
        from database.scalping_db import delete_sl_state

        super().rest()
        delete_sl_state(CONTRACT, "NFO", "NRML")  # a stop a test set, in either mode
        stops.remove()
        master.SymToken.query.filter(master.SymToken.symbol.in_((CONTRACT, SHARE))).delete()
        master.db_session.commit()
        master.db_session.remove()

    # -- asking ----------------------------------------------------------------------------------------
    def leave(self, who: str = "app", side: str = "SELL", quantity: int = LOT, kind: str = "MARKET",
              **more) -> int:  # fmt: skip
        """Leave one order waiting, the way ``who`` sends it, and give its number: ``app``, a single
        order of the app's own; ``close``, the scalping terminal's Close; ``alert``, an outside
        platform's; ``smart``, an alert to a position size."""
        self.switch(self.pipe, "semi_auto")
        body = {
            "symbol": CONTRACT, "exchange": "NFO", "product": "NRML", "action": side,
            "quantity": quantity, "pricetype": kind, **PRICES[kind, side], **more,
        }  # fmt: skip
        if who == "close":
            sent = {k: body[k] for k in ("symbol", "exchange", "product", "action", "quantity")}
            reply = self.post(
                "/scalping/api/close_leg", may_wait=True, expected_mode=self.pipe, **sent
            )
        elif who == "smart":
            reply = self.post("/api/v1/placesmartorder", **{"position_size": 0, **body})
        else:
            named = {"expected_mode": self.pipe} if who == "app" else {}
            reply = self.post("/api/v1/placeorder", **named, **body)
        return self._left(reply)

    def leave_protect(self, quantity: int) -> int:
        """The Holdings page's Protect of ``SHARE``, left waiting."""
        self.monkeypatch.setenv("SUDARSHAN_GTT_PROTECT", "on")
        self.switch(self.pipe, "semi_auto")
        return self._left(self.post("/api/v1/placegttorder", **{
            "strategy": "Protect", "symbol": SHARE, "exchange": "NSE", "trigger_type": "SINGLE",
            "action": "SELL", "product": "CNC", "quantity": quantity, "pricetype": "LIMIT",
            "price": 80, "triggerprice_sl": 80, "triggerprice_tg": 0, "expected_mode": self.pipe,
        }))  # fmt: skip

    def _left(self, reply) -> int:
        """The number of the order just left waiting. Each is newer than the one before."""
        from database.action_center_db import PendingOrder, db_session

        answer = reply.get_json()
        assert answer.get("pending_order_id"), (reply.status_code, answer)
        self.answer, number = answer, answer["pending_order_id"]
        at = datetime(2026, 12, 1, 4, 0) + timedelta(minutes=number)
        PendingOrder.query.filter_by(id=number).update({"created_at": at})
        db_session.commit()
        self.fresh()
        return number

    def note(self, number: int) -> dict:
        """The app's note on one waiting order."""
        from database.action_center_db import db_session, get_pending_order_by_id

        db_session.remove()
        return json.loads(get_pending_order_by_id(number).order_data).get(kept.KEY, {})

    def rewrite(self, number: int, note: dict) -> None:
        """Put another note of the app's on a waiting order, as an earlier version kept it."""
        from database.action_center_db import PendingOrder, db_session

        row = PendingOrder.query.filter_by(id=number).one()
        row.order_data = json.dumps({**json.loads(row.order_data), kept.KEY: note})
        db_session.commit()
        db_session.remove()

    def approve(self, number: int) -> dict:
        """The app's own page approves one: its answer, with the code."""
        return self._answered(f"/action-center/approve/{number}")

    def approve_all(self) -> dict:
        return self._answered("/action-center/approve-all")

    def _answered(self, path: str) -> dict:
        self.fresh()
        reply = self.client.post(path, json={"expected_mode": self.pipe})
        return {"code": reply.status_code, **reply.get_json()}

    def state(self, number: int) -> tuple[str, str | None]:
        from database.action_center_db import db_session, get_pending_order_by_id

        db_session.remove()
        row = get_pending_order_by_id(number)
        found = (row.status, row.broker_status)
        db_session.remove()
        return found

    def fresh(self) -> None:
        """A moment goes by."""


#: A price the market has not reached, for each kind and side.
PRICES: dict[tuple[str, str], dict[str, float]] = {
    ("MARKET", "SELL"): {}, ("MARKET", "BUY"): {},
    ("LIMIT", "SELL"): {"price": 120}, ("LIMIT", "BUY"): {"price": 80},
    ("SL", "SELL"): {"price": 79, "trigger_price": 80},
    ("SL", "BUY"): {"price": 121, "trigger_price": 120},
    ("SL-M", "SELL"): {"trigger_price": 80}, ("SL-M", "BUY"): {"trigger_price": 120},
}  # fmt: skip


class Live(_World):
    pipe = "live"

    def _ends(self) -> None:
        super()._ends()
        self.upstox = Upstox()
        patch = self.monkeypatch.setattr
        self.monkeypatch.setenv("BROKER_API_KEY", "test-only")
        for module, calls in _REAL.items():
            for name, call in calls.items():
                patch(module, name, call)
        patch(order_api, "get_httpx_client", lambda: self.upstox)
        patch(order_api, "apply_rate_limit", lambda category: None)
        patch(order_api, "get_token", lambda symbol, exchange: TOKENS.get(symbol))
        patch(order_api, "get_br_symbol", lambda symbol, exchange: symbol)
        self.fresh()

    def hold(self, quantity: int, **more) -> None:
        self.upstox.hold(quantity, **more)

    def closed_by_hand(self, side: str, quantity: int, **more) -> None:
        self.upstox.fill(side, quantity, **more)
        self.fresh()

    def in_holdings(self, quantity: int) -> None:
        self.upstox.shares[SHARE] = quantity

    def net(self) -> int:
        return self.upstox.net()

    def resting(self) -> list[tuple[str, int, str]]:
        return self.upstox.resting()

    def sent_now(self) -> list[tuple[str, int, str]]:
        found, self.upstox.sent = self.upstox.sent, []
        return found

    def fresh(self) -> None:
        """The second for which a read of the positions is kept is over."""
        order_api._invalidate_position_cache(route_world.TOKEN)


class Analyze(_World):
    """The real sandbox. Its account is made new for each test."""

    pipe = "analyze"

    def _ends(self) -> None:
        import services.sandbox_service as service

        real = {name: getattr(service, name) for name in _SANDBOX_CALLS}
        super()._ends()
        for name, call in real.items():
            self.monkeypatch.setattr(service, name, call)
        self._account_in_the_sandbox()
        self._seen = 0

    def _account_in_the_sandbox(self) -> None:
        from decimal import Decimal

        from database import sandbox_db as db
        from database.market_calendar_db import init_db as init_calendar
        from sandbox.execution_engine import ExecutionEngine
        from sandbox.position_manager import PositionManager

        db.init_db()
        init_calendar()
        for model in (db.SandboxOrders, db.SandboxTrades, db.SandboxPositions, db.SandboxHoldings,
                      db.SandboxGTT, db.SandboxFunds):  # fmt: skip
            model.query.filter_by(user_id=OWNER).delete()
        rich = Decimal("10000000.00")
        db.db_session.add(db.SandboxFunds(
            user_id=OWNER, total_capital=rich, available_balance=rich,
            used_margin=Decimal("0"), realized_pnl=Decimal("0"), today_realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0"), total_pnl=Decimal("0"), last_reset_date=datetime.now(),
            reset_count=0,
        ))  # fmt: skip
        db.db_session.commit()
        db.db_session.remove()
        self.monkeypatch.delenv("SUDARSHAN_RISK_GUARD", raising=False)
        quote = {"ltp": PRICE, "bid": PRICE, "ask": PRICE, "high": 110.0, "low": 90.0}
        for engine in (ExecutionEngine, PositionManager):
            self.monkeypatch.setattr(engine, "_fetch_quote", lambda *_args: quote)
            self.monkeypatch.setattr(
                engine, "_fetch_quotes_batch", lambda _self, symbols: dict.fromkeys(symbols, quote)
            )
        self.monkeypatch.setattr(PositionManager, "_fetch_quotes_from_websocket", lambda *_: {})

    def _orders(self) -> list:
        from database.sandbox_db import SandboxOrders, db_session

        db_session.remove()
        return SandboxOrders.query.filter_by(user_id=OWNER).order_by("id").all()

    def _place(
        self, side: str, quantity: int, symbol: str = CONTRACT, product: str = "NRML"
    ) -> None:
        """An order of his by another way, at market, as the engine fills it."""
        from sandbox.order_manager import OrderManager

        ok, said, _status = OrderManager(OWNER).place_order({
            "symbol": symbol, "exchange": "NSE" if symbol == SHARE else "NFO", "action": side,
            "quantity": quantity, "price_type": "MARKET", "product": product, "strategy": "",
        })  # fmt: skip
        assert ok, said
        self._seen = len(self._orders())

    def hold(self, quantity: int, **more) -> None:
        if quantity:
            self._place("BUY" if quantity > 0 else "SELL", abs(quantity), **more)

    def closed_by_hand(self, side: str, quantity: int, **more) -> None:
        self._place(side, quantity, **more)

    def in_holdings(self, quantity: int) -> None:
        from decimal import Decimal

        from database.sandbox_db import SandboxHoldings, db_session

        db_session.add(SandboxHoldings(
            user_id=OWNER, symbol=SHARE, exchange="NSE", quantity=quantity,
            average_price=Decimal("90"), ltp=Decimal(str(PRICE)), pnl=Decimal("0"),
            pnl_percent=Decimal("0"), settlement_date=datetime(2026, 12, 1).date(),
        ))  # fmt: skip
        db_session.commit()
        db_session.remove()

    def net(self, symbol: str = CONTRACT) -> int:
        from database.sandbox_db import SandboxPositions, db_session

        db_session.remove()
        rows = SandboxPositions.query.filter_by(user_id=OWNER, symbol=symbol).all()
        return sum(int(row.quantity) for row in rows)

    def resting(self) -> list[tuple[str, int, str]]:
        return [
            (row.action, int(row.pending_quantity), row.price_type)
            for row in self._orders()
            if row.order_status in ("open", "trigger pending")
        ]

    def sent_now(self) -> list[tuple[str, int, str]]:
        rows = self._orders()
        found = [(row.action, int(row.quantity), row.price_type) for row in rows[self._seen :]]
        self._seen = len(rows)
        return found


WORLDS = {"live": Live, "analyze": Analyze}

__all__ = ["CONTRACT", "KEY", "LOT", "NAME", "OWNER", "PRICE", "PRICES", "SHARE", "WORLDS",
           "Analyze", "Live", "Reply", "Upstox", "refusal"]  # fmt: skip
