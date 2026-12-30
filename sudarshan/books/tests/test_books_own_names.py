"""The names kept for the app's own screens (M5.20, v0.27.0 review 4): an order sent to the API
under one of them without the owner's session is recorded as an outside sender's, goes as it was
asked, and its stop is never cancelled as the owner's own. The API's real routes and the real
request hook are used; only the order service behind the route is a stand-in."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import leftover_world as world
import pytest
from flask import Flask
from leftover_table import CASES

import blueprints.sudarshan_books as bridge
import restx_api  # noqa: F401 - whole, at import time, as app.py and legs_world.py have it
from sudarshan.books import leftover_books, leftover_cancel, own_names, telegram_words
from sudarshan.books import leftover_rule as rule

PAIR = next(
    c for c in CASES if c.name == "the target fills and closes the position: the stop is cancelled"
)
OWNER, VIEWER = "account-owner", "member-a"
ALERT = {
    "apikey": world.API_KEY, "strategy": "Options", "exchange": "NFO",
    "symbol": "NIFTY29DEC2625900CE", "action": "SELL", "quantity": 65, "pricetype": "SL",
    "product": "MIS", "price": 87.1, "trigger_price": 88,
}  # fmt: skip


@pytest.fixture
def api(monkeypatch):
    """The API's own blueprint and this lane's, in one app; what the order service was handed."""
    import restx_api.place_order as place_order_route
    import restx_api.place_smart_order as smart_order_route
    from limiter import limiter
    from restx_api import api_v1_bp

    handed: list[dict] = []

    def placed(order_data, api_key, **_more):
        handed.append(dict(order_data))
        return True, {"status": "success", "orderid": "S"}, 200

    monkeypatch.setattr(place_order_route, "place_order", placed)
    monkeypatch.setattr(smart_order_route, "place_smart_order", placed)
    monkeypatch.setattr(bridge, "find_user_by_username", lambda: SimpleNamespace(username=OWNER))
    monkeypatch.setattr("utils.session.is_session_valid", lambda: True)
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-only", RATELIMIT_ENABLED=False, TESTING=True)
    limiter.init_app(app)
    app.register_blueprint(api_v1_bp)
    app.register_blueprint(bridge.sudarshan_books_bp)
    client = app.test_client()
    client.handed = handed
    return client


def log_in(client, user: str) -> None:
    with client.session_transaction() as session:
        session["user"], session["logged_in"] = user, True


def test_every_screen_s_name_and_the_watch_s_are_kept():
    others = {leftover_books.APP_EXIT, leftover_books.WATCH}
    assert own_names.RESERVED == leftover_books.OWN_SCREENS | others
    assert leftover_books.APP_EXIT == telegram_words.APP_EXIT_STRATEGY  # E69: one name
    for name in own_names.RESERVED:
        assert leftover_books.screen(name) in (rule.APP, rule.WATCH)
        assert leftover_books.screen(f"{name}{own_names.OUTSIDE}") == rule.OTHER


def test_a_tradingview_alert_named_like_a_screen_goes_as_asked_under_another_name(api):
    answer = api.post("/api/v1/placeorder", json=ALERT)
    assert answer.status_code == 200 and answer.get_json()["orderid"] == "S"
    (order,) = api.handed
    assert order["strategy"] == "Options (outside sender)"
    assert all(order[name] == value for name, value in ALERT.items() if name != "strategy")


def test_the_owner_s_own_ticket_keeps_its_name(api):
    log_in(api, OWNER)
    assert api.post("/api/v1/placeorder", json=ALERT).status_code == 200
    assert api.handed[0]["strategy"] == "Options"


@pytest.mark.parametrize("why", ["a viewer", "ended", "unreadable"])
def test_a_session_that_is_not_the_owner_s_own_is_an_outside_sender(api, monkeypatch, why):
    log_in(api, VIEWER if why == "a viewer" else OWNER)
    if why == "ended":
        monkeypatch.setattr("utils.session.is_session_valid", lambda: False)
    if why == "unreadable":
        monkeypatch.setattr(bridge, "find_user_by_username", lambda: 1 / 0)
    assert api.post("/api/v1/placeorder", json=ALERT).status_code == 200
    assert api.handed[0]["strategy"] == "Options (outside sender)"


def test_every_kept_name_however_it_is_padded_and_on_a_smart_order_too(api):
    for name in sorted(own_names.RESERVED):
        api.post("/api/v1/placeorder", json={**ALERT, "strategy": f" {name} "})
        assert api.handed[-1]["strategy"] == f"{name} (outside sender)"
    smart = {**ALERT, "strategy": "Positions", "pricetype": "MARKET", "position_size": 0}
    assert api.post("/api/v1/placesmartorder", json=smart).status_code == 200
    assert api.handed[-1]["strategy"] == "Positions (outside sender)"


def test_any_other_name_and_any_other_request_are_left_alone(api):
    for name in ("My strategy", "options", "Options (outside sender)", "TradingView"):
        api.post("/api/v1/placeorder", json={**ALERT, "strategy": name})
        assert api.handed[-1]["strategy"] == name
    assert api.post("/api/v1/placeorder", data="not json").status_code == 500  # as before
    assert api.post("/api/v1/placeorder", json=["Options"]).status_code in (400, 500)
    body = {"strategy": "Options"}
    assert not own_names.keep_for_the_app(body, lambda: True) and body == {"strategy": "Options"}
    assert not own_names.keep_for_the_app({"strategy": 7}, lambda: False)
    assert not own_names.keep_for_the_app(None, lambda: False)


@pytest.mark.parametrize("sender", ["a TradingView alert", "the owner's ticket"])
def test_the_stop_of_an_alert_named_like_a_screen_is_left_and_the_owner_s_is_cancelled(
    api, monkeypatch, sender
):
    """The whole way: the request as it arrives, OpenAlgo's own log row, Upstox's books, the rule.
    The target fills and closes the position; the stop was placed under the name "Options"."""
    from database import apilog_db

    lines = tuple(
        dataclasses.replace(each, by=rule.UNKNOWN) if each.id == "S" else each
        for each in PAIR.orders
    )
    case = dataclasses.replace(PAIR, orders=lines)
    upstox = world.live(monkeypatch, case)

    def placed(order_data, api_key, **_more):  # the service's own log row, as it writes it
        request = {k: v for k, v in order_data.items() if k != "apikey"}
        answer = {"status": "success", "orderid": "S"}
        apilog_db.async_log_order("placeorder", request, answer)
        return True, answer, 200

    monkeypatch.setattr("restx_api.place_order.place_order", placed)
    if sender == "the owner's ticket":
        log_in(api, OWNER)
    assert api.post("/api/v1/placeorder", json=ALERT).status_code == 200
    symbol, _token = world.CONTRACTS[case.exchange]
    answer = leftover_cancel.handle("live", case.exchange, symbol, ["S"])
    outcomes = {row["orderid"]: (row["outcome"], row["why"]) for row in answer["results"]}
    if sender == "the owner's ticket":
        assert upstox.cancelled == ["S"] and outcomes == {"S": ("cancelled", "")}
    else:
        assert upstox.cancelled == [], "an alert's order was cancelled as the owner's own"
        assert outcomes == {"S": ("left", rule.NOT_HIS)}
