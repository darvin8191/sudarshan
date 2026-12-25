"""Upstox and the sandbox as a conversion meets them (M6.9).

Only Upstox's HTTP client, its instrument list, the owner's login and the clock are stand-ins:
everything from ``convert.convert`` to the request that would leave this machine is the code under
test. No connection is opened (``leftover_world.no_outside`` refuses one).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
from leftover_world import API_KEY, REAL_ORDER_BOOK, TOKEN, USER, Response, at, no_outside

CE, SHARE = "NIFTY29DEC2625900CE", "SBIN"
CONTRACTS = {CE: ("NFO", "NSE_FO|1001", 65), SHARE: ("NSE", "NSE_EQ|INE062A01020", 1)}

#: What Upstox answers, and whether the position moves.
DONE = "done"
MARGIN = "margin"  # refused, in its own words
STRANGE = "strange"  # a success of another shape, and nothing moves
STRANGE_MOVED = "strange, moved"
BROKE = "broke"  # a 502
TIMES_OUT, TIMES_OUT_MOVED = "times out", "times out, moved"
#: Done, and what the rows' day figures do, which Upstox's pages do not say (``DONE``: they stay
#: on the row the position was bought in): they move with the quantity; the row it moved to shows
#: none; or it shows none and the emptied row is gone.
DONE_MOVES, DONE_BARE, DONE_GONE = "done, figures move", "done, no figure", "done, row gone"
MOVES = (DONE, DONE_MOVES, DONE_BARE, DONE_GONE, STRANGE_MOVED, TIMES_OUT_MOVED)
NEVER_SENT = "never sent"  # no connection was made


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Upstox:
    """One contract at Upstox: what it holds by product letter, its orders, and what was asked."""

    def __init__(self, symbol: str, held: dict[str, int]):
        self.symbol = symbol
        self.exchange, self.token, self.lot = CONTRACTS[symbol]
        self.held = dict(held)  # product letter -> signed quantity
        self.day = dict(held)  # all of it taken today: the rows' day figures
        self.entries = dict(held)  # the orders that bought or sold it
        self.gone: set[str] = set()  # rows Upstox no longer lists
        self.resting: list[dict] = []
        self.fate = DONE
        self.lag = 0  # how many reads of the positions still show the old rows
        self.asked: list[dict] = []
        self.on_ask = None
        self.fail: set[str] = set()

    def rest(self, side: str, kind: str, quantity: int, letter: str = "I", **more) -> None:
        self.resting.append({"side": side, "kind": kind, "quantity": quantity, "letter": letter,
                             **more})  # fmt: skip

    # -- the books -----------------------------------------------------------------------------
    def _positions(self) -> list[dict]:
        late = bool(self.asked and self.lag > 0)
        shown, day = (self.old, self.old_day) if late else (self.held, self.day)
        if late:
            self.lag -= 1
        rows = []
        for letter in sorted({*shown, *day}):
            if not late and letter in self.gone:
                continue
            taken = day.get(letter, 0)
            rows.append({
                "instrument_token": self.token, "exchange": self.exchange, "product": letter,
                "tradingsymbol": self.symbol, "quantity": shown.get(letter, 0),
                "day_buy_quantity": max(taken, 0), "day_sell_quantity": max(-taken, 0),
                "average_price": 102.4,
            })  # fmt: skip
        return rows

    def _order(self, n, side, kind, quantity, letter, filled, status, trigger=0.0, price=0.0):
        return {
            "order_id": f"O{n}", "instrument_token": self.token, "exchange": self.exchange,
            "product": letter, "tradingsymbol": self.symbol, "transaction_type": side,
            "order_type": kind, "trigger_price": trigger, "price": price, "quantity": quantity,
            "filled_quantity": filled, "status": status, "variety": "SIMPLE",
            "parent_order_id": None, "tag": "openalgo", "order_timestamp": at(5 + n),
            "exchange_timestamp": at(5 + n),
        }  # fmt: skip

    def _orders(self) -> list[dict]:
        entries = [
            self._order(n, "BUY" if q > 0 else "SELL", "MARKET", abs(q), letter, abs(q), "complete")
            for n, (letter, q) in enumerate(self.entries.items())
            if q
        ]
        rest = [
            self._order(
                50 + n, each["side"], each["kind"], each["quantity"], each["letter"], 0,
                "open" if each["kind"] in ("LIMIT", "MARKET") else "trigger pending",
                each.get("trigger", 0.0), each.get("price", 0.0),
            )
            for n, each in enumerate(self.resting)
        ]  # fmt: skip
        return entries + rest

    def get(self, url, headers=None, **kwargs):
        path = url.split("api.upstox.com")[-1]
        name = {
            "/v2/portfolio/short-term-positions": "positions",
            "/v2/order/retrieve-all": "orders",
            "/v2/order/trades/get-trades-for-day": "trades",
        }[path]
        assert kwargs.get("timeout"), f"{name} is read with no limit"
        if name in self.fail:
            raise httpx.ReadTimeout("The read operation timed out")
        data = {"positions": self._positions, "orders": self._orders, "trades": list}[name]()
        return Response(200, {"status": "success", "data": data})

    # -- the conversion --------------------------------------------------------------------------
    def request(self, method, url, headers=None, content=None, timeout=None):
        assert timeout, "the conversion waits with no limit"
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        body = json.loads(content)
        self.asked.append({"method": method, "url": url, **body})
        self.old, self.old_day = dict(self.held), dict(self.day)
        if self.on_ask is not None:
            self.on_ask()
        if self.fate in MOVES:
            moved = body["quantity"] if body["transaction_type"] == "BUY" else -body["quantity"]
            old, new = body["old_product"], body["new_product"]
            self.held[old] = self.held.get(old, 0) - moved
            self.held[new] = self.held.get(new, 0) + moved
            if self.fate in (DONE_MOVES, DONE_BARE, DONE_GONE):
                self.day[old] = self.day.get(old, 0) - moved
            if self.fate == DONE_MOVES:
                self.day[new] = self.day.get(new, 0) + moved
            if self.fate == DONE_GONE and not self.held[old]:
                self.gone.add(old)
        if self.fate == NEVER_SENT:
            raise httpx.ConnectError("no route")
        if self.fate in (TIMES_OUT, TIMES_OUT_MOVED):
            raise httpx.ReadTimeout("The read operation timed out")
        if self.fate == MARGIN:
            return Response(400, {"status": "error", "errors": [
                {"errorCode": "UDAPI100500", "message": "Margin is short by 81,960"}]})  # fmt: skip
        if self.fate == BROKE:
            return Response(502, {"status": "error"})
        if self.fate in (STRANGE, STRANGE_MOVED):
            return Response(200, {"status": "success", "data": {"result": "queued"}})
        return Response(200, {"status": "success", "data": {"status": "complete"}})

    def catch_up(self) -> None:
        """Upstox's rows come to say what its orders say: the day figures follow the quantity."""
        self.gone.clear()
        self.day = dict(self.held)
        self.entries = dict(self.day)

    def __getattr__(self, name):
        if name in ("post", "put", "delete"):
            raise AssertionError(f"a conversion never sends a {name}")
        raise AttributeError(name)


def owner(monkeypatch, *, analyze: bool, token: str | None = TOKEN) -> None:
    monkeypatch.setattr("database.settings_db.get_analyze_mode", lambda: analyze)
    monkeypatch.setattr("database.auth_db.get_api_key_for_tradingview", lambda user: API_KEY)
    monkeypatch.setattr("database.auth_db.get_auth_token_broker", lambda key: (token, "upstox"))


def _common(monkeypatch) -> Clock:
    from sudarshan.books import convert

    clock = Clock()
    no_outside(monkeypatch)
    monkeypatch.setattr(convert, "_clock", clock)
    monkeypatch.setattr(convert, "_sleep", clock.sleep)
    monkeypatch.setattr(convert, "REQUESTS", convert.Requests())
    monkeypatch.setattr(
        convert, "_contract",
        lambda symbol, exchange: SimpleNamespace(lotsize=CONTRACTS[symbol][2])
        if symbol in CONTRACTS and CONTRACTS[symbol][0] == exchange else None,
    )  # fmt: skip
    return clock


def live(monkeypatch, symbol: str = CE, held: dict[str, int] | None = None) -> Upstox:
    """Upstox behind the real Upstox module, the setting on, the app in Live."""
    import broker.upstox.api.convert_api as convert_api
    import broker.upstox.api.order_api as order_api
    from sudarshan.books import order_flags

    world = Upstox(symbol, {"I": 130} if held is None else held)
    world.clock = _common(monkeypatch)
    world.paced = []
    monkeypatch.setenv("BROKER_API_KEY", "test-only")
    monkeypatch.setenv(order_flags.CONVERT_POSITION, "on")
    monkeypatch.setattr(order_api, "get_order_book", REAL_ORDER_BOOK)
    monkeypatch.setattr(order_api, "get_token", lambda s, e: CONTRACTS[s][1])
    monkeypatch.setattr(order_api, "apply_rate_limit", lambda category: None)
    monkeypatch.setattr(convert_api, "apply_rate_limit", world.paced.append)
    for module in (order_api, convert_api):
        monkeypatch.setattr(module, "get_httpx_client", lambda: world)
    owner(monkeypatch, analyze=False)
    return world


def sandbox(monkeypatch, rows: dict[str, tuple[int, float, float]], *, cash: float = 100_000.0,
            symbol: str = CE) -> None:  # fmt: skip
    """The sandbox's own tables: ``rows`` is ``{product: (quantity, average, margin)}``."""
    from database.sandbox_db import (
        SandboxFunds,
        SandboxOrders,
        SandboxPositions,
        SandboxTrades,
        db_session,
        init_db,
    )
    from sandbox.fund_manager import FundManager
    from sudarshan.books import order_flags

    _common(monkeypatch)
    monkeypatch.setenv(order_flags.CONVERT_POSITION, "sandbox")
    owner(monkeypatch, analyze=True)
    monkeypatch.setattr("services.sandbox_service.get_user_id_from_apikey", lambda key: USER)
    init_db()
    db_session.remove()
    for model in (SandboxOrders, SandboxTrades, SandboxPositions, SandboxFunds):
        model.query.filter_by(user_id=USER).delete()
    db_session.commit()
    FundManager(USER).initialize_funds()
    funds = SandboxFunds.query.filter_by(user_id=USER).one()
    used = sum(margin for _q, _a, margin in rows.values())
    funds.available_balance, funds.used_margin = cash, used
    for product, (quantity, average, margin) in rows.items():
        db_session.add(
            SandboxPositions(
                user_id=USER, symbol=symbol, exchange=CONTRACTS[symbol][0], product=product,
                quantity=quantity, average_price=average, ltp=average, margin_blocked=margin,
            )
        )  # fmt: skip
    db_session.commit()
    db_session.remove()


def list_contracts() -> None:
    """Both contracts in OpenAlgo's own instrument list, which the sandbox's margin rule asks."""
    from database import symbol as master

    master.init_db()
    drop_contracts()
    for symbol, (exchange, token, lot) in CONTRACTS.items():
        master.db_session.add(
            master.SymToken(
                symbol=symbol, brsymbol=symbol, name=symbol[:5], exchange=exchange,
                brexchange=token.split("|")[0], token=token, strike=0, lotsize=lot,
                expiry="29-DEC-26" if exchange == "NFO" else "",
                instrumenttype="CE" if exchange == "NFO" else "EQ", tick_size=0.05,
            )
        )  # fmt: skip
    master.db_session.commit()


def drop_contracts() -> None:
    from database import symbol as master

    master.SymToken.query.filter(master.SymToken.symbol.in_(list(CONTRACTS))).delete()
    master.db_session.commit()
    master.db_session.remove()


def sandbox_books(symbol: str = CE) -> tuple[dict[str, tuple], tuple[float, float]]:
    """``{product: (quantity, average, margin)}`` and (available, used)."""
    from database.sandbox_db import SandboxFunds, SandboxPositions, db_session

    db_session.remove()
    rows = {
        row.product: (row.quantity, float(row.average_price), float(row.margin_blocked))
        for row in SandboxPositions.query.filter_by(user_id=USER, symbol=symbol)
    }
    funds = SandboxFunds.query.filter_by(user_id=USER).one()
    said = rows, (float(funds.available_balance), float(funds.used_margin))
    db_session.remove()
    return said


def asked(quantity: int, request: str = "request-0001", **more) -> dict:
    return {"request": request, "mode": "live", "exchange": "NFO", "symbol": CE, "side": "LONG",
            "quantity": quantity, **more}  # fmt: skip
