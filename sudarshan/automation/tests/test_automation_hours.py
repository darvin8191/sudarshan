"""Alerts outside market hours (C6, M12.1). ORDER PATH: nothing is sent while the exchange is closed.

Three parts: the session itself (hours.py, pure), OpenAlgo's real market calendar behind
``Desk.session`` (a throwaway database, seeded as an install is), and what the intake does with an
alert at each edge, on the tests' fake desk.
"""

from __future__ import annotations

import threading
from datetime import date

import pytest
from automation_world import NOT_CONFIRMED, NOW, TV, FakeDesk, at, indicator_alert, strategy_alert

from sudarshan.automation import contract, control, flag, hours, intake, telegram, words
from sudarshan.automation import model as m
from sudarshan.automation.desk import Desk

FORM = {"name": "ORB", "kind": "future", "underlying": "NIFTY", "product": "NRML", "lots": 1}
NOV, DEC = "NIFTY24NOV26FUT", "NIFTY29DEC26FUT"
#: 16 Nov 2026 is a Monday; NSE F&O closes at 15:40 until 6 Dec 2026 and at 15:45 from 7 Dec.
MON = "2026-11-16"


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture(autouse=True)
def _sandbox_stage(monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    intake._per_link.clear()
    intake._refused.clear()


def make(store, state=m.ACTIVE, mode=m.SANDBOX, **change):
    strategy, token = store.create(contract.clean({**FORM, **change}))
    if mode != m.SANDBOX:
        strategy = store.set_mode(strategy.id, strategy.version, mode)
    return store.set_state(strategy.id, strategy.version, state), token


def alert(store, desk, token, position, when=None, fired=None, **more):
    """One alert at a moment; ``fired`` is its own time (a second before, when not said)."""
    if when is not None:
        desk.clock = at(when) if isinstance(when, str) else when
    fired = desk.clock - 1 if fired is None else (at(fired) if isinstance(fired, str) else fired)
    return intake.handle(token, indicator_alert(position, fired, **more), TV, desk, store)


def reasons(desk):
    return [reason for _id, reason, _said in desk.told]


# ---- the session, pure ---------------------------------------------------------------------------


def _calendar(windows, holidays=None):
    """``session_at``'s two readers over {ISO date: ("09:15", "15:45")}."""

    def window_on(day: date):
        span = windows.get(day.isoformat())
        if span is None:
            return None
        first, last = (int(at(f"{day.isoformat()} {text}:00") * 1000) for text in span)
        return first, last + (86_400_000 if last < first else 0)  # past midnight

    return window_on, lambda day: (holidays or {}).get(day.isoformat())


def ms(text: str) -> int:
    return int(at(text) * 1000)


def test_the_first_moment_is_inside_and_the_last_is_not():
    readers = _calendar({"2026-12-23": ("09:15", "15:45"), "2026-12-24": ("09:15", "15:45")})
    ask = [
        (ms("2026-12-23 09:15:00") - 1, False, ms("2026-12-23 09:15:00")),
        (ms("2026-12-23 09:15:00"), True, None),
        (ms("2026-12-23 15:45:00") - 1, True, None),
        (ms("2026-12-23 15:45:00"), False, ms("2026-12-24 09:15:00")),
        (ms("2026-12-23 23:59:59"), False, ms("2026-12-24 09:15:00")),
    ]
    for at_ms, is_open, opens in ask:
        found = hours.session_at("NFO", at_ms, *readers)
        assert (found.is_open, found.next_open_ms) == (is_open, opens), at_ms
    before, after = (hours.session_at("NFO", ask[n][0], *readers) for n in (0, 3))
    assert not before.ended and after.ended


def test_a_window_that_runs_past_midnight_belongs_to_the_day_it_began_on():
    readers = _calendar({"2026-11-08": ("18:00", "00:15"), "2026-11-09": ("09:00", "23:55")})
    assert hours.session_at("MCX", ms("2026-11-09 00:14:59"), *readers).is_open is True
    after = hours.session_at("MCX", ms("2026-11-09 00:15:00"), *readers)
    assert after.is_open is False and after.next_open_ms == ms("2026-11-09 09:00:00")


def test_a_weekday_with_no_hours_and_no_holiday_is_a_calendar_that_was_not_read():
    """The calendar answers None both for "closed" and for a read that failed."""
    empty = _calendar({})
    assert hours.session_at("NFO", ms("2026-12-23 10:00:00"), *empty).is_open is None
    holiday = _calendar({"2026-12-28": ("09:15", "15:45")}, {"2026-12-25": "Christmas"})
    found = hours.session_at("NFO", ms("2026-12-25 10:00:00"), *holiday)
    assert (found.is_open, found.holiday) == (False, "Christmas")
    assert found.next_open_ms == ms("2026-12-28 09:15:00")
    weekend = hours.session_at("NFO", ms("2026-12-26 10:00:00"), *holiday)
    assert weekend.is_open is False and weekend.holiday == ""


# ---- OpenAlgo's own calendar ---------------------------------------------------------------------


@pytest.fixture
def calendar():
    """The market calendar as an install has it after startup, on the throwaway database."""
    import database.market_calendar_db as mcd

    mcd.ensure_market_calendar_tables_exists()
    mcd.clear_market_calendar_cache()
    yield mcd
    mcd.db_session.rollback()
    mcd.clear_market_calendar_cache()
    mcd.db_session.remove()


REAL = [
    # exchange, the last closed moment, open, the last open moment, closed again
    ("NFO", "2026-12-04 09:14:59", "2026-12-04 09:15:00", "2026-12-04 15:39:59", "2026-12-04 15:40:00"),
    ("NFO", "2026-12-07 09:14:59", "2026-12-07 09:15:00", "2026-12-07 15:44:59", "2026-12-07 15:45:00"),
    ("BFO", "2026-12-23 09:14:59", "2026-12-23 09:15:00", "2026-12-23 15:44:59", "2026-12-23 15:45:00"),
    ("NSE", "2026-12-23 09:14:59", "2026-12-23 09:15:00", "2026-12-23 15:29:59", "2026-12-23 15:30:00"),
    ("BSE", "2026-12-23 09:14:59", "2026-12-23 09:15:00", "2026-12-23 15:29:59", "2026-12-23 15:30:00"),
    ("MCX", "2026-12-23 08:59:59", "2026-12-23 09:00:00", "2026-12-23 23:54:59", "2026-12-23 23:55:00"),
    # Muhurat, Sunday 8 November 2026
    ("NFO", "2026-11-08 14:19:59", "2026-11-08 14:20:00", "2026-11-08 15:39:59", "2026-11-08 15:40:00"),
    ("NSE", "2026-11-08 14:19:59", "2026-11-08 14:20:00", "2026-11-08 15:29:59", "2026-11-08 15:30:00"),
    # MCX trades the evening of an NSE holiday
    ("MCX", "2026-11-10 16:59:59", "2026-11-10 17:00:00", "2026-11-10 23:54:59", "2026-11-10 23:55:00"),
]  # fmt: skip


@pytest.mark.parametrize(("exchange", "before", "opens", "last", "closes"), REAL,
                         ids=[f"{r[0]} {r[2]}" for r in REAL])  # fmt: skip
def test_each_exchanges_hours_are_the_calendars(calendar, exchange, before, opens, last, closes):
    session = Desk().session
    assert [session(exchange, ms(when)).is_open for when in (before, opens, last, closes)] == [
        False, True, True, False,
    ]  # fmt: skip
    assert session(exchange, ms(opens) - 1).is_open is False  # to the millisecond
    assert session(exchange, ms(closes) - 1).is_open is True


SHUT_DAYS = [
    ("NFO", "2026-12-25 10:00:00", "Christmas", "2026-12-28 09:15:00"),
    ("MCX", "2026-12-25 18:00:00", "Christmas", "2026-12-28 09:00:00"),
    ("NSE", "2026-11-10 10:00:00", "Diwali Balipratipada", "2026-11-11 09:15:00"),
    ("NFO", "2026-12-26 10:00:00", "", "2026-12-28 09:15:00"),  # a Saturday
    ("NFO", "2026-11-07 10:00:00", "", "2026-11-08 14:20:00"),  # the Saturday before Muhurat
    ("NFO", "2026-11-08 10:00:00", "", "2026-11-08 14:20:00"),  # Muhurat Sunday, the morning
    ("NFO", "2026-11-08 16:00:00", "", "2026-11-09 09:15:00"),
]


@pytest.mark.parametrize(("exchange", "when", "holiday", "opens"), SHUT_DAYS)
def test_a_closed_day_says_why_and_when_it_opens(calendar, exchange, when, holiday, opens):
    found = Desk().session(exchange, ms(when))
    assert (found.is_open, found.holiday, found.next_open_ms) == (False, holiday, ms(opens))


def test_an_unreadable_calendar_is_never_taken_as_closed(calendar, monkeypatch):
    wednesday, saturday = ms("2026-12-23 10:00:00"), ms("2026-12-26 10:00:00")

    def breaks(*args):
        raise RuntimeError("the database is locked")

    monkeypatch.setattr(calendar, "get_effective_session_window", breaks)
    assert Desk().session("NFO", wednesday).is_open is None
    # the calendar swallows its own failure and answers None, and lists no holiday
    monkeypatch.setattr(calendar, "get_effective_session_window", lambda *args: None)
    assert Desk().session("NFO", wednesday).is_open is None
    assert Desk().session("NFO", saturday).is_open is False
    # ... and no row at all for the year: nothing is known of it, a Saturday included
    monkeypatch.setattr(calendar, "get_holidays_by_year", lambda year: [])
    assert Desk().session("NFO", wednesday).is_open is None
    assert Desk().session("NFO", saturday).is_open is None


def test_a_year_the_calendar_has_no_dates_for_is_not_read(calendar):
    """v0.26.0 review, finding 4. The calendar gives a year nobody entered its default hours on
    every weekday: its holidays would all be trading days, and an entry on one would be sent. Such
    a year reads as hours not read: entries wait and an exit still goes."""
    assert calendar.get_holidays_by_year(2026) and not calendar.get_holidays_by_year(2031)
    session = Desk().session
    for exchange in ("NFO", "NSE", "BFO", "MCX"):
        assert session(exchange, ms("2031-01-06 10:00:00")).is_open is None  # a Monday, in hours
        assert session(exchange, ms("2031-01-26 10:00:00")).is_open is None  # Republic Day
        assert session(exchange, ms("2031-01-04 10:00:00")).is_open is None  # a Saturday
    assert session("NFO", ms("2026-12-31 10:00:00")).is_open is True  # the year before it is read
    assert session("NFO", ms("2026-12-31 23:59:59")).is_open is False
    assert session("NFO", ms("2031-01-01 00:00:00")).is_open is None  # by India's date


# ---- an entry at the session's edges --------------------------------------------------------------

EDGES = [
    # the server's clock, the alert's own time, what happens
    (f"{MON} 09:14:50", f"{MON} 09:14:49", "market_closed"),
    (f"{MON} 09:14:59", f"{MON} 09:14:59", "market_closed"),
    (f"{MON} 09:15:00", f"{MON} 09:15:00", "sent"),
    (f"{MON} 09:15:01", f"{MON} 09:14:59", "sent"),  # here inside the session: the clock decides
    # the opening tick's alert, on a server a few seconds behind TradingView
    (f"{MON} 09:14:58", f"{MON} 09:15:00", "sent"),
    (f"{MON} 09:14:55", f"{MON} 09:15:00", "sent"),
    (f"{MON} 09:14:54", f"{MON} 09:15:00", "late"),  # 6 s ahead: its time is not trusted
    (f"{MON} 15:39:59", f"{MON} 15:39:58", "sent"),
    (f"{MON} 15:39:58", f"{MON} 15:40:00", "sent"),  # open by the server's clock
    (f"{MON} 15:40:00", f"{MON} 15:39:59", "market_closed"),
    (f"{MON} 15:40:04", f"{MON} 15:39:59", "market_closed"),
    ("2026-12-07 15:44:59", "2026-12-07 15:44:58", "sent"),  # F&O to 15:45 from 7 Dec 2026
    ("2026-12-07 15:45:00", "2026-12-07 15:44:59", "market_closed"),
    ("2026-11-14 11:00:00", "2026-11-14 10:59:59", "market_closed"),  # a Saturday
]


@pytest.mark.parametrize(("clock", "fired", "verdict"), EDGES)
def test_an_entry_at_each_edge_of_the_session(store, desk, clock, fired, verdict):
    strategy, token = make(store)
    got = alert(store, desk, token, "long", clock, fired)
    assert got.verdict == verdict, got.sentence
    assert len(desk.placed) == (1 if verdict == "sent" else 0)
    assert (store.state(strategy.id).held_symbol is not None) is (verdict == "sent")


@pytest.mark.parametrize(
    ("change", "last", "shut"),
    [
        ({"kind": "same", "underlying": "", "chart": "NSE:RELIANCE", "quantity": 10, "lots": None,
          "product": "MIS"}, "15:29:59", "15:30:00"),
        ({}, "15:39:59", "15:40:00"),
    ],
    ids=["a share closes with the cash market", "a future with F&O"],
)  # fmt: skip
def test_each_strategy_follows_its_own_exchange(store, desk, change, last, shut):
    strategy, token = make(store, **change)
    ticker = {"ticker": "NSE:RELIANCE"} if change else {}
    assert alert(store, desk, token, "long", f"{MON} {shut}", **ticker).verdict == "market_closed"
    assert alert(store, desk, token, "long", f"{MON} {last}", **ticker).verdict == "sent"


def test_muhurat_on_a_sunday_trades_in_its_own_window(store, desk):
    for exchange, closes in (("NFO", "15:40"), ("NSE", "15:30")):
        desk.special[("2026-11-15", exchange)] = ("14:20", closes)
    strategy, token = make(store)
    before = alert(store, desk, token, "long", "2026-11-15 14:19:59")
    assert before.verdict == "market_closed"
    assert before.sentence == (
        "ORB: a buy alert came while the market was closed and was not sent. NSE F&O opens at "
        "14:20. Enter by hand then if you still want it."
    )
    assert alert(store, desk, token, "long", "2026-11-15 14:20:00").verdict == "sent"
    assert alert(store, desk, token, "flat", "2026-11-15 15:39:59").verdict == "sent"
    after = alert(store, desk, token, "long", "2026-11-15 15:40:00")
    assert after.verdict == "market_closed" and "opens at 09:15 on Mon 16 Nov" in after.sentence


def test_a_holiday_is_said_by_its_name_and_nothing_is_read_or_sent(store, desk):
    desk.holidays = {MON}
    strategy, token = make(store, kind="option", expiry_rule="nearest", strike_offset="ATM")
    got = alert(store, desk, token, "long", f"{MON} 10:15:00")
    assert got.verdict == "market_closed" and desk.placed == []
    assert desk.price_reads == 0  # no quote is asked for an order that cannot go
    assert got.sentence == (
        "ORB: a buy alert came while the market was closed and was not sent. NSE F&O is closed "
        "today (Test holiday) and opens at 09:15 on Tue 17 Nov. Enter by hand then if you still "
        "want it."
    )


def test_an_entry_fired_at_the_close_that_comes_seconds_later_says_both_times(store, desk):
    strategy, token = make(store)
    got = alert(store, desk, token, "long", f"{MON} 15:40:03", f"{MON} 15:39:59")
    assert got.sentence == (
        "ORB: a buy alert fired at 15:39:59 came at 15:40:03, after the close, and was not sent. "
        "NSE F&O closed at 15:40 and opens at 09:15 on Tue 17 Nov. Enter by hand then if you "
        "still want it."
    )


def test_a_late_entry_says_the_close_when_it_is_closed_and_the_delay_when_it_is_not(store, desk):
    strategy, token = make(store)
    late = alert(store, desk, token, "long", f"{MON} 10:20:00", f"{MON} 10:15:00")
    assert late.verdict == "late" and "arrived 5 min late" in late.sentence
    shut = alert(store, desk, token, "long", f"{MON} 15:44:59", f"{MON} 15:39:58")
    assert shut.verdict == "market_closed" and "fired at 15:39:58 came at 15:44:59" in shut.sentence
    # one dated a month ahead is a wrong message, whatever the hour
    ahead = alert(store, desk, token, "long", f"{MON} 15:45:00", at(f"{MON} 15:45:00") + 2_592_000)
    assert ahead.verdict == "late" and "ahead of this server's clock" in ahead.sentence


# ---- an exit while the market is closed -----------------------------------------------------------


def hold(store, desk, token, position="long", when=f"{MON} 15:30:00", **more):
    got = alert(store, desk, token, position, when, **more)
    assert got.verdict == "sent", got.sentence
    desk.told.clear()
    desk.placed.clear()


def test_an_exit_after_the_close_is_not_sent_and_is_never_silent(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    got = alert(store, desk, token, "flat", f"{MON} 15:40:02", f"{MON} 15:39:59")
    assert got.verdict == "market_closed" and desk.placed == []
    said = (
        "ORB: an exit alert fired at 15:39:59 came at 15:40:02, after the close, and was not sent. "
        "ORB still holds long NIFTY 24 Nov FUT. NSE F&O closed at 15:40 and opens at 09:15 on Tue "
        "17 Nov. Close it yourself in Positions then: SUDARSHAN does not send this exit later."
    )
    assert got.sentence == said  # the log
    assert desk.told == [(strategy.id, "exit_unsent", said)]  # his Telegram, whole and at once
    assert desk.emitted[-1]["verdict"] == "market_closed"  # his open screens
    state = store.state(strategy.id)
    assert (state.held_symbol, state.held_side, state.last_target) == (NOV, "long", 1)
    assert (state.unsent_target, state.last_fired_s) == (0, int(at(f"{MON} 15:29:59")))
    # the card says it, until something is done
    seen = control.view(
        store.strategy(strategy.id), store, int(desk.clock * 1000), None, desk.held_book
    )
    assert seen["held_symbol"] == NOV and seen["unsent_note"] == (
        "An exit alert came at 15:40 while the market was closed and was not sent. ORB still holds "
        "long NIFTY 24 Nov FUT. Close it yourself in Positions."
    )
    tomorrow = ms("2026-11-17 09:30:00")
    note = control.view(store.strategy(strategy.id), store, tomorrow, None, desk.held_book)[
        "unsent_note"
    ]
    assert note.startswith("An exit alert came at 15:40 on Mon 16 Nov while")
    assert telegram.status_text(store) == (
        "ORB: Active · Sandbox · long NIFTY 24 Nov FUT (an exit alert came while the market was "
        "closed and was not sent: check Positions) · last alert 15:40:02"
    )


def test_the_card_stops_saying_it_once_the_position_is_closed_by_hand(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    alert(store, desk, token, "flat", f"{MON} 15:40:02")
    now_ms = ms("2026-11-17 09:20:00")
    row = store.strategy(strategy.id)
    assert control.view(row, store, now_ms, None, desk.held_book)["unsent_note"]
    desk.positions.clear()  # closed by hand in Positions, as he was told
    assert control.view(row, store, now_ms, None, desk.held_book)["unsent_note"] is None
    desk.books_unreadable = True  # not known: still said
    assert control.view(row, store, now_ms, None, desk.held_book)["unsent_note"]


def test_the_next_alert_puts_it_right_with_no_wait_and_no_gap(store, desk):
    """The chart went flat after the close and long again at the open. It says "before: flat", and
    the last thing applied was long: the refused exit was heard and told, so it is no missing
    alert, and the open is not spent waiting for one."""
    strategy, token = make(store)
    hold(store, desk, token)
    alert(store, desk, token, "flat", f"{MON} 15:40:02")
    desk.clock, desk.slept = at("2026-11-17 09:15:01"), 0.0
    again = strategy_alert("long", desk.clock - 1, before="flat", order_id="L2")
    got = intake.handle(token, again, TV, desk, store)
    assert got.verdict == "no_action" and desk.slept == 0.0
    assert got.sentence == "ORB: already long 65 NIFTY 24 Nov FUT. Nothing to send."
    state = store.state(strategy.id)
    assert (state.unsent_target, state.unsent_ms, state.last_target) == (None, None, 1)
    row = store.strategy(strategy.id)
    assert (
        control.view(row, store, int(desk.clock * 1000), None, desk.held_book)["unsent_note"]
        is None
    )


def test_the_refused_exit_delivered_again_after_the_open_is_a_repeat(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    fired = at(f"{MON} 15:39:59")
    assert alert(store, desk, token, "flat", f"{MON} 15:40:02", fired).verdict == "market_closed"
    assert alert(store, desk, token, "flat", "2026-11-17 09:15:02", fired).verdict == "repeat"
    assert desk.placed == [] and desk.position(NOV, product="NRML") == 65


def test_an_exit_with_nothing_held_says_so_whatever_the_hour(store, desk):
    strategy, token = make(store)
    got = alert(store, desk, token, "flat", f"{MON} 20:00:00")
    assert got.verdict == "no_action" and desk.told == []
    assert got.sentence == "ORB holds no position of its own. Nothing to send."


def test_an_intraday_position_after_the_close_was_closed_before_it(store, desk):
    strategy, token = make(store, product="MIS")
    hold(store, desk, token)
    got = alert(store, desk, token, "flat", f"{MON} 15:40:02")
    assert got.verdict == "market_closed" and reasons(desk) == ["exit_unsent"]
    assert got.sentence == (
        "ORB: an exit alert came while the market was closed and was not sent. NSE F&O closed at "
        "15:40 and opens at 09:15 on Tue 17 Nov. NIFTY 24 Nov FUT was intraday, and intraday "
        "positions are closed before the session ends. Check Positions: if it is still open, "
        "close it there."
    )
    row = store.strategy(strategy.id)
    note = control.view(row, store, int(desk.clock * 1000))["unsent_note"]
    assert note.endswith("If it is still open, close it in Positions.")
    # the day after, the date rule speaks instead (M3), and nothing is left to do
    later = control.view(row, store, ms("2026-11-17 09:20:00"))
    assert (
        later["unsent_note"] is None and "closed at yesterday's session end" in later["held_note"]
    )


def test_a_reversal_while_closed_names_what_is_still_held(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    got = alert(store, desk, token, "short", f"{MON} 18:00:00")
    assert got.verdict == "market_closed" and desk.placed == []
    assert got.sentence == (
        "ORB: a sell alert came while the market was closed and was not sent. The chart says short "
        "and ORB still holds long NIFTY 24 Nov FUT. NSE F&O closed at 15:40 and opens at 09:15 on "
        "Tue 17 Nov. Set the position by hand then: SUDARSHAN does not send this alert later."
    )
    assert reasons(desk) == ["exit_unsent"]


def test_an_options_put_points_short(store, desk):
    """An option strategy's put is held long and is what a short alert buys: a second short alert
    changes nothing, a long one leaves the chart and the position apart."""
    strategy, token = make(store, kind="option", expiry_rule="next", strike_offset="ATM")
    hold(store, desk, token, "short")
    held = store.state(strategy.id).held_symbol
    assert held.endswith("PE")
    same = alert(store, desk, token, "short", f"{MON} 15:40:01")
    assert "already holds long NIFTY 24 Nov 25000 PE" in same.sentence
    assert reasons(desk) == ["market_closed"]
    other = alert(store, desk, token, "long", f"{MON} 15:41:00")
    assert "The chart says long and ORB still holds long NIFTY 24 Nov 25000 PE" in other.sentence
    assert reasons(desk) == ["market_closed", "exit_unsent"] and desk.placed == []


def test_a_scaled_size_that_changed_while_closed_is_said(store, desk):
    scaled = {"size_mode": "scaled", "multiplier": 65, "max_lots": 3, "lots": None}
    strategy, token = make(store, **scaled)
    hold(store, desk, token, size=2)
    got = alert(store, desk, token, "long", f"{MON} 15:40:01", size=1)  # the chart scaled out
    assert got.verdict == "market_closed" and desk.placed == []
    assert "The chart's size may have changed: check it in Positions then." in got.sentence


# ---- who is told, and how often -------------------------------------------------------------------


def test_a_night_of_entries_tells_the_first_and_logs_every_one(store, desk):
    """A chart that trades at night (GIFT NIFTY, a coin) must not wake him with each alert."""
    strategy, token = make(store)
    for n in range(4):
        got = alert(
            store, desk, token, "long" if n % 2 else "short", at(f"{MON} 21:00:00") + 600 * n
        )
        assert got.verdict == "market_closed"
    assert reasons(desk) == ["market_closed"]
    assert desk.told[0][2].endswith("Other entry alerts until it opens are only in the Log.")
    assert [row["verdict"] for row in store.alerts(strategy.id)] == ["market_closed"] * 4
    assert "only in the Log" not in store.alerts(strategy.id)[-1]["sentence"]
    # the next closed time is told again
    assert alert(store, desk, token, "long", "2026-11-17 15:41:00").verdict == "market_closed"
    assert reasons(desk) == ["market_closed"] * 2


def test_an_exit_is_told_even_after_an_entry_was(store, desk):
    """An entry's notice must not swallow the exit's: they are said for different reasons, so the
    one-a-minute rule of the notices never merges them."""
    strategy, token = make(store)
    hold(store, desk, token)
    alert(store, desk, token, "long", f"{MON} 15:40:01")  # the same side: told once a closed time
    alert(store, desk, token, "flat", f"{MON} 15:40:03")
    assert reasons(desk) == ["market_closed", "exit_unsent"]
    alert(store, desk, token, "flat", f"{MON} 15:40:09")  # the same word again: already told
    assert reasons(desk) == ["market_closed", "exit_unsent"]
    back = alert(store, desk, token, "long", f"{MON} 15:41:00")  # the chart is where he is again
    assert reasons(desk)[2:] == ["unsent_over"] and "already holds long" in back.sentence
    row = store.strategy(strategy.id)
    assert (
        control.view(row, store, int(desk.clock * 1000), None, desk.held_book)["unsent_note"]
        is None
    )
    alert(store, desk, token, "flat", f"{MON} 15:42:00")
    assert reasons(desk)[3:] == ["exit_unsent"]
    # the day after, still open: a flat alert that comes before the open is told again
    alert(store, desk, token, "flat", "2026-11-17 16:00:00")
    assert reasons(desk)[4:] == ["exit_unsent"]


def test_the_notices_merge_never_hides_an_exit(store, desk):
    """Through the real one-a-minute notices: an entry and an exit in the same second both go."""
    sent = []
    notices = telegram.Notices(send=sent.append, clock=lambda: 100.0)
    desk.tell = notices.tell
    strategy, token = make(store)
    hold(store, desk, token)
    sent.clear()
    alert(store, desk, token, "long", f"{MON} 15:40:01")
    alert(store, desk, token, "flat", f"{MON} 15:40:01")
    assert len(sent) == 2 and "SUDARSHAN does not send this exit later" in sent[1]


def test_alerts_of_a_closed_market_do_not_use_up_the_day(store, desk):
    strategy, token = make(store, max_alerts_day=2)
    for n in range(5):
        alert(store, desk, token, "long", at(f"{MON} 08:00:00") + 60 * n)
    assert store.state(strategy.id).alerts_on(MON) == 0
    assert alert(store, desk, token, "long", f"{MON} 09:15:00").verdict == "sent"
    assert store.state(strategy.id).alerts_on(MON) == 1


def test_an_exit_at_the_cap_while_closed_leaves_the_strategy_as_it_was(store, desk):
    strategy, token = make(store, max_alerts_day=1)
    hold(store, desk, token)
    assert alert(store, desk, token, "flat", f"{MON} 15:41:00").verdict == "market_closed"
    assert store.strategy(strategy.id).state == m.ACTIVE  # nothing went, so nothing is stopped


@pytest.mark.parametrize("state", [m.EXITS_ONLY, m.STOPPED])
def test_a_stopped_strategys_own_sentence_comes_first(store, desk, state):
    strategy, token = make(store, state=state)
    got = alert(store, desk, token, "long", f"{MON} 20:00:00")
    assert got.verdict == "stopped"


@pytest.mark.parametrize("round_", range(5))
def test_barrier_two_exits_together_while_closed_tell_him_once(store, desk, round_):
    """What was told is read and written holding the strategy's lock, with the alert's row."""
    strategy, token = make(store)
    hold(store, desk, token)
    desk.clock = at(f"{MON} 15:41:00")
    barrier, got = threading.Barrier(2), []

    def one(n):
        barrier.wait(10)
        got.append(alert(store, desk, token, "flat", fired=desk.clock - 1 - n))

    threads = [threading.Thread(target=one, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert [each.verdict for each in got] == ["market_closed"] * 2
    assert reasons(desk) == ["exit_unsent"] and desk.placed == []


# ---- a held note that ended meanwhile, and an earlier alert not on record --------------------------


def test_a_contract_that_expired_is_cleared_and_said_before_the_closed_market(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    got = alert(store, desk, token, "long", "2026-11-28 11:00:00")  # a Saturday, after its expiry
    assert got.verdict == "market_closed"
    assert got.sentence.startswith(
        "NIFTY 24 Nov FUT expired. ORB now holds nothing. ORB: a buy alert"
    )
    assert reasons(desk) == ["expired", "market_closed"]
    assert store.state(strategy.id).held_symbol is None


def test_an_exit_while_an_earlier_alert_is_not_on_record(store, desk):
    """The row of an order whose answer was never written names what may be held: the exit that
    comes while closed says that contract, sends nothing, and the row stays to be settled."""
    strategy, token = make(store)

    def dies(order):
        raise SystemExit("the worker was stopped")

    desk.before_place = dies
    with pytest.raises(SystemExit):
        alert(store, desk, token, "long", f"{MON} 15:30:00")
    desk.before_place, desk.books_unreadable = None, True
    desk.told.clear()
    got = alert(store, desk, token, "flat", f"{MON} 15:41:00")
    assert got.verdict == "market_closed" and "still holds long NIFTY 24 Nov FUT" in got.sentence
    assert desk.placed == [] and "exit_unsent" in reasons(desk)
    assert [row["verdict"] for row in store.alerts(strategy.id)] == ["market_closed", "claimed"]


def test_an_exit_not_confirmed_in_the_session_is_not_an_unsent_one(store, desk):
    strategy, token = make(store)
    hold(store, desk, token)
    desk.script = [NOT_CONFIRMED]
    assert alert(store, desk, token, "flat", f"{MON} 15:35:00").verdict == "not_confirmed"
    state = store.state(strategy.id)
    assert (state.held_symbol, state.unsent_target) == (NOV, None)


# ---- a calendar that cannot be read ---------------------------------------------------------------


def test_with_the_hours_unknown_an_entry_waits_for_him_and_an_exit_goes(store, desk):
    strategy, token = make(store)
    desk.calendar_unread = True
    got = alert(store, desk, token, "long", f"{MON} 10:15:00")
    assert got.verdict == "order_refused" and desk.placed == []
    assert got.sentence == (
        "ORB: the market's hours could not be read, so its buy alert was not sent. Enter by hand "
        "if the market is open and you still want it."
    )
    assert reasons(desk) == ["hours_unread"]
    assert store.state(strategy.id).unsent_target is None  # nothing says the market was closed
    desk.calendar_unread = False
    hold(store, desk, token)
    desk.calendar_unread = True
    turn = alert(store, desk, token, "short", f"{MON} 15:31:00")
    assert (
        turn.verdict == "order_refused" and "ORB still holds long NIFTY 24 Nov FUT" in turn.sentence
    )
    assert alert(store, desk, token, "flat", f"{MON} 15:32:00").verdict == "sent"
    assert desk.position(NOV, product="NRML") == 0
    late = alert(store, desk, token, "long", f"{MON} 15:35:00", f"{MON} 15:33:00")
    assert late.verdict == "late"  # its own reason is known


# ---- Live, and the Check sheet --------------------------------------------------------------------


def test_a_live_strategy_sends_upstox_nothing_while_closed(store, desk, monkeypatch):
    monkeypatch.setenv(flag.ENV, "on")
    desk.guard = "on"
    strategy, token = make(store, mode=m.LIVE)
    hold(store, desk, token)
    for n, position in enumerate(("short", "flat")):
        got = alert(store, desk, token, position, f"{MON} 15:4{n + 1}:00")
        assert got.verdict == "market_closed"
    assert desk.placed == [] and desk.position(NOV, analyze=False, product="NRML") == 65


def test_check_says_what_an_alert_does_in_market_hours_and_that_it_is_closed_now(store, desk):
    """Alerts are set up in the evening and at the weekend: Check must still answer then."""
    strategy, token = make(store)
    desk.clock = at("2026-11-14 11:00:00")  # a Saturday
    body = indicator_alert("long", desk.clock - 1)
    got = intake.check(strategy.id, body, desk, store)
    assert got["verdict"] == "sent" and got["order"]["symbol"] == NOV
    assert got["sentence"] == (
        "Would send an order to the Sandbox to be long 65 NIFTY 24 Nov FUT. NSE F&O is closed "
        "today (Saturday) and opens at 09:15 on Mon 16 Nov. An alert that comes before that is "
        "not sent."
    )
    desk.clock = NOW
    open_now = intake.check(strategy.id, indicator_alert("long", NOW - 1), desk, store)
    assert (
        open_now["sentence"] == "Would send an order to the Sandbox to be long 65 NIFTY 24 Nov FUT."
    )
    assert store.alerts(strategy.id) == [] and desk.told == []


def test_the_words_for_a_closed_exchange():
    day = ms("2026-12-23 09:15:00")
    cases = [
        (hours.Session("NFO", False, day - 1, day, day + 23_400_000, day), "NSE F&O opens at 09:15"),
        (
            hours.Session("BFO", False, day + 23_400_000, day, day + 23_400_000, day + 86_400_000),
            "BSE F&O closed at 15:45 and opens at 09:15 on Thu 24 Dec",
        ),
        (
            hours.Session("NSE", False, day + 2 * 86_400_000, next_open_ms=day + 5 * 86_400_000,
                          holiday="Christmas <b>{x}</b>"),
            "NSE cash is closed today (Christmas b x /b) and opens at 09:15 on Mon 28 Dec",
        ),
        (hours.Session("MCX", False, day + 3 * 86_400_000), "MCX is closed today (Saturday)"),
    ]  # fmt: skip
    for session, said in cases:
        assert words.shut(session) == said
