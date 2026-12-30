"""E59: a strategy's order that was refused, or is not confirmed, is told once and never by nobody.

The order alerts tell of every refusal in Analyze mode, and in Live of those a guard or the risk
settings make. Of an order Upstox itself refused, of one that got no answer and of one that never
reached either (no login to Upstox, no API key) nobody told the owner: a strategy's exit could be
refused in Live and only the Log had it. The automation's own notice tells of those, with what the
strategy still holds and that nothing is sent again.
"""

from __future__ import annotations

import pytest
from automation_world import (
    NOT_CONFIRMED,
    NOW,
    REFUSED_GATE,
    FakeDesk,
    indicator_alert,
    strategy_alert,
)
from test_automation_orders import NOV, lines, make, send

from sudarshan.automation import flag, telegram, words
from sudarshan.automation import model as m
from sudarshan.books.telegram_words import Told

MARGIN = (False, {"status": "error", "message": "You need Rs. 1,96,000 more margin."}, 400)
GUARD = (False, Told(REFUSED_GATE[1]), 403)
CE, PE = "NIFTY17NOV2625000CE", "NIFTY17NOV2625000PE"


@pytest.fixture(autouse=True)
def _stage(monkeypatch):
    monkeypatch.setenv(flag.ENV, flag.SANDBOX)


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture
def live(store, desk, monkeypatch):
    monkeypatch.setenv(flag.ENV, "on")
    desk.guard = "on"
    return lambda **change: make(store, mode=m.LIVE, **change)


def _told(desk) -> list[tuple[str, str]]:
    return [(reason, said) for _id, reason, said in desk.told]


def test_an_entry_upstox_refused_is_told_with_its_reason(store, desk, live):
    _strategy, token = live()
    desk.script = [MARGIN]
    got = send(store, desk, token, indicator_alert("long", NOW - 1))
    assert got.sentence == "ORB: the order was not sent. You need Rs. 1,96,000 more margin."
    assert _told(desk) == [("entry_refused", f"{got.sentence} Enter by hand if you still want it.")]


def test_an_exit_upstox_refused_says_what_is_still_held(store, desk, live):
    strategy, token = live()
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [MARGIN]
    send(store, desk, token, indicator_alert("flat", NOW - 1))
    assert store.state(strategy.id).held_symbol == NOV
    # What is still held comes before the reason: a phone shows some 200 characters.
    assert _told(desk) == [(
        "exit_refused",
        "ORB: the order was not sent. ORB still holds long NIFTY 24 Nov FUT. Close it yourself in "
        "Positions: SUDARSHAN does not send this exit again. You need Rs. 1,96,000 more margin.",
    )]  # fmt: skip


def test_a_reversal_upstox_refused_sends_him_to_look_first(store, desk, live):
    """It goes from flat too: when he, or a stop of his, has closed the long, "still holds long"
    would have him sell twice."""
    _strategy, token = live()
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [MARGIN]
    send(store, desk, token, indicator_alert("short", NOW - 1))
    [(reason, said)] = _told(desk)
    assert reason == "entry_refused" and said == (
        "ORB: the order was not sent. The chart says short. Look in Positions and set it by hand: "
        "SUDARSHAN does not send this alert again. You need Rs. 1,96,000 more margin."
    )


def test_an_exit_with_no_clear_answer_is_told(store, desk, live):
    _strategy, token = live()
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [RuntimeError("the line went dead")]
    send(store, desk, token, indicator_alert("flat", NOW - 1))
    assert _told(desk) == [(
        "exit_unsure",
        "ORB: the order is not confirmed. Check Orders. If NIFTY 24 Nov FUT is still open in "
        "Positions, close it there.",
    )]  # fmt: skip


def test_an_entry_with_no_clear_answer_is_told(store, desk, live):
    _strategy, token = live()
    desk.script = [NOT_CONFIRMED]
    got = send(store, desk, token, indicator_alert("long", NOW - 1))
    assert _told(desk) == [("entry_unsure", got.sentence)] and "Check Orders" in got.sentence


def test_what_an_order_alert_tells_is_not_told_twice(store, desk, live):
    _strategy, token = live()
    desk.script = [GUARD]
    assert send(store, desk, token, indicator_alert("long", NOW - 2)).verdict == "order_refused"
    _other, sandbox = make(store, name="Second")
    desk.script = [REFUSED_GATE, NOT_CONFIRMED]
    for n in (2, 1):
        send(store, desk, sandbox, indicator_alert("long", NOW - n))
    assert desk.told == []


def test_with_no_login_to_upstox_the_refusal_is_told_in_the_sandbox_too(store, desk):
    """The order reaches neither the sandbox nor Upstox, so it has no order alert."""
    _strategy, token = make(store)
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.place = lambda order, api_key, analyze: (
        False, {"status": "error", "message": "The app is not logged in to Upstox."}, 403,
    )  # fmt: skip
    send(store, desk, token, indicator_alert("flat", NOW - 1))
    # Nothing was read, so what is held is only the strategy's note: he may have closed it himself.
    assert _told(desk) == [(
        "exit_refused",
        "ORB: the order was not sent. If NIFTY 24 Nov FUT is still open in Positions, close it "
        "there: SUDARSHAN does not send this exit again. The app is not logged in to Upstox.",
    )]  # fmt: skip
    send(store, desk, token, indicator_alert("short", NOW))
    assert _told(desk)[1][1].startswith(
        "ORB: the order was not sent. The chart says short. Look in Positions and set it by hand: "
    )


@pytest.mark.parametrize(
    "unread",
    [
        "OpenAlgo could not read your open position from Upstox, so no order was sent. Check your "
        "positions and try again.",
        "The order was not sent: something went wrong before it could be. Try again.",
    ],
)
def test_an_order_that_never_went_is_not_said_to_be_unconfirmed(store, desk, live, unread):
    """Both are answered as any failure, with words that say that nothing went."""
    _strategy, token = live()
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [(False, {"status": "error", "message": unread}, 500)]
    got = send(store, desk, token, indicator_alert("flat", NOW - 1))
    assert got.sentence == f"ORB: the order was not sent. {unread}"
    assert _told(desk) == [(
        "exit_refused",
        "ORB: the order was not sent. If NIFTY 24 Nov FUT is still open in Positions, close it "
        f"there: SUDARSHAN does not send this exit again. {unread}",
    )]  # fmt: skip


def test_with_no_api_key_the_refusal_is_told(store, desk):
    _strategy, token = make(store)
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.key = None
    got = send(store, desk, token, indicator_alert("flat", NOW - 1))
    assert _told(desk) == [("exit_refused", got.sentence)]
    assert "No API key is set up" in got.sentence
    assert "If NIFTY 24 Nov FUT is still open in Positions, close it there" in got.sentence


# ---- two orders for one alert ---------------------------------------------------------------------


@pytest.fixture
def option(live):
    return live(name="OPT", kind="option", expiry_rule="nearest", strike_offset="ATM")


def test_a_two_steps_refused_exit_says_why_in_live(store, desk, option):
    _strategy, token = option
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [MARGIN]
    got = send(store, desk, token, indicator_alert("short", NOW - 1))
    assert got.sentence.endswith("was not entered.")
    assert _told(desk) == [(
        "exit_refused",
        f"{got.sentence} OPT still holds long NIFTY 17 Nov 25000 CE. Close it yourself in "
        "Positions: SUDARSHAN does not send this exit again. You need Rs. 1,96,000 more margin.",
    )]  # fmt: skip


def test_a_two_steps_exit_with_no_clear_answer_says_where_to_look(store, desk, option):
    _strategy, token = option
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [NOT_CONFIRMED]
    got = send(store, desk, token, indicator_alert("short", NOW - 1))
    [(reason, said)] = _told(desk)
    assert reason == "exit_unsure" and said.startswith(
        f"{got.sentence} If NIFTY 17 Nov 25000 CE is still open in Positions, close it there."
    )


def test_a_refused_entry_after_the_exit_went_says_that_the_exit_did(store, desk, option):
    """It said "the order was not sent" over an alert whose exit had gone."""
    strategy, token = option
    send(store, desk, token, indicator_alert("long", NOW - 2))
    desk.script = [(True, {"status": "success", "orderid": "9"}, 200), MARGIN]
    got = send(store, desk, token, indicator_alert("short", NOW - 1))
    assert got.sentence == (
        "OPT: the exit of NIFTY 17 Nov 25000 CE was sent. The order for NIFTY 17 Nov 25000 PE was "
        "not sent. You need Rs. 1,96,000 more margin."
    )
    assert store.state(strategy.id).held_symbol is None
    assert _told(desk) == [("entry_refused", f"{got.sentence} Enter by hand if you still want it.")]


# ---- the note of a missing alert ------------------------------------------------------------------


def _with_a_gap(store, desk, token, answer):
    """A short after a flat this server never saw, over a long it does know."""
    send(store, desk, token, strategy_alert("long", NOW - 3, before="flat"))
    desk.script = [answer]
    return send(store, desk, token, strategy_alert("short", NOW - 1, before="flat", order_id="S"))


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (REFUSED_GATE, "and the order of this one was not sent."),
        (NOT_CONFIRMED, "and the order of this one is not confirmed."),
        (
            (
                True,
                {"status": "success", "orderid": "7", "risk_note": "Only the exit was sent."},
                200,
            ),
            "This one was applied: now flat.",
        ),
        ((True, {"status": "success", "orderid": "7"}, 200), "This one was applied: now short."),
    ],
    ids=["refused", "not confirmed", "cut to its exit", "sent"],
)
def test_the_note_of_a_missing_alert_says_what_became_of_this_one(store, desk, answer, says):
    _strategy, token = make(store)
    got = _with_a_gap(store, desk, token, answer)
    assert got.sentence.endswith(says)
    [(reason, said)] = _told(desk)
    assert reason == "gap" and said.startswith("ORB: an earlier alert did not arrive")
    assert said.endswith(says)
    assert lines(store, 1)[-1]["sentence"] == got.sentence


# ---- on Telegram and the phone --------------------------------------------------------------------


@pytest.mark.parametrize(
    "stock",
    ["Failed to place order", "Failed to place order.", "Failed to place smart order",
     "Failed to place smart order due to internal error"],
)  # fmt: skip
def test_not_confirmed_never_ends_in_failed_to_place_order(stock):
    """The order services' phrase for an answer they could not read: the order may have gone."""
    call, put = "NIFTY27OCT2625900CE", "NIFTY27OCT2625900PE"
    for said in (
        words.not_confirmed("ORB", stock),
        words.order_refused("ORB", stock),
        words.entry_after_exit("ORB", call, put, stock, False),
        words.by_hand("ORB", words.not_confirmed("ORB"), 0, call, m.LONG, False, said=stock),
    ):
        assert "ailed" not in said and said.endswith(".") and "  " not in said
    kept = "RMS: failed to place order in this contract."
    assert words.order_refused("ORB", kept) == f"ORB: the order was not sent. {kept}"


def test_each_of_them_reaches_telegram_and_the_phone_in_one_and_the_same_minute():
    sent, phone = [], []
    notices = telegram.Notices(sent.append, clock=lambda: 5.0, phone=lambda *a: phone.append(a[1]))
    for refused in (True, False):
        for exit_ in (False, True, True):
            notices.tell(1, m.UNPLACED[exit_, refused][0], "x")
    assert len(sent) == 6 and phone == [
        "entry_refused",
        "exit_refused",
        "exit_refused",
        "entry_unsure",
        "exit_unsure",
        "exit_unsure",
    ]


def test_the_phones_title_says_what_was_not_sent(monkeypatch):
    titles = []
    monkeypatch.setattr(
        "sudarshan.push.owner.tell.tell", lambda kind, title, *args, **more: titles.append(title)
    )
    for reason, _title in m.UNPLACED.values():
        telegram._to_phone(1, reason, "x")
    assert titles == [
        "An exit was not sent",
        "An order was not sent",
        "An exit is not confirmed",
        "An order is not confirmed",
    ]


def test_no_reason_the_intake_gives_for_an_order_is_silent():
    assert not telegram.SILENT & {reason for reason, _title in m.UNPLACED.values()}
