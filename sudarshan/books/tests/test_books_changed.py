"""Upstox's stream says that a book changed (D27), and the orders stay exactly as they were.

The stream of the order updates is asked for its holding, position and GTT messages too. They reach
the screens as one word, the book's name; no figure of theirs goes anywhere; and nothing about them,
their refusal included, may cost an order update. Upstox is a stand-in here; nothing leaves the
machine and nothing sleeps.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

import extensions
import websocket_proxy.order_adapter as base
from broker.upstox.streaming import upstox_order_adapter as up
from sudarshan.books import book_changed as bc

POSITION = {
    "update_type": "position", "instrument_token": "NSE_FO|35003", "product": "I", "quantity": 65,
    "buy_value": 7800.0, "sell_value": 0.0, "average_price": 120.0, "last_price": 121.0,
    "pnl": 65.0, "unrealised": 65.0, "value": 7865.0,
}  # fmt: skip
HOLDING = {"update_type": "holding", "isin": "INE000A00001", "quantity": 10, "t1_quantity": 2,
           "average_price": 100.0, "last_price": 101.0}  # fmt: skip
GTT = {"update_type": "gtt_order", "gtt_order_id": "GTT-1", "instrument_token": "NSE_EQ|1",
       "rules": [{"strategy": "ENTRY", "status": "PENDING", "trigger_price": 99.0}]}  # fmt: skip


@pytest.fixture
def screens(monkeypatch):
    """What the owner's screens are told, with a memory of its own for each test."""
    said: list[tuple[str, dict]] = []
    monkeypatch.setattr(extensions, "emit_from_any_thread", lambda e, d, **_: said.append((e, d)))
    monkeypatch.setattr(bc, "_told", bc.Told(lambda: 0.0))
    return said


def adapter() -> up.UpstoxOrderUpdateAdapter:
    return up.UpstoxOrderUpdateAdapter(user_id="u", access_token="t")


# ---- the word -------------------------------------------------------------------------------------
def test_each_message_is_one_word_and_no_figure(screens, monkeypatch):
    published = []
    monkeypatch.setattr(base.bus, "publish", published.append)
    stream = adapter()
    for frame in (POSITION, HOLDING, GTT):
        assert stream.normalize(json.dumps(frame)) is None
    assert screens == [
        ("book_changed", {"book": name}) for name in ("positions", "holdings", "gtt")
    ]
    stream._handle_message(json.dumps({**POSITION, "quantity": 0}))
    assert published == []  # an order event is never made of one


def test_a_repeat_or_a_new_price_is_not_a_change_and_a_trade_is(screens):
    told = bc.Told(lambda: 0.0)
    assert told.changed(POSITION) == "positions" and told.changed(dict(POSITION)) is None
    moved = {**POSITION, "last_price": 130.0, "pnl": 650.0, "unrealised": 650.0, "value": 8450.0,
             "last_update_time": "x"}  # fmt: skip
    assert told.changed(moved) is None
    assert told.changed({**moved, "quantity": 130, "buy_value": 16250.0}) == "positions"
    assert told.changed({**moved, "product": "D"}) == "positions"  # another row of the book
    fired = {**GTT, "rules": [{**GTT["rules"][0], "status": "TRIGGERED"}]}
    assert (told.changed(GTT), told.changed(GTT), told.changed(fired)) == ("gtt", None, "gtt")
    assert told.changed({**HOLDING}) == "holdings"
    assert told.changed({**HOLDING, "t1_quantity": 0, "quantity": 12}) == "holdings"


@pytest.mark.parametrize("kind", [None, "order", "trade", "", 7, ["position"]])
def test_no_other_message_is_a_changed_book(screens, kind):
    assert bc.Told().changed({**POSITION, "update_type": kind}) is None


def test_a_flood_is_slowed_down_and_never_stops_the_other_books():
    now = [0.0]
    told = bc.Told(lambda: now[0])
    frames = ({**POSITION, "quantity": n} for n in range(1000))
    first = [told.changed(next(frames)) for _ in range(bc.BURST + 5)]
    assert first == ["positions"] * bc.BURST + [None] * 5
    assert told.changed(HOLDING) == "holdings"
    passed = 0
    for _ in range(600):  # one a second for ten minutes
        now[0] += 1.0
        passed += told.changed(next(frames)) is not None
    assert passed in (9, 10)  # one a minute (REFILL_S), whatever the clock rounds


def test_what_is_remembered_is_bounded():
    told = bc.Told(lambda: 0.0)
    for n in range(5000):
        told.changed({**POSITION, "instrument_token": f"NSE_FO|{n}"})
    assert len(told._last) <= bc._KEPT


def test_a_screen_that_cannot_be_told_never_reaches_the_stream(monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("no server")

    monkeypatch.setattr(extensions, "emit_from_any_thread", broken)
    monkeypatch.setattr(bc, "_told", bc.Told())
    assert adapter().normalize(json.dumps(POSITION)) is None


# ---- the orders ------------------------------------------------------------------------------------
ORDER = {
    "order_id": "251020000301196", "trading_symbol": "NIFTY25NOV2625000CE", "exchange": "NFO",
    "transaction_type": "BUY", "quantity": 65, "price": 120.5, "trigger_price": 0,
    "order_type": "LIMIT", "product": "I", "status": "complete", "filled_quantity": 65,
    "pending_quantity": 0, "average_price": 120.25,
}  # fmt: skip
FIELDS = {
    "orderid": "251020000301196", "symbol": "NIFTY25NOV2625000CE", "exchange": "NFO",
    "action": "BUY", "quantity": 65, "price": 120.5, "trigger_price": 0.0, "pricetype": "LIMIT",
    "product": "MIS", "order_status": "complete", "filled_quantity": 65, "pending_quantity": 0,
    "average_price": 120.25, "rejection_reason": "",
}  # fmt: skip


@pytest.mark.parametrize("kind", [{"update_type": "order"}, {}, {"update_type": None}])
def test_an_order_message_gives_what_it_gave_and_says_nothing_of_a_book(screens, monkeypatch, kind):
    """The fields are written out by hand from the adapter of v0.30.2."""
    assert adapter().normalize(json.dumps({**kind, **ORDER})) == FIELDS
    published = []
    monkeypatch.setattr(base.bus, "publish", published.append)
    adapter()._handle_message(json.dumps({**kind, **ORDER}))
    (event,) = published
    assert {name: getattr(event, name) for name in FIELDS} == FIELDS
    assert (event.mode, event.broker) == ("live", "upstox") and screens == []


# ---- the longer list, and the way back ----------------------------------------------------------------
class Client:
    """Upstox's authorize endpoint: what it answers for each list, and what it was asked."""

    def __init__(self, wide, narrow=200):
        self.answers = {up._WIDE_TYPES: wide, "order": narrow}
        self.asked: list[str] = []

    def get(self, url, *, params, headers, **more):
        assert url == up.UPSTOX_PORTFOLIO_AUTH_URL and headers["Authorization"] == "Bearer t"
        types = params["update_types"]
        self.asked.append(types)
        answer = self.answers[types]
        if isinstance(answer, Exception):
            raise answer
        body = {"data": {"authorized_redirect_uri": f"wss://stream.test/{types}"}}
        request = httpx.Request("GET", url)
        return httpx.Response(answer, json=body if answer == 200 else {}, request=request)


WIDE, NARROW = f"wss://stream.test/{up._WIDE_TYPES}", "wss://stream.test/order"


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(at=1000.0)
    monkeypatch.setattr(up, "time", SimpleNamespace(monotonic=lambda: now.at))
    return now


def serve(monkeypatch, wide, narrow=200) -> Client:
    client = Client(wide, narrow)
    monkeypatch.setattr(up, "get_httpx_client", lambda: client)
    return client


def test_the_list_names_the_four_kinds_and_orders_first():
    assert up._WIDE_TYPES == "order,holding,position,gtt_order"
    assert up.UPSTOX_PORTFOLIO_DIRECT_WS_URL.endswith("?update_types=order")


def sockets(monkeypatch, clock, many: int, lives) -> list[str]:
    """The stream's own loop over ``many`` sockets, on one clock: ``lives(n)`` is how long the n-th
    lives, and the waits between them pass on the same clock. The addresses it opened."""
    opened: list[str] = []
    stream = adapter()

    class App:
        def __init__(self, url, **_):
            self.url = url

        def run_forever(self, **_):
            opened.append(self.url)
            clock.at += lives(len(opened))
            if len(opened) == many:
                stream._generation += 1  # as disconnect() ends the loop

        def close(self):
            pass

    def sleep(seconds):
        clock.at += seconds

    monkeypatch.setattr(base.websocket, "WebSocketApp", App)
    monkeypatch.setattr(base, "time", SimpleNamespace(sleep=sleep))
    stream._running = True
    stream._run_forever()
    return opened


def test_the_longer_list_is_asked_for_first_and_again_after_a_socket_that_lasted(
    monkeypatch, clock
):
    client = serve(monkeypatch, 200)
    assert sockets(monkeypatch, clock, 9, lambda n: up._WIDE_LASTS_S) == [WIDE] * 9
    assert client.asked == [up._WIDE_TYPES] * 9


def test_the_wait_before_a_reconnect_is_not_the_life_of_the_socket(monkeypatch, clock):
    """After a few reconnects the base class waits a minute before the next. Counted as the
    socket's life, a longer list that Upstox closed at once was asked for again each minute, and
    no order update came in between."""
    serve(monkeypatch, 200)
    opened = sockets(monkeypatch, clock, 12, lambda n: 600.0 if n <= 7 else 0.5)
    assert opened == [WIDE] * 8 + [NARROW] * 4


@pytest.mark.parametrize("status", [400, 403, 404, 422])
def test_a_refused_list_is_followed_by_orders_alone_until_the_next_login(
    monkeypatch, clock, status
):
    client, stream = serve(monkeypatch, status), adapter()
    assert [stream.get_ws_url() for _ in range(3)] == [NARROW] * 3
    assert client.asked == [up._WIDE_TYPES, "order", "order", "order"]
    assert adapter().get_ws_url() == NARROW and client.asked[-2] == up._WIDE_TYPES  # a new login


@pytest.mark.parametrize("fault", [500, 429, httpx.ReadTimeout("slow"), httpx.ConnectError("x")])
def test_a_fault_is_tried_three_times_and_orders_come_each_time(monkeypatch, clock, fault):
    client, stream = serve(monkeypatch, fault), adapter()
    assert [stream.get_ws_url() for _ in range(5)] == [NARROW] * 5
    assert client.asked.count(up._WIDE_TYPES) == 3 and client.asked.count("order") == 5


def test_a_dead_token_ends_as_it_did(monkeypatch, clock):
    client, stream = serve(monkeypatch, 401, 401), adapter()
    assert stream.get_ws_url() == up.UPSTOX_PORTFOLIO_DIRECT_WS_URL
    assert client.asked == [up._WIDE_TYPES, "order"]


def test_a_socket_that_did_not_last_goes_back_to_orders_alone(monkeypatch, clock):
    client = serve(monkeypatch, 200)
    assert sockets(monkeypatch, clock, 9, lambda n: 1.5) == [WIDE] + [NARROW] * 8
    assert client.asked.count(up._WIDE_TYPES) == 1


class Door:
    """websocket-client's app: refuses at the door with the status given for the URL, once each."""

    def __init__(self, monkeypatch, status):
        self.opened: list[str] = []
        door = self

        class App:
            def __init__(self, url, header=None, on_error=None, **_):
                self.url, self.on_error = url, on_error

            def run_forever(self, **_):
                door.opened.append(self.url)
                error = Exception(f"Handshake status {status[self.url]}")
                error.status_code = status[self.url]
                self.on_error(self, error)

            def close(self):
                pass

        monkeypatch.setattr(base.websocket, "WebSocketApp", App)
        monkeypatch.setattr(base, "time", SimpleNamespace(sleep=lambda _s: None))


def test_a_refusal_at_the_door_of_the_longer_stream_does_not_end_the_order_updates(
    monkeypatch, clock
):
    """The base class stands down on a 401 or 403 until the next login. That is for the stream of
    orders to say, never for the longer one."""
    serve(monkeypatch, 200)
    door, stream = Door(monkeypatch, {WIDE: 403, NARROW: 401}), adapter()
    stream._running = True
    stream._run_forever()
    assert door.opened == [WIDE, NARROW]  # and then, as before, it waits for the next login
    assert stream._auth_rejected and not stream._running
