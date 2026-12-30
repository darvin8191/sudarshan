"""M7.32 (v0.26.0): the Upstox account in the risk figures, through the sealed API.

Its shares come from the closing records and its money from the kept trade history: the rig writes
both as the closing job and the report reader do. Nothing here leaves the machine. Every expected
figure is worked out by hand in the test, or by the core from points written out by hand.
"""

from __future__ import annotations

import asyncio
from datetime import date

from test_portfolio_import_ops import NOW, OWNER, scenario_of
from test_portfolio_prices import Rig as PriceRig
from test_portfolio_prices import feed as feed  # noqa: F401  (the fake feed)
from test_portfolio_risk_ops import hold, manual, on, price, snapshot_again, swing, weekdays_to
from test_portfolio_upstox_parity import TCS

from sudarshan.portfolio import upstox_risk
from sudarshan.portfolio.core import risk, words
from sudarshan.portfolio.core.performance import Point, periods
from sudarshan.portfolio.upstox_risk import last_keys

RELIANCE, SMALLCO = "INE002A01018", "INE000Z01011"
FRIDAY = date(2026, 10, 23)  # the last day whose trades a read of Monday 26 Oct knows in full
UNIT = 1_000_000
#: No own tab holds a share of the account, and the owner has chosen nothing.
NO_CHOICE = {"shared": [], "same_tabs": [], "other_fund_tabs": [], "settings_version": 0}


# ---- the rig ---------------------------------------------------------------------------------
def records(rig, by_day, *, average=100):
    """Closing records: ``{day: [(ISIN, shares, rupees a share or None), ...]}``."""

    def write(tx):
        for day, lines in by_day.items():
            head = {"read_at": NOW - 5, "holdings_value_paise": 1, "holdings_cost_paise": 1,
                    "positions_pnl_paise": 0, "funds": None}  # fmt: skip
            tx.upstox_eod_put(day, head, [
                {"instrument_key": f"NSE_EQ|{isin}", "asset_id": None, "qty": shares * UNIT,
                 "t1_qty": 0, "avg_price_u": None if average is None else average * 10_000,
                 "price_u": None if rupees is None else rupees * 10_000, "basis": "last"}
                for isin, shares, rupees in lines
            ], NOW)  # fmt: skip

    rig.svc.store.write(OWNER, write)


def trades(rig, *rows, state="ok", fy=2026):
    """The share trades of a year as kept: ``(day, ISIN, side, shares, rupees in all)``."""
    kept = [
        {"trade_id": f"{at}", "trade_date": day, "exchange": "NSE", "segment": "EQ",
         "transaction_type": side, "scrip_name": "X", "symbol": "X", "isin": isin,
         "qty_u": shares * UNIT, "price_u": rupees * 10_000 // shares, "amount_paise": rupees * 100}
        for at, (day, isin, side, shares, rupees) in enumerate(rows)
    ]  # fmt: skip
    rig.svc.store.write(
        OWNER, lambda tx: tx.report_put("trades", fy, "EQ", state, NOW, None, {"rows": kept}, NOW)
    )


def listed(rig, isin, request, symbol, **more):
    return rig.book.asset_create(
        OWNER, request, "listed", now=NOW, exchange="NSE", symbol=symbol, isin=isin,
        name=more.pop("name", symbol), **more,
    )  # fmt: skip


def own(rig, tab, asset, shares, rupees, day, request, account=None):
    """``shares`` of a listed asset bought in an own tab for ``rupees`` in all."""
    version = next(t for t in rig.book.tabs(OWNER) if t["id"] == tab["id"])["version"]
    entry = {"kind": "BUY", "trade_date": day, "account_id": (account or rig.account)["id"],
             "asset_id": asset["id"], "qty_u": shares * UNIT, "amount_paise": rupees * 100}  # fmt: skip
    rig.book.activity_create(OWNER, tab["id"], version, entry, request, now=NOW)


def upstox_tab(rig) -> int:
    return next(t for t in rig.book.tabs(OWNER) if t["kind"] == "upstox")["id"]


async def asked(rig, **args):
    data = (await rig.call("risk", **args))["data"]
    assert snapshot_again(data["live"]) == data["risk"]["concentration"]  # what the phone redraws
    return data


async def same(rig, *tabs):
    """The owner's choice on the Risk page: these tabs list his Upstox shares too."""
    version = (await rig.call("settings_get"))["data"]["version"]
    values = {"upstox_same_tabs": [tab["id"] for tab in tabs]}
    return (await rig.call("settings_set", version=version, values=values))["data"]


def bars(data):
    return [(b["label"], b["weight_pct"]) for b in data["risk"]["concentration"]["holdings"]]


# ---- the figures of the account ----------------------------------------------------------------
@scenario_of
async def test_the_upstox_tab_has_risk_figures_from_its_closing_records(rig):
    """The series of the gold bar in test_portfolio_risk_ops, held at Upstox instead: one share
    worth 1,000 at the first record, then up 2%, down 3%, ... The records say from when."""
    on(rig)
    days, values = weekdays_to(FRIDAY, 61), [1000, *swing(60)]
    records(rig, {day: [(TCS, 1, value)] for day, value in zip(days, values, strict=True)})
    trades(rig)
    data = await asked(rig, tab=upstox_tab(rig))
    points = [Point(days[0], 100_000, in_paise=100_000)] + [
        Point(day, value * 100) for day, value in zip(days[1:], values[1:], strict=True)
    ]
    want = risk.series_figures(periods(points, 0), None, 650)
    assert want["days"] == 60 and want["drawdown"]["pct"] == "2.9412"  # 1,020 to 990
    assert {name: data["risk"][name] for name in want} == want
    assert data["as_of_day"] == 20261023 and data["basis"].endswith("23 Oct 2026.")
    assert data["upstox"] == {
        "from_day": days[0], "as_of_day": 20261023,
        "words": [words.risk_upstox(20261023), words.risk_upstox_from(days[0])], **NO_CHOICE,
    }  # fmt: skip
    assert data["words"] == []  # nothing typed; and no line that the account is left out
    # The share is named and priced: from the master contract, at the record's price.
    (row,) = data["live"]["rows"]
    assert (row["asset"]["name"], row["asset"]["symbol"], row["asset"]["exchange"]) == (
        "Tata Consultancy Services", "TCS", "NSE",
    )  # fmt: skip
    assert row["asset"]["id"] < 0 and row["price"]["price_u"] == values[-1] * 10_000
    assert row["price"]["day"] == 20261023 and row["lines"][0]["qty_u"] == UNIT


@scenario_of
async def test_the_day_the_records_begin_is_never_a_gain(rig):
    """50 of gold in a tab since August; the account, worth 1,000 all along, is known from its
    first record 20 days in. Nothing moved in price, so nothing swings: a series that let the
    account's 1,000 in without its money would show a gain of 2,000% on that day."""
    on(rig)
    days = weekdays_to(FRIDAY, 70)
    gold = manual(rig, "Gold bar", "g-1", asset_class="gold")
    hold(rig, rig.tab, gold, 50, days[0], "b-1")
    price(rig, gold, [(day, 50) for day in days])
    records(rig, {day: [(TCS, 1, 1000)] for day in days[20:]})
    trades(rig)
    data = await asked(rig)
    got = data["risk"]
    assert got["days"] == 69
    assert got["volatility"] == {"value": "0.0000", "note": None}
    assert got["drawdown"]["note"] == words.RISK_NO_FALL
    assert data["upstox"]["from_day"] == days[20]
    assert bars(data) == [("Tata Consultancy Services", "95.2381"), ("Gold bar", "4.7619")]


@scenario_of
async def test_money_put_into_the_account_is_no_gain_and_an_unread_day_waits(rig):
    """1 share at 100 on Monday; 1 more bought for 100 on Tuesday, a day of a delivery trade, so
    its record is not used; 2 at 110 on Wednesday: (220) / (100 + 100) = 10% up, not 120%."""
    on(rig)
    records(rig, {20261019: [(TCS, 1, 100)], 20261020: [(TCS, 1, 100)], 20261021: [(TCS, 2, 110)]})
    trades(rig, (20261020, TCS, "BUY", 1, 100))
    found = rig.svc.store.read(OWNER, lambda tx: _series(tx))
    assert [tuple(p)[:4] for p in map(_row, found.points)] == [
        (20261019, 10_000, 10_000, 0), (20261020, None, 10_000, 0), (20261021, 22_000, 0, 0),
    ]  # fmt: skip
    (_, week) = periods(found.points, 0)
    assert (week.start, week.day, week.grown, week.base) == (20261019, 20261021, 22_000, 20_000)


def _row(point):
    return point.day, point.value_paise, point.in_paise, point.out_paise


def _series(tx, left=frozenset(), today=20261026):
    return upstox_risk.series(tx, upstox_risk.history(tx, today), left)


@scenario_of
async def test_days_past_the_last_read_of_the_trades_are_not_used(rig):
    """The trades were read on Monday 26 Oct, whose own trades may be listed only the next day:
    the records of that day and after say nothing yet."""
    on(rig)
    records(rig, {d: [(TCS, 1, 100)] for d in (20261022, 20261023, 20261026, 20261027)})
    trades(rig)
    found = rig.svc.store.read(OWNER, lambda tx: _series(tx, today=20261027))
    assert [p.day for p in found.points] == [20261022, 20261023]


@scenario_of
async def test_a_year_that_has_closed_is_known_to_its_end_and_the_next_begins(rig):
    def write(tx):
        tx.report_put("trades", 2025, "EQ", "ok", NOW, None, {"rows": []}, NOW)

    records(rig, {20260330: [(TCS, 1, 100)], 20260401: [(TCS, 1, 100)]})
    rig.svc.store.write(OWNER, write)
    # FY 2025-26 is read and settled; FY 2026-27 is not read: known to 31 March and no further.
    found = rig.svc.store.read(OWNER, lambda tx: _series(tx))
    assert [p.day for p in found.points] == [20260330]
    trades(rig)
    found = rig.svc.store.read(OWNER, lambda tx: _series(tx))
    assert [p.day for p in found.points] == [20260330, 20260401]


@scenario_of
async def test_a_bonus_on_its_way_to_the_account_is_no_fall(rig):
    """10 held at 1,000; a 1:1 bonus goes ex on 20 Oct, so the price halves; the 10 new shares
    are in the account on 22 Oct. The records of 20 and 21 Oct would show half the worth."""
    on(rig)
    records(rig, {
        20261019: [(TCS, 10, 1000)], 20261020: [(TCS, 10, 500)], 20261021: [(TCS, 10, 500)],
        20261022: [(TCS, 20, 500)], 20261023: [(TCS, 20, 505)],
    })  # fmt: skip
    trades(rig)
    before = rig.svc.store.read(OWNER, lambda tx: _series(tx))
    assert risk.fall(periods(before.points, 0)).depth * 2 == 1  # a fall of 50% that never was

    def event(tx):
        tx.ca_event_put(
            {"isin": TCS, "kind": "bonus", "ex_day": 20261020, "ratio_num": 1, "ratio_den": 1,
             "raw_hash": "h-1"}, NOW,
        )  # fmt: skip

    rig.svc.store.write(OWNER, event)
    after = rig.svc.store.read(OWNER, lambda tx: _series(tx))
    valued = [p.day for p in after.points if p.value_paise is not None]
    assert valued == [20261019, 20261022, 20261023]
    assert risk.fall(periods(after.points, 0)).depth == 0


# ---- what is said when it cannot be known ----------------------------------------------------------
@scenario_of
async def test_without_a_closing_record_the_account_is_said_to_be_missing(rig):
    on(rig)
    gold = manual(rig, "Gold bar", "g-1", asset_class="gold")
    hold(rig, rig.tab, gold, 1000, 20261020, "b-1")
    price(rig, gold, [(20261020, 1000)])
    data = await asked(rig)
    assert data["upstox"] == {
        "from_day": None, "as_of_day": None, "words": [words.RISK_UPSTOX_NONE], **NO_CHOICE,
    }  # fmt: skip
    assert bars(data) == [("Gold bar", "100.0000")]
    alone = await asked(rig, tab=upstox_tab(rig))
    assert alone["upstox"]["words"] == [words.RISK_UPSTOX_NONE] and alone["live"]["rows"] == []
    assert alone["risk"]["days"] == 0 and alone["risk"]["concentration"]["holdings"] == []
    # An own tab on its own says nothing of Upstox: it is not in that report.
    assert (await asked(rig, tab=rig.tab["id"]))["upstox"] is None


@scenario_of
async def test_trades_not_read_leave_the_account_out_of_the_swings_and_say_how_to_read_them(rig):
    on(rig)
    days = weekdays_to(FRIDAY, 62)
    gold = manual(rig, "Gold bar", "g-1", asset_class="gold")
    hold(rig, rig.tab, gold, 1000, days[0], "b-1")
    price(rig, gold, zip(days, [1000, *swing(61)], strict=True))
    records(rig, {day: [(TCS, 1, 100)] for day in days})
    trades(rig, state="partial")
    together = await asked(rig)
    alone = await asked(rig, tab=rig.tab["id"])
    names = ("days", "drawdown", "volatility")
    assert {n: together["risk"][n] for n in names} == {n: alone["risk"][n] for n in names}
    assert together["upstox"] == {
        "from_day": None, "as_of_day": 20261023,
        "words": [words.risk_upstox(20261023), words.risk_upstox_trades(days[0])], **NO_CHOICE,
    }  # fmt: skip
    # The bars need no trade: the account's share is in them.
    assert [name for name, _ in bars(together)] == ["Gold bar", "Tata Consultancy Services"]


@scenario_of
async def test_a_share_with_no_price_is_unknown_never_nothing(rig):
    on(rig)
    records(rig, {20261023: [(TCS, 1, None), (SMALLCO, 2, 50)]}, average=None)
    trades(rig)
    data = await asked(rig, tab=upstox_tab(rig))
    assert [row["asset"]["isin"] for row in data["live"]["rows"]] == [SMALLCO]
    assert data["live"]["rows"][0]["asset"]["name"] == SMALLCO  # nothing names it: its ISIN does
    assert words.risk_upstox_unpriced(1) in data["upstox"]["words"]
    assert data["upstox"]["from_day"] is None
    assert words.RISK_UPSTOX_NO_VALUE in data["upstox"]["words"]
    # With what it cost known, it counts at its cost, as a holding of a tab without a price does.
    records(rig, {20261023: [(TCS, 1, None), (SMALLCO, 2, 50)]}, average=100)
    data = await asked(rig, tab=upstox_tab(rig))
    assert bars(data) == [("INE000Z01011", "50.0000"), ("Tata Consultancy Services", "50.0000")]


# ---- the same share in an own tab -------------------------------------------------------------------
@scenario_of
async def test_a_share_in_an_own_tab_is_added_to_those_at_upstox_until_the_owner_says_same(rig):
    """Review rv-money 3. 100 TCS at Upstox and 30 in a tab of his own, all at 100: an own tab is
    another account (nobody can enter the Upstox account's units in one), so he holds 130. The
    old rule counted the larger side only: 100."""
    on(rig)
    tcs = listed(rig, TCS, "s-2", "TCS", name="TCS Ltd", sector="IT")
    own(rig, rig.tab, tcs, 30, 3000, 20261001, "e-1")
    records(rig, {20261023: [(TCS, 100, 100), (SMALLCO, 70, 100)]})
    trades(rig)
    data = await asked(rig)
    # 13,000 of TCS and 7,000 of the other. Counted once it would be 10,000 of 17,000: 58.8%.
    assert bars(data) == [("TCS Ltd", "65.0000"), ("INE000Z01011", "35.0000")]
    lines = [ln["qty_u"] for row in data["live"]["rows"] for ln in row["lines"]]
    assert sorted(lines) == [30 * UNIT, 70 * UNIT, 100 * UNIT]
    name = rig.tab["name"]
    said = (
        f"TCS Ltd is in your tab {name} and at Upstox. Both are added: a tab of your own counts "
        f"as another account. If {name} only repeats your Upstox shares, turn on "
        '"This tab lists my Upstox shares too: count them once" for it.'
    )
    assert data["upstox"]["shared"] == [
        {"tab_id": rig.tab["id"], "names": ["TCS Ltd"], "once": False, "words": said}
    ]
    assert data["upstox"]["same_tabs"] == [] and not any(
        "counted once" in line for line in data["upstox"]["words"]
    )
    # The owner says the tab lists his Upstox shares too: the larger side counts, once.
    kept = await same(rig, rig.tab)
    assert kept["upstox_same_tabs"] == [rig.tab["id"]]
    data = await asked(rig)
    assert bars(data) == [("TCS Ltd", "58.8235"), ("INE000Z01011", "41.1765")]
    assert data["upstox"]["shared"] == [{
        "tab_id": rig.tab["id"], "names": ["TCS Ltd"], "once": True,
        "words": f"TCS Ltd is in your tab {name} and at Upstox. You said this tab lists your "
                 "Upstox shares too, so it is counted once, with the larger of the two quantities.",
    }]  # fmt: skip
    assert data["upstox"]["settings_version"] == kept["version"]
    # Turned off again, both are added again.
    await same(rig)
    assert bars(await asked(rig))[0] == ("TCS Ltd", "65.0000")


@scenario_of
async def test_the_choice_of_tabs_is_checked_and_a_tab_that_is_gone_counts_for_nothing(rig):
    on(rig)
    for bad in ([rig.tab["id"]] * 2, [0], ["1"], [True], "all", list(range(1, 52)), None):
        answer = await rig.call("settings_set", version=0, values={"upstox_same_tabs": bad})
        assert answer.get("message") == (
            "That choice could not be kept. Reload the page and choose again."
        ), bad
    tcs = listed(rig, TCS, "s-2", "TCS", name="TCS Ltd")
    own(rig, rig.tab, tcs, 30, 3000, 20261001, "e-1")
    records(rig, {20261023: [(TCS, 100, 100)]})
    trades(rig)
    await rig.call("settings_set", version=0, values={"upstox_same_tabs": [999_999]})
    data = await asked(rig)
    assert [row["lines"][0]["qty_u"] for row in data["live"]["rows"]] == [30 * UNIT, 100 * UNIT]


@scenario_of
async def test_a_share_in_an_own_tab_and_at_upstox_is_counted_once(rig):
    """TCS: 10 in the tab, 10 at Upstox, all at 100. SMALLCO only at Upstox: 5 at 100. The owner
    said the tab lists his Upstox shares too."""
    on(rig)
    tcs = listed(rig, TCS, "s-2", "TCS", name="TCS Ltd", sector="IT")
    own(rig, rig.tab, tcs, 10, 1000, 20261001, "e-1")
    records(rig, {20261023: [(TCS, 10, 100), (SMALLCO, 5, 100)]})
    trades(rig)
    await same(rig, rig.tab)
    data = await asked(rig)
    # 1,000 of TCS (at its cost: the tab has no price of it here) and 500 of the other: 2 to 1.
    # Added twice, TCS would be 2,000 of 2,500: 80%.
    assert bars(data) == [("TCS Ltd", "66.6667"), ("INE000Z01011", "33.3333")]
    assert [row["asset"]["isin"] for row in data["live"]["rows"]] == [TCS, SMALLCO]
    assert "it is counted once" in data["upstox"]["shared"][0]["words"]
    # Each on its own is whole, and the overlap is told where two tabs are compared.
    tab = await asked(rig, tab=rig.tab["id"])
    assert bars(tab) == [("TCS Ltd", "100.0000")] and tab["upstox"] is None
    assert tab["risk"]["overlap"] == [
        {"tab_id": upstox_tab(rig), "weight_pct": "66.6667", "names": ["TCS Ltd"]}
    ]
    account = await asked(rig, tab=upstox_tab(rig))
    assert bars(account) == [("TCS Ltd", "66.6667"), ("INE000Z01011", "33.3333")]
    assert account["risk"]["overlap"] == [
        {"tab_id": rig.tab["id"], "weight_pct": "66.6667", "names": ["TCS Ltd"]}
    ]
    assert account["risk"]["concentration"]["sectors"] == [
        {"label": "IT", "weight_pct": "66.6667", "over_limit": True}
    ]


@scenario_of
async def test_the_side_that_holds_more_counts_in_the_bars_and_in_the_history(rig):
    """4 in the tab and 10 at Upstox: the account's 10 count and the tab's 4 are left out, in the
    rows, in the daily values and in the cash the emergency fund counts."""
    on(rig)
    liquid = listed(rig, TCS, "s-2", "TCS", name="Liquid units", asset_class="cash")
    own(rig, rig.tab, liquid, 4, 400, 20261021, "e-1")
    gold = manual(rig, "Gold bar", "g-1", asset_class="gold")
    hold(rig, rig.tab, gold, 1000, 20261021, "b-1")
    price(rig, gold, [(20261021, 1000), (20261022, 1000), (20261023, 1000)])

    def closes(tx):
        for day in (20261021, 20261022, 20261023):
            tx.price_eod_put(
                liquid["id"], day,
                {"price_u": 1_000_000, "prev_close_u": None, "basis": "close",
                 "source": "feed", "late": 0, "at": NOW - 9}, NOW,
            )  # fmt: skip

    rig.svc.store.write(OWNER, closes)
    records(rig, {d: [(TCS, 10, 100)] for d in (20261022, 20261023)})
    trades(rig)
    await same(rig, rig.tab)
    await rig.call("settings_set", version=1, values={"monthly_expenses_paise": 50_000})
    data = await asked(rig)
    assert bars(data) == [("Gold bar", "50.0000"), ("Liquid units", "50.0000")]
    lines = [ln for row in data["live"]["rows"] for ln in row["lines"]]
    assert sorted(line["qty_u"] for line in lines) == [UNIT, 10 * UNIT]
    # 10 at 100 is 1,000 of cash against 500 a month: 2 months; with the tab's 4 it would be 2.8.
    assert data["risk"]["emergency"]["months"] == "2.0000"
    from sudarshan.portfolio.ops import risk_ops

    def points(tx):
        views = rig.svc.part("views", None)
        kept = risk_ops.report(views, tx, None, NOW)
        return kept["as_of_day"], [d for k, d in views.cache._kept.items() if len(k) == 5]

    # The tab's own series without its 4 units: the gold's 1,000 a day and nothing else.
    as_of, (left_out,) = rig.svc.store.read(OWNER, points)
    assert as_of == 20261023
    assert [(p.day, p.value_paise, p.in_paise) for p in left_out.points][:3] == [
        (20261021, 100_000, 100_000), (20261022, 100_000, 0), (20261023, 100_000, 0),
    ]  # fmt: skip
    # The emergency fund is the same whichever tab is asked: it counts every one, each share once.
    assert (await asked(rig, tab=rig.tab["id"]))["risk"]["emergency"]["months"] == "2.0000"


@scenario_of
async def test_another_member_s_demat_is_another_holding(rig):
    """Member A's 10 are not in the owner's Upstox account: both are counted, as one share."""
    on(rig)
    member = rig.book.member_create(OWNER, "m-9", "Member A", now=NOW)
    theirs = rig.book.account_create(OWNER, "a-9", member["id"], "Demat", "demat", now=NOW)
    tcs = listed(rig, TCS, "s-2", "TCS")
    own(rig, rig.tab, tcs, 10, 1000, 20261001, "e-1", account=theirs)
    records(rig, {20261023: [(TCS, 10, 100), (SMALLCO, 5, 100)]})
    trades(rig)
    data = await asked(rig)
    assert bars(data) == [("TCS", "80.0000"), ("INE000Z01011", "20.0000")]  # 2,000 of 2,500
    assert data["upstox"]["shared"] == []  # nothing to choose: they cannot be the same units
    await same(rig, rig.tab)  # and the choice, made anyway, leaves nothing out
    data = await asked(rig)
    assert bars(data) == [("TCS", "80.0000"), ("INE000Z01011", "20.0000")]
    assert data["upstox"]["shared"] == []


@scenario_of
async def test_a_share_under_its_old_isin_is_the_same_share(rig):
    """The tab knows the share by the ISIN from before a split and has the new one beside it."""
    on(rig)
    old = listed(rig, SMALLCO, "s-2", "SMALL", name="Small Co", aliases=[("isin", TCS)])
    own(rig, rig.tab, old, 10, 1000, 20261001, "e-1")
    records(rig, {20261023: [(TCS, 10, 100)]})
    trades(rig)
    data = await asked(rig)
    assert data["upstox"]["shared"][0]["names"] == ["Small Co"]  # known as the same share
    assert bars(data) == [("Small Co", "100.0000")] and len(data["live"]["rows"]) == 2
    await same(rig, rig.tab)
    data = await asked(rig)
    assert bars(data) == [("Small Co", "100.0000")] and len(data["live"]["rows"]) == 1


@scenario_of
async def test_a_family_member_is_not_given_the_report(rig):
    from sudarshan.portfolio.core import kinds

    assert "risk" not in kinds.FAMILY_OPS


# ---- the prices ------------------------------------------------------------------------------
def test_the_feed_s_tick_prices_an_upstox_share_no_tab_lists(tmp_path, feed):
    """The account's shares are asked of the feed with the owner's assets, and a tick from the
    record's day on is what the share is worth; an older one leaves the record's price."""
    rig, key = PriceRig(tmp_path, feed), f"NSE_EQ|{SMALLCO}"

    def write(tx):
        head = {"read_at": NOW - 5, "holdings_value_paise": 1, "holdings_cost_paise": 1,
                "positions_pnl_paise": 0, "funds": None}  # fmt: skip
        tx.upstox_eod_put(20261023, head, [
            {"instrument_key": key, "asset_id": None, "qty": UNIT, "t1_qty": 0,
             "avg_price_u": None, "price_u": 500_000, "basis": "last"}], NOW)  # fmt: skip

    rig.store.write(OWNER, write)

    async def priced(at):
        feed.ticks[key] = {"ltp": 55.5, "ltt": at, "cp": 50.0}
        await rig.pb.warm_for_read(rig.store, NOW, more=rig.store.read(OWNER, last_keys))
        book = rig.store.read(OWNER, lambda tx: upstox_risk.read(tx, rig.pb, {}, 20261026, NOW))
        return book.rows[0]["price"]["price_u"], book.rows[0]["price"]["day"]

    async def both():
        try:
            return [await priced(at) for at in (NOW - 1000, NOW - 20 * 86_400_000)]
        finally:
            await rig.pb.aclose()

    assert asyncio.run(both()) == [(555_000, 20261026), (500_000, 20261023)]
    rig.store.close()
