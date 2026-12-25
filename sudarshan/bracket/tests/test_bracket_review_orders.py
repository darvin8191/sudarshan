"""What showed only where two pieces meet (the review of v0.27.0's way to an order, M5.20).

Each test fails on the code before its fix: his own stop was cancelled for an exit that an
earlier order's hold then refused; an Exit half queued in Semi-Auto held the position against
every exit, the server's stop included. Nothing here reaches a network.
"""

# ruff: noqa: F811 - the fixtures are imported

from __future__ import annotations

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from sudarshan.books import exit_guard, surface_exits
from sudarshan.bracket import contract as c
from sudarshan.bracket import sender
from sudarshan.bracket.tests.bracket_account import CE, account, ask_exit  # noqa: F401

POSITION = ("NFO", CE, "MIS")


def sells(broker) -> list[int]:
    return [order["qty"] for order in broker.orders if order["side"] == "SELL"]


# ---- L21: nothing of his is cancelled for an exit that is known not to go ------------------------
@pytest.mark.parametrize("noted_by", ["a leg of a set", "an exit Upstox has not ended"])
def test_l21_his_stop_is_not_cancelled_while_an_earlier_order_holds_the_exit(account, noted_by):
    """65 held, his stop rests at Upstox, the server keeps the target. An earlier order of the
    position is held (its order still works). The server's level is reached: the exit is refused
    for the hold, so his stop must still rest. Before: the stop was cancelled, then nothing sent."""
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    side = "BUY" if noted_by == "a leg of a set" else "SELL"
    earlier = broker.rests(side, 65, "LIMIT", price=70.0 if side == "BUY" else 400.0, by="strategy")
    exit_guard.EXITS.placed(c.LIVE, POSITION, (earlier,), side)
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.BUSY and answer["cancelled"] == "", answer
    assert broker.cancels == [] and sells(broker) == []
    assert stop in [order["id"] for order in broker.working], "his stop still rests"
    # The earlier order ends: now the exit may go, so his stop is cancelled and the exit sent.
    broker.rows[earlier]["status"] = "cancelled"
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.SENT, answer
    assert broker.cancels == [stop] and sells(broker) == [65]
    assert answer["cancelled"] == "Your SELL stop for 65 (trigger ₹88.00)"


def test_l21_a_hold_noted_while_his_orders_are_judged_still_spares_them(account, monkeypatch):
    """The moment between the hold's answer and the cancel: who placed each order is read in
    between (OpenAlgo's log, Upstox's GTT book), and that can take seconds. A hold found after
    it keeps the cancel back as one found before it does."""
    from sudarshan.bracket import own_orders

    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    earlier = broker.rests("SELL", 65, "LIMIT", price=400.0, by="strategy")
    real = own_orders.live_his

    def judged(*args, **kwargs):
        his = real(*args, **kwargs)
        exit_guard.EXITS.placed(c.LIVE, POSITION, (earlier,))
        return his

    monkeypatch.setattr(own_orders, "live_his", judged)
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.BUSY and broker.cancels == [] and sells(broker) == []
    assert stop in [order["id"] for order in broker.working]


def test_l21_his_stop_stays_when_an_order_not_his_is_already_the_exit(account):
    """A strategy's limit at 130 for all 65 is reached with the server's target (L7): that order
    is the exit and the server sends nothing. His stop was cancelled for it all the same."""
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    broker.rests("SELL", 65, "LIMIT", price=130.0, by="strategy")
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.OWN_ORDER and answer["cancelled"] == "", answer
    assert broker.cancels == [] and sells(broker) == []
    assert stop in [order["id"] for order in broker.working]


def test_l21_the_hold_the_reader_found_is_the_one_the_exit_answers_with(account, monkeypatch):
    """One hold, judged once: a hold that the reader took for open and that would read as over
    a moment later (its 150 s) must not let the exit go beside the stop that was spared."""
    broker = account(65)
    broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    exit_guard.EXITS.placed(c.LIVE, POSITION, ("NOT-IN-THE-BOOK",))
    real, asked = exit_guard.EXITS.hold_verdict, []

    def verdict(book, position, statuses, order=False):
        asked.append(1)
        if len(asked) > 1:  # the hold's time ran out between the reader's question and the send
            monkeypatch.setattr(exit_guard, "EXIT_HOLD_UNCONFIRMED_S", -1.0)
        return real(book, position, statuses, order)

    monkeypatch.setattr(exit_guard.EXITS, "hold_verdict", verdict)
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.BUSY and broker.cancels == [] and sells(broker) == []


# ---- M6: an Exit half queued for approval holds nothing ------------------------------------------
def _half_exit_by_api_key(monkeypatch, quantity):
    """blueprints/scalping._reducing_exit's own calls: place_order by api key alone (so the order
    mode's door is asked), under exit_once with the books' reader."""
    from database.order_mode import OrderMode
    from services import order_router_service as router
    from services.place_order_service import place_order

    queued = []

    def queue(api_key, order, api_type):
        queued.append(order)
        return True, {"status": "success", "message": "Order queued for approval in Action Center",
                      "mode": "semi_auto", "pending_order_id": 7}, 200  # fmt: skip

    monkeypatch.setattr(router, "order_mode_for_api_key", lambda key: OrderMode.SEMI_AUTO)
    monkeypatch.setattr(router, "queue_order", queue)
    order = {"strategy": "Scalping", "symbol": CE, "exchange": "NFO", "action": "SELL",
             "pricetype": "MARKET", "product": "MIS", "quantity": quantity}  # fmt: skip
    answer = surface_exits.exit_once(
        c.LIVE, *POSITION, lambda: place_order(order_data=order, api_key="KEY"),
        side="SELL", quantity=quantity,
        read_book=surface_exits.book_reader("KEY", "token", "upstox"),
        resize=lambda held: order.__setitem__("quantity", held),
    )  # fmt: skip
    return answer, queued


def test_m6_a_close_queued_in_semi_auto_holds_nothing_and_the_servers_stop_goes(
    account, monkeypatch
):
    """Semi-Auto, Live, 130 held, the server keeps a stop. A close sent by api key is queued in
    the Action Center: nothing went to Upstox. Before, the queued answer (success, no order) was
    noted as a close that may have gone, and Exit, Exit all and the server's stop were refused
    for 150 s and longer."""
    broker = account(130)
    answer, queued = _half_exit_by_api_key(monkeypatch, 65)
    assert queued and broker.orders == [], "the close only waits for a tap"
    assert surface_exits.queued(answer) and answer[0] is True
    assert exit_guard.EXITS.placed_lately(c.LIVE) == set()
    assert exit_guard.EXITS.hold_verdict(c.LIVE, POSITION, None) is None
    stop = ask_exit(quantity=130, price=80.0)
    assert stop["outcome"] == c.SENT and sells(broker) == [130], stop


# ---- the memory of a refusal is each reader's own ------------------------------------------------
def test_l7_a_scalping_close_is_never_answered_with_the_server_watchs_refusal(account):
    """The server watch's reader counts an order that is not his to cancel and is already the
    exit (L7) and refuses beside it; its refusal was kept for 2 s by position and side, and a
    scalping close in that time was answered from it without a read of its own."""
    broker = account(65)
    broker.rests("SELL", 65, "LIMIT", price=130.0, by="strategy")
    assert ask_exit(quantity=65, price=132.0)["outcome"] == c.OWN_ORDER
    reads = broker.order_book_reads
    sent = []

    def send():
        sent.append(1)
        return True, {"status": "success", "orderid": "S1"}, 200

    answer = surface_exits.exit_once(
        c.LIVE, *POSITION, send, side="SELL", quantity=65,
        read_book=surface_exits.book_reader("KEY", "token", "upstox"), resize=lambda held: None,
    )  # fmt: skip
    assert broker.order_book_reads > reads, "it read the books itself"
    assert answer[0] is True and sent == [1], "a resting limit does not hold a scalping close"
    # And the watch is not answered from the scalping surface's memory either.
    key = surface_exits._refusal_key(c.LIVE, POSITION, "SELL")
    assert key != surface_exits._refusal_key(c.LIVE, POSITION, "SELL", sender.STRATEGY)
