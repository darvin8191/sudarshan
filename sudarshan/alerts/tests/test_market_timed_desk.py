"""Time alerts (M10.2 type 9) in the service: expiry days from the contract list, the card's line,
the refusals, and one time alert from the fake feed to Telegram and the log, on the test's clock.
"""

from __future__ import annotations

import asyncio
import types
from datetime import date

import pytest
from alerts_fakes import FakeOpenAlgo, ist, wait_until
from market_fakes import FakeFeed, ms
from test_market_desk import closed, heard, opened, refused
from test_market_push import items
from test_market_push import started as pushed
from test_market_runtime import SBIN, Clock, create, record

from sudarshan.alerts.market import clock, days, runtime, sessions, spec
from sudarshan.alerts.market.api import ApiError
from sudarshan.alerts.market.desk import OwnerDesk, _group_fields
from sudarshan.alerts.market.engine import Reason
from sudarshan.alerts.market.push import ALERT_EVENT, STATE_EVENT
from sudarshan.autologin.schedule import TradingCalendar

NIFTY = {"instrument_key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY", "exchange": "NSE_INDEX",
         "tick_size": None}  # fmt: skip
NIFTYIT = {"instrument_key": "NSE_INDEX|Nifty IT", "symbol": "NIFTYIT", "exchange": "NSE_INDEX",
           "tick_size": None}  # fmt: skip
CE08DEC = {"instrument_key": "NSE_FO|40002", "symbol": "NIFTY08DEC2626000CE", "exchange": "NFO",
           "tick_size": "0.05", "expiry": "2026-12-08"}  # fmt: skip


def test_expiry_days_come_from_the_dates_in_the_contract_list(tmp_path):
    from sqlalchemy.orm import Session

    from database.engine_factory import create_db_engine
    from database.symbol import Base, SymToken

    path = tmp_path / "openalgo.db"
    engine = create_db_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine, tables=[SymToken.__table__])
    rows = [("NIFTY23NOV2625900CE", "NFO"), ("NIFTY01DEC2626000PE", "NFO"),
            ("NIFTY29DEC26FUT", "NFO"), ("SENSEX03DEC2682000PE", "BFO"), ("SENSEX24DEC26FUT", "BFO"),
            ("360ONE29DEC26FUT", "NFO"), ("M&M29DEC26FUT", "NFO"), ("VEDL27APR27292.5CE", "NFO"),
            ("SBIN", "NSE"), ("NIFTY", "NSE_INDEX"), ("NIFTYONEDEC", "NFO")]  # fmt: skip
    with Session(engine) as session:
        for symbol, exchange in rows:
            session.add(SymToken(symbol=symbol, brsymbol=symbol, exchange=exchange, token=symbol))
        session.commit()
    engine.dispose()
    assert days.expiry_days(path) == {
        "NIFTY": {20261123, 20261201, 20261229}, "SENSEX": {20261203, 20261224},
        "360ONE": {20261229}, "M&M": {20261229}, "VEDL": {20270427},
    }  # fmt: skip
    empty = tmp_path / "empty.db"
    engine = create_db_engine(f"sqlite:///{empty}")
    Base.metadata.create_all(engine, tables=[SymToken.__table__])
    engine.dispose()
    with pytest.raises(days.MasterUnavailable, match="no futures or options"):
        days.expiry_days(empty)  # read while OpenAlgo's download has emptied it
    with pytest.raises(days.MasterUnavailable):
        days.expiry_days(tmp_path / "missing" / "openalgo.db")


def desk_on(tmp_path, today: date, *, known=True, expiries=None, note=None) -> OwnerDesk:
    """The desk over a stand-in runtime: the market of ``today``, its calendar files, the
    expiry days (``known``: the contract list was read) and a note on alert 1."""
    holidays = tmp_path / "holidays.txt"
    holidays.write_text("2026-11-24\n")
    extra = tmp_path / "extra.txt"
    extra.write_text("2026-11-08 14:05-15:40\n")
    calendar = TradingCalendar(holidays, extra)
    found = sessions.sessions_of(today, trading_day=calendar.is_trading_day(today),
                                 window=calendar.day_window(today))  # fmt: skip
    market = clock.Market(sessions.day_key(today), found, expiry_days=expiries or {})
    runtime = types.SimpleNamespace(market=market, expiry_known=known, days=days.Days(calendar),
                                    note_of=lambda alert_id: note)  # fmt: skip
    return OwnerDesk(runtime)


def time_alert(fields: dict, at: str, days_: str, created: int, **more) -> spec.Alert:
    row = spec.check(fields | {"kind": "time", "params": {"at": at, "days": days_}} | more, created)
    return spec.Alert.of(row | {"id": 1, "version": 1, "status": "active", "updated_at": created})


def test_the_card_says_when_a_time_alert_is_next_sent(tmp_path):
    monday = ms(ist(2026, 11, 23, 10, 0))
    nifty = {"NIFTY": frozenset({20261123, 20261201})}
    office = desk_on(tmp_path, date(2026, 11, 23), expiries=nifty)
    trading = time_alert(NIFTY, "14:45", "trading", monday)
    assert office.check(trading, monday) == {"code": "note", "line": "Next: 14:45",
                                             "real_time": False}  # fmt: skip
    after = ms(ist(2026, 11, 23, 15, 0))  # Tue 24 Nov is a holiday
    assert office.check(trading, after)["line"] == "Next: Wed 14:45"
    expiry = time_alert(NIFTY, "14:45", "expiry", monday)
    assert office.check(expiry, after)["line"] == "Next: 1 Dec 14:45"
    assert desk_on(tmp_path, date(2026, 11, 23), known=False).check(expiry, monday) == {
        "code": "waiting", "real_time": False, "line": "Expiry days not known yet: the contract "
        "list could not be read. It is read again every 5 minutes."}  # fmt: skip
    none = time_alert(NIFTYIT, "14:45", "expiry", monday)
    assert office.check(none, monday) == {  # never sent as it stands: what to change (L3)
        "code": "cannot_send", "real_time": False, "line": "No expiry day for NIFTYIT in the "
        "contract list, so it is never sent. Edit it and pick Trading days."}  # fmt: skip
    # From 7 Dec an expiring index contract stops at 15:30: no 15:35 on its expiry day to wait for.
    contract = time_alert(CE08DEC, "15:35", "expiry", ms(ist(2026, 12, 7, 10, 0)))
    assert desk_on(tmp_path, date(2026, 12, 8)).check(contract, ms(ist(2026, 12, 8, 9, 30))) is None


def test_the_card_says_today_why_a_time_was_not_sent(tmp_path):
    created = ms(ist(2026, 11, 6, 8, 0))
    sunday = date(2026, 11, 8)  # a special day: 14:20 to 15:30 in cash and indices
    at, now = ms(ist(2026, 11, 8, 9, 20)), ms(ist(2026, 11, 8, 9, 20, 5))
    outside = desk_on(tmp_path, sunday, note=(Reason("outside_session", at), now))
    alert = time_alert(NIFTY, "09:20", "trading", created)
    assert outside.check(alert, now)["line"] == (
        "Not sent today: 09:20 is outside today's session (14:20 to 15:30)"
    )
    missed = desk_on(tmp_path, date(2026, 11, 23),
                     note=(Reason("time_missed", ms(ist(2026, 11, 23, 9, 20))),
                           ms(ist(2026, 11, 23, 9, 26))))  # fmt: skip
    assert missed.check(alert, ms(ist(2026, 11, 23, 9, 30)))["line"] == (
        "Not sent at 09:20: market alerts were not running then"
    )
    assert missed.check(alert, ms(ist(2026, 11, 25, 9, 0)))["line"] == "Next: 09:20"  # gone


def test_expiry_days_are_refused_for_an_underlying_with_none_once_the_list_is_read(tmp_path):
    now = ms(ist(2026, 11, 23, 10, 0))
    nifty = {"NIFTY": frozenset({20261123})}
    office = desk_on(tmp_path, date(2026, 11, 23), expiries=nifty)
    draft = spec.check(NIFTYIT | {"kind": "time", "params": {"at": "14:45", "days": "expiry"}}, now)
    with pytest.raises(ApiError) as caught:
        office._expiry_check(draft)
    assert (caught.value.field, caught.value.message) == ("days", (
        "NIFTYIT has no options or futures in the contract list, so it has no expiry days. Pick "
        "trading days."))  # fmt: skip
    unread = desk_on(tmp_path, date(2026, 11, 23), known=False)
    assert unread._expiry_check(draft) is draft  # not refused while the day's read has not come
    nifty_draft = draft | {"symbol": "NIFTY", "instrument_key": NIFTY["instrument_key"]}
    assert office._expiry_check(nifty_draft) is nifty_draft


def test_a_time_alert_is_set_on_one_instrument_not_on_a_list():
    draft = {"name": "Swing", "kind": "time", "params": {"at": "14:45", "days": "trading"}}
    with pytest.raises(ApiError) as caught:
        _group_fields(draft, ms(ist(2026, 11, 23, 10, 0)))
    assert (caught.value.field, caught.value.message) == (
        "kind",
        "A time alert is set on one instrument, not on a list.",
    )


async def moved(rt, feed: FakeFeed, clock_: Clock, moment) -> None:
    """The test's clock at ``moment`` with the feed's health heard then. Health ages on the test's
    clock, so a jump with none heard after it reads as a silent feed: two jumps of 8 s and 7 s
    made a time alert's figures "not shown" in CI (run 46346140818). Sent here, not left to the
    heartbeat (silenced below), so no step depends on the machine's pace."""
    clock_.at = moment
    await feed.send_health()
    await wait_until(lambda: rt._health is not None and rt._health.heard_at == ms(moment))


def test_a_time_alert_goes_from_the_feed_to_telegram_and_the_log(alerts, quick):
    """Claimed in full mode (the day candle), told at 09:20:05 on the 09:19:58 trade with its
    time, recorded with its price and no level; the card then says Thursday."""

    async def scenario():
        clock_ = Clock(ist(2026, 10, 21, 9, 19, 50))
        async with FakeFeed(clock_, beat_s=60) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            create(settings, clock_(), kind="time", params={"at": "09:20", "days": "trading"},
                   note="opening range")  # fmt: skip
            office, rt, task = await opened(settings, feed, clock_)
            assert feed.keys == {SBIN: "full"}
            [card] = (await office.call("state", {"principal": "owner"}))["alerts"]
            assert card["words"]["condition"] == "At 09:20 on trading days"
            assert card["words"]["meta"] == "Once a day · ends 20 Dec"
            assert card["check"]["line"] == "Next: 09:20"
            await heard(rt, feed)
            await moved(rt, feed, clock_, ist(2026, 10, 21, 9, 19, 58))
            candle = {"ts": ms(ist(2026, 10, 21)), "open": 809.0, "high": 815.5, "low": 806.25}
            await feed.tick(SBIN, 812.4, cp=815.0, ohlc=candle, vtt=1000)
            await wait_until(lambda: rt.book._readings.get(SBIN) is not None)
            await moved(rt, feed, clock_, ist(2026, 10, 21, 9, 20, 4))  # not due before 09:20:05
            assert notify.bodies == []
            clock_.advance(1)  # 09:20:05, the feed heard a second before
            await wait_until(lambda: len(notify.bodies) == 1)
            assert notify.messages[0].split("\n")[1] == (
                "Alert: 09:20 SBIN: ₹812.40 at 09:19:58, down 0.32% on the day · today's high "
                "₹815.50, low ₹806.25 (NSE) · Note: opening range"
            )
            await wait_until(lambda: record(settings, "events") != [])
            [event] = record(settings, "events")
            assert (event["value"], event["level"], event["kind"]) == ("₹812.40", "", "time")
            assert event["title"] == "09:20 SBIN"
            [card] = (await office.call("state", {"principal": "owner"}))["alerts"]
            assert card["check"]["line"] == "Next: Thu 09:20" and card["fired_today"] == 1
            await asyncio.sleep(0.1)
            assert len(notify.bodies) == 1  # judged once
            await closed(rt, task)

    asyncio.run(scenario())


def test_the_desk_refuses_expiry_days_through_its_create_op(alerts, quick):
    async def scenario():
        clock_ = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock_) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await opened(settings, feed, clock_)
            rt._expiry = {"NIFTY": frozenset({20261027})}
            rt._rebuild()
            draft = NIFTYIT | {"kind": "time", "params": {"at": "14:45", "days": "expiry"}}
            error = await refused(office.call("create", {"alert": draft}))
            assert error.field == "days" and "Pick trading days." in error.message
            nifty = NIFTY | {"kind": "time", "params": {"at": "14:45", "days": "expiry"}}
            made = await office.call("create", {"alert": nifty})
            assert made["check"]["line"] == "Next: Tue 14:45"
            await closed(rt, task)

    asyncio.run(scenario())


def cards(notify, line: str | None = None) -> list[dict]:
    """The cards the open apps were pushed, oldest first; only those whose line is ``line``."""
    found = [card for data in items(notify, STATE_EVENT) for card in data["alerts"]]
    return [c for c in found if line is None or (c["check"] or {}).get("line") == line]


def test_a_time_alert_card_moves_on_in_the_open_apps_at_its_fire_and_at_midnight(alerts, quick):
    """Review L1: the card's line is pushed the moment it changes, never on a timer. At the 09:20
    fire the card says Thursday at once, its count once (the fire's own push carries the same
    count), and at midnight it says 09:20 again: the page left open never shows a time gone by."""

    async def scenario():
        clock_ = Clock(ist(2026, 10, 21, 9, 19, 50))
        async with FakeFeed(clock_, beat_s=60) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            create(settings, clock_(), kind="time", params={"at": "09:20", "days": "trading"})
            office, rt, task = await pushed(settings, feed, clock_)
            await heard(rt, feed)
            await moved(rt, feed, clock_, ist(2026, 10, 21, 9, 19, 58))
            candle = {"ts": ms(ist(2026, 10, 21)), "open": 809.0, "high": 815.5, "low": 806.25}
            await feed.tick(SBIN, 812.4, cp=815.0, ohlc=candle, vtt=1000)
            await wait_until(lambda: rt.book._readings.get(SBIN) is not None)
            assert cards(notify) == []  # nothing pushed while the card's line stands
            await moved(rt, feed, clock_, ist(2026, 10, 21, 9, 20, 5))
            await wait_until(lambda: cards(notify, "Next: Thu 09:20"))
            [card] = cards(notify, "Next: Thu 09:20")
            assert card == {"id": 1, "version": card["version"], "status": "active",
                            "status_reason": "", "fired_today": 1,
                            "check": {"code": "note", "line": "Next: Thu 09:20",
                                      "real_time": False}}  # fmt: skip
            await wait_until(lambda: items(notify, ALERT_EVENT))
            [fire] = items(notify, ALERT_EVENT)
            assert (fire["title"], fire["fired_today"]) == ("09:20 SBIN", 1)
            await moved(rt, feed, clock_, ist(2026, 10, 22, 0, 0, 1))
            await wait_until(lambda: cards(notify, "Next: 09:20"))
            assert cards(notify, "Next: 09:20")[-1]["fired_today"] == 0  # a new day's count
            await closed(rt, task)

    asyncio.run(scenario())


def test_a_time_alert_card_says_at_once_that_it_was_not_sent(alerts, quick):
    """Review L1: a time that could not be sent within 5 minutes (no price after a start) is said
    on the open apps' card the moment it is decided, not at the page's next read."""

    async def scenario():
        clock_ = Clock(ist(2026, 10, 21, 9, 19, 50))
        async with FakeFeed(clock_, beat_s=60) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            create(settings, clock_(), kind="time", params={"at": "09:20", "days": "trading"})
            office, rt, task = await pushed(settings, feed, clock_)
            await moved(rt, feed, clock_, ist(2026, 10, 21, 9, 25, 6))
            said = "Not sent at 09:20: it could not be sent within 5 minutes of its time"
            await wait_until(lambda: cards(notify, said))
            assert cards(notify, said)[-1]["fired_today"] == 0
            assert items(notify, ALERT_EVENT) == []
            await closed(rt, task)

    asyncio.run(scenario())


def test_an_expiry_day_time_alert_card_moves_on_when_the_contract_list_is_read(
    alerts, quick, monkeypatch
):
    """The expiry days come with the contract list's read: the card's "not known yet" line turns
    into the next expiry day at that read, in the open apps too."""

    async def scenario():
        clock_ = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock_) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            create(settings, clock_(), **NIFTY, kind="time",
                   params={"at": "14:45", "days": "expiry"})  # fmt: skip
            office, rt, task = await pushed(settings, feed, clock_)
            [card] = (await office.call("state", {"principal": "owner"}))["alerts"]
            assert card["check"]["line"].startswith("Expiry days not known yet")
            monkeypatch.setattr(runtime, "fno_stocks", lambda _db: frozenset())
            monkeypatch.setattr(runtime, "expiry_days",
                                lambda _db: {"NIFTY": frozenset({20261027})})  # fmt: skip
            await rt._load_master(date(2026, 10, 21), True)
            await wait_until(lambda: cards(notify, "Next: Tue 14:45"))
            await closed(rt, task)

    asyncio.run(scenario())
