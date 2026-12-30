"""A Live order of an outside program that did not go is told on Telegram (M6.8, E62).

TradingView, a Flow or a script sends it with the API key and drops the answer. Upstox refused it,
or the app was not logged in to Upstox, and only the Log had it. The real order services, the real
alert router and the real words; the broker module's answer is made up and nothing is sent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import restx_api  # noqa: F401 - first: the order services and it import each other
import services.place_order_service as plain
import services.place_smart_order_service as smart
from services.alerts import router
from sudarshan.books import expected_mode, outside_orders

KEY = "k" * 64
ORDER = {
    "strategy": "TV breakout", "symbol": "SBIN", "exchange": "NSE", "action": "SELL",
    "product": "MIS", "pricetype": "MARKET", "quantity": "10",
}  # fmt: skip
MARGIN = (
    SimpleNamespace(status=400),
    {"status": "error", "message": "UDAPI100500: You need Rs. 900 more margin."},
    None,
)
PLACED = (SimpleNamespace(status=200), {"status": "success"}, "261230000000001")


@pytest.fixture
def desk(monkeypatch):
    """The two services over a made-up broker; ``said()`` is what Telegram would get."""
    import database.auth_db as auth_db
    import database.settings_db as settings_db
    import services.order_router_service as door
    import utils.event_bus as event_bus

    events: list = []
    state = SimpleNamespace(answer=MARGIN, token="token", analyze=False, known=True)

    def reply(*_args):
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    broker = SimpleNamespace(place_order_api=reply, place_smartorder_api=reply)
    for service in (plain, smart):
        monkeypatch.setattr(service, "import_broker_module", lambda name: broker)
        monkeypatch.setattr(service, "get_analyze_mode", lambda: state.analyze)
        monkeypatch.setattr(
            service, "get_auth_token_broker", lambda key: (state.token, state.token and "upstox")
        )
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: state.analyze)
    monkeypatch.setattr(auth_db, "verify_api_key", lambda key: "owner" if state.known else None)
    monkeypatch.setattr(door, "hold_for_approval", lambda *args: None)
    monkeypatch.setattr(event_bus.bus, "publish", events.append)

    def said() -> list[str]:
        return [text(alert) for alert in map(router.alert_for, events) if alert is not None]

    def text(alert) -> str:
        from sudarshan.books import telegram_words as words

        assert "apikey" not in alert.request_data
        order, response = alert.request_data, alert.response_data
        title = words.alert_template(alert.api_type, order, response, "*Placed*\n{details}")
        lines = words.not_sent_lines(alert.api_type, order, response)
        if lines is None:
            lines = words.smart_order_action_lines(order, response)
        return title.split("\n")[0].strip("*") + " | " + " | ".join(lines)

    state.events, state.said = events, said
    return state


def _place(**extra):
    return plain.place_order({**ORDER, **extra}, api_key=KEY)


def _smart(size="10", **extra):
    return smart.place_smart_order({**ORDER, "position_size": size, **extra}, api_key=KEY)


def test_defect_a_refused_order_of_an_outside_program_is_told(desk):
    """DEFECT: nothing but a row in the Log. Upstox's code is no word for a trader."""
    ok, answer, code = _place()
    assert (ok, code) == (False, 400)
    assert answer == {"status": "error", "message": MARGIN[1]["message"]}  # as it was
    [said] = desk.said()
    assert (
        said
        == "Order not sent | Symbol: `SBIN` | Asked: SELL 10 | Exchange: NSE | You need Rs. 900 more margin."
    )


def test_defect_a_refused_exit_is_told(desk):
    """The one that matters most: the chart is flat, the account is not."""
    _smart("0", quantity="0")
    [said] = desk.said()
    assert said == "Smart order not sent | Action: nothing sent | You need Rs. 900 more margin."


def test_one_whose_reply_was_lost_is_not_said_to_be_unsent(desk):
    unsure = "This order is not confirmed: it may have gone through."
    desk.answer = (
        SimpleNamespace(status=502),
        {"status": "error", "message": unsure, "not_confirmed": True},
        None,
    )
    _place()
    _smart("0", quantity="0")
    desk.answer = RuntimeError("the line went dead")
    _place()
    first, exit_, broken = desk.said()
    assert first.startswith("Order not confirmed | ") and first.endswith(unsure)
    assert exit_ == f"Smart order not confirmed | Action: to close the position | {unsure}"
    assert broken.startswith("Order not confirmed | ") and "went dead" not in broken


def test_one_that_was_placed_raises_no_alert_of_this_kind(desk):
    desk.answer = PLACED
    assert _place()[0] and _smart()[0]
    assert [event.topic for event in desk.events] == ["order.placed"] * 2


@pytest.mark.parametrize("send", [_place, _smart])
def test_the_app_s_own_pages_say_it_themselves(desk, send):
    with expected_mode.expecting("live"):
        assert send()[0] is False
    assert desk.said() == [] and [event.topic for event in desk.events] == ["order.failed"]


def test_an_order_sent_with_the_login_has_its_own_teller(desk):
    """The strategy module, the automation, the scalping page, an approved order."""
    plain.place_order(dict(ORDER), api_key=KEY, auth_token="t", broker="upstox")
    smart.place_smart_order(
        {**ORDER, "position_size": "0"}, api_key=KEY, auth_token="t", broker="upstox"
    )
    assert desk.said() == []


def test_a_leg_of_an_options_order_is_not_told_alone(desk):
    plain.place_order(dict(ORDER), api_key=KEY, emit_event=False)
    desk.token = None
    plain.place_order(dict(ORDER), api_key=KEY, emit_event=False)
    assert desk.said() == []


@pytest.mark.parametrize("send", [_place, _smart])
def test_defect_a_morning_without_the_login_is_told(desk, send):
    """DEFECT: every alert was answered 403 and dropped, with no row in the Log either."""
    desk.token = None
    ok, answer, code = send()
    assert (ok, code, answer["message"]) == (False, 403, "Invalid openalgo apikey")  # as it was
    [said] = desk.said()
    assert "not sent" in said and said.endswith(outside_orders.NOT_LOGGED_IN)


def test_a_key_that_is_nobody_s_raises_nothing(desk):
    desk.token, desk.known = None, False
    assert _place()[2] == 403 and _smart()[2] == 403
    assert desk.events == []


def test_nor_does_a_morning_without_the_login_in_analyze_mode(desk):
    desk.token, desk.analyze = None, True
    assert _place()[2] == 403 and desk.events == []


def test_a_guard_s_refusal_is_told_once_as_before(desk):
    held = {"status": "error", "message": "An exit is on its way.", "nothing_sent": True}
    desk.answer = (SimpleNamespace(status=409), held, None)
    _smart("0", quantity="0")
    assert len(desk.said()) == 1 and "An exit is on its way." in desk.said()[0]
    with expected_mode.expecting("live"):
        _smart("0", quantity="0")
    assert len(desk.said()) == 2  # a guard's is told from the app's pages too, as it was
