"""An order, a cancel or a change that names the mode it was decided in, on every route the app's own
pages use, and through the Action Center (D22, v0.28.0: `expected_mode.py`, `kept.py`).

The routes, the services and the switches are OpenAlgo's own (`route_world.py`); only the two ends
are stand-ins. Requests that name no mode are held to v0.27.0 in `test_books_route_matrix.py`.
"""

from __future__ import annotations

import json

import pytest
import route_world
from route_world import LOT, QUEUED, SESSION_ROUTES, STATES, X

from sudarshan.books import expected_mode, kept

#: The API routes the app's own pages send an order through, or could (an alert's never name a mode).
NAMED_KEY_ROUTES = {
    "/api/v1/placeorder", "/api/v1/placesmartorder", "/api/v1/basketorder", "/api/v1/splitorder",
    "/api/v1/optionsorder", "/api/v1/optionsmultiorder", "/api/v1/placegttorder",
}  # fmt: skip
NAMED = sorted({*SESSION_ROUTES, *NAMED_KEY_ROUTES})
OTHER = {"live": "analyze", "analyze": "live"}
SAID = {"live": expected_mode.SWITCHED_TO_LIVE, "analyze": expected_mode.SWITCHED_TO_ANALYZE}


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    route_world.Routes.forget()


@pytest.fixture
def world(monkeypatch):
    made = route_world.Routes(monkeypatch)
    yield made
    made.rest()


def _refused(did: dict, pipe: str) -> None:
    body = json.loads(did["answer"])
    assert (did["status"], did["sent"], did["waiting"]) == (412, [], [])
    assert body == {
        "status": "error", "message": SAID[pipe], "mode_changed": True, "platform_mode": pipe,
    }  # fmt: skip


@pytest.mark.parametrize(("pipe", "mode"), STATES)
@pytest.mark.parametrize("route", NAMED)
def test_decided_in_the_other_mode_it_is_refused_in_words_and_goes_nowhere(
    world, route, pipe, mode
):
    """Not to the other pipe, and not to wait in the Action Center of the other mode either."""
    world.switch(pipe, mode)
    _refused(world.ask(route, expected_mode=OTHER[pipe]), pipe)


@pytest.mark.parametrize("pipe", ["live", "analyze"])
@pytest.mark.parametrize("route", NAMED)
def test_decided_in_the_mode_the_app_is_in_it_does_what_the_same_request_without_the_field_does(
    world, route, pipe
):
    world.switch(pipe, "auto")
    was = json.loads(route_world.UNNAMED.read_text(encoding="utf-8"))[route][f"{pipe} auto"]
    assert world.ask(route, expected_mode=pipe) == was


@pytest.mark.parametrize("route", NAMED)
def test_a_mode_that_is_neither_word_is_refused_never_guessed(world, route):
    did = world.ask(route, expected_mode="sandbox")
    assert (did["status"], did["sent"], did["waiting"]) == (412, [], [])
    assert json.loads(did["answer"])["message"] == expected_mode.NOT_UNDERSTOOD


def test_every_route_that_takes_the_field_is_in_these_tests():
    """A route that takes it off the body and is not asked here is one nobody checked."""
    app = route_world.Routes._app()
    marked = set()
    for name, view in app.view_functions.items():
        call = getattr(getattr(view, "view_class", None), "post", view)
        while call is not None:
            if getattr(call, "__code__", None) and call.__code__.co_qualname.startswith(
                "from_request."
            ):
                marked.add(name)
            call = getattr(call, "__wrapped__", None)
    taken = {rule.rule.rstrip("/") for rule in app.url_map.iter_rules() if rule.endpoint in marked}
    approvals = {"/action-center/approve/<int:order_id>", "/action-center/approve-all"}
    assert taken == set(NAMED) | approvals


def test_a_switch_that_lands_between_the_route_and_its_service_sends_nothing(world, monkeypatch):
    """The route reads the toggle (for its API key) and the service reads it again: the service's
    read picks the pipe, and it is the one that is asked."""
    import services.cancel_order_service as service

    world.switch("analyze", "auto")
    real = service.get_analyze_mode
    monkeypatch.setattr(service, "get_analyze_mode", lambda: world.switch("live") or real())
    _refused(world.ask("/cancel_order", expected_mode="analyze"), "live")


@pytest.mark.parametrize("route", ["/api/v1/optionsorder", "/api/v1/optionsmultiorder"])
def test_a_switch_in_the_middle_of_several_orders_never_sends_the_rest_the_other_way(world, route):
    """The first part went to the sandbox it was decided for; the rest is refused, each in words."""
    world.switch("analyze", "auto")
    world.on_send = lambda call: world.switch("live")
    more = {"quantity": 2 * LOT, "splitsize": LOT} if route.endswith("optionsorder") else {}
    did = world.ask(route, expected_mode="analyze", **more)
    assert [each[0] for each in did["sent"]] == ["sandbox"]
    results = json.loads(did["answer"])["results"]
    assert [each["status"] for each in results] == ["success", "error"]
    assert results[1]["message"] == expected_mode.SWITCHED_TO_LIVE


def test_a_close_all_switched_in_the_middle_says_each_and_tells_the_page_the_mode(
    world, monkeypatch
):
    from database import scalping_db

    scalping_db.track_symbol("SBIN", "NSE", "MIS", mode="analyze")
    rows = [{"symbol": X, "exchange": "NFO", "product": "MIS", "quantity": LOT},
            {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "quantity": 1}]  # fmt: skip
    monkeypatch.setattr(
        "services.positionbook_service.get_positionbook",
        lambda **kwargs: (True, {"data": rows}, 200),
    )
    world.switch("analyze", "auto")
    world.on_send = lambda call: world.switch("live")
    did = world.ask("/scalping/api/close_all", expected_mode="analyze")
    body = json.loads(did["answer"])
    assert [each[0] for each in did["sent"]] == ["sandbox"]
    assert body["status"] == "error" and SAID["live"] in body["message"]
    assert (body["mode_changed"], body["platform_mode"]) == (True, "live")


# -- an order that waits keeps the mode it was decided in ------------------------------------------------


@pytest.mark.parametrize("pipe", ["live", "analyze"])
@pytest.mark.parametrize("route", QUEUED)
def test_approved_in_the_mode_it_was_decided_in_it_goes_as_it_always_did(world, route, pipe):
    world.switch(pipe, "semi_auto")
    number = world.post(route, expected_mode=pipe).get_json()["pending_order_id"]
    was = json.loads(route_world.UNNAMED.read_text(encoding="utf-8"))
    did = world.ask(f"/action-center/approve/{number}", expected_mode=pipe)
    assert did == was[f"approve {route}"][f"{pipe} semi_auto"]


@pytest.mark.parametrize("pipe", ["live", "analyze"])
@pytest.mark.parametrize("route", QUEUED)
def test_a_practice_order_approved_after_a_switch_never_goes_live_and_the_other_way_round(
    world, route, pipe
):
    world.switch(pipe, "semi_auto")
    number = world.post(route, expected_mode=pipe).get_json()["pending_order_id"]
    world.switch(OTHER[pipe])
    did = world.ask(f"/action-center/approve/{number}", expected_mode=OTHER[pipe])
    assert (did["status"], did["sent"]) == (412, [])
    assert json.loads(did["answer"])["message"] == kept.still_waits(pipe)
    # It waits as it did, and goes once the app is back where it was decided.
    [[_kind, order]] = world.waiting()
    assert order[kept.KEY] == {"decided_in": pipe}
    world.switch(pipe)
    again = world.ask(f"/action-center/approve/{number}", expected_mode=pipe)
    assert again["status"] == 200 and {each[0] for each in again["sent"]} == {
        "live": {"upstox"}, "analyze": {"sandbox"},
    }[pipe]  # fmt: skip
    assert world.waiting() == []


def test_an_approval_pressed_on_a_page_in_the_other_mode_approves_nothing(world):
    world.switch("live", "semi_auto")
    number = world.post("/api/v1/placeorder").get_json()["pending_order_id"]  # an alert's
    for path in (f"/action-center/approve/{number}", "/action-center/approve-all"):
        did = world.ask(path, expected_mode="analyze")
        assert (did["status"], did["sent"]) == (412, [])
        assert json.loads(did["answer"])["message"] == expected_mode.SWITCHED_TO_LIVE
        assert len(world.waiting()) == 1


def test_a_switch_that_lands_as_an_alert_s_order_is_approved_puts_it_back(world, monkeypatch):
    """The approval named Analyze; the toggle goes Live before the order service reads it."""
    import services.place_order_service as service

    world.switch("analyze", "semi_auto")
    number = world.post("/api/v1/placeorder").get_json()["pending_order_id"]
    real = service.get_analyze_mode
    monkeypatch.setattr(service, "get_analyze_mode", lambda: world.switch("live") or real())
    did = world.ask(f"/action-center/approve/{number}", expected_mode="analyze")
    body = json.loads(did["answer"])
    assert (did["status"], did["sent"], len(world.waiting())) == (412, [], 1)
    assert (body["message"], body["platform_mode"]) == (expected_mode.SWITCHED_TO_LIVE, "live")


def test_the_page_is_told_in_words_and_never_shows_the_note_as_a_field(world):
    world.switch("analyze", "semi_auto")
    world.post("/api/v1/placeorder", expected_mode="analyze")
    world.post("/api/v1/placeorder")
    data = world.client.get("/action-center/api/data?status=pending").get_json()["data"]["orders"]
    assert sorted(str(order.get("placed_in")) for order in data) == ["Analyze mode", "None"]
    assert all(kept.KEY not in order["raw_order_data"] for order in data)


@pytest.mark.parametrize("note", ["live", {}, {"decided_in": "paper"}, None])
def test_a_note_that_says_nothing_known_is_no_note(note):
    order, read = kept.taken({"symbol": X, kept.KEY: note})
    assert read.decided_in is None and kept.shown({kept.KEY: note}) == {}
    assert order["symbol"] == X
