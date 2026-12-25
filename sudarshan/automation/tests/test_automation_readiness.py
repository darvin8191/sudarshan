"""The step before "Set to Live" (C6, M12.11): the strategy's Sandbox record, what is missing for a
sound decision and what its orders will be. It only reads, and it holds nothing back: the refusals
are ``control.set_mode``'s alone.
"""

from __future__ import annotations

import pytest
from automation_world import (
    NOT_CONFIRMED,
    NOW,
    TV,
    FakeDesk,
    at,
    csrf_headers,
    fresh_owner,
    indicator_alert,
    login_session,
    make_app,
)

from sudarshan.automation import contract, control, flag, intake, readiness, words
from sudarshan.automation import model as m
from sudarshan.automation import store as store_mod

FORM = {"name": "ORB", "kind": "future", "underlying": "NIFTY", "product": "NRML", "lots": 1}
DAY = 86_400


@pytest.fixture
def desk():
    return FakeDesk()


@pytest.fixture(autouse=True)
def _sandbox_stage(monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    intake._per_link.clear()


@pytest.fixture
def made(store, desk, monkeypatch):
    """A strategy made and started on the desk's clock (the store stamps with its own)."""
    monkeypatch.setattr(store_mod, "now_ms", lambda: int(desk.clock * 1000))

    def make(**change):
        strategy, token = store.create(contract.clean({**FORM, **change}))
        return store.set_state(strategy.id, strategy.version, m.ACTIVE), token

    return make


def send(store, desk, token, position, **more):
    return intake.handle(token, indicator_alert(position, desk.clock - 1, **more), TV, desk, store)


def read(store, desk, strategy):
    return readiness.read(strategy.id, desk=desk, store=store)


def said(answer, key):
    return next((check for check in answer["checks"] if check["key"] == key), None)


# ---- the record ----------------------------------------------------------------------------------


def test_three_days_of_a_strategy_as_the_step_says_them(store, desk, made):
    strategy, token = made()
    for n, position in enumerate(("long", "flat")):  # Mon 16 Nov, twice inside the hour
        desk.clock = NOW + 60 * n
        assert send(store, desk, token, position).verdict == "sent"
    desk.clock = NOW + 300
    assert send(store, desk, token, "flat").verdict == "no_action"
    desk.clock = NOW + DAY
    assert send(store, desk, token, "short").verdict == "sent"
    late = intake.handle(token, indicator_alert("long", desk.clock - 300), TV, desk, store)
    assert late.verdict in ("late", "out_of_order")
    desk.clock = at("2026-11-17 16:00:00")
    assert send(store, desk, token, "flat").verdict == "market_closed"
    intake.handle(token, b"not a message", TV, desk, store)
    desk.clock = NOW + 2 * DAY
    assert send(store, desk, token, "flat").verdict == "sent"
    answer = read(store, desk, strategy)
    assert set(answer) == set(contract.ANSWERS["RecordAnswer"])
    assert answer["record"] == {
        "since_ms": int(NOW * 1000), "since": "made", "alerts": 8, "days": 3, "sent": 4, "exits": 2,
        "nothing": 1, "not_confirmed": 0, "refused": 3,
    }  # fmt: skip
    assert said(answer, "days") == {
        "key": "days", "ok": True, "sentence": "It sent orders on 3 market days.",
    }  # fmt: skip
    assert said(answer, "exits")["sentence"] == "Its exit alert works: 2 exits sent."
    refused = said(answer, "refused")
    assert refused["ok"] is False
    assert refused["sentence"].startswith("3 alerts sent nothing: 1 came ")
    assert "1 came while the market was closed" in refused["sentence"]
    assert refused["sentence"].endswith("1 could not be read. Read each in the Log.")


def test_the_record_starts_again_when_what_it_trades_is_changed_and_not_with_its_name(
    store, desk, made
):
    strategy, token = made()
    send(store, desk, token, "long")
    desk.clock = NOW + 60
    send(store, desk, token, "flat")
    current = store.strategy(strategy.id)
    desk.clock = NOW + 120
    renamed = control.update(
        current.id, current.version, {"name": "ORB 5m", "max_age_s": 60}, desk=desk, store=store
    )
    assert read(store, desk, strategy)["record"]["sent"] == 2
    desk.clock = NOW + 180
    control.update(renamed.id, renamed.version, {"lots": 2}, desk=desk, store=store)
    record = read(store, desk, strategy)["record"]
    assert (record["since"], record["since_ms"]) == ("changed", int((NOW + 180) * 1000))
    assert (record["alerts"], record["sent"], record["days"]) == (0, 0, 0)


def test_a_strategy_made_before_this_release_counts_from_when_it_was_made(store, desk, made):
    strategy, token = made()
    store.update(strategy.id, strategy.version, {"set_ms": None})
    record = read(store, desk, strategy)["record"]
    assert (record["since"], record["since_ms"]) == ("made", int(NOW * 1000))
    desk.clock = NOW + 120 * DAY  # the log keeps 90 days, and the count says so
    record = read(store, desk, strategy)["record"]
    assert (record["since"], record["since_ms"]) == ("log", int((NOW + 30 * DAY) * 1000))


def test_the_pages_list_no_longer_counts_every_strategys_log(store, desk, made, monkeypatch):
    """The list is read after every alert: the record is counted only when the step is opened."""
    made()
    monkeypatch.setattr(store, "record", lambda *args: pytest.fail("the list counted the log"))
    listing = control.listing(desk=desk, store=store)
    assert set(listing["strategies"][0]) == set(contract.STRATEGY)
    assert "sandbox_run" not in listing["strategies"][0]


# ---- what is missing ------------------------------------------------------------------------------


def test_a_new_strategy_has_everything_missing_and_missing_comes_first(store, desk, made):
    strategy, _token = made()
    answer = read(store, desk, strategy)
    assert [(check["key"], check["ok"]) for check in answer["checks"]] == [
        ("days", False), ("exits", False), ("stage", False), ("guard", False), ("refused", True),
    ]  # fmt: skip
    assert [check["sentence"] for check in answer["checks"]] == [
        "It has sent no order in the Sandbox yet. Let it run there for 3 or more.",
        "No exit alert of it has closed a position yet. See one work first: an exit that does not "
        "come leaves a real position open.",
        words.LIVE_WAITS_FOR_STAGE,
        "The risk guard does not cover Live orders yet, so no daily loss limit would stop this "
        "strategy. Live waits for it.",
        "No alert was refused.",
    ]
    assert (answer["live_allowed"], answer["live_blocked_why"]) == (
        False,
        words.LIVE_WAITS_FOR_STAGE,
    )


def test_what_is_in_the_way_today_is_said_only_then(store, desk, made, monkeypatch):
    monkeypatch.setenv(flag.ENV, "on")
    desk.guard = "on"
    strategy, token = made()
    answer = read(store, desk, strategy)
    assert (answer["live_allowed"], answer["live_blocked_why"]) == (True, None)
    assert said(answer, "guard")["ok"] is True and said(answer, "stage") is None
    absent = ("held", "kill_switch", "analyze", "semi_auto", "not_confirmed")
    assert not any(said(answer, key) for key in absent)
    send(store, desk, token, "long")
    desk.kill_switch, desk.analyze_app, desk.semi = True, True, True
    answer = read(store, desk, strategy)
    assert said(answer, "held")["sentence"] == (
        "ORB holds NIFTY 24 Nov FUT long in the Sandbox. Close it, then change this."
    )
    assert said(answer, "kill_switch")["sentence"] == words.READY_KILL_SWITCH
    assert said(answer, "analyze")["sentence"] == words.READY_ANALYZE
    assert said(answer, "semi_auto")["sentence"] == words.READY_SEMI_AUTO
    assert said(answer, "days")["sentence"] == (
        "It sent orders on 1 market day so far. Let it run there for 3 or more."
    )


def test_an_order_mode_that_could_not_be_read_is_said(store, desk, made):
    """v0.26.0 review, finding 3: every alert is refused while the order mode is unread (the desk
    answers None), and the step before Live said nothing of it."""
    strategy, _ = made()
    desk.semi = None
    answer = read(store, desk, strategy)
    assert said(answer, "semi_auto") is None
    assert said(answer, "mode_unread") == {
        "key": "mode_unread",
        "ok": False,
        "sentence": (
            "The app could not read its order mode (Auto or Semi-Auto) just now, and every alert "
            "is refused until it can. Open the Action Center page and choose Auto there, then "
            "read this again."
        ),
    }
    desk.semi, desk.key = False, None  # no API key: nothing to ask the order mode with
    answer = read(store, desk, strategy)
    assert said(answer, "semi_auto") is None and said(answer, "mode_unread") is None


def test_an_order_not_confirmed_is_missing_until_it_is_read(store, desk, made):
    strategy, token = made()
    desk.script = [NOT_CONFIRMED]
    send(store, desk, token, "long")
    answer = read(store, desk, strategy)
    assert answer["record"]["not_confirmed"] == 1
    assert said(answer, "not_confirmed")["sentence"] == (
        "1 order was not confirmed. See in the Log what became of it."
    )


def test_an_intraday_note_of_yesterday_is_not_in_the_way(store, desk, made):
    """The page shows it as closed at its session's end, and set_mode clears it: so does this."""
    strategy, token = made(product="MIS")
    send(store, desk, token, "long")
    assert said(read(store, desk, strategy), "held")
    desk.clock = NOW + DAY
    assert said(read(store, desk, strategy), "held") is None


# ---- what it will trade ----------------------------------------------------------------------------

ORDERS = [
    ({}, [
        "Each entry is 1 lot (65) of NIFTY 24 Nov FUT, Carry (NRML), at the market price.",
        "An alert that turns it the other way sends 130 in one order: 65 to close and 65 to open.",
    ]),
    ({"underlying": "BANKNIFTY", "lots": 2, "direction": "long", "product": "MIS"}, [
        "Each entry is 2 lots (60) of BANKNIFTY 24 Nov FUT, Intraday (MIS), at the market price.",
    ]),
    ({"kind": "same", "chart": "NSE:RELIANCE", "product": "CNC", "direction": "long",
      "quantity": 10, "lots": None, "underlying": ""}, [
        "Each entry is 10 shares of RELIANCE, Delivery (CNC), at the market price.",
    ]),
    ({"kind": "option", "expiry_rule": "nearest", "strike_offset": "OTM1", "lots": 2}, [
        "Each entry buys 2 lots (130) of a NIFTY option, Carry (NRML), at the market price: a call "
        "for a long alert, a put for a short one. It never sells an option to open.",
    ]),
    ({"size_mode": "scaled", "multiplier": 65, "max_lots": 3, "lots": None}, [
        "Each order is the chart's size times 65, at most 3 lots (195) of NIFTY 24 Nov FUT, Carry "
        "(NRML), at the market price.",
    ]),
]  # fmt: skip


@pytest.mark.parametrize(("change", "expect"), ORDERS)
def test_the_size_and_the_product_it_will_trade(store, desk, made, change, expect):
    strategy, _token = made(**change)
    answer = read(store, desk, strategy)
    assert answer["orders"] == [
        *expect, "Once Live, ORB stays Active: its next alert in market hours goes to Upstox, with real money.",
    ]  # fmt: skip
    assert desk.price_reads == 0  # no quote is asked for a sentence


def test_with_no_contract_list_the_size_is_said_without_its_units(store, desk, made):
    strategy, _token = made()
    desk.futures = {}
    assert read(store, desk, strategy)["orders"][0] == (
        "Each entry is 1 lot of NIFTY future, this month, Carry (NRML), at the market price."
    )
    desk.known = lambda *args: (_ for _ in ()).throw(RuntimeError("the list broke"))
    desk.futures = {"NIFTY": ["2026-11-24"]}
    assert "1 lot of NIFTY future" in read(store, desk, strategy)["orders"][0]


@pytest.mark.parametrize(
    ("state", "says"),
    [
        (m.STOPPED, "ORB is Stopped: nothing goes to Upstox until you start it, with your phrase."),
        (
            m.EXITS_ONLY,
            "ORB is Stopped for new entries: nothing is bought or sold until you start it.",
        ),
    ],
)
def test_what_setting_it_to_live_changes_at_once(store, desk, made, state, says):
    strategy, _token = made()
    store.set_state(strategy.id, None, state)
    assert read(store, desk, strategy)["orders"][-1] == says


# ---- it informs, and refuses nothing ---------------------------------------------------------------


def test_nothing_missing_holds_the_owner_back(store, desk, made, monkeypatch):
    """No order in the Sandbox, no exit seen, a refused alert: Live is still his to choose."""
    monkeypatch.setenv(flag.ENV, "on")
    desk.guard = "on"
    strategy, token = made()
    desk.clock = at("2026-11-16 20:00:00")
    assert send(store, desk, token, "long").verdict == "market_closed"
    answer = read(store, desk, strategy)
    missing = [check["key"] for check in answer["checks"] if not check["ok"]]
    assert missing == ["days", "exits", "refused"] and answer["live_allowed"] is True
    current = store.strategy(strategy.id)
    live = control.set_mode(
        strategy.id, current.version, m.LIVE, "the app", phrase="STOP", desk=desk, store=store
    )
    assert live.mode == m.LIVE


def test_the_route_answers_the_owner_and_changes_nothing(store, desk, made, monkeypatch):
    fresh_owner()
    monkeypatch.setattr(control, "Desk", lambda: desk)
    monkeypatch.setattr(store_mod, "_shared", store_mod.LazyInit(lambda: store, "test"))
    strategy, _token = made()
    client = make_app().test_client()
    login_session(client)
    before = (store.strategy(strategy.id), store.state(strategy.id))
    path = f"{contract.API_PREFIX}/record"
    got = client.get(f"{path}?id={strategy.id}", headers=csrf_headers(client))
    assert got.status_code == 200 and got.get_json()["status"] == "success"
    gone = client.get(f"{path}?id=9")
    assert (gone.status_code, gone.get_json()["message"]) == (404, words.NOT_FOUND)
    assert (store.strategy(strategy.id), store.state(strategy.id)) == before
    assert desk.emitted == [] and desk.told == [] and desk.placed == []
