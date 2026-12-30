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
from sudarshan.books.sandbox_words import ORDER_NOT_CONFIRMED
from utils.thread_safe_cache import LockedTTLCache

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
    state = SimpleNamespace(answer=MARGIN, token="token", analyze=False, known=True, now=0.0)
    told = LockedTTLCache(500, outside_orders.SAME_AGAIN_S, timer=lambda: state.now)
    monkeypatch.setattr(outside_orders, "_told", told)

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
    monkeypatch.setattr(auth_db, "get_auth_token_broker", lambda key: (None, None))
    monkeypatch.setattr(door, "hold_for_approval", lambda *args: None)
    monkeypatch.setattr(door, "refuse_unless_auto", lambda *args: None)
    monkeypatch.setattr(event_bus.bus, "publish", events.append)

    def said() -> list[str]:
        return [text(alert) for alert in map(router.alert_for, events) if alert is not None]

    def text(alert) -> str:
        from sudarshan.books import telegram_words as words

        assert "apikey" not in alert.request_data
        order, response = alert.request_data, alert.response_data
        title = words.alert_template(alert.api_type, order, response, "*Placed*\n{details}")
        lines = words.not_sent_lines(alert.api_type, order, response)
        if alert.api_type == "closeposition":
            lines = [words.close_failed_line(order, response)]
        elif lines is None:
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
    first, exit_ = desk.said()
    assert first.startswith("Order not confirmed | ") and first.endswith(unsure)
    assert exit_ == f"Smart order not confirmed | Action: to close the position | {unsure}"


@pytest.mark.parametrize(
    "answer",
    [
        RuntimeError("the line went dead"),
        (
            SimpleNamespace(status=502),
            {"status": "error", "message": "Failed to place order."},
            None,
        ),
    ],
    ids=["broke", "Upstox 5xx"],
)
def test_one_that_may_have_gone_is_never_said_to_have_failed(desk, answer):
    """A 5xx of Upstox's is no refusal: "Failed to place order" sends him to place it again."""
    desk.answer = answer
    assert _place()[1]["message"].startswith("Failed to place order")  # to the sender, as it was
    _smart("0", quantity="0")
    order, exit_ = desk.said()
    assert order.startswith("Order not confirmed | ") and order.endswith(ORDER_NOT_CONFIRMED)
    assert exit_.startswith("Smart order not confirmed | ") and exit_.endswith(ORDER_NOT_CONFIRMED)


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
    assert "not sent" in said and said.endswith(
        outside_orders.NOT_LOGGED_IN.format(what="the order")
    )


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


# ---- a script that sends it again and again --------------------------------------------------------


def test_the_same_refusal_is_told_once_in_five_minutes(desk):
    """A refused order every second would hold up the fills and the stops on the same way."""
    for margin in ("900", "1,250.50", "901"):
        words = f"UDAPI100500: You need Rs. {margin} more margin."
        desk.answer = (SimpleNamespace(status=400), {"status": "error", "message": words}, None)
        _place()
    assert len(desk.said()) == 1 and "Rs. 900 more" in desk.said()[0]
    assert len(desk.events) == 3  # the Log has each
    desk.now = outside_orders.SAME_AGAIN_S + 1
    _place()
    assert len(desk.said()) == 2


def test_what_is_not_the_same_is_told(desk):
    _place()
    _place(symbol="INFY")
    _place(action="BUY")
    _smart("0")
    _smart("10")
    desk.answer = (SimpleNamespace(status=400), {"status": "error", "message": "Circuit."}, None)
    _place()
    desk.answer = RuntimeError("the line went dead")
    _place()
    assert len(desk.said()) == 7


# ---- the other orders, and a close, on a morning without the login --------------------------------


def _basket(**extra):
    from services.basket_order_service import place_basket_order

    return place_basket_order({"strategy": "TV", "orders": [ORDER, ORDER], **extra}, api_key=KEY)


def _split(**extra):
    from services.split_order_service import split_order

    return split_order({**ORDER, "quantity": "100", "splitsize": "50", **extra}, api_key=KEY)


def _multi(**extra):
    from services.options_multiorder_service import place_options_multiorder

    leg = {"offset": "ATM", "option_type": "CE", "action": "SELL", "quantity": "65"}
    order = {"strategy": "TV", "underlying": "NIFTY", "exchange": "NSE_INDEX", "legs": [leg]}
    return place_options_multiorder({**order, **extra}, api_key=KEY)


def _close(**extra):
    from services.close_position_service import close_position

    return close_position({"strategy": "Flow", **extra}, api_key=KEY)


@pytest.fixture
def no_login(desk, monkeypatch):
    import services.basket_order_service as basket
    import services.close_position_service as close
    import services.options_multiorder_service as multi
    import services.split_order_service as split

    for service in (basket, split, multi, close):
        monkeypatch.setattr(service, "get_auth_token_broker", lambda key: (None, None))
        monkeypatch.setattr(service, "get_analyze_mode", lambda: desk.analyze)
    desk.token = None
    return desk


@pytest.mark.parametrize(
    ("send", "lead"),
    [
        (_basket, "Basket not sent | Orders in it: 2 | "),
        (_split, "Split order not sent | Symbol: `SBIN` | Asked: SELL 100 | Exchange: NSE | "),
        (
            _multi,
            "Multi-leg order not sent | Option of: NIFTY | Exchange: NSE_INDEX | Orders in it: 1 | ",
        ),
        (_close, "Exit all not sent | "),
    ],
    ids=["basket", "split", "legs", "exit all"],
)
def test_defect_every_kind_of_order_is_told_without_the_login(no_login, send, lead):
    """DEFECT: answered 403 and told to nobody, an Exit all from a Flow included."""
    ok, answer, code = send()
    assert (ok, code, answer["message"]) == (False, 403, "Invalid openalgo apikey")  # as it was
    [said] = no_login.said()
    what = "Exit all" if send is _close else "the order"
    assert said == lead + outside_orders.NOT_LOGGED_IN.format(what=what)
    with expected_mode.expecting("live"):
        send()
    no_login.analyze = True
    send()
    assert len(no_login.events) == 1  # the app's own page says it itself; Analyze sends nothing


def test_defect_a_close_of_one_position_names_it(no_login):
    _close(symbol="SBIN", exchange="NSE", product="MIS")
    [said] = no_login.said()
    assert said == (
        "Position not closed | The app is not logged in to Upstox, so the exit of SBIN was not sent. "
        "Log in to Upstox."
    )


# ---- an instrument that cannot be found ------------------------------------------------------------


@pytest.mark.parametrize(
    ("why", "told"),
    [
        ("No strikes found for NIFTY expiring 31DEC26.", None),
        (
            "Failed to fetch LTP for NIFTY. Invalid openalgo apikey",
            outside_orders.NOT_LOGGED_IN.format(what="the order"),
        ),
    ],
    ids=["no such expiry", "no login"],
)
def test_defect_an_option_that_cannot_be_found_is_told(desk, monkeypatch, why, told):
    import services.place_options_order_service as options

    found = {"status": "error", "message": why}
    monkeypatch.setattr(options, "get_option_symbol", lambda **_: (False, dict(found), 404))
    order = {"strategy": "TV", "underlying": "NIFTY", "exchange": "NSE_INDEX", "offset": "ATM",
             "option_type": "CE", "action": "BUY", "quantity": "65"}  # fmt: skip
    assert options.place_options_order(dict(order), api_key=KEY) == (False, found, 404)
    [said] = desk.said()
    assert said == (
        "Options order not sent | Option of: NIFTY ATM CE | Asked: BUY 65 | Exchange: NSE_INDEX | "
        f"{told or why}"
    )
    options.place_options_order(dict(order), api_key=KEY, auth_token="t", broker="upstox")
    assert len(desk.events) == 1  # sent with the login: its sender tells it


def test_defect_a_name_that_is_not_in_the_contract_list_is_refused_in_words(desk, monkeypatch):
    """DEFECT: the service broke on it: "An unexpected error occurred", and nobody was told."""
    import broker.upstox.api.order_api as upstox

    monkeypatch.setenv("BROKER_API_KEY", "fake")
    monkeypatch.setattr(upstox, "get_token", lambda symbol, exchange: None)
    monkeypatch.setattr(upstox, "get_httpx_client", lambda: pytest.fail("nothing is sent"))
    monkeypatch.setattr(plain, "import_broker_module", lambda name: upstox)
    ok, answer, code = _place(symbol="NIFTY29DEC2625200CE", exchange="NFO", product="NRML")
    assert (ok, code) == (False, 400)
    assert answer["message"].startswith("NIFTY 25200 CE is not in today's contract list, so noth")
    [said] = desk.said()
    assert said.startswith("Order not sent | ") and "contract list" in said
