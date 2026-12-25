"""An alert on an index's option chain, whole (M10.2, D9): set through the owner's desk, its 42
options claimed at the feed beside the index, judged on their frames, told on Telegram. The feed and
OpenAlgo are the fakes, the master contract a file of the test's own; the clock is the test's.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from alerts_fakes import API_KEY, OWNER, FakeOpenAlgo, ist, wait_until
from market_fakes import FakeFeed
from test_market_desk import closed, draft, refused, run
from test_market_runtime import Clock
from test_market_runtime import heard as goes_by

from sudarshan.alerts.market import chains, days
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.desk import OwnerDesk
from sudarshan.alerts.market.runtime import MarketRuntime
from sudarshan.alerts.outbox import Pacer
from sudarshan.alerts.owner import Owner

NIFTY = "NSE_INDEX|Nifty 50"
SENSEX = "BSE_INDEX|SENSEX"
INDEX = {"symbol": "NIFTY", "exchange": "NSE_INDEX", "instrument_key": NIFTY, "tick_size": None}
PCR = INDEX | {"kind": "pcr", "params": {"direction": "above", "level": "1.2"},
               "frequency": "every_time", "cooldown_s": 0}  # fmt: skip
PAIN = INDEX | {"kind": "max_pain", "params": {}}


@pytest.fixture
def master(tmp_path):
    """openalgo.db with the options of NIFTY and SENSEX: strikes 25,000 to 27,000 and two expiries."""
    from sqlalchemy.orm import Session

    from database.engine_factory import create_db_engine
    from database.symbol import Base, SymToken

    path = tmp_path / "openalgo.db"
    engine = create_db_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine, tables=[SymToken.__table__])
    with Session(engine) as session:
        for name, exchange, segment in (("NIFTY", "NFO", "NSE_FO"), ("SENSEX", "BFO", "BSE_FO")):
            for expiry in ("29DEC26", "05JAN27"):
                for strike in range(25_000, 27_050, 50):
                    for side in ("CE", "PE"):
                        symbol = f"{name}{expiry}{strike}{side}"
                        session.add(SymToken(
                            symbol=symbol, brsymbol=symbol, exchange=exchange, name=name,
                            token=f"{segment}|{expiry}{strike}{side}", lotsize=65, tick_size=0.05,
                            expiry=f"{expiry[:2]}-{expiry[2:5]}-{expiry[5:]}", strike=float(strike),
                            instrumenttype=side))  # fmt: skip
        session.add(SymToken(symbol="SBIN29DEC26FUT", brsymbol="x", exchange="NFO", token="1"))
        session.commit()
    engine.dispose()
    return path


async def on(settings, feed, clock, master, **env):
    market = MarketSettings.from_env({"SUDARSHAN_MARKET_ALERTS": "on",
                                      "SUDARSHAN_ALERTS_FEED_URL": feed.url,
                                      "SUDARSHAN_ALERTS_FEED_ZMQ": feed.endpoint} | env)  # fmt: skip
    rt = MarketRuntime(settings, market, owner_reader=lambda: Owner(OWNER, API_KEY), pacer=Pacer(),
                       clock=clock, openalgo_db=master)  # fmt: skip
    task = asyncio.create_task(rt.run())
    await wait_until(lambda: rt.state == "running")
    while rt._health is None:
        await feed.send_health()
        await asyncio.sleep(0.02)
    await wait_until(lambda: len(feed.claims) >= 1)
    return OwnerDesk(rt), rt, task


def options(low: int, high: int, segment: str = "NSE_FO", expiry: str = "29DEC26") -> set[str]:
    return {f"{segment}|{expiry}{strike}{side}" for strike in range(low, high + 50, 50)
            for side in ("CE", "PE")}  # fmt: skip


async def index_at(feed, price: float, key: str = NIFTY) -> None:
    await wait_until(lambda: feed.follows(key))
    await feed.tick(key, price)


async def followed(feed, keys: set[str]) -> None:
    """Until exactly these options are claimed, in the mode that carries open interest."""
    await wait_until(lambda: {k for k, mode in feed.keys.items() if "_FO|" in k} == keys)
    await wait_until(lambda: all(feed.follows(key) for key in keys))
    assert {feed.keys[key] for key in keys} <= {"option_greeks"}


async def figures(feed, keys: set[str], calls: int, puts: int, without=()) -> None:
    for key in sorted(keys - set(without)):
        await feed.tick(key, 10.0, oi=calls if key.endswith("CE") else puts, iv=0.12)


def card(state: dict, n: int = 0) -> dict:
    return state["alerts"][n]


def line(office, rt, n: int = 1) -> str:
    """The card's own line now; "" while the alert is simply watched."""
    return (office.check(rt.alert(n), rt.now_ms()) or {"line": ""})["line"]


def test_from_the_chain_to_telegram_and_its_history(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            made = await office.call("create", {"alert": PCR})
            assert made["params"] == {"direction": "above", "level": "1.20"}
            assert made["words"]["condition"] == (
                "Put-call ratio of the 21 strikes nearest the money crosses above 1.20")  # fmt: skip
            state = await office.call("state", {})
            assert state["limits"]["instruments_used"] == 43  # counted before they are placed
            assert card(state)["check"]["code"] == "waiting"
            await index_at(feed, 26_012.35)
            legs = options(25_500, 26_500)
            await followed(feed, legs)
            await wait_until(lambda: "42 of the 42" in line(office, rt))
            assert line(office, rt) == (
                "Waiting for 42 of the 42 options nearest the money to send their figures")  # fmt: skip
            await figures(feed, legs, 1000, 1150)
            await wait_until(lambda: line(office, rt) == "")
            state = await office.call("state", {})
            assert card(state)["words"]["checks_at"] == (
                "Put-call ratio 1.15 at 10:00, strikes 25,500 to 26,500, expiry 29 Dec")  # fmt: skip
            assert state["limits"]["instruments_used"] == 43
            await figures(feed, legs, 1000, 1210)
            await wait_until(lambda: notify.messages)
            said = ("Alert: NIFTY put-call ratio crossed above 1.20: now {}, NIFTY at 26,012.35 · of "
                    "the 21 strikes nearest the money, expiry 29 Dec (index)")  # fmt: skip
            [event] = (await office.call("events", {}))["events"]
            assert said.format(event["value"]) in notify.messages[0]
            assert (event["kind"], event["level"]) == ("pcr", "1.20")
            await closed(rt, task)

    run(scenario)


def test_two_alerts_share_a_chain_and_the_limit_is_said_before_anything_is_saved(
    alerts, quick, master
):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master,
                                        SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS="80")  # fmt: skip
            await office.call("create", {"alert": PCR})
            await office.call("create", {"alert": PAIN})
            state = await office.call("state", {})
            assert state["limits"]["instruments_used"] == 43
            other = PCR | {"symbol": "SENSEX", "exchange": "BSE_INDEX", "instrument_key": SENSEX}
            full = await refused(office.call("create", {"alert": other}))
            assert (full.status, str(full)) == (409, (
                "This alert follows 43 instruments: SENSEX and the 42 options nearest its money. "
                "Alerts can follow at most 80 at once, and 43 are in use. Delete alerts you no longer "
                "need, then try again."))  # fmt: skip
            assert len((await office.call("state", {}))["alerts"]) == 2
            await index_at(feed, 26_000)
            await followed(feed, options(25_500, 26_500))
            for n in (1, 2):  # the chain is let go with the last alert on it
                await office.call("delete", {"id": n})
            await followed(feed, set())
            await office.call("create", {"alert": other})
            await index_at(feed, 26_000, SENSEX)
            await followed(feed, options(25_500, 26_500, "BSE_FO"))
            await closed(rt, task)

    run(scenario)


def test_the_window_follows_the_index_and_its_jump_is_never_told(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            legs = options(25_500, 26_500)
            await followed(feed, legs)
            await figures(feed, legs, 1000, 1100)
            await wait_until(lambda: line(office, rt) == "")
            await goes_by(rt, feed, clock, 60)
            await feed.tick(NIFTY, 26_330)
            moved = options(25_850, 26_850)
            await followed(feed, moved)
            await figures(feed, moved, 1000, 1300)  # past the level, but of other strikes
            await wait_until(lambda: "Waiting" not in line(office, rt))
            assert office.check(rt.alert(1), rt.now_ms()) == {
                "code": "note", "real_time": True, "line": "Above 1.20 since these strikes were first "
                "read at 10:01: that is not told. It alerts when it comes back and crosses again"}  # fmt: skip
            assert office._checks_at(rt.alert(1), rt.now_ms()) == (
                "Put-call ratio 1.30 at 10:01, strikes 25,850 to 26,850 (followed from 10:01), expiry "
                "29 Dec")  # fmt: skip
            await figures(feed, moved, 1000, 1100)
            await wait_until(lambda: rt.chains.table["NIFTY"].pcr == 1_100_000)
            await wait_until(lambda: line(office, rt) == "")
            assert notify.messages == []
            await figures(feed, moved, 1000, 1250)
            await wait_until(lambda: notify.messages)
            await closed(rt, task)

    run(scenario)


def test_an_option_that_goes_quiet_is_said_and_never_left_out_of_the_sum(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            legs, quiet = options(25_500, 26_500), "NSE_FO|29DEC2626000CE"
            await followed(feed, legs)
            await figures(feed, legs, 1000, 1150)
            await wait_until(lambda: line(office, rt) == "")
            for _ in range(5):  # Upstox sends an option only when something in it changes
                await goes_by(rt, feed, clock, 110)
                await feed.tick(NIFTY, 26_000)
                await figures(feed, legs, 1000, 1150, without=[quiet])
                await asyncio.sleep(0.05)
                assert line(office, rt) == "" and rt.chains.table["NIFTY"].pcr == 1_150_000
            await goes_by(rt, feed, clock, 60)
            await wait_until(lambda: "1 of the 42" in line(office, rt))
            assert office.check(rt.alert(1), rt.now_ms()) == {
                "code": "waiting", "real_time": True, "line": "Not checking: 1 of the 42 options "
                "nearest the money has sent nothing for 10 minutes"}  # fmt: skip
            await asyncio.sleep(0.1)
            assert notify.messages == []
            await feed.tick(quiet, 10.0, oi=1000)
            await wait_until(lambda: line(office, rt) == "")
            assert notify.messages == []
            await closed(rt, task)

    run(scenario)


def test_a_restart_goes_on_from_the_same_strikes(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await on(settings, feed, clock, master)
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            legs = options(25_500, 26_500)
            await followed(feed, legs)
            await figures(feed, legs, 1000, 1100)
            await wait_until(lambda: (rt.book.state(1) or [None, None])[1] == -1)
            await closed(rt, task)
            clock.advance(60)
            office, rt, task = await on(settings, feed, clock, master)
            await index_at(feed, 26_110)  # the money is another strike: a new window would move
            await followed(feed, legs)
            # an option that has not moved since is read from the feed's snapshot, while it is fresh
            await figures(feed, legs, 1000, 1300)
            await wait_until(lambda: notify.messages)
            assert "NIFTY put-call ratio crossed above 1.20" in notify.messages[0]
            assert "(seen after a pause in market alerts, 10:00 to 10:01)" in notify.messages[0]
            await closed(rt, task)

    run(scenario)


def test_options_the_feed_has_already_are_read_from_its_snapshot(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            legs = options(25_500, 26_500)
            now = rt.now_ms()
            feed.snapshot = {key: {"ts_recv": now - 1000, "ltp": 9.5,
                                   "oi": 1000 if key.endswith("CE") else 900} for key in legs}  # fmt: skip
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            await wait_until(lambda: line(office, rt) == "")
            assert rt.chains.table["NIFTY"].pcr == 900_000
            await closed(rt, task)

    run(scenario)


def test_a_feed_with_no_room_for_the_options_keeps_every_other_alert(
    alerts, quick, master, monkeypatch
):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            await office.call("create", {"alert": draft()})
            await office.call("create", {"alert": PCR})
            await wait_until(lambda: feed.follows(NIFTY) and len(feed.keys) == 2)
            before, put = dict(feed.keys), rt.link.put_claims

            async def short(keys, timeout=5.0):
                if len(keys) > 2:
                    feed.refuse = (409, "3000 keys across option_greeks exceeds the cap")
                return await put(keys, timeout)

            monkeypatch.setattr(rt.link, "put_claims", short)
            claims = len(feed.claims)
            await index_at(feed, 26_000)
            await wait_until(lambda: rt.chains.refused and len(feed.claims) > claims)
            assert feed.keys == before
            await wait_until(lambda: "cannot take" in line(office, rt, 2))
            await closed(rt, task)

    run(scenario)


def test_a_contract_list_that_cannot_be_read_is_said_and_read_again(
    alerts, quick, master, monkeypatch
):
    async def scenario():
        reads = []

        def rows(path, underlying, exchange):
            reads.append((underlying, exchange))
            if len(reads) == 1:
                raise days.MasterUnavailable("downloading")
            if len(reads) == 2:
                raise ValueError("a row that cannot be read")
            return days.option_rows(path, underlying, exchange)

        monkeypatch.setattr("sudarshan.alerts.market.runtime.option_rows", rows)
        monkeypatch.setattr(chains, "RETRY_S", 0.3)
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            await wait_until(lambda: "contract list" in line(office, rt))
            await followed(feed, options(25_500, 26_500))
            assert reads == [("NIFTY", "NFO")] * 3  # each failure waited out, never once a second
            await closed(rt, task)

    run(scenario)


def test_only_an_index_whose_chain_is_offered_carries_one(alerts, quick, master):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master)
            words = ("Put-call ratio and max pain alerts are set on an index: NIFTY, BANKNIFTY, "
                     "FINNIFTY, MIDCPNIFTY, SENSEX or BANKEX.")  # fmt: skip
            it = {"symbol": "NIFTYIT", "instrument_key": "NSE_INDEX|Nifty IT"}
            for wrong in (draft(kind="pcr", params=PCR["params"]), PAIN | it):
                no = await refused(office.call("create", {"alert": wrong}))
                assert (no.status, no.field, str(no)) == (400, "instrument", words)
            for level in ("0.05", "11", "", None, "x"):
                params = {"direction": "above", "level": level}
                no = await refused(office.call("create", {"alert": PCR | {"params": params}}))
                assert (no.field, str(no)) == (
                    "level", "Enter the put-call ratio, from 0.10 to 10.")  # fmt: skip
            no = await refused(office.call("create", {"alert": PAIN | {"frequency": "at_close"}}))
            assert no.field == "frequency" and "3 minutes" in str(no)
            await closed(rt, task)

    run(scenario)


def test_the_options_of_an_index_in_the_master_contract(master, monkeypatch):
    from sudarshan.screener import universe

    found = days.option_rows(master, "NIFTY", "NFO")
    assert len(found) == 2 * 2 * 41
    assert universe.listing_of(found[0]) == universe.Listing(
        "NIFTY29DEC2625000CE", "NFO", "NSE_FO|29DEC2625000CE", "CE", "NIFTY", date(2026, 12, 29),
        2_500_000, 65, 5)  # fmt: skip
    monkeypatch.setattr(universe.Master, "download", lambda self: ("downloading", None))
    with pytest.raises(days.MasterUnavailable):  # half a chain looks like a whole one
        days.option_rows(master, "NIFTY", "NFO")
