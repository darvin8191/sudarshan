# ruff: noqa: F811 - pytest fixtures are imported, then named as arguments
"""The gate lets a true exit through on what Upstox's lists show together, and nothing else
(M5.13, README.md's table of cases).

A position Upstox's list does not show read as flat, so under the kill switch or on a locked day
its exit was refused as an opening order and had to be closed from the Upstox app. Every case of
witness_vectors.json goes through the real decorators here, under the kill switch and on a locked
day: how much of the order goes, and what a refusal says. On v0.25.1 the exits of B2, B3, B6, B7,
B13 and B14 were refused and A4's was halved, and the orders of A5, A8, A10, A11, E2 and E3 went
although nothing was held.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from guard_world import both
from test_guard_gate import (  # noqa: F401 - fixtures
    ON,
    TOKENS,
    book,
    broker,
    order,
    refused_message,
    the_gate,
)
from test_guard_witness import CASES, NOW

from sudarshan.guard import daily, gate, readers, rules, witness, words
from sudarshan.guard.store import KillSwitchState

CE, PE = "NIFTY27OCT2625900CE", "NIFTY27OCT2625900PE"
BY_ID = {case["id"]: case for case in CASES}


@pytest.fixture
def now(monkeypatch):
    """The gate's clock at the moment the cases are written for."""
    clock = SimpleNamespace(at=1000.0)
    fake = SimpleNamespace(monotonic=lambda: clock.at, time=lambda: NOW + clock.at - 1000.0)
    monkeypatch.setattr(gate, "time", fake)
    monkeypatch.setitem(TOKENS, ("RELIANCE", "NSE"), "NSE_EQ|R")
    return clock


def _lay_out(book, case: dict) -> None:
    book.rows, book.fail = case["rows"], set()
    for name, rows in (("order_rows", case["orders"]), ("trade_rows", case["trades"])):
        if rows is None:
            book.fail.add(name)
        else:
            setattr(book, name, rows)


def _switch_on(the_gate, risk_store):
    the_gate.set_state(ON)


def _day_locked(the_gate, risk_store):
    the_gate.set_state(KillSwitchState())
    risk_store.save_settings("owner", **both(daily_loss_limit=4000.0))
    day = daily.day_of(gate.datetime.now(gate.UTC)).isoformat()
    risk_store.lock_day("live", day, -4200.0, 4000.0)


REFUSING = {"the kill switch": _switch_on, "a locked day": _day_locked}


@pytest.mark.parametrize("state", REFUSING)
@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_the_table_of_cases_through_the_gate(the_gate, risk_store, book, now, case, state):
    REFUSING[state](the_gate, risk_store)
    _lay_out(book, case)
    upstox = broker()
    asked = case["order"]
    answer = upstox.place(order(asked["action"], asked["quantity"], asked["symbol"],
                                asked["product"], asked["exchange"]), "token")  # fmt: skip
    sent = sum(int(data["quantity"]) for _what, data in upstox.reached)
    assert sent == case["sent"], case["name"]
    assert ("trade_rows" in book.calls) is case["asks_trades"], case["name"]
    if sent:
        assert answer[2] == "OID0"
        if sent < asked["quantity"]:
            assert answer[1]["sent_quantity"] == sent
        return
    said = refused_message(answer)
    doubted = "SUDARSHAN could not tell whether it is an exit" in said
    assert doubted is bool(case["doubt"]), said
    if doubted:
        assert said.endswith("For an urgent exit, use the Upstox app.")


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_what_goes_never_passes_what_a_list_shows_is_held(the_gate, book, now, case):
    """The invariant behind the table: whatever is sent under the switch is on the side that
    closes, and no more than one of Upstox's own lists shows held."""
    the_gate.set_state(ON)
    _lay_out(book, case)
    if case["order"]["product"] == "CNC":
        return  # a delivery sale can only sell shares held; Upstox refuses one beyond them
    token = TOKENS[(case["order"]["symbol"], case["order"]["exchange"])]
    product = rules.position_product("live", case["order"]["product"])
    shown = rules.upstox_position(case["rows"], token, product)
    filled = 0
    for each in witness.as_orders(case["trades"] or []) + (case["orders"] or []):
        if each["instrument_token"] == token and each["product"] == product:
            filled += abs(each["filled_quantity"] or 0)
    assert case["sent"] <= abs(shown) + filled


# -- one order filled in several trades (review of v0.26.0, finding 1) ------------------------------


@pytest.mark.parametrize("state", REFUSING)
def test_a_sale_in_two_trades_leaves_nothing_to_sell(the_gate, risk_store, book, now, state):
    """Long 100 still listed, sold by one order as 60 and 40, the order list unread. Each trade
    was read as an order, one row an order id was kept, and 40 read as held: SELL 40 went and
    opened a short while new risk was refused."""
    REFUSING[state](the_gate, risk_store)
    _lay_out(book, BY_ID["A16"])
    upstox = broker()
    for quantity in (40, 60, 100):
        said = refused_message(upstox.place(order("SELL", quantity), "token"))
        assert "SUDARSHAN could not tell whether it is an exit" not in said  # it is known: flat
    assert upstox.reached == []


@pytest.mark.parametrize("state", REFUSING)
def test_a_buy_in_three_trades_is_exited_whole(the_gate, risk_store, book, now, state):
    """75 bought as three trades of 25, not listed yet, the order list unread: 25 went and 50
    were refused as opening a position."""
    REFUSING[state](the_gate, risk_store)
    _lay_out(book, BY_ID["B16"])
    upstox = broker()
    _res, body, ref = upstox.place(order("SELL", 75), "token")
    assert ref == "OID0" and [data["quantity"] for _what, data in upstox.reached] == ["75"]
    assert "risk_note" not in body


# -- what a refusal says ---------------------------------------------------------------------------


def _said(the_gate, book, case_id: str, **changes) -> str:
    the_gate.set_state(ON)
    case = {**BY_ID[case_id], **changes}
    _lay_out(book, case)
    asked = case["order"]
    return refused_message(
        broker().place(
            order(asked["action"], asked["quantity"], asked["symbol"], asked["product"]), "token"
        )
    )


def test_neither_list_read_says_so_and_what_to_do(the_gate, book, now):
    assert _said(the_gate, book, "B8") == (
        "This order was refused: the kill switch is on since 10:42, and SUDARSHAN could not tell "
        "whether it is an exit. Upstox's positions do not show NIFTY 25900 CE as MIS, and your "
        "orders and trades could not be read to check. Try again in a few seconds. For an urgent "
        "exit, use the Upstox app."
    )


def test_lists_that_do_not_agree_say_so(the_gate, book, now):
    assert _said(the_gate, book, "B4") == (
        "This order was refused: the kill switch is on since 10:42, and SUDARSHAN could not tell "
        "whether it is an exit. Upstox's positions and orders do not agree on how much NIFTY "
        "25900 CE you hold as MIS. Try again in a minute. For an urgent exit, use the Upstox app."
    )


def test_what_may_have_been_converted_names_the_exit_that_goes_now(the_gate, book, now):
    """The way out inside SUDARSHAN: what is held in the product Upstox does list."""
    assert _said(the_gate, book, "C1") == (
        "This order was refused: the kill switch is on since 10:42, and SUDARSHAN could not tell "
        "whether it is an exit. NIFTY 25900 CE was traded today as MIS, but Upstox's positions "
        "show it only as NRML: it may have been converted. To exit now, sell up to 65 as NRML. "
        "Check Positions and try again in a minute. For an urgent exit, use the Upstox app."
    )
    # and that exit does go, on the same books
    upstox = broker()
    assert upstox.place(order("SELL", 65, CE, "NRML"), "token")[2] == "OID0"
    said = _said(the_gate, book, "C3")
    assert "show it only in another product: it may have been converted. Check Positions" in said


def test_a_state_that_cannot_be_read_says_the_same(risk_store, the_gate, book, now, monkeypatch):
    def broken():
        raise OSError("disk")

    monkeypatch.setattr(risk_store, "state", broken)
    _lay_out(book, BY_ID["B8"])
    said = refused_message(broker().place(order("SELL", 65), "token"))
    assert said.startswith(
        "This order was refused: SUDARSHAN could not read whether the kill switch is on, and "
        "SUDARSHAN could not tell whether it is an exit."
    )


def test_a_cut_in_doubt_does_not_say_the_rest_would_have_opened_a_position(the_gate, book, now):
    """Half of a converted position is still shown and surely held; the rest may be held too."""
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["A12"])
    upstox = broker()
    _res, body, ref = upstox.place(order("SELL", 130, CE, "NRML"), "token")
    assert ref == "OID0" and [d["quantity"] for _, d in upstox.reached] == ["65"]
    assert body["risk_note"].startswith(
        "Only part of this order was sent: sell 65 of NIFTY 25900 CE. The other 65 were refused, "
        "because Upstox's positions and orders do not agree on whether you hold more, and the "
        "kill switch is on since 10:42."
    )


def test_the_history_keeps_what_was_in_doubt(the_gate, risk_store, book, now):
    _said(the_gate, book, "C1")
    the_gate.flush_notes()
    (entry,) = risk_store.history()
    assert (
        entry.detail["doubt"] == witness.CONVERTED and entry.detail["code"] == "KILL_SWITCH_ACTIVE"
    )


# -- the same reading everywhere the gate judges ---------------------------------------------------


def test_a_stop_moved_nearer_on_an_unlisted_position_goes(the_gate, book, now):
    """A change to a working exit is judged on the same reading: on v0.25.1 it was refused."""
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["B2"])
    book.orders["S1"] = readers.Working(
        rules.WorkingOrder(rules.SELL, 0, rules.OrderTerms(65, "SL-M", 0.0, 90.0)),
        "NFO", CE, "I", TOKENS[(CE, "NFO")], final=False,
    )  # fmt: skip
    upstox = broker()
    change = {"orderid": "S1", "quantity": "65", "pricetype": "SL-M", "trigger_price": "95"}
    assert upstox.modify(change, "token")[1] == 200
    _lay_out(book, BY_ID["B8"])
    body, status = upstox.modify(change, "token")
    assert status == 403 and body["message"].startswith("This change was refused: ")


def test_a_single_gtt_stop_on_an_unlisted_position_goes(the_gate, book, now):
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["B2"])
    upstox = broker()
    assert upstox.gtt_place(order("SELL", 65, trigger_type="SINGLE"), "token")[2] == "GTT-1"


def test_a_basket_carrying_an_unlisted_exit_is_not_held_back_by_it(the_gate, book, now):
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["B2"])
    exits = [gate._upstox_place(order("SELL", 65), "token")]
    assert the_gate.check_together(exits) is None
    _lay_out(book, BY_ID["B8"])
    index, refusal = the_gate.check_together(exits)
    assert index == 0 and "could not tell whether it is an exit" in refusal.words


def test_an_exit_waiting_at_the_pacer_is_told_by_the_trade_list(the_gate, book, now):
    """Decision c: an exit let through unjudged before the switch went on is judged while it
    waits. With the order list unread it was withdrawn; the trade list now shows it is one."""
    _lay_out(book, BY_ID["B2"])
    book.cached = []
    for case_id, goes in (("B2", True), ("B8", False)):
        _lay_out(book, BY_ID[case_id])
        exits = gate.Order(gate.LIVE, gate.PLACE, "NFO", CE, "MIS", rules.SELL, 65, "token")
        with the_gate._lock:
            token = the_gate._register(exits, None, gate.time.monotonic())
        the_gate.set_state(ON)
        assert (the_gate.send_refusal(token) is None) is goes, case_id


def test_an_exit_sent_a_moment_ago_still_counts_against_an_unlisted_position(the_gate, book, now):
    """The claims hold on this reading as on any: the second exit is refused, not sent beside."""
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["B2"])
    book.fail.add("statuses")
    upstox = broker()
    assert upstox.place(order("SELL", 65), "token")[2] == "OID0"
    assert "already on its way" in refused_message(upstox.place(order("SELL", 65), "token"))


# -- a positions list kept from before --------------------------------------------------------------


def test_a_kept_list_is_judged_for_the_order_s_own_instrument(the_gate, book, now):
    """The positions cannot be read now. One instrument that does not add up (a conversion) kept
    every other exit from being judged on the kept list; now only its own orders are."""
    the_gate.set_state(ON)
    listed = {**BY_ID["A1"]["rows"][0], "instrument_token": TOKENS[(PE, "NFO")]}
    bought = {**BY_ID["A1"]["orders"][0], "order_id": "9", "instrument_token": TOKENS[(PE, "NFO")]}
    _lay_out(book, BY_ID["A8"])
    book.rows = [*BY_ID["A8"]["rows"], listed]
    book.order_rows = [*BY_ID["A8"]["orders"], bought]
    upstox = broker()
    refused_message(upstox.place(order("BUY", 65, CE), "token"))  # reads and keeps the list
    book.fail.add("rows")
    now.at += 60
    assert upstox.place(order("SELL", 65, PE), "token")[2] == "OID0"
    said = refused_message(upstox.place(order("SELL", 65, CE, "NRML"), "token"))
    assert "your positions could not be read from Upstox" in said


def test_a_kept_list_and_an_unread_order_list_are_corrected_by_the_trades(the_gate, book, now):
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["A4"])
    upstox = broker()
    refused_message(upstox.place(order("BUY", 65), "token"))
    book.fail.add("rows")
    now.at += 60
    assert upstox.place(order("SELL", 130), "token")[2] == "OID0"


# -- limits only: nothing refuses new risk ------------------------------------------------------------


def test_a_limit_s_refusal_in_doubt_adds_the_way_out(the_gate, risk_store, book, now):
    the_gate.set_state(KillSwitchState())
    risk_store.save_settings("owner", **both(size_on=True, max_lots_fo=1))
    book.lot_size = lambda symbol, exchange: 65.0
    _lay_out(book, BY_ID["B8"])
    said = refused_message(broker().place(order("SELL", 130), "token"))
    assert said.startswith("This order is 2 lots of NIFTY 25900 CE; your limit is 1 lot per F&O")
    assert said.endswith(words.IF_IT_IS_AN_EXIT)
    _lay_out(book, BY_ID["B9"])
    said = refused_message(broker().place(order("SELL", 130), "token"))
    assert said.endswith("Nothing was sent.")


def test_an_ordinary_order_costs_no_read_of_the_trade_list(the_gate, book, now):
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["A1"])
    upstox = broker()
    assert upstox.place(order("SELL", 65), "token")[2] == "OID0"
    assert book.calls.count("rows") == 1 and book.calls.count("order_rows") == 1
    assert "trade_rows" not in book.calls


# -- delivery -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("product", ["CNC", "NRML"])
def test_shares_sold_from_holdings_are_not_a_short_to_cover(the_gate, book, now, product):
    """10 shares sold from holdings show as -10 (product D). Buying them back is new risk; on
    v0.25.1 it was read as covering a short and went under the kill switch. NRML in cash is the
    same order at Upstox."""
    the_gate.set_state(ON)
    _lay_out(book, BY_ID["E2"])
    upstox = broker()
    refused_message(upstox.place(order("BUY", 10, "RELIANCE", product, "NSE"), "token"))
    assert upstox.place(order("SELL", 10, "RELIANCE", product, "NSE"), "token")[2] == "OID0"
