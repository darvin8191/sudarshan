"""Every order route in each state of the account (v0.28.0, M6.9): what outside platforms send does
what it did, and what the owner presses on the app's own pages goes at once (``route_world.py``).
"""

from __future__ import annotations

import json

import pytest
import route_world
from route_world import CASES, KEY_ROUTES, LOT, ROUTES, STATES, X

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
    what was left waiting."""
    assert route_world.did(monkeypatch, what, pipe, mode) == _was(what, pipe, mode)


def test_the_recording_covers_every_order_route_and_every_state():
    kept = json.loads(route_world.UNNAMED.read_text(encoding="utf-8"))
    assert set(kept) == set(ROUTES) | {f"approve {route}" for route in route_world.QUEUED}
    for route in ROUTES:
        assert set(kept[route]) == {f"{pipe} {mode}" for pipe, mode in STATES}
    # Each is a request that did something: sent, left waiting, or refused in words.
    for states in kept.values():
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


def test_the_world_s_own_orders_are_what_the_tests_say():
    assert KEY_ROUTES["/api/v1/placeorder"]["quantity"] == LOT
