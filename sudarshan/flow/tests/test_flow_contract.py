"""The contract and the page's copy of it, the sentences and the README's figures (D17)."""

from __future__ import annotations

import re
from pathlib import Path

from sudarshan.feed.subscriptions import QUOTAS
from sudarshan.flow import contract as c
from sudarshan.flow import count, gencontract

README = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")


def test_the_pages_copy_is_what_the_contract_makes():
    assert gencontract.main(["--check"]) == 0, "run python -m sudarshan.flow.gencontract"


def test_every_sentence_is_one_the_bridge_lets_through_and_names_no_code():
    for word, said in c.WORDS.items():
        assert 0 < len(said) <= 300 and said.endswith("."), word
        assert all(ch.isprintable() for ch in said), word
        assert not re.search(
            r"\b[45]\d\d\b|HTTP|JSON|exception|(?i:\barm(ed|ing)?\b|paper)", said
        ), word


def test_what_the_feed_allows_is_what_the_page_may_ask_for():
    assert QUOTAS[c.FEED_CLIENT] == len(c.NEAR) + c.MAX_ADDED


def test_the_readme_says_the_codes_own_figures():
    assert f"up to {c.MAX_ADDED} instruments the" in README
    assert f"today and the {c.KEEP_DAYS} trading days before it" in README
    assert f"more than {count.GAP_MS // 1000} seconds between two pictures" in README
    assert f"or {count.LATE_MS // 1000} seconds after its end" in README
    assert f"it stays lower for {count.LOWER_MS // 1000} seconds" in README
    assert f"holds the instrument for {c.LEASE_S} s" in README
    assert f"(quota {QUOTAS[c.FEED_CLIENT]})" in README and f"127.0.0.1:{c.PORT}" in README
    for op in c.OPS:
        assert re.search(rf"^\| `{op.method} {re.escape(op.route)}[`?]", README, re.M), op.name


def test_an_instruments_id_names_it_and_nothing_else_does():
    assert c.named(c.id_of("M&M", "NSE")) == ("M&M", "NSE")
    assert c.named("NFO:NIFTY29DEC2625000CE") == ("NIFTY29DEC2625000CE", "NFO")
    for bad in ("NIFTY", "NSE_INDEX:NIFTY", "MCX:GOLD", "NSE:", "NSE:A B", "NSE:<i>", None, 5, ""):
        assert c.named(bad) is None, bad
