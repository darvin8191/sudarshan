"""Deleting a strategy (M12.1, piece C6). ORDER PATH: with a strategy gone, nothing closes what it
opened, so it goes only when its book shows nothing open and nothing of it can still fill.

The two races are staged where they live: an alert that lands between the last check and the write
of the delete, and a delete that lands while an alert's order is being placed.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

import pytest
from automation_world import API_KEY, NOW, TV, FakeDesk, at, indicator_alert

from sudarshan.automation import contract, control, flag, intake, readiness, telegram, words
from sudarshan.automation import model as m
from sudarshan.automation.desk import Desk
from sudarshan.automation.schema import AlertRow, StrategyRow
from sudarshan.automation.store import Missing, Taken, token_hash

FORM = {"name": "ORB", "kind": "future", "underlying": "NIFTY", "product": "NRML", "lots": 1}
NOV = "NIFTY24NOV26FUT"
BOOK = (True, "NFO", NOV, "NRML")


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture(autouse=True)
def _sandbox_stage(monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    intake._per_link.clear()
    intake._refused.clear()
    intake._unrecorded.clear()


def make(store, state=m.ACTIVE, **change):
    strategy, token = store.create(contract.clean({**FORM, **change}))
    if state != m.STOPPED:
        strategy = store.set_state(strategy.id, strategy.version, state)
    return strategy, token


def fire(store, desk, token, position="long", after=1.0):
    desk.clock += after
    return intake.handle(token, indicator_alert(position, desk.clock - 1), TV, desk, store)


def delete(store, desk, strategy_id=1):
    version = store.strategy(strategy_id).version
    return control.delete(strategy_id, version, "the app", desk=desk, store=store)


def refused(store, desk) -> str:
    with pytest.raises(control.Refused) as why:
        delete(store, desk)
    assert why.value.status == 409 and store.strategy(1) is not None  # it is still there, whole
    return str(why.value)


# ---- what a delete does -------------------------------------------------------------------------


@pytest.mark.parametrize("state", m.STATES)
def test_a_strategy_that_never_traded_goes_and_its_log_stays(store, desk, state):
    strategy, token = make(store, state)
    fire(store, desk, token, "flat")
    lines = store.alerts(strategy.id)
    assert len(lines) == 1
    said = delete(store, desk)
    assert said == (
        "ORB is deleted. Its alert link no longer works, so remove its alert in TradingView too. "
        "Its log is kept."
    )
    assert store.strategies() == [] and store.count() == 0
    assert store.strategy(1) is None and store.both(1) is None and store.by_token(token) is None
    assert store.alerts(strategy.id) == lines
    assert store.deleted() == [{"id": 1, "name": "ORB", "deleted_ms": int(desk.clock * 1000)}]
    assert desk.told[-1] == (1, "deleted", f"{said} Changed from the app.")
    assert desk.emitted[-1]["name"] == "ORB" and desk.emitted[-1]["state"] == "stopped"


def test_its_link_is_nobodys_and_an_alert_on_it_leaves_nothing(store, desk):
    _, token = make(store)
    delete(store, desk)
    with store._session() as session:  # the row that is kept, whatever a later reader forgets
        kept = session.get(StrategyRow, 1)
        assert kept.token_sha256 != token_hash(token) and kept.token_tail == ""
        assert (kept.state, kept.name, kept.deleted_name) == ("stopped", "#1", "ORB")
    got = fire(store, desk, token)
    assert (got.status, got.body) == intake.UNKNOWN and desk.placed == []
    assert store.alerts() == [] and store.deleted() == []  # no line, so nothing to list either


def test_its_name_its_contract_and_its_place_are_free_and_its_number_is_not(
    store, desk, monkeypatch
):
    monkeypatch.setattr(contract, "STRATEGIES_MOST", 1)
    _, token = make(store)
    fire(store, desk, token, "flat")
    with pytest.raises(
        control.Refused, match="Delete one you no longer use first: Edit, then Delete."
    ):
        control.create({**FORM, "name": "Second"}, desk=desk, store=store)
    delete(store, desk)
    # Not today: the journal and the card read a strategy's trades by its name and by the day.
    for name in ("ORB", "orb"):
        with pytest.raises(control.Refused) as today:
            control.create({**FORM, "name": name}, desk=desk, store=store)
        assert today.value.status == 400 and str(today.value) == (
            f"A strategy named {name} was deleted today, and its trades of today are in the "
            "journal under that name. Choose another name now; from tomorrow this one can be used "
            "again."
        )
    desk.clock = at("2026-11-17 00:00:00")
    again, _ = control.create(FORM, desk=desk, store=store)  # the same name, the newest row gone
    assert (again.id, again.name) == (2, "ORB")
    assert store.set_state(2, 1, m.ACTIVE).state == m.ACTIVE  # the contract is free
    # A number given twice would hand the new strategy the old one's log, claims and record.
    assert store.alerts(2) == [] and store.record(2, 0)["verdicts"] == {}
    assert [gone["id"] for gone in store.deleted()] == [1]


def test_no_strategy_is_renamed_to_a_name_deleted_today(store, desk):
    make(store)
    make(store, m.STOPPED, name="Second")
    delete(store, desk)

    def change():
        version = store.strategy(2).version
        return control.update(2, version, {"name": "ORB"}, desk=desk, store=store)

    with pytest.raises(control.Refused, match="A strategy named ORB was deleted today") as why:
        change()
    assert why.value.status == 400 and store.strategy(2).name == "Second"
    desk.clock = at("2026-11-17 00:00:01")
    assert change().name == "ORB"


def test_the_contract_is_owned_until_the_delete(store, desk):
    make(store)
    second, _ = make(store, m.STOPPED, name="Second")
    with pytest.raises(Taken):
        store.set_state(second.id, second.version, m.ACTIVE)
    delete(store, desk)
    assert store.set_state(second.id, second.version, m.ACTIVE).state == m.ACTIVE


def test_nothing_changes_or_reads_a_deleted_strategy(store, desk):
    make(store)
    version = store.strategy(1).version
    delete(store, desk)
    for change in (
        lambda: control.switch(1, version, m.ACTIVE, "the app", desk=desk, store=store),
        lambda: control.switch(1, None, m.ACTIVE, "Telegram", desk=desk, store=store),
        lambda: control.set_mode(1, version, m.LIVE, "the app", desk=desk, store=store),
        lambda: control.update(1, version, {"max_age_s": 60}, desk=desk, store=store),
        lambda: control.new_link(1, version, "the app", desk=desk, store=store),
        lambda: control.delete(1, version, "the app", desk=desk, store=store),
    ):
        with pytest.raises(control.Refused) as why:
            change()
        assert (str(why.value), why.value.status) == (words.NOT_FOUND, 404)
    # and at the store itself, whatever version is named: the row that is kept can never trade
    for version in (None, 1, 2, 3, 4):
        with pytest.raises(Missing):
            store.set_state(1, version, m.ACTIVE)
    assert readiness.read(1, desk=desk, store=store) is None
    assert intake.check(1, b"{}", desk, store)["sentence"] == words.NOT_FOUND
    assert control.listing(desk=desk, store=store)["strategies"] == []


def test_a_strategy_changed_on_another_screen_is_not_deleted(store, desk):
    make(store)
    with pytest.raises(control.Refused) as why:
        control.delete(1, 1, "the app", desk=desk, store=store)  # started since: version 2
    assert (str(why.value), why.value.status) == (words.CHANGED_ELSEWHERE, 409)
    assert store.strategy(1).state == m.ACTIVE


def test_a_deleted_strategys_log_goes_with_its_lines_after_ninety_days(store, desk):
    _, token = make(store)
    fire(store, desk, token, "flat")
    delete(store, desk)
    day = 86_400_000
    store.prune(int(desk.clock * 1000) + 89 * day)
    assert len(store.deleted()) == 1
    store.prune(int(desk.clock * 1000) + 91 * day)
    assert store.deleted() == [] and store.alerts(1) == []


def test_telegrams_auto_no_longer_knows_it(store, desk):
    make(store)
    delete(store, desk)
    assert telegram._find(store, "ORB") is None and "ORB" not in telegram.status_text(store)


# ---- what holds a delete back -------------------------------------------------------------------


def test_a_strategy_holding_a_position_stays_and_can_still_close_it(store, desk):
    _, token = make(store)
    assert fire(store, desk, token).verdict == "sent"
    assert refused(store, desk) == (
        "ORB was not deleted: it holds NIFTY 24 Nov FUT long in the Sandbox, and with ORB gone no "
        "alert would close it. Close it in Positions first."
    )
    assert fire(store, desk, token, "flat").verdict == "sent" and desk.positions[BOOK] == 0
    delete(store, desk)
    assert store.strategies() == []


def test_a_position_closed_by_hand_no_longer_holds_it_back(store, desk):
    """The note stays until the next alert; the book says the position is gone."""
    _, token = make(store)
    fire(store, desk, token)
    desk.positions[BOOK] = 0
    assert store.state(1).held_symbol == NOV
    delete(store, desk)
    assert store.strategies() == []
    assert desk.book_reads[-1] == BOOK


def test_an_order_that_can_still_fill_holds_it_back(store, desk):
    """Flat in the book, because the entry rests at its protected price: the fill would open a
    position no alert closes."""
    _, token = make(store)
    fire(store, desk, token)
    (order_id,) = [line["order_id"] for line in store.alerts(1)]
    desk.positions[BOOK] = 0
    desk.working[order_id] = True
    assert refused(store, desk) == (
        "ORB was not deleted: its order for NIFTY 24 Nov FUT is still open and could fill, and "
        "with ORB gone no alert would close that position. Cancel it in Orders first."
    )
    desk.working[order_id] = None  # the order book does not say
    assert refused(store, desk) == (
        "ORB was not deleted: whether its order for NIFTY 24 Nov FUT today can still fill could not "
        "be read. Check Orders and Positions, then try again. From tomorrow it can be deleted: an "
        "order ends with its day."
    )
    desk.clock = at("2026-11-17 09:20:00")  # an order ends with its day
    reads = len(desk.order_reads)
    delete(store, desk)
    assert store.strategies() == [] and len(desk.order_reads) == reads  # nothing of today to ask


def test_an_unfilled_entry_holds_it_back_though_its_note_says_flat(store, desk):
    """The entry rests; the exit alert finds nothing to close, and the note says the strategy holds
    nothing. The entry can still fill, and it is not the newest order the strategy sent."""
    _, token = make(store)
    fire(store, desk, token)
    desk.positions[BOOK] = 0
    assert fire(store, desk, token, "flat").verdict == "no_action"
    fire(store, desk, token)
    fire(store, desk, token, "flat")
    assert store.state(1).held_symbol is None
    first, _, second, _ = [line["order_id"] for line in reversed(store.alerts(1))]
    assert first and second and first != second
    desk.working[first] = True
    assert "its order for NIFTY 24 Nov FUT is still open and could fill" in refused(store, desk)
    (closed,) = [line["order_id"] for line in store.alerts(1)[:1]]  # the exit that went
    assert desk.order_reads == [(True, [first, second, closed])]  # one read for all of the day
    desk.working[first] = False
    delete(store, desk)
    assert store.strategies() == []


def test_each_order_of_the_day_is_looked_up_in_the_book_it_went_to(store, desk):
    """Rehearsed in the Sandbox this morning, Live since: the mode of today does not say where this
    morning's order is."""
    _, token = make(store)
    fire(store, desk, token)
    fire(store, desk, token, "flat")
    store.set_mode(1, store.strategy(1).version, m.LIVE)
    with store._session() as session:
        session.add(AlertRow(
            strategy_id=1, received_ms=int(desk.clock * 1000), claim="live", verdict="sent",
            sentence="", exchange="NFO", symbol="NIFTY29DEC26FUT", target=1, mode="live",
            order_id="U1",
        ))  # fmt: skip
        session.commit()
    sandbox_ids = [
        line["order_id"] for line in reversed(store.alerts(1)) if line["mode"] == "sandbox"
    ]
    desk.working["U1"] = True
    assert "its order for NIFTY 29 Dec FUT is still open and could fill" in refused(store, desk)
    assert len(sandbox_ids) == 2 and desk.order_reads == [(True, sandbox_ids), (False, ["U1"])]
    assert desk.book_reads[-2:] == [BOOK, (False, "NFO", "NIFTY29DEC26FUT", "NRML")]
    desk.working["U1"] = False
    delete(store, desk)
    assert store.strategies() == []


def test_an_exit_that_was_not_confirmed_holds_it_back_for_the_day(store, desk):
    """The book is flat, and no order id says whether the exit still rests: it may have filled, or
    the position was closed by hand and the exit would open the other side."""
    _, token = make(store)
    fire(store, desk, token)
    desk.clock = at("2026-11-17 10:00:00")
    desk.script = [(False, {"status": "error", "message": "This order is not confirmed."}, 500)]
    assert fire(store, desk, token, "flat").verdict == "not_confirmed"
    assert store.state(1).held_symbol == NOV
    desk.positions[BOOK] = 0
    assert "today can still fill could not be read" in refused(store, desk)
    desk.clock = at("2026-11-18 09:20:00")  # an order ends with its day
    delete(store, desk)
    assert store.strategies() == []


# ---- what the note does not say (v0.26.0 review, findings 1 and 2) -------------------------------


def test_an_exit_that_was_accepted_and_has_not_filled_holds_it_back(store, desk):
    """The exit's order came back with an id, so the note says flat; it rests, or the exchange
    refused it a moment later, and the position is still open."""
    _, token = make(store)
    assert fire(store, desk, token).verdict == "sent" and desk.positions[BOOK] == 65
    desk.script = [(True, {"status": "success", "orderid": "EXIT1"}, 200)]  # accepted, no fill
    assert fire(store, desk, token, "flat").verdict == "sent"
    assert desk.positions[BOOK] == 65 and store.state(1).held_symbol is None
    desk.working["EXIT1"] = True
    assert refused(store, desk) == (
        "ORB was not deleted: it holds NIFTY 24 Nov FUT long in the Sandbox, and with ORB gone no "
        "alert would close it. Close it in Positions first."
    )
    desk.positions[BOOK] = 0  # closed by hand; the exit still rests and would open a short
    assert refused(store, desk) == (
        "ORB was not deleted: its order for NIFTY 24 Nov FUT is still open and could fill, and "
        "with ORB gone no alert would close that position. Cancel it in Orders first."
    )
    desk.working["EXIT1"] = False
    delete(store, desk)
    assert store.strategies() == []


def test_a_short_left_open_by_an_unfilled_exit_is_named_as_short(store, desk):
    _, token = make(store)
    fire(store, desk, token, "short")
    desk.script = [(True, {"status": "success", "orderid": "EXIT1"}, 200)]
    fire(store, desk, token, "flat")
    assert desk.positions[BOOK] == -65 and store.state(1).held_symbol is None
    assert "it holds NIFTY 24 Nov FUT short in the Sandbox" in refused(store, desk)


def test_an_exit_of_today_whose_book_cannot_be_read_holds_it_back(store, desk):
    _, token = make(store)
    fire(store, desk, token)
    fire(store, desk, token, "flat")
    assert store.state(1).held_symbol is None and desk.positions[BOOK] == 0
    desk.books_unreadable = True
    assert refused(store, desk) == (
        "ORB was not deleted: whether its position is closed could not be read just now. Look at "
        "Positions, and try again in a minute."
    )
    desk.books_unreadable = False
    delete(store, desk)


def test_a_turn_into_another_contract_leaves_the_older_one_looked_at(store, desk):
    """Long November since yesterday; today the chart turns short after the roll. Two orders go,
    the November exit and the December entry, and the line names only December. The exit was
    accepted and did not fill."""
    _, token = make(store)
    fire(store, desk, token)
    desk.clock = at("2026-11-24 10:00:00")  # expiry day: an entry now takes December
    dec = "NIFTY29DEC26FUT"
    desk.script = [(True, {"status": "success", "orderid": "EXIT1"}, 200)]
    assert fire(store, desk, token, "short").verdict == "sent"
    state, (line, *_) = store.state(1), store.alerts(1)
    assert (state.held_symbol, line["symbol"], line["order_id"] != "EXIT1") == (dec, dec, True)
    assert desk.positions[BOOK] == 65
    assert "it holds NIFTY 29 Dec FUT short in the Sandbox" in refused(store, desk)
    desk.positions[(True, "NFO", dec, "NRML")] = 0  # December closed by hand
    assert "it holds NIFTY 24 Nov FUT long in the Sandbox" in refused(store, desk)
    desk.positions[BOOK] = 0
    delete(store, desk)


SWING = {"name": "SWING", "kind": "same", "chart": "NSE:RELIANCE", "product": "CNC",
         "quantity": 10, "direction": "long"}  # fmt: skip
SHARE = (True, "NSE", "RELIANCE", "CNC")
LEFT = (
    "SWING is deleted. Its alert link no longer works, so remove its alert in TradingView too. Its "
    "log is kept. Your Holdings show 10 RELIANCE in the Sandbox. They stay: deleting SWING sold "
    "nothing, and no alert will sell them. Sell them yourself from Holdings when you want them "
    "sold."
)


def bought_and_delivered(store, desk) -> str:
    """A Delivery share bought today is a holding tomorrow: the position row is gone."""
    _, token = make(store, **SWING)
    body = indicator_alert("long", desk.clock, ticker="NSE:RELIANCE")
    desk.clock += 1
    assert intake.handle(token, body, TV, desk, store).verdict == "sent"
    assert desk.positions[SHARE] == 10
    desk.clock = at("2026-11-17 10:00:00")
    desk.positions[SHARE], desk.shares[(True, "NSE", "RELIANCE")] = 0, 10
    return token


def test_delivered_shares_are_named_when_their_strategy_goes(store, desk):
    """No alert of the strategy's sells a holding, so they do not hold the delete back; they are
    never left without a word, on the page and on Telegram."""
    bought_and_delivered(store, desk)
    assert store.state(1).held_symbol == "RELIANCE"
    assert delete(store, desk) == LEFT
    assert desk.told[-1] == (1, "deleted", f"{LEFT} Changed from the app.")
    assert desk.emitted[-1]["sentence"] == f"{LEFT} Changed from the app."
    assert desk.holdings_reads == [True]


def test_delivered_shares_are_named_long_after_the_note_forgot_them(store, desk):
    """The exit alert found no position and cleared the note; a later buy and sale of the day are
    done. The first ten are still in Holdings."""
    token = bought_and_delivered(store, desk)
    for position in ("flat", "long", "flat"):
        body = indicator_alert(position, desk.clock, ticker="NSE:RELIANCE")
        desk.clock += 1
        intake.handle(token, body, TV, desk, store)
    assert store.state(1).held_symbol is None and desk.positions[SHARE] == 0
    desk.clock = at("2026-11-19 10:00:00")
    assert delete(store, desk) == LEFT


def test_holdings_that_cannot_be_read_hold_a_delivery_strategy_back(store, desk):
    bought_and_delivered(store, desk)
    desk.shares = None
    assert refused(store, desk) == (
        "SWING was not deleted: your Holdings in the Sandbox could not be read just now, so it is "
        "not known whether shares it bought are still there. Look at Holdings, and try again in a "
        "minute."
    )
    desk.shares = {}
    assert delete(store, desk).endswith("Its log is kept.")  # sold since: nothing to say


def test_holdings_are_not_asked_for_a_strategy_that_bought_nothing_for_delivery(store, desk):
    _, token = make(store, **SWING)
    desk.shares = None
    delete(store, desk)  # it never bought
    _, token = make(store, name="Other")
    fire(store, desk, token)
    fire(store, desk, token, "flat")
    delete(store, desk, 2)  # a future's strategy holds no shares
    assert desk.holdings_reads == []


def test_the_real_desk_reads_the_sandboxs_holdings(monkeypatch):
    """The sandbox's own T+1 run moves a Delivery position to holdings: the position read then
    says 0, and the holdings read says what is there."""
    import services.sandbox_service as sandbox_service
    from database import sandbox_db
    from sandbox.holdings_manager import HoldingsManager

    user = "owner-delete-shares"
    sandbox_db.Base.metadata.create_all(sandbox_db.engine)
    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: user)
    try:
        yesterday = datetime.now() - timedelta(days=1)
        sandbox_db.db_session.add(sandbox_db.SandboxPositions(
            user_id=user, symbol="RELIANCE", exchange="NSE", product="CNC", quantity=10,
            average_price=1300, ltp=1300, created_at=yesterday, updated_at=yesterday,
        ))  # fmt: skip
        sandbox_db.db_session.commit()
        assert Desk().held_quantity("NSE", "RELIANCE", "CNC", API_KEY, True) == 10
        assert Desk().holdings(API_KEY, True) == {}
        HoldingsManager(user).process_t1_settlement()
        assert Desk().held_quantity("NSE", "RELIANCE", "CNC", API_KEY, True) == 0
        assert Desk().holdings(API_KEY, True) == {("NSE", "RELIANCE"): 10}
        monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: None)
        assert Desk().holdings(API_KEY, True) is None
    finally:
        for table in (sandbox_db.SandboxPositions, sandbox_db.SandboxHoldings):
            table.query.filter_by(user_id=user).delete()
        sandbox_db.db_session.commit()
        sandbox_db.db_session.remove()


def test_the_real_desk_reads_upstoxs_holdings(monkeypatch):
    import services.holdings_service as holdings_service

    made, session = Desk(), ["token", "upstox"]
    answer = [(True, {"status": "success", "data": {"holdings": [
        {"symbol": "RELIANCE", "exchange": "NSE", "quantity": 10, "product": "CNC"},
        {"symbol": "SBIN", "exchange": "BSE", "quantity": "4", "product": "CNC"},
    ], "statistics": {}}}, 200)]  # fmt: skip
    monkeypatch.setattr(made, "broker_session", lambda api_key: tuple(session))
    monkeypatch.setattr(holdings_service, "get_holdings", lambda **given: answer[0])
    assert made.holdings(API_KEY, False) == {("NSE", "RELIANCE"): 10, ("BSE", "SBIN"): 4}
    answer[0] = (True, {"status": "success", "data": {"holdings": [], "statistics": {}}}, 200)
    assert made.holdings(API_KEY, False) == {}
    answer[0] = (False, {"status": "error", "message": "Upstox did not answer"}, 500)
    assert made.holdings(API_KEY, False) is None
    monkeypatch.setattr(holdings_service, "get_holdings", lambda **given: 1 / 0)
    assert made.holdings(API_KEY, False) is None
    session[:] = [None, None]
    assert made.holdings(API_KEY, False) is None


def test_an_entry_that_was_not_confirmed_holds_it_back_for_the_day(store, desk):
    _, token = make(store)
    desk.script = [(False, {"status": "error", "message": "This order is not confirmed."}, 500)]
    assert fire(store, desk, token).verdict == "not_confirmed"
    assert store.state(1).held_symbol == NOV  # it may have gone, and no order id says which it is
    assert "today can still fill could not be read" in refused(store, desk)
    desk.clock = at("2026-11-17 09:20:00")
    delete(store, desk)


@pytest.mark.parametrize("break_", ["books", "key"])
def test_a_book_that_cannot_be_read_holds_it_back(store, desk, break_):
    _, token = make(store)
    fire(store, desk, token)
    desk.positions[BOOK] = 0
    if break_ == "books":
        desk.books_unreadable = True
    else:
        desk.key = None
    assert refused(store, desk) == (
        "ORB was not deleted: whether its position is closed could not be read just now. Look at "
        "Positions, and try again in a minute."
    )


def test_yesterdays_intraday_position_does_not_hold_it_back(store, desk):
    _, token = make(store, product="MIS")
    fire(store, desk, token)
    desk.clock = at("2026-11-17 09:20:00")
    desk.books_unreadable = True  # not asked: an intraday position does not outlive its day
    delete(store, desk)
    assert store.strategies() == []


def test_a_live_strategy_is_judged_on_upstoxs_book(store, desk):
    strategy, _ = make(store)
    store.set_mode(1, strategy.version, m.LIVE)
    store.write_state(1, {"held_exchange": "NFO", "held_symbol": NOV, "held_side": "long",
                          "held_since_ms": int(NOW * 1000), "last_target": 1})  # fmt: skip
    desk.positions[(False, "NFO", NOV, "NRML")] = 65
    assert "it holds NIFTY 24 Nov FUT long at Upstox" in refused(store, desk)
    desk.positions[(False, "NFO", NOV, "NRML")] = 0
    delete(store, desk)
    assert desk.book_reads[-1] == (False, "NFO", NOV, "NRML")


def lost_answer(store, desk) -> None:
    """An alert's row as a server that stopped mid-order leaves it: claimed, its order's answer
    never written, and the state's note without the order."""
    with store._session() as session:
        session.add(AlertRow(
            strategy_id=1, received_ms=int(desk.clock * 1000), claim="lost", verdict="claimed",
            sentence="", exchange="NFO", symbol=NOV, action="BUY", quantity=65, target=1,
            mode="sandbox",
        ))  # fmt: skip
        session.commit()


def test_an_order_whose_answer_was_lost_is_settled_from_the_book_first(store, desk):
    make(store)
    lost_answer(store, desk)
    desk.positions[BOOK] = 65  # it went through
    assert "it holds NIFTY 24 Nov FUT long in the Sandbox" in refused(store, desk)
    assert store.unsettled(1) == [] and store.state(1).held_symbol == NOV  # and is on record now


def test_an_order_whose_answer_was_lost_with_the_book_unread_holds_it_back(store, desk):
    make(store)
    lost_answer(store, desk)
    desk.books_unreadable = True
    assert "could not be read just now" in refused(store, desk)
    desk.books_unreadable = False
    assert desk.positions == {}  # flat, but an order with no answer has no number to ask for
    assert "today can still fill could not be read" in refused(store, desk)
    desk.clock = at("2026-11-17 09:20:00")
    delete(store, desk)
    assert store.strategies() == []


# ---- the two races ------------------------------------------------------------------------------


def test_an_alert_that_lands_at_the_write_of_the_delete_sends_nothing(store, desk, monkeypatch):
    """The competing alert has read its link and waits for the strategy's lock when the delete is
    written. Without the lock it opened a position for a strategy that was gone."""
    _, token = make(store)
    write, landed = store.delete, {}

    def with_an_alert(*args):
        thread = threading.Thread(target=lambda: landed.update(got=fire(store, desk, token)))
        thread.start()
        time.sleep(0.5)  # long past its link's lookup: it is at the lock, or it has sent its order
        landed.update(thread=thread, placed_before=list(desk.placed))
        return write(*args)

    monkeypatch.setattr(store, "delete", with_an_alert)
    delete(store, desk)
    landed["thread"].join(20)
    assert landed["placed_before"] == [] and desk.placed == []
    assert (landed["got"].status, landed["got"].body) == intake.UNKNOWN
    assert store.strategies() == [] and store.alerts(1) == []


def test_a_delete_pressed_while_an_alerts_order_is_placed_waits_and_is_refused(store, desk):
    _, token = make(store)
    version, landed = store.strategy(1).version, {}

    def press():
        try:
            landed["said"] = control.delete(1, version, "the app", desk=desk, store=store)
        except control.Refused as why:
            landed["why"] = str(why)

    def before_place(order):
        landed["thread"] = threading.Thread(target=press)
        landed["thread"].start()
        time.sleep(0.5)
        assert "said" not in landed and "why" not in landed  # it waits for the order's answer

    desk.before_place = before_place
    assert fire(store, desk, token).verdict == "sent"
    landed["thread"].join(20)
    assert "it holds NIFTY 24 Nov FUT long in the Sandbox" in landed["why"]
    assert store.strategy(1) is not None and store.state(1).held_symbol == NOV


# ---- the real desk's read of one order ----------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "working"),
    [("open", True), ("trigger pending", True), ("complete", False), ("rejected", False),
     ("cancelled", False)],
)  # fmt: skip
def test_the_sandboxs_order_book_says_whether_an_order_can_fill(status, working):
    from database import sandbox_db

    sandbox_db.Base.metadata.create_all(sandbox_db.engine)
    try:
        sandbox_db.db_session.add(sandbox_db.SandboxOrders(
            orderid="D1", user_id="owner-delete", symbol=NOV, exchange="NFO", action="BUY",
            quantity=65, price_type="MARKET", product="NRML", order_status=status, pending_quantity=0,
        ))  # fmt: skip
        sandbox_db.db_session.commit()
        assert Desk().orders_working(["D1"], API_KEY, True) == (["D1"] if working else [])
        assert Desk().orders_working(["D1", "D2"], API_KEY, True) is None  # one not in the book
    finally:
        sandbox_db.SandboxOrders.query.filter_by(user_id="owner-delete").delete()
        sandbox_db.db_session.commit()
        sandbox_db.db_session.remove()


def test_upstoxs_order_book_says_whether_an_order_can_fill(monkeypatch):
    import broker.upstox.api.order_api as upstox

    made, rows = Desk(), [
        {"order_id": "U1", "status": "open"}, {"order_id": "U2", "status": "complete"},
        {"order_id": "U3", "status": "after market order req received"},
    ]  # fmt: skip
    session = ["token", "upstox"]
    monkeypatch.setattr(made, "broker_session", lambda api_key: tuple(session))
    monkeypatch.setattr(upstox, "_read_order_rows", lambda token, limit: rows)
    asked = lambda *ids: made.orders_working(list(ids), API_KEY, False)  # noqa: E731
    assert asked("U1", "U2", "U3") == ["U1", "U3"] and asked("U2") == []
    assert asked("U2", "U4") is None  # one the book does not list
    monkeypatch.setattr(upstox, "_read_order_rows", lambda token, limit: None)
    assert asked("U2") is None
    session[:] = [None, None]
    assert asked("U2") is None
    monkeypatch.setattr(made, "broker_session", lambda api_key: 1 / 0)
    assert asked("U2") is None
