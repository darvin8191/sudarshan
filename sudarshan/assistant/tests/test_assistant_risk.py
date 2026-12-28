"""The risk layer's tool (M17.3, A2) on a risk database of the test's own."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from sudarshan.assistant import risk, scrub
from sudarshan.guard import daily
from sudarshan.guard import gate as risk_gate
from sudarshan.guard import store as risk_db
from sudarshan.guard.store import RiskStore


@pytest.fixture
def asked(risk_store, monkeypatch):
    monkeypatch.setattr(risk_gate, "GATE", risk_gate.Gate())
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    monkeypatch.setenv("SUDARSHAN_RISK_GUARD", "on")
    return lambda: json.loads(risk.risk_state())


def limits(**values) -> dict:
    """The same limits for Sandbox and, where Live has its own (v0.26.0), for Live."""
    own = {f"live_{name}": v for name, v in values.items()}
    return values | {name: v for name, v in own.items() if name in risk_db.SETTING_FIELDS}


def test_a_new_layer_has_every_limit_not_set(asked):
    said = asked()
    assert said["figures"] == {
        "risk guard": "checks Live and Sandbox orders",
        "kill switch": "off",
        "daily loss limit": "not set",
        "price band around the market": "not set",
        "largest order": "not set",
        "burst of orders": "not set",
        "new Live orders today": "allowed",
        "new Sandbox orders today": "allowed",
    }
    assert said["about"].endswith("It has done nothing yet.") and said["rows"] == []


def test_the_limits_todays_lock_and_the_kill_switch_in_words(asked, risk_store, monkeypatch):
    risk_store.save_settings(
        "owner", burst_on=True, burst_n=10, burst_window_s=5, confirm_phrase="OPEN SESAME",
        **limits(daily_loss_limit=25_000, band_on=True, band_opt_pct=20, band_opt_min_rs=5,
                 band_fut_pct=2, band_cash_pct=5, size_on=True, max_lots_fo=20,
                 max_qty_cash=1_000),
    )  # fmt: skip
    risk_store.lock_day("live", daily.day_of(datetime.now(UTC)).isoformat(), -25_140.5, 25_000)
    risk_store.save_state(on=True, since=datetime.now(UTC), surface="telegram", actor="the-login")
    said = asked()
    figures = said["figures"]
    assert figures["daily loss limit"] == "₹25,000.00"
    assert figures["price band around the market"] == (
        "options 20.00%, never less than ₹5.00; futures 2.00%; shares 5.00%"
    )
    assert figures["largest order"] == "20 lots in F&O, 1,000 shares in cash"
    assert figures["burst of orders"] == "new orders pause after 10 in 5 s"
    assert figures["new Live orders today"][:12] == "locked since"
    assert figures["new Live orders today"].endswith(
        ": −₹25,140.50 reached the limit of ₹25,000.00"
    )
    assert figures["kill switch"].startswith("on, no new order goes out; since ")
    assert figures["kill switch"].endswith("turned on from Telegram")
    whole = json.dumps(said)
    assert "OPEN SESAME" not in whole and "the-login" not in whole


def test_lives_own_limits_are_never_mixed_with_the_sandboxes(asked, monkeypatch):
    class TwoSets(risk_db.RiskSettings):
        def for_pipe(self, pipe):
            return risk_db.RiskSettings(daily_loss_limit=5_000) if pipe == "live" else self

    mine = TwoSets(daily_loss_limit=25_000, size_on=True, max_lots_fo=20, max_qty_cash=1_000)
    monkeypatch.setattr(risk_db.STORE, "settings", lambda: mine)
    figures = asked()["figures"]
    assert figures["daily loss limit"] == "Live: ₹5,000.00. Sandbox: ₹25,000.00"
    assert figures["largest order"] == (
        "Live: not set. Sandbox: 20 lots in F&O, 1,000 shares in cash"
    )
    assert figures["price band around the market"] == "not set"


def test_what_the_layer_did_newest_first_with_how_often(asked, risk_store, monkeypatch):
    later = datetime(2026, 12, 2, 4, tzinfo=UTC)  # the year is left out in the same year only
    monkeypatch.setattr(risk, "now_ms", lambda: int(later.timestamp() * 1000))
    for n in range(20):
        risk_store.audit("refused", f"Refused order {n}.", pipe="sandbox", surface="app",
                         count=n + 1, at=datetime(2026, 12, 1, 4, n, tzinfo=UTC))  # fmt: skip
    said = asked()
    assert len(said["rows"]) == risk.SHOWN
    first = said["rows"][0]
    assert first["what"] == "Refused order 19." and first["orders"] == "Sandbox"
    assert first["times"] == "20" and first["at"].endswith("Dec 09:49")
    assert said["more"].startswith("and at least 1 more. The Risk page")


def test_the_stage_says_what_it_does_not_check(asked, monkeypatch):
    monkeypatch.setenv("SUDARSHAN_RISK_GUARD", "sandbox")
    figures = asked()["figures"]
    assert figures["risk guard"] == "checks Sandbox orders only; Live orders pass unchecked"
    assert "new Live orders today" not in figures
    monkeypatch.setenv("SUDARSHAN_RISK_GUARD", "off")
    assert asked()["figures"]["risk guard"] == "off: no order is checked"


def test_a_risk_record_that_cannot_be_read_is_never_said_to_be_off(asked, monkeypatch, tmp_path):
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 200)
    monkeypatch.setattr(risk_db, "STORE", RiskStore(broken))
    said = asked()
    assert (said["available"], said["words"]) == (False, risk.UNREADABLE)
    monkeypatch.setattr(risk_gate.GATE, "state", lambda: None)
    assert risk._kill_switch(1) == "not known: the risk record could not be read"


def test_reading_it_changes_nothing(asked, risk_store):
    asked()
    before = risk_store.path.read_bytes()
    asked()
    assert risk_store.path.read_bytes() == before
