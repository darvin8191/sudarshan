"""An order left working when its position closed, cancelled by itself (M5.20, N10.4): every row of
the table through Upstox's real reader and cancel, and through the sandbox's, then what must
never happen. Only the HTTP client is faked, and it refuses every request but the reads and the
one cancel (leftover_world.py)."""

from __future__ import annotations

import re
import threading
from dataclasses import replace
from pathlib import Path

import httpx
import leftover_world as world
import pytest
from leftover_table import CASES, LIMIT, STOP, Case, S, entry, order

from sudarshan.books import exit_guard, leftover_books, leftover_cancel, order_flags
from sudarshan.books import leftover_rule as rule

BY_NAME = {case.name: case for case in CASES}
PAIR = BY_NAME["the target fills and closes the position: the stop is cancelled"]
#: The sandbox fills an order whole and keeps no conversion, no order of Upstox's own app and no
#: status between two others: the rows it cannot hold are Upstox's alone.
SANDBOX_CASES = [
    case for case in CASES
    if not case.converted
    and all(each.by not in (rule.UPSTOX_APP, rule.UNKNOWN) or each.linked for each in case.orders)
    and all(each.state != rule.CHANGING for each in case.orders)
]  # fmt: skip


def ask(case=PAIR, book="live", named=None):
    symbol, _token = world.CONTRACTS[case.exchange]
    return leftover_cancel.handle(book, case.exchange, symbol, named)


def by_outcome(answer) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in answer["results"]:
        out.setdefault(row["outcome"], {})[row["orderid"]] = row["why"]
    return out


# ---- the table ---------------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_the_table_at_upstox(monkeypatch, case):
    upstox = world.live(monkeypatch, case)
    answer = ask(case)
    assert sorted(upstox.cancelled) == sorted(case.cancel)
    said = by_outcome(answer)
    assert set(said.get("cancelled", {})) == set(case.cancel)
    assert said.get("left", {}) == case.left
    assert set(said) <= {"cancelled", "left"}
    if case.state == rule.HELD:
        assert answer["state"] == "held" and answer["results"] == []


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_the_table_while_the_positions_lag_the_last_fill(monkeypatch, case):
    """Upstox's positions can show a fill a minute late: the same orders go, no other."""
    upstox = world.live(monkeypatch, case)
    upstox.lag = not case.converted  # a lagging conversion cannot be told and is not judged
    ask(case)
    assert sorted(upstox.cancelled) == sorted(case.cancel)


@pytest.mark.parametrize("case", SANDBOX_CASES, ids=[case.name for case in SANDBOX_CASES])
def test_the_table_in_the_sandbox(monkeypatch, case):
    from database.sandbox_db import SandboxOrders, db_session

    world.sandbox(monkeypatch, case)
    before = {row.orderid: row.order_status for row in SandboxOrders.query.all()}
    said = by_outcome(ask(case, "sandbox"))
    assert set(said.get("cancelled", {})) == set(case.cancel)
    assert said.get("left", {}) == case.left
    db_session.remove()
    after = {row.orderid: row.order_status for row in SandboxOrders.query.all()}
    changed = {each for each in after if after[each] != before[each]}
    assert changed == set(case.cancel)
    assert {after[each] for each in changed} <= {"cancelled"}


@pytest.mark.parametrize("renamed", ["LIMIT", "MARKET"])
@pytest.mark.parametrize("filled", ["the stop", "the target"])
def test_e67_a_stop_listed_as_another_kind_once_triggered_is_a_stop_still(
    monkeypatch, renamed, filled
):
    """Whether Upstox names a stop anew once it has triggered is not known. Read as a second
    target it made the two orders "for more than you held", and the one left was not cancelled."""
    case = PAIR if filled == "the target" else BY_NAME[
        "the stop fills and closes the position: the target is cancelled"
    ]  # fmt: skip
    upstox = world.live(monkeypatch, case)
    upstox.renames = renamed
    answer = ask(case)
    assert upstox.cancelled == list(case.cancel)
    assert answer["closed_by"] == ("target" if filled == "the target" else "stop")
    (row,) = answer["results"]
    assert row["kind"] == ("stop" if filled == "the target" else "target")


@pytest.mark.parametrize("book", ["live", "sandbox"])
def test_e69_the_app_s_own_exit_is_the_owner_s_and_is_said_so(monkeypatch, book):
    """Exit on the position's card, with his stop still working: it is left, and told as closed by
    himself. "A strategy, an alert or a script closed the position" was said of his own tap."""
    out = order("X", S, rule.MARKET, 65, 60, 60)
    case = Case("his own Exit", (entry, order("S", S, STOP, 65, 6), out), state=rule.NOT_A_PAIR)
    name = {**world.SENDER, "exit": leftover_books.APP_EXIT}
    monkeypatch.setattr(world, "SENDER", name)
    lines = tuple(replace(each, by="exit") if each.id == "X" else each for each in case.orders)
    case = replace(case, orders=lines)
    placed = world.live(monkeypatch, case) if book == "live" else world.sandbox(monkeypatch, case)
    assert placed
    assert by_outcome(ask(case, book)) == {"left": {"S": rule.BY_HAND}}


def test_a_sandbox_stop_that_filled_before_its_cancel_is_said_as_filled(monkeypatch):
    """The fill lands at the cancel, after both reads: the second read sees it, though the first
    one of this request had loaded the order as working."""
    from sqlalchemy import text

    from database.sandbox_db import engine
    from sandbox import order_manager

    symbol = world.sandbox(monkeypatch, PAIR)
    real = order_manager.OrderManager.cancel_order

    def filled_first(self, orderid, reason=None):
        with engine.begin() as other:  # another connection, as the engine's own thread has
            other.execute(
                text("UPDATE sandbox_orders SET order_status='complete', filled_quantity=65 "
                     "WHERE orderid=:o AND user_id=:u"), {"o": orderid, "u": world.USER},
            )  # fmt: skip
        return real(self, orderid, reason)

    monkeypatch.setattr(order_manager.OrderManager, "cancel_order", filled_first)
    assert symbol and by_outcome(ask(book="sandbox")) == {"filled": {"S": ""}}


def test_most_of_the_table_is_the_sandbox_s_too():
    assert len(SANDBOX_CASES) >= len(CASES) - 7


# ---- off, and the wrong book -------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "off", "yes", "1", "ON please"])
def test_off_reads_nothing_and_cancels_nothing(monkeypatch, value):
    upstox = world.live(monkeypatch, PAIR)
    if value is None:
        monkeypatch.delenv(order_flags.LEFTOVER_CANCEL)
    else:
        monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, value)
    assert ask()["state"] == "off" and ask(book="sandbox")["state"] == "off"
    assert upstox.sent == []


def test_the_sandbox_stage_never_touches_live(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    monkeypatch.setenv(order_flags.LEFTOVER_CANCEL, "sandbox")
    assert ask()["state"] == "off" and upstox.sent == []


def test_a_book_whose_mode_the_app_is_not_in_is_left_alone(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    assert ask(book="sandbox")["state"] == "other_mode"
    world.owner(monkeypatch, analyze=True)
    assert ask()["state"] == "other_mode"
    assert upstox.sent == []


def test_semi_auto_mode_and_no_login_cancel_nothing(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    world.owner(monkeypatch, analyze=False, mode="semi_auto")
    assert ask()["state"] == "semi_auto"
    world.owner(monkeypatch, analyze=False, mode="unknown")
    answer = ask()
    assert answer["state"] == "mode_unread" and answer["again"] is True
    monkeypatch.setattr("database.auth_db.get_auth_token_broker", lambda key: (None, None))
    assert ask()["state"] == "no_login"
    assert upstox.sent == []


def test_switching_to_analyze_after_the_decision_still_cancels_at_upstox(monkeypatch):
    """The pipe is decided once: a Live order's cancel never goes to the sandbox, which would
    answer for an order it does not have while the real one works."""
    from services import cancel_order_service

    upstox = world.live(monkeypatch, PAIR)
    monkeypatch.setattr(cancel_order_service, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(
        "services.sandbox_service.sandbox_cancel_order",
        lambda *a, **k: pytest.fail("a Live cancel went to the sandbox"),
    )
    assert by_outcome(ask()) == {"cancelled": {"S": ""}}
    assert upstox.cancelled == ["S"]


def test_leaving_analyze_after_the_decision_sends_nothing_to_upstox(monkeypatch):
    from services import cancel_order_service

    world.sandbox(monkeypatch, PAIR)
    monkeypatch.setattr(cancel_order_service, "get_analyze_mode", lambda: False)
    assert by_outcome(ask(book="sandbox")) == {"refused": {"S": ""}}


# ---- once ----------------------------------------------------------------------------------------


def test_one_order_is_cancelled_by_itself_once(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    refused = world.Response(400, {"status": "error", "errors": [{"message": "Not now"}]})
    upstox.on_cancel = lambda order_id: refused
    assert by_outcome(ask()) == {"refused": {"S": ""}}
    assert by_outcome(ask()) == {"asked_before": {"S": ""}}
    assert upstox.cancelled == ["S"]


def test_a_second_question_that_lands_at_the_cancel_sends_nothing(monkeypatch):
    """The competing question runs between the first one's last check and its cancel."""
    upstox = world.live(monkeypatch, PAIR)
    second = []

    def compete(order_id):
        upstox.on_cancel = None
        second.append(by_outcome(ask()))
        return world.Response(200, {"status": "success", "data": {"order_id": order_id}})

    upstox.on_cancel = compete
    assert by_outcome(ask()) == {"cancelled": {"S": ""}}
    assert second == [{"asked_before": {"S": ""}}]
    assert upstox.cancelled == ["S"]


def test_many_threads_take_one_claim():
    claims = leftover_cancel.Claims()
    barrier, won = threading.Barrier(16), []

    def take():
        barrier.wait()
        won.append(claims.take("live", "S"))

    threads = [threading.Thread(target=take) for _ in range(16)]
    for each in threads:
        each.start()
    for each in threads:
        each.join(10)
    assert sorted(won) == [False] * 15 + [True]
    assert claims.take("sandbox", "S")  # the other book's order of the same number


def test_the_claims_stay_bounded_and_full_means_no(monkeypatch):
    monkeypatch.setattr(leftover_cancel, "MAX_CLAIMS", 3)
    claims = leftover_cancel.Claims()
    assert [claims.take("live", each) for each in "abcd"] == [True, True, True, False]
    monkeypatch.setattr(leftover_cancel, "CLAIM_KEPT_S", -1.0)
    assert claims.take("live", "d")


# ---- what became of the cancel -------------------------------------------------------------------


def answered(monkeypatch, response, after=None):
    """The pair, Upstox answering the cancel with ``response`` and the order book then showing the
    stop as ``after`` changes it."""
    upstox = world.live(monkeypatch, PAIR)
    book = upstox.orders

    def on_cancel(order_id):
        if after is not None:
            upstox.orders = lambda: [
                {**row, **after} if row["order_id"] == order_id else row for row in book()
            ]
        if isinstance(response, Exception):
            raise response
        return response

    upstox.on_cancel = on_cancel
    return upstox, by_outcome(ask())


REFUSAL = world.Response(400, {"status": "error", "errors": [{"message": "Order is closed"}]})
FAILURE = world.Response(503, {"status": "error"})
TIMEOUT = httpx.ReadTimeout("The read operation timed out")
FILLED = {"status": "complete", "filled_quantity": 65, "pending_quantity": 0}
GONE = {"status": "cancelled"}


@pytest.mark.parametrize(
    ("response", "after", "outcome"),
    [
        (REFUSAL, None, "refused"),
        (REFUSAL, FILLED, "filled"),
        (REFUSAL, GONE, "ended"),
        (FAILURE, None, "not_confirmed"),
        (TIMEOUT, None, "not_confirmed"),
        (TIMEOUT, GONE, "cancelled"),
        (TIMEOUT, FILLED, "filled"),
    ],
)
def test_a_cancel_that_did_not_go_is_said_as_the_order_stands_now(
    monkeypatch, response, after, outcome
):
    upstox, said = answered(monkeypatch, response, after)
    assert said == {outcome: {"S": ""}}
    assert upstox.cancelled == ["S"]


def test_when_the_book_cannot_be_read_after_a_refusal_it_is_a_refusal(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)

    def on_cancel(order_id):
        upstox.fail.add("orders")
        return REFUSAL

    upstox.on_cancel = on_cancel
    assert by_outcome(ask()) == {"refused": {"S": ""}}


# ---- the books -----------------------------------------------------------------------------------


@pytest.mark.parametrize("book", ["positions", "orders", "trades"])
def test_a_book_that_does_not_answer_cancels_nothing_and_is_asked_again(monkeypatch, book):
    upstox = world.live(monkeypatch, PAIR)
    upstox.fail.add(book)
    answer = ask()
    assert (answer["state"], answer["again"], answer["results"]) == ("unchecked", True, [])
    assert upstox.cancelled == []


#: 65 carried from yesterday in NRML. Today 65 more are bought, a stop for 65 is placed after
#: it and the day trade's target fills: 65 are still held and the stop is theirs.
CARRIED = Case(
    "a carried position keeps its stop",
    (
        order("E", "BUY", rule.MARKET, 65, 10, 10, product="NRML"),
        order("S", S, STOP, 65, 11, product="NRML"),
        order("T", S, LIMIT, 65, 12, 60, product="NRML"),
    ),
    carried={"NRML": 65},
    state=rule.HELD,
)


@pytest.mark.parametrize(
    "shown", ["no row at all", "only another contract", "only another product"]
)
def test_positions_that_list_no_row_of_the_contract_cancel_nothing(monkeypatch, shown):
    """v0.27.0 review 1: Upstox answers the positions with success and without this contract's
    row. The day's fills alone net to zero, 65 are still held, and their stop stays; it is asked
    again in a minute."""
    upstox = world.live(monkeypatch, CARRIED)
    assert ask(CARRIED)["state"] == "held" and upstox.cancelled == []  # the true row
    true_rows = upstox.positions()
    rows = {
        "no row at all": [],
        "only another contract": [{**true_rows[0], "instrument_token": "NSE_FO|4242"}],
        "only another product": [
            {**true_rows[0], "product": "I", "quantity": 0, "day_buy_quantity": 0,
             "day_sell_quantity": 0}
        ],
    }[shown]  # fmt: skip
    monkeypatch.setattr(upstox, "positions", lambda: rows)
    answer = ask(CARRIED)
    assert upstox.cancelled == [], f"the stop of a position still held was cancelled: {answer}"
    assert (answer["state"], answer["again"], answer["results"]) == (rule.UNCHECKED, True, [])


def test_a_pair_whose_row_is_missing_is_asked_again_and_cancelled_once_it_is_listed(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    rows = upstox.positions()
    monkeypatch.setattr(upstox, "positions", lambda: [])
    assert ask()["state"] == rule.UNCHECKED and upstox.cancelled == []
    monkeypatch.setattr(upstox, "positions", lambda: rows)
    assert by_outcome(ask()) == {"cancelled": {"S": ""}}


#: Bought and sold again within a minute and a half, with a stop still resting.
QUICK = Case(
    "opened and closed within two minutes",
    (
        order("E", "BUY", rule.MARKET, 65, 10, 10),
        order("S", S, STOP, 65, 10),
        order("T", S, LIMIT, 65, 10, 11),
    ),
)


def test_a_missing_row_is_read_by_the_rule_every_reader_of_a_position_shares(monkeypatch):
    """``fills.row_overdue`` (M6.9, v0.27.0): with no row of the contract, its fills say what is
    held only while Upstox may still be about to list it; past that, or with no clock, nobody
    can. Neither is read as "closed" here: the stop stays, and it is asked again."""
    from sudarshan.books import fills

    upstox = world.live(monkeypatch, QUICK)
    monkeypatch.setattr(upstox, "positions", lambda: [])
    filled = [row for row in upstox.orders() if row["filled_quantity"]]
    last = max(leftover_books.moment(row["exchange_timestamp"]) for row in filled)

    def held(now):
        return leftover_books.live("token", QUICK.exchange, upstox.symbol, now).held

    assert held(last + 30) == {"MIS": 0}
    assert held(last + fills.SHOWS_WITHIN_S + 1) is None and held(None) is None
    for later in (30, fills.SHOWS_WITHIN_S + 1):
        monkeypatch.setattr(leftover_cancel, "_now", lambda later=later: last + later)
        answer = ask(QUICK)
        assert (answer["state"], answer["again"], answer["results"]) == (rule.UNCHECKED, True, [])
    assert upstox.cancelled == []


def test_the_sandbox_needs_a_row_of_the_closing_product_too(monkeypatch):
    from database.sandbox_db import SandboxPositions, db_session

    world.sandbox(monkeypatch, PAIR)
    SandboxPositions.query.filter_by(user_id=world.USER).delete()
    db_session.commit()
    db_session.remove()
    answer = ask(book="sandbox")
    assert (answer["state"], answer["results"]) == (rule.UNCHECKED, [])


@pytest.mark.parametrize("status", ["modified", "not modified", "not cancelled", "NOT_MODIFIED"])
def test_a_stop_resting_after_a_change_or_a_refused_one_is_still_at_rest(monkeypatch, status):
    """v0.27.0 review 5: these three statuses rest at Upstox as open does."""
    upstox = world.live(monkeypatch, PAIR)
    rows = upstox.orders()
    rows[1]["status"] = status
    monkeypatch.setattr(upstox, "orders", lambda: [dict(row) for row in rows])
    assert by_outcome(ask()) == {"cancelled": {"S": ""}}


@pytest.mark.parametrize("status", ["modify pending", "cancel pending", "open pending"])
def test_a_stop_on_its_way_between_two_states_is_left(monkeypatch, status):
    upstox = world.live(monkeypatch, PAIR)
    rows = upstox.orders()
    rows[1]["status"] = status
    monkeypatch.setattr(upstox, "orders", lambda: [dict(row) for row in rows])
    assert by_outcome(ask()) == {"left": {"S": rule.MOVING}}
    assert upstox.cancelled == []


def test_a_stop_modified_after_the_close_is_his_to_keep_whatever_its_status(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    rows = upstox.orders()
    rows[1].update(status="modified", exchange_timestamp=world.at(61))
    monkeypatch.setattr(upstox, "orders", lambda: [dict(row) for row in rows])
    assert by_outcome(ask()) == {"left": {"S": rule.CHANGED}}


def test_the_positions_are_read_first_and_never_from_the_cache(monkeypatch):
    import broker.upstox.api.order_api as order_api

    upstox = world.live(monkeypatch, PAIR)
    monkeypatch.setattr(order_api, "_get_cached_positions", lambda auth: pytest.fail("the cache"))
    ask()
    assert [what for how, what in upstox.sent if how == "GET"][:3] == [
        "positions", "orders", "trades",
    ]  # fmt: skip


def test_rows_that_cannot_be_read_whole_cancel_nothing(monkeypatch):
    for change in (
        {"filled_quantity": None, "status": "open"}, {"product": "OCO"}, {"order_type": "??"},
        {"transaction_type": ""}, {"quantity": "many"},
    ):  # fmt: skip
        upstox = world.live(monkeypatch, PAIR)
        rows = upstox.orders()
        rows[1].update(change)
        upstox.orders = lambda rows=rows: rows
        assert ask()["state"] == "unchecked", change
        assert upstox.cancelled == []
    upstox = world.live(monkeypatch, PAIR)
    trades = upstox.trades()
    trades[-1]["exchange_timestamp"] = "soon"
    upstox.trades = lambda: trades
    assert ask()["state"] == "unchecked" and upstox.cancelled == []


def test_an_exit_being_placed_for_the_position_waits(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    symbol, _token = world.CONTRACTS["NFO"]
    with exit_guard.one_exit("live", "NFO", symbol, "MIS") as busy:
        assert busy is None
        answer = ask()
        assert (answer["state"], answer["again"]) == ("busy", True)
    assert upstox.cancelled == []
    assert by_outcome(ask()) == {"cancelled": {"S": ""}}


def test_only_the_orders_the_question_names_are_touched(monkeypatch):
    case = BY_NAME["two stops for a half each: both are cancelled when the target closes the whole"]
    upstox = world.live(monkeypatch, case)
    assert by_outcome(ask(case, named=["S2", "other"])) == {"cancelled": {"S2": ""}}
    assert upstox.cancelled == ["S2"]


# ---- who placed it -------------------------------------------------------------------------------


def test_a_strategy_named_like_a_screen_is_still_a_strategy(monkeypatch):
    from database import strategy_module_db

    upstox = world.live(monkeypatch, PAIR)
    found = strategy_module_db.get_order_by_broker_id
    monkeypatch.setattr(
        strategy_module_db, "get_order_by_broker_id",
        lambda order_id: object() if order_id == "S" else found(order_id),
    )  # fmt: skip
    assert by_outcome(ask()) == {"left": {"S": rule.NOT_HIS}}
    assert upstox.cancelled == []


@pytest.mark.parametrize("api_type", ["placesmartorder", "basketorder", "splitorder"])
def test_an_order_not_placed_on_its_own_by_the_ticket_is_not_his(monkeypatch, api_type):
    from database import apilog_db

    upstox = world.live(monkeypatch, PAIR)
    for row in apilog_db.OrderLog.query.all():
        if '"S"' in row.response_data:
            row.api_type = api_type
    apilog_db.db_session.commit()
    assert by_outcome(ask()) == {"left": {"S": rule.NOT_HIS}}
    assert upstox.cancelled == []


def test_an_order_with_openalgos_mark_and_no_record_is_nobodys(monkeypatch):
    from database import apilog_db

    upstox = world.live(monkeypatch, PAIR)
    apilog_db.OrderLog.query.filter(apilog_db.OrderLog.response_data.contains('"S"')).delete()
    apilog_db.db_session.commit()
    assert by_outcome(ask()) == {"left": {"S": rule.NOT_KNOWN}}
    # nor is one whose row does not say whether it carries a mark
    rows = [{k: v for k, v in row.items() if k != "tag"} for row in upstox.orders()]
    upstox.orders = lambda: rows
    assert by_outcome(ask()) == {"left": {"S": rule.NOT_KNOWN}}
    assert upstox.cancelled == []


def test_records_that_cannot_be_read_leave_every_order(monkeypatch):
    from database import strategy_module_db

    upstox = world.live(monkeypatch, PAIR)
    monkeypatch.setattr(strategy_module_db, "get_order_by_broker_id", lambda _id: 1 / 0)
    answer = ask()
    assert by_outcome(answer) == {"left": {"S": rule.CLOSED_BY_UNKNOWN}}
    assert upstox.cancelled == []


UPSTOX_PAIR = BY_NAME["both orders placed in Upstox's own app are his too"]


def test_an_order_of_upstoxs_app_waits_for_the_gtt_book(monkeypatch):
    """When the GTT book does not answer, or a GTT of the contract fired and names no order, the
    order may be a GTT's: it is left."""
    upstox = world.live(monkeypatch, UPSTOX_PAIR)
    upstox.fail.add("gtts")
    assert by_outcome(ask(UPSTOX_PAIR)) == {"left": {"S": rule.LINKED}}
    upstox = world.live(monkeypatch, UPSTOX_PAIR)
    fired = {"gtt_order_id": "GTT-1", "instrument_token": upstox.token,
             "rules": [{"strategy": "ENTRY", "status": "TRIGGERED", "order_id": None}]}  # fmt: skip
    upstox.gtts = lambda: [fired]
    assert by_outcome(ask(UPSTOX_PAIR)) == {"left": {"S": rule.LINKED}}
    # one of another contract, or one still waiting, says nothing of this order
    upstox = world.live(monkeypatch, UPSTOX_PAIR)
    waiting = {**fired, "rules": [{"strategy": "ENTRY", "status": "SCHEDULED", "order_id": None}]}
    upstox.gtts = lambda: [{**fired, "instrument_token": "NSE_FO|9"}, waiting]
    assert by_outcome(ask(UPSTOX_PAIR)) == {"cancelled": {"S": ""}}


def test_the_gtt_book_is_read_only_when_it_can_matter(monkeypatch):
    upstox = world.live(monkeypatch, PAIR)
    ask()
    assert ("GET", "gtts") not in upstox.sent


def test_a_cover_orders_leg_is_upstoxs_to_end(monkeypatch):
    for mark in ({"parent_order_id": "T"}, {"variety": "CO"}):
        upstox = world.live(monkeypatch, PAIR)
        rows = upstox.orders()
        rows[1].update(mark)
        upstox.orders = lambda rows=rows: rows
        assert by_outcome(ask()) == {"left": {"S": rule.LINKED}}
        assert upstox.cancelled == []


def test_the_screens_are_the_apps_own():
    """The names OWN_SCREENS holds are exactly those the app's tickets write."""
    source = Path(__file__).resolve().parents[3] / "frontend" / "src"
    named = set()
    for file in source.rglob("*.tsx"):
        if ".test." in file.name:
            continue
        text = file.read_text(encoding="utf-8")
        for ticket in re.findall(r"<PlaceOrderDialog(.*?)/>", text, re.S):
            found = re.search(r"\bstrategy=(?:\"([^\"]+)\"|\{(\w+)\})", ticket)
            if found and found.group(1):
                named.add(found.group(1))
            elif found:
                constant = re.search(rf"const {found.group(2)} = '([^']+)'", text)
                named.add(constant.group(1))
    assert named and named <= leftover_books.OWN_SCREENS
    terminal = (source / "lib" / "trading" / "terminal.ts").read_text(encoding="utf-8")
    assert "export const STRATEGY = 'chart-trading'" in terminal
    quick = (source / "sudarshan" / "scalp" / "orders.ts").read_text(encoding="utf-8")
    assert "export const STRATEGY = 'Quick order'" in quick
    assert leftover_books.OWN_SCREENS == named | {"chart-trading", "Quick order"}


def test_the_server_watch_is_named_as_it_names_itself():
    sender = Path(__file__).resolve().parents[2] / "bracket" / "sender.py"
    if not sender.is_file():
        pytest.skip("the server's watch on a position is not in this branch")
    assert f'STRATEGY = "{leftover_books.WATCH}"' in sender.read_text(encoding="utf-8")


def test_a_manual_order_named_by_nobody_in_the_sandbox_is_not_his(monkeypatch):
    from database.sandbox_db import SandboxOrders, db_session

    world.sandbox(monkeypatch, PAIR)
    SandboxOrders.query.filter_by(orderid="S").update({"strategy": ""})
    db_session.commit()
    assert by_outcome(ask(book="sandbox")) == {"left": {"S": rule.NOT_HIS}}


def test_the_case_helper_makes_what_it_says():
    """A row whose every order is his own and simple: the table's own check."""
    case = Case("x", (entry, order("S", S, STOP, 65, 6), order("T", S, LIMIT, 65, 7, 60)))
    assert case.held() == {"MIS": 0} and not case.converted
