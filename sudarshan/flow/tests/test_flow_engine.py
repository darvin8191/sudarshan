"""The engine: the instruments of the day and their roll, sessions, continuity, what is written and
what a page is pushed (D17). No socket, no thread: pictures are handed in on a clock the test holds."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from flow_ring import WEDNESDAY, at, picture

from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.flow import contract as c
from sudarshan.flow.engine import Engine
from sudarshan.flow.master import Instrument
from sudarshan.flow.store import Kept

TUESDAY = date(2026, 12, 29)  # the expiry
NEAR = Instrument("NSE_FO|101", "NIFTY29DEC26FUT", "NFO", "future", "NIFTY", "2026-12-29", 65, 10,
                  "NIFTY")  # fmt: skip
NEXT = Instrument("NSE_FO|201", "NIFTY27JAN27FUT", "NFO", "future", "NIFTY", "2027-01-27", 65, 10,
                  "NIFTY")  # fmt: skip
SHARE = Instrument("NSE_EQ|INE000A01002", "SBIN", "NSE", "share", "INVENTED BANK", None, 1, 5)
CALL = Instrument(
    "NSE_FO|301", "NIFTY29DEC2625000CE", "NFO", "option", "NIFTY", "2026-12-29", 65, 5
)
LIVE = {"started_at": "a", "connected_since": "1", "subscriptions_live": True}


class Clock:
    def __init__(self, now: int):
        self.now = now

    def __call__(self) -> int:
        return self.now


@pytest.fixture
def made(tmp_path):
    holidays, extra = tmp_path / "holidays.txt", tmp_path / "extra.txt"
    holidays.write_text("2026-12-25  # invented\n")
    extra.write_text("2026-12-26 14:05-15:45  # an invented special session\n")
    clock = Clock(at("10:00"))
    return Engine(TradingCalendar(holidays, extra), clock=clock), clock


def start(
    engine: Engine, day: date = WEDNESDAY, found: dict | None = None, kept: dict | None = None
):
    engine.set_day(day, found or {"NIFTY": NEAR, "BANKNIFTY": None}, kept or {})
    engine.on_health(LIVE)


def test_an_instrument_trades_in_its_own_session(made):
    engine, _ = made
    span = lambda i, day: tuple(engine._span(i, day))  # noqa: E731
    assert span(NEAR, WEDNESDAY) == (at("09:15"), at("15:45"))
    assert span(SHARE, WEDNESDAY) == (at("09:15"), at("15:30"))
    # an index contract stops at 15:30 on its expiry day; the next month's goes on
    assert span(NEAR, TUESDAY) == (at("09:15", TUESDAY), at("15:30", TUESDAY))
    assert span(NEXT, TUESDAY) == (at("09:15", TUESDAY), at("15:45", TUESDAY))
    assert engine._span(NEAR, date(2026, 12, 25)) is None, "a holiday"
    special = date(2026, 12, 26)  # a Saturday with a session of its own: 15 minutes after its start
    assert span(NEAR, special) == (at("14:20", special), at("15:45", special))
    assert span(SHARE, special) == (at("14:20", special), at("15:30", special))


def test_the_state_says_what_the_clock_and_the_feed_say(made):
    engine, clock = made
    engine.set_day(WEDNESDAY, {"NIFTY": NEAR, "BANKNIFTY": None}, {})
    state = lambda ident="NIFTY": engine.standing(ident)["state"]  # noqa: E731
    assert state("BANKNIFTY") == c.UNKNOWN
    assert state() == c.NO_FEED  # nothing heard yet
    engine.on_health(LIVE)
    assert state() == c.WAITING
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_000))
    assert state() == c.COUNTING
    engine.on_claims(refused=True)
    assert state() == c.REFUSED
    engine.on_claims(refused=False)
    clock.now = at("09:14:59")
    assert state() == c.BEFORE
    clock.now = at("15:45")
    said = engine.standing("NIFTY")
    assert said["state"] == c.CLOSED and said["next_ms"] == at("09:15", date(2026, 12, 24))
    assert said["session"] == {"start_ms": at("09:15"), "end_ms": at("15:45")}
    # on the evening of its expiry a contract has no next session; the day after it is expired
    clock.now = at("16:00", TUESDAY)
    start(engine, TUESDAY)
    assert engine.standing("NIFTY")["state"] == c.CLOSED
    assert engine.standing("NIFTY")["next_ms"] is None
    engine.added = [(CALL.symbol, CALL.exchange)]
    start(engine, date(2026, 12, 30), {"NIFTY": NEXT, "BANKNIFTY": None, CALL.id: CALL})
    assert state(CALL.id) == c.EXPIRED and engine.keys() == [NEXT.key]


def test_the_near_future_rolls_and_each_day_keeps_the_contract_it_was(made):
    engine, clock = made
    start(engine)
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_000))
    engine.on_picture(NEAR.key, picture(clock.now + 400, 25_000.0, 1_065))
    assert engine.days_of("NIFTY") == [20261223]
    wednesday_after = date(2026, 12, 30)
    clock.now = at("10:00", wednesday_after)
    engine.kept[20261229] = [NEAR]
    engine.set_day(wednesday_after, {"NIFTY": NEXT, "BANKNIFTY": None}, {})
    assert engine.keys_changed.is_set() and engine.keys() == [NEXT.key]
    assert engine.track_of("NIFTY").bars == [] and engine.track_of("NIFTY").count.vtt is None
    engine.on_picture(NEXT.key, picture(clock.now, 25_100.0, 9_000))
    assert engine.days_of("NIFTY") == [20261230, 20261229, 20261223]
    assert engine.instrument_on("NIFTY", 20261229) == NEAR
    assert engine.instrument_on("NIFTY", 20261230) == NEXT
    assert engine.instrument_on("NFO:NIFTY29DEC26FUT", 20261229) == NEAR
    assert engine.instrument_on("BANKNIFTY", 20261229) is None


def test_ten_trading_days_before_today_are_kept(made):
    engine, _ = made
    engine.day = WEDNESDAY  # 9 to 22 December: ten weekdays
    assert engine.oldest_kept() == 20261209
    engine.day = date(2026, 12, 28)  # the 25th was a holiday, the 26th a special session
    assert engine.oldest_kept() == 20261214


def test_a_feed_that_was_cut_off_makes_a_gap_and_a_quiet_one_does_not(made):
    engine, clock = made
    start(engine)
    track = engine.track_of("NIFTY")
    say = lambda **over: engine.on_health({**LIVE, **over})  # noqa: E731

    def one(volume: int, price: float = 25_000.0) -> None:
        clock.now += 1_000
        engine.on_picture(NEAR.key, picture(clock.now, price, volume))

    one(1_000)
    say()  # the same socket: nothing is cut
    one(1_065)
    assert track.gaps == [] and track.count.bar.buy == 65
    say(subscriptions_live=False, connected_since=None)
    assert engine.standing("NIFTY")["state"] == c.NO_FEED
    say(connected_since="2", subscriptions_live=False)
    one(9_000)
    say(connected_since="2")
    one(9_065)
    assert [gap.volume for gap in track.gaps] == [7_935] and track.count.bar.buy == 130
    say(connected_since="3")  # it dropped and came back between two of its own reports
    one(9_500)
    assert [gap.volume for gap in track.gaps] == [7_935, 435]
    engine.keys_changed.clear()
    say(connected_since="3", started_at="b")  # the feed itself started again: claim again
    assert engine.keys_changed.is_set()
    one(9_600)
    assert len(track.gaps) == 3
    clock.now += 15_001  # it says nothing any more
    engine.beat()
    assert not engine.live
    say(connected_since="3", started_at="b")
    one(9_700)
    assert len(track.gaps) == 4


def test_the_picture_that_stands_starts_a_count_and_never_goes_back(made):
    engine, clock = made
    start(engine)
    count = engine.track_of("NIFTY").count
    stands = picture(at("09:59"), 25_000.0, 1_000)
    engine.on_picture(NEAR.key, stands, standing=True)
    assert count.vtt == 1_000 and count.since_ms == at("09:59")
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_065, quantity=65))
    engine.on_picture(NEAR.key, stands, standing=True)
    assert count.vtt == 1_065 and count.at == clock.now
    engine.on_picture("NSE_FO|999", stands)  # not ours


def test_a_restart_with_nothing_new_since_is_no_gap(made):
    engine, clock = made
    start(engine)
    last = picture(clock.now, 25_000.0, 1_000)
    engine.on_picture(NEAR.key, last)
    mark = engine.track_of("NIFTY").count.mark()

    def again() -> Engine:
        other = Engine(engine.calendar, clock=clock)
        other.set_day(WEDNESDAY, {"NIFTY": NEAR, "BANKNIFTY": None},
                      {NEAR.key: Kept(20261223, NEAR, None, mark, (), None, ())})  # fmt: skip
        other.on_health(LIVE)
        return other

    later = picture(clock.now + 60_000, 25_000.0, 1_065)
    same = again()
    same.on_picture(NEAR.key, last, standing=True)
    same.on_picture(NEAR.key, later)
    assert same.track_of("NIFTY").gaps == [] and same.track_of("NIFTY").count.bar.buy == 65
    # with the feed not connected the picture that stands proves nothing
    blind = again()
    blind.on_health({**LIVE, "subscriptions_live": False})
    blind.on_picture(NEAR.key, last, standing=True)
    blind.on_picture(NEAR.key, later)
    assert [gap.why for gap in blind.track_of("NIFTY").gaps] == [c.RESTART]
    # one let go and taken back the same day was not down: it was not in the list
    back = again()
    back.set_day(WEDNESDAY, {"NIFTY": None, "BANKNIFTY": None}, {})
    back.set_day(WEDNESDAY, {"NIFTY": NEAR, "BANKNIFTY": None},
                 {NEAR.key: Kept(20261223, NEAR, None, mark, (), None, ())})  # fmt: skip
    back.on_picture(NEAR.key, later)
    assert [gap.why for gap in back.track_of("NIFTY").gaps] == [c.LET_GO]


def test_what_is_written_adds_up_and_is_let_go_only_when_it_is_written(made):
    engine, clock = made
    start(engine)
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_000))
    assert engine.dirty.is_set()
    ((track, first),) = engine.writes()
    assert first.mark.vtt == 1_000 and first.closed == () and first.forming is None
    engine.written([(track, first)])
    assert engine.writes() == []
    engine.dirty.clear()
    engine.on_picture(NEAR.key, picture(clock.now + 1_000, 25_000.0, 1_065))
    assert not engine.dirty.is_set(), "a minute that forms is not written at every picture"
    engine.on_picture(NEAR.key, picture(clock.now + 61_000, 25_000.0, 1_130))
    assert engine.dirty.is_set()
    ((_, second),) = engine.writes()
    volumes = [sum(bar.volume for bar in second.closed), second.forming.volume]
    assert volumes == [65, 65] and second.mark.vtt == second.mark.before + sum(volumes)
    assert engine.writes()[0][1].closed == second.closed, "not written yet: handed out again"
    engine.on_picture(NEAR.key, picture(clock.now + 62_000, 25_000.0, 1_195))
    assert second.forming.volume == 65, "what is being written does not move"
    engine.written([(track, second)])
    ((_, third),) = engine.writes()
    assert third.closed == () and third.forming.volume == 130


def test_a_mark_that_moves_with_no_minute_closed_is_written_once_a_minute(made):
    engine, clock = made
    start(engine)
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_000))
    engine.written(engine.writes())
    engine.dirty.clear()
    clock.now += 30_000
    engine.on_health(LIVE)
    engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, 1_000, traded=at("09:59")))
    engine.beat()
    assert not engine.dirty.is_set()
    clock.now += 30_000
    engine.on_health(LIVE)
    engine.beat()
    assert engine.dirty.is_set()


def test_a_page_gets_each_closed_minute_once_and_only_while_it_holds_the_instrument(made):
    engine, clock = made
    start(engine)
    begin = clock.now

    def one(second: int, volume: int) -> None:
        clock.now = begin + second * 1_000
        engine.on_health(LIVE)
        engine.on_picture(NEAR.key, picture(clock.now, 25_000.0, volume))
        engine.beat()

    one(0, 1_000)
    one(1, 1_065)
    one(61, 1_130)
    assert not engine.changed.is_set(), "nobody looks: nothing is made"
    engine.hold("phone-1234", "NIFTY")
    one(62, 1_195)
    assert engine.changed.is_set()
    (update,) = engine.updates()
    assert (
        update["id"] == "NIFTY" and update["prev"] == begin // 1000 and update["last"] == 25_000.0
    )
    assert update["bars"] == [[begin // 1000 + 60, 25_000.0, 25_000.0, 25_000.0, 25_000.0, 0,
                               [[5000, 0, 130]]]]  # fmt: skip
    assert update["forming"] == begin // 1000 + 60 and update["state"] == c.COUNTING
    assert engine.updates() == [], "nothing moved since"
    clock.now += 28_000
    engine.hold("phone-1234", "NIFTY")
    clock.now += 28_000
    engine.hold("phone-1234", "NIFTY")  # it asks again well before its hold ends
    one(121, 1_260)
    (update,) = engine.updates()
    assert [bar[0] - begin // 1000 for bar in update["bars"]] == [60, 120]
    one(122, 1_325)
    (update,) = engine.updates()
    assert [bar[0] - begin // 1000 for bar in update["bars"]] == [120]
    assert update["prev"] == begin // 1000 + 60
    # the page went away without a word: its hold ends by itself
    one(122 + c.LEASE_S, 1_390)
    assert engine.held() == []
    engine.changed.clear()
    one(123 + c.LEASE_S, 1_455)
    assert not engine.changed.is_set()


def test_the_clock_alone_changes_what_a_held_page_is_told(made):
    engine, clock = made
    start(engine)
    engine.hold("phone-1234", "NIFTY")
    engine.beat()
    assert [each["state"] for each in engine.updates()] == [c.WAITING]
    clock.now = at("15:45")
    engine.on_health(LIVE)
    engine.hold("phone-1234", "NIFTY")
    engine.beat()
    assert [each["state"] for each in engine.updates()] == [c.CLOSED]


def test_ten_pages_at_most_the_one_that_ends_first_gives_way(made):
    engine, clock = made
    start(engine)
    for number in range(c.MAX_SCREENS + 1):
        clock.now += 10
        engine.hold(f"screen-{number:04d}", "NIFTY")
    assert len(engine.leases) == c.MAX_SCREENS and "screen-0000" not in engine.leases
    engine.hold("screen-0001", None)
    assert "screen-0001" not in engine.leases


def test_a_contract_in_the_list_that_becomes_the_near_future_is_counted_once(made):
    engine, clock = made
    engine.added = [(NEXT.symbol, NEXT.exchange), (SHARE.symbol, SHARE.exchange)]
    plain = NEXT._replace(near=None)
    day = date(2026, 12, 30)
    clock.now = at("10:00", day)
    start(engine, day, {"NIFTY": NEXT, "BANKNIFTY": None, plain.id: plain, SHARE.id: SHARE})
    assert engine.keys() == sorted([NEXT.key, SHARE.key])
    assert engine.track_of("NIFTY") is engine.track_of(plain.id)
    assert engine.track_of("NIFTY").instrument.near == "NIFTY"


def test_events_are_plain_flags(made):
    """Nothing in the engine waits: it can be driven without a running loop."""
    assert isinstance(made[0].changed, asyncio.Event) and not made[0].changed.is_set()
