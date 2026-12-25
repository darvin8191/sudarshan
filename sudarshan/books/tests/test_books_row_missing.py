"""A contract Upstox's positions do not list is not sized from today's orders for ever (v0.27.0).

The order book holds today's orders only. With 65 BANKNIFTY PE carried from yesterday as NRML,
the 65 sold today and the contract's positions row missing (Upstox can answer the positions with
success and no row of it), today's orders alone say "short 65": Exit all bought 65, and so opened
a position while it closed everything; one Exit and TradingView's size-0 exit did the same.

Through the real Upstox module and the app's own routes over the simulated Upstox
(books_upstox_world): no order reaches anything but the fake, and the sandbox is not involved
(its positions table is its own book, carried quantities included, and no row there is flat).

The rule (``sudarshan.books.fills.row_overdue``): with no row of the contract in any product, its
fills size it only while every one of them is at most ``fills.SHOWS_WITHIN_S`` old, the time
Upstox may take to list a trade. Older than that, nothing is sent and the answer names the
contract and says to look at the Upstox app. Every test that sends nothing here sent an order on
the code before it.
"""

from __future__ import annotations

import time

import pytest
from books_upstox_world import INSTRUMENTS, Broker, install

from sudarshan.books import exit_guard, fills

X = "NIFTY27OCT2625900CE"  # MIS
Y = "BANKNIFTY27OCT2657500PE"  # NRML
SHARE = "SBIN"  # MIS, on NSE
Y_PLACE = ("NFO", Y, "NRML")
AN_HOUR = 3600.0


def _sent(broker, symbol):
    return [(o["side"], o["qty"]) for o in broker.orders if o["symbol"] == symbol]


def _carried_and_sold_today(monkeypatch, ago, listed=None):
    """65 of Y carried from yesterday and sold ``ago`` seconds ago: the order book has the sale,
    the positions have no row of Y. ``listed``: what the positions do list, of other contracts."""
    world = install(monkeypatch, Broker(dict(listed or {}), 0.0))
    world.broker.filled_ago = ago
    world.broker.fills.append((time.monotonic(), Y, -65))
    return world


@pytest.mark.parametrize("exit_all", ["app_exit_all", "api_exit_all"])
def test_exit_all_buys_nothing_for_a_contract_sold_today_whose_row_is_missing(
    monkeypatch, exit_all
):
    world = _carried_and_sold_today(monkeypatch, AN_HOUR)
    code, body = getattr(world, exit_all)()
    assert world.broker.orders == [], "Exit all opened a position while closing everything"
    assert (code, body["status"]) == (409, "error"), body
    said = exit_guard.row_missing(Y_PLACE, "exit_all")
    assert said in body["message"]
    assert "BANKNIFTY" in said and "Upstox app" in said and "Exit all sent nothing" in said
    assert [(p["symbol"], p["outcome"], p["reason"]) for p in body["positions"]] == [
        (Y, "not_sent", said)
    ]


def test_exit_all_still_closes_what_the_rows_list_and_names_the_one_they_do_not(monkeypatch):
    world = _carried_and_sold_today(monkeypatch, AN_HOUR, listed={X: 65})
    code, body = world.app_exit_all()
    assert _sent(world.broker, X) == [("SELL", 65)] and _sent(world.broker, Y) == []
    assert code == 409 and exit_guard.row_missing(Y_PLACE, "exit_all") in body["message"]
    assert {p["symbol"]: p["outcome"] for p in body["positions"]} == {X: "sent", Y: "not_sent"}


def test_one_exit_and_a_size_0_alert_send_nothing_for_it_either(monkeypatch):
    world = _carried_and_sold_today(monkeypatch, AN_HOUR)
    code, body = world.phone_exit(Y)
    assert world.broker.orders == [] and code == 424, body
    assert body["message"] == exit_guard.row_missing(Y_PLACE)
    code, body = world.tv_smart_exit(Y, quantity="65", action="BUY")
    assert world.broker.orders == [] and code == 424, body
    assert body["message"] == exit_guard.row_missing(Y_PLACE)


def test_a_reversal_alert_over_it_is_not_sent(monkeypatch):
    """A TradingView order to +65 that arrives marked as an Automation add is sized from the
    fills: "short 65" would have made it buy 130."""
    from sudarshan.books import add_sizing

    world = _carried_and_sold_today(monkeypatch, AN_HOUR)
    with add_sizing.sized_from_fills():
        code, body = world.tv_smart_exit(Y, quantity="65", action="BUY", position_size="65")
    assert world.broker.orders == [] and code == 424, body
    assert body["message"] == exit_guard.row_missing(Y_PLACE, "order")
    assert "this order was not sent" in body["message"]


def test_a_position_opened_a_moment_ago_is_still_closed_at_once(monkeypatch):
    """The reason the fills are read at all: bought a second ago, not listed yet."""
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.fills.append((time.monotonic(), Y, 65))
    code, body = world.phone_exit(Y)
    assert code == 200 and _sent(world.broker, Y) == [("SELL", 65)], body
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.fills.append((time.monotonic(), Y, 65))
    code, body = world.app_exit_all()
    assert (code, body["status"]) == (200, "success") and _sent(world.broker, Y) == [("SELL", 65)]


def test_the_fills_size_it_up_to_the_time_upstox_may_take_and_not_a_second_longer(monkeypatch):
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.filled_ago = fills.SHOWS_WITHIN_S - 30
    world.broker.fills.append((time.monotonic(), Y, 65))
    assert world.app_exit_all()[0] == 200 and _sent(world.broker, Y) == [("SELL", 65)]
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.filled_ago = fills.SHOWS_WITHIN_S + 30
    world.broker.fills.append((time.monotonic(), Y, 65))
    assert world.app_exit_all()[0] == 409 and world.broker.orders == []


def test_bought_and_sold_today_with_no_row_is_named_not_called_closed(monkeypatch):
    """The fills net to nothing, and what was carried is in no book: "No Open Positions Found"
    over it would be a success nobody can vouch for."""
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.filled_ago = AN_HOUR
    world.broker.fills.append((time.monotonic(), Y, 65))
    world.broker.fills.append((time.monotonic(), Y, -65))
    code, body = world.app_exit_all()
    assert world.broker.orders == [] and code == 409
    assert exit_guard.row_missing(Y_PLACE, "exit_all") in body["message"]


def _bought_and_sold_again_today(monkeypatch, ago=AN_HOUR):
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.filled_ago = ago
    world.broker.fills.append((time.monotonic(), Y, 65))
    world.broker.fills.append((time.monotonic(), Y, -65))
    return world


def test_an_entry_goes_for_a_contract_bought_and_sold_again_today_that_no_row_lists(monkeypatch):
    """The review's suspicion: if Upstox drops the row of a contract closed earlier today, the
    missing-row rule refused every later Automation entry of it for the day. Its fills come to
    nothing, so the entry is sized from flat, as a smart order sized from the rows alone is."""
    from sudarshan.books import add_sizing

    world = _bought_and_sold_again_today(monkeypatch)
    with add_sizing.sized_from_fills():
        code, body = world.tv_smart_exit(Y, quantity="65", action="BUY", position_size="65")
    assert code == 200 and body.get("orderid"), body
    assert _sent(world.broker, Y) == [("BUY", 65)]


def test_nothing_that_closes_is_sized_that_way(monkeypatch):
    """Control: the same books, and an Exit, a size-0 alert and Exit all still send nothing
    (what was carried is in no book, and an exit sized on a guess opens a position)."""
    world = _bought_and_sold_again_today(monkeypatch)
    code, body = world.phone_exit(Y)
    assert code == 424 and body["message"] == exit_guard.row_missing(Y_PLACE)
    code, body = world.tv_smart_exit(Y, quantity="65", action="SELL")
    assert code == 424 and body["message"] == exit_guard.row_missing(Y_PLACE)
    assert world.app_exit_all()[0] == 409 and world.broker.orders == []


Z = {"instrument_token": "T", "exchange": "NFO", "product": "D", "status": "complete"}


@pytest.mark.parametrize(
    ("orders", "positions", "closed_out"),
    [
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 65},
          {**Z, "transaction_type": "SELL", "filled_quantity": 65}], [], True),
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 130},
          {**Z, "transaction_type": "SELL", "filled_quantity": 65},
          {**Z, "transaction_type": "SELL", "filled_quantity": 65}], [], True),
        # sold what was carried: the fills do not come to nothing
        ([{**Z, "transaction_type": "SELL", "filled_quantity": 65}], [], False),
        # nothing traded: nothing was closed out, and the plain rule already sizes it
        ([], [], False),
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 0, "status": "rejected"}], [], False),
        # a fill that is not told is not a fill of nothing
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 65},
          {**Z, "transaction_type": "SELL", "filled_quantity": None}], [], False),
        # bought in one product and sold in another: neither is closed out
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 65, "product": "I"},
          {**Z, "transaction_type": "SELL", "filled_quantity": 65}], [], False),
        # a row lists it: the row tells what is held, this rule is not asked
        ([{**Z, "transaction_type": "BUY", "filled_quantity": 65},
          {**Z, "transaction_type": "SELL", "filled_quantity": 65}],
         [{"instrument_token": "T", "product": "D", "quantity": 0}], False),
        (None, [], False),
    ],
)  # fmt: skip
def test_closed_out_today_is_true_only_for_fills_that_come_to_nothing(
    orders, positions, closed_out
):
    assert fills.closed_out_today(positions, orders, "T") is closed_out


def test_an_exit_is_never_refused_where_the_rows_tell_what_is_held(monkeypatch):
    """A listed row, however old its fills: sized as before, from the row and the fills."""
    world = install(monkeypatch, Broker({Y: 65}, 0.0))
    world.broker.filled_ago = AN_HOUR
    world.broker.base_day[Y] = (65, 0)
    code, body = world.phone_exit(Y)
    assert code == 200 and _sent(world.broker, Y) == [("SELL", 65)], body


def test_a_share_on_nse_is_sized_from_its_fills_whatever_their_age(monkeypatch):
    """Nothing is carried as a position on NSE or BSE (an intraday one is closed by the evening,
    a delivery one becomes a holding), so today's fills are all there is to it."""
    assert INSTRUMENTS[SHARE][1] == "NSE"
    world = install(monkeypatch, Broker({}, 0.0))
    world.broker.filled_ago = AN_HOUR
    world.broker.fills.append((time.monotonic(), SHARE, 100))
    code, body = world.app_exit_all()
    assert (code, body["status"]) == (200, "success"), body
    assert _sent(world.broker, SHARE) == [("SELL", 100)]


def test_the_kill_switch_counts_it_among_the_positions_left_with_nothing_watching():
    said = exit_guard.row_missing(Y_PLACE, "exit_all")
    assert exit_guard.left_unlisted(Y_PLACE, said)
    assert not exit_guard.left_unlisted(Y_PLACE, exit_guard.row_missing(Y_PLACE))


def test_the_sentences_name_the_contract_and_the_upstox_app():
    for sender, done in (
        ("exit", "sent no exit"),
        ("exit_all", "Exit all sent nothing for it"),
        ("order", "this order was not sent"),
    ):
        said = exit_guard.row_missing(Y_PLACE, sender)
        assert said.startswith("BANKNIFTY 57500 PE") and done in said, said
        assert said.endswith(
            "Look at Positions in the Upstox app, and close it there if it is still held."
        )
