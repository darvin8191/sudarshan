"""The review of 25 Dec on OpenAlgo's side (README.md's rows L7, L15 to L20, P7, R10): the real
sender, exit guard, cancel service and Upstox module over the simulated account. Each test fails on
the code it reviewed. Nothing here reaches a network."""

# ruff: noqa: F811 - the fixture ``account`` is imported

from __future__ import annotations

import threading

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from sudarshan.books import exit_guard, leftover_cancel, order_flags, surface_exits
from sudarshan.books import leftover_rule as rule
from sudarshan.bracket import contract as c
from sudarshan.bracket import own_orders, sender
from sudarshan.bracket.tests.bracket_account import (
    CE,
    account,  # noqa: F401 - the fixture
    ask_exit,
    look,
)

STOP = "Your SELL stop for 65 (trigger ₹88.00)"


def sells(broker) -> list[int]:
    """The quantity of every order the server sent."""
    return [order["qty"] for order in broker.orders]


# ---- an order that is not his to cancel ------------------------------------------------------------
def test_l7_an_order_that_closes_a_part_holds_back_only_that_part(account):
    """65 held. A stop-limit for 20, placed by nobody the server can name, has triggered and rests
    unfilled after a gap. The server's stop for the whole position is reached: 45 were covered by
    no order, and nothing was sent."""
    broker = account(65)
    broker.rests("SELL", 20, "SL", trigger=88.0, price=87.9, triggered=True)
    answer = ask_exit(quantity=65, price=80.0)
    assert (answer["outcome"], answer["quantity"], answer["held"]) == (c.SENT, 45, 65)
    assert sells(broker) == [45] and broker.cancels == []


def test_l7_an_order_that_closes_all_of_it_is_still_the_exit(account):
    broker = account(65)
    broker.rests("SELL", 65, "SL", trigger=88.0, price=87.9, triggered=True)
    assert ask_exit(quantity=65, price=80.0)["outcome"] == c.OWN_ORDER
    assert sells(broker) == [] and broker.cancels == []


# ---- his own order is cancelled first --------------------------------------------------------------
@pytest.mark.parametrize("by", ["app", "upstox_app"])
def test_l15_the_owners_own_stop_is_cancelled_before_the_servers_exit_goes(account, by):
    """The set-up the README recommends: his stop at Upstox, the server's target. The target is
    reached: the exit went beside the stop, which stayed and would have opened a short at 88."""
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by=by)
    seen_at_send = []
    post = broker.post

    def sent(*args, **kwargs):
        seen_at_send.append([order["id"] for order in broker.working])
        return post(*args, **kwargs)

    broker.post = sent
    answer = ask_exit(quantity=65, price=132.0)
    assert answer["outcome"] == c.SENT and answer["cancelled"] == STOP
    assert broker.cancels == [stop] and seen_at_send == [[]], "cancelled before the exit went"
    assert sells(broker) == [65] and broker.true_qty(CE) == 0 and broker.working == []
    assert answer["resting"] == ""


def test_l15_no_own_order_adds_no_call(account):
    broker = account(65)
    assert ask_exit()["outcome"] == c.SENT
    assert (broker.reads, broker.order_book_reads, broker.cancels) == (1, 1, [])


def test_l15_an_own_order_adds_its_cancel_and_one_more_read_of_each_book(account):
    broker = account(65)
    broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    assert ask_exit(price=132.0)["outcome"] == c.SENT
    assert (broker.reads, broker.order_book_reads, len(broker.cancels)) == (2, 2, 1)


# ---- the cancel is refused, or gets no answer ------------------------------------------------------
@pytest.mark.parametrize("how", ["refuse", "unheard"])
def test_l16_an_own_order_that_still_rests_is_never_sold_beside(account, how):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    broker.on_cancel[stop] = how
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.OWN_RESTS and answer["message"] == STOP
    assert answer["asked"] is False and answer["cancelled"] == ""
    assert sells(broker) == [] and broker.true_qty(CE) == 65
    # The server's next try sends its cancel again, and the exit once the order is gone.
    sender.surface_exits.REFUSALS.clear()
    del broker.on_cancel[stop]
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.SENT and broker.cancels == [stop, stop]
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


def test_l16_a_cancel_that_went_and_whose_answer_was_lost_is_read_from_the_book(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    broker.on_cancel[stop] = "lost"
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.SENT and answer["cancelled"] == STOP
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


def test_l16_books_that_cannot_be_read_after_the_cancel_send_nothing(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")

    def and_the_book_goes(order_id):
        broker.orders_unreadable = True

    broker.on_cancel[stop] = and_the_book_goes
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.UNSIZED and answer["cancelled"] == STOP
    assert sells(broker) == []


# ---- it fills while it is being cancelled ----------------------------------------------------------
def test_l17_a_stop_that_fills_while_it_is_cancelled_closes_the_position_alone(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL", trigger=88.0, price=87.0, triggered=True, by="app")
    broker.on_cancel[stop] = "filled"
    answer = ask_exit(price=86.0)
    assert answer["outcome"] == c.FLAT and answer["cancelled"] == ""
    assert sells(broker) == [] and broker.true_qty(CE) == 0, "never sold a second time"


def test_l17_a_stop_that_fills_in_part_leaves_the_exit_only_the_rest(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL", trigger=88.0, price=87.0, triggered=True, by="app")
    broker.on_cancel[stop] = "half"
    answer = ask_exit(price=86.0)
    assert (answer["outcome"], answer["quantity"]) == (c.SENT, 33)
    assert sells(broker) == [33] and broker.true_qty(CE) == 0 and broker.working == []


# ---- two orders of his, a GTT, and what is never touched -------------------------------------------
def test_l18_his_stop_and_his_target_are_both_cancelled_and_one_exit_goes(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    target = broker.rests("SELL", 65, "LIMIT", price=140.0, by="upstox_app")
    answer = ask_exit(price=120.0)  # the server's trailing stop
    assert answer["outcome"] == c.SENT and broker.cancels == [stop, target]
    assert sells(broker) == [65] and broker.true_qty(CE) == 0 and broker.working == []
    assert "stop for 65" in answer["cancelled"] and "order for 65" in answer["cancelled"]


def test_l18_one_of_two_that_still_rests_holds_the_exit_and_the_other_is_said_gone(account):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    target = broker.rests("SELL", 65, "LIMIT", price=140.0, by="app")
    broker.on_cancel[target] = "refuse"
    answer = ask_exit(price=120.0)
    assert answer["outcome"] == c.OWN_RESTS and "order for 65 (at ₹140.00)" in answer["message"]
    assert answer["cancelled"] == STOP and sells(broker) == []
    assert [order["id"] for order in broker.working] == [target] and stop in broker.cancels


def test_l19_a_gtts_order_is_left_to_upstox(account):
    """A GTT's leg is Upstox's own: it ends its other leg itself. Its order is never cancelled;
    one that still waits does not hold the exit back, and the answer names it."""
    broker = account(65)
    leg = broker.rests("SELL", 65, "LIMIT", price=140.0, by="upstox_app")
    broker.gtts = [{"gtt_order_id": "GTT-1", "instrument_token": "NSE_FO|1",
                    "rules": [{"strategy": "TARGET", "status": "OPEN", "order_id": leg}]}]  # fmt: skip
    answer = ask_exit(price=87.0)
    assert answer["outcome"] == c.SENT and broker.cancels == []
    assert "order for 65 (at ₹140.00) is still working" in answer["resting"]


def test_l19_a_gtt_book_that_cannot_be_read_counts_the_order_as_a_gtts(account):
    broker = account(65)
    broker.rests("SELL", 65, "LIMIT", price=140.0, by="upstox_app")
    broker.gtts = None  # Upstox's GTT book does not answer
    assert ask_exit(price=87.0)["outcome"] == c.SENT and broker.cancels == []


@pytest.mark.parametrize(
    ("side", "quantity", "by", "why"),
    [
        ("SELL", 65, "strategy", "a strategy's or an automation's"),
        ("SELL", 65, None, "nobody can say who placed it"),
        ("SELL", 130, "app", "for more than is held"),
        ("BUY", 65, "app", "not on the closing side: it adds"),
    ],
)
def test_l20_an_order_that_is_not_his_stop_or_target_for_this_position_is_never_cancelled(
    account, side, quantity, by, why
):
    broker = account(65)
    kept = broker.rests(side, quantity, "LIMIT", price=140.0 if side == "SELL" else 60.0, by=by)
    answer = ask_exit(price=87.0)
    assert answer["outcome"] == c.SENT and broker.cancels == [], why
    assert kept in [order["id"] for order in broker.working] and answer["cancelled"] == ""


def test_l20_the_rule_of_what_may_be_cancelled_one_reason_at_a_time():
    def order(**more):
        base = {"id": "1", "side": "SELL", "kind": rule.STOP, "product": "MIS", "quantity": 65,
                "filled": 0, "state": rule.WORKING, "source": rule.APP}  # fmt: skip
        return rule.Order(**{**base, **more})

    def allowed(each):
        return own_orders.his_to_cancel([each], "MIS", "SELL", 65) == [each]

    assert allowed(order()) and allowed(order(kind=rule.LIMIT, source=rule.UPSTOX_APP))
    assert allowed(order(quantity=130, filled=65)), "what is left of it is what counts"
    for wrong in (
        {"side": "BUY"}, {"product": "NRML"}, {"quantity": 66}, {"kind": rule.MARKET},
        {"state": rule.CHANGING}, {"state": rule.COMPLETE}, {"linked": True},
        {"source": rule.OTHER}, {"source": rule.WATCH}, {"source": rule.UNKNOWN},
        {"quantity": 65, "filled": 65},
    ):  # fmt: skip
        assert not allowed(order(**wrong)), wrong


# ---- what the exit's own orders filled -------------------------------------------------------------
def test_p7_the_books_say_what_the_exits_own_orders_filled(account):
    broker = account(65)
    answer = ask_exit()
    ids = answer["order_ids"]
    assert answer["outcome"] == c.SENT and len(ids) == 1
    assert look(exit_orders=ids)["exit_filled"] == 65
    assert look()["exit_filled"] is None and look(exit_orders=["nobody"])["exit_filled"] is None
    broker.fills.append((0.0, CE, 65))  # bought again by hand
    seen = look(exit_orders=ids)
    assert (seen["held"], seen["exit_filled"]) == (65, 65)


# ---- the cancel of an order left behind looks at the same order ------------------------------------
@pytest.fixture
def leftover(monkeypatch):
    """The real leftover cancel over the same account. Its rule's verdict is the premise ("this
    stop was left by a position that closed"): everything after it is the code under test."""
    from database.order_mode import OrderMode
    from services import order_router_service

    monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, "on")
    monkeypatch.setattr(leftover_cancel, "_owner", lambda: ("owner", "KEY"))
    monkeypatch.setattr(leftover_cancel, "_in_analyze_mode", lambda: False)
    monkeypatch.setattr("database.auth_db.get_auth_token_broker", lambda key: ("token", "upstox"))
    monkeypatch.setattr(order_router_service, "order_mode_for_api_key", lambda k: OrderMode("auto"))

    def wants(stop: str, closed_by: str):
        verdict = rule.Verdict(rule.READY, closed_by=closed_by, cancel=(stop,))
        monkeypatch.setattr(rule, "judge", lambda *args, **kwargs: verdict)
        return lambda: leftover_cancel.handle("live", "NFO", CE)

    return wants


def test_r10_the_leftover_cancel_is_on_its_way_the_server_sends_no_second_one(account, leftover):
    """The leftover rule's cancel of the stop is at Upstox, unanswered, when the server's level
    is reached on a position held again. One cancel; no exit beside an order that still rests;
    and the exit goes as soon as it is gone."""
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    other = broker.rests("SELL", 65, "LIMIT", price=200.0)  # stands for the order that closed it
    meanwhile = []

    def the_server_comes(order_id):
        meanwhile.append(ask_exit(price=132.0))

    broker.on_cancel[stop] = the_server_comes
    said = leftover(stop, other)()
    assert [each["outcome"] for each in said["results"]] == [leftover_cancel.CANCELLED]
    assert meanwhile[0]["outcome"] == c.OWN_RESTS and meanwhile[0]["asked"] is False
    assert broker.cancels == [stop] and sells(broker) == []
    sender.surface_exits.REFUSALS.clear()
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.SENT and broker.cancels == [stop]
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


def test_r10_the_servers_exit_is_on_its_way_the_leftover_cancel_waits(account, leftover):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    other = broker.rests("SELL", 65, "LIMIT", price=200.0)
    asks = leftover(stop, other)
    meanwhile = []
    broker.on_cancel[stop] = lambda order_id: meanwhile.append(asks())
    answer = ask_exit(price=132.0)
    assert meanwhile[0]["state"] == leftover_cancel.BUSY and meanwhile[0]["again"] is True
    assert answer["outcome"] == c.SENT and broker.cancels == [stop]
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


def test_r10_a_leftover_cancel_long_over_does_not_keep_the_exit_waiting(account, monkeypatch):
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    assert leftover_cancel.CLAIMS.take(c.LIVE, stop)  # claimed by it, and its cancel was refused
    assert ask_exit(price=132.0)["outcome"] == c.OWN_RESTS and broker.cancels == []
    sender.surface_exits.REFUSALS.clear()
    monkeypatch.setattr(leftover_cancel, "CANCEL_OVER_S", 0.0)
    assert ask_exit(price=132.0)["outcome"] == c.SENT and broker.cancels == [stop]
    assert broker.true_qty(CE) == 0


def test_r10_an_order_the_server_once_tried_to_cancel_is_still_cancelled_as_a_leftover(
    account, monkeypatch
):
    """rv-orders 3: the server's cancel of his stop got no answer and the stop still rests (L16).
    The price comes back; later his own target closes the position, and the stop is left over.
    The leftover rule used to answer "asked before" for it for the rest of the day."""
    broker = account(65)
    stop = broker.rests("SELL", 65, "SL-M", trigger=88.0, by="app")
    broker.on_cancel[stop] = "unheard"
    assert ask_exit(price=132.0)["outcome"] == c.OWN_RESTS and broker.working
    # While the server's cancel may still be on its way, the leftover rule sends none beside it.
    assert not leftover_cancel.CLAIMS.take(c.LIVE, stop)
    monkeypatch.setattr(leftover_cancel, "CANCEL_OVER_S", 0.0)
    assert leftover_cancel.CLAIMS.take(c.LIVE, stop), "what leftover_cancel._handle asks"
    assert not leftover_cancel.CLAIMS.take(c.LIVE, stop), "the leftover rule: once an order"
    # And once it has been the leftover rule's, never its a second time, whoever came between.
    assert own_orders.may_cancel(c.LIVE, stop)
    assert not leftover_cancel.CLAIMS.take(c.LIVE, stop)


def test_r10_one_claim_for_both_whoever_asks_first():
    """Real threads through one barrier: of the leftover rule and the server, one takes the
    order; the server may repeat its own cancel, never one the leftover rule holds."""
    for round_ in range(50):
        claims = leftover_cancel.Claims()
        leftover_cancel.CLAIMS, kept = claims, leftover_cancel.CLAIMS
        try:
            barrier, won = threading.Barrier(8), {"leftover": 0, "server": 0}
            lock = threading.Lock()

            def ask(who, order_id=f"O{round_}", barrier=barrier, won=won, lock=lock):
                barrier.wait()
                if who == "leftover":
                    took = leftover_cancel.CLAIMS.take(c.LIVE, order_id)
                else:
                    took = own_orders.may_cancel(c.LIVE, order_id)
                with lock:
                    won[who] += bool(took)

            threads = [threading.Thread(target=ask, args=(who,))
                       for who in ("leftover", "server") * 4]  # fmt: skip
            for each in threads:
                each.start()
            for each in threads:
                each.join(10)
            assert (won["leftover"], won["server"]) in ((1, 0), (0, 4)), won
        finally:
            leftover_cancel.CLAIMS = kept


# ==== the review of v0.27.0's way to an order: what showed only where two pieces meet ==============
# Each test fails on the code before its fix: his own stop was cancelled for an exit that an
# earlier order's hold then refused; an Exit half queued in Semi-Auto held the position against
# every exit, the server's stop included.
POSITION = ("NFO", CE, "MIS")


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
