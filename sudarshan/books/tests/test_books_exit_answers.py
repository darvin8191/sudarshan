"""An exit or a cancel that may have reached the broker reads as "not confirmed" (M6.9).

The phone holds its Exit while an exit may still be on its way, and releases it only on an
answer that says nothing was sent: a trader told an exit failed sends it again, and a second
exit sized from a book that has not caught up reverses the position instead of closing it.

These pin the server's half of that contract, in the SUDARSHAN blocks of
`blueprints/orders.py`, `broker/upstox/api/order_api.py` and
`services/close_position_service.py`. An answer that may have reached Upstox is a 5xx or
carries `not_confirmed`; a refusal made before anything was sent is a 4xx without it; and no
answer carries an exception's words, which belong in the log.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

import blueprints.orders as orders
import broker.upstox.api.order_api as upstox
import utils.session as session_utils
from sudarshan.books.single_exit import EXIT_NOT_CONFIRMED
from utils.broker_backpressure import BusyResponse
from utils.event_bus import bus

EXIT = {"symbol": "SBIN", "exchange": "NSE", "product": "MIS"}
SECRET_DETAIL = "The read operation timed out"
GET_ORDER_BOOK = upstox.get_order_book  # the real one: the conftest stubs it in every test


def _row_of(quantity):
    """SUDARSHAN M6.9: a raw positions row of the quantity held, whose day figures agree with an
    empty order book (the sizing of an exit reads the row, then the order book)."""
    row = {
        "quantity": int(quantity),
        "instrument_token": "NSE_EQ|1",
        "product": "I",
        "day_buy_quantity": 0,
        "day_sell_quantity": 0,
    }
    return lambda *args: [row]


class Answer:
    """An order API's response object: what the route reads is its .status."""

    def __init__(self, status: int):
        self.status = status
        self.status_code = status


@pytest.fixture
def client(monkeypatch):
    """The orders blueprint behind a logged-in session, in live mode."""
    from flask import Flask

    import database.settings_db as settings_db
    from database.latency_db import init_latency_db

    init_latency_db()  # the routes record their latency; a throwaway database (conftest)
    monkeypatch.setattr(session_utils, "is_session_valid", lambda: True)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: "token")
    monkeypatch.setattr(orders, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", lambda user: None)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(orders.orders_bp)
    test_client = app.test_client()
    with test_client.session_transaction() as sess:
        sess["user"] = "owner"
        sess["broker"] = "upstox"
    return test_client


@pytest.fixture
def exit_route(client, monkeypatch):
    """POST /close_position, the broker's smart order answering (or raising) `reply`."""

    def post(reply):
        def place_smartorder_api(order_data, auth_token):
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(
            orders,
            "dynamic_import",
            lambda broker, module, names: {
                "place_smartorder_api": place_smartorder_api,
                "_position_rows": _row_of(0),
            },
        )
        response = client.post("/close_position", json=EXIT)
        return response.status_code, response.get_json()

    return post


def _not_confirmed(code, body, message=orders.EXIT_NOT_CONFIRMED):
    assert code >= 500, code
    assert body == {"status": "error", "message": message, "not_confirmed": True}


@pytest.mark.parametrize(
    "reply",
    [
        # Upstox took it and named no order.
        (Answer(200), {"status": "success", "data": {"order_ids": []}}, None),
        # An error carried by a 2xx: nothing says it was not placed.
        (Answer(200), {"status": "error", "message": "?"}, None),
    ],
)
def test_an_answer_naming_no_order_is_not_confirmed(exit_route, reply):
    code, body = exit_route(reply)
    assert code == 502
    _not_confirmed(code, body)


def test_a_failure_after_the_send_is_not_confirmed_without_the_exception_s_words(exit_route):
    code, body = exit_route(
        (upstox._ErrorResponse(500), {"status": "error", "message": SECRET_DETAIL}, None)
    )
    assert code == 500
    _not_confirmed(code, body)


def test_an_upstox_5xx_is_not_confirmed(exit_route):
    code, body = exit_route((Answer(503), {"status": "error", "message": "Service down"}, None))
    assert code == 503
    _not_confirmed(code, body)


@pytest.mark.parametrize(
    ("reply", "code", "message"),
    [
        # Upstox refused it.
        (
            (Answer(400), {"status": "error", "message": "UDAPI1026: Insufficient funds"}, None),
            400,
            "UDAPI1026: Insufficient funds",
        ),
        # Nothing to exit: no order was sent.
        (
            (None, {"status": "success", "message": "No open position found."}, None),
            400,
            "No open position found.",
        ),
        # Refused by the order window before it was sent.
        ((BusyResponse(429), {"status": "error", "message": "Busy"}, None), 429, "Busy"),
    ],
)
def test_a_refusal_before_anything_was_sent_stays_a_refusal(exit_route, reply, code, message):
    got_code, body = exit_route(reply)
    assert got_code == code
    assert body == {"status": "error", "message": message}


def test_a_placed_exit_stays_placed_when_logging_it_fails(exit_route, monkeypatch):
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", lambda user: "key")

    def broken_publish(event):
        raise RuntimeError("event bus is down")

    monkeypatch.setattr(bus, "publish", broken_publish)
    code, body = exit_route((Answer(200), {"status": "success"}, "251021000000001"))
    assert code == 200
    assert body["status"] == "success"
    assert body["orderid"] == "251021000000001"


@pytest.mark.parametrize(
    ("named", "orderids"),
    [
        (["251021000000001", "251021000000002", "251021000000003"], None),
        (["251021000000001"], "absent"),
        (None, "absent"),
    ],
    ids=["sliced", "one order", "no list"],
)
def test_an_exit_names_every_order_it_placed(exit_route, named, orderids):
    """Upstox names one order per slice; the phone holds the exit until the last has ended."""
    data = {"order_ids": named} if named is not None else {}
    code, body = exit_route((Answer(200), {"status": "success", "data": data}, "251021000000001"))
    assert code == 200
    assert body["orderid"] == "251021000000001"
    if orderids == "absent":
        assert "orderids" not in body
    else:
        assert body["orderids"] == named


def test_the_route_breaking_is_not_confirmed_without_the_exception_s_words(exit_route):
    code, body = exit_route(RuntimeError(SECRET_DETAIL))
    assert code == 500
    _not_confirmed(code, body)


@pytest.mark.parametrize(
    ("route", "message"),
    [
        ("/close_all_positions", orders.EXIT_ALL_NOT_CONFIRMED),
        ("/cancel_all_orders", orders.CANCEL_ALL_NOT_CONFIRMED),
        ("/cancel_order", orders.CANCEL_NOT_CONFIRMED),
    ],
)
def test_the_other_routes_breaking_are_not_confirmed(client, monkeypatch, route, message):
    import services.cancel_all_order_service as cancel_all_service
    import services.cancel_order_service as cancel_service
    import services.close_position_service as close_service

    def broken(*args, **kwargs):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(close_service, "close_position", broken)
    monkeypatch.setattr(cancel_all_service, "cancel_all_orders", broken)
    monkeypatch.setattr(cancel_service, "cancel_order", broken)
    response = client.post(route, json={"orderid": "251021000000001"})
    _not_confirmed(response.status_code, response.get_json(), message)


# -- Upstox: what a send that broke says -------------------------------------------------------


class FakeClient:
    """Stands in for the shared httpx client: each verb answers `reply`, or raises it."""

    def __init__(self, reply):
        self.reply = reply

    def _answer(self, method, url, **kwargs):
        if isinstance(self.reply, Exception):
            raise self.reply
        status, body = self.reply
        return httpx.Response(status, json=body, request=httpx.Request(method, url))

    def delete(self, url, **kwargs):
        return self._answer("DELETE", url, **kwargs)

    def get(self, url, **kwargs):
        return self._answer("GET", url, **kwargs)

    def put(self, url, **kwargs):
        return self._answer("PUT", url, **kwargs)


@pytest.fixture
def upstox_answers(monkeypatch):
    monkeypatch.setenv("BROKER_API_KEY", "test-only")
    monkeypatch.setattr(upstox, "apply_rate_limit", lambda category="standard": None)

    def answer(reply):
        monkeypatch.setattr(upstox, "get_httpx_client", lambda: FakeClient(reply))

    return answer


def test_a_timeout_on_a_cancel_is_not_confirmed(upstox_answers):
    upstox_answers(httpx.ReadTimeout(SECRET_DETAIL))
    assert upstox.get_api_response("/x", "token", method="DELETE")["not_confirmed"] is True
    body, code = upstox.cancel_order("251021000000001", "token")
    assert code == 502
    assert body == {
        "status": "error",
        "message": upstox._CANCEL_NOT_CONFIRMED,
        "not_confirmed": True,
    }


def test_an_upstox_5xx_on_a_cancel_is_not_confirmed(upstox_answers):
    upstox_answers((503, {"status": "error", "errors": [{"message": "down"}]}))
    body, code = upstox.cancel_order("251021000000001", "token")
    assert code == 502
    assert body["not_confirmed"] is True


def test_an_upstox_refusal_of_a_cancel_stays_a_refusal(upstox_answers):
    upstox_answers((400, {"status": "error", "message": "Order already completed"}))
    assert "not_confirmed" not in upstox.get_api_response("/x", "token", method="DELETE")
    body, code = upstox.cancel_order("251021000000001", "token")
    assert code == 400
    assert body == {"status": "error", "message": "Order already completed"}


def test_the_cancel_route_says_a_timed_out_cancel_is_not_confirmed(
    client, monkeypatch, upstox_answers
):
    import services.cancel_order_service as cancel_service

    monkeypatch.setattr(cancel_service, "get_analyze_mode", lambda: False)
    upstox_answers(httpx.ReadTimeout(SECRET_DETAIL))
    response = client.post("/cancel_order", json={"orderid": "251021000000001"})
    assert response.status_code == 502
    assert SECRET_DETAIL not in response.get_json()["message"]


# -- A modify that may have reached Upstox (v0.22.0 verify) ---------------------------------------
# The phone reads the modify's answer as it reads a cancel's (`books/orderSends.ts`
# `modifyOrderSend`): a 5xx is "not confirmed", a 4xx is Upstox's refusal. Before this the
# server answered a timeout, a dropped connection or an Upstox 5xx on a modify as 400 with the
# failure's own words, so the phone called a change that may have gone a refusal.

MODIFY = {
    "orderid": "251021000000001",
    "symbol": "SBIN",
    "exchange": "NSE",
    "action": "BUY",
    "product": "MIS",
    "pricetype": "LIMIT",
    "quantity": 10,
    "price": 802.1,
    "trigger_price": 0,
    "disclosed_quantity": 0,
}


def test_a_timeout_on_a_modify_is_not_confirmed(upstox_answers):
    upstox_answers(httpx.ReadTimeout(SECRET_DETAIL))
    assert upstox.get_api_response("/x", "token", method="PUT")["not_confirmed"] is True
    body, code = upstox.modify_order(dict(MODIFY), "token")
    assert code == 502
    assert body == {
        "status": "error",
        "message": upstox._MODIFY_NOT_CONFIRMED,
        "not_confirmed": True,
    }
    assert SECRET_DETAIL not in body["message"]


def test_an_upstox_5xx_on_a_modify_is_not_confirmed(upstox_answers):
    upstox_answers((503, {"status": "error", "errors": [{"message": "down"}]}))
    body, code = upstox.modify_order(dict(MODIFY), "token")
    assert code == 502
    assert body["not_confirmed"] is True
    assert body["message"] == upstox._MODIFY_NOT_CONFIRMED


def test_an_upstox_refusal_of_a_modify_stays_a_refusal_in_its_words(upstox_answers):
    upstox_answers((400, {"status": "error", "message": "Price is out of the day range"}))
    body, code = upstox.modify_order(dict(MODIFY), "token")
    assert code == 400
    assert body == {"status": "error", "message": "Price is out of the day range"}


def test_an_accepted_modify_answers_as_before(upstox_answers):
    upstox_answers((200, {"status": "success", "data": {"order_id": "251021000000001"}}))
    body, code = upstox.modify_order(dict(MODIFY), "token")
    assert code == 200
    assert body["status"] == "success"


def test_the_modify_route_says_a_timed_out_modify_is_not_confirmed(
    client, monkeypatch, upstox_answers
):
    import services.modify_order_service as modify_service

    monkeypatch.setattr(modify_service, "get_analyze_mode", lambda: False)
    upstox_answers(httpx.ReadTimeout(SECRET_DETAIL))
    response = client.post("/modify_order", json=MODIFY)
    assert response.status_code == 502  # the phone reads the app's 5xx as "not confirmed"
    assert response.get_json()["status"] == "error"
    assert SECRET_DETAIL not in response.get_json()["message"]


def test_the_modify_route_keeps_an_upstox_refusal_a_refusal(client, monkeypatch, upstox_answers):
    import services.modify_order_service as modify_service

    monkeypatch.setattr(modify_service, "get_analyze_mode", lambda: False)
    upstox_answers((400, {"status": "error", "message": "Price is out of the day range"}))
    response = client.post("/modify_order", json=MODIFY)
    assert response.status_code == 400
    assert response.get_json() == {"status": "error", "message": "Price is out of the day range"}


def _smart_exit(monkeypatch, *, position="10", broken_after_send=False):
    monkeypatch.setattr(upstox, "_position_rows", _row_of(position))
    monkeypatch.setattr(
        upstox,
        "place_order_api",
        lambda data, auth: (Answer(200), {"status": "success"}, "251021000000001"),
    )
    if broken_after_send:

        def broken(auth):
            raise RuntimeError(SECRET_DETAIL)

        monkeypatch.setattr(upstox, "_invalidate_position_cache", broken)
    return upstox.place_smartorder_api(
        {**EXIT, "action": "BUY", "quantity": "0", "position_size": "0"}, "token"
    )


def test_a_smart_exit_that_breaks_after_the_send_is_not_confirmed(monkeypatch):
    res, body, orderid = _smart_exit(monkeypatch, broken_after_send=True)
    assert res.status == 500
    assert orderid is None
    assert body["not_confirmed"] is True
    assert SECRET_DETAIL not in body["message"]


def test_a_smart_exit_that_breaks_before_the_send_is_a_refusal_in_a_trader_s_words(monkeypatch):
    def broken(*args):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(upstox, "_position_rows", broken)
    res, body, orderid = upstox.place_smartorder_api(
        {**EXIT, "action": "BUY", "quantity": "0", "position_size": "0"}, "token"
    )
    assert (res, orderid) == (None, None)
    assert body == upstox._SMART_NOT_SENT
    assert "not_confirmed" not in body


def _close_all(monkeypatch, answers):
    import services.close_position_service as close_service

    positions = [
        {
            "quantity": 10,
            "instrument_token": f"NSE_EQ|{n}",
            "exchange": "NSE",
            "product": "I",
            "day_buy_quantity": 0,
            "day_sell_quantity": 0,
        }
        for n in range(len(answers))
    ]
    replies = iter(answers)
    monkeypatch.setattr(
        upstox, "get_positions", lambda auth: {"status": "success", "data": positions}
    )
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: next(replies))
    monkeypatch.setattr(close_service, "get_analyze_mode", lambda: False)
    return close_service.close_position(position_data={}, auth_token="token", broker="upstox")


def test_a_close_all_that_sent_some_exits_is_not_a_plain_refusal(monkeypatch):
    busy = (BusyResponse(429), {"status": "error", "message": "Busy"}, None)
    placed = (Answer(200), {"status": "success"}, "251021000000001")
    success, body, code = _close_all(monkeypatch, [busy, placed])
    assert (success, code) == (False, 429)
    assert body["not_confirmed"] is True
    refused, sent = body["positions"]
    assert (refused["outcome"], sent["outcome"]) == ("not_sent", "sent")
    assert refused["reason"] == (
        "Upstox allows only a limited number of orders per minute and its turn was too far away, "
        "so its exit was not sent. Exit it again."
    )


def test_the_app_s_exit_all_passes_on_what_became_of_each_position(client, monkeypatch):
    """The phone settles each row by it (frontend/src/sudarshan/books/sent.ts)."""
    import services.close_position_service as close_service

    monkeypatch.setattr(close_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I")))
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)
    response = client.post("/close_all_positions", json={})
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "success",
        "message": "All Open Positions Squared Off",
        "positions": [
            {
                "exchange": "NSE",
                "symbol": "SBIN",
                "product": "MIS",
                "outcome": "sent",
                "orderids": [PLACED[2]],
            }
        ],
    }


def test_a_close_all_that_sent_nothing_stays_a_refusal(monkeypatch):
    busy = (BusyResponse(429), {"status": "error", "message": "Busy"}, None)
    success, body, code = _close_all(monkeypatch, [busy, busy])
    assert (success, code) == (False, 429)
    assert "not_confirmed" not in body


# -- Exit all says what happened, never "squared off" when it did not -------------------------

PLACED = (Answer(200), {"status": "success"}, "251021000000001")
REFUSED = (Answer(400), {"status": "error", "message": "Quantity exceeds freeze limit"}, None)
TIMED_OUT = (upstox._ErrorResponse(500), {"status": "error", "message": SECRET_DETAIL}, None)
NO_ID = (Answer(200), {"status": "success", "data": {"order_ids": []}}, None)


@pytest.fixture
def published(monkeypatch):
    import services.close_position_service as close_service

    seen = []
    monkeypatch.setattr(close_service.bus, "publish", lambda event: seen.append(event))
    return seen


@pytest.mark.parametrize(
    "read",
    [
        {"status": "error", "message": SECRET_DETAIL, "not_confirmed": True},  # timed out
        {"status": "error", "errors": [{"errorCode": "UDAPI100050", "message": "Invalid token"}]},
    ],
)
def test_exit_all_whose_positions_read_failed_says_nothing_was_sent(
    client, published, monkeypatch, read
):
    import services.close_position_service as close_service

    placed = []
    monkeypatch.setattr(upstox, "get_positions", lambda auth: read)
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: placed.append(data))
    monkeypatch.setattr(close_service, "get_analyze_mode", lambda: False)
    response = client.post("/close_all_positions", json={})
    assert response.status_code == 424
    assert response.get_json() == {"status": "error", "message": upstox._CLOSE_ALL_NOT_READ}
    assert placed == []
    assert [event.response_data["status"] for event in published] == ["error"]


def test_exit_all_with_no_open_positions_is_still_a_success(monkeypatch):
    monkeypatch.setattr(upstox, "get_positions", lambda auth: {"status": "success", "data": []})
    assert upstox.close_all_positions("key", "token") == (
        {"message": "No Open Positions Found"},
        200,
    )


@pytest.mark.parametrize("rows", [(), (("NSE_EQ|1", 0, "I"),)], ids=["no rows", "all flat"])
def test_exit_all_with_nothing_open_says_so(published, monkeypatch, rows):
    """E61: it answered "All Open Positions Squared Off", and the phone said "Exit all sent"."""
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(*rows))
    success, body, code = _close_all(monkeypatch, [])
    assert (success, code) == (True, 200)
    assert body == {"status": "success", "message": "No open positions to close"}
    assert [event.message for event in published] == ["No open positions to close"]


def test_a_row_that_shows_nothing_and_could_not_be_sized_is_not_nothing_open(monkeypatch):
    """E61: 65 bought, sold and bought again a moment ago: the row still shows 0, and the last
    order is complete with no filled quantity yet. Nothing says how much is held, so Exit all
    names it, and never answers that nothing is open."""
    token = "NSE_FO|1001"

    def order(number, side, filled):
        return {
            "order_id": number, "instrument_token": token, "exchange": "NFO", "product": "I",
            "tradingsymbol": "CE", "transaction_type": side, "status": "complete",
            "order_type": "MARKET", "quantity": 65, "filled_quantity": filled,
            "pending_quantity": 0, "price": 0, "trigger_price": 0,
            "order_timestamp": "2026-10-27 10:00:00", "exchange_timestamp": "2026-10-27 10:00:00",
        }  # fmt: skip

    row = {
        "instrument_token": token, "exchange": "NFO", "product": "I", "tradingsymbol": "CE",
        "quantity": 0, "day_buy_quantity": 65, "day_sell_quantity": 65, "average_price": 100.0,
    }  # fmt: skip
    book = [order("1", "BUY", 65), order("2", "SELL", 65), order("3", "BUY", None)]
    monkeypatch.setattr(upstox, "get_positions", lambda auth: {"status": "success", "data": [row]})
    monkeypatch.setattr(upstox, "get_order_book", lambda auth: {"status": "success", "data": book})
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "NIFTY27OCT2625900CE")
    monkeypatch.setattr(upstox, "place_order_api", lambda *a: pytest.fail("no size, no order"))
    body, code = upstox.close_all_positions("key", "token")
    assert code != 200 and body["status"] == "error"
    assert "NIFTY" in body["message"] and "No Open" not in body["message"]


def test_exit_all_that_closed_everything_answers_as_before(published, monkeypatch):
    """With each position's orders added, for the phone's hold."""
    success, body, code = _close_all(monkeypatch, [PLACED, PLACED])
    assert (success, code) == (True, 200)
    sent = {
        "exchange": "NSE",
        "symbol": "SBIN",
        "product": "MIS",
        "outcome": "sent",
        "orderids": [PLACED[2]],
    }
    assert body.pop("positions") == [sent, sent]
    assert body == {"status": "success", "message": "All Open Positions Squared Off"}
    assert published[0].response_data["status"] == "success"


@pytest.mark.parametrize(
    ("answers", "code", "flagged", "words"),
    [
        (
            [REFUSED, TIMED_OUT],
            502,
            True,
            "Of 2 exits, 1 was refused (Quantity exceeds freeze limit) and 1 is not confirmed "
            "and may have gone through.",
        ),
        ([PLACED, NO_ID], 502, True, "Of 2 exits, 1 was sent and 1 is not confirmed"),
        ([PLACED, REFUSED], 400, True, "Of 2 exits, 1 was sent and 1 was refused"),
        ([REFUSED, REFUSED], 400, False, "Of 2 exits, 2 were refused"),
    ],
)
def test_exit_all_that_did_not_close_everything_says_how_many_went(
    published, monkeypatch, answers, code, flagged, words
):
    success, body, got = _close_all(monkeypatch, answers)
    assert (success, got) == (False, code)
    assert body["message"].startswith("Exit all did not close every position.")
    assert words in body["message"]
    assert SECRET_DETAIL not in body["message"]
    assert body.get("not_confirmed", False) is flagged
    [event] = published
    assert event.response_data["status"] == "error"


def test_exit_all_counts_a_position_it_could_not_match_as_not_sent(monkeypatch):
    import services.close_position_service as close_service

    monkeypatch.setattr(
        upstox,
        "get_positions",
        lambda auth: {
            "status": "success",
            "data": [
                {
                    "quantity": 10,
                    "instrument_token": "NSE_EQ|1",
                    "exchange": "NSE",
                    "product": "I",
                    "day_buy_quantity": 0,
                    "day_sell_quantity": 0,
                },
                {
                    "quantity": 10,
                    "instrument_token": "NSE_EQ|2",
                    "exchange": "NSE",
                    "product": "I",
                    "day_buy_quantity": 0,
                    "day_sell_quantity": 0,
                },
            ],
        },
    )
    monkeypatch.setattr(
        upstox, "get_symbol", lambda token, exchange: "SBIN" if token.endswith("1") else None
    )
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)
    monkeypatch.setattr(close_service, "get_analyze_mode", lambda: False)
    success, body, code = close_service.close_position(
        position_data={}, auth_token="token", broker="upstox"
    )
    assert (success, code) == (False, 400)
    assert "1 was sent and 1 could not be sent, its contract not found" in body["message"]
    assert body["not_confirmed"] is True


def test_exit_all_that_breaks_after_an_exit_went_is_not_confirmed(monkeypatch):
    calls = []

    def symbol(token, exchange):
        calls.append(token)
        if len(calls) > 1:
            raise RuntimeError(SECRET_DETAIL)
        return "SBIN"

    monkeypatch.setattr(
        upstox,
        "get_positions",
        lambda auth: {
            "status": "success",
            "data": [
                {
                    "quantity": 10,
                    "instrument_token": f"NSE_EQ|{n}",
                    "exchange": "NSE",
                    "product": "I",
                    "day_buy_quantity": 0,
                    "day_sell_quantity": 0,
                }
                for n in range(2)
            ],
        },
    )
    monkeypatch.setattr(upstox, "get_symbol", symbol)
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)
    body, code = upstox.close_all_positions("key", "token")
    assert code == 500
    assert body["not_confirmed"] is True
    assert SECRET_DETAIL not in body["message"]


def _book_of(*rows):
    """Upstox's position book, one row per (token, quantity, product)."""
    return {
        "status": "success",
        "data": [
            {
                "quantity": quantity,
                "instrument_token": token,
                "exchange": "NSE",
                "product": product,
                "day_buy_quantity": 0,
                "day_sell_quantity": 0,
            }
            for token, quantity, product in rows
        ],
    }


def test_exit_all_notes_each_position_whose_exit_went_or_may_have_gone(monkeypatch):
    """The next exit sends nothing for these for a while (sudarshan/books/exit_guard.py)."""
    from sudarshan.books import exit_guard

    names = {"NSE_EQ|1": "SBIN", "NSE_EQ|2": "INFY", "NSE_EQ|3": "TCS", "NSE_EQ|5": None}
    book = _book_of(
        ("NSE_EQ|1", 10, "I"),  # sent
        ("NSE_EQ|2", -5, "I"),  # refused: nothing went (a CNC short would be a holdings sale, L1)
        ("NSE_EQ|3", 3, "I"),  # not confirmed: it may have gone
        ("NSE_EQ|4", 0, "I"),  # flat: no exit
        ("NSE_EQ|5", 7, "I"),  # no contract: not sent
    )
    replies = iter([REFUSED, PLACED, TIMED_OUT])  # E44: the short first, then the longs as listed
    monkeypatch.setattr(upstox, "get_positions", lambda auth: book)
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: names.get(token))
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: next(replies))
    body, code = upstox.close_all_positions("key", "token")
    assert code == 502 and body["not_confirmed"] is True
    assert exit_guard.EXITS.placed_lately("live") == {("NSE", "SBIN", "MIS"), ("NSE", "TCS", "MIS")}
    # Each position's own outcome: the flat one had none, and one with no contract cannot be named.
    assert [(each["symbol"], each["outcome"]) for each in body["positions"]] == [
        ("INFY", "not_sent"),
        ("SBIN", "sent"),
        ("TCS", "not_confirmed"),
    ]
    assert (
        body["positions"][0]["reason"] == "Upstox refused its exit: Quantity exceeds freeze limit"
    )
    assert body["positions"][2]["reason"] == EXIT_NOT_CONFIRMED
    # Every exit sent: noted too, and the answer is the one it always was, with its orders.
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|2", -5, "I")))
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)
    body, code = upstox.close_all_positions("key", "token")
    assert [each["outcome"] for each in body.pop("positions")] == ["sent"]
    assert (body, code) == ({"status": "success", "message": "All Open Positions SquaredOff"}, 200)
    assert ("NSE", "INFY", "MIS") in exit_guard.EXITS.placed_lately("live")


@pytest.mark.parametrize(
    "shown, held, sent",
    [
        # A spread: the sold leg is bought back before the bought one that covers it is sold.
        ([65, -65], [65, -65], ["BUY B", "SELL A"]),
        # Within each side Upstox's own order stands.
        ([65, -65, 30, -30], [65, -65, 30, -30], ["BUY B", "BUY D", "SELL A", "SELL C"]),
        # What is held is what the order book says, not the row that lags behind it.
        ([65, 65], [65, -65], ["BUY B", "SELL A"]),
        ([65, 30], [65, 30], ["SELL A", "SELL B"]),
    ],
)
def test_exit_all_buys_back_what_was_sold_before_it_sells(monkeypatch, shown, held, sent):
    """E44: the other way round a spread's sold leg stands uncovered for a moment, and Upstox may
    refuse to let its cover be sold, for the margin it then asks."""
    names = "ABCD"
    book = _book_of(*[(f"NSE_EQ|{n}", quantity, "I") for n, quantity in enumerate(shown)])
    orders = []
    monkeypatch.setattr(upstox, "get_positions", lambda auth: book)
    monkeypatch.setattr(upstox.fills, "held_each", lambda rows, orders: held)
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: names[int(token[-1])])
    monkeypatch.setattr(
        upstox,
        "place_order_api",
        lambda data, auth: orders.append(f"{data['action']} {data['symbol']}") or PLACED,
    )
    body, code = upstox.close_all_positions("key", "token")
    assert (body["status"], code) == ("success", 200)
    assert orders == sent


def test_a_row_exit_all_cannot_read_stops_none_of_the_others(monkeypatch):
    """The review of E44, L3: one row that was no object broke the sort, before any exit went."""
    book = _book_of(("NSE_EQ|0", 65, "I"), ("NSE_EQ|1", -30, "I"))
    book["data"].insert(0, None)
    orders = []
    monkeypatch.setattr(upstox, "get_positions", lambda auth: book)
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "AB"[int(token[-1])])
    monkeypatch.setattr(
        upstox,
        "place_order_api",
        lambda data, auth: orders.append(f"{data['action']} {data['symbol']}") or PLACED,
    )
    body, code = upstox.close_all_positions("key", "token")
    assert orders == ["BUY B", "SELL A"]
    assert code != 200 and body["status"] == "error"


def test_exit_all_that_breaks_while_sending_an_exit_notes_that_one_too(monkeypatch):
    from sudarshan.books import exit_guard

    sent = []

    def place(data, auth):
        sent.append(data["symbol"])
        if len(sent) == 2:
            raise RuntimeError(SECRET_DETAIL)  # after the order may have gone
        return PLACED

    names = {"NSE_EQ|1": "SBIN", "NSE_EQ|2": "INFY"}
    monkeypatch.setattr(
        upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I"), ("NSE_EQ|2", 4, "I"))
    )
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: names[token])
    monkeypatch.setattr(upstox, "place_order_api", place)
    body, code = upstox.close_all_positions("key", "token")
    assert code == 500 and body["not_confirmed"] is True
    assert exit_guard.EXITS.placed_lately("live") == {
        ("NSE", "SBIN", "MIS"),
        ("NSE", "INFY", "MIS"),
    }


def test_exit_all_whose_exits_were_all_refused_notes_nothing(monkeypatch):
    from sudarshan.books import exit_guard

    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I")))
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: REFUSED)
    body, code = upstox.close_all_positions("key", "token")
    assert code == 400
    assert exit_guard.EXITS.placed_lately("live") == set()


def test_a_tradingview_exit_all_sent_twice_through_upstox_sells_once(monkeypatch):
    """Upstox's own close-all, twice a second apart, its book still showing the first one's exit
    as open: the second sends nothing for that position, and says why, instead of selling again."""
    import time

    import services.close_position_service as close_service

    monkeypatch.setattr(
        upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I"))
    )  # SBIN long 10: the book does not show the exit yet
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    sold = []
    monkeypatch.setattr(
        upstox, "place_order_api", lambda data, auth: sold.append(data["quantity"]) or PLACED
    )
    # Upstox's order book lists the first exit as working once it was sent (M6.9: the hold ends
    # by the order book, not by a clock).
    working_exit = {
        "order_id": "251021000000001",
        "status": "open",
        "transaction_type": "SELL",
        "filled_quantity": 0,
        "instrument_token": "NSE_EQ|1",
        "product": "I",
    }
    monkeypatch.setattr(
        upstox,
        "get_order_book",
        lambda auth: {"status": "success", "data": [working_exit] if sold else []},
    )
    monkeypatch.setattr(close_service, "get_analyze_mode", lambda: False)
    first = close_service.close_position(position_data={}, auth_token="token", broker="upstox")
    time.sleep(1.0)
    started = time.monotonic()
    second = close_service.close_position(position_data={}, auth_token="token", broker="upstox")
    assert time.monotonic() - started < 1.0  # at once: nothing is waited for
    assert (first[2], second[2]) == (200, 409)
    assert sold == ["10"]  # one exit, not a second that would turn the position short
    assert "not_confirmed" not in second[1]  # nothing went
    assert (
        "Of 1 exit, 1 was not sent. The earlier exit for SBIN (order ending "
        in (second[1]["message"])
    )


def test_exit_all_reads_every_order_still_working_by_what_it_would_close(monkeypatch):
    from sudarshan.books.exit_guard import WorkingOrder
    from utils.broker_backpressure import BrokerBusyError

    rows = [  # token, product, side, status, placed, then the order's own details
        ("NSE_EQ|1", "I", "SELL", "trigger pending", "2026-10-27 10:51:02", "SL-M", 0, 98.5, 65),
        ("NSE_EQ|2", "I", "SELL", "complete", "2026-10-27 10:51:03", "MARKET", 0, 0, 0),
        ("NSE_EQ|3", "D", "BUY", "after market order req received", "?", "LIMIT", 180, 0, 30),
        ("NSE_EQ|4", "I", "SELL", "rejected", "2026-10-27 10:51:05", "MARKET", 0, 0, 0),
        ("NSE_EQ|5", "I", "SELL", "cancelled", "2026-10-27 10:51:06", "MARKET", 0, 0, 0),
        ("NSE_EQ|6", "i", "sell", "OPEN", "2026-10-27 10:51:07", "sl", 101, 100.5, "x"),
        ("NSE_EQ|6", "I", "SELL", "open", "2026-10-27 10:51:08", "LIMIT", 120, None, 10),
    ]
    book = {
        "status": "success",
        "data": [
            {
                "order_id": f"25102700000{n:04d}",
                "instrument_token": token,
                "product": product,
                "transaction_type": side,
                "status": status,
                "order_timestamp": at,
                "order_type": kind,
                "price": price,
                "trigger_price": trigger,
                "pending_quantity": pending,
                "quantity": 70,
            }
            for n, (token, product, side, status, at, kind, price, trigger, pending) in enumerate(
                rows
            )
        ],
    }
    reads = []
    monkeypatch.setattr(upstox, "get_order_book", lambda auth: reads.append(auth) or book)
    assert upstox._working_exits(upstox._read_order_rows("token", 4.0)) == (
        {
            ("NSE_EQ|1", "I", "SELL"): [
                WorkingOrder("SELL", 65, "SL-M", 0.0, 98.5, "251027000000000", "10:51:02")
            ],
            ("NSE_EQ|3", "D", "BUY"): [
                WorkingOrder("BUY", 30, "LIMIT", 180.0, 0.0, "251027000000002", "")
            ],
            ("NSE_EQ|6", "I", "SELL"): [
                # No pending quantity said: the order's own quantity.
                WorkingOrder("SELL", 70, "SL", 101.0, 100.5, "251027000000005", "10:51:07"),
                WorkingOrder("SELL", 10, "LIMIT", 120.0, 0.0, "251027000000006", "10:51:08"),
            ],
        },
        True,
    )
    assert reads == ["token"]
    for unread in ({"status": "error", "message": "?"}, None, ["not", "a", "book"]):
        monkeypatch.setattr(upstox, "get_order_book", lambda auth, unread=unread: unread)
        assert upstox._working_exits(upstox._read_order_rows("token", 4.0)) == ({}, False)

    def refused(auth):
        raise BrokerBusyError()

    monkeypatch.setattr(upstox, "get_order_book", refused)
    assert upstox._working_exits(upstox._read_order_rows("token", 4.0)) == ({}, False)


def test_exit_all_reads_the_order_book_with_a_limit_of_its_own_and_no_retry(monkeypatch):
    """Cut off at EXIT_ALL_ORDERS_READ_S and never retried, so a slow or throttled order book
    costs Exit all a few seconds; every other read keeps the client's own timeout and retries."""
    import broker.upstox.api.rate_limiter as pacing
    from sudarshan.books import exit_guard

    gets = []

    class Client:
        def get(self, url, headers=None, **kwargs):
            gets.append((url.rsplit("/", 1)[-1], kwargs.get("timeout")))
            return httpx.Response(429, json={"status": "error"}, request=httpx.Request("GET", url))

    slept = []
    monkeypatch.setenv("BROKER_API_KEY", "fake")
    monkeypatch.setattr(upstox, "get_httpx_client", lambda: Client())
    monkeypatch.setattr(upstox, "apply_rate_limit", lambda category="standard": None)
    clock = SimpleNamespace(sleep=slept.append, monotonic=upstox.time.monotonic)
    monkeypatch.setattr(upstox, "time", clock)  # this module's back-off waits, recorded
    monkeypatch.setattr(upstox, "get_order_book", GET_ORDER_BOOK)
    assert upstox._working_exits(
        upstox._read_order_rows("token", exit_guard.EXIT_ALL_ORDERS_READ_S)
    ) == ({}, False)
    assert gets == [("retrieve-all", exit_guard.EXIT_ALL_ORDERS_READ_S)] and slept == []
    gets.clear()
    upstox.get_positions("token")  # the limit was the order book's only
    assert gets == [("short-term-positions", None)] * (1 + pacing.MAX_RETRIES)
    assert len(slept) == pacing.MAX_RETRIES


def test_exit_all_s_answer_counts_each_kind_and_says_why_each_busy_one_was_not_sent():
    body, code = upstox._close_all_summary(
        {"sent": 1, "refused": 1, "unknown": 0},
        1,
        0,
        "margin",
        ["An exit for A is already on its way.", "B already has an order working to close it."],
        [("NSE", "SBIN", "MIS"), ("NFO", "NIFTY27OCT2625900CE", "MIS")],
    )
    assert code == 400 and body["not_confirmed"] is True
    assert body["message"] == (
        "Exit all did not close every position. Of 7 exits, 1 was sent, 1 was refused (margin), "
        "1 could not be sent, its contract not found, 2 were not sent and 2 were not sent in "
        "time. An exit for A is already on its way. B already has an order working to close it. "
        "Exit all ran out of its 15 seconds before it could send an exit for SBIN and "
        "NIFTY 25900 CE, so nothing was sent for them. Check Positions, then send Exit all again. "
        "Check Positions and Orders before sending again."
    )


def test_exit_all_says_why_once_of_a_contract_held_in_two_products():
    said = "SUDARSHAN could not work out how much you hold in NIFTY 25900 CE, and sent no exit."
    body, code = upstox._close_all_summary(
        {"sent": 0, "refused": 0, "unknown": 0}, 0, 0, "", [said, said]
    )
    assert code == 409 and body["message"] == (
        f"Exit all did not close every position. Of 2 exits, 2 were not sent. {said}"
    )


def test_exit_all_names_ten_positions_a_kind_and_counts_the_rest():
    """The second review's LOW-4: a Telegram message holds 4096 characters. The message names the
    first ten of each kind, and the answer's "positions" carries every one."""
    skipped = [f"Position {n} was busy." for n in range(12)]
    late = [("NSE", f"STOCK{n}", "MIS") for n in range(12)]
    positions = [{"symbol": f"STOCK{n}", "outcome": "not_sent"} for n in range(24)]
    body, code = upstox._close_all_summary(
        {"sent": 0, "refused": 0, "unknown": 0}, 0, 0, "", skipped, late, positions
    )
    assert code == 409 and body["positions"] == positions
    message = body["message"]
    assert "Position 9 was busy. 2 more positions were not sent either. Check Positions." in message
    assert "Position 10 was busy" not in message
    assert "send an exit for STOCK0, STOCK1" in message
    assert (
        "STOCK8, STOCK9 and 2 more, so nothing was sent for them. Check Positions, then send "
        "Exit all again." in message
    )
    assert "STOCK10" not in message
    body, _ = upstox._close_all_summary(
        {"sent": 0, "refused": 0, "unknown": 0}, 0, 0, "", skipped[:11], [], []
    )
    assert "1 more position was not sent either. Check Positions." in body["message"]
    assert "positions" not in body


@pytest.mark.parametrize(
    ("counts", "skipped", "late", "code", "flagged"),
    [
        ({"sent": 0, "refused": 0, "unknown": 0}, ["Busy."], [], 409, False),
        ({"sent": 2, "refused": 0, "unknown": 0}, ["Busy."], [], 409, True),
        ({"sent": 1, "refused": 0, "unknown": 0}, [], [("NSE", "SBIN", "MIS")], 409, True),
        ({"sent": 0, "refused": 0, "unknown": 1}, ["Busy."], [], 502, True),
        ({"sent": 1, "refused": 1, "unknown": 0}, ["Busy."], [], 400, True),
    ],
    ids=["all busy", "some sent, one busy", "some sent, one late", "one unknown", "one refused"],
)
def test_exit_all_that_only_skipped_or_ran_late_is_a_conflict(counts, skipped, late, code, flagged):
    body, got = upstox._close_all_summary(counts, 0, 0, "", skipped, late)
    assert got == code
    assert body.get("not_confirmed", False) is flagged
    assert "Check Positions and Orders before sending again." in body["message"] or code == 409
    assert "could not be read" not in body["message"]


def test_exit_all_whose_order_book_was_not_read_sends_nothing_and_says_so(monkeypatch):
    """M6.9 (N2): what a position holds is worked out from the positions row and the order book's
    fills, so with the order book unread Exit all cannot size an exit and sends none."""
    from sudarshan.books import exit_guard

    sent = []
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I")))
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: sent.append(data) or PLACED)
    monkeypatch.setattr(upstox, "get_order_book", lambda auth: {"status": "error"})
    body, code = upstox.close_all_positions("key", "token")
    assert sent == []
    assert code == 409
    assert (
        exit_guard.exit_not_sized(exit_guard.position_of("NSE", "SBIN", "MIS"), orders_read=False)
        in body["message"]
    )
    assert "Upstox did not send your orders in time" in body["message"]
    assert "Close it from the Upstox app" in body["message"]
    assert "was not looked for" not in body["message"]
    assert [each["outcome"] for each in body["positions"]] == ["not_sent"]


def test_exit_all_with_nothing_shown_open_still_reads_the_order_book_once(monkeypatch):
    """A row showing 0 may be a fill the positions book has not caught up with (M6.9, N2), so the
    order book is read; with nothing filled, there is nothing to close, and it says so (E61)."""
    reads = []
    monkeypatch.setattr(
        upstox,
        "get_order_book",
        lambda auth: reads.append(auth) or {"status": "success", "data": []},
    )
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 0, "I")))
    assert upstox.close_all_positions("key", "token") == (
        {"message": "No Open Positions Found"},
        200,
    )
    assert reads == ["token"]


def test_exit_all_reads_and_then_sends_no_exit_once_its_time_for_sending_is_up(monkeypatch):
    """The time for sending starts once the reads are done (a slow read never uses it up)."""
    from sudarshan.books import exit_guard

    monkeypatch.setattr(exit_guard, "EXIT_ALL_SENDS_FOR_S", 0.0)  # no time at all for sending
    reads, sent = [], []
    nothing_working = {"status": "success", "data": []}
    monkeypatch.setattr(
        upstox, "get_order_book", lambda auth: reads.append(auth) or nothing_working
    )
    monkeypatch.setattr(upstox, "get_positions", lambda auth: _book_of(("NSE_EQ|1", 10, "I")))
    monkeypatch.setattr(upstox, "get_symbol", lambda token, exchange: "SBIN")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: sent.append(data) or PLACED)
    body, code = upstox.close_all_positions("key", "token")
    assert (reads, sent, code) == (["token"], [], 409)
    assert "not_confirmed" not in body
    assert "ran out of its 0 seconds before it could send an exit for SBIN" in body["message"]
    assert "could not be read" not in body["message"]


def test_exit_all_that_breaks_before_its_first_exit_is_not_flagged(monkeypatch):
    def broken(token, exchange):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(
        upstox,
        "get_positions",
        lambda auth: {
            "status": "success",
            "data": [
                {
                    "quantity": 10,
                    "instrument_token": "NSE_EQ|1",
                    "exchange": "NSE",
                    "product": "I",
                    "day_buy_quantity": 0,
                    "day_sell_quantity": 0,
                }
            ],
        },
    )
    monkeypatch.setattr(upstox, "get_symbol", broken)
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)
    assert upstox.close_all_positions("key", "token") == (
        {"status": "error", "message": "Failed to close all positions"},
        500,
    )


@pytest.mark.parametrize(
    ("answered", "status", "flagged"),
    [
        ({"status": "success", "message": "All Open Positions Squared Off"}, "success", False),
        ({"status": "error", "message": "Exit all did not close every position."}, "error", False),
        (
            {"status": "error", "message": "Exit all did not ...", "not_confirmed": True},
            "error",
            True,
        ),
    ],
)
def test_the_close_event_carries_its_real_status(monkeypatch, answered, status, flagged):
    import subscribers.socketio_subscriber as subscriber
    from events import PositionClosedEvent

    emitted = []
    monkeypatch.setattr(
        subscriber.socketio, "emit", lambda name, data: emitted.append((name, data))
    )
    subscriber.on_position_closed(
        PositionClosedEvent(mode="live", message=answered["message"], response_data=answered)
    )
    [(name, data)] = emitted
    assert name == "close_position_event"
    assert data["status"] == status
    assert data.get("not_confirmed", False) is flagged


def _pushed(monkeypatch, handler, event):
    import subscribers.socketio_subscriber as subscriber

    emitted = []
    monkeypatch.setattr(
        subscriber.socketio, "emit", lambda name, data: emitted.append((name, data))
    )
    getattr(subscriber, handler)(event)
    [pushed] = emitted
    return pushed


def test_one_position_s_close_event_names_it_and_what_was_sent(monkeypatch):
    """v0.26.0: the app showed two toasts for one Live Exit, the event's ("Position close order
    placed successfully.") naming nothing. It now names the position, its order and what went, so
    the page's answer and the event are one toast; Exit all's still names none."""
    from events import PositionClosedEvent

    answered = {
        "status": "success",
        "message": "Position close order placed successfully.",
        "orderid": "251021000000009",
    }
    event = PositionClosedEvent(
        mode="live",
        symbol="NIFTY17NOV2625900CE",
        exchange="NFO",
        product="NRML",
        orderid="251021000000009",
        message=answered["message"],
        response_data={**answered, "sent": {"action": "SELL", "quantity": 65, "closes": True}},
    )
    assert _pushed(monkeypatch, "on_position_closed", event) == (
        "close_position_event",
        {
            "status": "success",
            "message": "Position close order placed successfully.",
            "mode": "live",
            "symbol": "NIFTY17NOV2625900CE",
            "exchange": "NFO",
            "product": "NRML",
            "orderid": "251021000000009",
            "sent": {"action": "SELL", "quantity": 65},
        },
    )
    event.response_data = answered  # what it sent is not known: not said
    assert "sent" not in _pushed(monkeypatch, "on_position_closed", event)[1]
    everything = PositionClosedEvent(mode="live", message="All Open Positions Squared Off")
    assert _pushed(monkeypatch, "on_position_closed", everything)[1] == {
        "status": "success",
        "message": "All Open Positions Squared Off",
        "mode": "live",
    }


def test_a_placed_order_s_event_carries_what_a_trader_is_told_of_it(monkeypatch):
    """v0.26.0: the app read "SELL Order Placed for Symbol: SBIN, Order ID: ...": the event had
    no quantity and no price. A smart order's request carries the alert's quantity, so it says
    what was sent, or that it is a smart order and nothing of the size."""
    from events import OrderPlacedEvent

    plain = {
        "symbol": "SBIN",
        "action": "SELL",
        "orderid": "42",
        "exchange": "NSE",
        "price_type": "SL",
        "product_type": "CNC",
        "mode": "live",
    }
    order = {
        "mode": "live",
        "symbol": "SBIN",
        "exchange": "NSE",
        "action": "SELL",
        "quantity": 10,
        "pricetype": "SL",
        "product": "CNC",
        "orderid": "42",
        "request_data": {"price": 99.5, "trigger_price": 100, "quantity": 10, "strategy": "x"},
    }
    placed = OrderPlacedEvent(api_type="placeorder", **order)
    assert _pushed(monkeypatch, "on_order_placed", placed) == (
        "order_event",
        {**plain, "quantity": 10, "price": 99.5, "trigger_price": 100},
    )
    smart = OrderPlacedEvent(api_type="placesmartorder", **order)
    smart.request_data = {}
    assert _pushed(monkeypatch, "on_order_placed", smart)[1] == {**plain, "smart": True}
    smart.response_data = {"sent": {"action": "BUY", "quantity": 25, "closes": True}}
    assert _pushed(monkeypatch, "on_order_placed", smart)[1] == {
        **plain,
        "smart": True,
        "sent": {"action": "BUY", "quantity": 25, "closes": True},
    }


# -- Cancel all says what happened to each cancel ----------------------------------------------


def _cancel_all(client, monkeypatch, replies, book_status="success"):
    import services.cancel_all_order_service as cancel_all_service

    monkeypatch.setattr(cancel_all_service, "get_analyze_mode", lambda: False, raising=False)
    orders_ = [{"order_id": f"A{n}", "status": "open"} for n in range(len(replies))]
    monkeypatch.setattr(
        upstox, "get_order_book", lambda auth: {"status": book_status, "data": orders_}
    )
    answers = iter(replies)
    monkeypatch.setattr(upstox, "cancel_order", lambda orderid, auth: next(answers))
    response = client.post("/cancel_all_orders", json={})
    return response.status_code, response.get_json()


CANCELLED = ({"status": "success", "orderid": "A"}, 200)
CANCEL_REFUSED = ({"status": "error", "message": "Order already completed"}, 400)
CANCEL_UNSURE = ({"status": "error", "message": "x", "not_confirmed": True}, 502)


def test_cancel_all_whose_every_cancel_timed_out_is_not_confirmed(client, monkeypatch):
    code, body = _cancel_all(client, monkeypatch, [CANCEL_UNSURE, CANCEL_UNSURE])
    assert code == 502
    assert body["not_confirmed"] is True
    assert "Of 2 open orders, 2 are not confirmed and may have gone through." in body["message"]


def test_cancel_all_that_was_refused_says_so(client, monkeypatch):
    code, body = _cancel_all(client, monkeypatch, [CANCELLED, CANCEL_REFUSED])
    assert code == 400
    assert "not_confirmed" not in body
    assert "Of 2 open orders, 1 was cancelled and 1 was refused." in body["message"]


def test_cancel_all_with_none_open_says_there_were_none(client, monkeypatch):
    # 58422ca answered this "Successfully canceled 0 orders", and gave "No open orders to
    # cancel" to a Cancel all whose every cancel had failed. v0.25.0 review 2, L5: in the
    # sandbox's and the toast's words.
    assert _cancel_all(client, monkeypatch, []) == (
        200,
        {"status": "info", "message": "No working orders to cancel."},
    )


def test_cancel_all_that_cancelled_every_order_answers_as_before(client, monkeypatch):
    code, body = _cancel_all(client, monkeypatch, [CANCELLED, CANCELLED])
    assert code == 200
    assert body["status"] == "success"
    assert body["message"] == "Successfully canceled 2 orders"


def test_cancel_all_whose_order_book_could_not_be_read_says_nothing_was_cancelled(
    client, monkeypatch
):
    """And it is told on Telegram (the second review's LOW-1), which hears no other failure: an
    alert of its own through upstream's alert router (M6.8, services.alerts.router.NOTHING_SENT)."""
    import services.cancel_all_order_service as cancel_all_service
    import services.telegram_alert_service as alert_module
    from services.alerts import router, settings
    from subscribers import alert_subscriber

    seen, told = [], []
    monkeypatch.setattr(cancel_all_service.bus, "publish", seen.append)
    monkeypatch.setattr(
        router,
        "settings_for",
        lambda channel: settings.ChannelSettings(enabled=True, categories=frozenset()),
    )
    monkeypatch.setattr(
        alert_module.telegram_alert_service,
        "send_order_alert",
        lambda *args, username=None: told.append(args),
    )
    code, body = _cancel_all(client, monkeypatch, [CANCELLED], book_status="error")
    assert code == 424
    assert body["message"].startswith("Nothing was cancelled: the orders could not be read")
    assert "nothing_sent" not in body
    [event] = seen
    assert event.response_data == {**body, "nothing_sent": True}
    raised = router.alert_for(event)
    assert raised is not None and raised.category == router.NOTHING_SENT
    alert_subscriber.deliver_alert(raised)
    assert [(api_type, response) for api_type, _data, response, _key in told] == [
        ("cancelallorder", event.response_data)
    ]


# -- The rest of what a send that broke says ---------------------------------------------------


def test_a_cancel_that_breaks_after_its_answer_is_not_confirmed(upstox_answers, monkeypatch):
    monkeypatch.setattr(upstox, "get_api_response", lambda *args, **kwargs: ["not", "a", "dict"])
    body, code = upstox.cancel_order("251021000000001", "token")
    assert code == 500
    assert body == {
        "status": "error",
        "message": upstox._CANCEL_NOT_CONFIRMED,
        "not_confirmed": True,
    }


def test_a_new_smart_order_that_breaks_after_its_send_is_not_confirmed(monkeypatch):
    monkeypatch.setattr(upstox, "get_open_position", lambda *args: "0")
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: PLACED)

    def broken(auth):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(upstox, "_invalidate_position_cache", broken)
    res, body, orderid = upstox.place_smartorder_api(
        {**EXIT, "action": "BUY", "quantity": "65", "position_size": "65"}, "token"
    )
    assert res.status == 500
    assert body["not_confirmed"] is True
    assert SECRET_DETAIL not in body["message"]
