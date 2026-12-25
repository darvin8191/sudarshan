"""The typed lists behind "What moves NIFTY" (D24): the shares, the weights, and a file that is wrong."""

from __future__ import annotations

import logging

import pytest

from sudarshan.market import index_shares as shares


@pytest.fixture
def server(monkeypatch, tmp_path):
    """The owner's own folder of typed lists, empty until a test puts a file in it."""
    monkeypatch.setenv("SUDARSHAN_UNIVERSES_DIR", str(tmp_path))
    monkeypatch.setattr(shares, "_logged", set())
    return tmp_path


@pytest.mark.parametrize(
    "name, count, first, weighed, total",
    [("NIFTY", 50, ("HDFCBANK", 11.09), 10, 54.66), ("BANKNIFTY", 14, ("HDFCBANK", 19.36), 8, 80.12)],
)  # fmt: skip
def test_the_shipped_lists(server, name, count, first, weighed, total):
    got = shares.of(name)
    assert len(got["shares"]) == count and got["shares_as_of"] == "2026-09-30"
    weights = [(row["symbol"], row["weight"]) for row in got["weights"]]
    # the factsheets of 30 Nov 2026: the ten and the eight heaviest, and what they add up to
    assert weights[0] == first and len(weights) == weighed
    assert round(sum(weight for _, weight in weights), 2) == total
    assert got["weights_as_of"] == "2026-11-30" and "factsheet" in got["weights_from"]
    # every share that is weighed is one of the index's: none was dropped
    raw = shares.parse((shares.REPO_DIR / shares.INDICES[name].weights_file).read_text())
    assert len(raw.rows) == weighed


def test_the_shares_that_left_nifty_50_are_out_and_those_that_came_are_in(server):
    held = set(shares.of("NIFTY")["shares"])
    assert {"INDIGO", "MAXHEALTH", "BSE", "TMPV"} <= held
    assert not {"HEROMOTOCO", "INDUSINDBK", "WIPRO", "TATAMOTORS"} & held
    assert {"UNIONBANK", "YESBANK"} <= set(shares.of("BANKNIFTY")["shares"])


def test_the_server_copy_wins_and_a_weight_of_no_share_of_the_index_is_left_out(server):
    (server / "NIFTY50-weights.txt").write_text(
        "# as of 2026-12-31\nTCS 3.1\nWIPRO 0.6\nHDFCBANK 11.4  # typed by hand\n"
    )
    got = shares.of("NIFTY")
    assert got["weights"] == [
        {"symbol": "HDFCBANK", "weight": 11.4}, {"symbol": "TCS", "weight": 3.1},
    ]  # fmt: skip
    assert got["weights_as_of"] == "2026-12-31" and got["weights_from"] is None


@pytest.mark.parametrize(
    "text",
    [
        "HDFCBANK 11.09\n",  # no date
        "# as of 2026-13-01\nHDFCBANK 11.09\n",
        "# as of 2026-11-30\n",
        "# as of 2026-11-30\nHDFCBANK\n",
        "# as of 2026-11-30\nHDFC Bank 11.09\n",
        "# as of 2026-11-30\nHDFCBANK 11.09%\n",
        "# as of 2026-11-30\nHDFCBANK 0\n",
        "# as of 2026-11-30\nHDFCBANK 11.09\nHDFCBANK 11.09\n",
        "# as of 2026-11-30\nHDFCBANK 60\nICICIBANK 45\n",
    ],
)
def test_a_wrong_file_is_not_used_at_all_and_said_once(server, text, caplog):
    (server / "NIFTY50-weights.txt").write_text(text)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            got = shares.of("NIFTY")
    assert got["weights_as_of"] == "2026-11-30" and len(got["weights"]) == 10  # the release's
    assert len([r for r in caplog.records if "are not used" in r.getMessage()]) == 1


def test_without_any_weights_the_shares_still_come(server, monkeypatch, tmp_path):
    monkeypatch.setattr(shares, "REPO_DIR", tmp_path / "nowhere")
    got = shares.of("NIFTY")
    assert len(got["shares"]) == 50 and got["weights"] == [] and got["weights_as_of"] is None
