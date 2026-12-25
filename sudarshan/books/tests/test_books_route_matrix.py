"""Every order route in each state of the account (v0.28.0, M6.9): what outside platforms send does
what it did, and what the owner presses on the app's own pages goes at once (``route_world.py``).
"""

from __future__ import annotations

import json

import pytest
import route_world
from route_world import CASES, LOT, ROUTES, STATES, X

from sudarshan.books import kept

#: What v0.28.0 changed for a request that names no mode, and nothing else: the app's own Exit
#: waited in the Action Center in this one state. No outside platform can ask this route: it needs
#: the owner's login and the page's token.
CHANGED = {("/close_position", "analyze", "semi_auto")}


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    route_world.Routes.forget()


@pytest.fixture
def world(monkeypatch):
    made = route_world.Routes(monkeypatch)
    yield made
    made.rest()


def _was(what: str, pipe: str, mode: str) -> dict:
    return json.loads(route_world.UNNAMED.read_text(encoding="utf-8"))[what][f"{pipe} {mode}"]


@pytest.mark.parametrize(
    ("what", "pipe", "mode"), [case for case in CASES if case not in CHANGED],
    ids=lambda each: str(each).strip("/").replace("/", "."),
)  # fmt: skip
def test_a_request_that_names_no_mode_does_byte_for_byte_what_v0270_did(
    monkeypatch, what, pipe, mode
):
    """The recording is of the release before (``route_world.py --write`` run at v0.27.0): the
    status, the bytes of the answer, what reached Upstox or the sandbox and with which figures, and
    what was left waiting.

    The scalping terminal's closes are kept with one note of ours beside the order, whoever asked:
    that it is a close, and in which mode. It is taken off before the order is sent, and only the
    owner's own login and page can ask these two routes."""
    did = route_world.did(monkeypatch, what, pipe, mode)
    notes = [order.pop(kept.KEY, None) for _kind, order in did["waiting"]]
    assert did == _was(what, pipe, mode)
    a_close = what in ("/scalping/api/close_leg", "/scalping/api/close_all")
    assert notes == [{"decided_in": pipe, "closes": True} if a_close else None for _ in notes]


@pytest.mark.parametrize(("pipe", "mode"), STATES)
@pytest.mark.parametrize("route", route_world.PAGE_OF_V0270)
def test_a_page_of_v0270_still_open_on_a_phone_is_answered_as_v0270_answered_it(
    monkeypatch, route, pipe, mode
):
    """Quick order named its mode then, and nothing else: its Exit half is refused in words where it
    would only wait, though the scalping terminal's Close, on the same route, now names one too."""
    did = route_world.did(monkeypatch, route, pipe, mode, expected_mode=pipe)
    if (route, pipe, mode) in CHANGED:
        assert did["waiting"] == [] and [each[0] for each in did["sent"]] == ["sandbox"]
        return
    notes = [order.pop(kept.KEY, None) for _kind, order in did["waiting"]]
    was = json.loads(route_world.NAMED_THEN.read_text(encoding="utf-8"))
    assert did == was[route][f"{pipe} {mode}"]
    assert all(note["decided_in"] == pipe for note in notes)


def test_the_recording_covers_every_order_route_and_every_state():
    recorded = json.loads(route_world.UNNAMED.read_text(encoding="utf-8"))
    assert set(recorded) == set(ROUTES) | {f"approve {route}" for route in route_world.QUEUED}
    for route in ROUTES:
        assert set(recorded[route]) == {f"{pipe} {mode}" for pipe, mode in STATES}
    # Each is a request that did something: sent, left waiting, or refused in words.
    for states in recorded.values():
        for one in states.values():
            assert one["sent"] or one["waiting"] or one["status"] == 403


def test_no_order_route_of_the_app_is_missing_from_the_recording():
    """A new way to send, change or cancel an order is added to the world, or this fails."""
    words = ("order", "position", "close", "cancel")
    asked = {
        rule.rule.rstrip("/")
        for rule in route_world.Routes._app().url_map.iter_rules()
        if "POST" in rule.methods and any(word in rule.rule for word in words)
    }
    reads = {"/api/v1/orderbook", "/api/v1/orderstatus", "/api/v1/positionbook",
             "/api/v1/openposition", "/api/v1/gttorderbook"}  # fmt: skip
    # A strategy run keeps the pipe it was started with, whatever the app's mode.
    runs = {"/api/v1/strategy/orders", "/api/v1/strategy/close_leg", "/api/v1/strategy/close_all"}
    # The answers to an order that waits: the approval is recorded for each kind of order.
    said = {"/action-center/approve/<int:order_id>", "/action-center/reject/<int:order_id>"}
    assert asked - reads - runs - said == set(ROUTES)


# -- the app's own Exit, Exit all, Cancel, Cancel all and Modify: at once in every state ---------

END = {"live": "upstox", "analyze": "sandbox"}
OWN = {
    "/close_position": {"live": "place_smartorder_api", "analyze": "sandbox_place_smart_order"},
    "/close_all_positions": {"live": "close_all_positions", "analyze": "sandbox_close_position"},
    "/cancel_order": {"live": "cancel_order", "analyze": "sandbox_cancel_order"},
    "/cancel_all_orders": {"live": "cancel_all_orders_api",
                           "analyze": "sandbox_cancel_all_orders"},
    "/modify_order": {"live": "modify_order", "analyze": "sandbox_modify_order"},
    "/cancel_gtt_order": {"live": "cancel_gtt_order", "analyze": "sandbox_cancel_gtt_order"},
    "/modify_gtt_order": {"live": "modify_gtt_order", "analyze": "sandbox_modify_gtt_order"},
    "/scalping/api/cancel_all": {"live": "cancel_all_orders_api",
                                 "analyze": "sandbox_cancel_all_orders"},
}  # fmt: skip


@pytest.mark.parametrize(("pipe", "mode"), STATES)
@pytest.mark.parametrize("route", OWN)
def test_what_the_owner_presses_to_get_out_goes_at_once_and_never_waits(world, route, pipe, mode):
    """As the app's pages ask it from v0.28.0: the request names the mode it was decided in."""
    world.switch(pipe, mode)
    did = world.ask(route, expected_mode=pipe)
    assert (did["status"], did["waiting"]) == (200, [])
    assert [each[:2] for each in did["sent"]] == [[END[pipe], OWN[route][pipe]]]


@pytest.mark.parametrize("named", [{}, {"expected_mode": "analyze"}])
def test_the_app_s_exit_in_analyze_and_semi_auto_is_the_same_exit_as_in_auto(world, named):
    world.switch("analyze", "auto")
    auto = world.ask("/close_position", **named)
    world.switch("analyze", "semi_auto")
    semi = world.ask("/close_position", **named)
    assert semi == auto and semi["waiting"] == []
    [[end, call, order]] = semi["sent"]
    assert (end, call) == ("sandbox", "sandbox_place_smart_order")
    assert (order["symbol"], order["product_type"], order["position_size"]) == (X, "MIS", "0")


def test_an_exit_in_analyze_with_no_broker_login_is_refused_in_both_modes_and_kept_nowhere(world):
    from database import auth_db

    auth_db.Auth.query.delete()
    auth_db.db_session.commit()
    auth_db.auth_cache.clear()
    for mode in ("auto", "semi_auto"):
        world.switch("analyze", mode)
        did = world.ask("/close_position")
        assert (did["status"], did["sent"], did["waiting"]) == (403, [], [])
        assert json.loads(did["answer"])["message"] == "Invalid openalgo apikey"


def test_an_alert_s_exit_still_waits_in_semi_auto(world):
    """The door for outside orders is where it was: only the owner's own tap passes it."""
    world.switch("analyze", "semi_auto")
    did = world.ask("/api/v1/placesmartorder", quantity=0, position_size=0)
    assert did["sent"] == [] and [kind for kind, _order in did["waiting"]] == ["smartorder"]


def test_a_cancel_all_by_key_is_still_refused_in_semi_auto(world):
    world.switch("live", "semi_auto")
    for route in ("/api/v1/cancelallorder", "/api/v1/cancelorder", "/scalping/api/cancel_all"):
        did = world.ask(route)
        assert (did["status"], did["sent"], did["waiting"]) == (403, [], []), route


# -- an order kept for approval is never called sent ------------------------------------------------

QUEUED_ANSWERS = json.loads(
    (route_world.UNNAMED.parent / "queued_answers.json").read_text(encoding="utf-8")
)["cases"]


@pytest.mark.parametrize("case", QUEUED_ANSWERS, ids=lambda case: case["name"])
def test_whether_an_answer_waits_for_approval(case):
    """The phone reads the same cases (frontend/src/sudarshan/books/waits.test.tsx)."""
    from sudarshan.books import surface_exits

    answer = case["answer"]
    status = 200 if answer["status"] == "success" else 500
    assert surface_exits.queued((status == 200, answer, status)) is case["waits"]


@pytest.mark.parametrize("pipe", ["live", "analyze"])
def test_the_terminal_s_close_all_says_that_its_closes_wait(world, pipe):
    """It answered "Closed 1 scalping position(s)" while the one close waited for a tap."""
    world.switch(pipe, "semi_auto")
    did = world.ask("/scalping/api/close_all", expected_mode=pipe)
    body = json.loads(did["answer"])
    assert (did["status"], did["sent"]) == (200, []) and len(did["waiting"]) == 1
    assert body["message"] == (
        "1 close waits for your approval in the Action Center. Nothing has gone out yet."
    )
    assert (body["status"], body["mode"]) == ("success", "semi_auto")
    assert [each["status"] for each in body["results"]] == ["waiting"]


def test_a_close_all_of_which_one_went_and_one_waits_says_each(world, monkeypatch):
    """The order mode was switched between the two."""
    from database import scalping_db

    Y = "NIFTY29DEC2625900PE"
    scalping_db.track_symbol(Y, "NFO", "MIS", mode="live")
    row = {"exchange": "NFO", "product": "MIS", "quantity": LOT}
    monkeypatch.setattr(
        "services.positionbook_service.get_positionbook",
        lambda **kwargs: (True, {"data": [{**row, "symbol": X}, {**row, "symbol": Y}]}, 200),
    )
    from database import symbol as master

    contract = master.SymToken.query.filter_by(symbol=X).first()
    copied = {c.name: getattr(contract, c.name) for c in master.SymToken.__table__.columns}
    master.db_session.add(master.SymToken(**{**copied, "id": None, "symbol": Y, "token": "2"}))
    master.db_session.commit()
    world.on_send = lambda call: world.switch(mode="semi_auto")
    did = world.ask("/scalping/api/close_all", expected_mode="live")
    body = json.loads(did["answer"])
    assert len(did["sent"]) == 1 and len(did["waiting"]) == 1
    assert (did["status"], body["status"]) == (200, "error")
    first, second = (each["symbol"] for each in body["results"])
    assert body["message"] == (
        f"Closed 1 of 2 scalping positions. {second}: its close waits for your approval in the "
        "Action Center; nothing has gone out yet."
    )
    assert {first, second} == {X, Y}
    master.SymToken.query.filter_by(symbol=Y).delete()
    master.db_session.commit()
