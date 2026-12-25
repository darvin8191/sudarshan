"""The owner's Upstox account behind the real sender, for the server watch's tests (M5.20).

The simulated Upstox the books' tests use (``sudarshan/books/tests/books_upstox_world.py``), behind
the real order module, with resting orders that have a price and may have triggered, a refusal of
the next order, and an answer lost after the order went. Nothing here reaches a network.
"""

from __future__ import annotations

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

    def rests(self, side, qty, kind, trigger=0.0, price=0.0, triggered=False):
        self.rest(CE, side, qty, kind, trigger)
        order_id = self.working[-1]["id"]
        self.rows[order_id] = {
            "trigger_price": trigger,
            "price": price,
            "status": "trigger pending" if trigger and not triggered else "open",
        }
        return order_id

    def cancel(self, order_id):
        self.working = [order for order in self.working if order["id"] != order_id]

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
        broker = Upstox({CE: held}, lag)
        upstox_world.install(monkeypatch, broker)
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
