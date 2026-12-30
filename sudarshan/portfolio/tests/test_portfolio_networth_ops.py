"""Net worth through the sealed API (M7.41): every part against the tab it is made of, each share
and each loan once, a part that cannot be read, the members, and the line over time.

The figures are worked out by hand beside each assertion. Nothing leaves the machine: the Upstox
reader is a stand-in that holds the parts a test gives it."""

from __future__ import annotations

import json
from pathlib import Path

from test_portfolio_import_ops import NOW, OWNER, scenario_of
from test_portfolio_risk_upstox import listed, on, own, records, same

from sudarshan.portfolio.core import kinds
from sudarshan.portfolio.networth import WORDS
from sudarshan.portfolio.ops import REGISTRY
from sudarshan.portfolio.upstox import parse_funds

U, RS = 1_000_000, 10_000
TCS, RELIANCE = "INE467B01029", "INE002A01018"
TODAY = 20261026  # a Monday
FUNDS = parse_funds({
    "available_to_trade": {
        "total": 85_000,
        "cash_available_to_trade": {"total": 60_000, "margin_used": {
            "total": 45_000, "loss": {"total": 5_000}}},
        "pledge_available_to_trade": {"margin_from_pledge": {"total": 25_000}},
    },
    "unavailable_to_trade": {"cash_unavailable_to_trade": {
        "unsettled_profit": {"todays_profit": 2_000, "previous_days": 500}}},
})  # fmt: skip
CASH = 102_500  # 60,000 free, 40,000 held as margin, 2,500 not settled; never the pledge


def holding(isin, shares, price, close, average=100, name=None):
    return {"instrument_key": f"NSE_EQ|{isin}", "exchange": "NSE", "symbol": name or isin[:6],
            "name": name or isin, "isin": isin, "qty_u": shares * U, "t1_qty_u": 0,
            "avg_price_u": average * RS, "last_price_u": price * RS, "close_price_u": close * RS,
            "cas": False, "auction_from": None, "auction_until": None, "auction_close": None}  # fmt: skip


class Reader:
    """The Upstox reader's place: the parts as a test sets them, and which were asked for."""

    def __init__(self, holdings=(), funds=FUNDS):
        self.asked = []
        self.parts = {"holdings": self.ok(list(holdings)), "funds": self.ok(funds),
                      "mutual_funds": self.ok([])}  # fmt: skip

    @staticmethod
    def ok(data):
        return {"state": "ok", "read_at": NOW - 1_000, "note": None, "data": data}

    def lose(self, name, note="Upstox did not answer."):
        self.parts[name] = {"state": "unavailable", "read_at": None, "note": note, "data": None}

    async def book(self, parts, age, **more):
        self.asked.append((tuple(parts), age))
        return {name: self.parts[name] for name in parts}


def seat(rig, *holdings, funds=FUNDS):
    rig.svc.upstox = Reader(holdings, funds)
    return rig.svc.upstox


def typed(rig, name, rupees, day, request, asset_class="real_estate"):
    asset = rig.book.asset_create(OWNER, request, "manual", now=NOW, name=name,
                                  asset_class=asset_class, tab_id=None)  # fmt: skip
    value(rig, asset, rupees, day)
    return asset


def value(rig, asset, rupees, day):
    rig.svc.store.write(OWNER, lambda tx: tx.set_price_point(asset["id"], day, rupees * RS, NOW))


def loan(rig, tab, name, rupees, day, request):
    version = next(t for t in rig.book.tabs(OWNER) if t["id"] == tab["id"])["version"]
    made = rig.book.asset_create(OWNER, request, "liability", now=NOW, name=name,
                                 asset_class="other", tab_id=tab["id"], version=version,
                                 first_value={"day": day, "price_u": rupees * RS})  # fmt: skip
    return made


def member(rig, name="Member B"):
    who = rig.book.member_create(OWNER, f"m-{name}", name, now=NOW)
    return who, rig.book.account_create(
        OWNER, f"a-{name}", who["id"], f"{name}'s demat", "demat", now=NOW
    )


async def read(rig, op="networth"):
    answer = await rig.call(op)
    assert answer["status"] == "success", answer
    return answer["data"]


def part(data, key="tab", who=None):
    return [p for p in data["parts"] if p["key"] == key and who in (None, p["member_id"])]


# ---- against the tabs, to the rupee ------------------------------------------------------------
@scenario_of
async def test_the_family_is_the_upstox_account_and_every_tab_less_the_loans(rig):
    reader = seat(rig, holding(TCS, 10, 3_500, 3_450), holding("INE000Z01011", 5, 60, 61))
    listed(rig, TCS, "tcs", "TCS", asset_class="equity")
    flat = typed(rig, "Flat", 5_000_000, 20261001, "flat")
    own(rig, rig.tab, flat, 1, 4_000_000, 20200101, "f-1")
    loan(rig, rig.tab, "Home loan", 3_000_000, 20261015, "l-1")
    data = await read(rig)
    # 10 x 3,500 + 5 x 60 = 35,300; the cash 1,02,500; the flat 50,00,000; less 30,00,000
    assert data["figures"]["assets_paise"] == (35_300 + CASH + 5_000_000) * 100
    assert data["figures"]["loans_paise"] == 3_000_000 * 100
    assert data["figures"]["net_paise"] == (35_300 + CASH + 2_000_000) * 100
    # Today is the Holdings view's: 10 x 50 less 5 x 1; the flat and the cash have none
    assert data["figures"]["today"]["paise"] == (500 - 5) * 100
    kinds_ = {k["key"]: k["paise"] // 100 for k in data["figures"]["kinds"]}
    assert kinds_ == {"real_estate": 5_000_000, "cash": CASH, "equity": 35_000, "": 300}
    assert data["figures"]["missing"] == []
    assert reader.asked == [(("holdings", "mutual_funds", "funds"), 5)]
    # the same figures as the tab's own page
    tab = (await rig.call("tab_get", id=rig.tab["id"]))["data"]
    (mine,) = part(data)
    assert sum(ln["outstanding_paise"] for ln in mine["loans"]) == tab["fixed"]["liabilities_paise"]
    assert [r["lines"] for r in mine["rows"]] == [r["lines"] for r in tab["rows"]]
    (cash,) = part(data, "cash")
    assert cash["cash"] == {"free_paise": 6_000_000, "held_paise": 4_000_000,
                            "unsettled_paise": 250_000}  # fmt: skip


@scenario_of
async def test_it_is_the_owners_alone_and_waits_for_no_switch(rig):
    for name in ("networth", "networth_close"):
        assert name in REGISTRY and name not in kinds.SWITCH_OF
        for others in (kinds.FAMILY_OPS, kinds.JOURNAL_OPS, kinds.SCREENER_OPS, kinds.ALERTS_OPS):
            assert name not in others
    seat(rig)
    assert (await read(rig))["figures"]["net_paise"] == CASH * 100


# ---- nothing twice ------------------------------------------------------------------------------
@scenario_of
async def test_a_share_at_upstox_and_in_a_tab_is_added_until_the_owner_says_it_is_the_same(rig):
    on(rig)
    seat(rig, holding(RELIANCE, 100, 1_500, 1_480))
    own(rig, rig.tab, rig.share, 30, 30_000, 20261001, "r-1")
    data = await read(rig)
    # the tab is another demat: 100 x 1,500 at Upstox and 30 with no price there, at cost
    assert data["figures"]["net_paise"] == (150_000 + 30_000 + CASH) * 100
    (said,) = data["shared"]
    assert said["names"] == ["Reliance Industries"] and said["once"] is False
    await same(rig, rig.tab)
    data = await read(rig)
    assert data["figures"]["net_paise"] == (150_000 + CASH) * 100  # the side that holds more
    assert part(data)[0]["rows"] == [] and data["shared"][0]["once"] is True
    assert data["same_tabs"] == [rig.tab["id"]] and data["settings_version"] == 1
    rig.svc.upstox.parts["holdings"]["data"][0]["qty_u"] = 20 * U
    data = await read(rig)  # now the tab holds more: its 30 count, and the 20 at Upstox do not
    assert data["figures"]["net_paise"] == (30_000 + CASH) * 100
    assert part(data, "shares")[0]["rows"] == []


@scenario_of
async def test_another_members_demat_is_never_the_same_units(rig):
    on(rig)
    _, theirs = member(rig)
    seat(rig, holding(RELIANCE, 100, 1_500, 1_480))
    own(rig, rig.tab, rig.share, 30, 30_000, 20261001, "r-1", theirs)
    await same(rig, rig.tab)
    data = await read(rig)
    assert data["figures"]["net_paise"] == (150_000 + 30_000 + CASH) * 100 and data["shared"] == []


# ---- a part that is missing ----------------------------------------------------------------------
@scenario_of
async def test_a_part_that_could_not_be_read_is_named_and_left_out_never_0(rig):
    reader = seat(rig, holding(TCS, 10, 3_500, 3_450))
    reader.lose("holdings")
    data = await read(rig)
    assert data["figures"]["missing"] == ["Upstox shares"]
    assert data["figures"]["net_paise"] == CASH * 100
    (shares,) = part(data, "shares")
    assert shares["state"] == "unavailable" and shares["note"] == "Upstox did not answer."
    reader.lose("funds", None)
    data = await read(rig)
    assert data["figures"]["missing"] == ["Upstox shares", "Cash at Upstox"]
    assert part(data, "cash")[0]["cash_paise"] is None
    assert part(data, "cash")[0]["note"] == WORDS["no_cash"]


@scenario_of
async def test_figures_kept_from_earlier_count_with_their_time_and_their_sentence(rig):
    reader = seat(rig, holding(TCS, 10, 3_500, 3_450))
    reader.parts["holdings"] |= {
        "state": "stale",
        "note": "Upstox did not answer. Figures from 10:41:05.",
    }
    data = await read(rig)
    (shares,) = part(data, "shares")
    assert shares["state"] == "stale" and shares["read_at"] == NOW - 1_000
    assert "10:41:05" in shares["note"] and data["figures"]["missing"] == []
    assert data["figures"]["net_paise"] == (35_000 + CASH) * 100


@scenario_of
async def test_a_tab_that_does_not_replay_is_named_and_the_others_still_count(
    rig, monkeypatch=None
):
    from sudarshan.portfolio.store import StoreError
    from sudarshan.portfolio.views import Views

    seat(rig)
    other = rig.book.tab_create(OWNER, "t-2", "Broken", "mixed", now=NOW)
    gold = typed(rig, "Gold", 6_000, 20261001, "gold", "gold")
    own(rig, rig.tab, gold, 10, 50_000, 20261001, "g-1")
    own(rig, other, gold, 5, 25_000, 20261001, "g-2")
    kept = Views._live

    def live(self, tx, tab, *args):
        if tab["id"] == other["id"]:
            raise StoreError("no")
        return kept(self, tx, tab, *args)

    Views._live = live
    try:
        data = await read(rig)
        close = await read(rig, "networth_close")
    finally:
        Views._live = kept
    assert data["figures"]["missing"] == ["Broken"]
    assert data["figures"]["net_paise"] == (60_000 + CASH) * 100
    assert data["lines"][0]["points"] == [] and close["day"] is None


def closes_of(rig, days, funds=FUNDS):
    """A closing record of 10 TCS and the funds for each day: ``{day: price in rupees}``."""

    def heads(tx):
        for day, price in days.items():
            lines = [{"instrument_key": f"NSE_EQ|{TCS}", "asset_id": None, "qty": 10 * U, "t1_qty": 0,
                      "avg_price_u": RS, "price_u": price * RS, "basis": "last"}]  # fmt: skip
            tx.upstox_eod_put(day, {"read_at": NOW, "holdings_value_paise": price * 10 * 100,
                                    "holdings_cost_paise": 1, "positions_pnl_paise": 0,
                                    "funds": json.dumps(funds)}, lines, NOW)  # fmt: skip

    rig.svc.store.write(OWNER, heads)


def family_line(data):
    return next(ln for ln in data["lines"] if ln["member_id"] is None)["points"]


@scenario_of
async def test_a_tab_that_cannot_be_worked_out_takes_its_loan_with_it(rig):
    """Review of v0.28.0, 1: a flat of 80 lakh with 50 lakh owed on it could not be worked out, and
    the loan was still subtracted: 48,97,500 below nothing instead of "without House"."""
    from sudarshan.portfolio.store import StoreError
    from sudarshan.portfolio.views import Views

    seat(rig, holding(TCS, 10, 3_300, 3_300))
    closes_of(rig, {20261022: 3_200, 20261023: 3_300})
    house = rig.book.tab_create(OWNER, "t-2", "House", "mixed", now=NOW)
    flat = typed(rig, "Flat", 8_000_000, 20261001, "flat")
    own(rig, house, flat, 1, 4_000_000, 20200101, "f-1")
    loan(rig, house, "Home loan", 5_000_000, 20261015, "l-1")
    kept, broken = Views._live, {house["id"]}

    def live(self, tx, tab, *args):
        if tab["id"] in broken:
            raise StoreError("a figure too large")
        return kept(self, tx, tab, *args)

    Views._live = live
    try:
        data, close = await read(rig), await read(rig, "networth_close")
        found = data["figures"]
        assert (found["net_paise"], found["loans_paise"]) == ((33_000 + CASH) * 100, 0)
        assert found["missing"] == ["House"] and part(data)[0]["loans"] == []
        assert [m["net_paise"] for m in found["members"]] == [found["net_paise"]]
        assert family_line(data) == [] and close["day"] is None  # nor a loan alone on the line
        broken.clear()  # and it is worked out again with nothing else changed
        data, close = await read(rig), await read(rig, "networth_close")
    finally:
        Views._live = kept
    assert data["figures"]["net_paise"] == (33_000 + CASH + 3_000_000) * 100
    assert (close["day"], close["net_paise"]) == (20261023, (33_000 + CASH + 3_000_000) * 100)
    assert [day for day, paise in family_line(data) if paise] == [20261022, 20261023]


@scenario_of
async def test_a_tab_with_nothing_but_a_loan_is_named_too_when_it_cannot_be_worked_out(rig):
    from sudarshan.portfolio.store import StoreError
    from sudarshan.portfolio.views import Views

    seat(rig)
    loan(rig, rig.tab, "Car loan", 400_000, 20261015, "l-1")
    kept = Views._live

    def live(self, tx, tab, *args):
        raise StoreError("a figure too large")

    Views._live = live
    try:
        data = await read(rig)
    finally:
        Views._live = kept
    assert data["figures"]["net_paise"] == CASH * 100
    assert data["figures"]["missing"] == [rig.tab["name"]]


@scenario_of
async def test_something_typed_today_and_bought_years_ago_does_not_take_the_line_with_it(rig):
    """Review of v0.28.0, 2: gold bought in 2020 whose first value is typed today left every
    earlier day without a figure: the line and the member's total were gone."""
    seat(rig, holding(TCS, 10, 3_500, 3_450))
    days = {20261020: 3_000, 20261021: 3_100, 20261022: 3_200, 20261023: 3_300}
    closes_of(rig, days)
    before = family_line(await read(rig))
    assert before == [[day, (price * 10 + CASH) * 100] for day, price in days.items()]
    gold = typed(rig, "Gold", 6_000, TODAY, "gold", "gold")
    own(rig, rig.tab, gold, 1, 5_000, 20200101, "g-1")
    data, close = await read(rig), await read(rig, "networth_close")
    # until the day of its first value it is at what it cost, 5,000; now it is at 6,000
    assert family_line(data) == [[day, paise + 5_000 * 100] for day, paise in before]
    assert (close["day"], close["net_paise"]) == (20261023, (33_000 + CASH + 5_000) * 100)
    assert data["figures"]["net_paise"] == (35_000 + CASH + 6_000) * 100


# ---- the Upstox tab's own rule ------------------------------------------------------------------------
@scenario_of
async def test_net_worth_and_the_upstox_tab_count_the_same_shares_to_the_rupee(rig):
    """With shares still arriving (T1) in the account: the Allocation of the Upstox tab, the closing
    record its History shows and net worth are one figure, the vector's; the phone runs the same
    holdings through its Holdings view (networth.test.ts)."""
    from sudarshan.portfolio.eod import record_upstox

    vectors = Path(__file__).parent / "vectors" / "networth.json"
    case = json.loads(vectors.read_text("utf-8"))["held"]
    assert any(row["t1_qty_u"] for row in case["holdings"])
    reader = seat(rig, *case["holdings"])
    reader.parts["positions"] = reader.ok([])
    data = await read(rig)
    (shares,) = part(data, "shares")
    numbers = lambda rows: [  # noqa: E731
        (row["price"]["price_u"], row["price"]["prev_close_u"],
         [(ln["qty_u"], ln["open_qty_u"], ln["cost_paise"]) for ln in row["lines"]]) for row in rows
    ]  # fmt: skip
    assert numbers(shares["rows"]) == numbers(case["part"]["rows"])
    assert data["figures"]["assets_paise"] == case["value_paise"] + CASH * 100
    assert data["figures"]["today"]["paise"] == case["today_paise"]
    bars = (await read(rig, "upstox_allocation"))["allocation"]["class"]
    assert sum(bar["value_paise"] for bar in bars) == case["value_paise"]
    assert await record_upstox(rig.svc, 20261023, NOW) == "ok"
    (head,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("upstox_eod", "day"))
    assert head["holdings_value_paise"] == case["value_paise"]
    close = await read(rig, "networth_close")
    assert {p["key"]: p["net_paise"] for p in close["parts"]}["shares"] == case["value_paise"]


# ---- the members ----------------------------------------------------------------------------------
@scenario_of
async def test_each_line_is_one_members_and_a_loan_follows_the_accounts_of_its_tab(rig):
    who, theirs = member(rig)
    seat(rig, holding(TCS, 10, 3_500, 3_450))
    gold = typed(rig, "Gold", 6_000, 20261001, "gold", "gold")
    own(rig, rig.tab, gold, 10, 50_000, 20261001, "g-1")
    own(rig, rig.tab, gold, 4, 20_000, 20261001, "g-2", theirs)
    loan(rig, rig.tab, "Gold loan", 7_000, 20261001, "l-1")  # two members' tab: no one member's
    alone = rig.book.tab_create(OWNER, "t-2", "B's gold", "gold", now=NOW)
    own(rig, alone, gold, 1, 5_000, 20261001, "g-3", theirs)
    loan(rig, alone, "B's loan", 1_000, 20261001, "l-2")
    empty = rig.book.tab_create(OWNER, "t-3", "Loans", "other", now=NOW)
    loan(rig, empty, "Card", 500, 20261001, "l-3")  # no account in the tab: the owner's
    data = await read(rig)
    me = data["owner_id"]
    got = {m["member_id"]: (m["assets_paise"] // 100, m["loans_paise"] // 100)
           for m in data["figures"]["members"]}  # fmt: skip
    assert got == {me: (35_000 + CASH + 60_000, 500), who["id"]: (30_000, 1_000), None: (0, 7_000)}
    assert sum(a - b for a, b in got.values()) * 100 == data["figures"]["net_paise"]
    assert {m["id"] for m in data["members"]} == {me, who["id"]}


@scenario_of
async def test_what_is_left_out_is_said(rig):
    seat(rig)
    old = rig.book.tab_create(OWNER, "t-2", "Old demat", "mixed", now=NOW)
    gold = typed(rig, "Gold", 6_000, 20261001, "gold", "gold")
    own(rig, old, gold, 2, 10_000, 20261001, "g-1")
    version = next(t for t in rig.book.tabs(OWNER) if t["id"] == old["id"])["version"]
    rig.book.tab_update(OWNER, old["id"], version, {"archived": True}, now=NOW)
    # one whose loan is as large as what it holds is worth nothing, and is named all the same
    even = rig.book.tab_create(OWNER, "t-3", "Old flat", "mixed", now=NOW)
    own(rig, even, typed(rig, "Flat", 900_000, 20261001, "flat"), 1, 500_000, 20200101, "f-1")
    loan(rig, even, "Flat loan", 900_000, 20261015, "l-1")
    version = next(t for t in rig.book.tabs(OWNER) if t["id"] == even["id"])["version"]
    rig.book.tab_update(OWNER, even["id"], version, {"archived": True}, now=NOW)
    data = await read(rig)
    assert data["figures"]["net_paise"] == CASH * 100
    assert data["not_counted"] == [
        "Old demat is archived, so ₹12,000.00 in it is not counted.",
        "Old flat is archived, so neither ₹9,00,000.00 in it nor ₹9,00,000.00 owed on it is counted.",
        WORDS["positions"]]  # fmt: skip


# ---- the line ---------------------------------------------------------------------------------------
@scenario_of
async def test_the_line_has_a_gap_where_a_record_is_not_whole_and_the_close_is_the_last_whole_one(
    rig,
):
    seat(rig, holding(TCS, 10, 3_500, 3_450))
    gold = typed(rig, "Gold", 6_000, 20261020, "gold", "gold")
    own(rig, rig.tab, gold, 1, 5_000, 20261021, "g-1")
    loan(rig, rig.tab, "Loan", 1_000, 20261022, "l-1")
    days = {20261020: 3_000, 20261021: 3_100, 20261022: 3_200, 20261023: 3_300}
    records(rig, {day: [(TCS, 10, price)] for day, price in days.items()})

    def heads(tx):
        for day, price in days.items():
            funds = None if day == 20261022 else FUNDS
            whole = None if day == 20261023 else price * 10 * 100
            lines = [{"instrument_key": f"NSE_EQ|{TCS}", "asset_id": None, "qty": 10 * U, "t1_qty": 0,
                      "avg_price_u": RS, "price_u": price * RS, "basis": "last"}]  # fmt: skip
            import json

            tx.upstox_eod_put(day, {"read_at": NOW, "holdings_value_paise": whole,
                                    "holdings_cost_paise": 1, "positions_pnl_paise": 0,
                                    "funds": json.dumps(funds) if funds else None}, lines, NOW)  # fmt: skip

    rig.svc.store.write(OWNER, heads)
    data = await read(rig)
    family = next(ln for ln in data["lines"] if ln["member_id"] is None)["points"]
    # the 22nd has no funds and the 23rd no holdings: gaps; today's close is not kept yet
    assert family == [[20261020, (30_000 + CASH) * 100], [20261021, (31_000 + CASH + 6_000) * 100],
                      [20261022, None], [20261023, None]]  # fmt: skip
    close = await read(rig, "networth_close")
    assert close["day"] == 20261021 and close["net_paise"] == (31_000 + CASH + 6_000) * 100
    assert {(p["key"], p["net_paise"] // 100, p["loans_paise"]) for p in close["parts"]} == {
        ("shares", 31_000, 0), ("cash", CASH, 0), ("tab", 6_000, 0)}  # fmt: skip


@scenario_of
async def test_the_close_says_what_one_member_sees_already_by_the_rule_of_their_own_requests(rig):
    from sudarshan.portfolio.eod import record_upstox

    reader = seat(rig, holding(TCS, 10, 3_500, 3_450))
    reader.parts["positions"] = reader.ok([])
    gold = typed(rig, "Gold", 6_000, 20261001, "gold", "gold")
    own(rig, rig.tab, gold, 1, 5_000, 20261001, "g-1")
    assert await record_upstox(rig.svc, 20261023, NOW) == "ok"
    upstox = next(t["id"] for t in rig.book.tabs(OWNER) if t["system"])
    everything = dict.fromkeys(("pnl", "qty", "funds", "orders"), True)
    versions: dict = {}

    async def owner(op, key, **args):
        done = await rig.call(op, version=versions.get(key), **args)
        assert done["status"] == "success", done
        versions[key] = done["data"]["version"]

    async def shown(**over):
        await owner("member_privacy_set", "7", member="7", role="viewer",
                    shown={**everything, **over})  # fmt: skip

    async def seen():
        answer = await rig.call("networth_close", member="7")
        assert answer["data"]["net_paise"] == (35_000 + CASH + 6_000) * 100
        return {p["key"] for p in answer["data"]["parts"] if p["seen"]}

    assert await seen() == set()  # nothing kept for them: nothing is shown to them
    await shown()
    assert await seen() == set()  # and nothing is shared with them
    await owner("share_set", "tab", tab_id=rig.tab["id"], viewer="7", level="view")
    assert await seen() == {"tab"}
    await owner("share_set", "tab", tab_id=rig.tab["id"], viewer="7", level="restricted")
    assert await seen() == set()  # its names alone
    await owner("share_set", "role", tab_id=rig.tab["id"], viewer="role:viewer", level="view")
    assert await seen() == set()  # their own row beats their role's
    await owner("share_set", "upstox", tab_id=upstox, viewer="role:viewer", level="view")
    assert await seen() == {"shares", "cash"}
    await shown(funds=False)
    assert await seen() == {"shares"}
    await shown(pnl=False)
    assert await seen() == set()  # no figure at all is shown to them
    for wrong in ("role:viewer", "", ["7"]):  # one member, never a role
        assert (await rig.call("networth_close", member=wrong))["status"] == "error", wrong
    assert all("seen" not in part for part in (await read(rig, "networth_close"))["parts"])


@scenario_of
async def test_the_close_asks_upstox_nothing(rig):
    reader = seat(rig)
    assert await read(rig, "networth_close") == {"day": None, "net_paise": None, "parts": []}
    assert reader.asked == []


@scenario_of
async def test_the_record_the_closing_job_writes_is_read_back_shares_and_cash(rig):
    """The job hands the store the funds as JSON text; the line must read what it wrote."""
    from sudarshan.portfolio.eod import record_upstox

    reader = seat(rig, holding(TCS, 10, 3_500, 3_450))
    reader.parts["positions"] = reader.ok([])
    assert await record_upstox(rig.svc, 20261023, NOW) == "ok"
    close = await read(rig, "networth_close")
    assert (close["day"], close["net_paise"]) == (20261023, (35_000 + CASH) * 100)
    gold = typed(rig, "Gold", 6_000, 20261001, "gold", "gold")
    own(rig, rig.tab, gold, 1, 5_000, 20261001, "g-1")
    loan(rig, rig.tab, "Loan", 1_000, 20261022, "l-1")
    close = await read(rig, "networth_close")
    # what a member shown this tab could work out from a total: its loan
    tab = next(p for p in close["parts"] if p["key"] == "tab")
    assert (tab["net_paise"], tab["loans_paise"]) == (5_000 * 100, 1_000 * 100)
