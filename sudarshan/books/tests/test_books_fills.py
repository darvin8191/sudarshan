"""What the positions book does not show yet, from the order book's fills (M6.9, N2 and N4).

The golden vectors in fill_vectors.json are raw Upstox rows (a short-term positions row and the
day's order book rows) with the figures sudarshan.books.fills must work out from them.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sudarshan.books import fills

VECTORS = json.loads((Path(__file__).parent / "fill_vectors.json").read_text())["cases"]
IST = timezone(timedelta(hours=5, minutes=30))


def now_of(case):
    """The moment a vector is read at, in epoch seconds; None for one with no clock."""
    if not case.get("now"):
        return None
    return datetime.strptime(case["now"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST).timestamp()


def stamp(at):
    """An epoch moment as Upstox writes a time."""
    return datetime.fromtimestamp(at, IST).strftime("%Y-%m-%d %H:%M:%S")


@pytest.mark.parametrize("case", VECTORS, ids=[case["name"] for case in VECTORS])
def test_golden_vectors(case):
    held = fills.held_by_product(case["positions"], case["orders"], case["token"], now_of(case))
    assert held == case["held"]
    overdue = fills.row_overdue(case["positions"], case["orders"], case["token"], now_of(case))
    assert overdue is (case.get("row") == "overdue")


@pytest.mark.parametrize("case", VECTORS, ids=[case["name"] for case in VECTORS])
def test_held_for_and_held_each_agree_with_the_vectors(case):
    held = case["held"]
    for product in ("I", "D"):
        expected = None if held is None else held.get(product, 0)
        found = fills.held_for(
            case["positions"], case["orders"], case["token"], product, now_of(case)
        )
        assert found == expected
    each = fills.held_each(case["positions"], case["orders"])
    expected_each = [
        None if held is None else held.get(row["product"]) for row in case["positions"]
    ]
    assert each == expected_each


ORDER_FIELDS = {
    "order_id", "exchange_order_id", "instrument_token", "exchange", "tradingsymbol", "product",
    "transaction_type", "order_type", "status", "status_message", "quantity", "filled_quantity",
    "pending_quantity", "price", "trigger_price", "average_price", "validity", "is_amo",
    "order_timestamp", "exchange_timestamp",
}  # fmt: skip


def test_every_positions_row_is_one_upstox_could_show():
    """quantity = overnight + day buys - day sells, as of the moment the row was taken (L5)."""
    rows = [row for case in VECTORS for row in case["positions"]]
    assert rows
    for row in rows:
        assert row["quantity"] == (
            row["overnight_quantity"] + row["day_buy_quantity"] - row["day_sell_quantity"]
        ), row


def test_every_order_row_carries_upstox_s_raw_fields():
    orders = [order for case in VECTORS for order in case["orders"] or []]
    assert orders
    for order in orders:
        assert ORDER_FIELDS <= set(order), (ORDER_FIELDS - set(order), order)


def test_the_vectors_cover_the_shapes_the_review_asked_for():
    names = " | ".join(case["name"] for case in VECTORS)
    for shape in ("carried overnight", "CNC", "short", "MCX", "after-market", "converted"):
        assert shape in names, shape
    products = {row["product"] for case in VECTORS for row in case["positions"]}
    assert products == {"I", "D"}
    assert any(row["overnight_quantity"] for case in VECTORS for row in case["positions"])


def _row(**fields):
    return {"instrument_token": "T", "product": "I", "quantity": 65, "day_buy_quantity": 0,
            "day_sell_quantity": 0, **fields}  # fmt: skip


def _order(**fields):
    return {"instrument_token": "T", "product": "I", "transaction_type": "SELL",
            "filled_quantity": 0, **fields}  # fmt: skip


@pytest.mark.parametrize(
    "positions,orders",
    [
        ([{k: v for k, v in _row().items() if k != "day_buy_quantity"}], []),
        ([{k: v for k, v in _row().items() if k != "day_sell_quantity"}], []),
        ([_row(day_buy_quantity="x")], []),
        ([_row(day_sell_quantity=-1)], []),
        ([_row(quantity=None)], []),
        ([_row(product="")], []),
        ([_row(), _row()], []),  # two rows for one product
        ([_row()], [{k: v for k, v in _order().items() if k != "filled_quantity"}]),
        ([_row()], [_order(transaction_type="")]),
        ([_row()], [_order(product="")]),
    ],
    ids=["no day buys", "no day sells", "day buys not a number", "negative day sells",
         "no quantity", "no product", "two rows", "order without filled quantity",
         "order without side", "order without product"],
)  # fmt: skip
def test_malformed_rows_cannot_be_worked_out(positions, orders):
    assert fills.held_by_product(positions, orders, "T") is None


def test_quantities_sent_as_text_are_read():
    row = _row(quantity="130")
    order = _order(filled_quantity="65")
    assert fills.held_by_product([row], [order], "T") == {"I": 65}


def test_an_order_of_another_instrument_without_a_filled_quantity_is_ignored():
    order = {"instrument_token": "OTHER", "product": "I", "transaction_type": "SELL"}
    assert fills.held_by_product([_row()], [order], "T") == {"I": 65}


def test_no_clock_is_involved(monkeypatch):
    """The figure depends on the rows alone, however long the positions book has lagged."""
    import time

    case = VECTORS[1]
    monkeypatch.setattr(time, "monotonic", lambda: 1e9)
    assert fills.held_by_product(case["positions"], case["orders"], case["token"]) == case["held"]


def test_the_module_adds_no_field_to_what_the_api_returns():
    """It reads Upstox's raw rows inside the broker module and returns plain numbers."""
    case = VECTORS[1]
    before = json.dumps(case, sort_keys=True)
    fills.held_by_product(case["positions"], case["orders"], case["token"])
    assert json.dumps(case, sort_keys=True) == before


def test_a_single_product_whose_row_shows_more_than_the_order_book_is_never_nets_compared():
    """Nothing was converted with one product, so a row that shows more than the order book does
    is a book that does not add up, even when the nets happen to agree."""
    row = {"instrument_token": "T", "product": "I", "quantity": 55, "day_buy_quantity": 65,
           "day_sell_quantity": 10}  # fmt: skip
    orders = [
        {"instrument_token": "T", "product": "I", "transaction_type": "BUY", "filled_quantity": 60},
        {"instrument_token": "T", "product": "I", "transaction_type": "SELL", "filled_quantity": 5},
    ]
    assert fills.held_by_product([row], orders, "T") is None


@pytest.mark.parametrize("reverse", [False, True])
def test_an_order_listed_twice_is_one_order(reverse):
    """M5.13 (v0.26.0): the buy of a position held now, listed twice while the row does not show
    it yet. Counted twice, it read as 130 held and an exit sold twice the 65; the row that shows
    the larger fill counts, whichever comes first."""
    behind = _row(quantity=0)
    buy = {"instrument_token": "T", "product": "I", "transaction_type": "BUY", "order_id": "7",
           "status": "complete", "exchange": "NFO", "tradingsymbol": "X"}  # fmt: skip
    twice = [{**buy, "filled_quantity": 65}, {**buy, "filled_quantity": 0, "status": "open"}]
    orders = twice[::-1] if reverse else twice
    assert fills.held_by_product([behind], orders, "T") == {"I": 65}
    assert fills.held_each([behind], orders) == [65]
    at = 1_800_000_000.0
    lately = [{**order, "exchange_timestamp": stamp(at)} for order in orders]
    assert fills.unlisted_nets([], lately, at + 5) == [("NFO", "X", "T", "I", 65)]
    # a second order of the same size is another order
    other = {**buy, "filled_quantity": 65, "order_id": "8"}
    assert fills.held_by_product([behind], [*orders, other], "T") == {"I": 130}


def test_orders_with_no_id_are_each_their_own():
    buy = {"instrument_token": "T", "product": "I", "transaction_type": "BUY",
           "filled_quantity": 65}  # fmt: skip
    assert fills.each_once([buy, dict(buy), {**buy, "order_id": ""}, None]) == [
        buy, buy, {**buy, "order_id": ""}, None,
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("orders", "bought", "sold"),
    [
        ([], 0, 0),
        ([_order(filled_quantity=65)], 0, 65),
        ([_order(transaction_type="BUY", filled_quantity=65, product="D"),
          _order(transaction_type="buy", filled_quantity="130"), _order(filled_quantity=65)], 195, 65),
        ([_order(transaction_type="BUY", filled_quantity=65, order_id="7"),
          _order(transaction_type="BUY", filled_quantity=65, order_id="7")], 65, 0),
        ([_order(instrument_token="OTHER", transaction_type="BUY", filled_quantity=65)], 0, 0),
        ([_order(instrument_token="OTHER", filled_quantity=None, status="open"), None], 0, 0),
        ([_order(filled_quantity=None, status="rejected")], 0, 0),
        ([_order(filled_quantity=None, status="open")], None, None),
        ([_order(transaction_type="", filled_quantity=65)], None, None),
    ],
    ids=["none", "one", "in two products", "one listed twice", "another contract's",
         "another's that says nothing", "rejected", "it does not say how much", "nor on which side"],
)  # fmt: skip
def test_what_has_filled_today_on_one_side(orders, bought, sold):
    """v0.30.0: more on the side that opened a position is a new trade (`stop_done._opened`)."""
    assert fills.filled_today(orders, "T", "BUY") == bought
    assert fills.filled_today(orders, "T", "SELL") == sold


# -- v0.27.0: a row that is missing, not late (the vectors the phone's rule reads too) ------------

OVERDUE = json.loads((Path(__file__).parent / "vectors" / "row_overdue.json").read_text())


def _overdue_rows(case, now):
    """One shared case as Upstox's raw rows: a positions row when it is listed, and an order a
    fill, filled so many seconds before ``now``."""
    positions = [_row(quantity=0)] if case["listed"] else []
    orders = [
        _order(
            order_id=str(number),
            exchange=case["exchange"],
            status="complete" if filled is None else "",
            filled_quantity=filled,
            exchange_timestamp=None if ago is None else stamp(now - ago),
        )
        for number, (filled, ago) in enumerate(case["fills"])
    ]
    return positions, orders


@pytest.mark.parametrize("case", OVERDUE["cases"], ids=[c["name"] for c in OVERDUE["cases"]])
def test_a_missing_row_follows_the_vectors_the_phone_reads(case):
    now = 1_800_000_000.0
    positions, orders = _overdue_rows(case, now)
    assert fills.row_overdue(positions, orders, "T", now) is case["overdue"]
    if case["overdue"]:
        assert fills.held_by_product(positions, orders, "T", now) is None
        assert [held for *_names, held in fills.unlisted_nets(positions, orders, now)] == [None]
    # with no clock a fill and no row are never read as a position, except a share's
    filled = any(quantity for quantity, _ago in case["fills"])
    cash = case["exchange"] in fills.CASH_EXCHANGES
    assert fills.row_overdue(positions, orders, "T", None) is (
        filled and not case["listed"] and not cash
    )


def test_the_vectors_name_the_time_the_code_waits_and_both_answers():
    assert OVERDUE["shows_within_s"] == fills.SHOWS_WITHIN_S
    assert {case["overdue"] for case in OVERDUE["cases"]} == {True, False}
    assert {case["exchange"] for case in OVERDUE["cases"]} >= {"NFO", "NSE", "BSE"}


def test_the_guard_s_witness_and_the_books_wait_the_same_time():
    from sudarshan.guard import witness

    assert witness.SHOWS_WITHIN_S is fills.SHOWS_WITHIN_S and witness._age is fills.age
