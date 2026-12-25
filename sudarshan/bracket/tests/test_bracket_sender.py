"""What OpenAlgo's side does when the watcher asks (README.md's table): the real sender, the real
exit guard, surface exits and Upstox module, over a simulated account (``bracket_account.py``).
Nothing here reaches a network."""

# ruff: noqa: F811 - the fixture ``account`` is imported

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from services import place_order_service
from sudarshan.books.tests import books_upstox_world as upstox_world
from sudarshan.bracket import contract as c
from sudarshan.bracket import sender
from sudarshan.bracket.tests.bracket_account import (
    ASK,
    CE,
    HOURS,
    account,  # noqa: F401 - the fixture
    ask_exit,
    look,
)


# ---- the switch ----------------------------------------------------------------------------------
@pytest.mark.parametrize("stage", ["off", "sandbox", "nonsense"])
def test_s1_a_live_exit_is_refused_and_nothing_is_read_below_the_on_stage(account, stage):
    broker = account(stage=stage)
    assert ask_exit()["outcome"] == c.OFF
    assert sender.look(c.LIVE, [ASK], 0)["outcome"] == c.OFF
    assert (broker.orders, broker.reads, broker.order_book_reads) == ([], 0, 0)


# ---- what the books say --------------------------------------------------------------------------
def test_s5_a_book_that_cannot_be_read_is_never_nothing_held(account):
    broker = account()
    broker.orders_unreadable = True
    assert look()["outcome"] == c.UNSIZED
    assert ask_exit()["outcome"] == c.UNSIZED and broker.orders == []


def test_s5_books_that_do_not_add_up_name_no_quantity(account):
    broker = account()
    broker.day_fields = False  # the rows no longer say what they took in today
    assert look() is None
    assert ask_exit()["outcome"] == c.UNSIZED and broker.orders == []


def test_l13_a_position_the_rows_still_show_is_seen_closed_from_the_fills(account):
    broker = account(lag=60.0)
    broker.fills.append((time.monotonic(), CE, -65))  # sold a moment ago; the row still says 65
    facts = look()
    assert facts["held"] == 0
    assert ask_exit()["outcome"] == c.FLAT and broker.orders == []


def test_a_look_says_what_is_held_its_average_and_the_orders_left(account):
    broker = account()
    broker.rests("SELL", 65, "SL", trigger=88.0, price=87.1)
    facts = look()
    assert (facts["held"], facts["average"], facts["price"], facts["busy"]) == (
        65,
        100.0,
        101.0,
        None,
    )
    assert facts["working"] == "Your SELL stop for 65 (trigger ₹88.00) is still working."
    assert facts["session"] == HOURS and facts["key"] == "NSE_FO|1001"


def test_one_look_reads_each_book_once_however_many_positions(account):
    broker = account()
    sender.look(c.LIVE, [ASK, {**ASK, "product": "NRML"}, ASK], 0)
    assert (broker.reads, broker.order_book_reads) == (1, 1)


# ---- one exit, never more than is held -----------------------------------------------------------
@pytest.mark.parametrize(
    ("held", "side", "sent"), [(65, c.LONG, "SELL"), (-65, c.SHORT, "BUY")]
)  # fmt: skip
def test_l1_one_market_order_closes_the_position(account, held, side, sent):
    broker = account(held)
    answer = ask_exit(side=side)
    assert (answer["outcome"], answer["quantity"]) == (c.SENT, 65)
    assert [(o["side"], o["qty"]) for o in broker.orders] == [(sent, 65)]
    assert broker.true_qty(CE) == 0


def test_p3_never_more_than_is_held(account):
    broker = account(65)
    answer = ask_exit(quantity=130)
    assert (answer["outcome"], answer["quantity"]) == (c.SENT, 65)
    assert broker.true_qty(CE) == 0


def test_p5_a_position_held_the_other_way_is_left_alone(account):
    broker = account(-65)
    answer = ask_exit(side=c.LONG)
    assert (answer["outcome"], answer["held"]) == (c.REVERSED, -65) and broker.orders == []


def test_l6_an_own_stop_far_from_the_price_does_not_hold_the_exit_back(account):
    broker = account()
    broker.rests("SELL", 65, "SL", trigger=88.0, price=87.1)
    assert ask_exit(price=132.0)["outcome"] == c.SENT  # the target is reached, the own stop is far
    assert len(broker.orders) == 1


def test_l6_an_exit_sent_names_the_owners_own_order_that_stays_behind(account):
    broker = account()
    assert ask_exit()["resting"] == ""
    broker = account()
    broker.rests("SELL", 65, "SL", trigger=70.0, price=69.0)
    answer = ask_exit(price=87.0)
    assert answer["outcome"] == c.SENT and len(broker.orders) == 1
    assert answer["resting"].startswith("Your SELL stop for 65 (trigger")


def test_l6_the_order_log_names_the_server_watch(account, monkeypatch):
    """Who closed a position is read from OpenAlgo's order log (the journal, and the cancel of an
    order left behind, sudarshan/books): one plain order, under this name."""
    from subscribers import log_subscriber
    from sudarshan.journal.openalgo_ro import placements_of

    published, rows = [], []
    monkeypatch.setattr(place_order_service.bus, "publish", published.append)
    monkeypatch.setattr(
        log_subscriber, "async_log_order",
        lambda kind, asked, said: rows.append(
            {"api_type": kind, "request_data": asked, "response_data": said, "created_at": ""}
        ),
    )  # fmt: skip
    account()
    assert ask_exit()["outcome"] == c.SENT
    for event in published:
        log_subscriber.on_order_placed(event)
    ((order_id, placed),) = placements_of(rows).items()
    assert order_id and (placed.api_type, placed.strategy) == ("placeorder", "Server watch")


def test_l6_a_refusal_names_the_owners_own_order_that_rests_beside_the_exit(account):
    broker = account()
    broker.rests("SELL", 65, "SL", trigger=70.0, price=69.0)
    broker.refuses = "Insufficient funds"
    answer = ask_exit(price=87.0)
    assert answer["outcome"] == c.REFUSED and "Insufficient funds" in answer["message"]
    assert answer["resting"].startswith("Your SELL stop for 65 (trigger")


@pytest.mark.parametrize(
    "resting",
    [
        {"kind": "SL", "trigger": 88.0, "price": 87.1},  # the price has reached its trigger
        {"kind": "SL", "trigger": 88.0, "price": 87.1, "triggered": True},
        {"kind": "SL-M", "trigger": 87.0},
        {"kind": "LIMIT", "price": 86.0},
    ],
)
def test_l7_the_owners_own_order_that_is_the_exit_gets_no_second_beside_it(account, resting):
    broker = account()
    order_id = broker.rests("SELL", 65, **resting)
    answer = ask_exit(price=87.0)
    assert answer["outcome"] == c.OWN_ORDER and "SELL 65" in answer["message"]
    assert broker.orders == []
    broker.cancel(order_id)
    from sudarshan.books import surface_exits

    surface_exits.REFUSALS.clear()  # two seconds later
    assert ask_exit(price=87.0)["outcome"] == c.SENT and broker.true_qty(CE) == 0


def test_l5_a_market_order_already_working_gets_no_second(account):
    broker = account()
    broker.rests("SELL", 65, "MARKET")
    assert ask_exit()["outcome"] == c.BUSY and broker.orders == []
    assert "still working at Upstox" in look()["busy"]


def test_l8_upstoxs_refusal_is_passed_on_in_its_words_and_nothing_is_held_for_it(account):
    broker = account()
    broker.refuses = "Insufficient funds"
    answer = ask_exit()
    assert answer["outcome"] == c.REFUSED and "Insufficient funds" in answer["message"]
    broker.refuses = None
    assert ask_exit()["outcome"] == c.SENT, "a refusal leaves no claim behind"


def test_l9_an_answer_lost_after_the_order_went_is_never_a_refusal(account):
    broker = account()
    broker.lost = "The read operation timed out"
    assert ask_exit()["outcome"] == c.UNCONFIRMED
    broker.lost = None
    assert ask_exit()["outcome"] in (c.BUSY, c.FLAT)
    assert len(broker.orders) == 1 and broker.true_qty(CE) == 0


def test_l10_a_part_filled_exit_is_not_doubled_and_the_rest_goes_after_it_ends(account):
    broker = account(130)
    broker.part[CE] = 65  # half fills, the rest rests at its protected price
    assert ask_exit(quantity=130)["outcome"] == c.SENT
    facts = look()
    assert facts["held"] == 65 and facts["busy"]
    assert ask_exit(quantity=65)["outcome"] == c.BUSY and len(broker.orders) == 1
    broker.working.clear()  # the exchange cancelled the rest
    broker.part.clear()
    from sudarshan.books import surface_exits

    surface_exits.REFUSALS.clear()
    assert look()["busy"] is None
    assert ask_exit(quantity=65)["outcome"] == c.SENT and broker.true_qty(CE) == 0


def test_l14_one_order_carries_at_most_the_freeze_quantity_in_whole_lots(monkeypatch):
    import database.qty_freeze_db as freeze

    monkeypatch.setattr(freeze, "get_freeze_qty_for_option", lambda symbol, exchange: 1800)
    assert sender.one_order("NFO", CE, 3900, 65) == 1755
    assert sender.one_order("NFO", CE, 1755, 65) == 1755
    assert sender.one_order("NSE", "SBIN", 100000, 1) == 100000
    monkeypatch.setattr(freeze, "get_freeze_qty_for_option", lambda symbol, exchange: 0)
    assert sender.one_order("NFO", CE, 3900, 65) == 3900


# ---- the login -----------------------------------------------------------------------------------
def test_w5_no_login_says_so_and_reads_nothing(account):
    broker = account()
    account.owner.token, account.owner.fresh = None, False
    assert ask_exit()["outcome"] == c.LOGIN and look()["outcome"] == c.LOGIN
    assert sender.ready() == {"outcome": "ok", "stage": "on", "logged_in": False}
    assert broker.reads == 0


def test_w5_yesterdays_token_that_reads_nothing_is_a_lapsed_login_not_a_fault_of_the_books(account):
    broker = account()
    broker.orders_unreadable = True
    account.owner.fresh = False
    assert ask_exit()["outcome"] == c.LOGIN and look()["outcome"] == c.LOGIN


# ---- the app's own mode --------------------------------------------------------------------------
def test_m1_a_live_exit_goes_to_upstox_while_the_app_is_in_analyze_mode(account, monkeypatch):
    broker = account()
    monkeypatch.setattr(place_order_service, "get_analyze_mode", lambda: True)
    assert ask_exit()["outcome"] == c.SENT
    assert len(broker.orders) == 1 and broker.true_qty(CE) == 0


class Sandbox:
    """The sandbox's rows and its smart order, as the sender reads and calls them."""

    def __init__(self, monkeypatch, held=65):
        self.held, self.orders, self.sent = held, [], []
        self.extra: list = []
        monkeypatch.setattr(sender, "_sandbox_user", lambda owner: "owner")
        monkeypatch.setattr(sender, "_sandbox_rows", lambda *_: self._rows())
        monkeypatch.setattr(sender, "_sandbox_orders", lambda *_: self.orders)
        import services.place_smart_order_service as smart

        monkeypatch.setattr(smart, "place_smart_order_with_auth", self._smart)
        self.answer = (True, {"status": "success", "orderid": "S1"}, 200)

    def _rows(self):
        row = SimpleNamespace(product="MIS", quantity=self.held, average_price=110, ltp=100)
        return [row, *self.extra]

    def _smart(self, order_data, auth_token, broker, original_data, analyze=None):
        self.sent.append((order_data, analyze))
        if self.answer[0]:
            self.held = 0
        return self.answer


SANDBOX = {"book": c.SANDBOX}


def test_m2_a_sandbox_exit_goes_to_the_sandbox_whatever_the_app_is_in(account, monkeypatch):
    broker = account(stage="sandbox")
    sandbox = Sandbox(monkeypatch)
    answer = ask_exit(**SANDBOX)
    assert (answer["outcome"], answer["quantity"]) == (c.SENT, 65)
    order, analyze = sandbox.sent[0]
    assert analyze is True and order["position_size"] == "0" and order["quantity"] == "0"
    assert broker.orders == [] and broker.reads == 0


def test_m5_the_sandbox_is_held_to_the_same_rules(account, monkeypatch):
    account(stage="sandbox")
    sandbox = Sandbox(monkeypatch, held=0)
    assert ask_exit(**SANDBOX)["outcome"] == c.FLAT
    sandbox.held = -65
    assert ask_exit(**SANDBOX)["outcome"] == c.REVERSED
    sandbox.held = 0
    sandbox.extra = [SimpleNamespace(product="NRML", quantity=65, average_price=1, ltp=1)]
    assert ask_exit(**SANDBOX) == {
        "outcome": c.ELSEWHERE, "stage": "sandbox", "product": "NRML", "held": 0,
    }  # fmt: skip
    sandbox.held = 65
    sandbox.orders = [
        SimpleNamespace(price_type="SL", action="SELL", quantity=65, pending_quantity=65,
                        trigger_price=88, price=87, order_status="trigger pending",
                        orderid="S1", strategy="My strategy", gtt_leg_id=None)
    ]  # fmt: skip
    assert ask_exit(**SANDBOX, price=87.0)["outcome"] == c.OWN_ORDER
    assert sandbox.sent == []
    assert ask_exit(**SANDBOX, price=132.0)["outcome"] == c.SENT


def test_w5_a_sandbox_exit_without_a_login_says_so(account, monkeypatch):
    """The sandbox fills at Upstox's quote: without a login it cannot, and the owner is told why."""
    account(stage="sandbox")
    sandbox = Sandbox(monkeypatch)
    sandbox.answer = (False, {"status": "error", "message": "No quote"}, 400)
    assert ask_exit(**SANDBOX)["outcome"] == c.REFUSED
    account.owner.fresh = False
    assert ask_exit(**SANDBOX)["outcome"] == c.LOGIN
    sandbox.sent.clear()
    account.owner.token = None
    assert ask_exit(**SANDBOX)["outcome"] == c.LOGIN and sandbox.sent == []


@pytest.mark.parametrize(("answer", "outcome"), [
    ((True, {"status": "success", "message": "Positions Already Matched."}, 200), c.FLAT),
    ((False, {"status": "error", "message": "x", "not_confirmed": True}, 500), c.UNCONFIRMED),
    ((False, {"status": "error", "message": "Not sent."}, 424), c.REFUSED),
    ((False, None, 500), c.UNCONFIRMED),
])  # fmt: skip
def test_m5_each_answer_of_the_sandbox_is_read_as_what_it_says(
    account, monkeypatch, answer, outcome
):
    account(stage="sandbox")
    Sandbox(monkeypatch).answer = answer
    sandbox = sender.exit_position({**ASK, **SANDBOX}, 65, 65, 87.0)
    assert sandbox["outcome"] == outcome


@pytest.mark.parametrize("book", [c.LIVE, c.SANDBOX])
def test_m6_semi_auto_never_holds_an_exit_for_approval(account, monkeypatch, book):
    from services import order_router_service as router

    monkeypatch.setattr(router, "order_mode_for_api_key", lambda key: router.OrderMode.SEMI_AUTO)
    queued = []
    monkeypatch.setattr(router, "queue_order",
                        lambda *args: queued.append(args) or (True, {"status": "success"}, 200))  # fmt: skip
    broker = account()
    sandbox = Sandbox(monkeypatch)
    assert ask_exit(book=book)["outcome"] == c.SENT and queued == []
    assert (len(broker.orders), len(sandbox.sent)) == ((1, 0) if book == c.LIVE else (0, 1))


def test_m5_a_sandbox_look_reads_the_sandboxs_own_row_and_no_quote(account, monkeypatch):
    broker = account(stage="sandbox")
    Sandbox(monkeypatch)
    facts = sender.look(c.SANDBOX, [{**ASK, "book": c.SANDBOX}], 0)["positions"][0]
    assert (facts["held"], facts["average"], facts["price"]) == (65, 110.0, 100.0)
    assert broker.reads == 0


# ---- the kill switch and the guard ---------------------------------------------------------------
def test_m3_the_exit_goes_while_the_kill_switch_refuses_new_orders(account, monkeypatch):
    from sudarshan.guard import flag as guard_flag
    from sudarshan.guard import gate, store

    broker = account()
    monkeypatch.setenv(guard_flag.ENV, "on")
    switched_on = gate.Gate()
    switched_on.set_state(store.KillSwitchState(on=True))
    monkeypatch.setattr(gate, "GATE", switched_on)
    refused = _place_a_new_order(broker)
    assert not refused[0], "the switch is really on: a new order is refused"
    assert ask_exit()["outcome"] == c.SENT and broker.true_qty(CE) == 0


def _place_a_new_order(broker):
    from services.place_order_service import place_order_with_auth
    from services.strategy_module.order_dispatch import build_order

    order = build_order(symbol=CE, exchange="NFO", action="BUY", quantity=65, product="MIS",
                        strategy_name="new")  # fmt: skip
    return place_order_with_auth(dict(order), "token", "upstox", {**order, "apikey": "KEY"},
                                 force_live=True)  # fmt: skip


# ---- the reader stays the books' own -------------------------------------------------------------
def test_the_sizing_reader_reads_what_the_other_surfaces_reader_reads(account):
    """``sender._book_and_own`` is ``surface_exits.upstox_book`` with the owner's own order that is
    the exit counted as working. Where there is none the two must agree, field for field."""
    from sudarshan.books import surface_exits

    broker = account(130, lag=60.0)
    broker.fills.append((time.monotonic(), CE, -65))
    broker.rests("SELL", 65, "SL", trigger=88.0, price=87.1)
    for held_side, side in ((c.LONG, "SELL"), (c.SHORT, "BUY")):
        owner = SimpleNamespace(token="token", api_key="KEY", broker="upstox")
        ours = sender._book_and_own(owner, {**ASK, "side": held_side}, 120.0, {})(
            "NFO", CE, "MIS", side)  # fmt: skip
        theirs = surface_exits.upstox_book("token", "upstox", "NFO", CE, "MIS", side)
        for name in ("sized", "positions_read", "orders_read", "held", "elsewhere", "working"):
            assert getattr(ours, name) == getattr(theirs, name), name
        assert dict(ours.statuses) == dict(theirs.statuses)


def test_a_failure_of_ours_after_the_send_is_never_a_refusal(account, monkeypatch):
    account()

    def breaks(*_args, **_kwargs):
        raise RuntimeError("after the send, for all anyone knows")

    monkeypatch.setattr(place_order_service, "place_order_with_auth", breaks)
    assert ask_exit()["outcome"] == c.UNCONFIRMED


def test_r2_exits_from_two_surfaces_together_send_one_order(account):
    broker = account()
    broker.hang[CE] = 0.3  # the first order is on its way to Upstox for a while
    world = upstox_world.World(broker)
    start = threading.Barrier(3)
    answers = {}

    def run(name, fn):
        start.wait(5)
        answers[name] = fn()

    threads = [
        threading.Thread(target=run, args=("app", lambda: world.phone_exit(CE))),
        threading.Thread(target=run, args=("server", ask_exit)),
        threading.Thread(target=run, args=("again", ask_exit)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(broker.orders) == 1 and broker.true_qty(CE) == 0, answers
