"""The owner's Upstox account behind the real sender, for the server watch's tests (M5.20).

The simulated Upstox the books' tests use (``sudarshan/books/tests/books_upstox_world.py``), behind
the real order module, with resting orders that have a price and may have triggered, a refusal of
the next order, and an answer lost after the order went. Nothing here reaches a network.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from services import place_order_service
from sudarshan.books.tests import books_upstox_world as upstox_world
from sudarshan.books.tests.books_upstox_world import Broker, FakeResponse
from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, sender

CE = "NIFTY27OCT2625900CE"
ASK = {"book": c.LIVE, "exchange": "NFO", "symbol": CE, "product": "MIS", "side": c.LONG}
HOURS = {"day": "2026-10-27", "start_ms": 1, "end_ms": 2, "next_start_ms": 3, "last": False,
         "stopped": False}  # fmt: skip


class Upstox(Broker):
    """The simulated account with resting orders that have a price and may have triggered."""

    def __init__(self, held, lag=0.0):
        super().__init__(held, lag)
        self.rows: dict[str, dict] = {}  # order id -> fields of its order book row
        self.refuses: str | None = None
        self.lost: str | None = None  # the answer is lost after the order went
        self.cancels: list[str] = []  # every cancel Upstox was sent, in order
        #: (order id) -> what the cancel does: "refuse" (it still rests), "lost" (cancelled, the
        #: answer never comes), "unheard" (not cancelled, no answer), "filled" (it filled first),
        #: "half" (half of it filled first, the rest is cancelled), or a callable for a test.
        self.on_cancel: dict[str, object] = {}
        self.gtts: list[dict] | None = []  # None: the GTT book does not answer

    def rests(self, side, qty, kind, trigger=0.0, price=0.0, triggered=False, by=None):
        """A resting order. ``by``: "app" (the owner, on one of the app's screens),
        "upstox_app" (the owner, in Upstox's app), "strategy", or None: nobody can say."""
        self.rest(CE, side, qty, kind, trigger)
        order_id = self.working[-1]["id"]
        self.rows[order_id] = {
            "trigger_price": trigger,
            "price": price,
            "status": "trigger pending" if trigger and not triggered else "open",
            "variety": "SIMPLE",
            "parent_order_id": None,
        }
        if by == "upstox_app":
            self.rows[order_id]["tag"] = None
        elif by in ("app", "strategy"):
            from database import apilog_db

            self.rows[order_id]["tag"] = "openalgo"
            apilog_db.async_log_order(
                "placeorder",
                {"strategy": "Positions" if by == "app" else "My strategy", "symbol": CE,
                 "exchange": "NFO"},
                {"status": "success", "orderid": order_id},
            )  # fmt: skip
        return order_id

    def cancel(self, order_id):
        with self.lock:
            self.working = [order for order in self.working if order["id"] != order_id]

    def _fill(self, order_id, part=None):
        """The resting order fills now, whole or ``part`` of it; what is left stays working."""
        with self.lock:
            order = next(each for each in self.working if each["id"] == order_id)
            quantity = order["qty"] if part is None else part
            delta = quantity if order["side"] == "BUY" else -quantity
            self.fills.append((time.monotonic(), order["symbol"], delta))
            order["qty"] -= quantity
            if not order["qty"]:
                self.working.remove(order)

    def delete(self, url, headers=None, **kwargs):
        assert "/v3/order/cancel?order_id=" in url, url
        order_id = url.split("order_id=")[1]
        self.cancels.append(order_id)
        how = self.on_cancel.get(order_id)
        refusal = {"status": "error", "errors": [{"errorCode": "UDAPI1", "message": "no"}]}
        if callable(how):
            how = how(order_id)
        if not any(order["id"] == order_id for order in self.working):
            return FakeResponse(400, refusal)  # it has ended already
        if how == "refuse":
            return FakeResponse(400, refusal)
        if how == "filled":
            self._fill(order_id)
            return FakeResponse(400, refusal)
        if how == "half":
            self._fill(order_id, next(o["qty"] for o in self.working if o["id"] == order_id) // 2)
        if how != "unheard":
            self.cancel(order_id)
        if how in ("lost", "unheard"):
            import httpx

            raise httpx.ReadTimeout("The read operation timed out")
        return FakeResponse(200, {"status": "success", "data": {"order_id": order_id}})

    def get(self, url, headers=None, **kwargs):
        if url.endswith("/v3/order/gtt"):
            if self.gtts is None:
                return FakeResponse(503, {"status": "error", "errors": [{"message": "down"}]})
            return FakeResponse(200, {"status": "success", "data": self.gtts})
        if url.endswith("/v2/order/trades/get-trades-for-day"):
            return FakeResponse(200, {"status": "success", "data": []})
        return super().get(url, headers, **kwargs)

    def _order_book(self, timeout=None):
        answer = super()._order_book(timeout)
        for row in answer.json().get("data") or []:
            row.update(self.rows.get(row["order_id"], {}))
        return answer

    def post(self, url, headers=None, content=None, **kwargs):
        if self.refuses:
            body = {"status": "error", "errors": [{"errorCode": "UDAPI1", "message": self.refuses}]}
            return FakeResponse(400, body)
        answer = super().post(url, headers, content, **kwargs)
        if self.lost:
            import httpx

            raise httpx.ReadTimeout(self.lost)
        return answer


@pytest.fixture
def account(monkeypatch):
    """A simulated account behind the real Upstox module, and the owner logged in to it."""
    made = SimpleNamespace(fresh=True, token="token")

    def make(held: int = 65, lag: float = 0.0, stage: str = "on") -> Upstox:
        from database import apilog_db, strategy_module_db
        from services import cancel_order_service
        from sudarshan.books import leftover_cancel
        from sudarshan.bracket import own_orders

        broker = Upstox({CE: held}, lag)
        upstox_world.install(monkeypatch, broker)
        # Who placed an order is read from OpenAlgo's own records; a GTT, from Upstox's book.
        apilog_db.init_db()
        strategy_module_db.init_db()
        apilog_db.OrderLog.query.delete()
        apilog_db.db_session.commit()
        monkeypatch.setattr("utils.httpx_client.get_httpx_client", lambda *a, **k: broker)
        monkeypatch.setattr("broker.upstox.api.rate_limiter.apply_rate_limit", lambda *_: None)
        monkeypatch.setattr(cancel_order_service, "get_analyze_mode", lambda: False)
        monkeypatch.setattr(leftover_cancel, "CLAIMS", leftover_cancel.Claims())
        monkeypatch.setattr(own_orders, "OURS", own_orders._Ours())
        monkeypatch.setattr(place_order_service, "get_analyze_mode", lambda: False)
        monkeypatch.setenv(flag.ENV, stage)
        return broker

    class Owner:
        name, api_key, broker = "owner", "KEY", "upstox"

        def __init__(self):
            self.token = made.token

        def fresh(self):
            return made.fresh

    monkeypatch.setattr(sender, "Owner", Owner)
    monkeypatch.setattr(
        sender, "instrument",
        lambda exchange, symbol, now_ms: {"key": "NSE_FO|1001", "lot": 65, "tick": 0.05,
                                          "session": HOURS},
    )  # fmt: skip
    monkeypatch.setattr(sender, "one_order", lambda exchange, symbol, quantity, lot: quantity)
    make.owner = made
    return make


def ask_exit(quantity=65, price=87.0, **ask):
    return sender.exit_position({**ASK, **ask}, quantity, 65, price)


def look(**ask):
    answer = sender.look(c.LIVE, [{**ASK, **ask}], now_ms=0)
    return answer["positions"][0] if answer["outcome"] == "ok" else answer
