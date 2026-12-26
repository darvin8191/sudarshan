"""A single order of the app's own that has to wait is compared with what is held (M6.9, v0.29.0:
`compared.at_the_door`, `kept.noted`).

Through the app's own routes, in Live over a fake Upstox account and in Analyze over the real sandbox
(`approvals_world.py`). What an alert or a script leaves waiting is held to v0.27.0, byte for byte, in
`test_books_route_matrix.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import approvals_world
import pytest
from approvals_world import CONTRACT, LOT, SHARE, WORLDS

from sudarshan.books import compared, expected_mode, kept, surface_exits
from sudarshan.guard import readers

CASES = json.loads((Path(__file__).parent / "vectors" / "compared_at_the_door.json").read_text())
SHARES = {"symbol": SHARE, "exchange": "NSE", "product": "CNC"}


@pytest.fixture(scope="module", autouse=True)
def _the_account_is_gone_after():
    yield
    approvals_world.Live.forget()


@pytest.fixture(params=["live", "analyze"])
def world(monkeypatch, request):
    made = WORLDS[request.param](monkeypatch)
    yield made
    made.rest()


@pytest.fixture
def live(monkeypatch):
    made = approvals_world.Live(monkeypatch)
    yield made
    made.rest()


@pytest.mark.parametrize("kind", ["MARKET", "LIMIT", "SL", "SL-M"])
@pytest.mark.parametrize("case", CASES, ids=[case["what"] for case in CASES])
def test_what_it_does_to_what_is_held_is_noted_and_told(world, case, kind):
    world.hold(case["held"])
    number = world.leave("app", case["side"], case["asked"], kind)
    assert world.note(number) == {"decided_in": world.pipe, case["kept"]: True}
    assert world.answer.get("closes") == (True if case["kept"] == "closes" else None)
    assert "not_compared" not in world.answer
    assert world.sent_now() == []


def test_what_is_held_in_another_product_is_not_what_it_closes(world):
    world.hold(LOT)
    number = world.leave("app", product="MIS")
    assert world.note(number) == {"decided_in": world.pipe, "opens": True}


def test_a_split_order_is_compared_too(world):
    world.hold(2 * LOT)
    world.switch(world.pipe, "semi_auto")
    body = {"symbol": CONTRACT, "product": "NRML", "action": "SELL", "expected_mode": world.pipe}
    reply = world.post("/api/v1/splitorder", **body).get_json()
    assert reply["closes"] is True
    assert world.note(reply["pending_order_id"])["closes"] is True


@pytest.mark.parametrize("book", ["positions", "orders"])
def test_a_book_that_cannot_be_read_leaves_it_not_compared_and_says_so(live, book):
    live.hold(LOT)
    live.upstox.down.add(book)
    number = live.leave("app")
    assert live.note(number) == {"decided_in": "live"}
    assert live.answer["not_compared"] is True and "closes" not in live.answer


def test_the_sandbox_s_books_not_read_is_not_compared_too(monkeypatch):
    import services.sandbox_service as service

    world = approvals_world.Analyze(monkeypatch)
    failed = (False, {"status": "error", "message": "Error getting positions"}, 500)
    monkeypatch.setattr(service, "sandbox_get_positions", lambda *_: failed)
    assert world.note(world.leave("app")) == {"decided_in": "analyze"}
    monkeypatch.setattr(service, "sandbox_get_positions", lambda *_: 1 / 0)
    assert world.note(world.leave("app")) == {"decided_in": "analyze"}
    world.rest()


def test_each_read_of_the_door_s_is_cut_off_after_a_few_seconds(live):
    """The page waits for the answer: a slow Upstox may not hold it for the two minutes one read can
    take. The positions are read first, and the order book after (`fills.py`)."""
    live.hold(LOT)
    live.upstox.reads.clear()
    live.leave("app")
    assert live.upstox.reads == ["positions", "orders"]
    assert set(live.upstox.timeouts.values()) == {readers.READ_LIMIT_S}


def test_an_alert_s_order_and_the_terminal_s_close_are_not_compared(live):
    """An outside request is kept as it came, with no read made for it; the terminal says itself that
    it closes, and reads the books for its own size only."""
    live.hold(LOT)
    live.upstox.reads.clear()
    assert live.note(live.leave("alert")) == {} and live.upstox.reads == []
    assert set(live.answer) == {"status", "message", "mode", "pending_order_id"}
    number = live.leave("close")
    assert live.note(number) == {"decided_in": "live", "closes": True}
    assert live.upstox.reads == ["positions", "orders"]
    assert set(live.answer) == {"status", "message", "mode", "pending_order_id"}


def test_switched_while_the_books_are_read_it_is_refused_and_not_kept(live):
    live.hold(LOT)
    live.switch("live", "semi_auto")
    live.upstox.on["orders"] = [lambda: live.switch("analyze")]
    body = {"symbol": CONTRACT, "product": "NRML", "action": "SELL"}
    reply = live.post("/api/v1/placeorder", expected_mode="live", **body)
    assert (reply.status_code, reply.get_json()["message"]) == (
        412, expected_mode.SWITCHED_TO_ANALYZE,
    )  # fmt: skip
    assert live.waiting() == []


def test_an_order_approved_a_moment_ago_that_upstox_does_not_list_yet_is_not_known(live):
    """He approves a Buy and sets its stop at once: nothing shows the Buy, so "nothing is held" is not
    a fact."""
    live.upstox.unlisted_for = 1
    live.approve(live.leave("app", "BUY"))
    stop = live.leave("app", "SELL", kind="SL")
    assert live.note(stop) == {"decided_in": "live"} and live.answer["not_compared"] is True
    again = live.leave("app", "SELL", kind="SL")  # listed by now
    assert live.note(again) == {"decided_in": "live", "closes": True}


# -- shares held for delivery ---------------------------------------------------------------------------


def test_a_buy_of_shares_closes_nothing_and_asks_nobody(live):
    live.hold(-50, symbol=SHARE, product="CNC")  # sold from Holdings today: no position
    live.upstox.reads.clear()
    number = live.leave("app", "BUY", 50, **SHARES)
    assert live.note(number) == {"decided_in": "live", "opens": True} and live.upstox.reads == []


@pytest.mark.parametrize(
    ("today", "kept_as"), [(10, "closes"), (0, "opens"), (-50, "opens")],
    ids=["bought today", "only in Holdings", "sold from Holdings today"],
)  # fmt: skip
def test_a_sell_of_shares_closes_only_what_was_bought_today(live, today, kept_as):
    live.upstox.shares[SHARE] = 100
    live.hold(today, symbol=SHARE, product="CNC")
    assert live.note(live.leave("app", "SELL", 10, **SHARES)) == {
        "decided_in": "live",
        kept_as: True,
    }


def test_a_protect_waits_as_a_close_without_a_read(world):
    number = world.leave_protect(50)
    assert world.note(number) == {"decided_in": world.pipe, "closes": True}
    if world.pipe == "live":
        assert world.upstox.reads == []


# -- a contract Upstox's positions do not list -------------------------------------------------------------


@pytest.mark.parametrize(("sold", "kept_as"), [(LOT, {"opens": True}), (2 * LOT, {})])
def test_a_contract_with_no_row_is_flat_only_when_its_fills_come_to_nothing(live, sold, kept_as):
    """Bought and sold again this morning, and no row of it now: an entry goes as it always did.
    Anything else with no row is not known (`fills.row_overdue`)."""
    for side, quantity in (("BUY", LOT), ("SELL", sold)):
        live.upstox.fill(side, quantity)["exchange_timestamp"] = "2026-12-01 09:16:03"
    assert live.note(live.leave("app", "BUY")) == {"decided_in": "live", **kept_as}


def test_another_broker_s_order_is_kept_as_before(live, monkeypatch):
    """Only Upstox's books can be read here: for any other nothing is compared, now or later."""
    monkeypatch.setattr(surface_exits, "upstox_book", lambda *_: surface_exits.Book(sized=False))
    assert live.note(live.leave("app")) == {"decided_in": "live", "opens": True}


# -- the rule itself -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("side", "asked", "held", "does"),
    [
        ("SELL", 65, 65, "closes"), ("SELL", 66, 65, "turns"), ("SELL", 1, 0, "opens"),
        ("SELL", 1, -1, "adds"), ("BUY", 65, -130, "closes"), ("BUY", 131, -130, "turns"),
        ("BUY", 1, 1, "adds"), ("sell", 65, 65, "closes"),
    ],
)  # fmt: skip
def test_what_an_order_does(side, asked, held, does):
    assert compared.effect(side, asked, held) == does


def test_a_row_that_says_nothing_of_what_it_does_reads_as_not_compared():
    """So a row kept by v0.28.0 is compared when it is approved, never sent on trust."""
    for note, reads in (
        ({"decided_in": "live"}, True), ({"decided_in": "live", "opens": True}, False),
        ({"decided_in": "live", "closes": True}, False), ({}, False), ({"closes": "yes"}, False),
    ):  # fmt: skip
        assert kept.taken({kept.KEY: note})[1].not_compared is reads


def test_the_orders_just_sent_are_forgotten_once_listed_or_old(monkeypatch):
    sent, now = compared._Sent(), [1000.0]
    monkeypatch.setattr(compared.time, "monotonic", lambda: now[0])
    sent.note("X", "1")
    sent.note("X", "2")
    assert (
        sent.unlisted("x", {"1": "open"}) and sent.unlisted("X", {}) and not sent.unlisted("Y", {})
    )
    assert not sent.unlisted("X", None)  # not read: refused on its own account
    assert not sent.unlisted("X", {"2": "complete"})
    sent.note("X", "3")
    now[0] += 151
    assert not sent.unlisted("X", {})
    sent.note("Y", "4")
    assert set(sent._ids) == {"Y"}  # nothing outlives its use
