"""Volume spike alerts (M10.2 type 4, kind volume) in the engine: what is saved or refused, what
the Book judges and when (the gate, the sessions, a pause), the warm-up and the waiting words,
and the lines the owner reads."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from sudarshan.alerts.market import clock, sessions, spec, volume, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.engine import Obs, State, judge, step
from sudarshan.autologin.schedule import IST

DAY = date(2026, 12, 8)
BEFORE = date(2026, 12, 7)


def at(hour: int, minute: int, second: int = 0, day: date = DAY) -> int:
    moment = datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=IST)
    return int(moment.timestamp() * 1000)


SET = at(9, 0)
SHARE = {"instrument_key": "NSE_EQ|INE155A01022", "symbol": "TATAMOTORS", "exchange": "NSE",
         "tick_size": "0.05"}  # fmt: skip
FUTURE = {"instrument_key": "NSE_FO|52001", "symbol": "RELIANCE29DEC26FUT", "exchange": "NFO",
          "tick_size": "0.1", "expiry": "2026-12-29"}  # fmt: skip
OPTION = {"instrument_key": "NSE_FO|45450", "symbol": "NIFTY15DEC2626000CE", "exchange": "NFO",
          "tick_size": "0.05", "expiry": "2026-12-15"}  # fmt: skip
INDEX = {"instrument_key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY", "exchange": "NSE_INDEX"}
WINDOW = {"way": "window"}
DAILY = {"way": "day"}
KEY = SHARE["instrument_key"]


def checked(instrument, params, **fields):
    return spec.check(instrument | {"kind": "volume", "params": params} | fields, SET)


def alert(instrument, params, id_=1, **fields) -> spec.Alert:
    row = checked(instrument, params, **fields)
    return spec.Alert.of(row | {"id": id_, "version": 1, "status": "active"})


def market(now: int, day: date = DAY, pauses=()) -> clock.Market:
    found = {s: sessions.session(s, day, trading_day=True) for s in sessions.SEGMENTS}
    return clock.Market(sessions.day_key(day), found, sessions.day_key(BEFORE),
                        feed=clock.Feed("connected", True, now), pauses=tuple(pauses))  # fmt: skip


def feed(book: Book, key: str, now: int, vtt, day: date = DAY, pauses=()):
    frame = {"key": key, "ts_recv": now, "vtt": vtt, "ltp": 100.0}
    return book.on_tick(frame, now, market(now, day, pauses))


def steady(book: Book, key: str, start: tuple[int, int], minutes: int, first: int = 0,
           pauses=()) -> int:  # fmt: skip
    """1,000 a minute, one frame at second 59 of each minute; returns the last day volume."""
    told, vol = [], first
    for n in range(minutes):
        vol += 1000
        result = feed(book, key, at(*start, 59) + n * 60_000, vol, pauses=pauses)
        told += [out for out in result.outcomes if out.fire is not None]
    assert not told
    return vol


def refusal(instrument, params, **fields) -> tuple[str, str]:
    with pytest.raises(spec.SpecError) as caught:
        checked(instrument, params, **fields)
    return caught.value.field, caught.value.message


def card(book: Book, alert_id: int = 1, now: int = SET) -> str | None:
    reason = book.waiting_reason(alert_id, now)
    return None if reason is None else words.note_words(reason)


# ---- saved or refused ----------------------------------------------------------------------


def test_the_defaults_of_both_ways():
    window = checked(SHARE, {})
    assert window["params"] == {"way": "window", "window": 5, "times": "3", "floor": 0}
    assert (window["frequency"], window["cooldown_s"], window["candle_min"]) == (
        "every_time", 900, None)  # fmt: skip
    day = checked(SHARE, DAILY)
    assert day["params"] == {"way": "day", "days": 20, "times": "1.5"}
    assert (day["frequency"], day["candle_min"], day["cooldown_s"]) == ("per_candle", 0, 0)


@pytest.mark.parametrize("params", [{"way": "window", "times": "3"}, {"way": "day", "times": "2"}])
def test_an_index_is_refused_in_words_and_a_contract_or_a_stock_is_not(params):
    assert refusal(INDEX, params) == ("kind", "An index has no traded volume. Use its future.")
    for instrument in (SHARE, FUTURE, OPTION):
        assert checked(instrument, params)["kind"] == "volume"


def test_what_is_refused():
    assert refusal(SHARE, {"way": "window", "times": "3", "window": 10})[0] == "window"
    assert refusal(SHARE, {"way": "window", "times": "1"})[0] == "times"
    assert refusal(SHARE, {"way": "window", "times": "abc"})[0] == "times"
    assert refusal(SHARE, {"way": "window", "times": "3", "floor": -1})[0] == "floor"
    assert refusal(SHARE, {"way": "window", "times": "3", "floor": 1.5})[0] == "floor"
    assert refusal(SHARE, {"way": "other", "times": "3"})[0] == "way"
    assert refusal(SHARE, {"way": "day", "times": "2", "days": 3})[0] == "days"
    field, message = refusal(SHARE, {"way": "window", "times": "3"}, frequency="at_close")
    assert field == "frequency" and message.startswith("Volume is not a trade in a candle")
    field, message = refusal(SHARE, {"way": "day", "times": "2"}, frequency="every_time")
    assert (field, message) == ("frequency", spec.VOLUME_DAY.frequency_words)
    assert checked(SHARE, {"way": "day", "times": "2"}, frequency="once")["frequency"] == "once"


def test_a_window_the_session_cannot_warm_up_is_refused_with_the_reason():
    """An hour's window needs seven hours behind it; NSE trades for 6 h 15 min."""
    field, message = refusal(SHARE, {"way": "window", "times": "3", "window": 60})
    assert field == "window"
    assert message == (
        "A 60-minute window needs 7 h of trading before it can be checked, and this market "
        "trades for 6 h 15 min a day. Pick a shorter window."
    )
    assert checked(SHARE, {"way": "window", "times": "3", "window": 30})["params"]["window"] == 30


def test_the_card_words():
    assert words.condition(alert(SHARE, {"way": "window", "times": "3"})) == (
        "Volume in 5 minutes 3 times the usual"
    )
    floor = alert(SHARE, {"way": "window", "times": "2.5", "window": 1, "floor": 50000})
    assert words.condition(floor) == "Volume in 1 minute 2.5 times the usual, at least 50,000"
    assert words.condition(alert(SHARE, {"way": "day", "times": "1.5"})) == (
        "Day's volume 1.5 times the 20-day average"
    )
    assert words.meta(alert(SHARE, WINDOW | {"times": "3"}), DAY).startswith(
        "Every time · wait 15 min"
    )
    assert words.meta(alert(SHARE, DAILY | {"times": "2"}), DAY).startswith("Once a day")


def test_it_is_claimed_in_full_mode():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    assert book.modes() == {KEY: "full"}


# ---- the engine: reaches ---------------------------------------------------------------------


def test_reaches_fires_on_the_first_value_at_the_edge_and_again_only_from_below():
    one = alert(SHARE, WINDOW | {"times": "3"}, cooldown_s=0)
    state, fires = State(), []
    for n, value in enumerate([150, 160, 90, 99, 100, 100, 40, 300]):
        out = step(one, state, Obs(value, at(10, 0, n), 20261208, 100, 100), at(10, 0, n))
        state = out.state
        fires.append(out.fire is not None)
    assert fires == [True, False, False, False, True, False, False, True]


def test_a_crossing_would_only_seed_on_the_first_value():
    """What 'reaches' is not: the same first value judged as a crossing does not fire."""
    one = alert(SHARE, WINDOW | {"times": "3"})
    obs = Obs(150, at(10, 0), 20261208, 100, 100)
    assert judge(one, State(20261208), obs, obs.at).fire is not None
    seeded = State(20261208, side=1)  # as a crossing leaves it after its first value
    assert judge(one, seeded, obs, obs.at).fire is None


# ---- the window way in the Book --------------------------------------------------------------


def test_the_owners_vector_warms_up_until_0950_and_fires_at_095020():
    book = Book()
    one = alert(SHARE, WINDOW | {"times": "3"})
    book.put(one)
    first = feed(book, KEY, at(9, 15, 59), 1000)
    assert [out.note.code for out in first.outcomes] == [volume.WARMING]
    assert card(book) == "Warming up until 09:50"
    vol = steady(book, KEY, (9, 16), 34, first=1000)
    assert vol == 35_000 and card(book) == "Warming up until 09:50"
    quiet = feed(book, KEY, at(9, 50, 0), 35_000)
    assert quiet.outcomes == () and card(book) is None  # judged: 4,000 against 5,000
    result = feed(book, KEY, at(9, 50, 20), 47_000)
    (out,) = result.outcomes
    fire = out.fire
    assert (fire.value, fire.level, fire.base, fire.figure) == (
        16_000,
        15_000,
        5_000,
        ("window", 5),
    )
    assert words.line(one, fire, DAY) == (
        "Alert: TATAMOTORS volume spike: 16,000 in the last 5 minutes, 3.2 times the usual 5,000 "
        "(NSE)"
    )
    assert words.amounts(one, fire) == ("16,000", "15,000")
    assert out.status is None  # every time: it stays Active


def test_the_telegram_line_in_indian_grouping():
    one = alert(SHARE, WINDOW | {"times": "3"})
    book = Book()
    book.put(one)
    feed(book, KEY, at(9, 15, 59), 11_980)
    for n in range(1, 35):
        feed(book, KEY, at(9, 15, 59) + n * 60_000, 11_980 * (n + 1))
    feed(book, KEY, at(9, 50, 0), 11_980 * 35)
    (out,) = feed(book, KEY, at(9, 50, 30), 11_980 * 31 + 245_600).outcomes
    assert words.line(one, out.fire, DAY) == (
        "Alert: TATAMOTORS volume spike: 2,45,600 in the last 5 minutes, 4.1 times the usual "
        "59,900 (NSE)"
    )
    title, detail = words.describe(one, out.fire, DAY)
    assert (title, detail) == (
        "TATAMOTORS volume spike",
        "2,45,600 in the last 5 minutes, 4.1 times the usual 59,900",
    )


def test_it_waits_15_minutes_between_alerts_and_fires_again_after_falling_back():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    steady(book, KEY, (9, 15), 35)
    assert feed(book, KEY, at(9, 50, 20), 47_000).outcomes[0].fire.n == 1
    assert feed(book, KEY, at(9, 50, 40), 60_000).outcomes == ()  # still above: no new reach
    vol = 60_000
    for n in range(14):  # 09:51 to 10:04, 1,000 a minute: the burst leaves the window
        vol += 1000
        assert feed(book, KEY, at(9, 51, 59) + n * 60_000, vol).outcomes == ()
    # 10:05:10, inside the wait of 15 minutes (it ends at 10:05:20): a reach is used up
    assert feed(book, KEY, at(10, 5, 10), vol + 200_000).outcomes == ()
    vol += 200_000
    for n in range(10):  # the second burst leaves the window too
        vol += 1000
        feed(book, KEY, at(10, 5, 59) + n * 60_000, vol)
    (again,) = feed(book, KEY, at(10, 16, 5), vol + 900_000).outcomes
    assert again.fire.n == 2


def test_a_service_started_again_at_1100_warms_up_until_1135_and_does_not_fire():
    book = Book()  # a new Book: nothing kept from before the restart
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    feed(book, KEY, at(11, 0, 20), 105_000)
    assert card(book) == "Warming up until 11:35"
    steady(book, KEY, (11, 1), 18, first=105_000)
    burst = feed(book, KEY, at(11, 20, 10), 900_000)
    assert burst.outcomes == () and card(book) == "Warming up until 11:35"


def test_frames_before_the_open_are_neither_judged_nor_kept():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    early = feed(book, KEY, at(9, 8), 80_000)
    assert early.check == clock.OUTSIDE_HOURS and card(book) is None
    feed(book, KEY, at(9, 15, 59), 81_000)
    assert card(book) == "Warming up until 09:50"  # from 09:15, not from the 09:08 frame
    steady(book, KEY, (9, 16), 34, first=81_000)
    (out,) = feed(book, KEY, at(9, 50, 20), 127_000).outcomes
    assert (out.fire.value, out.fire.base) == (16_000, 5_000)  # the auction's 80,000 in neither


def test_a_pause_in_checking_starts_the_warm_up_again_and_marks_no_fire():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    steady(book, KEY, (9, 15), 20)
    pause = (clock.Pause(at(9, 35, 5), at(9, 36, 30), "feed"),)
    feed(book, KEY, at(9, 36, 40), 400_000, pauses=pause)  # what traded inside it is not a spike
    assert card(book) == "Warming up until 10:11"
    vol = steady(book, KEY, (9, 37), 34, first=400_000, pauses=pause)
    feed(book, KEY, at(10, 11, 0), vol, pauses=pause)
    (out,) = feed(book, KEY, at(10, 11, 20), vol + 12_000, pauses=pause).outcomes
    assert out.fire.value == 16_000 and out.fire.found_later is None


def test_too_late_in_the_session_says_so():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    feed(book, KEY, at(15, 0, 10), 900_000)
    assert card(book) == (
        "Too little of today's session is left to work out the usual volume. It checks again on "
        "the next trading day"
    )


def test_no_day_volume_in_the_frame_waits_in_words():
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    feed(book, KEY, at(9, 20), 0)
    assert card(book) == "Waiting for the day's volume from Upstox"


def test_a_contract_is_judged_until_1545_and_a_stock_until_1530():
    """7 Dec 2026 on: F&O closes at 15:45."""
    book = Book()
    book.put(alert(FUTURE, DAILY | {"times": "2"}, id_=1))
    book.put(alert(SHARE, DAILY | {"times": "2"}, id_=2))
    today = sessions.day_key(DAY)
    book.set_daily(FUTURE["instrument_key"], today, [100] * 20)
    book.set_daily(KEY, today, [100] * 20)
    assert feed(book, KEY, at(15, 30, 20), 500).check == clock.OUTSIDE_HOURS
    assert feed(book, FUTURE["instrument_key"], at(15, 45, 4), 500).check == clock.OUTSIDE_HOURS
    (out,) = feed(book, FUTURE["instrument_key"], at(15, 44, 30), 500).outcomes
    assert out.fire is not None


# ---- the day way in the Book -----------------------------------------------------------------


def test_the_day_way_waits_for_the_average_then_fires_once_a_day():
    book = Book()
    one = alert(SHARE, DAILY | {"times": "1.5"})
    book.put(one)
    today = sessions.day_key(DAY)
    assert feed(book, KEY, at(10, 0), 9_000_000).outcomes[0].note.code == volume.WAITING_AVERAGE
    assert card(book) == "Waiting for the 20-day average"
    assert not book.daily(KEY, today)
    book.set_daily(KEY, today, [3_100_000] * 20)
    assert book.daily(KEY, today)
    assert feed(book, KEY, at(10, 1), 4_649_999).outcomes == () and card(book) is None
    (out,) = feed(book, KEY, at(10, 2), 4_650_000).outcomes
    assert words.line(one, out.fire, DAY) == (
        "Alert: TATAMOTORS volume spike: day's volume 46,50,000, 1.5 times the 20-day average "
        "31,00,000 (NSE)"
    )
    assert feed(book, KEY, at(10, 3), 9_000_000).outcomes == ()  # once a day
    assert feed(book, KEY, at(14, 3), 19_000_000).outcomes == ()


def test_yesterdays_average_is_not_todays():
    book = Book()
    book.put(alert(SHARE, DAILY | {"times": "1.5"}))
    book.set_daily(KEY, sessions.day_key(BEFORE), [100] * 20)
    feed(book, KEY, at(10, 0), 9_000_000)
    assert card(book) == "Waiting for the 20-day average"


def test_a_short_history_says_its_real_count_or_that_there_is_none():
    book = Book()
    one = alert(SHARE, DAILY | {"times": "1.5"})
    book.put(one)
    today = sessions.day_key(DAY)
    book.set_daily(KEY, today, [100, 100, 100])
    feed(book, KEY, at(10, 0), 9_000)
    assert card(book).startswith("Fewer than 5 earlier sessions with volume")
    book.set_daily(KEY, today, [100] * 12)
    (out,) = feed(book, KEY, at(10, 1), 9_000).outcomes
    assert "90 times the 12-day average 100" in words.line(one, out.fire, DAY)


def test_a_day_volume_already_past_the_edge_when_the_alert_is_set_fires_at_once():
    book = Book()
    book.put(alert(SHARE, DAILY | {"times": "1.5"}))
    book.set_daily(KEY, sessions.day_key(DAY), [100] * 20)
    assert feed(book, KEY, at(13, 0), 400).outcomes[0].fire is not None


def test_the_day_way_seen_after_a_pause_is_marked():
    book = Book()
    one = alert(SHARE, DAILY | {"times": "1.5"})
    book.put(one)
    book.set_daily(KEY, sessions.day_key(DAY), [100] * 20)
    feed(book, KEY, at(10, 0), 100)
    pause = (clock.Pause(at(10, 1), at(10, 5), "service"),)
    (out,) = feed(book, KEY, at(10, 5, 10), 200, pauses=pause).outcomes
    assert out.fire.found_later == (at(10, 1), at(10, 5))
    assert words.line(one, out.fire, DAY).endswith(
        "(NSE) (seen after a pause in market alerts, 10:01 to 10:05)"
    )


def test_the_rule_would_be_wrong_with_whole_minutes_back():
    """Fails if the window started W whole minutes back: V would be 17,000 with the edge at
    15,000 either way, so the case that tells them apart is a burst of exactly 15,000 spread
    over 09:45 and 09:50: the rule counts only what traded from 09:46:00."""
    book = Book()
    book.put(alert(SHARE, WINDOW | {"times": "3"}))
    vol = steady(book, KEY, (9, 15), 30)  # 30,000 by 09:44:59
    feed(book, KEY, at(9, 45, 30), vol + 9_000)  # inside 09:45: outside the window at 09:50
    vol = steady(book, KEY, (9, 46), 4, first=vol + 9_000)
    feed(book, KEY, at(9, 50, 0), vol)
    result = feed(book, KEY, at(9, 50, 20), vol + 8_000)
    # from 09:46:00: 4,000 + 8,000 = 12,000; usual (30,000 + 9,000 - 1,000) / 6 = 6,333.3
    assert result.outcomes == ()
    assert Decimal(12_000) < Decimal(38_000) / 6 * 3
