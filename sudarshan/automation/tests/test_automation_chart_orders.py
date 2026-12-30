"""An alert from a stock's future, a dated one or a BSE index future becomes the right order (M12.10,
piece C6). ORDER PATH.

Everything runs on the tests' fake desk, and the last tests read a contract list of OpenAlgo's own
shape in which stocks have futures and options on NSE and on BSE, as Upstox's has.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from automation_world import TV, FakeDesk, at, strategy_alert

from sudarshan.automation import contract, control, flag, intake, readiness
from sudarshan.automation import model as m
from sudarshan.automation.desk import Desk
from sudarshan.watchlists.master import Master

NOON = at("2026-11-16 12:00:00")
LAST_DAY = at("2026-11-24 10:00:00")


@pytest.fixture(autouse=True)
def _sandbox_stage(monkeypatch):
    monkeypatch.setenv(flag.ENV, "sandbox")
    intake._per_link.clear()
    intake._refused.clear()


@pytest.fixture
def desk():
    made = FakeDesk(NOON)
    nse, bse = ["2026-11-24", "2026-12-29"], ["2026-11-26", "2026-12-31"]
    made.futures |= {"RELIANCE": nse, "M&M": nse}
    made.bse_futures = {"SENSEX": bse, "RELIANCE": bse}
    made.listed |= {
        ("NFO", "RELIANCE24NOV26FUT"), ("NFO", "RELIANCE29DEC26FUT"), ("NFO", "M&M24NOV26FUT"),
        ("BFO", "SENSEX26NOV26FUT"), ("BFO", "SENSEX31DEC26FUT"), ("BFO", "RELIANCE26NOV26FUT"),
    }  # fmt: skip
    made.lots |= {"RELIANCE": 500, "M&M": 200, "SENSEX": 20}
    return made


def on_chart(store, chart, **change):
    form = {"name": "ORB", "kind": "same", "chart": chart, "product": "MIS", "lots": 1, **change}
    strategy, token = store.create(contract.clean(form))
    return store.set_state(strategy.id, strategy.version, m.ACTIVE), token


def fire(store, desk, token, position, chart, after=1, **more):
    """One alert as TradingView sends it from ``chart``, fired a second before it arrives."""
    desk.clock += after
    body = strategy_alert(position, desk.clock - 1, ticker=chart, **more)
    return intake.handle(token, body, TV, desk, store)


def orders(desk):
    return [
        (o["exchange"], o["symbol"], o["product"], o["action"], o["position_size"])
        for o in desk.placed
    ]


@pytest.mark.parametrize(
    ("chart", "sent", "exchange", "symbol", "size"),
    [
        ("NSE:RELIANCE1!", "NSE:RELIANCE1!", "NFO", "RELIANCE24NOV26FUT", "500"),
        ("NSE:RELIANCE2!", "NSE:RELIANCE2!", "NFO", "RELIANCE29DEC26FUT", "500"),
        ("NSE:RELIANCEZ2026", "NSE:RELIANCEZ2026", "NFO", "RELIANCE29DEC26FUT", "500"),
        ("NSE:M_M1!", "NSE:M_M1!", "NFO", "M&M24NOV26FUT", "200"),
        ("NSE:M&M1!", "NSE:M_M1!", "NFO", "M&M24NOV26FUT", "200"),  # typed as the share is written
        ("BSE:BSX1!", "BSE:BSX1!", "BFO", "SENSEX26NOV26FUT", "20"),
        ("BSE:SENSEX1!", "BSE:BSX1!", "BFO", "SENSEX26NOV26FUT", "20"),  # typed as the index
        ("BSE:BSXZ2026", "BSE:BSXZ2026", "BFO", "SENSEX31DEC26FUT", "20"),
    ],
)
def test_a_futures_chart_trades_its_own_contract(store, desk, chart, sent, exchange, symbol, size):
    _, token = on_chart(store, chart)
    assert fire(store, desk, token, "long", sent).verdict == "sent"
    assert fire(store, desk, token, "flat", sent, before="long").verdict == "sent"
    assert orders(desk) == [
        (exchange, symbol, "MIS", "BUY", size), (exchange, symbol, "MIS", "SELL", "0"),
    ]  # fmt: skip


def test_an_exit_goes_to_the_contract_entered_after_the_chart_has_moved_on(store, desk):
    strategy, token = on_chart(store, "NSE:RELIANCE1!", product="NRML")
    desk.clock = at("2026-11-23 15:00:00")
    assert fire(store, desk, token, "long", "NSE:RELIANCE1!").verdict == "sent"
    desk.clock = LAST_DAY  # from this morning on 1! means December's
    assert fire(store, desk, token, "flat", "NSE:RELIANCE1!", before="long").verdict == "sent"
    assert fire(store, desk, token, "long", "NSE:RELIANCE1!", before="flat").verdict == "sent"
    assert [(symbol, size) for _, symbol, _, _, size in orders(desk)] == [
        ("RELIANCE24NOV26FUT", "500"), ("RELIANCE24NOV26FUT", "0"), ("RELIANCE29DEC26FUT", "500"),
    ]  # fmt: skip
    assert store.state(strategy.id).held_symbol == "RELIANCE29DEC26FUT"


def test_a_dated_contract_past_its_stop_sends_nothing_and_says_which_chart_to_use(store, desk):
    strategy, token = on_chart(store, "NSE:NIFTYX2026")
    desk.clock = at("2026-11-24 15:40:01")
    desk.special[("2026-11-24", "NFO")] = ("09:15", "15:45")  # the exchange is still open
    got = fire(store, desk, token, "long", "NSE:NIFTYX2026")
    assert got.verdict == "not_mapped" and desk.placed == []
    assert got.sentence == (
        "ORB: the November 2026 future of NIFTY has stopped trading. Nothing was sent. Put the "
        "alert on the chart NSE:NIFTY1!, which moves to the next month by itself, and write that "
        "chart in the strategy."
    )
    assert desk.told[-1][2] == got.sentence  # on Telegram too
    state = store.state(strategy.id)
    assert (state.last_target, state.held_symbol) == (0, None)


def test_a_carry_position_is_not_opened_in_a_dated_contract_on_its_last_day(store, desk):
    """1! has moved on by then; a dated chart cannot, and a stock's future held past today would be
    settled in shares."""
    desk.clock = LAST_DAY
    _, token = on_chart(store, "NSE:RELIANCEX2026", product="NRML")
    got = fire(store, desk, token, "long", "NSE:RELIANCEX2026")
    assert got.verdict == "not_mapped" and desk.placed == []
    assert "stops trading today, and a carry position is not opened in it" in got.sentence
    _, intraday = on_chart(store, "NSE:RELIANCEX2026", name="DAY")
    assert fire(store, desk, intraday, "long", "NSE:RELIANCEX2026").verdict == "sent"
    assert orders(desk) == [("NFO", "RELIANCE24NOV26FUT", "MIS", "BUY", "500")]


def test_a_carry_position_in_a_dated_contract_can_still_be_closed_on_its_last_day(store, desk):
    _, token = on_chart(store, "NSE:RELIANCEX2026", product="NRML")
    desk.clock = at("2026-11-23 15:00:00")
    assert fire(store, desk, token, "long", "NSE:RELIANCEX2026").verdict == "sent"
    desk.clock = LAST_DAY
    assert fire(store, desk, token, "flat", "NSE:RELIANCEX2026", before="long").verdict == "sent"
    assert orders(desk)[-1] == ("NFO", "RELIANCE24NOV26FUT", "NRML", "SELL", "0")


def test_a_chart_saved_before_this_release_whose_name_is_not_read_sends_nothing(store, desk):
    """The form refuses such a chart now; a strategy saved on one earlier says why at its alert."""
    strategy, token = on_chart(store, "NSE:RELIANCE1!")
    store.update(strategy.id, strategy.version, {"chart": "BSE:RELI1!", "exchange": "BFO"})
    got = fire(store, desk, token, "long", "BSE:RELI1!")
    assert got.verdict == "not_mapped" and desk.placed == []
    assert "cannot tell whose future BSE:RELI1! is" in got.sentence


def test_the_check_sheet_reads_a_stock_futures_chart(store, desk):
    strategy, _ = on_chart(store, "NSE:RELIANCE1!")
    body = strategy_alert("long", NOON - 1, ticker="NSE:RELIANCE1!")
    got = intake.check(strategy.id, body, desk, store)
    assert got["sentence"] == (
        "Would send an order to the Sandbox to be long 500 RELIANCE 24 Nov FUT."
    )


@pytest.mark.parametrize(
    ("chart", "says"),
    [
        ("NSE:RELIANCE1!", "RELIANCE future, this month"),
        ("NSE:RELIANCEZ2026", "RELIANCE future, December 2026"),
        ("BSE:BSX2!", "SENSEX future, next month"),
        ("NSE:NIFTY261124C25000", "NIFTY261124C25000"),
    ],
)
def test_the_card_says_what_a_chart_trades(store, desk, chart, says):
    strategy, _ = on_chart(store, chart, direction="long")
    shown = control.view(strategy, store, int(desk.clock * 1000))
    assert shown["trades"] == f"{says} · Intraday · 1 lot"


def test_two_strategies_cannot_be_active_on_one_shares_future_named_two_ways(store, desk):
    on_chart(store, "NSE:M_M1!")
    form = {"name": "Second", "kind": "future", "underlying": "M&M", "product": "MIS", "lots": 1}
    second, _ = store.create(contract.clean(form))
    from sudarshan.automation.store import Taken

    with pytest.raises(Taken, match="ORB"):
        store.set_state(second.id, second.version, m.ACTIVE)


# ---- the real desk over a contract list in which a stock trades on both exchanges --------------


def row(exchange, symbol, underlying=None, expiry=None, kind=None, strike=None, lot=1):
    return SimpleNamespace(
        exchange=exchange, symbol=symbol, name=underlying or symbol, token=symbol, expiry=expiry,
        strike=strike, lotsize=lot, instrumenttype=kind or "EQ", underlying=underlying,
    )  # fmt: skip


class Snapshot:
    """OpenAlgo's snapshot, as far as the master reader looks at it."""

    def __init__(self, rows):
        self.by_exchange: dict[str, list] = {}
        for r in rows:
            self.by_exchange.setdefault(r.exchange, []).append(r)
        self.by_symbol_exchange = {(r.symbol, r.exchange): r for r in rows}
        self.by_token = {r.token: r for r in rows}


@pytest.fixture
def real_desk(monkeypatch):
    rows = [row("NSE", "RELIANCE"), row("BSE", "RELIANCE")]
    for exchange, days, lot in (
        ("NFO", ("24-NOV-26", "29-DEC-26"), 500), ("BFO", ("26-NOV-26", "31-DEC-26"), 500),
    ):  # fmt: skip
        for day in days:
            code = day.replace("-", "")
            rows.append(row(exchange, f"RELIANCE{code}FUT", "RELIANCE", day, "FUT", lot=lot))
            for strike in (1300.0, 1320.0, 1340.0) if exchange == "NFO" else (1310.0, 1330.0):
                for side in ("CE", "PE"):
                    name = f"RELIANCE{code}{int(strike)}{side}"
                    rows.append(row(exchange, name, "RELIANCE", day, side, strike, lot))
    # A holiday can bring both exchanges' expiry to one day: BSE's strikes then are not NSE's.
    shared = ("BFO", "RELIANCE29DEC261310CE", "RELIANCE", "29-DEC-26", "CE", 1310.0, 500)
    snapshot = Snapshot([*rows, row(*shared)])
    master = Master(source=lambda: snapshot)
    made = Desk()
    monkeypatch.setattr(made, "_master", lambda: master)
    monkeypatch.setattr(made, "indices", lambda: frozenset({"NIFTY", "SENSEX"}))
    monkeypatch.setattr(made, "closes", lambda dates, exchange: {})
    monkeypatch.setattr(made, "underlying_price", lambda underlying, exchange: 1321.0)
    monkeypatch.setattr(made, "now", lambda: NOON)
    return made


def resolved(desk, **form):
    strategy = m.Strategy(id=1, name="S", **{
        key: value for key, value in contract.clean({"name": "S", "product": "MIS", "lots": 1, **form}).items()
        if key != "name"
    })  # fmt: skip
    got = intake.resolve(strategy, desk, int(NOON * 1000), desk.indices(), entering=True)
    return (got.exchange, got.symbol)


@pytest.mark.parametrize(
    ("form", "contract_"),
    [
        ({"kind": "future", "underlying": "RELIANCE"}, ("NFO", "RELIANCE24NOV26FUT")),
        ({"kind": "future", "underlying": "RELIANCE", "expiry_rule": "next_month"},
         ("NFO", "RELIANCE29DEC26FUT")),
        ({"kind": "future", "underlying": "RELIANCE", "exchange": "BFO"}, ("BFO", "RELIANCE26NOV26FUT")),
        ({"kind": "same", "chart": "NSE:RELIANCE1!"}, ("NFO", "RELIANCE24NOV26FUT")),
        ({"kind": "same", "chart": "NSE:RELIANCEX2026"}, ("NFO", "RELIANCE24NOV26FUT")),
        ({"kind": "option", "underlying": "RELIANCE", "expiry_rule": "month"},
         ("NFO", "RELIANCE24NOV261320CE")),
        ({"kind": "option", "underlying": "RELIANCE", "expiry_rule": "month", "exchange": "BFO"},
         ("BFO", "RELIANCE26NOV261330CE")),
    ],
)  # fmt: skip
def test_a_stock_on_both_exchanges_takes_the_expiry_of_its_own(real_desk, form, contract_):
    """The two exchanges' expiry days were read as one list: the last day of the month was BSE's
    Thursday, and NSE's future of a stock was refused as not listed."""
    assert resolved(real_desk, **form) == contract_


def test_strikes_are_one_exchanges_even_on_a_day_both_expire(real_desk):
    assert real_desk.strikes("RELIANCE", "2026-12-29", "NFO") == [1300.0, 1320.0, 1340.0]
    assert real_desk.strikes("RELIANCE", "2026-12-29", "BFO") == [1310.0]
    assert real_desk.strikes("RELIANCE", "2026-12-30", "NFO") == []


def test_the_real_desk_with_no_contract_list(monkeypatch):
    made = Desk()
    monkeypatch.setattr(made, "_master", lambda: Master(source=lambda: None))
    assert made.future_expiries("RELIANCE", "NFO") == [] == made.option_expiries("RELIANCE", "NFO")
    assert made.strikes("RELIANCE", "2026-11-24", "NFO") == []


def test_the_step_before_live_sizes_a_stock_option_from_its_own_exchange(store, real_desk):
    form = {"name": "S", "kind": "option", "underlying": "RELIANCE", "product": "MIS", "lots": 2}
    strategy, _ = store.create(contract.clean(form))
    symbol, lot = readiness._lot(strategy, real_desk)
    assert symbol.startswith("RELIANCE24NOV26") and lot == 500


# ---- a Delivery share after its day (v0.26.0 review) ---------------------------------------------

SHARE = (True, "NSE", "RELIANCE", "CNC")


def delivered(store, desk):
    """Ten RELIANCE bought for delivery yesterday: a holding today, and no position."""
    strategy, token = on_chart(
        store, "NSE:RELIANCE", name="SWING", product="CNC", lots=None, quantity=10,
        direction="long",
    )  # fmt: skip
    assert fire(store, desk, token, "long", "NSE:RELIANCE").verdict == "sent"
    assert desk.positions[SHARE] == 10
    desk.clock = at("2026-11-17 10:00:00")
    desk.positions[SHARE], desk.shares[(True, "NSE", "RELIANCE")] = 0, 10
    return token


def test_an_exit_for_a_delivered_share_says_that_it_sold_nothing(store, desk):
    """The smart order finds no position to close, in the Sandbox as at Upstox: the exit was lost
    with "no open position" on its line and nothing on Telegram. No holding is sold by an alert;
    the owner is told that the shares are there."""
    token = delivered(store, desk)
    got = fire(store, desk, token, "flat", "NSE:RELIANCE")
    said = (
        "SWING's exit was not sent, and nothing was sold: 10 RELIANCE are in your Holdings in the "
        "Sandbox, and an alert does not sell a holding. A share bought for delivery can be sold "
        "by its alert only on the day it was bought. Sell it yourself from Holdings if you want it "
        "sold. SWING now reads as holding nothing."
    )
    assert (got.verdict, got.sentence) == ("no_action", said)
    assert store.alerts(1)[0]["sentence"] == said
    assert (1, "exit_in_holdings", said) in desk.told
    assert desk.emitted[-1]["sentence"] == said
    # nothing was sold, and nothing is: one exit order was asked, and it found nothing
    assert [o["action"] for o in desk.placed] == ["BUY", "SELL"] and desk.positions[SHARE] == 0
    assert desk.shares[(True, "NSE", "RELIANCE")] == 10 and desk.holdings_reads == [True]
    assert store.state(1).held_symbol is None


def test_an_exit_for_a_delivered_share_with_holdings_unread_says_so(store, desk):
    token = delivered(store, desk)
    desk.shares = None
    got = fire(store, desk, token, "flat", "NSE:RELIANCE")
    assert got.verdict == "no_action" and got.sentence == (
        "SWING's exit was not sent: there is no open position in RELIANCE today, and your "
        "Holdings in the Sandbox could not be read. If RELIANCE is in Holdings it was not sold: "
        "an alert does not sell a holding. Look at Holdings, and sell it yourself if you want it "
        "sold. SWING now reads as holding nothing."
    )
    assert desk.told[-1][1] == "exit_in_holdings"


@pytest.mark.parametrize("left", [0, 60], ids=["none left", "some left in Holdings"])
def test_defect_an_exit_on_a_day_he_sold_holdings_of_it_says_why(store, desk, left):
    """DEFECT (review of v0.30.2, F3): it bought 10 today and he sold 40 out of his Holdings by hand.
    The exit sells nothing, for the figure is -30, and what was said was "no open position" or "can
    be sold by its alert only on the day it was bought", which it was."""
    _, token = on_chart(
        store, "NSE:RELIANCE", name="SWING", product="CNC", lots=None, quantity=10,
        direction="long",
    )  # fmt: skip
    fire(store, desk, token, "long", "NSE:RELIANCE")
    desk.positions[SHARE] = 10 - 40
    desk.shares = {(True, "NSE", "RELIANCE"): left} if left else {}
    got = fire(store, desk, token, "flat", "NSE:RELIANCE")
    said = (
        "SWING's exit was not sent, and nothing was sold: you sold RELIANCE from your Holdings in the "
        "Sandbox today, and what SWING bought cannot be told apart from that sale. Look at Positions "
        "and Holdings, and sell it yourself if you want it sold. SWING now reads as holding nothing."
    )
    assert (got.verdict, got.sentence) == ("no_action", said)
    assert desk.told[-1] == (1, "exit_in_holdings", said) and desk.positions[SHARE] == -30


def test_an_exit_that_truly_finds_nothing_reads_as_before(store, desk):
    """Sold by hand since, so no holding is left; and a strategy that is not a Delivery one never
    asks for the holdings."""
    token = delivered(store, desk)
    desk.shares = {}
    told = len(desk.told)
    got = fire(store, desk, token, "flat", "NSE:RELIANCE")
    assert got.sentence == "SWING: no open position in RELIANCE. Nothing to send."
    assert len(desk.told) == told and desk.holdings_reads == [True]
    _, intraday = on_chart(store, "NSE:M_M", name="DAY", lots=None, quantity=5)
    fire(store, desk, intraday, "long", "NSE:M_M")
    desk.positions[(True, "NSE", "M&M", "MIS")] = 0
    assert fire(store, desk, intraday, "flat", "NSE:M_M").verdict == "no_action"
    assert desk.holdings_reads == [True]


def test_an_exit_on_the_day_it_was_bought_sells_the_position(store, desk):
    _, token = on_chart(
        store, "NSE:RELIANCE", name="SWING", product="CNC", lots=None, quantity=10,
        direction="long",
    )  # fmt: skip
    fire(store, desk, token, "long", "NSE:RELIANCE")
    assert fire(store, desk, token, "flat", "NSE:RELIANCE").verdict == "sent"
    assert desk.positions[SHARE] == 0 and desk.holdings_reads == []
