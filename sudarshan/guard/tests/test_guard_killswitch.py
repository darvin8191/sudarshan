"""The kill switch: activation and resume (M5.13, design section 3; amendments R1, R3, R7).

The services each step calls are replaced by recorders, so what is checked is the sequence: the
switch is on and saved before any broker call, every step is tried whatever became of the ones
before, Exit all goes through the one claim and is never retried, and resuming needs the phrase,
the hold and no activation or Exit all running.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
from guard_world import Account

from sudarshan.guard import flag, gate, killswitch, words
from sudarshan.guard.store import KillSwitchState, utcnow

REPO = Path(__file__).resolve().parents[3]
WAIT = 10
#: How long a test waits for its threads to end. Generous on purpose: under heavy disk writing a
#: SQLite commit's fsync can stall for seconds, and a join that gives up early fails the test on
#: the machine's speed, not on what the code did. A thread still alive after it is a failure.
JOIN_S = 120


@pytest.fixture
def account(monkeypatch, risk_store):
    fresh = gate.Gate(store=risk_store)
    monkeypatch.setattr(gate, "GATE", fresh)
    monkeypatch.setenv(flag.ENV, "on")
    monkeypatch.setenv("MCP_HTTP_ENABLED", "True")
    monkeypatch.setattr(killswitch, "DRAIN_S", 0.5)
    monkeypatch.setattr(killswitch, "SECOND_SWEEP_AFTER_S", 0.0)
    return Account(monkeypatch)


OWNER = killswitch.Owner(
    user="owner", surface="app", actor="owner", auth_token="token", broker="upstox", api_key="KEY"
)


def _on(exit_all=False, phrase="stop"):
    return killswitch.activate(OWNER, exit_all=exit_all, phrase=phrase)


def test_with_the_guard_off_on_this_server_nothing_happens(account, monkeypatch, risk_store):
    monkeypatch.setenv(flag.ENV, "off")
    answer = _on()
    assert (answer.status, answer.message) == (503, words.KS_NOT_HERE)
    assert account.calls == [] and not risk_store.state().on


@pytest.mark.parametrize("phrase", [None, "", "STOPP", "halt"])
def test_a_wrong_phrase_changes_nothing(account, risk_store, phrase):
    answer = _on(phrase=phrase)
    assert (answer.status, answer.message) == (400, words.PHRASE_WRONG)
    assert account.calls == [] and gate.GATE.state() == KillSwitchState()


def test_turning_it_on_saves_it_before_any_broker_call_then_clears_up(
    account, risk_store, monkeypatch
):
    saved_before = []
    original = risk_store.save_state

    def watch(**changes):
        saved_before.append(list(account.calls))
        return original(**changes)

    monkeypatch.setattr(risk_store, "save_state", watch)
    answer = _on(phrase=" Stop ")  # case and spaces aside (amendment R3)
    assert answer.status == 200 and answer.state.on and not answer.state.running
    assert saved_before[0] == []  # the first save came before every call
    assert account.calls == [
        "telegram",
        "live_cancel_all",
        "gtt_book",
        "live_cancel_gtt",
        "live_cancel_gtt",
        "sandbox_cancel_all",
        "sandbox_gtt_book",
        "sandbox_cancel_gtt",
        "mcp",
        "agent_on",
        "telegram",
    ]
    saved = risk_store.state()
    assert saved.on and not saved.running and saved.agent_engaged_by_us
    steps = [step["step"] for step in saved.report["steps"]]
    assert steps == [
        "saved", "told", "drain", "live_orders", "live_gtts", "sandbox_orders", "sandbox_gtts",
        "mcp", "agent",
    ]  # fmt: skip
    assert all(step["ok"] for step in saved.report["steps"])
    live_orders = saved.report["steps"][3]["words"]
    assert live_orders == (
        "2 open orders cancelled, including 1 stop-loss order that protected 1 position."
    )
    assert risk_store.history()[0].kind == "ks_on"


def test_the_history_row_carries_the_moment_it_went_on_not_when_the_steps_ended(
    account, risk_store, monkeypatch
):
    # The card said "Since 10:40" while History said 10:41:00 for the same activation: the row
    # was stamped when its report was saved, a minute after the switch went on.
    from sudarshan.guard import store as store_module

    late = utcnow() + timedelta(seconds=90)
    monkeypatch.setattr(store_module, "utcnow", lambda: late)
    _on()
    saved = risk_store.state()
    row = risk_store.history()[0]
    assert row.kind == "ks_on" and row.surface == OWNER.surface
    assert abs((row.at - saved.since).total_seconds()) < 1
    assert abs((row.last_at - saved.since).total_seconds()) < 1


def test_the_report_names_the_orders_it_cancelled_in_the_sandbox_too(account, monkeypatch):
    """The phone says "Cancelled by the kill switch." only for an order the report names
    (review of v0.6.1, MEDIUM-4): the Live step named its cancels already, now the sandbox's
    does too."""
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on()
    step = next(s for s in answer.state.report["steps"] if s["step"] == "sandbox_orders")
    assert step["detail"]["cancelled_ids"] == ["S-1"]
    assert step["detail"]["cancelled"] == 1


def test_in_the_sandbox_stage_it_leaves_the_agent_and_upstox_alone_and_ends_ai_access(
    account, risk_store, monkeypatch
):
    # Release review A, L2: the sandbox stage's words say Upstox was not touched, so nothing
    # that trades Live may be, not even the agent. The AI assistant only reads (M17.9, S1), and
    # its access ends at every stage (v0.27.0): the switch's word on it has no exception.
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on(exit_all=True)
    assert answer.status == 200 and answer.state.on and not answer.state.running
    assert "sandbox_cancel_all" in account.calls and "sandbox_exit_all" in account.calls
    touched_live = [c for c in account.calls if not c.startswith(("sandbox_", "telegram"))]
    assert touched_live == ["mcp"]
    saved = risk_store.state()
    steps = [step["step"] for step in saved.report["steps"]]
    assert "mcp" in steps and "agent" not in steps
    assert not saved.agent_engaged_by_us


def test_the_sandbox_exit_all_is_worded_from_its_counts_with_the_right_plural(
    account, risk_store, monkeypatch
):
    # The sandbox's own sentence reads "Closed 1 positions"; the owner is told ours.
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on(exit_all=True)
    step = next(s for s in answer.state.report["steps"] if s["step"] == "sandbox_exit_all")
    assert step["words"] == "The sandbox's Exit all closed 1 position."
    assert "positions" not in step["words"]
    assert words.ks_sandbox_exit_all("Closed 3 positions", 3, 0) == (
        "The sandbox's Exit all closed 3 positions."
    )
    assert words.ks_sandbox_exit_all("x", 2, 1) == (
        "The sandbox's Exit all closed 2 positions and could not close 1 position."
    )
    assert words.ks_sandbox_exit_all("No open positions to close", 0, 0) == (
        "The sandbox's Exit all found no open positions to close."
    )


def test_an_empty_sandbox_book_is_said_in_our_words_too(account, monkeypatch):
    """The sandbox answers an empty book with success and its own sentence, no counts (review of
    v0.6.1, LOW 5): it read "The sandbox's Exit all: No open positions to close."."""
    import services.sandbox_service as sandbox

    empty = {"status": "success", "message": "No open positions to close", "mode": "analyze"}
    monkeypatch.setattr(sandbox, "sandbox_close_position", lambda *args: (True, empty, 200))
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on(exit_all=True)
    step = next(s for s in answer.state.report["steps"] if s["step"] == "sandbox_exit_all")
    assert step["words"] == "The sandbox's Exit all found no open positions to close."
    # a count that is not one is never read as one
    assert words.ks_sandbox_exit_all("Closed 1 positions", 1, True) == (
        "The sandbox's Exit all: Closed 1 positions."
    )


def test_a_sandbox_cancel_that_was_refused_needs_a_look_and_is_counted(account, monkeypatch):
    """v0.25.0 review 2, L3: the sandbox's Cancel all cancelled two orders and could not cancel a
    third (it filled meanwhile, say). The step said "2 sandbox orders cancelled." and showed as
    done. It needs a look now, and says how many were not cancelled and where to look; the
    activation's first line names it."""
    import services.sandbox_service as sandbox

    refused = {"orderid": "S-3", "message": "This order has already filled, so it was not "
               "cancelled. The fill is in Trades."}  # fmt: skip
    body = {"status": "success", "canceled_orders": ["S-1", "S-2"],
            "failed_cancellations": [refused], "mode": "analyze"}  # fmt: skip
    monkeypatch.setattr(sandbox, "sandbox_cancel_all_orders", lambda *args: (True, body, 200))
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on()
    step = next(s for s in answer.state.report["steps"] if s["step"] == "sandbox_orders")
    said = (
        "2 sandbox orders cancelled; 1 could not be cancelled. Check the sandbox's orders for it."
    )
    assert (step["ok"], step["words"]) == (False, said)
    assert step["detail"]["cancelled_ids"] == ["S-1", "S-2"]
    assert words.ks_report_lead(answer.state.report).endswith(f"1 step needs a look: {said}")
    assert words.ks_sandbox_orders(0, False, 2) == (
        "No sandbox order was cancelled: 2 could not be. Check the sandbox's orders for them."
    )
    # One phrase for none working, as the Orders page, the sandbox and Telegram say it (L5).
    assert words.ks_sandbox_orders(0, True) == "No working sandbox orders to cancel."
    assert words.ks_orders_cancelled(0, {}) == "No working orders to cancel."


def test_exit_all_goes_through_the_one_claim_and_is_never_retried(account, risk_store):
    account.exit_all_status = 409  # another Exit all holds the book
    answer = _on(exit_all=True)
    assert account.calls.count("live_exit_all") == 1
    exit_step = next(s for s in answer.state.report["steps"] if s["step"] == "live_exit_all")
    assert exit_step == {
        "step": "live_exit_all",
        "ok": False,
        "words": words.KS_EXIT_ALL_BUSY,
        "detail": {"status": 409, "cancels_shown": True},
    }
    assert "sandbox_exit_all" in account.calls


# -- Exit all after the cancel: Upstox's book shows a cancelled order working for a moment -------


def test_exit_all_waits_until_the_orders_it_cancelled_show_ended(account, monkeypatch):
    """Exit all leaves out a position whose closing order still shows working (M6.9). A stop loss
    just cancelled reads "cancel pending" for a moment, so Exit all waits for it to end."""
    monkeypatch.setattr(killswitch, "CANCELS_POLL_S", 0.01)
    pending = [
        {"order_id": "1", "status": "cancel pending"},
        {"order_id": "2", "status": "cancelled"},
    ]
    ended = [{"order_id": "1", "status": "cancelled"}, {"order_id": "2", "status": "cancelled"}]
    account.order_books = [pending, pending, ended]
    answer = _on(exit_all=True)
    assert account.reads_before_exit == 3 and account.calls.count("live_exit_all") == 1
    step = next(s for s in answer.state.report["steps"] if s["step"] == "live_exit_all")
    assert step["ok"] and step["detail"]["cancels_shown"] is True


def test_exit_all_goes_regardless_once_the_wait_is_up(account, monkeypatch):
    monkeypatch.setattr(killswitch, "CANCELS_POLL_S", 0.01)
    monkeypatch.setattr(killswitch, "CANCELS_SHOW_WITHIN_S", 0.05)
    account.order_books = [[{"order_id": "2", "status": "open"}]]  # its cancel never shows
    started = time.monotonic()
    answer = _on(exit_all=True)
    assert time.monotonic() - started < 2
    assert account.calls.count("live_exit_all") == 1 and account.reads_before_exit >= 2
    step = next(s for s in answer.state.report["steps"] if s["step"] == "live_exit_all")
    assert step["detail"]["cancels_shown"] is False


def test_only_the_orders_it_cancelled_are_waited_for(account, monkeypatch):
    monkeypatch.setattr(killswitch, "CANCELS_SHOW_WITHIN_S", 5)
    # Order 9 was not cancelled by the switch (a cancel of it failed, or it came later).
    account.order_books = [[{"order_id": "9", "status": "open"}]]
    account.cancel_fails = {"9"}
    started = time.monotonic()
    answer = _on(exit_all=True)
    exit_all = next(s for s in answer.state.report["steps"] if s["step"] == "live_exit_all")
    assert exit_all["detail"]["cancels_shown"] is True  # order 9 was not waited for
    assert time.monotonic() - started < 3


def test_without_exit_all_nothing_is_waited_for(account):
    _on(exit_all=False)
    assert (
        account.book_reads == 1 and "live_exit_all" not in account.calls
    )  # the look for left-overs


def test_the_report_carries_what_became_of_each_position(account):
    each = [
        {"exchange": "NFO", "symbol": "CE", "product": "MIS", "outcome": "sent", "orderids": ["7"]},
        {"exchange": "NSE", "symbol": "SBIN", "product": "CNC", "outcome": "not_sent",
         "reason": "SBIN has a SELL 10 LIMIT order working to close it, so no exit was sent."},
    ]  # fmt: skip
    account.exit_all_status = 400
    account.exit_all_body = {
        "status": "error",
        "message": "Exit all did not close every position. Of 1 exit, 1 sent.",
        "positions": each,
    }
    answer = _on(exit_all=True)
    step = next(s for s in answer.state.report["steps"] if s["step"] == "live_exit_all")
    assert step["ok"] is False
    assert step["words"] == "Exit all: Exit all did not close every position. Of 1 exit, 1 sent."
    assert step["detail"]["positions"] == each
    assert step["detail"]["counts"] == {"not_sent": 1, "sent": 1}


def test_every_step_is_tried_whatever_broke_before_it(account, risk_store):
    account.broken = {"live_cancel_all", "gtt_book", "sandbox_cancel_all", "mcp"}
    answer = _on(exit_all=True)
    assert answer.status == 200 and gate.GATE.state().on and risk_store.state().on
    tried = [step["step"] for step in answer.state.report["steps"]]
    # The GTTs are cancelled after the sweep and before Exit all: with Exit all asked and the
    # order book unreadable the switch cancels nothing, GTT stops included (review HIGH-2).
    assert tried == [
        "saved", "told", "drain", "live_orders", "live_orders_again", "live_gtts",
        "live_exit_all", "sandbox_orders", "sandbox_gtts", "sandbox_exit_all", "mcp", "agent",
    ]  # fmt: skip
    failed = {s["step"] for s in answer.state.report["steps"] if not s["ok"]}
    assert failed == {"live_orders", "live_gtts", "live_orders_again", "sandbox_orders", "mcp"}


def test_in_the_sandbox_stage_the_live_account_is_untouched(account, monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    answer = _on(exit_all=True)
    assert answer.status == 200
    assert not [c for c in account.calls if c.startswith(("live", "gtt_book"))]
    assert "sandbox_exit_all" in account.calls


def test_without_a_broker_login_the_live_steps_say_so(account):
    owner = killswitch.Owner(user="owner", surface="app", actor="owner", api_key="KEY")
    answer = killswitch.activate(owner, exit_all=False, phrase="STOP")
    notes = [s for s in answer.state.report["steps"] if s["step"] == "live"]
    assert notes == [{"step": "live", "ok": False, "words": words.KS_LIVE_NOT_REACHED}]


def test_a_send_on_its_way_is_waited_for_then_swept_again(account, monkeypatch):
    kind = gate._Kind(gate.LIVE, gate._upstox_place, gate._refuse_with_response, None)
    order = {"symbol": "CE", "exchange": "NFO", "action": "BUY", "quantity": "65", "product": "MIS"}
    gate.GATE.set_state(KillSwitchState())
    waiting = gate.GATE.admit(kind, (order, "token"), {}).token  # never answered
    answered = gate.GATE.admit(kind, (order, "token"), {}).token
    threading.Timer(0.2, gate.GATE.settle, (answered, gate.ANSWERED, "OID")).start()
    started = time.monotonic()
    answer = _on()
    assert time.monotonic() - started >= killswitch.DRAIN_S
    drain = next(s for s in answer.state.report["steps"] if s["step"] == "drain")
    assert drain["detail"] == {"sent": 2, "waiting": 1, "stopped": 0} and not drain["ok"]
    assert account.calls.count("live_cancel_all") == 2  # looked again for the one still on its way
    assert waiting is not None


def _two_activations(account):
    """Barrier-synchronised: both ask together; one turns it on, the other is told it is on."""
    start = threading.Barrier(2)
    answers = []

    def ask():
        start.wait(WAIT)
        answers.append(_on())

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(JOIN_S)
    assert not any(thread.is_alive() for thread in threads), "an activation never ended"
    statuses = sorted(a.status for a in answers)
    assert statuses in ([200, 200], [200, 409])
    assert account.calls.count("live_cancel_all") == 1
    assert (
        sum(
            a.message.startswith("The kill switch is already on") or a.status == 409
            for a in answers
        )
        == 1
    )


def test_two_activations_at_once_run_the_steps_once(account):
    _two_activations(account)


def test_two_activations_at_once_hold_however_slowly_the_switch_is_saved(
    account, risk_store, monkeypatch
):
    """The same with each save taking a second and a half, as a commit's fsync can under heavy
    disk writing (this test failed on a ten-second join while packages were being installed)."""
    save = risk_store.save_state

    def slow(**changes):
        time.sleep(1.5)
        return save(**changes)

    monkeypatch.setattr(risk_store, "save_state", slow)
    _two_activations(account)


def test_it_never_touches_analyze_mode_or_the_order_mode(account, monkeypatch):
    import database.auth_db as auth_db
    import database.settings_db as settings_db

    def forbidden(*args, **kwargs):
        raise AssertionError("the kill switch changed a mode")

    monkeypatch.setattr(settings_db, "set_analyze_mode", forbidden)
    for name in ("set_order_mode", "update_order_mode"):
        if hasattr(auth_db, name):
            monkeypatch.setattr(auth_db, name, forbidden)
    assert _on(exit_all=True).status == 200


# -- resuming -------------------------------------------------------------------------------------


def _resume(phrase="STOP"):
    return killswitch.resume(OWNER, phrase=phrase)


def _on_since(seconds_ago, **fields):
    state = KillSwitchState(
        on=True,
        since=utcnow() - timedelta(seconds=seconds_ago),
        activation_id="ks-test",
        **fields,
    )
    gate.GATE.set_state(state)
    return state


def test_resume_needs_the_phrase_and_the_hold(account, risk_store):
    _on_since(10)
    assert _resume("go").status == 400
    early = _resume()
    assert early.status == 423 and re.search(r"\b5\d seconds from now\b", early.message)
    assert gate.GATE.state().on


def test_resume_waits_for_a_running_activation_and_an_exit_all(account):
    _on_since(120, running=True)
    killswitch._running.add("ks-test")
    try:
        assert _resume().status == 409
    finally:
        killswitch._running.discard("ks-test")
    _on_since(120)
    from sudarshan.books import exit_guard

    with exit_guard.EXITS.every("live"):
        answer = _resume()
    assert (answer.status, answer.message) == (409, words.KS_EXIT_ALL_STILL_PLACED)


def test_resume_turns_it_off_saved_first_and_lets_the_agent_go_only_if_it_stopped_it(
    account, risk_store
):
    _on_since(120, agent_engaged_by_us=True)
    account.agent_on = True
    answer = _resume()
    assert (answer.status, answer.message) == (200, words.KS_RESUMED)
    assert not gate.GATE.state().on and not risk_store.state().on
    assert account.calls[-2:] == ["agent_off", "telegram"]
    account.calls.clear()
    _on_since(120, agent_engaged_by_us=False)
    account.agent_on = True  # stopped by the owner himself, not by the switch
    assert _resume().status == 200
    assert "agent_off" not in account.calls


def test_a_switch_that_cannot_be_saved_as_off_stays_on(account, risk_store, monkeypatch):
    _on_since(120)

    def broken(**changes):
        raise RuntimeError("disk full")

    monkeypatch.setattr(risk_store, "save_state", broken)
    answer = _resume()
    assert (answer.status, answer.message) == (503, words.KS_NOT_SAVED_OFF)
    assert gate.GATE.state().on


def test_it_stays_on_across_a_restart(account, risk_store, monkeypatch):
    assert _on().status == 200
    restarted = gate.Gate(store=risk_store)
    monkeypatch.setattr(gate, "GATE", restarted)
    assert restarted.state().on


def test_an_activation_cut_short_by_a_restart_is_settled_and_said(account, risk_store, monkeypatch):
    risk_store.save_state(on=True, since=utcnow(), activation_id="ks-old", running=True)
    restarted = gate.Gate(store=risk_store)
    monkeypatch.setattr(gate, "GATE", restarted)
    killswitch.recover()
    state = restarted.state()
    assert state.on and not state.running
    assert state.report["restarted"] == words.KS_RESTARTED
    assert not risk_store.state().running


def test_upstox_s_own_kill_switch_is_never_set():
    """It needs flat positions and locks the segment for 12 hours: SUDARSHAN only reads it."""
    for path in REPO.rglob("*.py"):
        if any(part in {".venv", "node_modules", "tests", "test"} for part in path.parts):
            continue
        text = path.read_text(errors="ignore")
        for line in text.splitlines():
            if "user/kill-switch" in line:
                assert not re.search(r"post|put|patch", line, re.IGNORECASE), f"{path}: {line}"


# -- what it will cancel, counted fresh (amendment R1) ---------------------------------------------


def test_the_live_preview_counts_orders_gtts_and_the_stops_that_protect_positions(monkeypatch):
    import broker.upstox.api.order_api as order_api
    import services.gtt_orderbook_service as gtt_book
    from sudarshan.guard import readers

    monkeypatch.setattr(readers, "live_rows", lambda auth: [
        {"instrument_token": "NSE_FO|1", "product": "I", "quantity": 65},
        {"instrument_token": "NSE_FO|2", "product": "D", "quantity": -30},
        {"instrument_token": "NSE_FO|3", "product": "I", "quantity": 0},
    ])  # fmt: skip

    def order(token, product, side, kind, status="open"):
        return {"instrument_token": token, "product": product, "transaction_type": side,
                "order_type": kind, "status": status}  # fmt: skip

    monkeypatch.setattr(order_api, "get_order_book", lambda auth: {"status": "success", "data": [
        order("NSE_FO|1", "I", "SELL", "SL"),  # protects the long
        order("NSE_FO|1", "I", "SELL", "SL-M", "trigger pending"),  # protects it too
        order("NSE_FO|1", "I", "BUY", "SL"),  # a buy stop on a long protects nothing
        order("NSE_FO|1", "D", "SELL", "SL"),  # another product: no position there
        order("NSE_FO|2", "D", "BUY", "SL"),  # protects the short
        order("NSE_FO|2", "D", "BUY", "LIMIT"),  # a limit is not a stop
        order("NSE_FO|1", "I", "SELL", "SL", "complete"),  # done: not open
    ]})  # fmt: skip
    monkeypatch.setattr(
        gtt_book, "get_gtt_orderbook_with_auth", lambda *a: (True, {"data": [{}, {}]}, 200)
    )
    counts = killswitch.preview_live(OWNER)
    assert counts == {"orders": 6, "stops": 3, "protected": 2, "positions": 2, "gtts": 2}


def test_e67_a_stop_that_has_triggered_is_counted_as_the_stop_it_is(monkeypatch):
    """Upstox may list it as the LIMIT or MARKET order it became: turning the switch on takes it all
    the same, so what stood between the owner and the loss is said before and after."""
    import broker.upstox.api.order_api as order_api
    from sudarshan.guard import readers

    held = [{"instrument_token": "NSE_FO|1", "product": "I", "quantity": 65}]
    monkeypatch.setattr(readers, "live_rows", lambda auth: held)

    def order(orderid, kind, trigger, status="open"):
        return {"order_id": orderid, "instrument_token": "NSE_FO|1", "product": "I",
                "transaction_type": "SELL", "order_type": kind, "trigger_price": trigger,
                "price": 87.0, "status": status}  # fmt: skip

    for kind in ("LIMIT", "MARKET", "SL"):
        rows = [order("1", kind, 88.0), order("2", "LIMIT", 0)]
        book = {"status": "success", "data": rows}
        monkeypatch.setattr(order_api, "get_order_book", lambda auth, book=book: book)
        counts = killswitch.preview_live(OWNER, gtts=False)
        assert (counts["orders"], counts["stops"], counts["protected"]) == (2, 1, 1), kind
        seen = {row["order_id"]: row for row in rows}
        assert killswitch._stops_cancelled(OWNER, ["1", "2"], seen) == {"stops": 1, "protected": 1}
        monkeypatch.setattr(readers, "instrument_token", lambda symbol, exchange: "NSE_FO|1")
        unwatched = [{"symbol": "NIFTY", "exchange": "NFO", "product": "MIS", "reason": ""}]
        cancels = killswitch._Cancels()
        cancels.ids = ["1", "2"]
        assert killswitch._stops_gone(unwatched, cancels, seen) == (1, 0), kind


def test_the_sandbox_preview_reads_the_sandbox_s_books(monkeypatch):
    import services.sandbox_service as sandbox

    monkeypatch.setenv(flag.ENV, "sandbox")
    monkeypatch.setattr(sandbox, "sandbox_get_orderbook", lambda key, data: (True, {"data": {"orders": [
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "action": "SELL", "pricetype": "SL",
         "order_status": "trigger pending"},
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "action": "BUY", "pricetype": "LIMIT",
         "order_status": "open"},
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "action": "SELL", "pricetype": "SL",
         "order_status": "cancelled"},
    ]}}, 200))  # fmt: skip
    monkeypatch.setattr(sandbox, "sandbox_get_positions", lambda key, data: (True, {"data": [
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "quantity": 10}]}, 200))  # fmt: skip
    monkeypatch.setattr(sandbox, "sandbox_gtt_orderbook", lambda key: (True, {"data": [{}]}, 200))
    counts = killswitch.preview(OWNER)
    assert counts == {"orders": 2, "gtts": 1, "stops": 1, "protected": 1, "positions": 1}
