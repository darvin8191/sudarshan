"""M9.11: unusual option activity. The definition worked out by hand on one strike, each floor and
each reason, then whole synthetic days of a NIFTY window with everything that speeds the trading up
without being unusual (the open, news, a running index, the day before an expiry), where a screen
that asks for 3 times the usual pace must find nothing, and days with one strike planted."""

from __future__ import annotations

import asyncio
import json
import math
import random
from datetime import date
from fractions import Fraction

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import health
from test_screener_lines_live import DAY, NIFTY, STRIKES, ce, pe, world  # noqa: F401
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import catalog as cat
from sudarshan.screener import check, presets, runs, runtime, screen_ops, spec, unusual, words
from sudarshan.screener.bars import Bar, Bars, Sealed
from sudarshan.screener.runs import Member
from sudarshan.screener.store import OWNER
from sudarshan.screener.types import (
    EXPIRY_DAY,
    NEAR_STRIKES,
    NO_CANDLE,
    NO_DATA,
    PAUSED,
    SHORT_SPAN,
    Why,
)
from sudarshan.screener.universe import Listing

SESSION, MINUTE, CRORE = 20261028, 60_000, 10**9
OPEN = ms(DAY, "09:15")
KEY = "NSE_FO|1"


def market(*pauses: Pause) -> Market:
    sessions = sessions_of(date(2026, 10, 28), trading_day=True)
    return Market(SESSION, sessions, 0, {}, Feed("connected", True, 0), tuple(pauses))


def bars_of(rows: dict[str, list[tuple[int, int, int, int]]]) -> Bars:
    """Each key's minutes as (minutes after 09:15, volume, price in paise, open interest)."""
    out, held = Bars(), []
    for key, minutes in rows.items():
        total = 0
        for at, volume, price, oi in minutes:
            total += volume
            start = OPEN + at * MINUTE
            bar = Bar(start, price, price, price, price, volume, oi, price, 0, start + 50_000)
            held.append(Sealed(key, bar, total))
    out.restore(SESSION, held)
    return out


def steady(volume: int = 1000, last: int = 1000, price: int = 10_000, oi: int = 1, upto: int = 75):
    """A strike that trades ``volume`` a minute, and ``last`` in each of the last 15."""
    return [(m, last if m >= upto - 15 else volume, price, oi) for m in range(upto)]


def at(minute: int) -> int:
    return OPEN + minute * MINUTE


# ---- one strike's pace, by hand ----------------------------------------------------------------------
def test_the_pace_is_the_last_15_minutes_against_a_quarter_of_the_hour_before():
    found = unusual.pace(bars_of({KEY: steady(1000, 3500)}), KEY, at(75), market())
    # 15 x 3,500 traded against 15 x 1,000: 3.5 times; at 100 rupees a share that is 52.5 lakh
    assert found == unusual.Pace(Fraction(7, 2), 52_500 * 10_000, 60_000 + 52_500, 1)
    # the running totals at three moments decide, so minutes with no trade in the hour are the hour's
    gaps = [row for row in steady(1000, 3500) if row[0] % 2 == 0 or row[0] >= 60]
    assert unusual.pace(bars_of({KEY: gaps}), KEY, at(75), market()).times == 7


def test_a_strike_silent_through_the_hour_reads_the_most_there_is():
    rows = [(0, 500, 10_000, 1), *((m, 100, 10_000, 1) for m in range(65, 80))]
    assert unusual.pace(bars_of({KEY: rows}), KEY, at(80), market()).times == unusual.MOST == 99
    quiet = unusual.pace(bars_of({KEY: [(0, 500, 10_000, 1)]}), KEY, at(80), market())
    assert quiet.times == 0, "nothing traded lately is no pace at all"


def test_when_it_cannot_be_judged_it_says_why():
    whole = bars_of({KEY: steady()})
    assert unusual.pace(whole, KEY, at(74), market()) == Why(SHORT_SPAN, (75, 74))
    assert unusual.pace(whole, "NSE_FO|9", at(75), market()) == Why(NO_CANDLE)
    # first followed at 09:35 with volume behind it: what it had traded by 09:20 is not known
    late = bars_of({KEY: steady(upto=80)[20:]})
    state = late._keys[KEY]
    state.cums = {start: total + 9000 for start, total in state.cums.items()}
    assert unusual.pace(late, KEY, at(80), market()) == Why(SHORT_SPAN, (75, 60))
    # one first followed at 09:16, when the window is placed on the day's own price, is judged as
    # soon as the hour starts there: what its first minute left out is the volume before it
    window = bars_of({KEY: steady()[1:]})
    state = window._keys[KEY]
    state.cums = {start: total + 9000 for start, total in state.cums.items()}
    assert unusual.pace(window, KEY, at(76), market()).times == Fraction(14, 15)
    assert unusual.pace(window, KEY, at(75), market()).times == Fraction(15_000 * 4, 59_000 + 9000)
    pause = Pause(at(70), at(71), "feed")
    assert unusual.pace(whole, KEY, at(75), market(pause)) == Why(PAUSED, (at(60),))
    # a pause inside the hour before changes nothing: the exchange's running totals carry over it
    assert unusual.pace(whole, KEY, at(75), market(Pause(at(30), at(33), "feed"))).times == 1
    no_oi = bars_of({KEY: steady(oi=-1)})
    assert unusual.pace(no_oi, KEY, at(75), market()) == Why(NO_DATA, ("oi",))


# ---- the floors ----------------------------------------------------------------------------------------
def chain(own: list, others: list | None = None, n: int = 7) -> tuple[list[Listing], Bars]:
    """``n`` calls 50 apart, the middle one with ``own`` minutes, the rest with ``others``."""
    listings = [
        Listing(f"NIFTY30OCT26{25000 + 50 * i}CE", "NFO", f"NSE_FO|{i}", "CE", strike=(25000 + 50 * i) * 100)
        for i in range(n)
    ]  # fmt: skip
    rows = {row.key: (others if others is not None else steady()) for row in listings}
    rows[listings[n // 2].key] = own
    return listings, bars_of(rows)


def middle(own: list, others: list | None = None, n: int = 7, m: Market | None = None):
    listings, bars = chain(own, others, n)
    return unusual.of_window(listings, at(75), bars, m or market())[listings[n // 2].key]


def test_three_things_have_to_hold_or_it_reads_nothing_unusual():
    # 15 x 13,500 at 100 rupees: 2.03 crore of premium, at 13.5 times its pace
    fast = steady(1000, 13_500)
    assert middle(fast) == Fraction(27, 2)
    # 1. enough money: 15 x 6,600 at 100 rupees is 99 lakh, and 15 x 6,700 is over a crore
    assert middle(steady(1000, 6600)) == 0 and middle(steady(1000, 6700)) == Fraction(67, 10)
    # 2. more volume today (60,000 + 202,500) than open interest
    assert middle(steady(1000, 13_500, oi=262_500)) == 0
    assert middle(steady(1000, 13_500, oi=262_499)) == Fraction(27, 2)
    # 3. at least twice the middle one of the strikes beside it
    assert middle(fast, steady(1000, 6750)) == Fraction(27, 2)
    assert middle(fast, steady(1000, 6751)) == 0
    # the figure is cut to one decimal, never rounded up over a screen's number
    assert middle(steady(1000, 6999)) == Fraction(69, 10)


def test_a_strike_needs_three_known_beside_it():
    fast = steady(1000, 13_500)
    assert middle(fast, n=3) == Why(NEAR_STRIKES)
    assert middle(fast, [], n=7) == Why(NEAR_STRIKES), "the others have not traded at all"
    listings, bars = chain(steady(), n=7)
    edge = unusual.of_window(listings, at(75), bars, market())[listings[0].key]
    assert edge == 0, "the outermost strike has three on its one side"


def test_the_outermost_strike_is_held_against_the_fastest_of_its_one_side():
    """An index running towards the window's edge speeds its strikes up one after the other."""
    listings, _ = chain(steady())
    speeds = dict(
        zip((r.key for r in listings), (13_500, 7000, 3000, 2000, 1500, 1000, 1000), strict=True)
    )
    bars = bars_of({key: steady(1000, each) for key, each in speeds.items()})
    found = unusual.of_window(listings, at(75), bars, market())
    assert found[listings[0].key] == 0, "13.5 times against 7, 3 and 2: the middle one is only 3"
    assert found[listings[1].key] == 0, "7 times, with 13.5 on one side of it"
    speeds[listings[1].key] = 6750
    bars = bars_of({key: steady(1000, each) for key, each in speeds.items()})
    assert unusual.of_window(listings, at(75), bars, market())[listings[0].key] == Fraction(27, 2)


def test_calls_are_held_against_calls_and_a_strike_expiring_today_is_not_judged():
    listings, bars = chain(steady(1000, 13_500))
    puts = [Listing(r.symbol.replace("CE", "PE"), "NFO", r.key + "P", "PE", strike=r.strike)
            for r in listings]  # fmt: skip
    today = [Listing(r.symbol.replace("30OCT26", "28OCT26"), "NFO", r.key + "T", "CE", strike=r.strike)
             for r in listings]  # fmt: skip
    found = unusual.of_window([*listings, *puts, *today], at(75), bars, market())
    assert found[listings[3].key] == Fraction(27, 2), "puts that did not trade are not beside it"
    assert {found[r.key] for r in today} == {Why(EXPIRY_DAY)}


# ---- whole synthetic days ---------------------------------------------------------------------------------
LEVELS = [25000 + 50 * i for i in range(21)]
MINUTES = 385


class Synthetic:
    """A day of NIFTY's window, minute by minute: volume falls away from the money, bursts at the
    open and swells into the close, each strike with its own noise; ``speed(minute, strike, side)``
    is what a scenario does to it and ``money(minute)`` where the index is."""

    def __init__(self, seed: int, *, speed=None, money=None, opening: float = 6.0, width=None,
                 expiry: str = "30OCT26"):  # fmt: skip
        rng = random.Random(seed)
        speed, money = speed or (lambda m, k, s: 1.0), money or (lambda m: 25510.0)
        width = width or (lambda m: 200.0)
        self.listings, held = [], []
        for strike in LEVELS:
            for side in ("CE", "PE"):
                key = f"NSE_FO|{strike}{side}"
                self.listings.append(
                    Listing(f"NIFTY{expiry}{strike}{side}", "NFO", key, side, strike=strike * 100)
                )
                oi, total = rng.randint(4_000_000, 12_000_000), 0
                for m in range(MINUTES):
                    index = money(m)
                    shape = (
                        1 + opening * math.exp(-m / 8) - 0.35 * math.exp(-(((m - 190) / 60) ** 2))
                    )
                    shape += max(0.0, (m - 345) / 40) * 1.8
                    near = math.exp(-(((strike - index) / width(m)) ** 2) / 2)
                    noise = rng.lognormvariate(0, 0.45)
                    volume = int(900_000 * near * shape * noise * speed(m, strike, side) / 75) * 75
                    inside = index - strike if side == "CE" else strike - index
                    price = max(inside, 0) + 130 * math.exp(-abs(strike - index) / 180)
                    if volume <= 0:
                        continue
                    total += volume
                    start, paise = OPEN + m * MINUTE, max(5, round(price * 20) * 5)
                    bar = Bar(
                        start, paise, paise, paise, paise, volume, oi, paise, 0, start + 50_000
                    )
                    held.append(Sealed(key, bar, total))
        self.bars = Bars()
        self.bars.restore(SESSION, held)

    def hits(self, least: int = 3) -> dict[str, list[str]]:
        """The strikes at or above ``least`` times their pace at each 5-minute close of the day."""
        out: dict[str, list[str]] = {}
        for minute in range(5, MINUTES + 1, 5):
            found = unusual.of_window(self.listings, at(minute), self.bars, market())
            for key, value in found.items():
                if not isinstance(value, Why) and value >= least:
                    out.setdefault(words.hm(at(minute)), []).append(key.partition("|")[2])
        return out


def _news(m: int, strike: int, side: str) -> float:
    return 12.0 if 195 <= m < 210 else 1.0


def _eve(m: int, strike: int, side: str) -> float:
    return 1.0 + max(0.0, (m - 240) / 145) * 6


def _calls_only(m: int, strike: int, side: str) -> float:
    return 9.0 if side == "CE" and 195 <= m < 215 else 1.0


#: What speeds trading up without one strike being unusual.
QUIET_DAYS = {
    "an ordinary day": {},
    "a rush at the open": {"opening": 25.0},
    "news at 12:30, every strike twelve times as fast": {"speed": _news},
    "a rush into the calls alone": {"speed": _calls_only},
    "the index up 400 points in 90 minutes": {
        "money": lambda m: 25310.0 + 400 * min(1.0, max(0.0, (m - 105) / 90))
    },
    "the index down 350 points in an hour": {
        "money": lambda m: 25710.0 - 350 * min(1.0, max(0.0, (m - 200) / 60))
    },
    "the index down 300 points in ten minutes and back": {
        "money": lambda m: 25610.0 - 300 * max(0.0, 1 - abs(m - 170) / 10)
    },
    "the day before an expiry: faster and closer to the money by the hour": {
        "speed": _eve, "width": lambda m: 200.0 - 100 * min(1.0, m / 385),
    },
}  # fmt: skip


@pytest.mark.parametrize("name", QUIET_DAYS, ids=list(QUIET_DAYS))
def test_a_day_with_nothing_unusual_finds_nothing(name):
    """At every 5-minute close from the open to the end, on three days each."""
    for seed in (1, 2, 3):
        assert Synthetic(seed, **QUIET_DAYS[name]).hits() == {}, f"seed {seed}"


def test_on_the_expiry_day_no_strike_is_judged():
    day = Synthetic(4, expiry="28OCT26", speed=lambda m, k, s: 1 + m / 40)
    assert day.hits(least=0) == {}


@pytest.mark.parametrize(
    ("name", "minute"),
    [
        ("an ordinary day", 225),
        ("the day before an expiry: faster and closer to the money by the hour", 225),
        # the hour measured against holds no news any more: an hour with a rush in it hides more
        ("news at 12:30, every strike twelve times as fast", 285),
    ],
)
def test_the_one_strike_that_is_unusual_is_found_and_no_other(name, minute):
    """25,700 CE trades nine times as fast for a quarter of an hour."""
    kind = QUIET_DAYS[name]
    base = kind.get("speed") or (lambda m, k, s: 1.0)

    def planted(m: int, strike: int, side: str) -> float:
        fast = (strike, side) == (25700, "CE") and minute <= m < minute + 15
        return base(m, strike, side) * (9 if fast else 1)

    close = [words.hm(at(minute + after)) for after in (10, 15, 20)]
    for seed in (1, 2, 3):
        found = Synthetic(seed, **{**kind, "speed": planted}).hits()
        assert set(found) >= set(close), f"seed {seed}: {found}"
        assert {key for keys in found.values() for key in keys} == {"25700CE"}
        assert max(found) <= words.hm(at(minute + 25)), "and it is gone once those minutes are"


def test_a_far_strike_with_little_money_in_it_is_not_one():
    def planted(m: int, strike: int, side: str) -> float:
        return 12.0 if (strike, side) == (26000, "CE") and 225 <= m < 240 else 1.0

    day = Synthetic(5, speed=planted, width=lambda m: 150.0)
    paced = unusual.pace(day.bars, "NSE_FO|26000CE", at(240), market())
    assert paced.times > 6 and paced.value < unusual.MIN_VALUE == CRORE
    assert day.hits() == {}


# ---- a run ---------------------------------------------------------------------------------------------------
def frames_at(when: int, minute: int) -> list[tuple[str, dict]]:
    """Every strike trades 3,000 shares a minute, and 25,500 CE five times that from 10:15 on."""
    out = [(NIFTY, {"ltp": 25510.0, "cp": 25400.0})]
    for strike in STRIKES:
        for key, price in ((ce(strike), 120.0), (pe(strike), 110.0)):
            volume = 3000 * (minute + 1)
            if key == ce(25500):
                volume += 12_000 * max(0, minute - 59)
            out.append((key, {"ltp": price, "oi": 100_000, "iv": 0.12, "vtt": volume}))
    return [(k, {"key": k, "ltt": when, "ltq": 1, "ts_recv": when, **b}) for k, b in out]


def screen(num: str = "3") -> dict:
    return spec.check(
        {
            "name": "Unusual",
            "universe": {"kind": "options", "underlying": "NIFTY"},
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": {"opt": "unusual"}, "op": "gte",
                               "right": {"num": num}}]},
            "target": None,
        }
    )  # fmt: skip


def ticks(until: str) -> list[tuple[str, int, dict]]:
    out, when = [], ms(DAY, "09:15:01")
    while when <= ms(DAY, until):
        out += [(key, when, body) for key, body in frames_at(when, (when - OPEN) // MINUTE)]
        when += 30_000
    return out


def test_a_live_run_finds_the_strike_and_says_its_pace(world):  # noqa: F811
    store, source, clock, _ = world
    stored = screen()
    store.write(OWNER, lambda tx: tx.screen_insert("U", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    source.refresh_universes(specs, clock["now"])
    first = ticks("09:15:01")[0]
    source.on_frame(first[0], json.dumps(first[2]).encode(), first[1])
    clock["now"] = first[1]
    source.refresh_universes(specs, first[1], reuse=True)
    whys = {}
    for key, when, body in ticks("10:31:01"):
        if when != clock["now"]:
            source.on_frame(HEALTH, health(when), when)
            source.persist(source.on_clock(when))
            clock["now"] = when
            if when == ms(DAY, "10:00:31"):
                whys = _judged(source, stored, "10:00")
        source.on_frame(key, json.dumps(body).encode(), when)
    source.persist(source.on_clock(clock["now"] + 10_000))
    assert {o.why for o in whys.values()} == {(Why(SHORT_SPAN, (75, 45)),)}
    found = _judged(source, stored, "10:30")
    hit = {key: o.values["c1"]["l"] for key, o in found.items() if o.kind == "hit"}
    assert hit == {ce(25500): "5"} and {o.kind for o in found.values()} == {"hit", "miss"}
    assert screen_ops.values_text(stored, found[ce(25500)].values) == "Unusual activity 5"


def _judged(source, stored, boundary: str) -> dict[str, object]:
    when = ms(DAY, boundary)
    ctx = source.context(when, source.market.today)
    members = source.members(stored["universe"])
    done = asyncio.run(runs.evaluate(spec.compile_plan(stored), members, source, ctx))
    return {j.member.key: j.outcome for j in done}


def test_the_replay_check_finds_the_same_strike():
    members = [Member(k, f"NIFTY30OCT26{s}{t}", "NFO", "NSE_FO", False)
               for s in STRIKES for k, t in ((ce(s), "CE"), (pe(s), "PE"))]  # fmt: skip
    listings = {m.key: Listing(m.symbol, "NFO", m.key, m.symbol[-2:], strike=int(m.symbol[12:17]) * 100)
                for m in members}  # fmt: skip
    row = {"id": 1, "version": 1, "name": "Unusual", "spec": screen(), "status": "active",
           "updated_at": ms(DAY, "09:00")}  # fmt: skip
    lines = asyncio.run(
        check.replay_day(
            ticks("10:31:01"),
            [row],
            {"options:NIFTY": members},
            Calendar(),
            day=date(2026, 10, 28),
            listings=listings,
        )  # fmt: skip
    )
    at_1030 = next(line for line in lines if line.at == ms(DAY, "10:30"))
    assert (at_1030.matched, at_1030.not_checked, at_1030.entered) == (
        1, 0, ("NIFTY30OCT2625500CE",),
    )  # fmt: skip


# ---- on the phone -----------------------------------------------------------------------------------------------
def test_the_phone_says_the_whole_definition():
    """Each number of the definition is the one the code uses."""
    about = cat.OPT["unusual"].about
    assert unusual.RECENT_MIN == 15 and "the last 15 minutes" in about
    assert unusual.HOUR_MIN == 60 and "an average 15 minutes of the hour before" in about
    assert unusual.MIN_VALUE == CRORE and "at least 1 crore rupees of premium" in about
    assert (
        unusual.TIMES_BESIDE == 2
        and "at least twice that of the strikes on each side of it" in about
    )
    assert (
        unusual.NEED_MIN == 75 and "before 10:30" in about and "the day the strike expires" in about
    )
    ready = presets.preset("unusual_options")
    assert ready.waits is None and ready.spec["where"]["all"][0]["left"] == {"opt": "unusual"}
    for told in (
        "last 15 minutes",
        "1 crore rupees",
        "open interest",
        "each side",
        "10:30",
        "expiry day",
    ):
        assert told in ready.about, told
