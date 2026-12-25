"""The owner's own GTTs beside the server's exit (README.md's row L19, with L16, L17, L20 and L21):
the real sender, cancel service and Upstox module over the simulated account, and the real sandbox.
On v0.27.0 the server neither saw nor cancelled one. Nothing here reaches a network."""

# ruff: noqa: F811 - the fixtures are imported

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from sudarshan.books import exit_guard, leftover_books, surface_exits
from sudarshan.books.tests.books_upstox_world import FakeResponse
from sudarshan.books.tests.test_books_sandbox_day import (
    USER,
    _no_outside_connection,  # noqa: F401 - the guard
    sandbox,  # noqa: F401 - the real sandbox on a throwaway database
)
from sudarshan.bracket import contract as c
from sudarshan.bracket import own_gtts, sender
from sudarshan.bracket.tests.bracket_account import (
    CE,
    account,  # noqa: F401 - the fixture
    ask_exit,
)
from sudarshan.bracket.tests.test_bracket_sandbox import ASK as DELIVERY
from sudarshan.bracket.tests.test_bracket_sandbox import (
    held,
    hold,
    orders,
    owner,  # noqa: F401 - the owner logged in, the stage at sandbox
    rest,
)

GTT = "Your SELL GTT for 65 (trigger ₹88.00)"
STOP = "Your SELL stop for 65 (trigger ₹90.00)"
POSITION = ("NFO", CE, "MIS")
VECTORS = Path(__file__).parent / "vectors" / "gtts.json"


@pytest.fixture(autouse=True)
def _no_claim_is_left_behind(monkeypatch):
    """Whatever became of an exit, the position is free for the next one."""
    yield
    assert len(exit_guard.EXITS) == 0


def sells(broker) -> list[int]:
    return [order["qty"] for order in broker.orders]


def later() -> None:
    """The server's next try, some seconds on."""
    surface_exits.REFUSALS.clear()


# ---- it is cancelled first -----------------------------------------------------------------------
@pytest.mark.parametrize("by", ["upstox_app", "app"])
def test_l19_his_waiting_gtt_is_cancelled_before_the_servers_exit_goes(account, by):
    """65 held, a GTT to sell 65 at 88 at Upstox, the server's target reached at 132. On v0.27.0 the
    exit went, the GTT stayed, and at 88 it sold 65 nobody held."""
    broker = account(65)
    number = broker.waits(by=by)
    seen_at_send = []
    post = broker.post

    def sent(*args, **kwargs):
        seen_at_send.append(broker.gtts[0]["rules"][0]["status"])
        return post(*args, **kwargs)

    broker.post = sent
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["cancelled"]) == (c.SENT, GTT)
    assert broker.gtt_cancels == [number] and seen_at_send == ["CANCELLED"]
    assert sells(broker) == [65] and broker.true_qty(CE) == 0
    assert (answer["resting"], answer["gtts_unread"]) == ("", False)


def test_l19_a_stop_and_a_target_behind_a_filled_entry_are_one_gtt(account):
    broker = account(65)
    number = broker.waits("SELL", 65, 88.0, 140.0)
    answer = ask_exit(price=132.0)
    assert answer["cancelled"] == "Your SELL GTT for 65 (triggers ₹88.00 and ₹140.00)"
    assert broker.gtt_cancels == [number] and sells(broker) == [65]


def test_l19_a_gtt_and_his_resting_stop_are_both_cancelled_and_one_exit_goes(account):
    broker = account(65)
    stop, number = broker.rests("SELL", 65, "SL-M", trigger=90.0, by="app"), broker.waits()
    answer = ask_exit(price=132.0)
    assert (broker.gtt_cancels, broker.cancels, sells(broker)) == ([number], [stop], [65])
    assert answer["cancelled"] == f"{GTT} and {STOP[0].lower()}{STOP[1:]}"


def test_l19_with_no_gtt_an_exit_reads_that_book_once_and_nothing_more(account):
    broker = account(65)
    assert ask_exit()["outcome"] == c.SENT
    assert (broker.gtt_reads, broker.reads, broker.order_book_reads) == (1, 1, 1)
    assert broker.gtt_cancels == [] and own_gtts.READ_S <= 2.0


# ---- it cannot be cancelled ----------------------------------------------------------------------
@pytest.mark.parametrize("how", ["refuse", "unheard"])
def test_l16_a_gtt_that_still_waits_holds_the_exit_and_spares_his_resting_stop(account, how):
    """The same words as for a resting order. His stop at the exchange stays: the exit does not go
    now, and that stop is all that protects him."""
    broker = account(65)
    broker.rests("SELL", 65, "SL-M", trigger=90.0, by="app")
    number = broker.waits()
    broker.on_cancel[number] = how
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["message"], answer["asked"]) == (c.OWN_RESTS, GTT, False)
    assert answer["cancelled"] == ""
    assert (sells(broker), broker.cancels, broker.true_qty(CE)) == ([], [], 65)
    later()
    del broker.on_cancel[number]
    assert ask_exit(price=132.0)["outcome"] == c.SENT
    assert broker.gtt_cancels == [number, number] and len(broker.cancels) == 1
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


def test_l16_a_gtt_cancel_that_went_and_whose_answer_was_lost_is_read_from_the_book(account):
    broker = account(65)
    broker.on_cancel[broker.waits()] = "lost"
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["cancelled"]) == (c.SENT, GTT) and sells(broker) == [65]


@pytest.mark.parametrize(("how", "outcome"), [(None, c.SENT), ("refuse", c.OWN_RESTS)])
def test_l16_a_gtt_book_that_cannot_be_read_again_leaves_it_to_the_cancels_answer(
    account, how, outcome
):
    broker = account(65)
    broker.on_cancel[broker.waits()] = how
    broker.on_gtt_read = [lambda: None, lambda: setattr(broker, "gtts", None)]
    assert ask_exit(price=132.0)["outcome"] == outcome
    assert sells(broker) == ([65] if outcome == c.SENT else [])


@pytest.mark.parametrize("book", ["silent", "a trigger that is no price"])
def test_l19_a_gtt_book_that_does_not_answer_does_not_hold_a_stop_back(account, book):
    broker = account(65)
    if book == "silent":
        broker.gtts = None
    else:
        broker.waits()
        broker.gtts[0]["rules"][0]["trigger_price"] = "at market"
    answer = ask_exit()
    assert (answer["outcome"], answer["gtts_unread"]) == (c.SENT, True) and sells(broker) == [65]


# ---- its price comes at the same moment ------------------------------------------------------------
def test_l17_a_gtt_that_goes_while_it_is_cancelled_is_never_sold_beside(account):
    """Its price comes between the look and the cancel; its order is not in the order book yet. The
    next try finds it filled, and nothing was sold twice."""
    broker = account(65)
    number = broker.waits()

    def goes(_number):
        broker.gtt_goes(number)
        return "refuse"

    broker.on_cancel[number] = goes
    answer = ask_exit(price=88.0)
    assert (answer["outcome"], sells(broker)) == (c.BUSY, [])
    order = broker.rests("SELL", 65, "MARKET")
    broker.gtt_goes(number, order, "COMPLETED")
    broker._fill(order)
    later()
    assert ask_exit(price=88.0)["outcome"] == c.FLAT
    assert sells(broker) == [] and broker.true_qty(CE) == 0


def sells_whole(broker, number, listed) -> None:
    """The GTT's price comes: its order fills at once and Upstox's GTT book calls it COMPLETED. The
    order book shows that order under its number, once ``listed`` says so."""
    order, book = broker.rests("SELL", 65, "MARKET"), broker._order_book
    broker._fill(order)
    broker.gtt_goes(number, order, "COMPLETED")

    def orders_now(timeout=None):
        rows, ours = [], {each["id"] for each in broker.orders}
        for row in book(timeout).json()["data"]:
            if row["transaction_type"] == "SELL" and row["order_id"] not in ours:
                row = {**row, "order_id": order} if listed() else None
            rows.append(row)
        return FakeResponse(200, {"status": "success", "data": [row for row in rows if row]})

    broker._order_book = orders_now


@pytest.mark.parametrize("behind", [False, True], ids=["listed", "the order book behind"])
def test_l17_a_gtt_that_sells_while_it_is_cancelled_is_not_called_cancelled(account, behind):
    """It was told as cancelled, and with its order not in the order book yet the server's exit went
    as well: 65 held, 130 sold."""
    broker = account(65, lag=30.0)  # the positions show a fill late
    number, listed = broker.waits(), [not behind]
    broker.on_cancel[number] = lambda _: sells_whole(broker, number, lambda: listed[0]) or "refuse"
    for _try in range(2):  # the next one comes five seconds later
        answer = ask_exit(price=88.0)
        assert (answer["outcome"], answer["cancelled"]) == (c.BUSY if behind else c.FLAT, "")
        later()
    listed[0] = True
    assert ask_exit(price=88.0)["outcome"] == c.FLAT
    assert sells(broker) == [] and broker.true_qty(CE) == 0


def test_l17_what_such_a_gtt_did_not_cover_is_still_the_servers_to_close(account):
    broker = account(130)
    number = broker.waits()
    broker.on_cancel[number] = lambda _: sells_whole(broker, number, lambda: True) or "refuse"
    assert ask_exit(130, price=88.0)["outcome"] == c.BUSY
    later()
    assert ask_exit(130, price=88.0)["outcome"] == c.SENT
    assert sells(broker) == [65] and broker.true_qty(CE) == 0


@pytest.mark.parametrize("how", [None, "refuse"])
def test_l20_a_buy_of_his_at_the_exchange_is_not_cancelled_for_its_stop_and_target(account, how):
    """65 held, and a GTT to buy 65 more has triggered: its order works, its own stop and target wait
    behind it. That counted as his waiting SELL: Upstox took the cancel and his buy was gone, or it
    refused and the server's stop was not sent while the buy worked."""
    broker = account(65)
    number = broker.waits("SELL", 65, 88.0, 140.0)
    buy = broker.rests("BUY", 65, "LIMIT", price=95.0, by="upstox_app")
    broker.gtts[0]["rules"][0].update(status="OPEN", order_id=buy)
    broker.on_cancel[number] = how
    answer = ask_exit(price=87.0)
    assert (answer["outcome"], answer["cancelled"], broker.gtt_cancels) == (c.SENT, "", [])
    assert sells(broker) == [65] and [order["id"] for order in broker.working] == [buy]


def test_l17_a_gtt_in_flight_says_nothing_of_a_position_that_is_closed(account):
    broker = account(0)
    broker.gtt_goes(broker.waits())
    assert ask_exit()["outcome"] == c.FLAT


def test_l17_a_gtt_that_goes_with_his_stop_beside_it_leaves_that_stop_for_the_next_try(account):
    """Its order shows in the second read of the books. His own stop was not cancelled yet, so no
    exit may go beside it in this try either."""
    broker = account(65)
    stop, number = broker.rests("SELL", 65, "SL-M", trigger=80.0, by="app"), broker.waits()

    def goes(_number):
        broker.gtt_goes(number, broker.rests("SELL", 65, "LIMIT", price=140.0), "OPEN")
        return "refuse"

    broker.on_cancel[number] = goes
    assert ask_exit(price=88.0)["outcome"] == c.BUSY
    assert (sells(broker), broker.cancels) == ([], [])
    later()
    assert ask_exit(price=88.0)["outcome"] == c.SENT
    assert broker.cancels == [stop] and sells(broker) == [65]


def test_l17_one_that_has_just_gone_counts_as_an_exit_on_its_way_and_not_for_ever(
    account, monkeypatch
):
    broker = account(65)
    broker.gtt_goes(broker.waits())  # its price has come, and no book shows its order
    assert ask_exit()["outcome"] == c.BUSY and sells(broker) == []
    now = own_gtts.time.monotonic()
    monkeypatch.setattr(own_gtts.time, "monotonic", lambda: now + own_gtts.FIRED_FOR_S)
    later()
    assert ask_exit()["outcome"] == c.SENT and sells(broker) == [65]


def test_l17_one_that_goes_between_the_two_reads_is_seen_in_the_order_book(account):
    """The GTT book is read first: the order of one that goes right after it is in the orders."""
    broker = account(65)
    number = broker.waits()
    broker.on_gtt_read = []
    book = broker._order_book

    def read(timeout=None):
        if not broker.working:
            broker.gtt_goes(number, broker.rests("SELL", 65, "MARKET"), "OPEN")
        return book(timeout)

    broker._order_book = read
    assert ask_exit()["outcome"] == c.BUSY
    assert (sells(broker), broker.gtt_cancels) == ([], [])


# ---- one that is not his to cancel -----------------------------------------------------------------
@pytest.mark.parametrize("not_his", [{"by": "strategy"}, {"qty": 130}])
def test_l20_a_strategys_gtt_and_one_for_more_than_is_held_stay_and_are_named(account, not_his):
    broker = account(65)
    broker.waits("SELL", not_his.get("qty", 65), 88.0, by=not_his.get("by", "upstox_app"))
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["cancelled"], broker.gtt_cancels) == (c.SENT, "", [])
    assert answer["resting"] == (
        f"Your SELL GTT for {not_his.get('qty', 65)} (trigger ₹88.00) is still working."
    )


@pytest.mark.parametrize("other", [
    {"side": "BUY"}, {"product": "D"}, {"instrument_token": "NSE_FO|2002"},
])  # fmt: skip
def test_l20_a_gtt_on_the_other_side_product_or_contract_is_nobodys_business(account, other):
    broker = account(65)
    broker.waits(**other)
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["resting"], broker.gtt_cancels) == (c.SENT, "", [])


def test_l20_when_the_log_cannot_be_read_no_gtt_is_his(account, monkeypatch):
    from database import apilog_db

    broker = account(65)
    broker.waits()
    monkeypatch.setattr(apilog_db, "OrderLog", None)
    answer = ask_exit(price=132.0)
    assert answer["outcome"] == c.SENT and broker.gtt_cancels == [] and answer["resting"]


def test_l8_a_gtt_is_never_named_as_why_upstox_refused_the_exit(account):
    """It is no order at the exchange, so it holds no margin and stands in nobody's way."""
    broker = account(65)
    broker.waits(by="strategy")
    broker.refuses = "Insufficient funds"
    answer = ask_exit(price=132.0)
    assert (answer["outcome"], answer["resting"]) == (c.REFUSED, "")


# ---- nothing of his is cancelled for an exit that does not go (the review's finding 1) -------------
def test_l21_his_gtt_stays_while_an_earlier_exit_is_not_seen_ended(account):
    broker = account(65)
    broker.waits()
    exit_guard.EXITS.placed("live", POSITION, ("261227009999",), "SELL")
    assert ask_exit(price=132.0)["outcome"] == c.BUSY
    assert (broker.gtt_cancels, sells(broker)) == ([], [])


def test_l21_his_gtt_stays_when_an_order_that_is_not_his_is_already_the_exit(account):
    broker = account(65)
    broker.waits()
    broker.rests("SELL", 65, "SL", trigger=88.0, price=87.0, triggered=True, by="strategy")
    assert ask_exit(price=87.0)["outcome"] == c.OWN_ORDER
    assert (broker.gtt_cancels, sells(broker)) == ([], [])


def test_l21_a_hold_noted_while_who_placed_it_is_read_still_spares_it(account, monkeypatch):
    broker = account(65)
    broker.waits()
    real = own_gtts.his

    def judged(*args):
        exit_guard.EXITS.placed("live", POSITION, ("261227009999",), "SELL")
        return real(*args)

    monkeypatch.setattr(own_gtts, "his", judged)
    assert ask_exit(price=132.0)["outcome"] == c.BUSY and broker.gtt_cancels == []


def test_l21_his_gtt_stays_when_a_market_order_is_already_working(account):
    broker = account(65)
    broker.waits()
    broker.rests("SELL", 65, "MARKET")
    assert ask_exit(price=132.0)["outcome"] == c.BUSY and broker.gtt_cancels == []


# ---- Upstox's rows ---------------------------------------------------------------------------------
@pytest.mark.parametrize("case", json.loads(VECTORS.read_text()), ids=lambda case: case["what"])
def test_l19_which_gtts_can_still_close_the_position(case):
    """Every state Upstox names for a rule (broker/upstox/mapping/gtt_data.py), alone and as a set."""
    row = {"gtt_order_id": "GTT-1", "instrument_token": "NSE_FO|1001", "product": "I",
           "quantity": 65, **case["row"]}  # fmt: skip
    if case.get("unread"):
        with pytest.raises(leftover_books.Unreadable):
            own_gtts.of_rows([row], "NSE_FO|1001", "I", "SELL")
        return
    seen = own_gtts.of_rows([row], "NSE_FO|1001", "I", "SELL")
    assert [(g.quantity, list(g.triggers), g.whole) for g in seen.waiting] == [
        tuple(each) for each in case["waiting"]
    ]
    assert [[order, quantity] for _number, order, quantity in seen.gone] == case["gone"]
    assert [[order, quantity] for _number, order, quantity in seen.done] == case.get("done", [])


def test_l19_a_gtt_for_delivery_is_never_read_nor_cancelled(monkeypatch):
    """It may be the Protect of shares in Holdings, which stay when the shares bought today are sold.
    Left behind it opens nothing: a sale for delivery needs the shares."""
    monkeypatch.setattr(leftover_books, "gtt_rows", lambda *_: 1 / 0)
    assert own_gtts.live("token", "NSE_EQ|1", "CNC", "D", "SELL") == own_gtts.NONE


# ---- the sandbox itself ------------------------------------------------------------------------------
SHARES = {**DELIVERY, "product": "MIS"}


def waits(
    quantity=10, strategy="Positions", action="SELL", product="MIS", status="pending", at=760
):
    """A GTT waiting in the sandbox."""
    from database.sandbox_db import SandboxGTT, SandboxGTTLeg, db_session

    number = "GTT-TEST-1"
    db_session.add(SandboxGTT(
        gtt_id=number, user_id=USER, strategy=strategy, trigger_type="single", symbol="SBIN",
        exchange="NSE", last_price=Decimal("800"), gtt_status="active", margin_blocked=Decimal("0"),
        legs=[SandboxGTTLeg(
            leg_number=1, trigger_price=Decimal(at), trigger_direction="below", action=action,
            quantity=quantity, price=Decimal(at), pricetype="LIMIT", product=product,
            leg_status=status,
        )],
    ))  # fmt: skip
    db_session.commit()
    db_session.remove()
    return number


@pytest.fixture(autouse=True)
def _no_gtt_is_left_in_the_sandbox(request):
    yield
    if "owner" in request.fixturenames:
        from database.sandbox_db import SandboxGTT, SandboxGTTLeg, db_session

        for table in (SandboxGTTLeg, SandboxGTT):
            table.query.delete()
        db_session.commit()
        db_session.remove()


def gtt_status() -> str:
    from database.sandbox_db import SandboxGTT, db_session

    db_session.remove()
    return SandboxGTT.query.filter_by(user_id=USER).one().gtt_status


SHARES_GTT = "Your SELL GTT for 10 (trigger ₹760.00)"


def test_l19_the_real_sandbox_cancels_his_waiting_gtt_before_its_exit(owner):
    hold(10, product="MIS")
    waits()
    rest("SELL", 10, product="MIS")
    answer = sender.exit_position(SHARES, 10, 1, 800.0)
    assert answer["outcome"] == c.SENT, answer
    assert answer["cancelled"] == f"{SHARES_GTT} and your SELL stop for 10 (trigger ₹760.00)"
    assert (held(), gtt_status()) == (0, "cancelled")
    assert sorted(orders()) == [("SELL", 10, "cancelled"), ("SELL", 10, "complete")]


def test_l16_a_sandbox_gtt_that_cannot_be_cancelled_holds_the_exit_and_spares_his_stop(
    owner, monkeypatch
):
    import services.sandbox_service as sandbox_service

    hold(10, product="MIS")
    waits()
    rest("SELL", 10, product="MIS")
    monkeypatch.setattr(sandbox_service, "sandbox_cancel_gtt_order",
                        lambda *_: (False, {"status": "error"}, 400))  # fmt: skip
    answer = sender.exit_position(SHARES, 10, 1, 800.0)
    assert (answer["outcome"], answer["message"]) == (c.OWN_RESTS, SHARES_GTT)
    assert held() == 10 and orders() == [("SELL", 10, "trigger pending")]


@pytest.mark.parametrize("not_his", [{"strategy": "My strategy"}, {"quantity": 20}])
def test_l20_the_real_sandbox_leaves_such_a_gtt_and_names_it_once_nothing_is_held(owner, not_his):
    hold(10, product="MIS")
    waits(**not_his)
    answer = sender.exit_position(SHARES, 10, 1, 800.0)
    assert (answer["outcome"], answer["cancelled"]) == (c.SENT, "")
    assert (held(), gtt_status()) == (0, "active")
    # What the service tells him is left behind (words.left_behind).
    assert sender.look(c.SANDBOX, [SHARES], 0)["positions"][0]["working"] == (
        f"Your SELL GTT for {not_his.get('quantity', 10)} (trigger ₹760.00) is still working."
    )


def test_l19_the_real_sandbox_leaves_the_protect_of_his_holding_alone(owner):
    hold(10, product="CNC")
    waits(strategy="Protect", product="CNC")
    answer = sender.exit_position(DELIVERY, 10, 1, 800.0)
    assert (answer["outcome"], answer["cancelled"], gtt_status()) == (c.SENT, "", "active")


def test_l17_a_sandbox_gtt_being_placed_this_moment_is_the_exit_and_not_for_ever(
    owner, monkeypatch
):
    monkeypatch.setattr(own_gtts, "FIRED", own_gtts._Fired())
    hold(10, product="MIS")
    waits(status="triggering")
    assert sender.exit_position(SHARES, 10, 1, 800.0)["outcome"] == c.BUSY
    assert held() == 10 and orders() == []
    monkeypatch.setattr(own_gtts, "FIRED_FOR_S", 0.0)  # it was left so: the stop still goes
    assert sender.exit_position(SHARES, 10, 1, 800.0)["outcome"] == c.SENT and held() == 0


@pytest.mark.parametrize(("placed", "outcome"), [(True, c.SENT), (False, c.BUSY)])
def test_l17_a_sandbox_gtt_that_goes_while_it_is_cancelled_is_not_called_cancelled(
    owner, monkeypatch, placed, outcome
):
    """``placed``: its order is in the sandbox's book already, so what it left is the server's to
    close; until then it is an exit on its way."""
    import services.sandbox_service as sandbox_service
    from database.sandbox_db import SandboxGTT, db_session

    monkeypatch.setattr(own_gtts, "FIRED", own_gtts._Fired())
    hold(10, product="MIS")
    waits()

    def goes(*_):
        row = SandboxGTT.query.filter_by(user_id=USER).one()
        row.gtt_status = "triggered"
        row.legs[0].leg_status = "triggered" if placed else "triggering"
        db_session.commit()
        return False, {"status": "error", "message": "not found"}, 404

    monkeypatch.setattr(sandbox_service, "sandbox_cancel_gtt_order", goes)
    answer = sender.exit_position(SHARES, 10, 1, 800.0)
    assert (answer["outcome"], answer["cancelled"]) == (outcome, "")
    assert held() == (0 if placed else 10)


def test_l19_a_sandbox_gtt_table_that_cannot_be_read_does_not_hold_a_stop_back(owner, monkeypatch):
    def broken(*_args):
        raise RuntimeError("database is locked")

    hold(10, product="MIS")
    monkeypatch.setattr(own_gtts, "_of_tables", broken)
    answer = sender.exit_position(SHARES, 10, 1, 800.0)
    assert (answer["outcome"], answer["gtts_unread"], held()) == (c.SENT, True, 0)
