"""chains (N3.1), pure: which indices and option windows a screen's lines need followed, the
chain a run reads from each strike's latest frame, and the ATM IV kept at each minute close."""

from __future__ import annotations

from screener_helpers import ms

from sudarshan.screener import chains, options, spec
from sudarshan.screener.types import NO_DATA, Why
from sudarshan.screener.universe import Listing

DAY = "2026-10-28"


def _plan(where, universe=None):
    return spec.compile_plan(
        spec.check(
            {
                "schema": 1,
                "name": "Lines",
                "universe": universe or {"kind": "indices"},
                "run": {"on": "close", "tf": 5},
                "where": where,
                "target": None,
            }
        )
    )


def test_needs_reads_plan_uses_and_names_each_index_and_window_once():
    rs = {"id": "c1", "left": {"ind": "rs", "p": {"index": "NIFTYBANK", "n": 3}, "tf": 5},
          "op": "gt", "right": {"num": "0"}}  # fmt: skip
    pcr = {
        "id": "c2",
        "left": {"opt": "pcr", "underlying": "NIFTY"},
        "op": "gt",
        "right": {"num": "1"},
    }
    vix = {"id": "c3", "left": {"opt": "vix_rank"}, "op": "gt", "right": {"num": "50"}}
    mine = {
        "id": "c4",
        "left": {"opt": "atm_iv", "underlying": "self"},
        "op": "gt",
        "right": {"num": "0"},
    }
    close = {"id": "c5", "left": {"field": "close", "tf": 5}, "op": "gt", "right": {"num": "1"}}
    assert chains.needs(_plan(close), {"kind": "indices"}) == []
    assert chains.needs(_plan({"all": [rs, pcr, vix]}), {"kind": "indices"}) == [
        {"kind": "bench", "underlying": "BANKNIFTY"},
        {"kind": "bench", "underlying": "INDIAVIX"},
        {"kind": "bench", "underlying": "NIFTY"},
        {"kind": "options", "underlying": "NIFTY"},
    ]
    window = {"kind": "options", "underlying": "BANKNIFTY"}
    assert chains.needs(_plan(mine, window), window) == [
        {"kind": "bench", "underlying": "BANKNIFTY"},
        {"kind": "options", "underlying": "BANKNIFTY"},
    ], "the row's own underlying: the window the screen looks at"
    assert chains.uni_key({"kind": "bench", "underlying": "INDIAVIX"}) == "bench:INDIAVIX"
    assert chains.underlying_of("NIFTY30OCT2625500CE", "NSE_FO") == "NIFTY"
    assert chains.underlying_of("BANKNIFTY", "NSE_INDEX") == "BANKNIFTY"


def test_chain_of_leaves_out_stale_frames_and_a_missing_side():
    at = ms(DAY, "10:00")
    window = [
        Listing("X", "NFO", "k1", "CE", strike=100_00),
        Listing("X", "NFO", "k2", "PE", strike=100_00),
        Listing("X", "NFO", "k3", "CE", strike=200_00),
        Listing("X", "NFO", "k4", "PE", strike=200_00),
    ]
    frames = {
        "k1": {"ltp": 5.0, "oi": 10, "iv": 0.2, "ts_recv": at - 1_000},
        "k2": {"ltp": 4.0, "oi": 30, "iv": 0.3, "ts_recv": at - chains.STALE_MS},  # just fresh
        "k3": {"ltp": 1.0, "oi": 50, "iv": 0.1, "ts_recv": at - chains.STALE_MS - 1},  # stale
        "k4": {"ltp": 9.0, "oi": 0, "ts_recv": at},  # OI 0 is "not sent"
    }
    chain = chains.chain_of("X", window, frames, 100_50, at)
    assert [s.strike for s in chain.strikes] == [100_00, 200_00]
    first, second = chain.strikes
    assert (first.ce_oi, first.pe_oi, first.ce_ltp, first.pe_ltp) == (10, 30, 500, 400)
    assert (second.ce_oi, second.pe_oi, second.pe_iv) == (None, None, None)
    assert options.pcr(chain) == 3, "only the strike that reports both sides counts"
    assert chains.chain_of("X", window, {}, 100_50, at) == Why(NO_DATA, ("option price",))


def test_iv_change_compares_with_the_mark_at_the_candle_before():
    marks = chains.IvMarks()
    assert marks.due(ms(DAY, "09:25:00") + 400) == ms(DAY, "09:25")
    assert marks.due(ms(DAY, "09:25:00") + 900) is None, "once a minute"
    marks.mark("NIFTY", ms(DAY, "09:25"), 0.10)
    marks.mark("NIFTY", ms(DAY, "09:29"), 0.11)
    seen = chains.view(
        {"NIFTY": []}, {}, {}, at=ms(DAY, "09:30:01"), boundary=ms(DAY, "09:30"), marks=marks
    )
    assert seen.iv_ago == {("NIFTY", 5): 0.10, ("NIFTY", 1): 0.11}
    marks.clear()
    assert marks.at("NIFTY", ms(DAY, "09:25")) is None
