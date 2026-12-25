"""Open interest, IV and delta alerts (M10.2 types 5 to 7) in the engine: what is refused when
saved, what the Book judges and when, the base kept across a restart (market.db step 3), and the
feed mode a key is claimed in."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from sudarshan.alerts.config import ConfigError
from sudarshan.alerts.market import clock, config, desk, figures, migrations, sessions, spec
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.engine import State, resume
from sudarshan.alerts.market.store import DB_FILENAME, MarketStore
from sudarshan.autologin.schedule import IST

DAY = date(2026, 12, 8)
BEFORE = date(2026, 12, 7)


def at(hour: int, minute: int, second: int = 0, day: date = DAY) -> int:
    moment = datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=IST)
    return int(moment.timestamp() * 1000)


T0 = at(10, 0)
SET = at(9, 0)
OPTION = {"instrument_key": "NSE_FO|45450", "symbol": "NIFTY15DEC2626000CE", "exchange": "NFO",
          "tick_size": "0.05", "expiry": "2026-12-15"}  # fmt: skip
PUT = OPTION | {"instrument_key": "NSE_FO|45451", "symbol": "NIFTY15DEC2626000PE"}
FUTURE = {"instrument_key": "NSE_FO|52001", "symbol": "RELIANCE29DEC26FUT", "exchange": "NFO",
          "tick_size": "0.1", "expiry": "2026-12-29"}  # fmt: skip
SHARE = {"instrument_key": "NSE_EQ|INE062A01020", "symbol": "SBIN", "exchange": "NSE",
         "tick_size": "0.05"}  # fmt: skip
INDEX = {"instrument_key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY", "exchange": "NSE_INDEX"}
OI_UP = {"what": "change", "direction": "up", "percent": "10"}
LONG = {"what": "long_buildup", "percent": "5"}


def checked(instrument, kind, params, unit="percent", **fields):
    return spec.check(instrument | {"kind": kind, "params": params} | fields, SET, iv_unit=unit)


def alert(instrument, kind, params, id_=1, unit="percent", **fields) -> spec.Alert:
    row = checked(instrument, kind, params, unit, **fields)
    return spec.Alert.of(row | {"id": id_, "version": 1, "status": "active"})


def market(now: int, day: date = DAY, previous: date = BEFORE) -> clock.Market:
    found = {s: sessions.session(s, day, trading_day=True) for s in sessions.SEGMENTS}
    return clock.Market(sessions.day_key(day), found, sessions.day_key(previous),
                        feed=clock.Feed("connected", True, now))  # fmt: skip


def frame(key: str, now: int, **more) -> dict:
    return {"key": key, "ts_recv": now} | more


def feed(book: Book, key: str, now: int, day: date = DAY, previous: date = BEFORE, **more):
    return book.on_tick(frame(key, now, **more), now, market(now, day, previous))


def refusal(instrument, kind, params, unit="percent", **fields) -> tuple[str, str]:
    with pytest.raises(spec.SpecError) as caught:
        checked(instrument, kind, params, unit, **fields)
    return caught.value.field, caught.value.message


# ---- saved or refused ----------------------------------------------------------------------


def test_defaults_and_what_is_stored():
    oi = checked(FUTURE, "oi", OI_UP)
    assert oi["params"] == OI_UP | {"contract": "future"}
    assert (oi["frequency"], oi["candle_min"]) == ("per_candle", 0)  # once a session
    option = checked(OPTION, "oi", LONG)
    assert option["params"] == {"what": "long_buildup", "direction": "up", "percent": "5",
                                "contract": "option"}  # fmt: skip
    iv = checked(OPTION, "iv", {"op": "crosses_above", "level": "18.55"})
    assert iv["params"] == {"op": "crosses_above", "level": "18.6"} and iv["frequency"] == "once"
    delta = checked(PUT, "greek", {"op": "at_or_above", "level": "0.3"})
    assert delta["params"] == {"greek": "delta", "op": "at_or_above", "level": "0.30"}
    assert delta["frequency"] == "once"


@pytest.mark.parametrize("instrument", [SHARE, INDEX])
def test_a_share_or_an_index_has_none_of_the_three(instrument):
    assert refusal(instrument, "oi", OI_UP) == ("instrument", spec.NOT_A_CONTRACT)
    level = {"op": "crosses_above", "level": "18.5"}
    assert refusal(instrument, "iv", level) == ("instrument", spec.NOT_AN_OPTION)
    level = {"op": "crosses_above", "level": "0.3"}
    assert refusal(instrument, "greek", level) == ("instrument", spec.NOT_AN_OPTION)


def test_a_future_has_open_interest_but_no_iv_or_delta():
    assert checked(FUTURE, "oi", LONG)["kind"] == "oi"
    assert refusal(FUTURE, "iv", {"op": "crosses", "level": "20"})[1] == spec.NOT_AN_OPTION
    assert refusal(FUTURE, "greek", {"op": "crosses", "level": "0.5"})[1] == spec.NOT_AN_OPTION


def test_an_iv_alert_is_refused_until_the_unit_is_set():
    level = {"op": "crosses_above", "level": "18.5"}
    assert refusal(OPTION, "iv", level, unit=None) == ("kind", spec.IV_UNIT_NEEDED)
    assert refusal(OPTION, "iv", level, unit="points") == ("kind", spec.IV_UNIT_NEEDED)
    assert checked(OPTION, "iv", level, unit="fraction")["kind"] == "iv"
    # open interest and delta need no unit
    assert checked(OPTION, "oi", OI_UP, unit=None)["kind"] == "oi"
    assert checked(OPTION, "greek", {"op": "crosses", "level": "0.4"}, unit=None)["kind"] == "greek"


@pytest.mark.parametrize("kind, params", [
    ("oi", OI_UP), ("iv", {"op": "crosses", "level": "20"}),
    ("greek", {"op": "crosses", "level": "0.5"})])  # fmt: skip
def test_at_candle_close_is_refused_for_all_three(kind, params):
    field, words = refusal(OPTION, kind, params, frequency="at_close", candle_min=5)
    assert field == "frequency" and "'At candle close' is not available" in words


def test_levels_out_of_range_are_refused_in_words():
    assert refusal(OPTION, "iv", {"op": "crosses", "level": "0.5"}) == (
        "level", "Enter the IV level, from 1 to 300.")  # fmt: skip
    assert refusal(OPTION, "iv", {"op": "crosses", "level": "301"})[0] == "level"
    assert refusal(OPTION, "greek", {"op": "crosses", "level": "0.04"}) == (
        "level", "Enter the Delta level, from 0.05 to 0.95 (a put's -0.30 is typed 0.30).")  # fmt: skip
    assert refusal(OPTION, "greek", {"op": "crosses", "level": "-0.3"})[0] == "level"
    assert refusal(OPTION, "greek", {"op": "crosses", "level": "0.96"})[0] == "level"
    assert refusal(OPTION, "oi", OI_UP | {"percent": "0"})[0] == "percent"
    assert (
        refusal(OPTION, "oi", {"what": "change", "direction": "down", "percent": "100"})[0]
        == "percent"
    )
    assert refusal(OPTION, "oi", {"what": "change", "percent": "5"})[0] == "direction"
    assert refusal(OPTION, "oi", {"what": "squeeze", "percent": "5"})[0] == "what"
    assert refusal(OPTION, "iv", {"op": "above", "level": "20"})[0] == "op"


def test_every_time_on_a_standing_check_keeps_the_one_minute_floor():
    assert refusal(OPTION, "oi", OI_UP, frequency="every_time")[0] == "cooldown_s"
    assert checked(OPTION, "oi", OI_UP, frequency="every_time", cooldown_s=60)["cooldown_s"] == 60
    standing = {"op": "at_or_above", "level": "0.30"}
    assert refusal(OPTION, "greek", standing, frequency="every_time")[0] == "cooldown_s"


def test_the_feed_mode_follows_the_contract():
    assert alert(OPTION, "oi", OI_UP).cond.feed == "option_greeks"
    assert alert(FUTURE, "oi", OI_UP).cond.feed == "full"  # a future's Greeks mode is not relied on
    assert alert(OPTION, "iv", {"op": "crosses", "level": "20"}).cond.feed == "option_greeks"
    assert alert(OPTION, "greek", {"op": "crosses", "level": "0.5"}).cond.feed == "option_greeks"


# ---- open interest -------------------------------------------------------------------------


def test_a_long_build_up_needs_the_price_above_the_close():
    """Open interest up 6% with the price under the previous close is not a long build-up; it
    fires on the first frame with the price above it. A rule that ignored the price side fires
    on the first."""
    book, key = Book(), FUTURE["instrument_key"]
    book.put(alert(FUTURE, "oi", LONG))
    first = feed(book, key, T0, oi=1_000_000, ltp=1500.0, cp=1523.8)
    assert first.check == clock.OK and first.outcomes == ()
    below = feed(book, key, T0 + 60_000, oi=1_060_000, ltp=1510.0, cp=1523.8)
    assert below.outcomes == ()
    above = feed(book, key, T0 + 120_000, oi=1_060_000, ltp=1542.1, cp=1523.8)
    fire = above.outcomes[0].fire
    assert (fire.value, fire.level, fire.direction) == (1_060_000, 1_050_000, 1)
    assert (fire.base, fire.price) == (1_000_000, 154210)
    assert fire.figure == ("first", T0, 152380) and fire.trade_time == T0 + 120_000
    again = feed(book, key, T0 + 180_000, oi=1_070_000, ltp=1543.0, cp=1523.8)
    assert again.outcomes == ()  # once a session


def test_a_build_up_waits_for_the_previous_close():
    book, key = Book(), FUTURE["instrument_key"]
    book.put(alert(FUTURE, "oi", LONG))
    out = feed(book, key, T0, oi=1_000_000, ltp=1500.0)
    assert out.outcomes[0].note.code == "waiting_close" and book.waiting(1) == "waiting_close"


def test_a_build_up_keeps_its_first_figure_while_it_waits_for_the_close():
    """Review L7: the base was worked out and thrown away while the close was missing, so the
    "first figure" became the one of the frame that brought the close."""
    book, key = Book(), FUTURE["instrument_key"]
    book.put(alert(FUTURE, "oi", LONG))
    feed(book, key, T0, oi=1_000_000, ltp=1500.0)
    assert book.waiting(1) == "waiting_close"
    assert book.state(1).derived == figures.Base(20261208, 1_000_000, T0, "first")
    feed(book, key, T0 + 60_000, oi=1_040_000, ltp=1530.0)  # still no close
    fire = feed(book, key, T0 + 120_000, oi=1_060_000, ltp=1542.1, cp=1523.8).outcomes[0].fire
    assert (fire.base, fire.level) == (1_000_000, 1_050_000)
    assert fire.figure == ("first", T0, 152380)


def test_open_interest_change_counts_from_the_first_figure_on_day_one():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", OI_UP))
    assert feed(book, key, T0, ltp=112.4).outcomes[0].note.code == figures.WAITING_OI
    assert feed(book, key, T0 + 1000, oi=0, ltp=112.4).outcomes == ()  # 0 is "not sent"
    assert feed(book, key, T0 + 2000, oi=1_290_000, ltp=112.4).outcomes == ()
    assert book.waiting(1) is None
    assert book.state(1).derived == figures.Base(20261208, 1_290_000, T0 + 2000, "first")
    assert feed(book, key, T0 + 3000, oi=1_418_999, ltp=112.4).outcomes == ()
    fire = feed(book, key, T0 + 4000, oi=1_420_000, ltp=112.4).outcomes[0].fire
    assert (fire.value, fire.level, fire.base) == (1_420_000, 1_419_000, 1_290_000)
    assert fire.figure == ("first", T0 + 2000, None) and fire.price == 11240


def test_a_fall_and_either_way():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", {"what": "change", "direction": "either", "percent": "10"}))
    feed(book, key, T0, oi=1000)
    fire = feed(book, key, T0 + 1000, oi=900).outcomes[0].fire
    assert (fire.direction, fire.level) == (-1, 900)


def test_figures_are_judged_inside_the_contracts_session_only():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", OI_UP))
    early = at(9, 10)
    assert feed(book, key, early, oi=1000).check == clock.OUTSIDE_HOURS
    late = at(15, 45, 1)
    assert feed(book, key, late, oi=5000).check == clock.OUTSIDE_HOURS
    assert book.state(1) == State()


def test_the_next_session_counts_from_yesterdays_last_figure_seen_near_the_close():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", OI_UP))
    monday = (BEFORE, date(2026, 12, 4))
    feed(book, key, at(10, 0, day=BEFORE), *monday, oi=1_000_000)
    feed(book, key, at(15, 44, day=BEFORE), *monday, oi=1_050_000)  # no 10%: nothing fired
    out = feed(book, key, at(9, 15, 3), oi=1_060_000)
    assert out.outcomes == ()
    assert book.state(1).derived == figures.Base(20261208, 1_050_000, at(15, 44, day=BEFORE),
                                                 "close")  # fmt: skip
    fire = feed(book, key, at(9, 20), oi=1_155_000).outcomes[0].fire
    assert fire.base == 1_050_000 and fire.figure[:2] == ("close", at(15, 44, day=BEFORE))


def test_a_last_figure_an_hour_before_the_close_is_not_a_close():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", OI_UP))
    feed(book, key, at(14, 40, day=BEFORE), BEFORE, date(2026, 12, 4), oi=1_050_000)
    feed(book, key, at(9, 15, 3), oi=1_060_000)
    assert book.state(1).derived == figures.Base(20261208, 1_060_000, at(9, 15, 3), "first")


def test_a_resume_keeps_the_sessions_base():
    book, key = Book(), OPTION["instrument_key"]
    book.put(alert(OPTION, "oi", OI_UP))
    feed(book, key, T0, oi=1000)
    kept = resume(book.state(1))
    assert kept.derived == figures.Base(20261208, 1000, T0, "first") and kept.ref is None
    assert resume(State(20261208, 1, 5, T0, derived=(20261208, 1, 2, 3, 4))).derived is None


# ---- the base across a restart (market.db step 3) ------------------------------------------


@pytest.fixture
def path(tmp_path):
    return tmp_path / "state" / DB_FILENAME


def raw(path, sql: str):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


def test_a_restart_inside_the_session_keeps_the_base(path):
    """Without the column the base is lost at a restart, and the change would count from the
    first figure after it: 1,400 against 1,400 instead of against 1,000."""
    store = MarketStore(path)
    row = store.create("owner", checked(OPTION, "oi", OI_UP), SET)
    live = spec.Alert.of(row)
    book, key = Book(), OPTION["instrument_key"]
    book.put(live)
    feed(book, key, T0, oi=1000)
    feed(book, key, T0 + 1000, oi=1050)
    store.save_states("owner", book.changed(), T0 + 1000)
    store.close()
    again = MarketStore(path)
    saved = again.states("owner")[row["id"]]
    assert saved.derived == figures.Base(20261208, 1000, T0, "first") and saved.ref == 1050
    fresh = Book()
    fresh.put(spec.Alert.of(again.alert("owner", row["id"])), saved)
    fire = feed(fresh, key, T0 + 600_000, oi=1400).outcomes[0].fire
    assert (fire.base, fire.level, fire.figure[:2]) == (1000, 1100, ("first", T0))
    again.close()


def test_step_3_on_an_empty_file_twice_and_on_a_populated_copy_forced_back(path):
    first = MarketStore(path)
    assert first.applied == [number for number, _ in migrations.STEPS]
    info = {r[1]: r for r in raw(path, "PRAGMA table_info(alert_state)")}
    assert info["base"][2] == "TEXT" and info["base"][3] == 0  # nullable, no default
    first.close()
    second = MarketStore(path)
    assert second.applied == []
    price = second.create("owner", spec.check(SHARE | {"kind": "price", "params": {
        "op": "crosses_above", "level": "100"}}, SET), SET)  # fmt: skip
    oi = second.create("owner", checked(OPTION, "oi", OI_UP), SET)
    second.save_states("owner", {
        price["id"]: (1, State(20261208, -1, 9995, T0)),
        oi["id"]: (1, State(20261208, 0, 1050, T0, derived=figures.Base(20261208, 1000, T0, "first"))),
    }, T0)  # fmt: skip
    second.close()
    # force the file back to what step 2 left: no base column, version 2
    raw(path, "ALTER TABLE alert_state DROP COLUMN base")
    raw(path, "PRAGMA user_version = 2")
    third = MarketStore(path)
    assert third.applied == [number for number, _ in migrations.STEPS if number >= 3]
    states = third.states("owner")
    assert states[price["id"]] == State(20261208, -1, 9995, T0)  # every row kept
    assert states[oi["id"]] == State(20261208, 0, 1050, T0)  # no base: the next figure sets one
    assert len(third.alerts("owner")) == 2
    third.save_states("owner", {oi["id"]: (1, State(20261208, 0, 1050, T0, derived=figures.Base(
        20261208, 1000, T0, "close")))}, T0)  # fmt: skip
    third.close()
    raw(path, "PRAGMA user_version = 2")  # forced back with the column already there
    fourth = MarketStore(path)
    assert fourth.applied == third.applied
    assert fourth.states("owner")[oi["id"]].derived == figures.Base(20261208, 1000, T0, "close")
    fourth.close()
    fifth = MarketStore(path)
    assert fifth.applied == []
    fifth.close()


def test_a_base_this_release_cannot_read_is_no_base(path):
    store = MarketStore(path)
    row = store.create("owner", checked(OPTION, "oi", OI_UP), SET)
    store.save_states("owner", {row["id"]: (1, State(20261208, 0, 1050, T0))}, T0)
    raw(path, "UPDATE alert_state SET base = '[1, \"x\"]'")
    assert store.states("owner")[row["id"]] == State(20261208, 0, 1050, T0)
    store.close()


# ---- IV and delta --------------------------------------------------------------------------


@pytest.mark.parametrize("unit, low, high", [("fraction", 0.184, 0.185), ("percent", 18.4, 18.5)])
def test_iv_is_judged_in_the_unit_that_is_set(unit, low, high):
    book, key = Book(unit), OPTION["instrument_key"]
    book.put(alert(OPTION, "iv", {"op": "crosses_above", "level": "18.5"}, unit=unit))
    assert feed(book, key, T0, iv=low, ltp=112.4).outcomes == ()
    assert book.state(1).ref == 1840
    none = feed(book, key, T0 + 1000, iv=0, ltp=112.4).outcomes  # a 0 changes nothing
    assert [(o.fire, o.note.code) for o in none] == [(None, figures.WAITING_IV)]
    assert book.state(1).ref == 1840 and book.state(1).seen_at == T0
    out = feed(book, key, T0 + 2000, iv=high, ltp=112.4).outcomes[0]
    assert (out.fire.value, out.fire.level, out.status) == (1850, 1850, "stopped")
    assert book.waiting(1) is None


def test_an_iv_alert_whose_unit_was_taken_away_is_not_judged():
    book, key = Book(None), OPTION["instrument_key"]
    book.put(alert(OPTION, "iv", {"op": "at_or_above", "level": "18.5"}))
    out = feed(book, key, T0, iv=0.5)
    assert out.outcomes[0].note.code == figures.IV_UNIT_UNSET and out.outcomes[0].fire is None


def test_a_puts_delta_is_judged_without_its_sign():
    book, key = Book(), PUT["instrument_key"]
    book.put(alert(PUT, "greek", {"op": "crosses_above", "level": "0.30"}))
    assert feed(book, key, T0, ltp=98.0).outcomes[0].note.code == figures.WAITING_GREEKS
    assert feed(book, key, T0 + 1000, greeks={"delta": -0.29}).outcomes == ()
    junk = feed(book, key, T0 + 2000, greeks={"delta": float("nan")}).outcomes
    assert [(o.fire, o.note.code) for o in junk] == [(None, figures.WAITING_GREEKS)]
    assert book.state(1).ref == 2900
    fire = feed(book, key, T0 + 3000, greeks={"delta": -0.31}, ltp=98.15).outcomes[0].fire
    assert (fire.value, fire.level, fire.direction) == (3100, 3000, 1)


def test_a_new_alert_takes_its_side_from_a_current_frame_without_firing():
    book, key = Book(), PUT["instrument_key"]
    book.put(alert(PUT, "greek", {"op": "crosses_below", "level": "0.30"}))
    assert book.seed(1, frame(key, T0, greeks={"delta": -0.35}), market(T0)) is True
    assert book.state(1).side == 1 and book.state(1).ref == 3500
    assert feed(book, key, T0 + 1000, greeks={"delta": -0.29}).outcomes[0].fire.direction == -1
    assert book.seed(1, frame(key, T0), market(T0)) is False


# ---- the claim -----------------------------------------------------------------------------


def price(instrument, id_, **params) -> spec.Alert:
    row = spec.check(instrument | {"kind": "price", "params": {
        "op": "crosses_above", "level": "100"} | params}, SET)  # fmt: skip
    return spec.Alert.of(row | {"id": id_, "version": 1, "status": "active"})


@pytest.mark.parametrize("order", [(1, 2), (2, 1)])
def test_a_key_is_claimed_in_the_highest_mode_whatever_the_order(order):
    """The old rule kept the mode of the alert it read last unless one was full: a price alert
    read after a delta alert claimed ltpc, and the delta never came."""
    made = {1: price(OPTION, 1), 2: alert(OPTION, "greek", {"op": "crosses", "level": "0.5"}, 2)}
    book = Book()
    for id_ in order:
        book.put(made[id_])
    book._active = {id_: made[id_] for id_ in order}  # the order the claim reads them in
    assert book.modes() == {OPTION["instrument_key"]: "option_greeks"}
    book.put(price(OPTION, 3, source="bid"))
    assert book.modes() == {OPTION["instrument_key"]: "full"}


def test_a_cas_key_is_still_claimed_in_full():
    book = Book()
    book.put(price(SHARE, 1))
    assert book.modes() == {SHARE["instrument_key"]: "ltpc"}
    assert book.modes(full=frozenset({SHARE["instrument_key"]})) == {
        SHARE["instrument_key"]: "full"
    }


# ---- the setting ---------------------------------------------------------------------------


def test_the_iv_unit_setting():
    assert (
        config.iv_unit_of({}) is None and config.iv_unit_of({"SUDARSHAN_FEED_IV_UNIT": " "}) is None
    )
    assert config.iv_unit_of({"SUDARSHAN_FEED_IV_UNIT": "Fraction"}) == "fraction"
    assert (
        config.MarketSettings.from_env({"SUDARSHAN_FEED_IV_UNIT": "percent"}).iv_unit == "percent"
    )
    assert config.MarketSettings.from_env({}).iv_unit is None
    with pytest.raises(ConfigError) as caught:
        config.iv_unit_of({"SUDARSHAN_FEED_IV_UNIT": "pct"})
    assert str(caught.value) == "SUDARSHAN_FEED_IV_UNIT must be fraction or percent, or left out"


def test_the_page_is_told_whether_iv_alerts_can_be_set():
    assert desk._iv_state(None) == {"ready": False, "unit": None, "reason": spec.IV_UNIT_NEEDED}
    assert desk._iv_state("percent") == {"ready": True, "unit": "percent", "reason": ""}
    with pytest.raises(Exception) as caught:
        desk._checked(OPTION | {"kind": "iv", "params": {"op": "crosses", "level": "20"}}, SET)
    assert caught.value.message == spec.IV_UNIT_NEEDED
