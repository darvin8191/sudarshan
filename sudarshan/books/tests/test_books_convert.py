"""A position converted from Intraday to a product that is kept (M6.9): what is asked of Upstox, that
it is asked once, that every answer is settled from the positions, and that the sandbox does the
same with its funds and positions still agreeing. Only Upstox's HTTP client is faked
(convert_world.py); no test asks Upstox."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import convert_world as world
import pytest
from convert_world import CE, SHARE, asked
from leftover_world import USER

from sudarshan.books import convert, exit_guard, leftover_books, order_flags

PLACE = ("NFO", CE, "MIS")


# ---- what is asked of Upstox ----------------------------------------------------------------------


def test_the_whole_of_an_option_becomes_nrml_with_one_request(monkeypatch):
    upstox = world.live(monkeypatch)
    answer, status = convert.convert(USER, asked(130))
    assert status == 200 and answer["outcome"] == "converted" and answer["status"] == "success"
    assert answer["message"] == (
        "Converted 130 NIFTY 25900 CE to NRML, carried forward. It stays open until you exit it or "
        "it expires."
    )
    # NOT CONFIRMED from Upstox's documentation: see broker/upstox/api/convert_api.py.
    assert upstox.asked == [{
        "method": "PUT", "url": "https://api.upstox.com/v2/portfolio/convert-position",
        "instrument_token": "NSE_FO|1001", "old_product": "I", "new_product": "D",
        "transaction_type": "BUY", "quantity": 130,
    }]  # fmt: skip
    assert upstox.held == {"I": 0, "D": 130}
    assert upstox.paced == ["order"]  # its turn in the order budget, never the reads'


def test_a_part_a_short_and_shares(monkeypatch):
    upstox = world.live(monkeypatch)
    assert convert.convert(USER, asked(65))[0]["outcome"] == "converted"
    assert upstox.held == {"I": 65, "D": 65}
    upstox = world.live(monkeypatch, held={"I": -65})
    answer, _status = convert.convert(USER, asked(65, "request-0002", side="SHORT"))
    assert answer["outcome"] == "converted" and upstox.asked[0]["transaction_type"] == "SELL"
    assert upstox.held == {"I": 0, "D": -65}
    upstox = world.live(monkeypatch, SHARE, {"I": 40})
    share = asked(15, "request-0003", exchange="NSE", symbol=SHARE)
    answer, _status = convert.convert(USER, share)
    assert answer["message"].startswith("Converted 15 SBIN to Delivery (CNC).")
    assert upstox.held == {"I": 25, "D": 15}


def test_what_is_already_held_in_the_kept_product_is_added_to(monkeypatch):
    upstox = world.live(monkeypatch, held={"I": 65, "D": 65})
    assert convert.convert(USER, asked(65))[0]["outcome"] == "converted"
    assert upstox.held == {"I": 0, "D": 130}


def test_everything_unconfirmed_about_the_call_is_in_one_function():
    code = Path(convert.__file__).parents[2] / "broker" / "upstox" / "api" / "convert_api.py"
    text = code.read_text(encoding="utf-8")
    one = text[text.index("def _upstox_conversion(") : text.index("def convert_position(")]
    assert "NOT CONFIRMED FROM UPSTOX'S DOCUMENTATION" in one
    for assumed in ("convert-position", "old_product", "new_product", '"complete"', '"PUT"'):
        assert assumed in one and assumed not in text.replace(one, ""), assumed


# ---- every answer, settled from the positions ------------------------------------------------------

ANSWERS = [
    # name, what Upstox does, what the owner is told, status, whether exits are held after
    ("converted, and the positions show it", world.DONE, 0, "converted", 200, False),
    ("taken, and the positions lag", world.DONE, 99, "accepted", 200, True),
    ("refused for margin", world.MARGIN, 0, "refused", 409, False),
    ("no connection was made", world.NEVER_SENT, 0, "refused", 409, False),
    ("no answer, and nothing moved", world.TIMES_OUT, 0, "unconfirmed", 502, True),
    ("no answer, and the positions show it", world.TIMES_OUT_MOVED, 0, "converted", 200, False),
    ("Upstox broke", world.BROKE, 0, "unconfirmed", 502, True),
    ("an answer of another shape, nothing moved", world.STRANGE, 0, "unconfirmed", 502, True),
    ("an answer of another shape, the positions show it", world.STRANGE_MOVED, 0, "converted",
     200, False),
]  # fmt: skip


@pytest.mark.parametrize(
    "name, fate, lag, outcome, code, held", ANSWERS, ids=[each[0] for each in ANSWERS]
)
def test_an_answer_is_what_the_positions_say(monkeypatch, name, fate, lag, outcome, code, held):
    upstox = world.live(monkeypatch)
    upstox.fate, upstox.lag = fate, lag
    answer, status = convert.convert(USER, asked(130))
    assert (answer["outcome"], status) == (outcome, code)
    assert len(upstox.asked) == 1  # sent once, whatever came back
    assert (answer.get("not_confirmed") is True) == (outcome == "unconfirmed")
    with exit_guard.EXITS.one("live", PLACE) as busy:
        assert (busy is not None) == held
        if held:
            assert "do not show it yet, so no exit was sent" in busy


def test_the_words_of_a_refusal_are_upstox_s_without_its_code(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.fate = world.MARGIN
    answer, _status = convert.convert(USER, asked(130))
    assert answer["message"] == (
        "Upstox did not convert NIFTY 25900 CE: Margin is short by 81,960. It is still Intraday "
        "(MIS)."
    )


def test_a_lag_shorter_than_the_wait_is_seen_through(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.lag = 2
    start = upstox.clock.now
    assert convert.convert(USER, asked(130))[0]["outcome"] == "converted"
    assert upstox.clock.now - start <= convert.SHOWS_FOR_S


# ---- once, and never beside an exit --------------------------------------------------------------


def test_the_same_request_twice_converts_once(monkeypatch):
    upstox = world.live(monkeypatch)
    first = convert.convert(USER, asked(65))
    assert convert.convert(USER, asked(65)) == first
    assert len(upstox.asked) == 1 and upstox.held == {"I": 65, "D": 65}


def test_a_second_request_landing_at_the_send_is_refused(monkeypatch):
    """The competing requests land between the checks and Upstox's answer: another conversion of
    the same position, the same request again, and an exit of the position."""
    upstox = world.live(monkeypatch)
    seen = []

    def landing():
        if len(upstox.asked) == 1:
            seen.append(convert.convert(USER, asked(65, "request-0002")))
            seen.append(convert.convert(USER, asked(65)))
            with exit_guard.EXITS.one("live", PLACE) as busy:
                seen.append(busy)

    upstox.on_ask = landing
    assert convert.convert(USER, asked(65))[0]["outcome"] == "converted"
    (other, other_status), (same, same_status), exit_said = seen
    assert other_status == 409 and "was being converted" in other["message"]
    assert same_status == 409 and same["message"] == convert.STILL_SAID
    assert "no exit was sent" in exit_said
    assert len(upstox.asked) == 1 and upstox.held == {"I": 65, "D": 65}


def test_an_exit_on_its_way_holds_the_conversion(monkeypatch):
    upstox = world.live(monkeypatch)
    with exit_guard.EXITS.one("live", PLACE):
        answer, status = convert.convert(USER, asked(130))
    assert status == 409 and "is already on its way" in answer["message"]
    assert "Nothing was converted" in answer["message"] and upstox.asked == []


def test_a_part_that_may_have_gone_is_not_asked_for_again_until_the_positions_show_it(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.lag = 99
    assert convert.convert(USER, asked(65))[0]["outcome"] == "accepted"
    answer, status = convert.convert(USER, asked(65, "request-0002"))
    assert status == 409 and len(upstox.asked) == 1
    assert "do not show it yet" in answer["message"]


def test_a_request_that_breaks_is_not_confirmed_and_never_runs_again(monkeypatch):
    upstox = world.live(monkeypatch)

    def broken(*args):
        raise RuntimeError("test only")

    monkeypatch.setattr(convert, "_shown", broken)
    with pytest.raises(RuntimeError):
        convert.convert(USER, asked(130))
    answer, status = convert.convert(USER, asked(130))
    assert status == 502 and answer["not_confirmed"] is True and len(upstox.asked) == 1
    with exit_guard.EXITS.one("live", PLACE) as busy:
        assert busy is not None  # it may have gone: no exit from the old row


def test_forty_requests_with_one_id_are_one():
    requests, ready, won = convert.Requests(), threading.Barrier(40), []

    def take():
        ready.wait()
        if requests.begin("request-0001") is None:
            won.append(1)

    threads = [threading.Thread(target=take) for _ in range(40)]
    for each in threads:
        each.start()
    for each in threads:
        each.join()
    assert len(won) == 1
    for n in range(3 * convert.REQUESTS_KEPT):
        requests.begin(f"request-{n:05d}")
    assert len(requests._answers) == convert.REQUESTS_KEPT


# ---- sized from the books, read inside the claim ---------------------------------------------------


@pytest.mark.parametrize(
    "held, ask, words",
    [
        ({"I": 65}, {"quantity": 130}, "You hold 65 of NIFTY 25900 CE in MIS, not 130"),
        ({"I": 0}, {}, "no longer show NIFTY 25900 CE as this position in MIS"),
        ({"D": 130}, {}, "no longer show"),
        ({"I": -130}, {}, "no longer show"),
        ({"I": 130}, {"side": "SHORT"}, "no longer show"),
        ({"I": 130, "D": -65}, {}, "also held the other way: 65 sold in NRML"),
        ({"I": 130}, {"quantity": 100}, "convert whole lots of 65"),
    ],
)  # fmt: skip
def test_what_the_books_do_not_allow_is_not_asked(monkeypatch, held, ask, words):
    upstox = world.live(monkeypatch, held=held)
    answer, status = convert.convert(USER, {**asked(130), **ask})
    assert status in (400, 409) and words in answer["message"], answer
    assert "Nothing was converted" in answer["message"] and upstox.asked == []


def test_a_position_sold_a_moment_ago_is_not_converted_though_its_row_still_shows_it(monkeypatch):
    """The positions lag the last fill: the order book has the sale, the row does not."""
    upstox = world.live(monkeypatch)
    real = upstox._orders
    sale = upstox._order(9, "SELL", "LIMIT", 130, "I", 130, "complete", price=132.0)
    monkeypatch.setattr(upstox, "_orders", lambda: [*real(), sale])
    answer, status = convert.convert(USER, asked(130))
    assert status == 409 and "no longer show" in answer["message"] and upstox.asked == []


def test_an_order_at_market_on_it_holds_the_conversion(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.rest("SELL", "MARKET", 65)
    answer, status = convert.convert(USER, asked(130))
    assert status == 409 and "An order at market is still working" in answer["message"]
    assert upstox.asked == []


@pytest.mark.parametrize("book", ["positions", "orders", "trades"])
def test_a_book_that_does_not_answer_converts_nothing(monkeypatch, book):
    upstox = world.live(monkeypatch)
    upstox.fail = {book}
    answer, status = convert.convert(USER, asked(130))
    assert status == 409 and "could not be read just now" in answer["message"]
    assert upstox.asked == []
    with exit_guard.EXITS.one("live", PLACE) as busy:
        assert busy is None  # nothing went: exits go


def test_the_stops_and_targets_that_stay_in_mis_are_named(monkeypatch):
    upstox = world.live(monkeypatch)
    upstox.rest("SELL", "SL", 130, trigger=88.0, price=87.1)
    upstox.rest("SELL", "LIMIT", 65, price=132.0)
    upstox.rest("BUY", "LIMIT", 65, price=90.0)  # an add, not a closing order
    upstox.rest("SELL", "SL", 65, letter="D", trigger=80.0)  # already in NRML
    answer, _status = convert.convert(USER, asked(130))
    assert answer["outcome"] == "converted" and answer["left"] == [
        {"kind": "stop", "quantity": 130, "trigger": 88.0, "price": 87.1},
        {"kind": "target", "quantity": 65, "trigger": 0.0, "price": 132.0},
    ]


# ---- off, the wrong book, and what may be asked ------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "off", "yes", "1", "sandbox"])
def test_off_or_sandbox_only_converts_nothing_in_live(monkeypatch, value):
    upstox = world.live(monkeypatch)
    if value is None:
        monkeypatch.delenv(order_flags.CONVERT_POSITION)
    else:
        monkeypatch.setenv(order_flags.CONVERT_POSITION, value)
    answer, status = convert.convert(USER, asked(130))
    assert (status, answer["message"]) == (403, convert.OFF_SAID) and upstox.asked == []


def test_the_other_mode_no_login_and_the_kill_switch_convert_nothing(monkeypatch, tmp_path):
    from datetime import UTC, datetime

    from sudarshan.guard import flag, gate, store

    upstox = world.live(monkeypatch)
    world.owner(monkeypatch, analyze=True)
    answer, status = convert.convert(USER, asked(130))
    assert status == 409 and "The app is in Analyze mode now" in answer["message"]
    world.owner(monkeypatch, analyze=False, token=None)
    assert convert.convert(USER, asked(130, "request-0002"))[1] == 403
    world.owner(monkeypatch, analyze=False)
    kept = store.RiskStore(tmp_path / "risk.db")
    guard = gate.Gate(store=kept)
    guard.set_state(
        store.KillSwitchState(on=True, since=datetime(2026, 12, 23, 5, tzinfo=UTC), surface="app")
    )
    monkeypatch.setattr(gate, "GATE", guard)
    monkeypatch.setenv(flag.ENV, "on")
    answer, status = convert.convert(USER, asked(130, "request-0003"))
    assert (status, answer["message"]) == (403, convert.KILL_SWITCH_SAID)
    assert upstox.asked == []
    kept.dispose()


@pytest.mark.parametrize(
    "change",
    [
        {"request": None}, {"request": "short"}, {"mode": "both"}, {"mode": None},
        {"exchange": "MCX"}, {"exchange": None}, {"symbol": ""}, {"symbol": 5},
        {"symbol": "NIFTY29DEC2699900CE"}, {"side": "BUY"}, {"side": None}, {"quantity": 0},
        {"quantity": -65}, {"quantity": "65"}, {"quantity": 65.0}, {"quantity": True},
    ],
)  # fmt: skip
def test_a_request_that_is_not_one_is_refused(monkeypatch, change):
    upstox = world.live(monkeypatch)
    answer, status = convert.convert(USER, {**asked(130), **change})
    assert status == 400 and answer["outcome"] == "refused" and upstox.asked == []


def test_shares_sold_first_cannot_become_delivery(monkeypatch):
    upstox = world.live(monkeypatch, SHARE, {"I": -40})
    ask = asked(40, exchange="NSE", symbol=SHARE, side="SHORT")
    answer, status = convert.convert(USER, ask)
    assert status == 400 and "only shares you bought can become Delivery" in answer["message"]
    assert upstox.asked == []


# ---- the sandbox does the same, and its funds and positions agree -----------------------------------


@pytest.fixture
def listed():
    world.list_contracts()
    yield
    world.drop_contracts()


def agree() -> None:
    from sandbox.fund_manager import reconcile_margin

    assert reconcile_margin(USER, auto_fix=False)[0] is False


def sandboxed(quantity: int, **more) -> dict:
    return convert.convert(USER, asked(quantity, **{"mode": "sandbox", **more}))


def test_the_sandbox_moves_the_quantity_and_its_margin(monkeypatch, listed):
    world.sandbox(monkeypatch, {"MIS": (130, 100.0, 13_000.0)})
    answer, status = sandboxed(65)
    assert (answer["outcome"], status) == ("converted", 200), answer
    rows, funds = world.sandbox_books()
    assert rows == {"MIS": (65, 100.0, 6_500.0), "NRML": (65, 100.0, 6_500.0)}
    assert funds == (100_000.0, 13_000.0)
    agree()
    answer, _status = sandboxed(65, request="request-0002")
    rows, _funds = world.sandbox_books()
    assert rows == {"MIS": (0, 100.0, 0.0), "NRML": (130, 100.0, 13_000.0)}
    agree()


def test_shares_need_their_whole_value_as_delivery(monkeypatch, listed):
    """40 shares at ₹800: ₹6,400 held for them as Intraday, ₹32,000 needed as Delivery."""
    share = {"exchange": "NSE", "symbol": SHARE}
    world.sandbox(monkeypatch, {"MIS": (40, 800.0, 6_400.0)}, symbol=SHARE)
    assert sandboxed(40, **share)[0]["outcome"] == "converted"
    rows, funds = world.sandbox_books(SHARE)
    assert rows == {"MIS": (0, 800.0, 0.0), "CNC": (40, 800.0, 32_000.0)}
    assert funds == (74_400.0, 32_000.0)
    agree()


def test_the_sandbox_refuses_what_its_funds_cannot_carry_and_changes_nothing(monkeypatch, listed):
    share = {"exchange": "NSE", "symbol": SHARE}
    world.sandbox(monkeypatch, {"MIS": (40, 800.0, 6_400.0)}, cash=10_000.0, symbol=SHARE)
    before = world.sandbox_books(SHARE)
    answer, status = sandboxed(40, **share)
    assert status == 409 and answer["message"] == (
        "The sandbox did not convert SBIN: it needs ₹25,600.00 more margin than is available. It is "
        "still Intraday (MIS)."
    )
    assert world.sandbox_books(SHARE) == before
    agree()


def test_what_is_kept_already_is_averaged_and_the_other_side_is_refused(monkeypatch, listed):
    world.sandbox(monkeypatch, {"MIS": (65, 100.0, 6_500.0), "NRML": (65, 110.0, 7_150.0)})
    assert sandboxed(65)[0]["outcome"] == "converted"
    rows, _funds = world.sandbox_books()
    assert rows["NRML"] == (130, 105.0, 13_650.0)
    agree()
    world.sandbox(monkeypatch, {"MIS": (65, 100.0, 6_500.0), "NRML": (-65, 110.0, 7_150.0)})
    answer, status = sandboxed(65, request="request-0002")
    assert status == 409 and "also held the other way" in answer["message"]


def test_a_sandbox_fill_landing_at_the_move_is_not_lost(monkeypatch, listed):
    """The fill of another order commits between the first read and the sandbox's own locked one:
    the move is refused, or sized on what is held then, never on the old row."""
    from sqlalchemy import text

    from database.sandbox_db import engine
    from sudarshan.books import convert_sandbox

    world.sandbox(monkeypatch, {"MIS": (130, 100.0, 13_000.0)})
    real = convert_sandbox._move

    def landed(*args):
        with engine.begin() as other:
            other.execute(
                text("UPDATE sandbox_positions SET quantity=65, margin_blocked=6500 "
                     "WHERE user_id=:u AND product='MIS'"), {"u": USER},
            )  # fmt: skip
            other.execute(
                text("UPDATE sandbox_funds SET used_margin=6500 WHERE user_id=:u"), {"u": USER}
            )
        return real(*args)

    monkeypatch.setattr(convert_sandbox, "_move", landed)
    answer, status = sandboxed(130)
    assert status == 409 and "changed a moment ago" in answer["message"]
    assert world.sandbox_books()[0] == {"MIS": (65, 100.0, 6_500.0)}
    agree()


def test_the_sandbox_never_asks_upstox(monkeypatch, listed):
    import broker.upstox.api.convert_api as convert_api

    def never(*args):
        raise AssertionError("a sandbox conversion asked Upstox")

    monkeypatch.setattr(convert_api, "convert_position", never)
    world.sandbox(monkeypatch, {"MIS": (65, 100.0, 6_500.0)})
    assert sandboxed(65)[0]["outcome"] == "converted"


# ---- how it is written ------------------------------------------------------------------------------


def test_it_places_changes_and_cancels_no_order():
    for module in (convert, leftover_books):
        code = Path(module.__file__).read_text(encoding="utf-8")
        assert not re.search(r"place_order|cancel_order|modify_order|place_smart", code)
    sandbox = Path(convert.__file__).with_name("convert_sandbox.py").read_text(encoding="utf-8")
    assert not re.search(r"OrderManager|SandboxOrders|SandboxTrades", sandbox)
