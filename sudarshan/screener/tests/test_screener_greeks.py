"""M9.10: conditions on an option's Greeks, from the frame to the run. A strike's own delta, gamma,
theta and vega (a screen over option strikes) and the ATM call's or put's (any screen), with one
sign convention whatever the feed sends, and nothing read from a frame over two minutes old. The
live source and the replay check read them the same way."""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import health
from test_screener_lines_live import BANK, DAY, NIFTY, STRIKES, ce, pe, world  # noqa: F401
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import chains, check, options, runs, runtime, spec
from sudarshan.screener.runs import Member
from sudarshan.screener.store import OWNER
from sudarshan.screener.types import NO_DATA, Why
from sudarshan.screener.universe import Listing

OPTIONS = {"kind": "options", "underlying": "NIFTY"}
MISSING = Why(NO_DATA, ("greeks",))


def screen(left: dict, op: str, num: str, universe: dict = OPTIONS) -> dict:
    return spec.check(
        {
            "name": "Greeks",
            "universe": universe,
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": left, "op": op, "right": {"num": num}}]},
            "target": None,
        }
    )


# ---- one frame ----------------------------------------------------------------------------------
def test_a_puts_delta_is_below_zero_and_a_calls_above_whatever_the_feed_sends():
    for sent in (0.42, -0.42):
        frame = {
            "greeks": {"delta": sent, "gamma": 0.001, "theta": -12.5, "vega": 8.25},
            "iv": 0.13,
        }
        assert chains.greeks_of(frame, "PE") == options.Greeks(-0.42, 0.001, -1250.0, 825.0)
        assert chains.greeks_of(frame, "CE") == options.Greeks(0.42, 0.001, -1250.0, 825.0)


def test_four_zeros_are_not_sent_unless_an_implied_volatility_comes_with_them():
    zeros = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    assert chains.greeks_of({"greeks": zeros}, "CE") is None
    assert chains.greeks_of({"greeks": zeros, "iv": 0.0}, "CE") is None
    # a far strike on its last afternoon: its Greeks are worked out, and are nothing
    assert chains.greeks_of({"greeks": zeros, "iv": 0.31}, "CE") == options.Greeks(0, 0, 0, 0)
    assert chains.greeks_of({"greeks": {**zeros, "delta": 1.0}}, "CE").delta == 1.0


def test_a_greek_the_feed_could_not_work_out_is_missing_alone():
    frame = {"greeks": {"delta": 0.5, "gamma": None, "theta": math.nan, "vega": 9.0}, "iv": 0.1}
    assert chains.greeks_of(frame, "CE") == options.Greeks(0.5, None, None, 900.0)
    for nothing in ({}, None, {"greeks": None}, {"greeks": [1, 2]}):
        assert chains.greeks_of(nothing, "CE") is None
    assert chains.greeks_of(frame, "") is None, "a share has none"


@pytest.mark.parametrize(
    ("symbol", "side"),
    [("NIFTY30OCT2625900CE", "CE"), ("VEDL25APR24292.5PE", "PE"), ("RELIANCE", ""),
     ("BANCE", ""), ("NIFTY30OCT26FUT", ""), ("CE", "")],
)  # fmt: skip
def test_the_side_is_read_from_the_symbol(symbol, side):
    assert chains.side_of(symbol) == side


def test_a_frame_over_two_minutes_old_gives_no_greeks():
    at = ms(DAY, "10:15:05")
    frame = {"greeks": {"delta": 0.4, "gamma": 0.001, "theta": -9, "vega": 7}, "ts_recv": at}
    fresh = chains.row_greeks("NIFTY30OCT2625900CE", frame, at + chains.STALE_MS)
    assert fresh["delta"] == 0.4 and fresh["theta"] == -900.0
    stale = chains.row_greeks("NIFTY30OCT2625900CE", frame, at + chains.STALE_MS + 1)
    assert set(stale.values()) == {MISSING} and set(stale) == set(options.Greeks._fields)


# ---- a run ----------------------------------------------------------------------------------------
def greeks_at(strike: int, side: str) -> dict:
    """Deltas a chain around 25,500 would have: calls 0.7 to 0.3 up the strikes, puts one less."""
    call = 0.5 - (strike - 25500) / 500
    delta = call if side == "CE" else 1 - call  # the put's sent without its sign
    return {"delta": delta, "gamma": 0.0009, "theta": -11.0, "vega": 9.0, "rho": 1.0}


def frames_at(at: int) -> list[tuple[str, dict]]:
    out = [(NIFTY, {"ltp": 25510.0, "cp": 25400.0}), (BANK, {"ltp": 57000.0, "cp": 56900.0})]
    for strike in STRIKES:
        for key, side in ((ce(strike), "CE"), (pe(strike), "PE")):
            body = {"ltp": 120.0, "oi": 1000, "iv": 0.12, "greeks": greeks_at(strike, side)}
            out.append((key, body))
    return [(key, {"key": key, "ltt": at, "ltq": 1, "ts_recv": at, **body}) for key, body in out]


def drive(source, clock, stored, store, until: str, silent: frozenset = frozenset()) -> None:
    """The feed from 09:14 to ``until``, the clock with it; ``silent`` keys stop at 09:26."""
    store.write(OWNER, lambda tx: tx.screen_insert("G", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    source.refresh_universes(specs, clock["now"])
    at = ms(DAY, "09:15:01")
    source.on_frame(NIFTY, json.dumps(frames_at(at)[0][1]).encode(), at)
    source.refresh_universes(specs, at, reuse=True)
    while at <= ms(DAY, until):
        source.on_frame(HEALTH, health(at), at)
        for key, body in frames_at(at):
            if key not in silent or at < ms(DAY, "09:26"):
                source.on_frame(key, json.dumps(body).encode(), at)
        clock["now"] = at
        source.persist(source.on_clock(at))
        at += 30_000


def judged(source, stored, boundary: int) -> dict[str, object]:
    plan = spec.compile_plan(stored)
    ctx = source.context(boundary, source.market.today)
    members = source.members(stored["universe"])
    return {j.member.key: j for j in asyncio.run(runs.evaluate(plan, members, source, ctx))}


def test_a_live_run_screens_the_strikes_by_their_own_delta(world):  # noqa: F811
    store, source, clock, _ = world
    stored = screen({"opt": "delta"}, "lte", "-0.5")
    drive(source, clock, stored, store, "09:31:05", silent=frozenset({pe(25600)}))
    found = judged(source, stored, ms(DAY, "09:30"))
    hits = {key: j.outcome.values["c1"]["l"] for key, j in found.items() if j.outcome.kind == "hit"}
    # puts at 25,500 and 25,550 have -0.5 and -0.6; every call is above 0; 25,600 went silent
    assert hits == {pe(25500): "-0.5", pe(25550): "-0.6"}
    assert found[pe(25600)].outcome.kind != "hit"
    assert runtime.chains.row_greeks(
        "X1PE", source._last[pe(25600)], clock["now"]
    ) == dict.fromkeys(options.Greeks._fields, MISSING)


def test_a_live_run_reads_the_atm_calls_and_puts_greeks_for_an_index(world):  # noqa: F811
    store, source, clock, _ = world
    stored = screen({"opt": "atm_delta", "underlying": "NIFTY", "side": "PE"}, "eq", "-0.5",
                    {"kind": "indices"})  # fmt: skip
    drive(source, clock, stored, store, "09:31:05")
    assert {ce(s) for s in STRIKES} <= source.keys, "the window is followed for the line"
    found = judged(source, stored, ms(DAY, "09:30"))
    assert {j.member.symbol: j.outcome.kind for j in found.values()} == {
        "NIFTY": "hit", "BANKNIFTY": "hit",
    }  # fmt: skip
    # no frame for over two minutes: the chain is not read, and the reason says what is missing
    clock["now"] += chains.STALE_MS + 60_000
    late = judged(source, stored, ms(DAY, "09:30"))
    assert {j.outcome.why for j in late.values()} == {(Why(NO_DATA, ("option price",)),)}


def test_the_replay_check_reads_the_strikes_greeks_from_the_recording():
    ticks, at = [], ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:31:05"):
        ticks += [(key, at, body) for key, body in frames_at(at)]
        at += 30_000
    members = [Member(k, f"NIFTY30OCT26{s}{t}", "NFO", "NSE_FO", False)
               for s in STRIKES for k, t in ((ce(s), "CE"), (pe(s), "PE"))]  # fmt: skip
    listings = {m.key: Listing(m.symbol, "NFO", m.key, m.symbol[-2:], strike=int(m.symbol[12:17]) * 100)
                for m in members}  # fmt: skip
    screens = [{"id": 1, "version": 1, "name": "Greeks", "status": "active",
                "spec": screen({"opt": "delta"}, "lte", "-0.5"), "updated_at": ms(DAY, "09:00")}]  # fmt: skip
    lines = asyncio.run(
        check.replay_day(
            ticks,
            screens,
            {"options:NIFTY": members},
            Calendar(),
            day=date(2026, 10, 28),
            listings=listings,
        )  # fmt: skip
    )
    at_930 = next(line for line in lines if line.at == ms(DAY, "09:30"))
    assert (at_930.matched, at_930.not_checked) == (3, 0), check.line_words(at_930)


def test_a_result_row_names_the_figure(world):  # noqa: F811
    from sudarshan.screener.screen_ops import values_text

    stored = screen({"opt": "atm_theta", "underlying": "NIFTY", "side": "PE"}, "lt", "-5")
    assert values_text(stored, {"c1": {"l": "-11.00"}}) == "ATM put theta -11.00"
    assert values_text(screen({"opt": "delta"}, "lt", "0"), {"c1": {"l": "-0.42"}}) == "Delta -0.42"
