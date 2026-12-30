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
    state = SimpleNamespace(
        answer=MARGIN, token="token", analyze=False, known=True, now=0.0, login="upstox"
    )
    monkeypatch.setattr(outside_orders, "_tellings", {})
    monkeypatch.setattr(outside_orders, "_now", lambda: state.now)
    monkeypatch.setattr(outside_orders, "login_ended", lambda: state.login is None)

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
    assert (
        desk.events[0].response_data["message"].startswith("Failed to")
    )  # the Log: Upstox's words


UNREAD = "OpenAlgo could not read your open position from Upstox, so no order was sent."


def test_defect_yesterday_s_login_is_said_to_be_missing(desk):
    """DEFECT (W2): nobody opened the app, so yesterday's token is still stored and Upstox answers a
    401 to all: "Invalid token used to access API", or "check your positions and try again"."""
    dead = {"status": "error", "message": "UDAPI100050: Invalid token used to access API"}
    unread = (None, {"status": "error", "message": UNREAD}, None)
    for login in (None, "upstox"):
        desk.login, desk.events[:] = login, []
        outside_orders._tellings.clear()
        desk.answer = (SimpleNamespace(status=401), dead, None)
        _place()
        desk.answer = unread
        _smart("0")
        told = [said.split(" | ")[-1] for said in desk.said()]
        missing = outside_orders.NOT_LOGGED_IN.format(what="the order")
        assert told == ([missing] * 2 if login is None else [dead["message"][13:], UNREAD])
    desk.login, desk.answer = (
        None,
        MARGIN,
    )  # Upstox read it: the login is there, whatever is on record
    _place()
    assert "margin" in desk.said()[-1]


def test_a_login_that_cannot_be_read_is_not_said_to_be_missing(monkeypatch):
    import database.auth_db as auth_db
    import utils.broker_keys as keys

    def rows(*found):
        query = SimpleNamespace(filter_by=lambda **_: SimpleNamespace(all=lambda: list(found)))
        monkeypatch.setattr(auth_db, "Auth", SimpleNamespace(query=query))

    row = SimpleNamespace(auth="stored", broker="upstox", name="owner")
    monkeypatch.setattr(keys, "token_still_current", lambda name, broker: False)
    rows(row)
    assert outside_orders.login_ended() is True  # yesterday's
    rows()
    assert outside_orders.login_ended() is True  # logged out
    monkeypatch.setattr(keys, "token_still_current", lambda name, broker: True)
    rows(row)
    assert outside_orders.login_ended() is False
    monkeypatch.setattr(keys, "token_still_current", lambda name, broker: 1 / 0)
    assert outside_orders.login_ended() is False  # not known


def test_a_size_that_is_held_already_is_said_as_that(desk):
    """W5: with a quantity of 0 the order module says "No open position found", as of an exit."""
    said = {"status": "success", "message": "No open position found. Not placing exit order."}
    desk.answer = (None, said, None)
    _smart("25", quantity="0")
    _smart("0", quantity="0")
    held, flat = desk.said()
    assert held.endswith("The position is already at that size.")
    assert flat.endswith("No open position found. Not placing exit order.")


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


def test_the_same_refusal_is_told_once_a_minute_and_counted(desk):
    """A refused order every second would hold up the fills and the stops on the same way."""
    for margin in ("900", "1,250.50", "901"):
        words = f"UDAPI100500: You need Rs. {margin} more margin."
        desk.answer = (SimpleNamespace(status=400), {"status": "error", "message": words}, None)
        _place()
    assert len(desk.said()) == 1 and desk.said()[0].endswith("You need Rs. 900 more margin.")
    assert len(desk.events) == 3  # the Log has each
    desk.now = outside_orders.TOLD_EVERY_S
    _place()
    assert desk.said()[1].endswith("There were 2 more like this since the last message.")
    _place()
    desk.now += outside_orders.TOLD_EVERY_S
    _place()
    assert desk.said()[2].endswith("There was 1 more like this since the last message.")


def test_defect_the_exit_of_the_next_trade_is_no_repeat(desk):
    """DEFECT (review of v0.30.2, W1): refused at 10:00, closed by hand, entered again, and refused at
    10:04 for the same reason: told to nobody, and 10 still held."""
    busy = (SimpleNamespace(status=429), {"status": "error", "message": "Too Many Requests"}, None)
    desk.answer = busy
    _smart("0")
    desk.now, desk.answer = 120.0, PLACED
    _smart("10")
    desk.now, desk.answer = 240.0, busy
    _smart("0")
    assert [said.split(" | ")[0] for said in desk.said()] == [
        "Smart order not sent", "*Placed*".strip("*"), "Smart order not sent"
    ]  # fmt: skip


def test_defect_what_the_risk_guard_only_counts_is_not_told_here(desk):
    """DEFECT (W3): the guard tells its own refusals, once a minute, and counts the rest."""
    from sudarshan.guard.gate import RefusedResponse

    said = {"status": "error", "message": "Not sent: the kill switch is on."}
    for body in ({**said, "nothing_sent": True}, said):
        desk.answer = (RefusedResponse(), dict(body), None)
        _place(), _smart("0")
    assert len(desk.said()) == 2 and len(desk.events) == 4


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
            "Multi-leg order not sent | Option of: NIFTY | Exchange: NSE\\_INDEX | Orders in it: 1 | ",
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
        "Options order not sent | Option of: NIFTY ATM CE | Asked: BUY 65 | Exchange: NSE\\_INDEX | "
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


# ---- a close, with yesterday's login ----------------------------------------------------------------


@pytest.mark.parametrize("login", [None, "upstox"])
def test_defect_an_exit_says_that_the_login_is_missing(desk, monkeypatch, login):
    """DEFECT (W2): "the positions could not be read from Upstox. Check Positions and try again"."""
    import services.close_position_service as close

    unread = "Nothing was sent: the positions could not be read from Upstox. Check Positions."
    module = SimpleNamespace(
        close_all_positions=lambda key, auth: ({"status": "error", "message": unread}, 424),
        place_smartorder_api=lambda data, auth: (
            None,
            {"status": "error", "message": UNREAD},
            None,
        ),
    )
    monkeypatch.setattr(close, "import_broker_module", lambda name: module)
    monkeypatch.setattr(close, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(close, "get_auth_token_broker", lambda key: ("yesterday's", "upstox"))
    desk.login = login
    assert _close()[1]["message"] == unread  # to the sender, as it was
    _close(symbol="SBIN", exchange="NSE", product="MIS")
    everything, one = desk.said()
    if login is None:
        assert everything.endswith("so Exit all was not sent. Log in to Upstox.")
        assert one.endswith("so the exit of SBIN was not sent. Log in to Upstox.")
    else:
        assert everything.endswith(unread) and "could not read your open position" in one


# ---- baskets and splits ------------------------------------------------------------------------------


def test_defect_a_part_upstox_broke_on_is_not_a_refusal(desk, monkeypatch):
    """DEFECT (W5): a split whose parts all got a 504 was "All orders rejected"."""
    import services.basket_order_service as basket
    import services.split_order_service as split
    from sudarshan.books.telegram_words import split_failed_line

    for status, words, line in (
        (504, ORDER_NOT_CONFIRMED, "Not confirmed: some may have gone through."),
        (400, MARGIN[1]["message"], "All orders rejected"),
    ):
        answer = (SimpleNamespace(status=status), dict(MARGIN[1]), None)
        broker = SimpleNamespace(place_order_api=lambda *_, answer=answer: answer)
        parts = [
            split.place_single_order(dict(ORDER), broker, "t", 1, 1),
            basket.place_single_order(dict(ORDER), broker, "t", 1, 0),
        ]
        assert [part["message"] for part in parts] == [words, words]
        assert split_failed_line(parts).startswith(line)
