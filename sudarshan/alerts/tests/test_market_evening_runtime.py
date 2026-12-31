"""An alert on MCX or currency at run time (M10.2) against a fake feed and a fake OpenAlgo /notify: told
in the evening as in the day; a silence of prices is no pause there and a dead socket is; a level
crossed while the services restarted is judged on the first price after; an NSE holiday's evening; the
order alerts' window; and nothing of it while no such alert is held. The clock is the test's own."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
from datetime import date, datetime

import pytest
from alerts_fakes import API_KEY, OWNER, FakeOpenAlgo, ist, wait_until
from market_fakes import FakeFeed, ms

from sudarshan.alerts.market import clock as clocks
from sudarshan.alerts.market import spec
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.desk import OwnerDesk
from sudarshan.alerts.market.runtime import MarketRuntime
from sudarshan.alerts.market.store import MarketStore
from sudarshan.alerts.outbox import Pacer
from sudarshan.alerts.owner import Owner
from sudarshan.alerts.window import AlertWindow
from sudarshan.autologin.schedule import TradingCalendar, parse_window
from sudarshan.feed.markets import MarketDays

GOLD, SBIN = "MCX_FO|466583", "NSE_EQ|INE062A01020"
FUTURE = {"instrument_key": GOLD, "symbol": "GOLD05FEB27FUT", "exchange": "MCX", "tick_size": "1",
          "expiry": "2027-02-05"}  # fmt: skip
SHARE = {"instrument_key": SBIN, "symbol": "SBIN", "exchange": "NSE", "tick_size": "0.05"}
DOLLAR = {"instrument_key": "NCD_FO|1", "symbol": "USDINR27JAN27FUT", "exchange": "CDS",
          "tick_size": "0.0025", "expiry": "2027-01-27"}  # fmt: skip
MINT = {"instrument_key": "MCX_FO|2", "symbol": "MENTHAOIL29JAN27FUT", "exchange": "MCX",
        "tick_size": "0.1", "expiry": "2027-01-29"}  # fmt: skip
EURO = {"instrument_key": "NCD_FO|3", "symbol": "EURUSD27JAN27FUT", "exchange": "CDS",
        "tick_size": "0.0001", "expiry": "2027-01-27"}  # fmt: skip
SHUT = {"NSE_EQ": "NORMAL_CLOSE", "NSE_FO": "NORMAL_CLOSE", "MCX_FO": "NORMAL_OPEN"}
CHRISTMAS = {"data": [{
    "date": "2026-12-25", "closed_exchanges": ["NSE", "CDS"], "open_exchanges": [
        {"exchange": "MCX", "start_time": ms(ist(2026, 12, 25, 17)),
         "end_time": ms(ist(2026, 12, 25, 23, 55))}]}]}  # fmt: skip


class Clock:
    def __init__(self, at: datetime):
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class Evening:
    """The runtime started at a moment, with one alert (or more) saved before it."""

    def __init__(self, tmp_path, alerts, at: datetime, *instruments, calendar=CHRISTMAS, **fields):
        self.tmp, self.make, self.clock = tmp_path, alerts, Clock(at)
        self.instruments, self.calendar = instruments or (FUTURE,), calendar
        self.fields = {"frequency": "every_time"} | fields

    async def __aenter__(self) -> Evening:
        self.stack = contextlib.AsyncExitStack()
        self.feed = await self.stack.enter_async_context(FakeFeed(self.clock))
        self.notify = await self.stack.enter_async_context(FakeOpenAlgo())
        self.feed.health |= {
            "market_status": dict(SHUT),
            "other_markets": {"last_frame_age_s": 0.4},
        }
        self.settings = self.make(self.notify)
        (self.tmp / "nse_holidays.txt").write_text("2026-12-25\n")
        if self.calendar is not None:
            nse = TradingCalendar(self.tmp / "nse_holidays.txt")
            MarketDays(self.tmp / "days.json", nse).keep(
                self.calendar, None, self.clock().date(), 1.0
            )
        store = MarketStore(self.settings.state_dir / "market.db")
        for instrument in self.instruments:
            level = {GOLD: "131000", SBIN: "800"}.get(instrument["instrument_key"], "84.2575")
            draft = {
                "kind": "price",
                "params": {"op": "crosses_above", "level": level},
            } | self.fields
            store.create(
                "owner", spec.check(instrument | draft, ms(self.clock())), ms(self.clock())
            )
        store.close()
        await self.start()
        return self

    async def start(self) -> None:
        config = MarketSettings.from_env({
            "SUDARSHAN_MARKET_ALERTS": "on", "SUDARSHAN_ALERTS_FEED_URL": self.feed.url,
            "SUDARSHAN_ALERTS_FEED_ZMQ": self.feed.endpoint,
            "SUDARSHAN_ALERTS_MARKET_DAYS_FILE": str(self.tmp / "days.json")})  # fmt: skip
        self.rt = MarketRuntime(self.settings, config, owner_reader=lambda: Owner(OWNER, API_KEY),
                                pacer=Pacer(), clock=self.clock)  # fmt: skip
        self.task = asyncio.create_task(self.rt.run())
        await wait_until(lambda: self.rt.state == "running" and self.rt._health is not None)
        for instrument in self.instruments:
            await wait_until(lambda key=instrument["instrument_key"]: self.feed.follows(key))

    async def stop(self) -> None:
        self.rt.stop("test")
        await asyncio.wait_for(self.task, 10)

    async def __aexit__(self, *exc) -> None:
        try:
            await self.stop()
        finally:
            await self.stack.aclose()

    @property
    def told(self) -> str:
        return "\n".join(self.notify.messages)

    async def trade(self, price: float, at: datetime, key: str = GOLD, **fields) -> None:
        judged = self.rt.stats["frames"]
        self.clock.at = fields.pop("recv", at)
        await wait_until(lambda: self.rt._health.heard_at == ms(self.clock.at))  # health as fresh
        await self.feed.tick(key, price, ltt=at, **fields)
        await wait_until(lambda: self.rt.stats["frames"] == judged + 1)


def test_a_crossing_at_22_40_is_told_at_once_whatever_the_night_hours(tmp_path, alerts, quick):
    """Night hours hold TRINETRA's notes that can wait, never an alert the owner set."""

    def at_night(notify):
        return dataclasses.replace(alerts(notify), night_hours=(22 * 60 + 30, 7 * 60))

    async def scenario():
        async with Evening(tmp_path, at_night, ist(2026, 12, 30, 22, 39)) as e:
            await e.trade(130_990.0, ist(2026, 12, 30, 22, 39, 1))
            await e.trade(131_005.0, ist(2026, 12, 30, 22, 40), ltq=2)
            await wait_until(lambda: len(e.notify.bodies) == 1)
            assert ("Alert: GOLD 5 FEB 2027 FUT crossed above ₹1,31,000.00: now ₹1,31,005.00 (MCX)"
                    in e.told)  # fmt: skip
            line = OwnerDesk(e.rt).engine_line(ms(e.clock()))
            assert line["code"] == clocks.OK and line["real_time"] is True

    asyncio.run(scenario())


def test_a_thin_contracts_silence_is_no_pause_and_a_dead_socket_is(tmp_path, alerts, quick):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 20)) as e:
            rt, health = e.rt, e.feed.health
            health["last_message_age_s"] = 600.0  # no price for ten minutes; pings still come
            health["other_markets"] = {"last_frame_age_s": 15.0}
            await wait_until(lambda: rt._health.message_age_s == 600.0)
            await asyncio.sleep(0.1)
            assert rt.down_since is None and rt._open is None
            health["other_markets"] = {"last_frame_age_s": 70.0}  # nothing of any kind
            await wait_until(lambda: rt._open is not None)
            assert rt.down_since == ms(e.clock()) - 70_000
            await wait_until(lambda: len(e.notify.bodies) == 1)  # over a minute: said on Telegram
            assert (
                "Market alerts paused since 19:58:50 IST: the price feed is reconnecting." in e.told
            )

    asyncio.run(scenario())


def test_a_drop_in_the_evening_is_dated_back_to_the_last_sign_of_life(tmp_path, alerts, quick):
    """The feed finds a dead link up to 40 s late; a crossing in those seconds was not seen either."""

    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 20)) as e:
            e.feed.health |= {"state": "backoff", "subscriptions_live": False,
                              "other_markets": {"last_frame_age_s": 38.0}}  # fmt: skip
            await wait_until(lambda: e.rt._open is not None)
            assert e.rt.down_since == ms(e.clock()) - 38_000

    asyncio.run(scenario())


def test_the_feeds_evening_rest_is_no_pause_of_the_first_alert_set_there(tmp_path, alerts, quick):
    """E82: the feed rests once NSE's day is over. The first alert on MCX, set hours later, was told as
    "Market alerts paused 19:16:28 to 19:29:54", a time in which there was nothing to check."""

    async def scenario():
        set_at = ist(2026, 12, 30, 19, 29, 53)
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 19, 16), SHARE) as e:
            e.feed.health |= {"state": "closed", "subscriptions_live": False}
            await wait_until(lambda: e.rt._down_since is not None)
            rested = e.rt._down_since
            e.clock.at = set_at
            draft = FUTURE | {"kind": "price", "params": {"op": "at_or_above", "level": "124000"}}
            await OwnerDesk(e.rt).call("create", {"alert": draft})
            await wait_until(lambda: e.rt._open is not None)  # the feed is not back yet
            assert e.rt._down_since == rested and e.rt._open[1] == ms(set_at)
            e.clock.at = ist(2026, 12, 30, 19, 29, 55)
            e.feed.health |= {"state": "connected", "subscriptions_live": True}
            await wait_until(lambda: e.rt._open is None and e.feed.follows(GOLD))
            await e.trade(124_060.0, ist(2026, 12, 30, 19, 29, 56))
            await wait_until(lambda: "now ₹1,24,060.00" in e.told)
            assert "paused" not in e.told

    asyncio.run(scenario())


def test_a_feed_that_stays_away_from_an_evenings_first_alert_is_told_from_that_alert_on(
    tmp_path, alerts, quick
):
    async def scenario():
        set_at = ist(2026, 12, 30, 19, 30)
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 19, 16), SHARE) as e:
            e.feed.health |= {"state": "closed", "subscriptions_live": False}
            await wait_until(lambda: e.rt._down_since is not None)
            e.clock.at = set_at
            draft = FUTURE | {"kind": "price", "params": {"op": "at_or_above", "level": "124000"}}
            await OwnerDesk(e.rt).call("create", {"alert": draft})
            await wait_until(lambda: e.rt._open is not None)
            e.clock.at = ist(2026, 12, 30, 19, 31, 5)
            await wait_until(lambda: "Market alerts paused since 19:30:00 IST" in e.told)

    asyncio.run(scenario())


def test_in_nses_hours_a_silent_socket_is_a_pause_as_before(tmp_path, alerts, quick):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 11)) as e:
            e.feed.health["last_message_age_s"] = 15.0
            await wait_until(lambda: e.rt._open is not None)
            assert e.rt.down_since == ms(e.clock()) - 15_000

    asyncio.run(scenario())


def test_a_level_crossed_while_the_services_restarted_is_judged_on_the_first_price_after(
    tmp_path, alerts, quick
):
    """An install or a backup in the evening: both services stop and come back. The side the price
    stood on is in market.db; the feed's first frame of the contract is its last trade, made inside
    the gap."""

    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 20)) as e:
            await e.trade(130_990.0, ist(2026, 12, 30, 20, 0, 1))
            await wait_until(lambda: e.rt.stats["judged"] == 1)
            await e.stop()
            e.clock.at = ist(2026, 12, 30, 20, 3)
            e.feed.health["started_at"] = "2026-12-30T20:02:50+05:30"
            await e.start()
            await e.trade(131_050.0, ist(2026, 12, 30, 20, 1, 30), recv=ist(2026, 12, 30, 20, 3, 1),
                          ltq=5)  # fmt: skip
            await wait_until(lambda: "now ₹1,31,050.00" in e.told)
            assert "Market alerts paused 20:00:01 to 20:03:00 IST: market alerts were not" in e.told
            assert "(MCX) (seen after a pause in market alerts, 20:00 to 20:03)" in e.told

    asyncio.run(scenario())


def test_an_nse_holidays_evening(tmp_path, alerts, quick):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 25, 16, 30), FUTURE, SHARE) as e:
            desk = OwnerDesk(e.rt)
            state = await desk.call("state", {})
            cards = {a["exchange"]: a["check"]["line"] for a in state["alerts"]}
            assert cards == {"MCX": "Market closed · checks from 17:00",
                             "NSE": "Market closed today · checks from Mon 09:15"}  # fmt: skip
            assert state["markets"]["MCX"]["words"] == (
                "MCX opens at 17:00 today and trades until 23:55.")  # fmt: skip
            assert state["markets"]["MCX"]["calendar"] == ""
            assert "is closed now. It opens Mon 09:00 and trades until 17:00." in (
                state["markets"]["CDS"]["words"])  # fmt: skip
            own = {names: each["words"] for each in state["markets"]["MCX"]["own"]
                   for names in each["names"]}  # fmt: skip
            assert own["MENTHAOIL"].endswith("It opens Mon 09:00 and trades until 17:00.")
            await e.trade(130_990.0, ist(2026, 12, 25, 17, 0, 5))
            await e.trade(131_010.0, ist(2026, 12, 25, 17, 1), ltq=2)
            await wait_until(lambda: "now ₹1,31,010.00" in e.told)
            assert desk.health()["other_markets"] == {
                "alerts_active": 1, "calendar": "Upstox's calendar, read 1970-01-01 05:30"}  # fmt: skip

    asyncio.run(scenario())


def test_each_contract_has_the_line_of_its_own_session(tmp_path, alerts, quick):
    """18:00: the rupee's pairs and mint oil have closed; gold and the euro against the dollar trade."""

    async def scenario():
        at = ist(2026, 12, 30, 18)
        async with Evening(tmp_path, alerts, at, FUTURE, MINT, DOLLAR, EURO) as e:
            state = await OwnerDesk(e.rt).call("state", {})
            cards = {a["symbol"]: a for a in state["alerts"]}
            line = {name: state["segments"][a.get("session") or a["instrument_key"].split("|")[0]]
                    for name, a in cards.items()}  # fmt: skip
            trading = {FUTURE["symbol"], EURO["symbol"]}
            assert {name for name, each in line.items() if each["code"] == clocks.OK} == trading
            assert {name for name, a in cards.items() if a["check"] is None} == trading
            assert "session" not in cards[FUTURE["symbol"]] | cards[DOLLAR["symbol"]]
            mcx, currency = state["markets"]["MCX"], state["markets"]["CDS"]
            [mint] = [each for each in mcx["own"] if "MENTHAOIL" in each["names"]]
            [cross] = currency["own"]
            assert (mcx["open"], mint["open"]) == (True, False)
            assert (currency["open"], cross["open"]) == (False, True)
            assert mcx["words"] == "MCX trades until 23:55."
            assert cross["words"] == "This contract trades until 19:30."

    asyncio.run(scenario())


def test_without_the_calendar_nses_days_stand_in_and_the_page_says_so(tmp_path, alerts, quick):
    async def scenario():
        at = ist(2026, 12, 30, 20)
        async with Evening(tmp_path, alerts, at, calendar=None) as e:
            state = await OwnerDesk(e.rt).call("state", {})
            assert state["alerts"][0]["check"] is None  # it watches
            assert "NSE's trading days are taken" in state["markets"]["MCX"]["calendar"]
            assert "once an alert is set there" in state["markets"]["CDS"]["calendar"]
            assert "NSE's trading days" in e.rt.others_health()["calendar"]

    asyncio.run(scenario())


def test_with_no_alert_there_nothing_of_it_is_held(tmp_path, alerts, quick):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 20), SHARE) as e:
            rt = e.rt
            assert rt.market.sessions is rt._sessions and rt.market.befores == {}
            assert max(s.end for s in rt.market.sessions.values()) == ms(ist(2026, 12, 30, 15, 45))
            assert rt.other_hours(date(2026, 12, 30)) == [] and rt.others_health() is None
            assert not rt.in_session(ms(e.clock())) and not rt._quiet(ms(e.clock()))

    asyncio.run(scenario())


def test_an_alert_set_in_the_evening_brings_its_session_and_a_deleted_one_takes_it_away(
    tmp_path, alerts, quick
):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 20), SHARE) as e:
            desk = OwnerDesk(e.rt)
            draft = FUTURE | {"kind": "price", "params": {"op": "crosses_below", "level": "130500"}}
            made = await desk.call("create", {"alert": draft})
            assert (
                made["check"] is None and made["words"]["condition"] == "Crosses below ₹1,30,500.00"
            )
            assert e.rt.other_hours(date(2026, 12, 30)) == [(540, 1435)]
            assert e.rt.other_hours(date(2026, 12, 25)) == [(1020, 1435)]
            await desk.call("delete", {"id": made["id"]})
            assert e.rt.other_hours(date(2026, 12, 30)) == [] and e.rt._others == {}

    asyncio.run(scenario())


# ---- the order alerts' own window ---------------------------------------------------------------------


@pytest.fixture
def window(tmp_path) -> AlertWindow:
    (tmp_path / "holidays.txt").write_text("2026-12-25\n")
    calendar = TradingCalendar(tmp_path / "holidays.txt", tmp_path / "extra.txt")
    return AlertWindow(calendar, parse_window("08:45-16:00"), False, tmp_path / "extra.txt")


MCX_DAYS = {date(2026, 12, 25): [(1020, 1435)], date(2026, 12, 30): [(540, 1435)]}


def test_the_order_alerts_stay_connected_as_long_as_such_an_alert_is_active(window):
    evening, night = ist(2026, 12, 30, 20), ist(2026, 12, 31, 0, 0)
    holiday = ist(2026, 12, 25, 16, 44)
    assert window.status(evening) == (False, "after the alert window")
    assert window.status(holiday) == (False, "not a trading day")
    assert window.next_open(holiday) == ist(2026, 12, 28, 8, 45)
    window.others = lambda day: MCX_DAYS.get(day, [])
    assert window.status(evening) == (True, "alert window")
    assert window.status(ist(2026, 12, 30, 23, 59))[0] and not window.status(night)[0]
    assert window.status(holiday) == (False, "before the alert window")
    assert window.next_open(holiday) == ist(2026, 12, 25, 16, 45)
    assert window.status(ist(2026, 12, 25, 16, 45))[0]
    assert window.opened_at(ist(2026, 12, 25, 18)) == ist(2026, 12, 25, 16, 45)
    assert window.market_opens(ist(2026, 12, 25, 18)) == ist(2026, 12, 25, 17)
    assert window.market_opens(evening) == ist(2026, 12, 30, 9)
    window.others = lambda day: []  # the alert was deleted
    assert window.status(evening) == (False, "after the alert window")


def test_the_dollar_holds_it_to_its_own_close(tmp_path, alerts, quick):
    async def scenario():
        async with Evening(tmp_path, alerts, ist(2026, 12, 30, 12), DOLLAR) as e:
            assert e.rt.other_hours(date(2026, 12, 30)) == [(540, 1170)]  # cross pairs to 19:30
            await e.trade(84.2550, ist(2026, 12, 30, 12, 0, 1), DOLLAR["instrument_key"])
            await e.trade(84.2600, ist(2026, 12, 30, 12, 0, 2), DOLLAR["instrument_key"], ltq=3)
            await wait_until(lambda: "crossed above ₹84.2575: now ₹84.2600 (CDS)" in e.told)
            store = MarketStore(e.settings.state_dir / "market.db", read_only=True)
            try:
                event = store.events("owner")[0]
            finally:
                store.close()
            assert (event["value"], event["level"]) == ("₹84.2600", "₹84.2575")

    asyncio.run(scenario())
