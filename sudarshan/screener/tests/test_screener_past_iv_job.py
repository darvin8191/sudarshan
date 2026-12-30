"""The nightly job that fills the record's days before it began (history/iv_reader.py, M9.25 D9) against
a made-up feed: what is asked, what is written and never overwritten, a missing strike, an expiry
day, a governor that says no, a stop in the middle, and the service with the screener off."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import date
from types import SimpleNamespace

import iv_fakes as fakes
import past_fakes as pf
import pytest
from past_fakes import BANKNIFTY, NIFTY, governor_says, ms, upstox_says
from test_screener_past_service import served, service_at
from test_screener_upgrade_migration import _dump, _run, _sql

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.feed.rest import MarketHours, resolve
from sudarshan.screener import record, record_ops
from sudarshan.screener import store as store_module
from sudarshan.screener.history import governor, iv_reader
from sudarshan.screener.service import JOBS
from sudarshan.screener.store import OWNER, ScreenerStore

TODAY = date(2026, 12, 22)
EVENING = ms(2026, 12, 22, 16, 10)
MEASURED = {"near_iv": "0.11", "straddle": 21000, "pcr": "1.1", "max_pain": 105000, "vix": "12.5"}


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
    """The job on its own clock: what it waits passes at once."""

    def __init__(self, store, feed, calendar, *, at=EVENING, master=None):
        self.now, self.feed = at, feed
        self.master = master or fakes.OptionMaster(feed)
        self.job = iv_reader.PastIv(
            store, governor.Governor(feed.url), calendar=calendar, hours=MarketHours(calendar),
            clock=lambda: self.now, master=self.master, sleep=self._sleep,
        )  # fmt: skip

    async def _sleep(self, seconds: float) -> None:
        self.now += max(1, round(seconds * 1000))
        await asyncio.sleep(0)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.job.aclose()

    async def until(self, at: int) -> None:
        while self.now < at:
            wait = await self.job.step()  # the clock moves while it works
            self.now += round(wait * 1000)


def rows_of(store, name: str) -> dict[int, dict]:
    return {r["session"]: r for r in store.read(OWNER, lambda tx: tx.daily("iv_daily", name, 500))}


@pytest.fixture
def one_night(monkeypatch):
    """No half-hour share: the only rests are the ones a test asks for."""
    monkeypatch.setattr(iv_reader, "HALF_HOUR_MOST", 10_000)


def go(scenario) -> None:
    asyncio.run(asyncio.wait_for(scenario(), 90))


def year(calendar, last: int) -> list[int]:
    return pf.sessions(calendar, 20250901, last)[-252:]


# ---- the first evening ---------------------------------------------------------------------------------
def test_the_first_evening_fills_a_year_and_the_next_asks_for_one_day(store, calendar):
    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            await run.until(ms(2026, 12, 22, 22, 0))
            wanted = year(calendar, 20261221)  # the evening fills up to the session before today
            for name in record.UNDERLYINGS:
                held = rows_of(store, name)
                assert sorted(held) == wanted
                for session, row in held.items():
                    assert row["source"] == "close", "each says it was worked out"
                    assert float(row["atm_iv"]) == pytest.approx(
                        fakes.iv_of(name, session), abs=2e-4
                    )
                    assert row["measured_at"] is row["near_iv"] is row["vix"] is row["pcr"] is None
            # the expiry is the record's own choice: on an expiry day, and the day before, the next month's
            nifty = rows_of(store, "NIFTY")
            assert nifty[20261120]["expiry"] == 20261124 and nifty[20261123]["expiry"] == 20261229
            assert nifty[20261124]["expiry"] == 20261229 and nifty[20261221]["expiry"] == 20261229
            # one request an instrument for all its days, bulk, with the screener's own name
            assert (
                max(Counter(feed.candle_keys()).values())
                == max(Counter(feed.live_asked).values())
                == 1
            )
            assert {h["x-sudarshan-priority"] for h in feed.headers} == {"bulk"}
            assert {h["x-sudarshan-client"] for h in feed.headers} == {"sudarshan-screener"}
            pages = Counter(asked[0] for asked in feed.expired_asked)
            assert pages["expiries"] == 2 and pages["option"] <= 28, (
                "a list once, only those needed"
            )
            full = {"held": 252, "out_of_reach": 0, "failed": 0}
            assert run.job.status() == {
                "state": "done", "up_to": 20261221, "requests": run.job.requests,
                "NIFTY": full, "BANKNIFTY": full,
            }  # fmt: skip
            # each request is one the feed's governor lets through, on an API of its own
            apis = Counter(resolve(*each)[0] for each in feed.targets)
            assert set(apis) == {
                "historical-candle", "expired-expiries", "expired-contracts", "expired-candle",
            }  # fmt: skip
            # the next evening: the index, and nothing more but the one day that is new
            asked, live = len(feed.expired_asked), len(feed.live_asked)
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 22, 0))
            assert [a[0] for a in feed.expired_asked[asked:]] == ["expiries", "expiries"]
            assert len(feed.live_asked) - live == 4, "one strike's call and put, of each index"
            assert max(rows_of(store, "NIFTY")) == 20261222

    go(scenario)


def test_it_asks_slowly_and_stays_under_the_half_hours_share(store, calendar, monkeypatch):
    monkeypatch.setattr(iv_reader, "HALF_HOUR_MOST", 150)

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            at: list[int] = []
            serve = feed._reply

            def noted(target, headers):
                if target.path != "/health":
                    at.append(run.now)
                return serve(target, headers)

            feed._reply = noted
            await run.until(ms(2026, 12, 22, 22, 59))
            assert min(b - a for a, b in zip(at, at[1:], strict=False)) >= 600
            for first in at:
                assert sum(first <= t < first + 30 * 60_000 for t in at) <= 150
            assert len(at) == run.job.requests > 200 and len(rows_of(store, "BANKNIFTY")) == 252

    go(scenario)


# ---- what a day has already ---------------------------------------------------------------------------------
def test_a_day_the_record_has_is_never_touched(store, calendar):
    """Measured, or not measured with its reason: either is the record's own word on that day."""
    measured = {"underlying": "NIFTY", "session": 20261214, "atm_iv": "0.4321", "expiry": 20261229,
                "measured_at": 1, **MEASURED}  # fmt: skip
    missed = {"underlying": "NIFTY", "session": 20261215, "atm_iv": None, "expiry": 20261229,
              "missed": '{"atm_iv": "no_price"}', "measured_at": 2, **MEASURED}  # fmt: skip
    store.write(OWNER, lambda tx: tx.daily_put("iv_daily", [measured, missed]))

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            await run.until(ms(2026, 12, 22, 21, 0))
        held = rows_of(store, "NIFTY")
        assert len(held) == 252
        for row in (measured, missed):
            assert {k: held[row["session"]][k] for k in row} == row
            assert held[row["session"]]["source"] is None
        facts = store.read(OWNER, lambda tx: (tx.record_facts(), tx.record_counts()))
        assert facts[0]["last_iv_session"] == 20261215 and facts[0]["rows"]["iv_daily"] == 2
        assert facts[0]["rows"]["iv_worked_out"] == 502 and facts[1]["iv_sessions"] == 0
        # the answer marks each day, and ranks by the measured ones alone, as before
        rows = [held[session] for session in sorted(held)]
        said = record_ops.answer("NIFTY", rows)
        assert [r["session"] for r in said["rows"] if not r["worked_out"]] == [20261214, 20261215]
        assert said["iv_rank"] is said["iv_percentile"] is None
        assert "1 of 20 sessions recorded" in said["words"]
        # and today's own, measured at 15:25, takes the place of nothing
        store.write(OWNER, lambda tx: tx.daily_put("iv_daily", [{**measured, "session": 20261222}]))
        assert rows_of(store, "NIFTY")[20261222]["source"] is None

    go(scenario)


# ---- days that give no IV --------------------------------------------------------------------------------------
def test_a_missing_strike(store, calendar):
    """The ATM strike nobody traded: the one beside it. None of the three: no IV, with the reason, and it
    is not asked for again."""

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            closes = {day_key(date.fromisoformat(r[0][:10])): r[4]
                      for r in feed.candles(NIFTY, date(2026, 11, 1), date(2026, 12, 21))}  # fmt: skip

            def beside(session):
                return sorted(fakes.STRIKES, key=lambda k: (abs(k - closes[session]), k))[:3]

            one, none = 20261211, 20261214
            at_money = beside(one)[0]
            feed.quiet = {("NIFTY", at_money, one), *(("NIFTY", k, none) for k in fakes.STRIKES)}
            await run.until(ms(2026, 12, 22, 21, 0))
            held = rows_of(store, "NIFTY")
            assert float(held[one]["atm_iv"]) == pytest.approx(fakes.iv_of("NIFTY", one), abs=2e-4)
            assert held[none]["atm_iv"] is None and held[none]["source"] == "close"
            assert json.loads(held[none]["missed"]) == {"atm_iv": "no_price"}
            assert run.job.status()["state"] == "done" and len(held) == 252
            asked = run.job.requests
            await run.until(ms(2026, 12, 22, 22, 50))
            assert run.job.requests == asked

    go(scenario)


def test_upstox_gives_only_some_months(store, calendar):
    """What is before its list is out of reach, and said so; nothing is made up for it."""

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY, since=date(2026, 7, 1)) as feed,
            Run(store, feed, calendar) as run,
        ):
            await run.until(ms(2026, 12, 22, 21, 0))
            held = rows_of(store, "NIFTY")
            assert min(held) == 20260701, "June's own last expiry is not on the list"
            status = run.job.status()
            assert status["state"] == "done" and status["NIFTY"]["failed"] == 0
            assert status["NIFTY"]["out_of_reach"] == 252 - len(held) > 100

    go(scenario)


def test_the_months_expiry_not_on_either_list_yet(store, calendar):
    """The evening after it: the weekly one before it looks like the month's last. Its contracts say it is
    not, and its days wait for the next night instead of being ranked on another series."""
    after = date(2026, 12, 30)

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=after, published=20261229) as feed,
            Run(store, feed, calendar, at=ms(2026, 12, 30, 16, 10)) as run,
        ):
            feed.unlisted = {date(2026, 12, 29)}
            await run.until(ms(2026, 12, 30, 22, 0))
            held = rows_of(store, "NIFTY")
            assert not [s for s in held if 20261201 <= s <= 20261229], "December waits"
            assert held[20261123 - 1 - 2]["expiry"] == 20261124
            assert {r["expiry"] for r in held.values()}.isdisjoint({20261222, 20270126})
            feed.unlisted, feed.published = set(), 20261230
            feed.today = date(2026, 12, 31)
            await run.until(ms(2026, 12, 31, 22, 0))
            held = rows_of(store, "NIFTY")
            assert held[20261223]["expiry"] == 20261229 and held[20261229]["expiry"] == 20270126
            assert len([s for s in held if s >= 20261201]) == len(
                pf.sessions(calendar, 20261201, 20261230)
            )

    go(scenario)


def test_a_file_from_before_says_all_its_days_were_measured(store):
    """Step 10 on a file of v0.30: ``source`` is empty for every row it holds, and nothing else moves."""
    store.write(OWNER, lambda tx: tx.daily_put("iv_daily", [
        {"underlying": "NIFTY", "session": 20261214, "atm_iv": "0.13", **MEASURED}]))  # fmt: skip
    path = store.path
    store.close()
    store_module.stop()
    _sql(path, "ALTER TABLE iv_daily DROP COLUMN source")
    _sql(path, "PRAGMA user_version = 9")
    before = _dump(path)
    said = _run(path, "--status")
    assert "step 10 MISSING: iv_daily.source" in said.stdout and _dump(path) == before
    assert "[OK] step 10" in _run(path).stdout
    after = _dump(path)
    assert after.pop("iv_daily") == [(*before.pop("iv_daily")[0], None)] and after == before
    assert "Nothing to do" in _run(path, "--status").stdout


# ---- the way there ------------------------------------------------------------------------------------------------
def test_a_governor_that_is_off_is_asked_only_for_its_switch(store, calendar):
    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY, on=False) as feed, Run(store, feed, calendar) as run,
        ):  # fmt: skip
            await run.until(ms(2026, 12, 22, 16, 30))
            assert (
                feed.asked == feed.expired_asked == feed.live_asked == [] and 15 <= feed.polls <= 21
            )
            assert run.job.status()["state"] == "off" and rows_of(store, "NIFTY") == {}
            feed.on = True
            await run.until(ms(2026, 12, 22, 18, 0))
            assert run.job.status()["state"] == "done" and len(rows_of(store, "NIFTY")) == 252

    go(scenario)


def test_by_day_it_says_whether_there_are_days_still_to_read(store, calendar):
    """What the alerts tell an owner whose year is too short yet (``filling``): asked for once, before the
    first evening, and over when a pass has read what there is."""

    async def scenario():
        for on in (False, True):
            async with (
                fakes.OptionFeed(calendar, today=TODAY, on=on, since=date(2026, 11, 1)) as feed,
                Run(store, feed, calendar, at=ms(2026, 12, 22, 10, 0)) as run,
            ):
                await run.until(ms(2026, 12, 22, 10, 5))
                assert run.job.filling is on and feed.polls == 1
                assert feed.asked == feed.expired_asked == []
                await run.until(ms(2026, 12, 22, 21, 0))
                assert run.job.filling is False
                assert run.job.status()["state"] == ("done" if on else "off")

    go(scenario)


@pytest.mark.parametrize(("reason", "status", "least_min"), [
    ("busy", 503, 1), ("bulk-hours", 503, 1), ("token", 503, 10), ("client", 401, 30), ("off", 503, 1),
])  # fmt: skip
def test_a_governor_that_says_no_rests_the_pass_and_it_goes_on(
    store, calendar, one_night, reason, status, least_min
):
    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            feed.expired_replies = [None] * 40 + [governor_says(reason, status)]
            at: list[int] = []
            serve = feed._reply

            def noted(target, headers):
                if target.path != "/health":
                    at.append(run.now)
                return serve(target, headers)

            feed._reply = noted
            await run.until(ms(2026, 12, 22, 22, 0))
            rests = [b - a for a, b in zip(at, at[1:], strict=False) if b - a > 30_000]
            assert len(rests) == 1 and rests[0] >= least_min * 60_000
            assert run.job.status()["state"] == "done", "it is no failure of a day"
            assert len(rows_of(store, "NIFTY")) == len(rows_of(store, "BANKNIFTY")) == 252
            asked = Counter(feed.candle_keys())
            assert sum(asked.values()) - len(asked) <= 2, "only the one refused is asked for again"

    go(scenario)


def test_a_request_that_gave_nothing_leaves_its_days_for_the_next_pass(store, calendar, one_night):
    """Never a day "without an IV" because Upstox did not answer; and not asked for all night."""

    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            bad = [
                upstox_says(500),
                pf.Reply(200, b'{"status": "succ', {"X-Sudarshan-Waited-Ms": "1"}),
            ]
            feed.expired_replies = [None] * 30 + [bad[0]] + [None] * 5 + [bad[1]]
            await run.until(EVENING + 20 * 60_000)
            held = {name: rows_of(store, name) for name in record.UNDERLYINGS}
            assert 440 < sum(map(len, held.values())) < 504
            assert all(row["atm_iv"] is not None for rows in held.values() for row in rows.values())
            assert run.job.status()["state"] == "waiting"
            await run.until(EVENING + 60 * 60_000)
            assert len(rows_of(store, "NIFTY")) == 252 and run.job.status()["state"] == "done"

    go(scenario)


def test_an_account_without_expired_contracts_fills_what_the_live_month_gives(store, calendar):
    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            feed.refuses = {"expiries": upstox_says(403)}
            await run.until(ms(2026, 12, 22, 22, 50))
            held = rows_of(store, "NIFTY")
            assert sorted(held) == pf.sessions(calendar, 20261201, 20261221), (
                "December's own expiry"
            )
            assert {row["expiry"] for row in held.values()} == {20261229}
            assert len(feed.expired_asked) == 2 * iv_reader.PASSES_MOST, (
                "four tries a night, no more"
            )
            assert run.job.status()["state"] == "part"

    go(scenario)


def test_upstox_not_answering_at_all(store, calendar):
    async def scenario():
        async with (
            fakes.OptionFeed(calendar, today=TODAY) as feed,
            Run(store, feed, calendar) as run,
        ):
            feed.answer = lambda *_: upstox_says(503)
            await run.until(ms(2026, 12, 22, 22, 50))
            assert rows_of(store, "NIFTY") == {} and len(feed.asked) < 40
            await feed.stop()
            await run.until(ms(2026, 12, 22, 23, 30))
            await feed.start()
            feed.answer = feed.whole
            await run.until(ms(2026, 12, 23, 8, 0))
            assert max(rows_of(store, "NIFTY")) == 20261222, "the morning goes on, up to yesterday"

    go(scenario)


# ---- a stop in the middle ------------------------------------------------------------------------------------------
def test_a_restart_in_the_middle_goes_on_with_what_is_missing(store, calendar):
    async def scenario():
        async with fakes.OptionFeed(calendar, today=TODAY) as feed:
            async with Run(store, feed, calendar) as run:
                task = asyncio.create_task(run.job.step())
                while len(feed.candle_keys()) < 60:
                    await asyncio.sleep(0)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            before = {name: rows_of(store, name) for name in record.UNDERLYINGS}
            assert 40 < len(before["NIFTY"]) < 252, "each strike's days were written as it was read"
            first = set(feed.candle_keys())
            count = len(feed.candle_keys())
            async with Run(store, feed, calendar) as again:
                await again.until(ms(2026, 12, 22, 22, 0))
            after = {name: rows_of(store, name) for name in record.UNDERLYINGS}
            assert len(after["NIFTY"]) == len(after["BANKNIFTY"]) == 252
            for name, rows in before.items():
                assert {s: after[name][s] for s in rows} == rows
            asked_again = first & set(feed.candle_keys()[count:])
            assert len(asked_again) <= 2, "at most the strike it stopped in"

    go(scenario)


def test_the_slots_end_stops_a_pass_and_the_morning_goes_on(store, calendar):
    async def scenario():
        async with fakes.OptionFeed(calendar, today=TODAY) as feed:
            async with Run(store, feed, calendar, at=ms(2026, 12, 22, 22, 59)) as run:
                await run.until(ms(2026, 12, 22, 23, 5))
                part = len(feed.expired_asked) + len(feed.live_asked)
                assert 80 <= part <= 102, "a minute of requests"
                await run.until(ms(2026, 12, 23, 6, 29))
                assert len(feed.expired_asked) + len(feed.live_asked) == part, "nobody at night"
                await run.until(ms(2026, 12, 23, 8, 30))
                assert (
                    max(rows_of(store, "NIFTY")) == 20261222 and len(rows_of(store, "NIFTY")) == 252
                )
                await run.until(ms(2026, 12, 23, 16, 0))
                assert run.job.status()["up_to"] == 20261222

    go(scenario)


# ---- in the service ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("screener", "recorded", "runs"), [
    ("on", "off", True), ("off", "on", True), ("off", "off", False),
])  # fmt: skip
def test_it_runs_with_the_screener_or_with_the_record_alone(
    tmp_path, monkeypatch, screener, recorded, runs
):
    calendar = pf.calendar_at(tmp_path)
    monkeypatch.setattr(iv_reader, "PACE_S", 0.0)
    monkeypatch.setattr(iv_reader, "HALF_HOUR_MOST", 10_000)

    async def scenario():
        async with fakes.OptionFeed(calendar, today=TODAY, since=date(2026, 10, 1)) as feed:
            monkeypatch.setattr(iv_reader.universe, "Master", lambda path: fakes.OptionMaster(feed))
            service = service_at(
                tmp_path, feed.url, {"past_iv": JOBS["past_iv"]}, SUDARSHAN_SCREENER=screener,
                SUDARSHAN_SCREENER_RECORD=recorded, DATABASE_URL="sqlite:////nonexistent/openalgo.db",
            )  # fmt: skip

            async def looks(ask):
                for _ in range(600):
                    part = (await ask()).json()["screener_state"]["parts"].get("past_iv")
                    if not runs or (part and part["state"] == "done"):
                        break
                    await asyncio.sleep(0.02)
                if not runs:
                    assert part is None and feed.polls == 0
                    return
                assert part["up_to"] == 20261221 and part["NIFTY"]["held"] > 50
                rows = await service.store.aread(OWNER, lambda tx: tx.daily("iv_daily", "NIFTY", 5))
                assert rows[0]["session"] == 20261221 and rows[0]["source"] == "close"

            await served(service, looks)

    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_a_step_that_fails_is_logged_and_the_job_goes_on(monkeypatch, caplog):
    steps = []

    async def step():
        steps.append(len(steps))
        if len(steps) == 1:
            raise RuntimeError("a bug")
        raise asyncio.CancelledError

    monkeypatch.setattr(iv_reader, "_made", lambda service: SimpleNamespace(step=step))
    slept = []

    async def no_wait(seconds):
        slept.append(seconds)

    monkeypatch.setattr(iv_reader.asyncio, "sleep", no_wait)

    async def scenario():
        with pytest.raises(asyncio.CancelledError):
            await iv_reader.run_past_iv(SimpleNamespace(store=object(), parts={}))

    asyncio.run(scenario())
    assert slept == [60.0] and "failed at a step" in caplog.text
    assert key_day(20261222) == TODAY and BANKNIFTY != NIFTY
