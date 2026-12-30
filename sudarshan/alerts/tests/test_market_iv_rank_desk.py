"""An alert on NIFTY's own IV rank, whole (M10.2, D9): set through the owner's desk once its year is long
enough, the month-end's ten options claimed at the feed beside the index, judged on their frames, told on
Telegram; and refused, with from when, while the year is short. The feed, OpenAlgo and the screener are
fakes on this machine; the clock is the test's."""

from __future__ import annotations

import asyncio

import pytest
from alerts_fakes import API_KEY, OWNER, FakeOpenAlgo, ist, wait_until
from cryptography.fernet import Fernet
from market_fakes import FakeFeed
from test_market_chain_desk import INDEX, PCR, followed, index_at, line, options
from test_market_chain_desk import master as master  # noqa: F401 (the fixture)
from test_market_desk import closed, refused, run
from test_market_iv_rank import HALF
from test_market_runtime import Clock

from sudarshan.alerts.market import ownyear
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.desk import OwnerDesk
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.runtime import MarketRuntime
from sudarshan.alerts.outbox import Pacer
from sudarshan.alerts.owner import Owner

RANK = INDEX | {"kind": "iv_rank", "params": {"what": "rank", "direction": "above", "level": 80},
                "frequency": "every_time", "cooldown_s": 0}  # fmt: skip
#: Tuesday 22 December: the 29th is four sessions away, the month-end the record ranks on.
AT = ist(2026, 12, 22, 10, 0)


async def on(settings, feed, clock, master, year, **env):
    market = MarketSettings.from_env({"SUDARSHAN_MARKET_ALERTS": "on",
                                      "SUDARSHAN_ALERTS_FEED_URL": feed.url,
                                      "SUDARSHAN_ALERTS_FEED_ZMQ": feed.endpoint} | env)  # fmt: skip
    rt = MarketRuntime(settings, market, owner_reader=lambda: Owner(OWNER, API_KEY), pacer=Pacer(),
                       clock=clock, openalgo_db=master,
                       years_fernet=Fernet(Fernet.generate_key()))  # fmt: skip
    task = asyncio.create_task(rt.run())
    await wait_until(lambda: rt.state == "running" and rt.years is not None)

    async def read(now):
        found = year() if callable(year) else year
        if isinstance(found, Exception):
            raise found
        return {"NIFTY": found, "BANKNIFTY": Waiting(ownyear.FEW, 0)}, True

    rt.years.read = read
    while rt._health is None:
        await feed.send_health()
        await asyncio.sleep(0.02)
    await wait_until(lambda: len(feed.claims) >= 1)
    return OwnerDesk(rt), rt, task


async def ivs(feed, keys, value: float) -> None:
    for key in sorted(keys):
        await feed.tick(key, 100.0, oi=1000, iv=value)


def test_from_the_year_to_telegram_and_its_history(alerts, quick, master):  # noqa: F811
    async def scenario():
        clock = Clock(AT)
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master, HALF)
            made = await office.call("create", {"alert": RANK})
            assert made["words"]["condition"] == "IV rank in its last year crosses above 80"
            state = await office.call("state", {})
            assert state["limits"]["instruments_used"] == 11, "counted before they are placed"
            await index_at(feed, 26_012.35)
            legs = options(25_900, 26_100)
            await followed(feed, legs)
            await wait_until(lambda: "at the money" in line(office, rt))
            assert line(office, rt) == (
                "Waiting for the call and the put at the money to send their first figures")  # fmt: skip
            await ivs(feed, legs, 0.1342)
            await wait_until(lambda: line(office, rt) == "")
            card = (await office.call("state", {}))["alerts"][0]
            assert card["words"]["checks_at"] == (
                "IV rank 38 at 10:00: 13.42% · rank 80 today is 17.16% or more · of its last 126 sessions "
                "(10.00% to 19.00%), 120 worked out from closing prices")  # fmt: skip
            await ivs(feed, legs, 0.1716)
            await wait_until(lambda: notify.messages)
            assert ("Alert: NIFTY IV rank crossed above 80: now 80: IV 17.16%, NIFTY at 26,012.35 · of its "
                    "last 126 sessions (10.00% to 19.00%), 120 worked out from closing prices · 29 Dec "
                    "expiry") in notify.messages[0]  # fmt: skip
            [event] = (await office.call("events", {}))["events"]
            assert (event["kind"], event["value"], event["level"]) == ("iv_rank", "80", "80")
            assert "NIFTY IV" in office.health()["chain_unjudged_minutes"]
            # beside a put-call ratio alert on the same index both sets are followed; deleted, let go
            await office.call("create", {"alert": PCR})
            both = legs | options(25_500, 26_500)
            await followed(feed, both)
            await office.call("delete", {"id": made["id"]})
            await followed(feed, options(25_500, 26_500))
            assert rt.ivs.legs == frozenset() and "NIFTY" not in rt.ivs.table
            await closed(rt, task)

    run(scenario)


@pytest.mark.parametrize(("year", "said"), [
    (Waiting(ownyear.FEW, 8), "needs 60 sessions of its IV, and 8 are kept so far. One is added each"),
    (ownyear.Unread("not answering"), ownyear.WORDS["unread"].format(name="NIFTY")),
    (ownyear.Unread("off", off=True), ownyear.WORDS["off"].format(name="NIFTY")),
])  # fmt: skip
def test_it_is_not_set_while_its_year_is_short(alerts, quick, master, year, said):  # noqa: F811
    async def scenario():
        clock = Clock(AT)
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            now = {"year": year}
            office, rt, task = await on(alerts(notify), feed, clock, master, lambda: now["year"])
            no = await refused(office.call("create", {"alert": RANK}))
            assert (no.status, no.field) == (400, "kind") and said in no.message
            assert (await office.call("state", {}))["alerts"] == []
            made = await office.call("create", {"alert": PCR})
            no = await refused(office.call("update", {
                "id": made["id"], "version": made["version"], "action": "edit", "alert": RANK}))  # fmt: skip
            assert said in no.message, "nor made of another alert"
            # the evening's reading filled it: the next try is let through without a restart
            now["year"] = HALF
            clock.advance(6 * 60)
            assert (await office.call("create", {"alert": RANK}))["kind"] == "iv_rank"
            await closed(rt, task)

    run(scenario)


def test_the_instrument_limit_counts_its_ten_options(alerts, quick, master):  # noqa: F811
    async def scenario():
        clock = Clock(AT)
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            office, rt, task = await on(alerts(notify), feed, clock, master, HALF,
                                        SUDARSHAN_MARKET_ALERTS_MAX_INSTRUMENTS="10")  # fmt: skip
            no = await refused(office.call("create", {"alert": RANK}))
            assert no.status == 409 and no.message == (
                "This alert follows 11 instruments: NIFTY and 10 options of its month-end nearest the money. "
                "Alerts can follow at most 10 at once, and 0 are in use. Delete alerts you no longer need, "
                "then try again.")  # fmt: skip
            await closed(rt, task)

    run(scenario)
