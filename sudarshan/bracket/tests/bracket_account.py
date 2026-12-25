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
from sudarshan.bracket import flag, own_gtts, sender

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
        self.gtt_reads = 0
        self.gtt_cancels: list[str] = []
        self.on_gtt_read: list = []  # each is run, once, as the GTT book is read, first first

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

    def waits(self, side="SELL", qty=65, *triggers, by="upstox_app", product="I", **more):
        """A GTT of the contract waiting for its price; two ``triggers`` are a stop and a target
        behind an entry that has filled. ``by`` as in ``rests``, "protect" for Protect. Returns
        its id."""
        number = f"GTT-{len(self.gtts) + 1:04d}"
        rule = {"trigger_type": "BELOW", "status": "SCHEDULED", "transaction_type": side,
                "order_id": None}  # fmt: skip
        rules = [{**rule, "strategy": "ENTRY", "trigger_price": (triggers or (88.0,))[0]}]
        if len(triggers) == 2:
            entry = {**rule, "strategy": "ENTRY", "status": "COMPLETED", "trigger_price": 100.0,
                     "transaction_type": "BUY" if side == "SELL" else "SELL",
                     "order_id": "261001000001"}  # fmt: skip
            pair = zip(("STOPLOSS", "TARGET"), triggers, strict=True)
            rules = [entry] + [{**rule, "strategy": name, "trigger_price": at} for name, at in pair]
        self.gtts.append({
            "gtt_order_id": number, "type": "MULTIPLE" if len(triggers) == 2 else "SINGLE",
            "instrument_token": "NSE_FO|1001", "quantity": qty, "product": product,
            "trading_symbol": CE, "exchange": "NSE_FO", "rules": rules, **more,
        })  # fmt: skip
        if by in ("app", "protect", "strategy"):
            from database import apilog_db

            name = {"app": "Positions", "protect": "Protect", "strategy": "My strategy"}[by]
            apilog_db.async_log_order(
                "placegttorder", {"strategy": name, "symbol": CE, "exchange": "NFO"},
                {"status": "success", "trigger_id": number},
            )  # fmt: skip
        return number

    def gtt_goes(self, number, order_id=None, status="TRIGGERED"):
        """The GTT's price has come: its rules say so, and name the order it placed, if any."""
        rules = next(g for g in self.gtts if g["gtt_order_id"] == number)["rules"]
        going = next(rule for rule in rules if rule["status"] in ("SCHEDULED", "TRIGGERED"))
        going.update(status=status, order_id=order_id)

    def request(self, method, url, headers=None, content=None, **kwargs):
        """Upstox's GTT cancel, as the app sends it."""
        import json

        assert (method, url.endswith("/v3/order/gtt/cancel")) == ("DELETE", True), url
        number = json.loads(content)["gtt_order_id"]
        self.gtt_cancels.append(number)
        how = self.on_cancel.get(number)
        if callable(how):
            how = how(number)
        if how not in ("refuse", "unheard"):
            for each in self.gtts:
                if each["gtt_order_id"] == number:
                    for rule in each["rules"]:
                        rule["status"] = (
                            "CANCELLED" if rule["status"] == "SCHEDULED" else rule["status"]
                        )
        if how in ("lost", "unheard"):
            import httpx

            raise httpx.ReadTimeout("The read operation timed out")
        if how == "refuse":
            return FakeResponse(400, {"status": "error", "errors": [{"message": "no"}]})
        return FakeResponse(200, {"status": "success", "data": {"gtt_order_ids": [number]}})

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
            self.gtt_reads += 1
            if self.on_gtt_read:
                self.on_gtt_read.pop(0)()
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

        broker = Upstox({CE: held}, lag)
        upstox_world.install(monkeypatch, broker)
        # Who placed an order is read from OpenAlgo's own records; a GTT, from Upstox's book.
        apilog_db.init_db()
        strategy_module_db.init_db()
        apilog_db.OrderLog.query.delete()
        apilog_db.db_session.commit()
        monkeypatch.setattr("utils.httpx_client.get_httpx_client", lambda *a, **k: broker)
        monkeypatch.setattr("broker.upstox.api.rate_limiter.apply_rate_limit", lambda *_: None)
        monkeypatch.setattr("broker.upstox.api.gtt_api.get_httpx_client", lambda *a, **k: broker)
        monkeypatch.setattr("broker.upstox.api.gtt_api.apply_rate_limit", lambda *_: None)
        monkeypatch.setattr(own_gtts, "FIRED", own_gtts._Fired())
        monkeypatch.setattr(cancel_order_service, "get_analyze_mode", lambda: False)
        monkeypatch.setattr(leftover_cancel, "CLAIMS", leftover_cancel.Claims())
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
