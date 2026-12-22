"""A script that keeps sending under the kill switch never uses up the reads an exit needs (M5.13,
v0.26.0).

Every refused order had Upstox's positions and order lists read for it. Upstox allows 2,000 reads
in half an hour, so at ten orders a second an exit could soon neither be judged nor sized: its
reads waited for their turn, up to half an hour. Once ``MANY_REFUSED`` Live orders were refused in a
minute, the lists read for one order answer the next ones for ``LISTS_SHARED_S``, but only to
refuse: an order that may be an exit always has lists of its own. And a read of the gate's whose
turn is further away than its limit is refused at once instead of waited for.
"""

from __future__ import annotations

import threading

import pytest
from test_guard_gate import (  # noqa: F401 - fixtures
    CE,
    JOIN_S,
    ON,
    PE,
    TOKENS,
    book,
    broker,
    change,
    clock,
    order,
    refused_message,
    row,
    the_gate,
    working,
)

from sudarshan.guard import gate, rules, words


@pytest.fixture
def runaway(the_gate, book, clock):  # noqa: F811
    """The kill switch on, a CE long held, and a script that has just been refused a minute's
    worth of orders."""
    the_gate.set_state(ON)
    book.rows = [row(CE, 65)]
    for _n in range(gate.MANY_REFUSED):
        refused_message(broker().place(order("BUY", symbol=PE), "token"))
    book.calls.clear()
    return the_gate


def reads(book) -> int:  # noqa: F811
    return sum(book.calls.count(name) for name in ("rows", "order_rows", "trade_rows"))


def test_a_few_refused_orders_are_each_judged_on_their_own_lists(the_gate, book, clock):  # noqa: F811
    """An alert or two a minute: nothing is shared, so a position opened a moment ago is never
    missed."""
    the_gate.set_state(ON)
    for _n in range(gate.MANY_REFUSED):
        refused_message(broker().place(order("BUY", symbol=PE), "token"))
    assert reads(book) == 2 * gate.MANY_REFUSED


def test_a_runaway_costs_the_reads_of_one_order_in_five_seconds(runaway, book, clock):  # noqa: F811
    """1,800 orders in three minutes over two contracts and every side that opens: some 70 reads
    and not 3,600, for as long as it goes on."""
    upstox = broker()
    for n in range(1800):
        symbol, side = ((PE, "BUY"), (PE, "SELL"), (CE, "BUY"))[n % 3]
        message = refused_message(upstox.place(order(side, symbol=symbol), "token"))
        assert message.startswith("New orders are refused: the kill switch is on")
        clock.now += 0.1
    assert upstox.reached == []
    assert reads(book) <= 2 * (180 / gate.LISTS_SHARED_S + 1)


def test_an_exit_in_the_middle_of_it_is_judged_on_its_own_lists_and_goes(runaway, book, clock):  # noqa: F811
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    book.calls.clear()
    upstox = broker()
    assert upstox.place(order("SELL", 65), "token")[2] == "OID0"
    assert book.calls.count("order_rows") == 1  # its own, whatever was just read
    # and one the position no longer covers is refused, on its own lists again
    said = refused_message(upstox.place(order("SELL", 65), "token"))
    assert said.startswith("An exit for NIFTY 25900 CE is already on its way")
    assert len(upstox.reached) == 1


def test_nothing_is_let_go_on_shared_lists(runaway, book, clock):  # noqa: F811
    """The lists just read show the long; it was closed in the Upstox app since. The order that
    would close it is judged on lists of its own, which show nothing held."""
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    book.rows = [row(CE, 0)]
    upstox = broker()
    said = refused_message(upstox.place(order("SELL", 65), "token"))
    assert said.startswith("New orders are refused: the kill switch is on")
    assert upstox.reached == []


def test_a_position_opened_since_waits_five_seconds_for_a_script_and_not_for_the_owner(
    runaway,
    book,  # noqa: F811
    clock,  # noqa: F811
    monkeypatch,
):
    """A resting GTT fills at Upstox a second after the lists were read. The script's exit is
    refused until they are read again; the owner's own tap on the phone is never judged on them."""
    refused_message(broker().place(order("BUY", symbol=CE), "token"))
    book.rows = [row(CE, 65), row(PE, 65)]
    clock.now += 1
    upstox = broker()
    refused_message(upstox.place(order("SELL", symbol=PE), "token"))
    monkeypatch.setattr(gate, "_from_app", lambda: True)
    assert upstox.place(order("SELL", symbol=PE), "token")[2] == "OID0"
    monkeypatch.setattr(gate, "_from_app", lambda: False)
    clock.now += gate.LISTS_SHARED_S
    book.rows = [row(CE, 65), row(PE, 130)]
    assert upstox.place(order("SELL", symbol=PE), "token")[2] == "OID1"


def test_an_order_the_lists_leave_in_doubt_reads_its_own(runaway, book, clock):  # noqa: F811
    """A row that does not add up with the fills: not known, so never decided from shared lists."""
    sale = {
        "instrument_token": TOKENS[(PE, "NFO")],
        "product": "I",
        "transaction_type": "SELL",
        "status": "complete",
        "filled_quantity": None,
        "order_id": "9",
    }
    book.rows, book.order_rows = [row(CE, 65), row(PE, 65)], [sale]
    clock.now += gate.LISTS_SHARED_S + 1
    refused_message(broker().place(order("BUY", symbol=CE), "token"))
    book.calls.clear()
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    assert book.calls.count("order_rows") == 1


def test_another_accounts_lists_and_old_ones_answer_nothing(runaway, book, clock):  # noqa: F811
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    book.calls.clear()
    refused_message(broker().place(order("BUY", symbol=PE), "another session's token"))
    assert book.calls.count("order_rows") == 1
    clock.now += gate.LISTS_SHARED_S + 0.1
    refused_message(broker().place(order("BUY", symbol=PE), "another session's token"))
    assert book.calls.count("order_rows") == 2


def test_after_a_quiet_minute_every_order_reads_its_own_again(runaway, book, clock):  # noqa: F811
    clock.now += gate.MANY_WITHIN_S + 1
    for _n in range(3):
        refused_message(broker().place(order("BUY", symbol=PE), "token"))
    assert book.calls.count("order_rows") == 3


def test_a_change_to_a_working_entry_shares_them_too(runaway, book, clock):  # noqa: F811
    """A trailing script that keeps moving its entry nearer: the order itself is read each time,
    the position's lists are not."""
    book.orders["E1"] = working(rules.BUY, 65, price=95.0)
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    book.calls.clear()
    for _n in range(5):
        body, status = broker().modify(change("E1", 65, 99.0), "token")
        assert status == 403 and "kill switch is on" in body["message"]
    assert reads(book) == 0 and book.calls.count("orders") == 5


def test_a_runaway_of_baskets_is_one_too(the_gate, book, clock):  # noqa: F811
    """A basket of four entries, sent again and again: its legs are judged before any is sent."""
    the_gate.set_state(ON)
    legs = [gate._upstox_place(order("BUY", symbol=s), "token") for s in (PE, CE, PE, CE)]
    for _n in range(100):
        index, refusal = the_gate.check_together(legs)
        assert index == 0 and refusal.refused
    assert reads(book) == 2 * gate.MANY_REFUSED


def test_a_locked_day_shares_them_as_the_kill_switch_does(the_gate, book, clock, risk_store):  # noqa: F811
    from sudarshan.guard import daily

    day = daily.day_of(gate.datetime.now(gate.UTC)).isoformat()
    risk_store.lock_day("live", day, -5000.0, 4000.0)
    book.rows = [row(CE, 65)]
    for _n in range(gate.MANY_REFUSED + 50):
        said = refused_message(broker().place(order("BUY", symbol=PE), "token"))
        assert said.startswith("New orders are refused for today")
    assert reads(book) == 2 * gate.MANY_REFUSED + 0


def test_orders_at_once_never_mix_the_lists_of_two_reads(runaway, book, clock):  # noqa: F811
    """Barrier: 16 orders at once during a runaway, half of them exits of the long. No entry goes,
    and the exits take the 65 once."""
    refused_message(broker().place(order("BUY", symbol=PE), "token"))
    upstox = broker()
    barrier = threading.Barrier(16, timeout=30)
    answers: list = []

    def send(n):
        barrier.wait()
        one = order("SELL", 65) if n % 2 else order("BUY", symbol=PE)
        answers.append((n % 2, upstox.place(one, "token")[2]))

    threads = [threading.Thread(target=send, args=(n,)) for n in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(JOIN_S)
    assert len(answers) == 16
    assert [ref for exits, ref in answers if not exits] == [None] * 8
    assert len([ref for exits, ref in answers if exits and ref]) == 1
    assert [data["action"] for _kind, data in upstox.reached] == ["SELL"]


# -- An exit's read never waits long for its turn ------------------------------------------------


@pytest.fixture
def used_up(monkeypatch):
    """Upstox's half hour of reads, used up a minute ago: the next turn is 29 minutes away."""
    from types import SimpleNamespace

    from broker.upstox.api import rate_limiter

    slept: list[float] = []
    now = [10_000.0]
    fake = SimpleNamespace(
        time=lambda: now[0], monotonic=lambda: now[0], sleep=lambda s: slept.append(s)
    )
    monkeypatch.setattr(rate_limiter, "time", fake)
    pacer = rate_limiter.SlidingWindowLimiter("standard", 45, 475, 100)
    for _n in range(100):
        pacer.reserve()
    now[0] += 60
    monkeypatch.setitem(rate_limiter._LIMITERS, "standard", pacer)
    return SimpleNamespace(pacer=pacer, slept=slept)


def test_a_read_with_a_limit_is_refused_at_once_when_its_turn_is_further_away(used_up):
    from broker.upstox.api import rate_limiter
    from sudarshan.guard import readers
    from utils.broker_backpressure import BrokerBusyError

    with readers.limited(), pytest.raises(BrokerBusyError) as refused:
        rate_limiter.apply_rate_limit("standard")
    assert "Try again in about 29 minutes" in str(refused.value)
    assert used_up.slept == [] and used_up.pacer.depth() == 100  # its turn was given back
    rate_limiter.apply_rate_limit("standard")  # any other read waits its turn, as it did
    assert used_up.slept == [1740.0]


def test_a_read_with_a_limit_waits_a_turn_that_comes_in_time(monkeypatch, used_up):
    from broker.upstox.api import rate_limiter
    from sudarshan.guard import readers

    pacer = rate_limiter.SlidingWindowLimiter("standard", 2, 475, 1900)
    monkeypatch.setitem(rate_limiter._LIMITERS, "standard", pacer)
    with readers.limited():
        for _n in range(3):
            rate_limiter.apply_rate_limit("standard")
    assert used_up.slept == [1.0]


def test_the_order_pacer_keeps_no_read_limit(monkeypatch, used_up):
    """The kill switch cancels inside ``limited``: a cancel still waits its turn."""
    from broker.upstox.api import rate_limiter
    from sudarshan.guard import readers

    pacer = rate_limiter.SlidingWindowLimiter("order", 1, 1, 1900, kind="order")
    monkeypatch.setitem(rate_limiter._LIMITERS, "order", pacer)
    with readers.limited():
        rate_limiter.apply_rate_limit("order")
        rate_limiter.apply_rate_limit("order")
    assert used_up.slept == [60.0]


def test_with_no_reads_left_an_exit_is_answered_at_once_and_told_where_to_close(
    risk_store, monkeypatch, used_up
):
    """The real readers over the real pacer: under the kill switch the exit is refused with the
    way out, in no time; it hung for 29 minutes."""
    from broker.upstox.api import order_api
    from sudarshan.guard import flag

    fresh = gate.Gate(store=risk_store)
    fresh.set_state(ON)
    monkeypatch.setattr(gate, "GATE", fresh)
    monkeypatch.setenv(flag.ENV, "on")
    monkeypatch.setenv("BROKER_API_KEY", "fake")
    monkeypatch.setattr(order_api, "get_token", lambda symbol, exchange: "NSE_FO|1001")
    monkeypatch.setattr(
        order_api, "get_httpx_client", lambda: pytest.fail("nothing may be sent or read")
    )
    order_api._POSITION_BOOK.invalidate("used-up-token")
    said = refused_message(broker().place(order("SELL", 65), "used-up-token"))
    assert said == words.book_unreadable("live", gate._hhmm(ON.since), locked=None)
    assert "Upstox app" in said and used_up.slept == []
