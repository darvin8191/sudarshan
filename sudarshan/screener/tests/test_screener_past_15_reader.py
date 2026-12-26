"""The reader's second pass (history/m15_reader.py) against the made-up feed: who is asked for which
month, what a split, a late session, a half answer and a special session make of it, that a stop
loses nothing, and that no half hour holds more than its requests."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import past_fakes as pf
import pytest
from past_fakes import BANKNIFTY, NIFTY, FakeFeed, FakeMaster, Split, governor_says, ms, upstox_says
from test_screener_past_reader import SHARES, Run, calendar, go, store  # noqa: F401  the fixtures

from sudarshan.screener.history import governor as gov
from sudarshan.screener.history import m15, m15_reader, m15_rows, reader, settle
from sudarshan.screener.history.m15_rows import Read15
from sudarshan.screener.history.slots import EVENING, MORNING, Slot
from sudarshan.screener.store import OWNER

#: Everybody the 15-minute candles are kept for: India VIX is not among them.
FIVE = [NIFTY, BANKNIFTY, *SHARES]
MONTHS = [("2026-11-25", "2026-12-22"), ("2026-10-28", "2026-11-24"), ("2026-09-30", "2026-10-27"),
          ("2026-09-02", "2026-09-29"), ("2026-08-19", "2026-09-01")]  # fmt: skip


def held_15(store, key: str) -> list[int]:  # noqa: F811
    return [session for session, _ in store.read(OWNER, lambda tx: m15_rows.sessions_of(tx, key))]


def test_the_first_evening_reads_the_latest_month_of_everybody_first(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 16, 30))
            assert len(feed.asked) == 6, "the daily candles first"
            assert feed.asked_15 == [(key, *month) for month in MONTHS for key in FIVE]
            kept = pf.sessions(calendar, 20260801, 20261222)[-90:]
            assert kept[0] == 20260819 and all(held_15(store, key) == kept for key in FIVE)
            assert run.reader.m15.sessions_ready() == 90
            headers = feed.headers[-1]
            assert headers["x-sudarshan-priority"] == "bulk"
            # nothing more tonight; the next evening one session each
            await run.until(ms(2026, 12, 23, 16, 0))
            assert len(feed.asked_15) == 25
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 16, 40))
            assert feed.asked_15[25:] == [(key, "2026-12-23", "2026-12-23") for key in FIVE]
            assert held_15(store, SHARES[0]) == [*kept[1:], 20261223], "90 sessions, no more"

    go(scenario)


def test_a_stop_in_the_middle_loses_nothing_that_was_answered(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed:
            async with Run(store, feed, calendar) as run:
                while len(feed.asked_15) < 7:
                    run.now += max(100, int(await run.reader.step() * 1000))
            async with Run(store, feed, calendar, at=ms(2026, 12, 22, 16, 50)) as again:
                await again.until(ms(2026, 12, 22, 17, 20))
                assert len(feed.asked) == 6 and len(feed.asked_15) == 25, "no request twice"
                assert len(set(feed.asked_15)) == 25
                assert again.reader.book.usable_m15(SHARES[2]) == 90

    go(scenario)


def test_after_a_split_the_share_is_read_again_whole(store, calendar):  # noqa: F811
    """Five for one on the 23rd, Upstox's history adjusted that evening: until it is read again,
    nothing from before the split is used; then all of it, on the new footing."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 17, 0))
            book, share = run.reader.book, SHARES[0]
            before = book.held_m15(share, [20261221])[20261221].c
            feed.splits[share] = Split(20261223, 5, 1)
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 16, 9))
            asked = len(feed.asked_15)
            while len(feed.asked) < 12:  # the daily candles of the evening, and nothing else yet
                run.now += max(100, int(await run.reader.step() * 1000))
            assert len(book.lacking(share)) == 90 and book.lacking(SHARES[1]) == [20261223]
            await run.until(ms(2026, 12, 23, 17, 0))
            again = [ask[1:] for ask in feed.asked_15[asked:] if ask[0] == share]
            assert len(again) == 5 and len(feed.asked_15[asked:]) == 9
            assert book.lacking(share) == [] and book.usable_m15(share) == 90
            assert abs(book.held_m15(share, [20261221])[20261221].c * 5 - before) <= 5

    go(scenario)


def test_candles_upstox_did_not_adjust_are_never_used_after_a_split(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            share = SHARES[0]
            feed.splits[share] = Split(20261215, 2, 1, prices_15=False, volumes_15=False)
            await run.until(ms(2026, 12, 23, 8, 0))
            read = run.reader.m15.reads[share]
            assert (read.floor, read.state, read.trouble) == (20261214, "ok", None)
            assert held_15(store, share) == [
                20261215,
                20261216,
                20261217,
                20261218,
                20261221,
                20261222,
            ]
            assert run.reader.book.usable_m15(share) == 6 and run.reader.m15.sessions_ready() == 6
            tries = sum(ask[0] == share for ask in feed.asked_15)
            assert tries == settle.CUT_TRIES
            # it is asked again a week later, and by then Upstox has them
            feed.splits[share] = Split(20261215, 2, 1)
            feed.published = 20261231
            await run.until(ms(2026, 12, 31, 18, 0))
            assert run.reader.book.usable_m15(share) == 90 and run.reader.m15.reads[share].floor

    go(scenario)


def test_volumes_that_still_count_the_old_shares_are_marked(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            share = SHARES[0]
            await run.until(ms(2026, 12, 22, 17, 0))
            feed.splits[share] = Split(20261223, 2, 1, volumes_15=False)
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 17, 30))
            assert run.reader.m15.reads[share].old_shares_to == 20261222
            assert run.reader.m15.reads[SHARES[1]].old_shares_to == 0
            assert run.reader.book.usable_m15(share) == 90, "the prices are on today's footing"

    go(scenario)


def test_a_session_upstox_has_not_published_yet_is_late_for_nifty_alone(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.without_15 = {20261222}
            await run.until(ms(2026, 12, 22, 17, 0))
            last = [ask for ask in feed.asked_15 if ask[2] == "2026-12-22"]
            assert last == [(NIFTY, "2026-11-25", "2026-12-22")]
            assert run.reader.m15.reads[NIFTY].trouble == settle.LATE
            assert held_15(store, SHARES[0])[-1] == 20261221, "the older ones did not wait"
            assert run.reader.m15.sessions_ready() == 89
            feed.without_15 = set()
            await run.until(ms(2026, 12, 22, 19, 0))
            assert [ask[0] for ask in feed.asked_15 if ask[1] == "2026-12-22"] == FIVE
            assert run.reader.m15.sessions_ready() == 90

    go(scenario)


def in_trouble(feed, how: str, key: str = NIFTY):
    """The feed's answers, with one instrument's 15-minute ones refused, silent, broken or cut."""

    def answer(asked, first, last):
        if asked != key:
            return feed.whole_15(asked, first, last)
        if how in ("refused", "silent"):
            return upstox_says(400 if how == "refused" else 500)
        rows = feed.candles_15(asked, first, last)
        if how == "broken":
            rows = [[*r[:5], None, 0] for r in rows]
        else:  # the last hour of every session is missing
            rows = [r for r in rows if r[0][11:16] < "14:15"]
        return upstox_says(200, {"status": "success", "data": {"candles": rows}})

    return answer


@pytest.mark.parametrize("how", ["refused", "silent", "broken", "cut"])
def test_niftys_own_trouble_keeps_nobody_from_the_newest_session(store, calendar, how):  # noqa: F811
    """Nobody else got the newest session, and the page said the lines were ready (review of
    v0.29.0, 3). And NIFTY itself is asked a few times a night, not 200 times."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer_15 = in_trouble(feed, how)
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.m15.reads[NIFTY].trouble == how
            for key in (BANKNIFTY, *SHARES):
                assert run.reader.book.usable_m15(key) == 90 and held_15(store, key)[-1] == 20261222
            await run.until(ms(2026, 12, 23, 8, 29))
            assert sum(ask[0] == NIFTY for ask in feed.asked_15) <= 12
            # Upstox mends it: it has everything that evening, and leads again. Nobody but the
            # leader of the moment is asked for a session that is not out yet
            feed.answer_15 = feed.whole_15
            feed.without_15, feed.published = {20261223}, 20261223
            await run.until(ms(2026, 12, 23, 22, 0))
            assert run.reader.m15.reads[NIFTY].trouble == settle.LATE
            assert 20261222 in held_15(store, NIFTY) and run.reader.book.lacking(NIFTY) == [
                20261223
            ]
            asked = {ask[0] for ask in feed.asked_15 if ask[2] == "2026-12-23"}
            assert NIFTY in asked and asked <= {NIFTY, BANKNIFTY}

    go(scenario)


def without(feed, hours: tuple[str, str], session: str, *keys: str):
    """The feed's answers, one session of ``keys`` (none named: of everybody) without its candles
    from ``hours[0]`` up to ``hours[1]``."""

    def answer(key, first, last):
        rows = feed.candles_15(key, first, last)
        if not keys or key in keys:
            rows = [r for r in rows
                    if r[0][:10] != session or not hours[0] <= r[0][11:16] < hours[1]]  # fmt: skip
        return upstox_says(200, {"status": "success", "data": {"candles": rows}})

    return answer


def test_a_hole_in_an_fno_shares_session_is_asked_for_again_and_then_given_up(store, calendar):  # noqa: F811
    share = SHARES[0]

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer_15 = without(feed, ("10:30", "14:00"), "2026-12-10", share)
            await run.until(ms(2026, 12, 22, 17, 0))
            read = run.reader.m15.reads[share]
            assert (read.trouble, read.stuck_at) == (settle.CUT, 20261210)
            assert 20261210 not in held_15(store, share), "it was kept as whole"
            assert run.reader.book.usable_m15(SHARES[1]) == 90, "nobody waits for it"
            await run.until(ms(2026, 12, 23, 8, 29))
            assert sum(ask[0] == share for ask in feed.asked_15) == settle.CUT_TRIES
            assert run.reader.m15.reads[share].floor == 20261210
            assert run.reader.book.usable_m15(share) == 8, "the sessions after it are used"

    go(scenario)


def test_a_halt_of_the_exchange_is_no_hole_of_anybodys(store, calendar):  # noqa: F811
    """Nobody has a candle from 11:15 to 12:45 on the 10th, NIFTY neither: after its last try it is
    taken as it is, and every share with it; nobody loses the sessions before."""

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.answer_15 = without(feed, ("11:15", "12:45"), "2026-12-10")
            await run.until(ms(2026, 12, 23, 8, 29))
            for key in FIVE:
                assert run.reader.book.usable_m15(key) == 90 and not run.reader.m15.reads[key].floor
                assert len(run.reader.book.quarters_m15(key, 20261210)) == 19
            # the months before were not asked for until then: 4 more each, and the four tries
            assert len(feed.asked_15) == len(FIVE) * (settle.CUT_TRIES + 4)

    go(scenario)


def test_a_share_without_derivatives_that_lost_its_afternoon_is_asked_for_again(store, calendar):  # noqa: F811
    other = SimpleNamespace(key="NSE_EQ|INE900A01010", symbol="OTHER", segment="NSE_EQ", cas=False)

    async def scenario():
        async with (
            FakeFeed(calendar) as feed,
            Run(store, feed, calendar, members=lambda: [other]) as run,
        ):
            feed.answer_15 = without(feed, ("13:00", "15:30"), "2026-12-22", other.key)
            await run.until(ms(2026, 12, 22, 16, 25))
            read = run.reader.m15.reads[other.key]
            assert (read.trouble, read.stuck_at, read.tries) == (settle.CUT, 20261222, 2)
            assert held_15(store, other.key)[-1] == 20261221
            feed.answer_15 = feed.whole_15
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.book.usable_m15(other.key) == 90

    go(scenario)


def test_half_an_answer_is_kept_and_the_rest_asked_again(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            rows = feed.candles_15(NIFTY, date(2026, 11, 25), date(2026, 12, 22))
            # the newer ten sessions, and the end of an eleventh
            cut = upstox_says(200, {"status": "success", "data": {"candles": rows[: 25 * 10 + 9]}})
            feed.replies_15.append(cut)
            await run.until(ms(2026, 12, 22, 16, 14))
            assert held_15(store, NIFTY)[-10:] == pf.sessions(calendar, 20261209, 20261222)
            assert run.reader.m15.reads[NIFTY].trouble == settle.CUT
            assert 20261208 in run.reader.book.lacking(NIFTY), "the cut session is not used"
            await run.until(ms(2026, 12, 22, 16, 40))
            assert run.reader.book.lacking(NIFTY) == [] and not run.reader.m15.reads[NIFTY].trouble

    go(scenario)


def test_a_special_session_without_candles_is_no_hole(store, tmp_path):  # noqa: F811
    """Muhurat trading on Sunday 8 November 2026: Upstox has its day candle and no 15-minute one."""
    opened = pf.calendar_at(tmp_path, extra="2026-11-08 14:05-15:40\n")

    async def scenario():
        async with FakeFeed(opened) as feed, Run(store, feed, opened) as run:
            feed.without_15 = {20261108}
            await run.until(ms(2026, 12, 22, 16, 40))
            assert len(feed.asked_15) == 25, "it is not asked for again"
            assert run.reader.book.held_m15(NIFTY, [20261106, 20261108]).keys() == {20261106}
            assert 20261108 in held_15(store, NIFTY) and run.reader.book.usable_m15(NIFTY) == 90

    go(scenario)


def test_no_half_hour_holds_more_requests_than_its_most(store, calendar, monkeypatch):  # noqa: F811
    monkeypatch.setattr(reader, "HALF_HOUR_MOST", 12)

    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            start, seen = run.now, []
            while run.reader.m15.sessions_ready() < 90 or len(feed.asked_15) < 25:
                before = len(feed.asked) + len(feed.asked_15)
                at = run.now
                wait = await run.reader.step()
                seen += [at] * (len(feed.asked) + len(feed.asked_15) - before)
                run.now += max(100, int(wait * 1000))
                assert run.now < start + 3 * 3_600_000 and wait <= reader.IDLE_S
            assert len(seen) == 31
            for n, at in enumerate(seen[12:], 12):
                assert at - seen[n - 12] >= 30 * 60_000

    go(scenario)


def test_the_way_there_closed_rests_the_pass_and_counts_against_nobody(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.replies_15.append(governor_says("busy", retry=120))
            await run.until(ms(2026, 12, 22, 16, 11))
            assert len(feed.asked_15) == 1 and NIFTY not in run.reader.m15.reads
            await run.until(ms(2026, 12, 22, 16, 30))
            assert len(feed.asked_15) == 26 and run.reader.m15.sessions_ready() == 90

    go(scenario)


def test_one_instrument_upstox_refuses_or_answers_with_rubbish_holds_nobody_back(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            feed.replies_15.extend([upstox_says(200, {"status": "success"}), upstox_says(400)])
            await run.until(ms(2026, 12, 22, 16, 13))
            broken, refused = run.reader.m15.reads[NIFTY], run.reader.m15.reads[BANKNIFTY]
            assert (broken.trouble, broken.tries) == (gov.BROKEN, 1)
            assert (refused.state, refused.trouble) == ("refused", gov.REFUSED)
            assert run.reader.book.usable_m15(SHARES[2]) > 0
            assert run.reader.status()["candles_15"]["in_trouble"] == ["NIFTY", "BANKNIFTY"]
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.book.usable_m15(NIFTY) == 90
            await run.until(ms(2026, 12, 23, 8, 0))
            assert run.reader.book.usable_m15(BANKNIFTY) == 90

    go(scenario)


def test_switched_off_nothing_of_them_is_asked_held_or_counted(store, calendar):  # noqa: F811
    async def scenario():
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar) as run:
            await run.until(ms(2026, 12, 22, 16, 30))
            asked = len(feed.asked_15)
            feed.on = False
            await run.until(ms(2026, 12, 22, 16, 40))
            assert run.reader.status() == {"switch": "off"} and not run.reader.m15.reads
            assert run.reader.book.usable_m15(NIFTY) == 0 and len(feed.asked_15) == asked
            assert len(held_15(store, NIFTY)) == 90, "they stay for the day it is on again"
            feed.on = True
            await run.until(ms(2026, 12, 22, 17, 0))
            assert run.reader.book.usable_m15(NIFTY) == 90 and len(feed.asked_15) == asked

    go(scenario)


def test_an_instrument_nobody_uses_goes_with_its_candles(store, calendar, monkeypatch):  # noqa: F811
    monkeypatch.setattr(reader, "KEEP_MORE", 0)

    async def scenario():
        master = FakeMaster()
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            await run.until(ms(2026, 12, 22, 16, 30))
            del master.stocks["SHARE001"]
            await run.until(ms(2026, 12, 22, 16, 50))
            assert held_15(store, SHARES[1]) == [] and SHARES[1] not in run.reader.m15.reads
            assert run.reader.book.usable_m15(SHARES[1]) == 0
            assert len(held_15(store, SHARES[0])) == 90

    go(scenario)


# ---- one answer, by itself --------------------------------------------------------------------------
def test_tries_are_counted_for_one_session_and_end_in_a_floor():
    read, now = Read15("k", "K"), ms(2026, 12, 22, 17, 0)
    waits = []
    for _ in range(settle.CUT_TRIES - 1):
        read = m15_reader.failed(read, settle.CUT, now, 20261201)
        waits.append((read.next_at - now) // 60_000)
    assert waits == [5, 15, 720] and read.tries == 3
    other = m15_reader.failed(read, settle.CUT, now, 20261110)
    assert (other.tries, other.stuck_at) == (1, 20261110), "another session starts its own count"
    done = m15_reader.failed(read, settle.CUT, now, 20261201)
    assert (done.floor, done.floor_at, done.tries, done.next_at) == (20261201, now, 0, 0)


def answered(read, lacking, got, *, slot=Slot(EVENING, 20261222, 0), now=0, **changed):
    """One answer of a share that trades every session, its day candles those of ``FULL``."""
    usual = {
        "days": {s: m15.as_day(s, FULL) for s in lacking}, "held": {}, "steady": True,
        "hours_of": lambda s: m15.Hours(555, 930), "is_special": lambda s: False,
    }  # fmt: skip
    return m15_reader.answered(read, lacking, got, slot=slot, now=now, **{**usual, **changed})


FULL = tuple(m15.Quarter(k, 10_000, 10_100, 9_900, 10_000, 40) for k in range(25))


def test_the_newest_session_is_never_given_up_and_an_older_one_beside_it_is_counted():
    now, read, waits = ms(2026, 12, 22, 17, 0), Read15("k", "K"), []
    for _ in range(6):  # there, and its end is missing
        read = answered(read, [20261222], {20261222: FULL[:15]}, now=now).read
        waits.append((read.next_at - now) // 60_000)
    assert waits == [5, 15, 720, 720, 720, 720]
    assert (read.trouble, read.stuck_at, read.floor) == (settle.CUT, 20261222, 0)
    # the newest is not published and an older one is cut: the older one's tries add up to a floor
    read, both = Read15("k", "K"), [20261215, 20261222]
    for tries in range(1, settle.CUT_TRIES):
        read = answered(read, both, {20261215: FULL[:15]}, now=now).read
        assert (read.trouble, read.stuck_at, read.tries) == (settle.CUT, 20261215, tries)
    read = answered(read, both, {20261215: FULL[:15]}, now=now).read
    assert (read.trouble, read.floor, read.next_at) == (None, 20261215, 0)
    read = answered(read, [20261222], {}, now=now).read
    assert (read.trouble, read.stuck_at) == (settle.LATE, 20261222), "then it is only late"


HOLE = (*FULL[:5], *FULL[9:])  # 10:30 to 11:30 is missing
FEW_DAYS = [20261214, 20261215, 20261216, 20261217, 20261218]


def test_a_quarter_hour_the_leading_index_lacks_too_is_no_hole():
    index = frozenset(q.k for q in HOLE)

    def kept(**more) -> bool:
        return 20261215 in answered(Read15("k", "K"), [20261215], {20261215: HOLE}, **more).good

    assert not kept() and kept(quarters_of=lambda s: index)
    assert not kept(quarters_of=lambda s: frozenset(range(25)))


def test_an_index_is_taken_with_the_same_hole_at_its_last_try_and_a_share_is_not():
    for index, end in ((True, HOLE), (False, None)):
        read = Read15("k", "K")
        for _ in range(settle.CUT_TRIES):
            found = answered(read, [20261215], {20261215: HOLE}, index=index)
            read = found.read
        assert found.good.get(20261215) == end and read.floor == (0 if index else 20261215)
    # not when its end is missing: that is no halt
    read = Read15("k", "K", trouble=settle.CUT, stuck_at=20261215, tries=settle.CUT_TRIES - 1)
    assert answered(read, [20261215], {20261215: FULL[:15]}, index=True).good == {}


def test_a_share_without_derivatives_is_held_to_the_days_volume():
    got = dict.fromkeys(FEW_DAYS, HOLE)  # 21 of 25 parts of the day's volume: it only rested
    assert set(answered(Read15("k", "K"), FEW_DAYS, got, steady=False).good) == set(FEW_DAYS)
    got[20261216] = FULL[:15]
    found = answered(Read15("k", "K"), FEW_DAYS, got, steady=False)
    assert set(found.good) == set(FEW_DAYS) - {20261216} and found.read.stuck_at == 20261216
    # nor a session whose volumes, by the day or by the quarter hour, count the shares of before a split
    found = answered(Read15("k", "K"), FEW_DAYS, got, steady=False, old_shares_to=20261216)
    assert set(found.good) == set(FEW_DAYS)
    # and when most sessions look so, the two are counted differently: no hole in any
    most = {s: FULL[:15] if n < 3 else HOLE for n, s in enumerate(FEW_DAYS)}
    assert set(answered(Read15("k", "K"), FEW_DAYS, most, steady=False).good) == set(FEW_DAYS)


@pytest.mark.parametrize(("kind", "wait"), [(EVENING, 120), (MORNING, 20)])
def test_the_session_asked_for_is_late_never_a_floor(kind, wait):
    now, slot = ms(2026, 12, 22, 17, 0), Slot(kind, 20261222, 0)
    read = Read15("k", "K")
    for _ in range(6):
        found = m15_reader.answered(
            read, [20261222], {}, days={}, held={}, steady=True,
            hours_of=lambda s: m15.Hours(555, 930), is_special=lambda s: False, slot=slot, now=now,
        )  # fmt: skip
        read = found.read
    assert (read.trouble, read.floor, (read.next_at - now) // 60_000) == (settle.LATE, 0, wait)
