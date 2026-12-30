"""What Telegram says of a GTT (E70, sudarshan/books/gtt_told.py): "Order Update" and the time was
all it said of a Protect placed in Live, and nothing came of its change or its removal."""

from __future__ import annotations

import pytest
from test_books_exit_alerts import ANALYZE, LIVE
from test_books_exit_alerts import alert as alert  # noqa: F401  (a fixture)

import blueprints.orders as orders
from sudarshan.books import gtt_told

PROTECT = {
    "strategy": "Protect", "trigger_type": "SINGLE", "exchange": "NSE", "symbol": "GOLDBEES",
    "action": "SELL", "product": "CNC", "quantity": 1040, "pricetype": "LIMIT", "price": 98,
    "triggerprice_sl": 98, "triggerprice_tg": 0,
}  # fmt: skip
OCO = {
    "strategy": "My script", "trigger_type": "OCO", "exchange": "NFO",
    "symbol": "NIFTY27OCT2625900CE", "action": "SELL", "product": "NRML", "quantity": "65",
    "triggerprice_sl": "88.5", "triggerprice_tg": "132",
}  # fmt: skip
NUMBER = "GTT-C261231098691584"
DONE = {"status": "success", "trigger_id": NUMBER}


@pytest.fixture
def log(monkeypatch):
    """OpenAlgo's own order log and the sandbox's, empty."""
    from database import analyzer_db, apilog_db

    for module, table in ((apilog_db, apilog_db.OrderLog), (analyzer_db, analyzer_db.AnalyzerLog)):
        module.Base.metadata.create_all(module.engine)
        table.query.delete()
        module.db_session.commit()
        module.db_session.remove()
    return apilog_db.async_log_order, analyzer_db.async_log_analyzer


def test_a_protect_placed_says_what_it_sells_and_when(alert):  # noqa: F811
    assert alert("placegttorder", PROTECT, DONE) == (
        "*GTT placed*\nStrategy: *Protect*\n" + LIVE + "Symbol: `GOLDBEES`\n"
        "SELL 1,040 at trigger ₹98.00\nNSE, CNC\nGTT ID: `GTT-C261231098691584`\nTime: 10:52:13"
    )


def test_one_with_two_triggers_and_one_of_the_sandbox(alert):  # noqa: F811
    said = alert("placegttorder", OCO, {**DONE, "mode": "analyze"})
    assert said == (
        "*GTT placed*\nStrategy: *My script*\n" + ANALYZE + "Symbol: NIFTY 27 OCT 25900 CE\n"
        "SELL 65 at trigger ₹88.50 or ₹132.00\nNFO, NRML\nGTT ID: `GTT-C261231098691584`\n"
        "Time: 10:52:13"
    )


def test_a_change_says_what_it_is_now(alert):  # noqa: F811
    asked = {**PROTECT, "trigger_id": NUMBER, "quantity": 30, "triggerprice_sl": 99.5}
    said = alert("modifygttorder", asked, DONE)
    assert said.startswith("*GTT changed*\n") and "SELL 30 at trigger ₹99.50" in said


def test_a_removal_names_what_it_was_as_it_was_last_changed(alert, log):  # noqa: F811
    placed, sandboxed = log
    placed("placegttorder", PROTECT, DONE)
    placed("placegttorder", {**PROTECT, "symbol": "INFY"}, {**DONE, "trigger_id": NUMBER + "9"})
    placed("modifygttorder", {**PROTECT, "trigger_id": NUMBER, "triggerprice_sl": 99.5}, DONE)
    refused = {"status": "error", "message": "Trigger price is too far"}
    placed("modifygttorder", {**PROTECT, "trigger_id": NUMBER, "triggerprice_sl": 1}, refused)
    sandboxed({**OCO, "api_type": "placegttorder"}, DONE, "placegttorder")
    said = alert("cancelgttorder", {"trigger_id": NUMBER}, DONE)
    assert said == (
        "*GTT cancelled*\n" + LIVE + "Symbol: `GOLDBEES`\nSELL 1,040 at trigger ₹99.50\nNSE, CNC\n"
        "GTT ID: `GTT-C261231098691584`\nTime: 10:52:13"
    )
    said = alert("cancelgttorder", {"trigger_id": NUMBER}, {**DONE, "mode": "analyze"})
    assert "Symbol: NIFTY 27 OCT 25900 CE\nSELL 65 at trigger ₹88.50 or ₹132.00" in said


@pytest.mark.parametrize("why", ["placed in Upstox's app", "the log cannot be read"])
def test_a_removal_of_one_nobody_here_placed_says_its_number(alert, log, monkeypatch, why):  # noqa: F811
    if why == "the log cannot be read":
        monkeypatch.setattr("database.apilog_db.OrderLog.query", None)
    said = alert("cancelgttorder", {"trigger_id": NUMBER}, DONE)
    assert said == f"*GTT cancelled*\n{LIVE}GTT ID: `{NUMBER}`\nTime: 10:52:13"


def test_one_that_fired_in_the_sandbox_and_one_that_ran_out(alert):  # noqa: F811
    fired = {
        "api_type": "gtttriggered", "trigger_id": "G-1", "symbol": "GOLDBEES", "exchange": "NSE",
        "strategy": "Protect", "trigger_prices": [98.0],
    }  # fmt: skip
    answer = {"status": "success", "mode": "analyze", "trigger_id": "G-1", "orderid": "S-7"}
    said = alert("gtttriggered", fired, answer)
    assert said == (
        "*GTT triggered*\nStrategy: *Protect*\n" + ANALYZE + "Symbol: `GOLDBEES`\n"
        "Trigger: ₹98.00\nNSE\nGTT ID: `G-1`\nOrder ID: `S-7`\nTime: 10:52:13"
    )
    ended = {key: value for key, value in fired.items() if key != "trigger_prices"}
    said = alert("gttexpired", ended, {**answer, "orderid": ""})
    assert said.startswith("*GTT expired*\n") and "GOLDBEES" in said and "Order ID" not in said


def test_every_kind_of_gtt_alert_has_words():
    from services.alerts.formatting import GTT_TYPES

    assert set(gtt_told.TITLES) == set(GTT_TYPES)


@pytest.mark.parametrize("route", ["modify", "cancel"])
def test_the_page_names_the_account_in_live_and_goes_with_the_broker_login(monkeypatch, route):
    """Without the key the alert found nobody to tell; with it the order still takes the login's
    own path, which asks no approval and is never routed by the key."""
    from flask import Flask

    import services.cancel_gtt_order_service as cancel_service
    import services.modify_gtt_order_service as modify_service

    given: list[dict] = []

    def answered(**asked):
        given.append(asked)
        return True, DONE, 200

    monkeypatch.setattr(modify_service, "modify_gtt_order", answered)
    monkeypatch.setattr(cancel_service, "cancel_gtt_order", answered)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: "login")
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", lambda user: f"key of {user}")
    monkeypatch.setattr("utils.session.is_session_valid", lambda: True)
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-only", TESTING=True, RATELIMIT_ENABLED=False)
    from limiter import limiter

    limiter.init_app(app)
    app.register_blueprint(orders.orders_bp)
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(user="owner", broker="upstox", logged_in=True)
    answer = client.post(f"/{route}_gtt_order", json={**PROTECT, "trigger_id": NUMBER})
    assert answer.status_code == 200, answer.get_data(as_text=True)
    (asked,) = given
    assert asked["api_key"] == "key of owner"
    assert (asked["auth_token"], asked["broker"]) == ("login", "upstox")
