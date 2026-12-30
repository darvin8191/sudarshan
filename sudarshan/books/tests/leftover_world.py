"""Upstox and the sandbox as the table of cases sees them (M5.20, N10.4).

Only Upstox's HTTP client, its instrument list and OpenAlgo's records of the owner are stand-ins:
everything from ``leftover_cancel.handle`` to the request that would leave this machine is the
code under test. Nothing here opens a connection: ``no_outside`` refuses one.
"""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime

import httpx
from leftover_table import IST, MIN, OPEN, Case, Line

from sudarshan.books import leftover_books
from sudarshan.books import leftover_rule as rule

TOKEN = "test-only-access-token"
API_KEY = "test-only-api-key"
USER = "account-owner"
#: By exchange: the contract, Upstox's key for it.
CONTRACTS = {
    "NFO": ("NIFTY29DEC2625900CE", "NSE_FO|1001"),
    "NSE": ("SBIN", "NSE_EQ|INE062A01020"),
}
LETTER = {"MIS": "I", "NRML": "D", "CNC": "D"}
STATUS = {
    rule.COMPLETE: "complete",
    rule.CANCELLED: "cancelled",
    rule.REJECTED: "rejected",
    rule.CHANGING: "modify pending",
}
#: The name OpenAlgo's own record gives an order, by who placed it.
SENDER = {rule.APP: "Positions", rule.WATCH: "Server watch", rule.OTHER: "My strategy"}


def no_outside(monkeypatch) -> None:
    """Every proxy setting is dropped (the session's proxy listens on this machine and forwards
    anywhere), and a connect or a name lookup for anything but this machine is refused."""
    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)

    def refuse(self, address):
        raise ConnectionRefusedError(f"this test may not reach {address}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)


def at(minute: float) -> str:
    return datetime.fromtimestamp(OPEN + minute * MIN, IST).strftime("%Y-%m-%d %H:%M:%S")


class Response:
    def __init__(self, status: int, body: dict):
        self.status_code = self.status = status
        self._body, self.text, self.headers = body, json.dumps(body), {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error", request=httpx.Request("GET", "https://x"), response=self
            )


class Upstox:
    """Upstox's HTTP answers for one case of the table, and every request it was sent."""

    def __init__(self, case: Case):
        self.case = case
        self.symbol, self.token = CONTRACTS[case.exchange]
        self.sent: list[tuple[str, str]] = []
        self.gone: set[str] = set()
        self.fail: set[str] = set()  # books that do not answer
        self.on_cancel = None  # (order id) -> Response, or raises
        self.lag = False  # the positions rows show the last fill a minute late
        self.renames = ""  # E67: the kind a stop is listed as once it has triggered

    # -- the books -----------------------------------------------------------------------------
    def positions(self) -> list[dict]:
        held = self.case.held()
        last = max((m for each in self.case.orders for m, _q in each.at), default=None)
        rows = []
        for product, quantity in held.items():
            day = {"BUY": 0, "SELL": 0}
            hidden = 0
            for each in self.case.orders:
                if each.product != product:
                    continue
                for minute, part in each.at:
                    if self.lag and minute == last:
                        hidden += part if each.side == "BUY" else -part
                    else:
                        day[each.side] += part
            if self.case.converted:  # the converted-to row carries the day's figures of both
                both = [e for e in self.case.orders if e.filled]
                day = {"BUY": 0, "SELL": 0} if product == "MIS" else {
                    side: sum(e.filled for e in both if e.side == side) for side in day
                }  # fmt: skip
            rows.append(
                {
                    "instrument_token": self.token,
                    "exchange": self.case.exchange,
                    "product": LETTER[product],
                    "tradingsymbol": self.symbol,
                    "quantity": quantity - hidden,
                    "day_buy_quantity": day["BUY"],
                    "day_sell_quantity": day["SELL"],
                    "average_price": 100.0,
                }  # fmt: skip
            )
        return rows

    def orders(self) -> list[dict]:
        return [self.order(each) for each in self.case.orders]

    def order(self, each: Line) -> dict:
        resting = "trigger pending" if each.kind == rule.STOP else "open"
        status = "cancelled" if each.id in self.gone else STATUS.get(each.state, resting)
        return {
            "order_id": each.id, "instrument_token": self.token,
            "exchange": self.case.exchange, "product": LETTER[each.product],
            "tradingsymbol": self.symbol, "transaction_type": each.side,
            "order_type": (each.kind == rule.STOP and self.renames)
            or {"stop": "SL", "limit": "LIMIT", "market": "MARKET"}[each.kind],
            "trigger_price": 88.0 if each.kind == rule.STOP else 0.0,
            "price": {"stop": 87.1, "limit": 132.0, "market": 0.0}[each.kind],
            "quantity": each.quantity, "filled_quantity": each.filled,
            "pending_quantity": 0 if each.state == rule.COMPLETE else each.quantity - each.filled,
            "status": status, "variety": "SIMPLE", "parent_order_id": None, "is_amo": False,
            "tag": None if each.by == rule.UPSTOX_APP else "openalgo",
            "order_timestamp": at(each.placed),
            "exchange_timestamp": at(each.placed if each.changed is None else each.changed),
        }  # fmt: skip

    def trades(self) -> list[dict]:
        return [
            {
                "order_id": each.id,
                "trade_id": f"{each.id}-{n}",
                "instrument_token": self.token,
                "exchange": self.case.exchange,
                "product": LETTER[each.product],
                "tradingsymbol": self.symbol,
                "transaction_type": each.side,
                "quantity": part,
                "average_price": 100.0,
                "order_timestamp": at(each.placed),
                "exchange_timestamp": at(minute),
            }  # fmt: skip
            for each in self.case.orders
            for n, (minute, part) in enumerate(each.at)
        ]

    def gtts(self) -> list[dict]:
        legs = [each.id for each in self.case.orders if each.linked]
        return [
            {
                "gtt_order_id": "GTT-1",
                "instrument_token": self.token,
                "rules": [{"strategy": "ENTRY", "status": "COMPLETED", "order_id": leg}],
            }  # fmt: skip
            for leg in legs
        ]

    # -- the HTTP client -----------------------------------------------------------------------
    def get(self, url, headers=None, **kwargs):
        path = url.split("api.upstox.com")[-1]
        name = {
            "/v2/portfolio/short-term-positions": "positions",
            "/v2/order/retrieve-all": "orders",
            "/v2/order/trades/get-trades-for-day": "trades",
            "/v3/order/gtt": "gtts",
        }[path]
        assert kwargs.get("timeout"), f"{name} is read with no limit"
        self.sent.append(("GET", name))
        if name in self.fail:
            raise httpx.ReadTimeout("The read operation timed out")
        return Response(200, {"status": "success", "data": getattr(self, name)()})

    def delete(self, url, headers=None, **kwargs):
        assert "/v3/order/cancel?order_id=" in url and "api-hft.upstox.com" in url, url
        order_id = url.split("order_id=")[1]
        self.sent.append(("CANCEL", order_id))
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        if self.on_cancel is not None:
            return self.on_cancel(order_id)
        self.gone.add(order_id)
        return Response(200, {"status": "success", "data": {"order_id": order_id}})

    def __getattr__(self, name):
        if name in ("post", "put", "request"):
            raise AssertionError(f"the leftover cancel never sends a {name}")
        raise AttributeError(name)

    @property
    def cancelled(self) -> list[str]:
        return [what for how, what in self.sent if how == "CANCEL"]


def live(monkeypatch, case: Case, mode: str | None = "auto") -> Upstox:
    """Upstox with ``case``'s books behind the real Upstox module, OpenAlgo's own log naming who
    placed what, the setting on, the app in Live."""
    import broker.upstox.api.gtt_api as gtt_api
    import broker.upstox.api.order_api as order_api
    from database import apilog_db, strategy_module_db
    from sudarshan.books import leftover_cancel, order_flags

    world = Upstox(case)
    no_outside(monkeypatch)
    monkeypatch.setenv("BROKER_API_KEY", "test-only")
    monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, "on")
    monkeypatch.setattr(order_api, "get_order_book", REAL_ORDER_BOOK)
    monkeypatch.setattr(order_api, "get_httpx_client", lambda: world)
    monkeypatch.setattr("utils.httpx_client.get_httpx_client", lambda *a, **k: world)
    monkeypatch.setattr(order_api, "get_token", lambda symbol, exchange: world.token)
    monkeypatch.setattr(order_api, "apply_rate_limit", lambda category: None)
    monkeypatch.setattr("broker.upstox.api.rate_limiter.apply_rate_limit", lambda category: None)
    assert gtt_api._GTT_BASE.endswith("/v3/order/gtt")
    owner(monkeypatch, analyze=False, mode=mode)
    monkeypatch.setattr(leftover_cancel, "CLAIMS", leftover_cancel.Claims())
    monkeypatch.setattr(leftover_cancel, "_now", case.moment)
    apilog_db.init_db()
    strategy_module_db.init_db()
    apilog_db.OrderLog.query.delete()
    apilog_db.db_session.commit()
    for each in case.orders:
        if each.by in SENDER:
            # the app's own Exit is recorded as its route publishes it (blueprints/orders.py)
            exited = SENDER[each.by] == leftover_books.APP_EXIT
            apilog_db.async_log_order(
                "closeposition" if exited else "placeorder",
                {"strategy": SENDER[each.by], "symbol": world.symbol, "exchange": case.exchange},
                {"status": "success", "orderid": each.id},
            )
    return world


def order_mode(monkeypatch, mode: str | None) -> None:
    """What OpenAlgo's own reader says of the account's order mode ("auto", "semi_auto" or
    "unknown"). None: the real reader stays, over the account's own row."""
    if mode is None:
        return
    from database.order_mode import OrderMode
    from services import order_router_service

    monkeypatch.setattr(order_router_service, "order_mode_for_api_key", lambda k: OrderMode(mode))


def owner(monkeypatch, *, analyze: bool, mode: str | None = "auto") -> None:
    """The one account, its API key and its Upstox login, and which mode the app is in."""
    from services import cancel_order_service
    from sudarshan.books import leftover_cancel

    monkeypatch.setattr(leftover_cancel, "_owner", lambda: (USER, API_KEY))
    monkeypatch.setattr(leftover_cancel, "_in_analyze_mode", lambda: analyze)
    monkeypatch.setattr(cancel_order_service, "get_analyze_mode", lambda: analyze)
    monkeypatch.setattr("database.auth_db.get_auth_token_broker", lambda key: (TOKEN, "upstox"))
    order_mode(monkeypatch, mode)


def _real_order_book():
    import broker.upstox.api.order_api as order_api

    return order_api.get_order_book


#: The real reader: this folder's conftest stubs it in every test.
REAL_ORDER_BOOK = _real_order_book()


def sandbox(monkeypatch, case: Case) -> str:
    """The case in the sandbox's own tables, the setting at its sandbox stage, the app in Analyze
    mode; the contract's symbol."""
    from database.sandbox_db import (
        SandboxOrders,
        SandboxPositions,
        SandboxTrades,
        db_session,
        init_db,
    )
    from sudarshan.books import leftover_cancel, order_flags, sandbox_day

    symbol, _token = CONTRACTS[case.exchange]
    no_outside(monkeypatch)
    monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, "sandbox")
    owner(monkeypatch, analyze=True)
    monkeypatch.setattr("services.sandbox_service.get_user_id_from_apikey", lambda key: USER)
    monkeypatch.setattr(leftover_cancel, "CLAIMS", leftover_cancel.Claims())
    monkeypatch.setattr(leftover_cancel, "_now", case.moment)
    day = datetime.fromtimestamp(OPEN, IST).replace(hour=3, minute=0, second=0)
    monkeypatch.setattr(sandbox_day, "last_boundary", lambda now: day)
    init_db()
    db_session.remove()
    for model in (SandboxOrders, SandboxTrades, SandboxPositions):
        model.query.filter_by(user_id=USER).delete()
    db_session.commit()
    db_session.remove()

    def when(minute: float) -> datetime:
        return datetime.fromtimestamp(OPEN + minute * MIN, IST).replace(tzinfo=None)

    for n, each in enumerate(case.orders):
        resting = "trigger pending" if each.kind == rule.STOP else "open"
        db_session.add(
            SandboxOrders(
                orderid=each.id, user_id=USER, symbol=symbol, exchange=case.exchange,
                strategy=SENDER.get(each.by, SENDER[rule.APP]), action=each.side,
                quantity=each.quantity, price=132 if each.kind == rule.LIMIT else None,
                trigger_price=88 if each.kind == rule.STOP else None,
                price_type={"stop": "SL", "limit": "LIMIT", "market": "MARKET"}[each.kind],
                product=each.product, order_status=STATUS.get(each.state, resting),
                filled_quantity=each.filled, pending_quantity=each.quantity - each.filled,
                margin_blocked=None, gtt_leg_id=900 + n if each.linked else None,
                order_timestamp=when(each.placed),
                update_timestamp=when(each.placed if each.changed is None else each.changed),
            )
        )  # fmt: skip
        for part_n, (minute, part) in enumerate(each.at):
            db_session.add(
                SandboxTrades(
                    tradeid=f"{each.id}-{part_n}", orderid=each.id, user_id=USER, symbol=symbol,
                    exchange=case.exchange, action=each.side, quantity=part, price=100,
                    product=each.product, trade_timestamp=when(minute),
                )
            )  # fmt: skip
    for product, quantity in case.held().items():
        db_session.add(
            SandboxPositions(
                user_id=USER, symbol=symbol, exchange=case.exchange, product=product,
                quantity=quantity, average_price=100, margin_blocked=0,
            )
        )  # fmt: skip
    db_session.commit()
    db_session.remove()
    return symbol
