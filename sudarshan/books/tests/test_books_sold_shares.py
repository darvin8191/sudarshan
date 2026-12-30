"""Shares sold out of the holdings are never bought back by an order that did not ask for them
(M6.9, E64).

Upstox lists them as a delivery position below zero. An exit bought them back, from a page left
open over an update, a Flow node or a strategy's "flat"; and an order toward a long of 10 after a
sale of 40 went as BUY 50. Measured from nothing instead it would go right once, and once more with
each alert that repeats it, because the row then reads -30. So an exit finds nothing to close, and
an order toward a long is refused with a sentence. Tests marked DEFECT fail on v0.30.1.

The real Upstox module, the services and the sandbox's own sizing; the account is made up.
"""

from __future__ import annotations

import books_upstox_world
import pytest
from books_upstox_world import Broker, install

from sudarshan.books import add_sizing, exit_guard

SHARE = "GOLDBEES"
SOLD = ("NSE_EQ|INF204KB17I5", "NSE", "D", "CNC")
NOTHING_OPEN = "No open position found. Not placing exit order."
NOT_SENT = exit_guard.sold_from_holdings_today(("NSE", SHARE, "CNC"))


@pytest.fixture
def account(monkeypatch):
    """An account that has traded ``held`` of the share today (below zero: out of the holdings)."""
    monkeypatch.setitem(books_upstox_world.INSTRUMENTS, SHARE, SOLD)
    monkeypatch.setitem(books_upstox_world.BY_TOKEN, SOLD[0], SHARE)

    def start(held: int, lag: float = 0.0):
        world = install(monkeypatch, Broker({SHARE: held}, lag))
        world.broker.base_day[SHARE] = (max(held, 0), max(-held, 0))
        return world

    return start


def _sent(world):
    return [(order["side"], order["qty"]) for order in world.broker.orders]


@pytest.mark.parametrize("surface", ["phone_exit", "flow_close"])
def test_defect_a_close_of_them_sends_nothing(account, surface):
    """DEFECT: BUY 40. A page left open over the update still offers it, and a Flow names it."""
    world = account(-40)
    _code, body = getattr(world, surface)(SHARE)
    assert _sent(world) == [] and body["message"] == NOTHING_OPEN


@pytest.mark.parametrize("quantity", ["0", "10"])
def test_defect_an_exit_alert_does_not_buy_them_back(account, quantity):
    """DEFECT: BUY 40 for a strategy's "flat", in Delivery, where a strategy only buys."""
    world = account(-40)
    _code, body = world.tv_smart_exit(SHARE, quantity=quantity)  # answered as any flat position
    assert (body["message"], _sent(world)) == (NOTHING_OPEN, [])


def test_defect_an_order_toward_a_long_is_refused(account):
    """DEFECT: BUY 50 for a long of 10."""
    world = account(-40)
    code, body = world.tv_smart_exit(SHARE, quantity="10", action="BUY", position_size="10")
    assert (code, body["message"], _sent(world)) == (409, NOT_SENT, [])


@pytest.mark.parametrize(
    ("exchange", "size", "said", "code"),
    [("NSE", "0", NOTHING_OPEN, None), ("NSE", "10", NOT_SENT, 409)],
)
def test_defect_nrml_is_the_same_product_at_upstox(monkeypatch, exchange, size, said, code):
    """DEFECT (review of v0.30.2, F1): an alert or a Flow that says NRML of a share bought them back:
    Upstox keeps CNC and NRML as one product, D."""
    entry = ("NSE_EQ|INF204KB17I5", exchange, "D", "NRML")
    monkeypatch.setitem(books_upstox_world.INSTRUMENTS, SHARE, entry)
    monkeypatch.setitem(books_upstox_world.BY_TOKEN, entry[0], SHARE)
    world = install(monkeypatch, Broker({SHARE: -40}, 0.0))
    world.broker.base_day[SHARE] = (0, 40)
    answered, body = world.tv_smart_exit(SHARE, "10", "BUY", size)
    assert (body["message"], _sent(world)) == (said, [])
    assert code in (None, answered)
    if size == "0":
        assert world.flow_close(SHARE)[1]["message"] == NOTHING_OPEN and _sent(world) == []


def test_the_automation_s_is_refused_on_the_fills_too(account):
    """The sale filled a moment ago and the positions do not show it yet: the order book does."""
    world = account(0, lag=60.0)
    world.tv_smart_exit(SHARE, quantity="40", action="SELL", position_size="-40")
    assert _sent(world) == [("SELL", 40)] and world.broker.shown_qty(SHARE, 0.0) == 0
    with add_sizing.sized_from_fills():
        code, body = world.tv_smart_exit(SHARE, quantity="10", action="BUY", position_size="10")
    assert (code, body["message"], len(_sent(world))) == (409, NOT_SENT, 1)


def test_an_exit_of_an_intraday_short_beside_them_does_not_name_them(account, monkeypatch):
    """Nothing is held in Intraday: that is what it says, not that 40 are held in Delivery."""
    world = account(-40)
    entry = (SOLD[0], "NSE", "I", "MIS")
    monkeypatch.setitem(books_upstox_world.INSTRUMENTS, SHARE, entry)
    world.broker.base.clear()
    row = {"instrument_token": SOLD[0], "exchange": "NSE", "tradingsymbol": SHARE,
           "quantity": -40, "day_buy_quantity": 0, "day_sell_quantity": 40}  # fmt: skip
    import broker.upstox.api.order_api as upstox

    monkeypatch.setattr(upstox, "_position_rows", lambda *a: [{**row, "product": "D"}])
    _code, body = world.tv_smart_exit(SHARE, quantity="10", action="BUY")
    assert (body["message"], _sent(world)) == (NOTHING_OPEN, [])


@pytest.mark.parametrize(
    ("held", "size", "order"),
    [
        (0, 10, ("BUY", 10)),
        (10, 0, ("SELL", 10)),
        (10, 25, ("BUY", 15)),
        (25, 10, ("SELL", 15)),
        (0, -40, ("SELL", 40)),  # a sale out of the holdings asked for by its size
        (-40, -50, ("SELL", 10)),
    ],
)
def test_every_other_size_goes_as_before(account, held, size, order):
    world = account(held)
    action = "BUY" if size > held else "SELL"
    code, body = world.tv_smart_exit(SHARE, "10", action, str(size))
    assert (code, _sent(world)) == (200, [order]), body


@pytest.mark.parametrize(
    ("exchange", "symbol", "product", "held", "size", "order"),
    [
        ("NSE", "SBIN", "MIS", -40, 0, ("BUY", 40)),
        ("NSE", "SBIN", "MIS", -40, 10, ("BUY", 50)),
        ("NFO", "BANKNIFTY27OCT2657500PE", "NRML", -35, 35, ("BUY", 70)),
    ],
)
def test_a_real_short_is_bought_back_as_before(
    monkeypatch, exchange, symbol, product, held, size, order
):
    world = install(monkeypatch, Broker({symbol: held}, 0.0))
    world.broker.base_day[symbol] = (0, -held)
    code, body = world.tv_smart_exit(symbol, "10", "BUY", str(size))
    assert (code, _sent(world)) == (200, [order]), body


@pytest.mark.parametrize("size", ["0", "10"])
def test_a_smart_order_keeps_the_two_guards_that_stand_on_it(account, monkeypatch, size):
    """The lines before ``place_smartorder_api`` belong to it: a helper written between them and it
    took them away, and an unread position was "an internal error" for a day on a branch."""
    import broker.upstox.api.order_api as upstox
    from sudarshan.guard import gate
    from utils.position_read import position_read_failed_message

    world = account(0 if size == "10" else 10)
    handed = []
    real = upstox.place_order_api

    def place(data, auth):
        handed.append(gate._HANDED_ORDERS.get() is not gate._NO_SCOPE)
        return real(data, auth)

    monkeypatch.setattr(upstox, "place_order_api", place)
    assert world.tv_smart_exit(SHARE, "10", "BUY", size)[0] == 200 and handed == [True]
    monkeypatch.setattr(upstox, "get_positions", lambda auth: {"status": "error"})
    upstox._POSITION_BOOK.invalidate("token")
    _code, body = world.tv_smart_exit(SHARE, "10", "BUY", size)
    assert (body["message"], handed) == (position_read_failed_message("upstox"), [True])


# ---- the sandbox, by the same rule ----------------------------------------------------------------


@pytest.fixture
def sandbox(monkeypatch):
    import services.sandbox_service as service
    from sandbox.order_manager import OrderManager
    from sandbox.position_manager import PositionManager

    placed: list[tuple[str, int]] = []
    held: list[dict] = []

    class Holding(PositionManager):
        def get_open_positions(self, update_mtm=True):
            return True, {"status": "success", "data": [dict(row) for row in held]}, 200

    def place(self, data):
        placed.append((data["action"], data["quantity"]))
        return True, {"status": "success", "orderid": "S1", "mode": "analyze"}, 200

    monkeypatch.setattr(service, "get_user_id_from_apikey", lambda key: "owner")
    monkeypatch.setattr(service, "PositionManager", Holding)
    monkeypatch.setattr(OrderManager, "place_order", place)

    def to(quantity: int, size: int, product: str = "CNC", asked: str = "0"):
        held[:] = [{"symbol": SHARE, "exchange": "NSE", "product": product, "quantity": quantity}]
        order = {"symbol": SHARE, "exchange": "NSE", "product": product, "action": "BUY",
                 "pricetype": "MARKET", "quantity": asked, "position_size": str(size)}  # fmt: skip
        ok, answer, code = service.sandbox_place_smart_order(order, "key", {})
        return ok, answer.get("message"), code, list(placed)

    return to


def test_defect_the_sandbox_follows_live(sandbox):
    """DEFECT: BUY 40 for an exit, BUY 50 for a long of 10."""
    ok, _said, code, placed = sandbox(-40, 0)
    assert (ok, code, placed) == (True, 200, [])
    assert sandbox(-40, 0, asked="10") == (True, NOTHING_OPEN, 200, [])
    assert sandbox(-40, 10) == (False, NOT_SENT, 424, [])
    assert sandbox(-40, 10, "MIS")[3] == [("BUY", 50)]  # a real short, as before


def test_defect_flow_s_close_of_them_in_the_sandbox_sends_nothing(monkeypatch):
    """DEFECT (F2): BUY 40, and "Position close order placed"."""
    from types import SimpleNamespace

    import sandbox.position_manager as manager
    from sandbox.order_manager import OrderManager

    sent = []
    monkeypatch.setattr(
        OrderManager, "place_order", lambda self, data: sent.append(data) or (True, {}, 200)
    )
    row = SimpleNamespace(quantity=-40)
    found = SimpleNamespace(populate_existing=lambda: SimpleNamespace(first=lambda: row))
    query = SimpleNamespace(filter_by=lambda **_: found)
    monkeypatch.setattr(manager, "SandboxPositions", SimpleNamespace(query=query))
    close = manager.PositionManager("owner").close_position
    assert close(SHARE, "NSE", "CNC")[1]["message"] == f"No open position found for {SHARE}"
    assert sent == []
    close(SHARE, "NSE", "MIS")  # a real short, as before
    assert [(order["action"], order["quantity"]) for order in sent] == [("BUY", 40)]


# ---- who else reads what is held --------------------------------------------------------------------


def test_the_automation_reads_nothing_held(monkeypatch):
    """It is asked when an earlier alert's answer was not recorded: "ORB holds short 40"."""
    import broker.upstox.api.order_api as upstox
    from sudarshan.automation.desk import Desk

    monkeypatch.setattr(Desk, "broker_session", lambda self, key: ("token", "upstox"))
    monkeypatch.setattr(upstox, "_position_rows", lambda *a: [])
    monkeypatch.setattr(upstox, "_read_order_rows", lambda *a: [])
    held = {"D": -40, "I": -10}
    monkeypatch.setattr(upstox, "_held_products", lambda *a: held)
    read = lambda product: Desk().held_quantity("NSE", SHARE, product, "k", False)  # noqa: E731
    assert (read("CNC"), read("NRML"), read("MIS")) == (0, 0, -10)
    assert Desk().sold_out_today("NSE", SHARE, "k", False) is True
    held["D"] = 10
    assert read("CNC") == 10 and Desk().sold_out_today("NSE", SHARE, "k", False) is False


def test_the_assistant_s_tools_neither_buy_them_back_nor_measure_from_them(monkeypatch):
    from types import SimpleNamespace

    import services.agent.tools.orders as tools

    monkeypatch.setitem(
        __import__("sys").modules, "services.place_smart_order_service",
        SimpleNamespace(place_smart_order=lambda **k: pytest.fail("no order")),
    )  # fmt: skip
    kit = SimpleNamespace(_open_position_quantity=lambda *a: -40, strategy="s", api_key="k")
    for analyze, product in ((True, "CNC"), (False, "CNC"), (False, "NRML")):
        kit._analyzer_mode = lambda analyze=analyze: analyze
        kit._only_sold = lambda *a: tools.OrdersToolkit._only_sold(kit, *a)
        said = tools.OrdersToolkit._square_off(kit, SHARE, "NSE", product)
        assert isinstance(said, tools._NothingToClose)
