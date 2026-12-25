"""Alerts that cannot be judged: when the owner is told, and what the page and /health say (M10.2).

The rule first, on its own (unjudged.py), then through the whole runtime with the fakes of the feed and
of OpenAlgo; the clock is the test's own.
"""

from __future__ import annotations

import pytest
from alerts_fakes import FakeOpenAlgo, ist, wait_until
from market_fakes import FakeFeed
from test_market_chain_desk import (  # noqa: F401 (master: a fixture)
    NIFTY,
    PCR,
    figures,
    followed,
    index_at,
    master,
    options,
)
from test_market_chain_desk import on as chain_on
from test_market_desk import closed, draft, run
from test_market_position_desk import (  # noqa: F401 (soon: a fixture)
    DRAFT,
    KEY,
    card,
    holds,
    on,
    soon,
)
from test_market_runtime import Clock
from test_market_runtime import heard as goes_by

from sudarshan.alerts import phone_words
from sudarshan.alerts.market import chain, engine, volume, words
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import MODULES, position
from sudarshan.alerts.market.store import MarketStore, UnknownPrincipal
from sudarshan.alerts.market.unjudged import NO_CAUSE, News, Unjudged, cause_of

DAY, MINUTE = 20261228, 60


class Watch:
    """The rule stepped once a second: ``for_(seconds, {alert: cause or None})``."""

    def __init__(self):
        self.rule, self.now, self.day = Unjudged(), 0, DAY
        self.active = {1, 2, 3}

    def for_(self, seconds, found):
        told = []
        for _ in range(seconds):
            self.now += 1000
            told += self.rule.step(self.now, self.day, found, self.active)
        return told


def test_five_minutes_and_then_once_and_once_more_when_it_is_judged_again():
    watch = Watch()
    assert watch.for_(5 * MINUTE, {1: "books", 2: None}) == []
    assert watch.for_(1, {1: "books", 2: None}) == [News("books", False, (1,), 1000)]
    assert watch.for_(60 * MINUTE, {1: "books", 2: None}) == []
    assert watch.for_(MINUTE, {1: None, 2: None}) == []  # a minute, so that a flicker is no news
    back = 3_902_000
    assert watch.for_(1, {1: None, 2: None}) == [News("books", True, (1,), 1000, back)]
    assert watch.for_(60 * MINUTE, {1: None}) == []


def test_one_message_for_one_cause_whatever_the_number_of_alerts():
    watch = Watch()
    watch.for_(4 * MINUTE, {1: "chain NIFTY", 3: "books"})
    assert watch.for_(3 * MINUTE, {1: "chain NIFTY", 2: "chain NIFTY", 3: "books"}) == [
        News("chain NIFTY", False, (1, 2), 1000), News("books", False, (3,), 1000)]  # fmt: skip
    # both judged again for a minute: the second message waits for the last of them
    assert watch.for_(3 * MINUTE, {1: None, 2: "chain NIFTY", 3: "books"}) == []
    [again] = watch.for_(2 * MINUTE, {1: None, 2: None, 3: "books"})
    assert (again.cause, again.again, again.alerts) == ("chain NIFTY", True, (1, 2))


def test_one_pair_a_day_for_a_cause_and_a_new_one_the_next_day():
    watch = Watch()
    assert len(watch.for_(10 * MINUTE, {1: "mode"})) == 1
    assert len(watch.for_(10 * MINUTE, {1: None})) == 1
    assert watch.for_(60 * MINUTE, {1: "mode"}) + watch.for_(10 * MINUTE, {1: None}) == []
    watch.day += 1
    assert [n.again for n in watch.for_(10 * MINUTE, {1: "mode"})] == [False]


def test_a_flicker_is_no_news_and_the_second_message_stays_owed():
    watch = Watch()
    watch.for_(6 * MINUTE, {1: "books"})
    for _ in range(5):
        assert watch.for_(40, {1: None}) + watch.for_(5, {1: "books"}) == []
    assert [n.again for n in watch.for_(2 * MINUTE, {1: None})] == [True]


def test_another_cause_after_the_one_told_has_five_minutes_of_its_own_and_one_end():
    watch = Watch()
    watch.for_(6 * MINUTE, {1: "mode"})
    assert watch.for_(5 * MINUTE, {1: "books"}) == []
    assert watch.for_(1, {1: "books"}) == [News("books", False, (1,), 361_000)]
    over = watch.for_(2 * MINUTE, {1: None})
    assert [(n.cause, n.alerts) for n in over] == [("mode", ()), ("books", (1,))]


def test_a_cause_that_changes_before_it_is_told_counts_on():
    watch = Watch()
    watch.for_(4 * MINUTE, {1: "books"})
    assert watch.for_(MINUTE + 1, {1: "held"}) == [News("held", False, (1,), 1000)]


def test_only_the_alerts_own_open_session_counts():
    watch = Watch()
    watch.for_(4 * MINUTE, {1: "books"})
    assert watch.for_(60 * MINUTE, {}) == []  # the feed paused, or the session closed
    assert watch.for_(MINUTE, {1: "books"}) == []
    assert len(watch.for_(2, {1: "books"})) == 1
    watch.now += 3_600_000  # a clock that jumped counts for seconds
    watch.rule.days.clear()
    watch.rule._runs.clear()
    assert watch.for_(4 * MINUTE, {1: "books"}) == []


def test_an_alert_that_is_no_more_is_owed_nothing():
    watch = Watch()
    watch.for_(6 * MINUTE, {1: "books"})
    watch.active = {2}  # it fired as soon as it was judged, or was deleted
    assert watch.for_(1, {}) == [News("books", True)]
    assert watch.for_(MINUTE, {}) == [] and watch.rule.owed == {}


def test_what_was_told_is_kept_across_a_restart(tmp_path):
    store = MarketStore(tmp_path / "market.db", ("owner",))
    try:
        assert store.unjudged("owner") == ({}, {})
        store.set_seen("owner", 5)
        store.set_unjudged("owner", "chain NIFTY", DAY, {1: 1000, 22: 2000})
        store.set_unjudged("owner", "no_prices", DAY, {3: 3000})
        store.set_unjudged("owner", "no%prices", DAY - 1, {})  # no wildcard reaches another's rows
        assert store.unjudged("owner") == (
            {"chain NIFTY": DAY, "no_prices": DAY, "no%prices": DAY - 1},
            {"chain NIFTY": {1: 1000, 22: 2000}, "no_prices": {3: 3000}})  # fmt: skip
        store.set_unjudged("owner", "chain NIFTY", DAY, {})
        assert store.unjudged("owner")[1] == {"no_prices": {3: 3000}} and store.seen("owner") == 5
        with pytest.raises(UnknownPrincipal):
            store.unjudged("someone")
    finally:
        store.close()


# ---- causes and words ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "code,cause",
    [
        (position.UNREAD, "books"), (position.FAILED, "books"), (position.BEHIND, "held"),
        (position.MISSING, "held"), (position.APP_ANALYZE, position.APP_ANALYZE),
        (position.ORDERS_DOWN, "orders"), (chain.LATE, "chain NIFTY"), (chain.FIRST, "chain NIFTY"),
        (chain.NO_LIST, chain.NO_LIST), (MODULES["vix_rank"].UNREAD, "history"),
        (MODULES["prev_day"].UNREAD, "history"), (volume.WARMING, None), ("no_quote", None),
        ("waiting_iv", "waiting_iv"),
    ],
)  # fmt: skip
def test_the_cause_a_reason_counts_under(code, cause):
    assert cause_of("NIFTY", code) == cause


def test_every_reason_left_out_is_one_a_card_can_say():
    for code in NO_CAUSE:
        assert words.note_words(engine.Reason(code, 1_000_000))


def test_the_two_messages_and_the_head_line():
    at = int(ist(2026, 12, 28, 10, 0).timestamp() * 1000)
    analyze = engine.Reason(position.APP_ANALYZE, None)
    assert words.not_judged(1, ["NIFTY 29 DEC 26000 CE"], at, analyze) == (
        "Not checked: 1 alert on NIFTY 29 DEC 26000 CE since 10:00 IST: the app is in Analyze mode, so "
        "your Live positions cannot be read. You are told once when it is checked again.")  # fmt: skip
    failed = engine.Reason(position.FAILED, at)
    assert words.not_judged(3, ["NIFTY", "SBIN"], at, failed) == (
        "Not checked: 3 alerts on NIFTY and SBIN since 10:00 IST: your positions could not be read. They "
        "are asked for again every 15 seconds. You are told once when they are checked again.")  # fmt: skip
    unread = engine.Reason(MODULES["vix_rank"].UNREAD, None)
    assert ": waiting for India VIX's daily closes" in words.not_judged(1, ["INDIAVIX"], at, unread)
    back = at + 80 * 60_000
    assert words.judged_again(12, ["INFY", "TCS", "SBIN", "ITC"], at, back) == (
        "Checked again: 12 alerts on INFY, TCS and 2 more, since 11:20 IST. They were not checked from "
        "10:00.")  # fmt: skip
    assert words.judged_again(1, ["SBIN"], at, at + 86_400_000).endswith(
        "It was not checked from 10:00 on 28 Dec.")  # fmt: skip
    assert words.watching(5, 0) == "Watching · Real-time"
    assert words.watching(5, 1) == "Watching 5 · not checking 1"
    assert words.watching(0, 1) == "Not checking 1 alert · its card says why"
    assert words.watching(0, 2) == "Not checking 2 alerts · their cards say why"


def test_on_the_phone_each_has_a_title_of_its_own():
    reason = engine.Reason(chain.LATE, (1, 42))
    at = int(ist(2026, 12, 28, 10, 0).timestamp() * 1000)
    first = phone_words.market_pause(words.not_judged(1, ["NIFTY"], at, reason), at)
    assert first["title"] == "Some market alerts are not checked"
    assert first["line"].startswith("1 alert on NIFTY since 10:00 IST: ")
    second = phone_words.market_pause(words.judged_again(1, ["NIFTY"], at, at + 60_000), at)
    assert second["title"] == "Market alerts are checked again"


# ---- through the runtime ---------------------------------------------------------------------------


def head(office, rt) -> dict:
    return office.engine_line(rt.now_ms())


async def analyze(notify, rt, office, on: bool) -> None:
    """The app's mode changes, and the job that reads the books (it runs on real time) has seen it."""
    notify.analyze = on
    rt.positions._ask(rt.now_ms())
    await wait_until(lambda: (rt.why_not(rt.alert(1), rt.now_ms()) is not None) == on)


async def minutes(rt, feed, clock, count: int) -> None:
    """Minutes of the session, the clock job stepping every 5 seconds of them."""
    for _ in range(count * 12):
        await goes_by(rt, feed, clock, 5, 5)
        await wait_until(lambda: rt.unjudged._at == rt.now_ms())


def test_the_app_in_analyze_mode_is_told_once_for_both_alerts_and_when_it_is_over(
    alerts,
    quick,
    soon,  # noqa: F811
):
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, _ = await on(alerts(notify), feed, clock)
            for side in ("loss", "profit"):
                params = DRAFT["params"] | {"side": side, "amount": "2000"}
                await office.call("create", {"alert": DRAFT | {"params": params}})
            made = await office.call("create", {"alert": draft()})
            price = rt.alert(made["id"]).key
            await wait_until(lambda: feed.follows(price) and feed.follows(KEY))
            await feed.tick(price, 90.0)
            await feed.tick(KEY, 100.0)
            await wait_until(lambda: head(office, rt)["line"] == "Watching · Real-time")
            await analyze(notify, rt, office, True)
            await minutes(rt, feed, clock, 4)
            assert head(office, rt) == {"code": "partly", "real_time": True,
                                        "line": "Watching 1 · not checking 2"}  # fmt: skip
            assert notify.messages == []
            await minutes(rt, feed, clock, 20)
            [told] = notify.messages
            assert (
                "Not checked: 2 alerts on NIFTY 29 DEC 26000 CE since 10:00 IST: the app is in Analyze "
                "mode, so your Live positions cannot be read. You are told once when they are checked "
                "again." in told
            )
            await analyze(notify, rt, office, False)
            await minutes(rt, feed, clock, 3)
            assert len(notify.messages) == 2
            assert (
                "Checked again: 2 alerts on NIFTY 29 DEC 26000 CE, since 10:24 IST. They were not "
                "checked from 10:00." in notify.messages[1]
            )
            assert head(office, rt)["line"] == "Watching · Real-time"
            await analyze(notify, rt, office, True)  # later: the cards and the head line say it
            await minutes(rt, feed, clock, 15)
            assert len(notify.messages) == 2
            state = await office.call("state", {})
            assert state["engine"]["line"] == "Watching 1 · not checking 2"
            assert card(state)["check"]["line"].startswith(
                "Not checking: the app is in Analyze mode"
            )
            await closed(rt, task)

    run(scenario)


def test_an_option_that_stays_silent_is_told_and_counted_for_health(alerts, quick, master):  # noqa: F811
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            settings = alerts(notify)
            office, rt, task = await chain_on(settings, feed, clock, master)
            await office.call("create", {"alert": PCR})
            await index_at(feed, 26_000)
            legs, quiet = options(25_500, 26_500), "NSE_FO|29DEC2625500PE"
            await followed(feed, legs)
            for _ in range(8):
                await feed.tick(NIFTY, 26_000)
                await figures(feed, legs, 1000, 1100, without=[quiet])
                await minutes(rt, feed, clock, 1)
            [told] = notify.messages
            assert (
                "Not checked: 1 alert on NIFTY since 10:00 IST: waiting for 1 of the 42 options nearest "
                "the money to send its figures. You are told once when it is checked again." in told
            )
            assert head(office, rt)["line"] == "Not checking 1 alert · its card says why"
            assert office.health()["chain_unjudged_minutes"] == {"NIFTY": 8}
            await closed(rt, task)
            # the service starts again: the first message is not sent twice, the second is still owed
            office, rt, task = await chain_on(settings, feed, clock, master)
            await index_at(feed, 26_000)
            await followed(feed, legs)
            for _ in range(7):
                await feed.tick(NIFTY, 26_000)
                await figures(feed, legs, 1000, 1100, without=[quiet])
                await minutes(rt, feed, clock, 1)
            assert len(notify.messages) == 1
            await feed.tick(NIFTY, 26_000)
            await feed.tick(quiet, 10.0, oi=1100)
            await minutes(rt, feed, clock, 2)
            assert len(notify.messages) == 2
            assert "Checked again: 1 alert on NIFTY, since 10:15 IST." in notify.messages[1]
            assert "It was not checked from 10:00." in notify.messages[1]
            await closed(rt, task)

    run(scenario)


def test_the_pause_of_the_feed_keeps_its_own_messages(alerts, quick, soon):  # noqa: F811
    async def scenario():
        clock = Clock(ist(2026, 12, 28, 10, 0))
        async with FakeFeed(clock) as feed, FakeOpenAlgo() as notify:
            holds(notify, 65, 0, 100, ("BUY", 65))
            office, rt, task, _ = await on(alerts(notify), feed, clock)
            await office.call("create", {"alert": DRAFT})
            await wait_until(lambda: feed.follows(KEY))
            await wait_until(lambda: head(office, rt)["line"] == "Watching · Real-time")
            await analyze(notify, rt, office, True)
            await minutes(rt, feed, clock, 2)
            feed.health |= {"state": "backoff", "subscriptions_live": False}
            await wait_until(lambda: rt._open is not None)
            await minutes(rt, feed, clock, 10)
            [told] = notify.messages
            assert told.splitlines()[1].startswith("Market alerts paused since ")
            assert rt.unjudged._runs[1].spent <= 2 * 60_000
            await closed(rt, task)

    run(scenario)


def test_a_reason_with_a_detail_and_one_without_read_alike():
    assert Waiting(position.FAILED, 1) != position.FAILED  # the runtime unpacks both (why_not)
