"""A price alert set before a split or a bonus stops itself (M10.2, market/splits.py): which alerts
and on which morning, the words, when the portfolio is asked and how its answers are read, and the
running service: the card, market.db, one line on Telegram a share, and a restart that keeps it."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

import httpx
import pytest
from alerts_fakes import FakeOpenAlgo, ist, wait_until
from candles_fakes import FUTURE, INDEX, SHARE, Day, alert, at
from cryptography.fernet import Fernet
from market_fakes import FakeFeed, ms
from test_market_desk import closed
from test_market_push import items
from test_market_push import started as pushed
from test_market_runtime import SBIN, Clock, create, record, started, stopped

from sudarshan.alerts.market import engine, spec, splits, words
from sudarshan.alerts.market.config import MarketSettings
from sudarshan.alerts.market.push import STATE_EVENT
from sudarshan.alerts.market.splits import Split, SplitsLink, Stopped
from sudarshan.autologin.handoff import NonceBook, open_sealed

ISIN = SHARE["instrument_key"].partition("|")[2]
LEVEL = {"op": "crosses_above", "level": "2900"}
HALVED = Split(20261208, "split", "1:2")


def price_alert(day: date, **fields) -> spec.Alert:
    """Set at noon on ``day``."""
    return alert(LEVEL, "price", set_at=at(12, 0, day=day), **fields)


# ---- which alerts, on which morning --------------------------------------------------------------


def test_an_alert_set_before_the_ex_date_stops_that_morning_and_not_the_day_before():
    one, held = price_alert(date(2026, 12, 4)), {ISIN: (HALVED,)}
    assert splits.since(one, held, 20261207) is None
    assert splits.since(one, held, 20261208) == HALVED
    assert splits.since(one, held, 20261214) == HALVED  # the service was off that morning
    assert splits.since(one, {}, 20261208) is None  # a share the portfolio does not read


def test_one_set_changed_or_resumed_on_the_day_or_after_it_is_at_the_new_price():
    for day in (date(2026, 12, 8), date(2026, 12, 9)):
        assert splits.since(price_alert(day), {ISIN: (HALVED,)}, 20261210) is None


def test_the_last_of_several_is_named():
    bonus = Split(20261209, "bonus", "1:1")
    assert splits.since(price_alert(date(2026, 12, 4)), {ISIN: (HALVED, bonus)}, 20261209) == bonus


def test_other_kinds_other_instruments_and_a_stopped_alert_are_left_alone():
    held, day = {ISIN: (HALVED,), "52001": (HALVED,)}, date(2026, 12, 4)
    move = alert({"base": "close", "direction": "up", "percent": "2"}, "move", set_at=at(12, 0, day=day))
    contract = price_alert(day, instrument=FUTURE)
    for one in (move, contract):
        assert splits.since(one, held, 20261208) is None
    from dataclasses import replace

    one = price_alert(day)
    assert splits.since(replace(one, status="paused"), held, 20261208) == HALVED
    assert splits.since(replace(one, status="stopped"), held, 20261208) is None


# ---- the words -----------------------------------------------------------------------------------


@pytest.mark.parametrize("split, said", [
    (Split(20270105, "split", "1:2"), "RELIANCE was split 1:2 on 5 Jan"),
    (Split(20270105, "split", None), "RELIANCE was split on 5 Jan"),
    (Split(20270105, "bonus", "1:1"), "RELIANCE was given a bonus of 1:1 on 5 Jan"),
    (Split(20270105, "bonus", None), "RELIANCE was given a bonus on 5 Jan"),
])  # fmt: skip
def test_the_card_says_what_happened_and_what_to_do(split, said):
    reason = engine.Reason(splits.CODE, Stopped("RELIANCE", split))
    assert words.status_reason(reason) == (
        f"{said}; this alert was set before it. Set its level again, or restart it to keep this one")


def test_the_line_on_telegram():
    told = Stopped("RELIANCE", Split(20270105, "split", "1:2"))
    assert splits.line(told, ["crosses above ₹2,900.00"]) == (
        "Alert stopped: RELIANCE, crosses above ₹2,900.00. The share was split 1:2 on 5 Jan, after it "
        "was set. Set its level again on the Alerts page.")  # fmt: skip
    assert splits.line(told, ["a", "b", "c"]) == (
        "3 alerts on RELIANCE stopped. The share was split 1:2 on 5 Jan, after they were set. Set "
        "their levels again on the Alerts page.")  # fmt: skip


# ---- what the feed itself shows ------------------------------------------------------------------


def yesterday(last: float, seen=(15, 29)) -> engine.State:
    """What the alert kept of Monday: its last price, below the level, and when it was seen."""
    return engine.State(20261207, -1, round(last * 100), at(*seen, day=date(2026, 12, 7)))


def first_trade(last: float, close: float, price: float, *, seen=(15, 29), params=LEVEL, **fields):
    """Tuesday's first trade for an alert set last week, by a Book that holds ``yesterday``."""
    one = alert(params, "price", set_at=at(12, 0, day=date(2026, 12, 4)), **fields)
    day = Day(one)
    day.book.put(one, yesterday(last, seen))
    return day, one, day.trade(price, at(9, 15), one.key, cp=close)


def test_a_previous_close_the_exchange_adjusted_stops_the_alert_before_it_is_judged():
    down = {"op": "crosses_below", "level": "2800"}
    day, one, out = first_trade(2900, 1450, 1452, params=down)
    assert [(o.fire, o.status) for o in out] == [(None, "stopped")]
    assert words.status_reason(out[0].reason) == (
        "It last saw ₹2,900.00 and today's previous close is ₹1,450.00, as after a split or a bonus. "
        "Set its level again, or restart it to keep this one")  # fmt: skip
    assert day.trade(1440, at(9, 16), cp=1450) == [] and day.book.alerts() == []
    assert splits.adjusted_line("RELIANCE", "crosses below ₹2,800.00", 290000, 145000) == (
        "Alert stopped: RELIANCE, crosses below ₹2,800.00. It last saw ₹2,900.00 and today's previous "
        "close is ₹1,450.00, as after a split or a bonus. Set its level again on the Alerts page.")  # fmt: skip


@pytest.mark.parametrize("last, close, seen, stops", [
    (110, 100, (15, 29), True),  # a 1:10 bonus
    (108.9, 100, (15, 29), False),  # within 9%: a wild last half hour is not a split
    (110, 100, (11, 0), False),  # last seen before noon: the price may have moved since
    (110, 100, (15, 35), True),  # the closing auction's print
    (100, 200, (15, 29), True),  # a consolidation, the other way round
])  # fmt: skip
def test_what_counts_as_adjusted(last, close, seen, stops):
    params = {"op": "at_or_below", "level": "1"}
    _, _, out = first_trade(last, close, close, seen=seen, params=params)
    assert [o.status for o in out] == (["stopped"] if stops else [])


def test_an_ordinary_gap_still_opens_as_a_crossing():
    """The price falls 20% at the open, the previous close is the one the alert saw: news, told."""
    down = {"op": "crosses_below", "level": "2800"}
    one = alert(down, "price", set_at=at(12, 0, day=date(2026, 12, 4)))
    day = Day(one)
    day.book.put(one, yesterday(2900)._replace(side=1))
    (out,) = day.trade(2320, at(9, 15), cp=2899)
    assert out.fire is not None and out.fire.opening


def test_a_restart_keeps_the_level_and_is_not_stopped_again():
    day, one, _ = first_trade(2900, 1450, 1452)
    day.book.changed()
    day.book.put(one, engine.resume(yesterday(2900)))
    assert day.trade(1455, at(9, 20), cp=1450) == [] and len(day.book.alerts()) == 1


def test_a_contract_and_an_index_are_not_compared():
    for instrument in (FUTURE, INDEX):
        assert first_trade(2900, 1450, 1452, instrument=instrument)[2] == []


# ---- the portfolio's answer ----------------------------------------------------------------------


def test_an_answer_is_read_and_what_cannot_be_read_in_it_is_left_out():
    event = {"isin": ISIN, "kind": "split", "ex_day": 20261208, "ratio": "1:2"}
    found = splits.parse({"as_of": 1, "events": [
        event, event, event | {"kind": "bonus", "ex_day": 20261201, "ratio": None},
        event | {"kind": "dividend"}, event | {"ex_day": 20261399}, event | {"ex_day": "soon"},
        event | {"isin": None}, "not an event"]})  # fmt: skip
    assert found == {ISIN: (Split(20261201, "bonus", None), HALVED)}
    for bad in (None, {}, {"events": None}, []):
        with pytest.raises(splits.Unread):
            splits.parse(bad)


class Portfolio:
    """The sealed route, answered by httpx's own mock transport: no socket."""

    def __init__(self, fernet: Fernet):
        self.fernet, self.nonces, self.calls, self.status = fernet, NonceBook(50), [], 200
        self.answer: object = {"status": "success", "data": {"as_of": 1, "events": [
            {"isin": ISIN, "kind": "split", "ex_day": 20261208, "ratio": "1:2"}]}}  # fmt: skip

    def __call__(self, request: httpx.Request) -> httpx.Response:
        message = open_sealed(self.fernet, request.content, op="splits", seen=self.nonces)
        self.calls.append((str(request.url), message["principal"]))
        if self.status == 0:
            raise httpx.ConnectError("refused")
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return httpx.Response(self.status, text=text)


def link_to(portfolio: Portfolio, refusal=lambda url: None) -> SplitsLink:
    client = httpx.AsyncClient(transport=httpx.MockTransport(portfolio))
    return SplitsLink("http://127.0.0.1:5583", client, portfolio.fernet, refusal=refusal)


def test_it_is_asked_at_start_then_once_a_day_from_0805(caplog):
    async def scenario():
        portfolio = Portfolio(Fernet(Fernet.generate_key()))
        link = link_to(portfolio)
        asked = []
        for day, hour, minute in ((7, 7, 0), (7, 7, 30), (7, 8, 4), (7, 8, 5), (7, 8, 6), (7, 20, 0),
                                  (8, 8, 0), (8, 8, 5), (8, 12, 0)):  # fmt: skip
            before = len(portfolio.calls)
            await link.refresh(at(hour, minute, day=date(2026, 12, day)))
            if len(portfolio.calls) > before:
                asked.append((day, hour, minute))
        assert asked == [(7, 7, 0), (7, 8, 5), (8, 8, 5)]
        assert portfolio.calls[0] == ("http://127.0.0.1:5583/v1/splits", "sudarshan-alerts")
        assert link.splits == {ISIN: (HALVED,)} and link.state == "ok"

    with caplog.at_level(logging.INFO, logger="sudarshan.alerts.market"):
        asyncio.run(scenario())
    assert [r.message for r in caplog.records if "portfolio" in r.message] == [
        "splits and bonuses read from the portfolio: 1 shares"]  # fmt: skip


@pytest.mark.parametrize("status, answer, level", [
    (0, {}, "WARNING"),
    (200, "not json", "WARNING"),
    (200, {"status": "success", "data": {"enabled": False}}, "INFO"),
    (501, {"status": "error", "code": "not_ready", "message": "x"}, "INFO"),
    (403, {"status": "error", "code": "forbidden", "message": "x"}, "WARNING"),
])  # fmt: skip
def test_what_cannot_be_read_keeps_the_last_answer_and_is_asked_again_in_ten_minutes(
        status, answer, level, caplog):  # fmt: skip
    async def scenario():
        portfolio = Portfolio(Fernet(Fernet.generate_key()))
        link = link_to(portfolio)
        await link.refresh(at(9, 0, day=date(2026, 12, 7)))
        portfolio.status, portfolio.answer = status, answer
        for minute in (5, 6, 14, 15):  # Tuesday from 08:05
            await link.refresh(at(8, minute))
        assert len(portfolio.calls) == 3  # 08:05 and 08:15
        assert link.splits == {ISIN: (HALVED,)}  # Monday's answer names Tuesday already

    with caplog.at_level(logging.INFO, logger="sudarshan.alerts.market"):
        asyncio.run(scenario())
    said = [r.levelname for r in caplog.records if "from the portfolio:" in r.message]
    assert said == ["INFO", level]  # read once, then why not, once


def test_nothing_is_sent_to_a_port_another_program_holds():
    async def scenario():
        portfolio = Portfolio(Fernet(Fernet.generate_key()))
        link = link_to(portfolio, refusal=lambda url: "another program holds the port")
        await link.refresh(at(9, 0))
        assert portfolio.calls == [] and link.splits == {}

    asyncio.run(scenario())


def test_the_portfolio_is_asked_on_this_server_only():
    env = {"SUDARSHAN_MARKET_ALERTS": "on"}
    assert MarketSettings.from_env(env).portfolio_url == "http://127.0.0.1:5583"
    for bad in ("http://10.0.0.5:5583", "https://127.0.0.1:5583", "ftp://127.0.0.1"):
        with pytest.raises(ValueError, match="SUDARSHAN_ALERTS_PORTFOLIO_URL"):
            MarketSettings.from_env(env | {"SUDARSHAN_ALERTS_PORTFOLIO_URL": bad})


# ---- the running service -------------------------------------------------------------------------


class Held:
    """What the link holds, without a portfolio."""

    def __init__(self, held):
        self.splits = held

    async def refresh(self, now: int) -> None:
        pass


SPLIT_SBIN = {SBIN.partition("|")[2]: (Split(20261021, "split", "1:10"),)}
WORDS = ("SBIN was split 1:10 on 21 Oct; this alert was set before it. Set its level again, or "
         "restart it to keep this one")  # fmt: skip


def test_on_the_ex_date_its_alerts_stop_before_the_open_and_the_owner_is_told_once(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 19, 11, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as openalgo:
            settings = alerts(openalgo)
            create(settings, clock())
            create(settings, clock(), params={"op": "crosses_below", "level": "780"})
            create(settings, clock(), kind="move",
                   params={"base": "close", "direction": "down", "percent": "3"})  # fmt: skip
            clock.at = ist(2026, 10, 21, 8, 5)
            office, rt, task = await pushed(settings, feed, clock)
            rt.splits = Held(SPLIT_SBIN)
            rt._daily_wake.set()
            await wait_until(lambda: record(settings, "alert", 2)["status"] == "stopped")
            assert [record(settings, "alert", n)["status"] for n in (1, 2, 3)] == [
                "stopped", "stopped", "active"]  # fmt: skip
            assert record(settings, "alert", 1)["status_reason"] == WORDS
            assert [one.id for one in rt.book.alerts()] == [3]

            def cards():
                briefs = [b for state in items(openalgo, STATE_EVENT) for b in state["alerts"]]
                return {b["id"]: b["status_reason"] for b in briefs}

            await wait_until(lambda: cards() == {1: WORDS, 2: WORDS})  # the open apps' cards
            await wait_until(lambda: any("stopped" in m for m in openalgo.messages))
            rt._daily_wake.set()
            await asyncio.sleep(0.3)
            told = [line for m in openalgo.messages for line in m.split("\n") if "stopped" in line]
            assert told == ["2 alerts on SBIN stopped. The share was split 1:10 on 21 Oct, after they "
                            "were set. Set their levels again on the Alerts page."]  # fmt: skip
            # the open at a tenth of the price: nothing fires on the old levels
            clock.at = ist(2026, 10, 21, 9, 15, 1)
            await feed.send_health()
            await wait_until(lambda: rt._health.heard_at == ms(clock()))
            while rt.last_frame(SBIN) is None:
                await feed.tick(SBIN, 80.0, cp=80.0)
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.1)
            assert record(settings, "events") == []
            # restarted as it is: the owner has seen it, and it is not stopped a second time
            again = await office.call("update", {"id": 2, "action": "restart",
                                                 "version": record(settings, "alert", 2)["version"]})  # fmt: skip
            assert again["status"] == "active"
            await asyncio.sleep(0.3)
            assert record(settings, "alert", 2)["status"] == "active"
            await closed(rt, task)

    asyncio.run(scenario())


def test_without_the_portfolios_key_nothing_is_asked_or_stopped(alerts, quick):
    async def scenario():
        clock = Clock(ist(2026, 10, 21, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as openalgo:
            settings = alerts(openalgo)
            create(settings, clock())
            rt, task = await started(settings, feed, clock)
            assert rt.splits is None
            await stopped(rt, task)
            assert record(settings, "alert", 1)["status"] == "active"

    asyncio.run(scenario())
