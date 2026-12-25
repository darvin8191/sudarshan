"""The levels (README.md S3, S9, L1, L2, L3, L12) on the one risk core, against vectors worked out
by hand that the phone reads too, and the two halves' shared words and names."""

from __future__ import annotations

import ast
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, rules, words
from sudarshan.bracket.record import Claim

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
CASES = json.loads((HERE / "vectors" / "levels.json").read_text())["cases"]


def levels(case) -> rules.Levels:
    trail = rules.trail_from(case["trail"], case["average"], case["tick"])
    return rules.Levels(case["side"], case["average"], 65, case["tick"], stop=case["stop"],
                        target=case["target"], trail=trail)  # fmt: skip


@pytest.mark.parametrize("case", CASES, ids=[case["name"][:50] for case in CASES])
def test_l12_the_vectors_the_phone_draws_from(case):
    now = levels(case)
    if case["trail"]:
        assert (now.trail.gap, now.trail.start) == (case["gap"], case["start"])
    assert rules.starts_at(now) == case["starts_at"]
    for step in case["steps"]:
        judged = rules.judge(now, step["price"])
        got = {"price": step["price"], "stop_now": judged.stop_now, "best": judged.best,
               "trailing": judged.trailing, "leg": judged.leg}  # fmt: skip
        assert got == step
        now = replace(now, stop_now=judged.stop_now, best=judged.best)


def test_l3_one_price_past_both_is_the_stop():
    both = rules.Levels(c.LONG, 110.0, 65, 0.05, stop=120.0, target=115.0)
    assert rules.judge(both, 118.0).leg == c.STOP


@pytest.mark.parametrize("price", [None, 0, -1, float("nan"), "x", True])
def test_a_price_that_is_none_changes_nothing(price):
    held = rules.Levels(c.LONG, 110.0, 65, 0.05, stop=88.0, stop_now=95.0, best=120.0)
    judged = rules.judge(held, price)
    assert (judged.judged, judged.leg, judged.stop_now, judged.best) == (False, None, 95.0, 120.0)


@pytest.mark.parametrize(
    ("trail", "code"),
    [
        ({"gap_value": 0, "gap_unit": "points"}, "gap_missing"),
        ({"gap_value": None, "gap_unit": "points"}, "gap_missing"),
        ({"gap_value": -5, "gap_unit": "points"}, "gap_missing"),
        ({"gap_value": 5, "gap_unit": "rupees"}, "gap_missing"),
        ({"gap_value": 0.02, "gap_unit": "points"}, "gap_small"),
        ({"gap_value": 99.5, "gap_unit": "percent"}, "gap_large"),
        ({"gap_value": 5, "gap_unit": "points", "start_value": "x"}, "start_unreadable"),
        ({"gap_value": 5, "gap_unit": "points", "start_value": -1}, "start_unreadable"),
        ("10 points", "trail_unreadable"),
    ],
)
def test_s9_a_trail_that_cannot_be_used_is_refused_in_words(trail, code):
    with pytest.raises(rules.Unusable) as refused:
        rules.trail_from(trail, 110.0, 0.05)
    assert refused.value.code == code
    assert words.PROBLEMS[code].endswith(".")


def test_s9_a_level_between_two_ticks_lands_on_one():
    assert rules.price_from("88.03", 0.05, "stop") == 88.05
    trail = rules.trail_from({"gap_value": 3.33, "gap_unit": "points"}, 110.0, 0.05)
    assert trail.gap == 3.35 and trail.gap_value == 3.33


def test_s3_a_trail_that_would_sell_at_once_is_refused():
    trail = rules.trail_from({"gap_value": 1, "gap_unit": "points"}, 110.0, 0.05)
    ahead = rules.Levels(c.LONG, 110.0, 65, 0.05, trail=trail, best=140.0)
    with pytest.raises(rules.Unusable) as refused:
        rules.check(ahead, 120.0)  # the stop would stand at 139, above the price
    assert refused.value.code == "sells_at_once"
    rules.check(replace(ahead, best=None), 120.0)


def test_a_record_that_lost_its_side_is_refused_never_read_as_a_long():
    with pytest.raises(ValueError):
        rules.judge(rules.Levels("", 110.0, 65, 0.05, stop=88.0), 87.0)


# ---- one evaluator, two halves -------------------------------------------------------------------
def _imports(name: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse((PACKAGE / f"{name}.py").read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found |= {each.name for each in node.names}
    return found


def test_only_the_rules_module_asks_the_risk_core_and_nothing_else_judges():
    for path in PACKAGE.glob("*.py"):
        uses = any(each.startswith("services.risk") for each in _imports(path.stem))
        assert uses == (path.stem == "rules"), path.name


@pytest.mark.parametrize(
    "name", ["engine", "store", "record", "rules", "words", "contract", "flag", "migrations"]
)
def test_the_watcher_loads_nothing_of_the_app_it_asks(name):
    """The watcher's modules never import OpenAlgo's order code, its logging module (which reads
    every setting of the app at import) or the sender."""
    banned = ("broker", "blueprints", "utils", "sudarshan.books", "sudarshan.bracket.sender")
    assert not [each for each in _imports(name) if each.startswith(banned)]


# ---- the switch and the words --------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "stage", "live", "sandbox"),
    [
        (None, "off", False, False),
        ("", "off", False, False),
        ("off", "off", False, False),
        ("true", "off", False, False),
        ("live", "off", False, False),
        ("sandbox", "sandbox", False, True),
        ("'On'", "on", True, True),
    ],
)
def test_s1_the_switch_is_off_unless_it_plainly_says_otherwise(raw, stage, live, sandbox):
    env = {} if raw is None else {flag.ENV: raw}
    assert flag.stage(env) == stage
    assert (flag.covers(stage, "live"), flag.covers(stage, "sandbox")) == (live, sandbox)


def test_every_end_and_every_status_has_plain_words():
    record = SimpleNamespace(symbol="SBIN", product="MIS", book="live", side="long")
    for code in c.END_CODES:
        text = words.ended(record, code, held=-10, product="NRML")
        assert text.endswith(".") and code not in ("off",) or "switched off" in text
    for code in ("watching", "exiting", "unconfirmed", "closed", "first_price", "checking", "books",
                 "feed_down", "feed_silent", "claim", "openalgo", "login", "off", "fault"):  # fmt: skip
        text, do = words.status(code)
        assert text.endswith(".") and (not do or do.endswith("."))


def test_no_sentence_carries_a_code_a_word_of_ours_or_a_banned_one():
    told = words.Told(
        SimpleNamespace(symbol="NIFTY29DEC2625900CE", product="MIS", book="sandbox", side="long"),
        date(2026, 12, 23),
    )
    said = [
        *words.PROBLEMS.values(),
        *words.REFUSALS.values(),
        told.exit_sent(Claim("stop", 88, 80, 65, 0, "t", held=130), gapped=True),
        told.not_closed("stop", 88, 87, words.not_filled(c.LIVE, 65, confirmed=True)),
        words.not_filled(c.LIVE, 65, confirmed=False),
        told.held_back("trail", 88, 87),
        told.refused("trail", 88, 87, words.why_refused("UDAPI100060: The order cannot be placed")),
        told.still_refused("stop", 3, words.why_refused("", "Your SELL stop is still working.")),
        told.cannot_send("stop", 88, 87, "login"),
        told.unconfirmed("stop", 88, 87),
        told.no_answer_yet("stop", 88, 87),
        told.own_order("stop", 88, 87, "Your stop is working"),
        told.still_working(65),
        told.part_filled(65),
        told.part_filled(65, trading=False),
        told.done("target"),
        told.left_behind("Your SELL stop is still working."),
        told.cannot_watch("feed_down", ["SBIN (MIS)"], since="10:31"),
        told.watching_again(3),
        told.not_recorded(),
    ]
    for text in said:
        low = text.lower()
        for word in ("udapi", "arm", "paper", "virtual", "exception", "http", "5587", "bracket.db"):
            assert word not in low.replace("harm", "").replace("alarm", ""), (word, text)
        assert "*" not in text and "_" not in text and "`" not in text
    assert "NIFTY 29 DEC 25900 CE (MIS)" in said[-1]


def _told(book: str = c.LIVE) -> words.Told:
    record = SimpleNamespace(symbol="NIFTY29DEC2625900CE", product="MIS", book=book, side="long")
    return words.Told(record, date(2026, 12, 23))


@pytest.mark.parametrize("code", ["login", "openalgo", "off"])
def test_w4_w5_an_exit_that_cannot_go_tells_the_way_out_that_works_now(code):
    """The level is reached: closing in Upstox's own app comes first, never SUDARSHAN's own Stop
    button, which cannot place an order just now."""
    said = _told().cannot_send("stop", 88, 87, code)
    assert "The position is still open." in said and "close it in the Upstox app" in said
    if code != "off":
        assert "Stop on the position" not in said + words.status(code)[1]


def test_l9_no_answer_yet_never_asks_for_a_second_exit():
    said = _told().no_answer_yet("stop", 88, 87)
    assert "both could fill" in said and "Check your orders in the Upstox app before" in said


def test_m5_nothing_said_of_a_sandbox_position_sends_the_owner_to_the_upstox_app():
    """The position is not there: closing "it" in Upstox's app would sell something real."""
    told = _told(c.SANDBOX)
    said = [
        *(" ".join(words.status(code, c.SANDBOX)) for code in (
            "watching", "exiting", "unconfirmed", "closed", "first_price", "checking", "books",
            "feed_down", "feed_silent", "claim", "openalgo", "login", "off", "fault")),
        *(told.cannot_watch(code) for code in ("feed_down", "claim", "books", "openalgo", "login")),
        *(told.cannot_send("stop", 88, 87, code) for code in ("login", "openalgo", "off")),
        *(words.ended(told.r, code, held=-1, product="NRML") for code in c.END_CODES),
        told.refused("stop", 88, 87, "No quote."), told.still_refused("stop", 3, "No quote."),
        told.unconfirmed("stop", 88, 87), told.no_answer_yet("stop", 88, 87),
        told.not_closed("stop", 88, 87, words.not_filled(c.SANDBOX, 65, confirmed=True)),
        words.not_filled(c.SANDBOX, 65, confirmed=False),
        told.held_back("stop", 88, 87), told.part_filled(65), told.still_working(65),
        told.exit_sent(Claim("stop", 88, 80, 65, 0, "t", held=65), gapped=False),
    ]  # fmt: skip
    for each in said:
        assert "Upstox app" not in each and "at Upstox" not in each, each
    assert all(each.startswith("Sandbox: ") for each in said if "Server watch:" in each)
    assert "Upstox app" in _told().refused("stop", 88, 87, "No funds.")
