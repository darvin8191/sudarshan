"""Live has a daily loss limit, a price band and an order size of its own (v0.26.0, M5.14).

One set held both pipes, so the numbers the owner tried out in the sandbox would have been the
ones his money is held to on the day the guard is turned on for Live. Now the settings he has are
the sandbox's, unchanged; Live's are apart, empty until he fills them in, and an empty one holds
no Live order. What a loosening is, what may be saved and what History says are the same rules.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest
from test_guard_gate import PE, broker, order, refused_message, row
from test_guard_gate_band import limit
from test_guard_gate_daily import OPEN, day, day_row, today  # noqa: F401 - the fixture
from test_guard_gate_size import services, sized  # noqa: F401 - fixtures

from sudarshan.guard import band, gate, schema, settings_rules, store, words
from sudarshan.guard.store import RiskSettings

EMPTY = dict.fromkeys(schema.LIVE_FIELDS)
BAND = {
    "live_band_opt_pct": 10.0,
    "live_band_opt_min_rs": 1.0,
    "live_band_fut_pct": 0.5,
    "live_band_cash_pct": 2.0,
}


# -- Whose numbers an order is held to ---------------------------------------------------------


def test_the_sandbox_is_held_to_the_settings_it_had():
    settings = RiskSettings(daily_loss_limit=4000.0, band_on=True, size_on=True, max_lots_fo=5)
    assert settings.for_pipe("sandbox") is settings
    with_live = store.replace(settings, live_size_on=True, live_max_lots_fo=1, **BAND)
    judged = with_live.for_pipe("sandbox")
    assert (judged.daily_loss_limit, judged.band_opt_pct, judged.max_lots_fo) == (4000.0, 20.0, 5)


def test_live_is_never_held_to_the_sandboxs_numbers():
    settings = RiskSettings(daily_loss_limit=4000.0, band_on=True, size_on=True, burst_on=True)
    live = settings.for_pipe("live")
    assert (live.daily_loss_limit, live.band_on, live.size_on) == (None, False, False)
    assert live.burst_on is True  # the brake, the phrase and AI access are one for both
    assert live.confirm_phrase == settings.confirm_phrase and live.revoke_mcp is True


def test_live_is_held_to_its_own_once_it_is_set():
    settings = RiskSettings(
        size_on=True,
        max_lots_fo=5,
        live_daily_loss_limit=10_000.0,
        live_size_on=True,
        live_max_lots_fo=1,
        live_max_qty_cash=50,
        live_band_on=True,
        live_band_both_sides=True,
        **BAND,
    )
    live = settings.for_pipe("live")
    assert (live.daily_loss_limit, live.max_lots_fo, live.max_qty_cash) == (10_000.0, 1, 50)
    assert band.band_for(band.OPTION, live) == band.Band(10.0, 1.0)
    assert live.band_both_sides is True
    assert settings.for_pipe("sandbox").max_lots_fo == 5


def test_a_live_switch_on_beside_a_missing_number_is_held_to_the_shipped_one(risk_store):
    """settings_rules never saves that; a file edited by hand must not let every order go."""
    risk_store.settings()
    with closing(sqlite3.connect(risk_store.path)) as db, db:
        db.execute("UPDATE risk_settings SET live_size_on = 1, live_band_on = 1 WHERE id = 1")
    live = risk_store.settings(fresh=True).for_pipe("live")
    assert (live.size_on, live.max_lots_fo, live.max_qty_cash) == (True, 2, 1000)
    assert (live.band_on, live.band_opt_pct, live.band_cash_pct) == (True, 20.0, 5.0)


def test_whether_any_guard_is_on_counts_both():
    assert not RiskSettings().guards_on
    assert RiskSettings(live_daily_loss_limit=4000.0).guards_on
    assert RiskSettings(live_size_on=True).guards_on and RiskSettings(band_on=True).guards_on


# -- Through the gate, with the guard on for Live -----------------------------------------------


def _set(risk_store, **limits):
    """The settings exactly as given: everything else in both sets empty or off."""
    off = {"size_on": False, "band_on": False, "daily_loss_limit": None}
    risk_store.save_settings("owner", **{**off, **EMPTY, **limits})


def test_the_order_size_of_each(sized):  # noqa: F811
    """The sandbox's five lots never let six go in Live, and Live's one never refuses five
    there."""
    upstox = broker()
    _set(sized.store, size_on=True, max_lots_fo=1)
    assert upstox.place(order("BUY", 195, symbol=PE), "token")[2] == "OID0"  # Live: not set yet
    _set(sized.store, size_on=True, max_lots_fo=5, live_size_on=True, live_max_lots_fo=1,
         live_max_qty_cash=50)  # fmt: skip
    said = refused_message(upstox.place(order("BUY", 130, symbol=PE), "token"))
    assert said.startswith("This order is 2 lots of NIFTY 25900 PE; your limit is 1 lot per F&O")
    assert upstox.place(order("BUY", 65, symbol=PE), "token")[2] == "OID1"  # the second to go
    assert [data["quantity"] for _what, data in upstox.reached] == ["195", "65"]


def test_the_price_band_of_each(sized):  # noqa: F811
    sized.book.quotes[PE] = band.Quote(ltp=150.0, bid=149.9, ask=150.1)
    upstox = broker()
    _set(sized.store, band_on=True, band_opt_pct=1.0, band_opt_min_rs=0.0)
    assert upstox.place(limit(price=175.0), "token")[2] == "OID0"  # the sandbox's 1%: not Live's
    _set(sized.store, live_band_on=True, live_band_both_sides=False, **BAND)
    said = refused_message(upstox.place(limit(price=175.0), "token"))
    assert "the price band is 10%, at least ₹1 (Settings > Risk)" in said


def test_the_daily_loss_limit_of_each(day):  # noqa: F811
    """A loss past the sandbox's limit locks no Live day, and Live's lock names Live's limit."""
    upstox = broker()
    day.book.rows = [day_row(PE, 0, -5000.0, 0.0)]
    _set(day.store, daily_loss_limit=1000.0)
    assert upstox.place(order("BUY", symbol=PE), "token")[2] == "OID0"
    assert day.store.day_lock("live", today()) is None
    _set(day.store, daily_loss_limit=1_000_000.0, live_daily_loss_limit=4000.0)
    said = refused_message(upstox.place(order("BUY", symbol=PE), "token"))
    assert "has reached your daily limit of ₹4,000" in said
    assert day.store.day_lock("live", today()).loss_limit == 4000.0
    assert day.store.day_lock("sandbox", today()) is None


def test_an_exit_is_held_to_no_limit_of_lives(sized):  # noqa: F811
    _set(sized.store, live_size_on=True, live_max_lots_fo=1, live_max_qty_cash=1)
    sized.book.rows = [row(PE, 650)]
    assert broker().place(order("SELL", 650, symbol=PE), "token")[2] == "OID0"


def test_a_basket_in_live_is_held_to_lives_size(sized, services):  # noqa: F811
    data = {
        "apikey": "key",
        "strategy": "hedge",
        "orders": [order("SELL", 65, symbol=PE), order("BUY", 195, symbol=PE)],
    }
    _set(sized.store, size_on=True, max_lots_fo=1)
    ok, _body, status = services.basket.process_basket_order_with_auth(data, "t", "upstox", data)
    assert (ok, status) == (True, 200) and len(services.reached) == 2  # Live: not set yet
    _set(sized.store, live_size_on=True, live_max_lots_fo=2, live_max_qty_cash=1)
    ok, body, status = services.basket.process_basket_order_with_auth(data, "t", "upstox", data)
    assert (ok, status) == (False, 403) and "your limit is 2 lots" in body["message"]
    assert len(services.reached) == 2


# -- Changing them ------------------------------------------------------------------------------


def change(values, phrase=None):
    return settings_rules.change(values, phrase=phrase, by="owner")


def test_filling_them_in_the_first_time_needs_no_phrase(risk_store):
    values = {
        "live_daily_loss_limit": 10_000,
        "live_size_on": True,
        "live_max_lots_fo": 3,
        "live_max_qty_cash": 200,
        "live_band_on": True,
        **BAND,
    }
    status, said, saved = change(values)
    assert (status, said) == (200, words.SETTINGS_SAVED)
    assert (saved.live_daily_loss_limit, saved.live_max_lots_fo) == (10_000.0, 3)
    assert saved.daily_loss_limit is None and saved.max_lots_fo == 2  # the sandbox's: untouched
    [line] = risk_store.history()
    assert line.summary == (
        "Risk settings changed: the Live cash band, the Live futures band, the Live price band, "
        "the Live options band's minimum, the Live options band, the Live daily loss limit, "
        "Live lots per F&O order, Live shares per cash order, the Live order size limit."
    )


@pytest.mark.parametrize(
    ("values", "looser"),
    [
        ({"live_daily_loss_limit": 12_000}, ["live_daily_loss_limit"]),
        ({"live_daily_loss_limit": None}, ["live_daily_loss_limit"]),
        ({"live_daily_loss_limit": 8_000}, []),
        ({"live_max_lots_fo": 4}, ["live_max_lots_fo"]),
        ({"live_max_lots_fo": 1}, []),
        ({"live_size_on": False}, ["live_size_on"]),
        ({"live_band_opt_pct": 15.0}, ["live_band_opt_pct"]),
        ({"live_band_both_sides": True}, []),
        ({"daily_loss_limit": 50_000}, []),  # the sandbox's, not set until now
    ],
)
def test_loosening_one_needs_the_phrase_as_the_sandboxs_does(risk_store, values, looser):
    held = {"live_daily_loss_limit": 10_000.0, "live_size_on": True, "live_max_lots_fo": 2,
            "live_max_qty_cash": 100, "live_band_on": True, **BAND}  # fmt: skip
    risk_store.save_settings("owner", **held)
    parsed, problem = settings_rules.parse(values)
    assert problem is None
    assert settings_rules.loosens(risk_store.settings(), parsed) == looser
    status, said, _settings = change(values)
    assert (status, said) == (
        (400, words.LOOSEN_NEEDS_PHRASE) if looser else (200, words.SETTINGS_SAVED)
    )
    if looser:
        assert change(values, phrase="stop")[0] == 200


@pytest.mark.parametrize(
    ("values", "switch"),
    [
        ({"live_size_on": True}, "size_on"),
        ({"live_size_on": True, "live_max_lots_fo": 2}, "size_on"),
        ({"live_band_on": True, "live_band_opt_pct": 20}, "band_on"),
        ({"live_band_on": True, **BAND, "live_size_on": True}, "size_on"),
    ],
)
def test_one_cannot_be_on_with_a_number_missing(risk_store, values, switch):
    status, said, _settings = change(values)
    assert (status, said) == (400, words.live_incomplete(switch))
    assert risk_store.settings().live_size_on is None and risk_store.history() == []


def test_the_numbers_may_be_kept_with_the_switch_off_and_turned_on_later(risk_store):
    kept = {"live_size_on": False, "live_max_lots_fo": 2, "live_max_qty_cash": 100}
    assert change(kept)[0] == 200
    assert risk_store.settings().for_pipe("live").size_on is False
    assert change({"live_size_on": True})[0] == 200
    assert risk_store.settings().for_pipe("live").max_qty_cash == 100


@pytest.mark.parametrize(
    "values",
    [
        {"live_max_lots_fo": 0},
        {"live_max_lots_fo": 1.5},
        {"live_band_opt_pct": "20"},
        {"live_band_opt_pct": None},
        {"live_size_on": 1},
        {"live_daily_loss_limit": 0},
    ],
)
def test_they_take_the_values_the_sandboxs_take(risk_store, values):
    [name] = values
    base = schema.LIVE_FIELDS[name]
    assert settings_rules.parse(values) == ({}, words.setting_invalid(base))


@pytest.mark.parametrize("name", ["live_burst_on", "live_confirm_phrase", "live_revoke_mcp"])
def test_what_is_one_for_both_has_no_live_one(name):
    assert settings_rules.parse({name: True}) == ({}, words.SETTINGS_NOT_UNDERSTOOD)


@pytest.mark.parametrize(
    ("locked", "values", "told"),
    [
        ("live", {"live_daily_loss_limit": 20_000}, ["The daily loss limit was raised"]),
        ("live", {"daily_loss_limit": 20_000}, []),  # the sandbox's: its day is not locked
        ("sandbox", {"daily_loss_limit": 20_000}, ["The sandbox's daily loss limit was raised"]),
        ("sandbox", {"live_daily_loss_limit": 20_000}, []),
    ],
)
def test_only_the_locked_pipes_own_limit_is_told_when_loosened(
    risk_store, monkeypatch, locked, values, told
):
    from sudarshan.guard import killswitch

    risk_store.save_settings("owner", daily_loss_limit=4000.0, live_daily_loss_limit=10_000.0)
    lock = store.DayLock(locked, "2026-12-23", datetime.now(UTC), -4100.0, 4000.0)
    monkeypatch.setattr(gate.GATE, "day_lock", lambda pipe: lock if pipe == locked else None)
    said: list[str] = []
    monkeypatch.setattr(killswitch, "_tell", lambda owner, text: said.append(text))
    assert change(values, phrase="STOP")[0] == 200
    assert [text[: len(start)] for text, start in zip(said, told, strict=True)] == told


def test_the_screen_sees_every_one_and_what_is_not_set_as_null(risk_store):
    shown = settings_rules.public(risk_store.settings())
    assert {name: shown[name] for name in schema.LIVE_FIELDS} == EMPTY
    assert "confirm_phrase" not in shown and "live_confirm_phrase" not in shown
