"""The reader of past days (history/reader.py) against a made-up feed that is slow, refuses, answers
half, cuts its answers and dies in the middle: what is asked, what is kept, and what it says.

The reader's clock is the test's own, so a night passes in a moment; the feed's port is on this
machine and no other host is reached."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import past_fakes as pf
import pytest
from past_fakes import (
    BANKNIFTY,
    NIFTY,
    VIX,
    FakeFeed,
    FakeMaster,
    Reply,
    Split,
    governor_says,
    ms,
    upstox_says,
)

from sudarshan.feed.rest import MarketHours
from sudarshan.screener import store as store_module
from sudarshan.screener.history import book as past_book
from sudarshan.screener.history import governor, reader, rows, settle
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.tests.fdwatch import FdWatch

SHARES = [f"NSE_EQ|INE{n:03d}A01010" for n in range(3)]
EVERYONE = [NIFTY, BANKNIFTY, VIX, *SHARES]
EVENING = ms(2026, 12, 22, 16, 10)


@pytest.fixture
def store(tmp_path):
    made = ScreenerStore(tmp_path / "screener.db")
    yield made
    made.close()
    store_module.stop()


@pytest.fixture
def calendar(tmp_path):
    return pf.calendar_at(tmp_path)


class Run:
    """A reader on its own clock: ``until`` steps it through the time it asks to wait. The switch
    is read off the made-up feed itself unless ``polls``: a night of polls takes its time."""

    def __init__(self, store, feed, calendar, *, at=EVENING, master=None, polls=False, **kw):
        self.now, self.changes, self.feed = at, 0, feed
        self.reader = reader.Reader(
            store, governor.Governor(feed.url), calendar=calendar, hours=MarketHours(calendar),
            clock=lambda: self.now, master=master or FakeMaster(), changed=self._changed, **kw,
        )  # fmt: skip
        if not polls:
            self.reader.governor.switched_on = self._switched_on

    async def _switched_on(self) -> bool | None:
        return self.feed.on if self.feed.listens else None

    def _changed(self) -> None:
        self.changes += 1

    async def __aenter__(self) -> Run:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.reader.aclose()

    async def until(self, at: int) -> None:
        while self.now < at:
            self.now += max(100, int(await self.reader.step() * 1000))

    def read(self, key: str) -> rows.Read:
        return self.reader.book.reads()[key]


def held(store, key: str) -> list[int]:
    return [day.session for day in store.read(OWNER, lambda tx: rows.days_of(tx, key))]


def go(scenario) -> None:
    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_an_evening_reads_everybody_once_and_the_next_one_goes_on_from_there(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 22, 0))
            assert feed.keys() == EVERYONE, "the index first, everybody once"
            assert {ask[1:] for ask in feed.asked} == {("2024-06-05", "2026-12-22")}
            for key in EVERYONE:
                read = run.read(key)
                assert (read.state, read.complete_to, read.trouble) == (rows.OK, 20261222, None)
                assert held(store, key) == pf.sessions(calendar, 20240605, 20261222)[-620:]
            sent = feed.headers[0]
            assert sent["x-sudarshan-client"] == "sudarshan-screener"
            assert sent["x-sudarshan-priority"] == "bulk"
            assert run.reader.status() == {
                "switch": "on", "up_to": 20261222, "wanted": 6, "ready": 6, "waiting": 0,
                "failed": 0, "none": 0, "to_read": 0, "left_out": 0, "in_trouble": [],
                "requests": 6,
                "candles_15": {"wanted": 5, "ready": 5, "sessions": 90, "in_trouble": [],
                               "requests": 25},
                "option_chains": {"sessions": 0, "last": None, "to_keep": 0, "failed": 0},
            }  # fmt: skip
            # the next day: nothing in the morning (nothing is missing), all again in the evening
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 16, 9))
            assert len(feed.asked) == 6
            await run.until(ms(2026, 12, 23, 17, 0))
            assert feed.keys()[6:] == EVERYONE
            assert held(store, SHARES[0])[-2:] == [20261222, 20261223]

    go(scenario)


def test_switched_off_nothing_is_asked_kept_or_shown(store, calendar):
    async def scenario():
        async with (
            FakeFeed(calendar, on=False) as feed,
            Run(store, feed, calendar, polls=True) as run,
        ):
            await run.until(ms(2026, 12, 22, 16, 40))
            assert feed.asked == [] and 28 <= feed.polls <= 31, "only the switch is asked for"
            assert run.reader.status() == {"switch": "off"} and run.changes == 0
            assert store.read(OWNER, rows.counts) == {"days": 0, "instruments": 0}
            assert not run.reader.book.on

    go(scenario)


def test_the_switch_turned_while_it_runs(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, polls=True) as run:
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.changes == 1 and len(run.reader.book) == 6
            feed.on = False
            await run.until(ms(2026, 12, 22, 17, 2))
            assert run.changes == 2 and len(run.reader.book) == 0 and not run.reader.book.on
            assert store.read(OWNER, rows.counts)["instruments"] == 6, "the days stay in the store"
            feed.on = True
            await run.until(ms(2026, 12, 22, 17, 4))
            assert run.changes == 3 and len(run.reader.book) == 6
            assert len(feed.asked) == 6, "and are not asked for again"

    go(scenario)


def test_a_restart_knows_the_switch_and_the_days_before_the_feed_answers(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed:
            async with Run(store, feed, calendar) as run:
                await run.until(ms(2026, 12, 22, 17, 0))
            await feed.stop()
            async with Run(store, feed, calendar, at=ms(2026, 12, 23, 9, 20), polls=True) as again:
                await again.reader.step()
                assert again.reader.book.on and len(again.reader.book) == 6
                assert again.reader.status()["ready"] == 6
            await feed.start()

    go(scenario)


def test_a_restart_in_the_middle_goes_on_where_it_stopped(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed:
            async with Run(store, feed, calendar) as run:
                while len(feed.asked) < 4:
                    run.now += max(100, int(await run.reader.step() * 1000))
            assert store.read(OWNER, rows.counts)["instruments"] == 4
            async with Run(store, feed, calendar, at=run.now) as again:
                await again.until(ms(2026, 12, 22, 17, 0))
            assert feed.keys() == EVERYONE, "nobody is asked twice"

    go(scenario)


def test_a_stop_while_an_answer_is_on_its_way_loses_only_that_one(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.reader.step()
            feed.replies.append(Reply(delay_s=2))
            task = asyncio.create_task(run.reader.step())
            await asyncio.sleep(0.2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert store.read(OWNER, rows.counts)["instruments"] == 1
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.status()["ready"] == 6

    go(scenario)


def test_upstox_has_not_published_the_day_yet(store, calendar):
    """The index says so for everybody: one request every two hours in the evening, and the rest
    in the morning."""

    async def scenario():
        async with (
            FakeFeed(calendar, published=20261221) as feed,
            Run(store, feed, calendar) as run,
        ):
            await run.until(ms(2026, 12, 22, 23, 0))
            assert feed.keys() == [NIFTY] * 4  # 16:10, 18:10, 20:10, 22:10
            read = run.read(NIFTY)
            assert (read.state, read.trouble) == (rows.WAITING, settle.LATE)
            assert read.complete_to == 20261221, "what came is kept"
            await run.until(ms(2026, 12, 23, 6, 50))
            assert feed.keys()[4:] == [NIFTY], "and asked again at 06:30"
            feed.published = 20261222
            await run.until(ms(2026, 12, 23, 8, 30))
            assert feed.keys()[5:] == EVERYONE
            assert run.reader.status()["ready"] == 6

    go(scenario)


def test_one_share_is_published_late(store, calendar):
    late = SHARES[1]

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:

            def answer(key, first, last):
                if key != late:
                    return feed.whole(key, first, last)
                feed.published = 20261221
                try:
                    return feed.whole(key, first, last)
                finally:
                    feed.published = 20261222

            feed.answer = answer
            await run.until(ms(2026, 12, 22, 17, 0))
            read = run.read(late)
            assert (read.state, read.trouble) == (rows.WAITING, settle.LATE)
            assert read.complete_to == 20261221
            assert run.reader.status()["in_trouble"] == ["SHARE001"]
            assert len(feed.asked) == 6
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 22, 18, 20))
            assert feed.keys()[6:] == [late] and run.read(late).complete_to == 20261222

    go(scenario)


def without(feed, session: str):
    """The feed's answer with no candle of ``session`` for a share; the indices have it."""

    def answer(key, first, last):
        found = feed.candles(key, first, last)
        if not key.startswith("NSE_INDEX"):
            found = [row for row in found if not row[0].startswith(session)]
        return pf.upstox_says(200, {"status": "success", "data": {"candles": found}})

    return answer


def test_a_special_session_upstox_gives_for_the_index_alone(store, tmp_path):
    """v0.27.0 review 4: a Saturday session with a day candle for the indices and none for the
    shares. Every F&O share waited for it through Sunday and Monday morning, and read "past days
    end on Friday" all Monday."""
    calendar = pf.calendar_at(tmp_path, extra="2026-12-05 10:00-11:30  # a special session\n")

    async def scenario():
        at = ms(2026, 12, 5, 16, 10)
        async with (
            FakeFeed(calendar, published=20261205) as feed,
            Run(store, feed, calendar, at=at) as run,
        ):
            feed.answer = without(feed, "2026-12-05")
            await run.until(ms(2026, 12, 5, 23, 0))
            assert run.read(NIFTY).complete_to == 20261205
            for share in SHARES:  # that evening it may only be late: waited for
                read = run.read(share)
                assert (read.state, read.trouble) == (rows.WAITING, settle.LATE)
                assert read.complete_to == 20261204
            asked = len(feed.asked)
            await run.until(ms(2026, 12, 7, 8, 30))
            assert feed.keys()[asked:] == SHARES, "once more each on Sunday, and no more"
            for share in SHARES:
                read = run.read(share)
                assert (read.state, read.trouble) == (rows.OK, None)
                assert read.complete_to == 20261205 and held(store, share)[-1] == 20261204
            monday = past_book.Today(20261207, 20261205, ms(2026, 12, 7, 9, 30),
                                     ms(2026, 12, 11, 15, 30))  # fmt: skip
            joined = run.reader.book.join(SHARES[0], pf_series(), monday)
            assert int(joined.days.session[-1]) == 20261204, "judged on Monday, from Friday's days"

    go(scenario)


def test_an_ordinary_session_a_share_lacks_is_waited_for_the_morning_after_too(store, calendar):
    """The other side of review 4: on an ordinary session a share with derivatives has a candle,
    so one without it is late, and its days are not called complete."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer = without(feed, "2026-12-22")
            await run.until(ms(2026, 12, 23, 8, 30))
            assert run.read(NIFTY).complete_to == 20261222
            for share in SHARES:
                read = run.read(share)
                assert (read.state, read.trouble) == (rows.WAITING, settle.LATE)
                assert read.complete_to == 20261221
            feed.answer = feed.whole
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 17, 0))
            assert all(run.read(share).complete_to == 20261223 for share in SHARES)

    go(scenario)


@pytest.mark.parametrize(
    ("reply", "asked_again_after_s"),
    [
        (governor_says("busy", retry=90), 90),
        (governor_says("rate-limited", retry=60), 60),
        (governor_says("restarting"), 60),
        (governor_says("bulk-hours", retry=300), 300),
        (governor_says("token"), 600),
        (pf.upstox_says(401), 600),
        (pf.upstox_says(429), 60),
        (Reply(401, b"{}"), 1800),  # the feed does not take this service's key
        (governor_says("client", 403, None), 1800),
    ],
    ids=["busy", "slowed", "restarting", "hours", "token", "token-refused", "429", "key", "client"],
)
def test_a_refusal_on_the_way_there_rests_the_pass_and_counts_against_nobody(
    store, calendar, reply, asked_again_after_s
):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            while len(feed.asked) < 3:
                run.now += max(100, int(await run.reader.step() * 1000))
            feed.replies.append(reply)
            await run.reader.step()
            refused_at = run.now
            assert feed.keys()[-1] == SHARES[0] and SHARES[0] not in run.reader.book.reads()
            await run.until(refused_at + (asked_again_after_s - 1) * 1000)
            assert len(feed.asked) == 4
            await run.until(refused_at + (asked_again_after_s + 60) * 1000)
            assert feed.keys()[3:] == [SHARES[0], *SHARES]
            assert run.reader.status()["ready"] == 6

    go(scenario)


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        (governor_says("no-answer", 504, None), governor.SILENT),
        (pf.upstox_says(500), governor.SILENT),
        (governor_says("too-large", 502, None), governor.BROKEN),
        (Reply(200, b'{"status": "success", "data": {"can', {"X-Sudarshan-Waited-Ms": "1"}),
         governor.BROKEN),
        (Reply(200, b"x" * 5000, cut_at=100), governor.SILENT),
        (pf.upstox_says(200, {"status": "success", "data": {"candles": [["2026-12-22", 1]]}}),
         governor.BROKEN),
        (pf.upstox_says(400), governor.REFUSED),
    ],
    ids=["no-answer", "500", "too-large", "half-json", "cut", "half-row", "unknown-there"],
)  # fmt: skip
def test_a_failure_of_one_instrument_is_its_own_and_the_others_go_on(store, calendar, reply, kind):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            while len(feed.asked) < 3:
                run.now += max(100, int(await run.reader.step() * 1000))
            feed.replies.append(reply)
            await run.until(ms(2026, 12, 22, 16, 13))
            assert feed.keys()[3:] == SHARES
            read = run.read(SHARES[0])
            assert (read.trouble, read.tries, read.complete_to) == (kind, 1, 0)
            assert held(store, SHARES[0]) == []
            await run.until(ms(2026, 12, 22, 16, 20))
            refused = kind == governor.REFUSED
            assert feed.keys()[6:] == ([] if refused else [SHARES[0]]), (
                "five minutes, or half a day"
            )
            assert run.read(SHARES[0]).state == (rows.REFUSED if refused else rows.OK)

    go(scenario)


def test_half_an_answer_never_takes_the_place_of_the_whole(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 17, 0))
            whole = held(store, SHARES[0])
            feed.published = 20261223
            feed.answer = lambda key, first, last: (
                feed.half(key, first, last) if key == SHARES[0] else feed.whole(key, first, last)
            )
            await run.until(ms(2026, 12, 23, 23, 0))
            read = run.read(SHARES[0])
            assert (read.trouble, read.tries, read.complete_to) == (settle.CUT, 3, 20261222)
            assert held(store, SHARES[0]) == whole
            assert feed.keys().count(SHARES[0]) == 4, "after the third it is left for the morning"
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 24, 6, 40))
            assert run.read(SHARES[0]).complete_to == 20261223

    go(scenario)


def test_after_three_weeks_off_the_first_evening_reads_everybody(store, calendar):
    """v0.27.0 review 1: the governor off for three weeks, then on. The index's whole answer was
    taken for a part, and nobody was asked behind it until the next day."""

    async def scenario():
        at = ms(2026, 11, 30, 16, 10)
        async with (
            FakeFeed(calendar, published=20261130) as feed,
            Run(store, feed, calendar, at=at) as run,
        ):
            await run.until(ms(2026, 11, 30, 17, 0))
            assert run.read(NIFTY).complete_to == 20261130 and len(held(store, NIFTY)) == 620
            feed.on = False
            await run.until(ms(2026, 11, 30, 17, 5))
            run.now, feed.on, feed.published = ms(2026, 12, 22, 16, 0), True, 20261222
            asked = len(feed.asked)
            await run.until(ms(2026, 12, 22, 17, 0))
            for key in EVERYONE:
                read = run.read(key)
                assert (read.state, read.trouble, read.complete_to) == (rows.OK, None, 20261222)
                assert held(store, key)[-1] == 20261222 and len(held(store, key)) == 620
            assert len(feed.asked) - asked == 6, "everybody once, nobody a second time"

    go(scenario)


@pytest.mark.parametrize(
    "status, indices",
    [(("error", "1"), False), (("pending", None), True), (("success", "2"), False)],
    ids=["failed and emptied", "failed, the old table still there", "emptied, called a success"],
)
def test_a_master_download_that_failed_throws_no_days_away(store, calendar, status, indices):
    """v0.27.0 review 2: only "downloading" kept the list held. A failed download leaves the
    table empty, nobody was wanted any more, and all but the newest hundred lost their days."""

    async def scenario():
        master = FakeMaster(stocks=150)
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            await run.until(ms(2026, 12, 22, 17, 0))
            kept = store.read(OWNER, rows.counts)
            assert kept["instruments"] == 153 and len(run.reader.wanted) == 153
            master.status, master.stocks = status, {}
            if not indices:
                master.index_rows = []
            await run.until(ms(2026, 12, 22, 17, 30))
            assert store.read(OWNER, rows.counts) == kept
            assert len(run.reader.wanted) == 153 and len(run.reader.book) == 153
            assert held(store, NIFTY)[-1] == 20261222

    go(scenario)


def test_the_feed_dies_in_the_middle_and_comes_back(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, polls=True) as run:
            while len(feed.asked) < 2:
                run.now += max(100, int(await run.reader.step() * 1000))
            await feed.stop()
            await run.until(ms(2026, 12, 22, 16, 40))
            assert store.read(OWNER, rows.counts)["instruments"] == 2
            assert run.reader.book.on, "a feed that does not answer says nothing about the switch"
            await feed.start()
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.status()["ready"] == 6 and feed.keys() == EVERYONE

    go(scenario)


def test_upstox_down_for_everybody_rests_the_pass(store, calendar):
    """Not one instrument after the other for hours: four in a row, then ten minutes of quiet."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.reader.step()  # the index had its answer
            feed.answer = lambda *a: pf.upstox_says(503)
            await run.until(ms(2026, 12, 22, 16, 19))
            assert len(feed.asked) == 1 + reader.MISSES_MAX
            await run.until(ms(2026, 12, 22, 17, 0))
            assert len(feed.asked) <= 1 + 5 * reader.MISSES_MAX
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 22, 19, 0))
            assert run.reader.status()["ready"] == 6

    go(scenario)


def test_a_slow_upstox_only_takes_longer(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            kept = feed.answer

            def slowly(key, first, last):
                found = kept(key, first, last)
                found.delay_s = 0.15
                return found

            feed.answer = slowly
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.status()["ready"] == 6

    go(scenario)


def test_the_slot_ends_in_the_middle_and_the_morning_does_the_rest(store, calendar):
    async def scenario():
        late = ms(2026, 12, 22, 22, 59, 58)
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, at=late) as run:
            await run.until(ms(2026, 12, 23, 6, 29))
            done = len(feed.asked)
            assert 1 <= done < 6
            await run.until(ms(2026, 12, 23, 8, 0))
            assert feed.keys() == EVERYONE and run.reader.status()["ready"] == 6
            assert held(store, SHARES[2])[-1] == 20261222

    go(scenario)


def test_nothing_is_asked_while_the_market_needs_upstox(store, calendar):
    async def scenario():
        morning = ms(2026, 12, 23, 8, 30)
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, at=morning) as run:
            await run.until(ms(2026, 12, 23, 16, 10))
            assert feed.asked == []

    go(scenario)


def test_a_split_seen_in_the_day_holds_the_evenings_answer_to_it(store, calendar):
    """A one for ten bonus: too small for the jump rule. The runs saw the exchange's previous
    close, so an evening whose history is not adjusted leaves the days before it unknown, and the
    one that is adjusted brings them back."""
    share = SHARES[0]

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 17, 0))
            close = store.read(OWNER, lambda tx: rows.days_of(tx, share))[-1].c
            await run.until(ms(2026, 12, 23, 9, 0))
            today = past_book.Today(20261223, 20261222, ms(2026, 12, 23, 9, 30),
                                    ms(2026, 12, 24, 15, 30), cp=close * 10 // 11)  # fmt: skip
            none = pf_series()
            why = run.reader.book.join(share, none, today)
            assert why.detail == (past_book.MOVED,)
            await run.until(ms(2026, 12, 23, 9, 5))
            assert run.read(share).seen_session == 20261223, "kept at once, for a restart"

            feed.published = 20261223
            feed.splits[share] = Split(20261223, 11, 10, prices=False)
            await run.until(ms(2026, 12, 23, 17, 0))
            read = run.read(share)
            assert (read.state, read.usable_from, read.why) == (rows.OK, 20261223, "split")

            feed.published = 20261224
            feed.splits[share] = Split(20261223, 11, 10, prices=True, volumes=False)
            await run.until(ms(2026, 12, 24, 17, 0))
            read = run.read(share)
            assert (read.usable_from, read.seen_session) == (None, None)
            assert read.old_shares_to == 20261222, "the volumes still count the old shares"

    go(scenario)


def pf_series():
    from sudarshan.screener.types import DAY, Series

    return Series.of(DAY, [])


def test_a_split_only_the_portfolio_knows_of(store, calendar):
    share = SHARES[2]

    async def scenario():
        listed = {share: (("dividend", 20261222), ("bonus", 20261223))}
        async with (
            FakeFeed(calendar) as feed,
            Run(store, feed, calendar, events=lambda key, now: listed.get(key)) as run,
        ):
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.read(share).why is None
            feed.published = 20261223
            feed.splits[share] = Split(20261223, 11, 10, prices=False)
            await run.until(ms(2026, 12, 23, 17, 0))
            read = run.read(share)
            assert (read.why, read.usable_from, read.seen_close) == ("split", 20261223, None)
            feed.splits[share] = Split(20261223, 11, 10)
            feed.published = 20261224
            await run.until(ms(2026, 12, 24, 17, 0))
            assert run.read(share).usable_from is None

    go(scenario)


#: What an instrument's own answer can be, that says nothing about the others'.
OWN_TROUBLE = {
    "refused": upstox_says(400),
    "silent": upstox_says(500),
    "broken": upstox_says(200, {"status": "success", "data": {"candles": [["x"]]}}),
}


@pytest.mark.parametrize("trouble", OWN_TROUBLE)
def test_niftys_own_trouble_holds_nobody_back(store, calendar, trouble):
    """It is asked first, to see whether Upstox has published the session: refused it was stepped
    over, silent or broken it kept everybody waiting all evening (review of v0.29.0, 3)."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer = lambda key, first, last: (
                OWN_TROUBLE[trouble] if key == NIFTY else feed.whole(key, first, last)
            )
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.read(NIFTY).trouble == trouble
            others = (BANKNIFTY, VIX, *SHARES)
            assert all(run.read(key).complete_to == 20261222 for key in others)
            # it leads again once Upstox answers for it: tomorrow's session is not out yet
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 23, 8, 0))
            assert run.read(NIFTY).complete_to == 20261222 and run.read(NIFTY).trouble is None
            asked = len(feed.asked)
            await run.until(ms(2026, 12, 23, 17, 0))
            assert [ask[0] for ask in feed.asked[asked:]] == [NIFTY]

    go(scenario)


def test_after_an_outage_that_took_everybody_each_is_asked_again(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer = lambda *_: OWN_TROUBLE["silent"]
            await run.until(ms(2026, 12, 22, 19, 0))
            assert {run.read(key).trouble for key in EVERYONE} == {"silent"}
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 22, 21, 0))
            assert all(run.read(key).complete_to == 20261222 for key in EVERYONE)

    go(scenario)


def test_who_is_wanted_the_limit_and_who_is_forgotten(store, calendar, monkeypatch):
    monkeypatch.setattr(reader, "LIMIT", 5)
    monkeypatch.setattr(reader, "KEEP_MORE", 1)
    extra = SimpleNamespace(key="BSE_EQ|INE999A01010", symbol="OTHER", segment="BSE_EQ", cas=False)
    future = SimpleNamespace(key="NSE_FO|1", symbol="X29DEC26FUT", segment="NSE_FO", cas=False)

    async def scenario():
        master = FakeMaster(stocks=1)
        looked_at = [extra, future]
        async with (
            FakeFeed(calendar) as feed,
            Run(store, feed, calendar, master=master, members=lambda: looked_at) as run,
        ):
            await run.until(ms(2026, 12, 22, 17, 0))
            assert feed.keys() == [NIFTY, BANKNIFTY, VIX, SHARES[0], extra.key], "no future"
            master.stocks = {f"SHARE{n:03d}": f"NSE_EQ|INE{n:03d}A01010" for n in range(4)}
            await run.until(ms(2026, 12, 22, 17, 30))
            assert run.reader.status()["left_out"] == 3
            assert [want.key for want in run.reader.wanted] == [NIFTY, BANKNIFTY, VIX, *SHARES[:2]]
            assert extra.key in run.reader.book.reads(), "kept a while: its entries are measured"
            master.stocks = {"SHARE009": "NSE_EQ|INE009A01010"}
            looked_at.clear()
            await run.until(ms(2026, 12, 22, 18, 0))
            assert len(run.reader.book.reads()) == 5, "the older ones are gone"
            assert store.read(OWNER, rows.counts)["instruments"] == 5
            master.status = ("downloading", None)
            await run.until(ms(2026, 12, 22, 18, 30))
            assert len(run.reader.wanted) == 4, "a contract being downloaded changes nothing"

    go(scenario)


def test_a_steady_reading_leaves_no_descriptor_behind(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 16, 30))
            watch = FdWatch()
            for day in (23, 24, 28, 29):
                feed.published = 20261200 + day
                await run.until(ms(2026, 12, day, 17, 0))
            await asyncio.sleep(0.1)
            assert len(feed.asked) == 30
            watch.assert_clean()

    go(scenario)


def test_health_is_plain_data(store, calendar):
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            assert run.reader.status() == {"switch": "not known"}
            await run.until(ms(2026, 12, 22, 16, 12))
            json.dumps(run.reader.status())

    go(scenario)
