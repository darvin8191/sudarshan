"""The day's option chain, kept once after the close (M9.11, D6): what an answer becomes, worked out by
hand; which expiries; the table's bound; and the evening against a feed that is slow, refuses,
answers half and dies in the middle."""

from __future__ import annotations

import asyncio
import copy
from datetime import date

import past_fakes as pf
import pytest
from past_fakes import BANKNIFTY, NIFTY, FakeFeed, FakeMaster, Reply, chain_rows, governor_says, ms
from test_screener_past_reader import Run, calendar, go, store  # noqa: F401  (fixtures)

from sudarshan.screener.history import chain, governor
from sudarshan.screener.history.days import Unusable
from sudarshan.screener.store import OWNER

WEEK, NEXT, MONTH, LATER = (date(2026, 12, 24), date(2026, 12, 29), date(2026, 12, 31),
                            date(2027, 1, 7))  # fmt: skip
EXPIRIES = {
    "NIFTY": (date(2026, 12, 22), WEEK, NEXT, MONTH, LATER),
    "BANKNIFTY": (MONTH, date(2027, 1, 28)),
}
ASK = chain.Ask("NIFTY", NIFTY, WEEK)
CHAINS = [(NIFTY, "chain", str(d)) for d in (WEEK, NEXT, MONTH)] + [
    (BANKNIFTY, "chain", "2026-12-31"), (BANKNIFTY, "chain", "2027-01-28"),
]  # fmt: skip


def option(ltp=None, oi=None, volume=None, iv=None) -> dict:
    return {"instrument_key": "NSE_FO|1", "option_greeks": {"iv": iv},
            "market_data": {"ltp": ltp, "oi": oi, "volume": volume}}  # fmt: skip


def small() -> dict:
    """Three strikes, given highest first. PCR (300 + 200 + 100) / (100 + 200 + 400) = 6/7. The
    writers pay at 25,900: 200 x 100 + 100 x 200 = 40,000; at 26,000: 100 x 100 + 100 x 100 =
    20,000; at 26,100: 100 x 200 + 200 x 100 = 40,000. Max pain is 26,000."""
    rows = [(26_100.0, option(20.05, 400, 9, 11.5), option(150.5, 100, 3, 13.0)),
            (26_000.0, option(80, 200, 8, 12.25), option(75.1, 200, 7, 12.5)),
            (25_900.0, option(0, 100, 0, 0), None)]  # fmt: skip
    rows[2] = (25_900.0, rows[2][1], option(30, 300, 5, None))
    return {"status": "success", "data": [
        {"expiry": "2026-12-24", "strike_price": k, "underlying_spot_price": 26_012.35,
         "call_options": ce, "put_options": pe} for k, ce, pe in rows
    ]}  # fmt: skip


def test_an_answer_becomes_one_row_with_its_strikes_packed():
    row = chain.row_of(ASK, 20261222, small(), 7)
    packed = row.pop("packed")
    assert row == {
        "underlying": "NIFTY", "session": 20261222, "expiry": 20261224, "spot": 2_601_235,
        "strikes": 3, "ce_oi": 700, "pe_oi": 600, "pcr": "0.8571", "max_pain": 2_600_000, "read_at": 7,
    }  # fmt: skip
    assert chain.unpack(packed) == [
        {"strike": 2_590_000, "ce_ltp": None, "ce_oi": 100, "ce_volume": 0, "ce_iv": None,
         "pe_ltp": 3_000, "pe_oi": 300, "pe_volume": 5, "pe_iv": None},
        {"strike": 2_600_000, "ce_ltp": 8_000, "ce_oi": 200, "ce_volume": 8, "ce_iv": 12.25,
         "pe_ltp": 7_510, "pe_oi": 200, "pe_volume": 7, "pe_iv": 12.5},
        {"strike": 2_610_000, "ce_ltp": 2_005, "ce_oi": 400, "ce_volume": 9, "ce_iv": 11.5,
         "pe_ltp": 15_050, "pe_oi": 100, "pe_volume": 3, "pe_iv": 13.0},
    ]  # fmt: skip


def test_a_strike_with_one_side_is_kept_and_left_out_of_the_figures():
    payload = small()
    payload["data"][0]["put_options"] = None
    row = chain.row_of(ASK, 20261222, payload, 7)
    assert (row["ce_oi"], row["pe_oi"], row["pcr"]) == (700, 500, "1.6667")
    assert chain.unpack(row["packed"])[2]["pe_oi"] is None


def spoil(change):
    payload = small()
    change(payload)
    return payload


@pytest.mark.parametrize(
    ("payload", "words"),
    [
        (None, "holds no chain"),
        ({"status": "success", "data": []}, "holds no chain"),
        ({"status": "error", "data": small()["data"]}, "holds no chain"),
        (spoil(lambda p: p["data"].extend(p["data"][:1] * 400)), "more strikes"),
        (spoil(lambda p: p["data"][1].update(expiry="2026-12-29")), "another expiry"),
        (spoil(lambda p: p["data"][1].update(strike_price=26_100.0)), "comes twice"),
        (spoil(lambda p: p["data"][1].update(strike_price=None)), "cannot be read"),
        (spoil(lambda p: p["data"][1].update(call_options={})), "no figures"),
        (spoil(lambda p: p["data"][1].update(call_options=option(1, "many"))), "cannot be read"),
        (spoil(lambda p: [r.update(call_options=option(1, 0), put_options=None) for r in p["data"]]),
         "no open interest"),
    ],
)  # fmt: skip
def test_an_answer_that_is_no_whole_chain_is_refused(payload, words):
    with pytest.raises(Unusable, match=words):
        chain.row_of(ASK, 20261222, copy.deepcopy(payload), 7)


def test_the_next_two_expiries_and_the_months_last():
    listed = FakeMaster(expiries=EXPIRIES).rows("NFO", ["CE", "PE"])
    today = date(2026, 12, 22)
    assert chain.expiries_of(listed, "NIFTY", today) == [WEEK, NEXT, MONTH], "never today's own"
    assert chain.expiries_of(listed, "BANKNIFTY", today) == [MONTH, date(2027, 1, 28)]
    assert chain.expiries_of(listed, "FINNIFTY", today) == []


def test_a_year_of_chains_and_the_width_of_one(store):  # noqa: F811
    """The widest chain an answer may hold is under 20 KB, and the oldest sessions go."""
    row = chain.row_of(
        ASK, 0, {"status": "success", "data": chain_rows(WEEK, chain.MAX_STRIKES)}, 1
    )
    assert row["strikes"] == 400 and len(row["packed"]) < 20_000

    def fill(tx):
        for session in range(1, chain.KEEP_SESSIONS + 6):
            for expiry in (1, 2):
                chain.put(tx, {**row, "session": session, "expiry": expiry})
        return (
            chain.facts(tx),
            len(chain.of_session(tx, "NIFTY", 5)),
            len(chain.of_session(tx, "NIFTY", 6)),
        )

    assert store.write(OWNER, fill) == ({"sessions": chain.KEEP_SESSIONS, "last": 255}, 0, 2)


# ---- the evening ---------------------------------------------------------------------------------
def kept(store, session=20261222) -> list[tuple[str, int]]:  # noqa: F811
    return sorted(store.read(OWNER, lambda tx: chain.kept(tx, session)))


ALL = [("BANKNIFTY", 20261231), ("BANKNIFTY", 20270128), ("NIFTY", 20261224), ("NIFTY", 20261229),
       ("NIFTY", 20261231)]  # fmt: skip


def test_the_chains_come_first_once_an_evening(store, calendar):  # noqa: F811
    async def scenario():
        master = FakeMaster(expiries=EXPIRIES)
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            await run.until(ms(2026, 12, 22, 22, 0))
            assert feed.asked[:5] == CHAINS and feed.keys()[5:] == [
                NIFTY,
                BANKNIFTY,
                pf.VIX,
                *master.stocks.values(),
            ]
            assert kept(store) == ALL
            row = store.read(OWNER, lambda tx: chain.of_session(tx, "NIFTY", 20261222))[0]
            assert row["strikes"] == 40 and row["pcr"] == "1.5000" and len(row["packed"]) < 3_000
            assert run.reader.status()["option_chains"] == {
                "sessions": 1, "last": 20261222, "to_keep": 0, "failed": 0,
            }  # fmt: skip
            # none in the morning, whatever is missing: its figures may be the new day's
            await run.until(ms(2026, 12, 23, 16, 9))
            assert len(feed.asked) == 11
            feed.published = 20261223
            await run.until(ms(2026, 12, 23, 16, 30))
            assert [ask[2] for ask in feed.asked[11:16]] == [ask[2] for ask in CHAINS]
            assert kept(store, 20261223) == ALL and kept(store) == ALL

    go(scenario)


def test_a_restart_asks_only_for_what_is_missing(store, calendar):  # noqa: F811
    async def scenario():
        master = FakeMaster(expiries=EXPIRIES)
        async with FakeFeed(calendar) as feed:
            async with Run(store, feed, calendar, master=master) as run:
                while len(feed.asked) < 2:
                    run.now += max(100, int(await run.reader.step() * 1000))
            async with Run(store, feed, calendar, master=master, at=run.now) as again:
                await again.until(ms(2026, 12, 22, 16, 20))
            assert feed.asked[:5] == CHAINS and kept(store) == ALL

    go(scenario)


@pytest.mark.parametrize(
    ("reply", "after_min"),
    [
        (Reply(200, b'{"status": "success", "data": [{"exp', {"X-Sudarshan-Waited-Ms": "1"}), 5),
        (Reply(200, b"x" * 900, cut_at=10), 5),
        (pf.upstox_says(200, {"status": "success", "data": []}), 5),
        (pf.upstox_says(500), 5),
        (pf.upstox_says(400), 5),
        (governor_says("busy", retry=120), 2),
    ],
    ids=["half", "cut", "empty", "500", "refused", "busy"],
)
def test_a_chain_that_did_not_come_is_asked_again_the_same_evening(
    store, calendar, reply, after_min,  # noqa: F811
):  # fmt: skip
    async def scenario():
        master = FakeMaster(expiries=EXPIRIES)
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            feed.replies.append(reply)
            await run.until(ms(2026, 12, 22, 16, 11))
            missing = [] if after_min == 2 else [("NIFTY", 20261224)]
            assert kept(store) == ([] if after_min == 2 else [k for k in ALL if k not in missing])
            await run.until(ms(2026, 12, 22, 16, 10) + (after_min * 60 + 45) * 1000)
            assert kept(store) == ALL

    go(scenario)


def test_the_feed_dies_between_two_chains(store, calendar):  # noqa: F811
    async def scenario():
        master = FakeMaster(expiries=EXPIRIES)
        async with (
            FakeFeed(calendar) as feed,
            Run(store, feed, calendar, master=master, polls=True) as run,
        ):
            while len(feed.asked) < 2:
                run.now += max(100, int(await run.reader.step() * 1000))
            await feed.stop()
            await run.until(ms(2026, 12, 22, 16, 30))
            assert len(kept(store)) == 2 and len(run.reader.book) == 0
            await feed.start()
            await run.until(ms(2026, 12, 22, 16, 40))
            assert kept(store) == ALL and run.reader.status()["ready"] == 6

    go(scenario)


def test_a_chain_that_never_comes_keeps_nobody_waiting(store, calendar, caplog):  # noqa: F811
    async def scenario():
        master = FakeMaster(expiries={"NIFTY": (WEEK,)})
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            feed.chain = lambda key, expiry: pf.upstox_says(400)
            await run.until(ms(2026, 12, 22, 23, 0))
            tried = [ask for ask in feed.asked if ask[1] == "chain"]
            assert len(tried) == 9, "16:10, 16:15, 16:30 and every hour after"
            assert run.reader.status()["ready"] == 6 and kept(store) == []
            assert run.reader.status()["option_chains"]["failed"] == 1

    go(scenario)
    assert "was not kept" in caplog.text and governor.REFUSED


@pytest.mark.parametrize(
    "refusal",
    [governor_says("busy", retry=600), governor_says("not-allowed", 403, None),
     governor_says("token")],
    ids=["its share used up", "a route the governor does not take", "token"],
)  # fmt: skip
def test_a_chain_call_the_way_there_refuses_holds_no_candle_back(store, calendar, refusal):  # noqa: F811
    """v0.27.0 review 6: a refusal of the way there, to the chain call alone, rested the whole
    pass each time it was tried, and the evening's candles never came."""

    async def scenario():
        master = FakeMaster(expiries={"NIFTY": (WEEK,)})
        async with FakeFeed(calendar) as feed, Run(store, feed, calendar, master=master) as run:
            feed.chain = lambda key, expiry: refusal
            await run.until(ms(2026, 12, 22, 16, 20))
            status = run.reader.status()
            assert status["ready"] == 6, "the candles of everybody, ten minutes into the evening"
            assert kept(store) == [] and status["option_chains"]["to_keep"] == 1
            del feed.chain
            await run.until(ms(2026, 12, 22, 17, 0))
            assert kept(store) == [("NIFTY", 20261224)], "and the chain once the way is open"

    go(scenario)


def test_no_master_no_chain_and_no_harm():
    made = chain.Chains(None, None, None, lambda: 0)
    asyncio.run(made.begin(20261222))
    assert asyncio.run(made.step(0)) is False and made.status() == {"to_keep": 0, "failed": 0}
