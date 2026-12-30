"""The mutual funds held at Upstox (D27): read, shown, and counted once.

Upstox is a fake on loopback or a stand-in that holds the parts a test gives it; the funds, folios
and figures are made up, and every expected figure is worked out by hand beside its assertion.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from portfolio_fakes import MUTUAL_FUNDS, NAVALL
from test_portfolio_import_ops import NOW, OWNER, scenario_of
from test_portfolio_networth_ops import CASH, FUNDS, Reader, holding, member, part, read
from test_portfolio_purposes import fake as fake  # noqa: F401  (the fake Upstox fixture)
from test_portfolio_purposes import scenario
from test_portfolio_risk_ops import on
from test_portfolio_risk_upstox import bars, records
from test_portfolio_upstox import ist, make, once, run
from test_portfolio_upstox import token_file as token_file  # noqa: F401  (the token file)

from sudarshan.portfolio import eod, mutual_funds, upstox
from sudarshan.portfolio.amfi import parse_navall
from sudarshan.portfolio.core import words
from sudarshan.portfolio.networth import WORDS

U, RS = 1_000_000, 10_000
ALPHA, BETA = "INF000A01011", "INF000B01010"
NAMED = {ALPHA: "Alpha Bluechip Fund - Direct Plan - Growth", BETA: "Beta Liquid Fund"}
TCS = "INE467B01029"
FRIDAY = 20261023


def units(isin, qty, nav, average=100, day=FRIDAY, name=None, folio="F-1"):
    return {"isin": isin, "name": name or NAMED.get(isin, isin), "folio": folio, "qty_u": qty * U,
            "avg_price_u": None if average is None else average * RS,
            "last_price_u": None if nav is None else nav * RS, "nav_day": None if nav is None else day,
            "pnl_paise": None, "pledged_qty_u": None}  # fmt: skip


def seat(rig, *funds, shares=()):
    rig.svc.upstox = Reader(shares, FUNDS)
    rig.svc.upstox.parts["mutual_funds"] = Reader.ok(list(funds))
    rig.svc.upstox.parts["positions"] = Reader.ok([])
    return rig.svc.upstox


def schemes(rig):
    rig.svc.store.write(OWNER, lambda tx: tx.mf_put_many(parse_navall(NAVALL), NOW))


def own_fund(rig, qty, rupees, request, code="100001", account=None, **more):
    """``qty`` units of a fund bought in the rig's own tab for ``rupees`` in all."""
    asset = rig.book.asset_find(OWNER, amfi_code=code) or rig.book.asset_create(
        OWNER, f"mf-{code}", "mf", now=NOW, amfi_code=code,
        name=more.pop("name", "Alpha Bluechip Fund - Direct Plan - Growth"),
        asset_class=more.pop("asset_class", "mf_equity"),
    )  # fmt: skip
    entry = {"kind": "BUY", "trade_date": 20261001, "asset_id": asset["id"], "qty_u": qty * U,
             "account_id": (account or rig.account)["id"], "amount_paise": rupees * 100}  # fmt: skip
    rig.book.activity_create(OWNER, rig.tab["id"], rig.version(), entry, request, now=NOW)
    return asset


async def others(rig, *tabs):
    version = (await rig.call("settings_get"))["data"]["version"]
    values = {"upstox_other_fund_tabs": [tab["id"] for tab in tabs]}
    return await rig.call("settings_set", version=version, values=values)


# ---- the read --------------------------------------------------------------------------------------
def test_a_fund_is_read_as_integers_and_what_upstox_does_not_say_is_none(fake, token_file):  # noqa: F811
    fake.bodies["mutual_funds"] = MUTUAL_FUNDS
    reader, _ = make(fake, token_file)
    got = run(once(reader, ["mutual_funds"]))["mutual_funds"]
    assert got["state"] == "ok" and got["read_at"] == ist(11) and got["note"] is None
    first, second, third = got["data"]
    assert first == {
        "isin": ALPHA, "name": NAMED[ALPHA], "folio": "FOLIO-1", "qty_u": 100_123_400,
        "avg_price_u": 100 * RS, "last_price_u": 1_234_568, "nav_day": FRIDAY, "pnl_paise": 234_568,
        "pledged_qty_u": None,
    }  # fmt: skip
    assert second["isin"] is None and second["folio"] is None and second["pnl_paise"] == -1_000
    assert third["pledged_qty_u"] == 20_500_000
    for row in got["data"]:
        assert not any(isinstance(value, float) for value in row.values())
    assert [path for path, _ in fake.requests] == ["mutual_funds"]


@pytest.mark.parametrize("given, isin", [
    (ALPHA, ALPHA), ("MF|" + ALPHA, ALPHA), (ALPHA.lower(), ALPHA), ("119551", None), ("", None),
    (None, None), ("INF000A0101", None),
])  # fmt: skip
def test_the_isin_is_the_instrument_key_only_when_it_is_one(given, isin):
    row = upstox.parse_mutual_fund({"instrument_key": given, "fund": "X", "quantity": 1})
    assert row["isin"] == isin and row["name"] == "X"
    assert (row["last_price_u"], row["nav_day"], row["avg_price_u"], row["pnl_paise"]) == (
        None,
    ) * 4


def test_a_row_with_no_units_or_no_name_is_left_out_and_the_others_stay():
    rows = [{"fund": "A", "quantity": None}, {"quantity": 1}, {"fund": "B", "quantity": "2.5"}]
    got = upstox.parse_part("mutual_funds", {"status": "success", "data": rows})
    assert [(row["name"], row["qty_u"]) for row in got] == [("B", 2_500_000)]
    assert upstox.parse_part("mutual_funds", {"status": "success", "data": None}) == []


@pytest.mark.parametrize("status", [401, 403])
def test_a_refusal_says_so_and_leaves_the_rest_as_it_is(fake, token_file, status):  # noqa: F811
    fake.status["mutual_funds"] = status
    reader, clock = make(fake, token_file)

    async def go():
        try:
            first = await reader.book(["holdings", "mutual_funds"], 0)
            clock.advance(120)
            return first, await reader.book(["holdings", "mutual_funds"], 0)
        finally:
            await reader.aclose()

    for book in run(go()):
        assert book["holdings"]["state"] == "ok"
        refused = book["mutual_funds"]
        assert refused["state"] == "unavailable" and refused["data"] is None
        assert refused["note"] == (
            "Upstox did not let SUDARSHAN's read-only token read your mutual funds; the rest of "
            "the Upstox tab is not affected. SUDARSHAN asks Upstox again after 11:15 on Mon 26 Oct."
        )
    assert fake.count("mutual_funds") == 1  # asked again at its time, not with every page


# ---- the family and the dashboard -----------------------------------------------------------------
@scenario
async def test_a_member_sees_the_funds_by_the_rules_of_the_tab_and_never_a_folio(rig, fake):  # noqa: F811
    fake.bodies["mutual_funds"] = MUTUAL_FUNDS
    await rig.grant("7", [rig.upstox_tab])
    status, body = await rig.family("7", "upstox_book")
    funds = body["data"]["mutual_funds"]["data"]
    assert status == 200 and [row["qty_u"] for row in funds] == [100_123_400, 10 * U, 50 * U]
    assert not any("folio" in row for row in funds)
    assert (await rig.owner("upstox_book"))["mutual_funds"]["data"][0]["folio"] == "FOLIO-1"
    hidden = dict.fromkeys(("pnl", "qty", "funds", "orders"), False)
    await rig.owner("member_privacy_set", member="7", role=None, shown=hidden, version=1)
    funds = (await rig.family("7", "upstox_book"))[1]["data"]["mutual_funds"]["data"]
    assert funds[0] == {"isin": ALPHA, "name": NAMED[ALPHA], "last_price_u": 1_234_568,
                        "nav_day": FRIDAY}  # fmt: skip


@scenario
async def test_the_summary_gives_the_funds_it_holds_and_never_waits_for_them(rig, fake):  # noqa: F811
    fake.bodies["mutual_funds"] = MUTUAL_FUNDS

    def upstox_row(data):
        return next(e for e in data["entries"] if e["tab"]["system"])["upstox"]

    first = upstox_row(await rig.owner("summary"))
    assert first["state"] == "ok" and first["mutual_funds"] is None  # on its way, not waited for
    for _ in range(100):
        if rig.svc.upstox.kept("mutual_funds"):
            break
        await asyncio.sleep(0.02)
    row = upstox_row(await rig.owner("summary"))["mutual_funds"]
    assert row["state"] == "ok" and len(row["data"]) == 3
    assert not any("folio" in fund for fund in row["data"])
    assert fake.count("mutual_funds") == 1  # half an hour of memory


# ---- net worth: once -------------------------------------------------------------------------------
@scenario_of
async def test_the_funds_are_a_part_at_their_nav_and_an_empty_account_has_none(rig):
    schemes(rig)
    seat(rig, shares=[holding(TCS, 10, 3_500, 3_450)])
    data = await read(rig)
    assert part(data, "mf") == [] and data["figures"]["missing"] == []
    # two folios of one fund, and one whose ISIN AMFI does not list
    seat(rig, units(ALPHA, 100, 120), units(ALPHA, 50, 120, 90, folio="F-2"),
         units("INF999Z99999", 10, 50, name="New Fund"))  # fmt: skip
    data = await read(rig)
    (funds,) = part(data, "mf")
    assert funds["name"] == "Mutual funds at Upstox" and funds["member_id"] == data["owner_id"]
    assert [(r["asset"]["name"], r["asset"]["asset_class"], r["price"]["day"], r["price"]["basis"])
            for r in funds["rows"]] == [
        (NAMED[ALPHA], "mf_equity", FRIDAY, "nav"), ("New Fund", "mf_other", FRIDAY, "nav")]  # fmt: skip
    assert funds["rows"][0]["lines"][0]["cost_paise"] == (100 * 100 + 50 * 90) * 100
    # 150 x 120 + 10 x 50
    assert data["figures"]["net_paise"] == (18_000 + 500 + CASH) * 100
    assert data["figures"]["today"]["pending"] == 2  # a NAV of Friday says nothing of Monday


@scenario_of
async def test_a_fund_held_in_an_own_tab_too_is_counted_once_on_the_side_that_holds_more(rig):
    on(rig)
    schemes(rig)
    own_fund(rig, 30, 3_000, "b-1")
    seat(rig, units(ALPHA, 100, 120))
    data = await read(rig)
    # 100 x 120 at Upstox; the tab's 30 are the same units
    assert data["figures"]["net_paise"] == (12_000 + CASH) * 100
    assert part(data)[0]["rows"] == []
    (said,) = data["shared"]
    assert (said["kind"], said["once"], said["names"]) == ("mf", True, [NAMED[ALPHA]])
    assert said["words"] == words.fund_both([NAMED[ALPHA]], "Long term", True)
    seat(rig, units(ALPHA, 20, 120))  # now the tab holds more: 30 at cost, no NAV there yet
    data = await read(rig)
    assert data["figures"]["net_paise"] == (3_000 + CASH) * 100
    assert part(data, "mf")[0]["rows"] == []
    # another folio, says the owner: both
    assert (await others(rig, rig.tab))["status"] == "success"
    data = await read(rig)
    assert data["figures"]["net_paise"] == (3_000 + 20 * 120 + CASH) * 100
    assert data["shared"][0]["once"] is False and data["other_fund_tabs"] == [rig.tab["id"]]


@scenario_of
async def test_the_join_is_by_isin_or_by_the_whole_name_and_never_by_a_name_like_it(rig):
    schemes(rig)
    typed = rig.book.asset_create(OWNER, "typed", "manual", now=NOW, name="Gamma Flexi Fund",
                                  asset_class="mf_equity")  # fmt: skip
    entry = {"kind": "BUY", "trade_date": 20261001, "account_id": rig.account["id"],
             "asset_id": typed["id"], "qty_u": 10 * U, "amount_paise": 50_000}  # fmt: skip
    rig.book.activity_create(OWNER, rig.tab["id"], rig.version(), entry, "g-1", now=NOW)
    # The same name but for case and spaces, with no ISIN on either side: the same fund.
    seat(rig, units(None, 40, 60, name="GAMMA  flexi fund"))
    data = await read(rig)
    assert data["figures"]["net_paise"] == (40 * 60 + CASH) * 100
    # A longer name is another fund: added, and the page says that it cannot tell.
    seat(rig, units("INF111A11111", 40, 60, name="Gamma Flexi Fund - Direct Plan"))
    data = await read(rig)
    assert data["figures"]["net_paise"] == (40 * 60 + 500 + CASH) * 100
    (funds,) = part(data, "mf")
    assert funds["note"] == WORDS["fund_unsure"].format(
        names="Gamma Flexi Fund", is_="is", it="it was", them="it"
    )
    assert "Gamma Flexi Fund in your own tabs is one of" in funds["note"]


@scenario_of
async def test_another_members_folio_is_another_holding(rig):
    schemes(rig)
    _, theirs = member(rig)
    own_fund(rig, 30, 3_000, "b-1", account=theirs)
    seat(rig, units(ALPHA, 100, 120))
    data = await read(rig)
    assert data["figures"]["net_paise"] == (12_000 + 3_000 + CASH) * 100 and data["shared"] == []


@scenario_of
async def test_a_fund_with_no_nav_counts_at_cost_and_one_with_neither_is_left_out_and_named(rig):
    seat(rig, units("INF111A11111", 10, None, 50, name="No Nav Fund"),
         units("INF222A22222", 10, None, None, name="No Figure Fund"))  # fmt: skip
    data = await read(rig)
    (funds,) = part(data, "mf")
    assert data["figures"]["net_paise"] == (500 + CASH) * 100 and data["figures"]["unpriced"] == 1
    assert [r["asset"]["name"] for r in funds["rows"]] == ["No Nav Fund"]
    assert funds["note"] == (
        "Upstox gave neither a NAV nor a buying price for No Figure Fund, so it is not counted."
    )
    schemes(rig)  # AMFI knows this one's NAV: 123.4568 on 4 Nov
    seat(rig, units(ALPHA, 10, None, 100))
    (row,) = part(await read(rig), "mf")[0]["rows"]
    assert (row["price"]["price_u"], row["price"]["day"]) == (1_234_568, 20261104)
    assert row["price"]["source"] == "amfi"


@scenario_of
async def test_a_refusal_with_no_fund_known_changes_no_figure_and_is_said(rig):
    reader = seat(rig, shares=[holding(TCS, 10, 3_500, 3_450)])
    before = await read(rig)
    reader.lose("mutual_funds", "Upstox did not let SUDARSHAN read your mutual funds.")
    data = await read(rig)
    assert data["figures"] == before["figures"] and part(data, "mf") == []
    assert data["not_counted"][0] == (
        "Mutual funds at Upstox are not counted. "
        "Upstox did not let SUDARSHAN read your mutual funds."
    )
    assert data["not_counted"][1:] == before["not_counted"]


# ---- the closing record and the line ---------------------------------------------------------------
def closes(rig, by_day):
    """Closing records of 10 TCS at 100, the cash, and each day's funds (None: not read)."""

    def write(tx):
        for day, funds in by_day.items():
            head = {"read_at": NOW, "holdings_value_paise": 100_000, "holdings_cost_paise": 1,
                    "positions_pnl_paise": 0, "funds": json.dumps(FUNDS),
                    "mutual_funds": None if funds is None else mutual_funds.kept_text(funds)}  # fmt: skip
            tx.upstox_eod_put(day, head, [], NOW)

    rig.svc.store.write(OWNER, write)


def family(data):
    return next(ln for ln in data["lines"] if ln["member_id"] is None)["points"]


@scenario_of
async def test_the_closing_record_keeps_the_funds_without_a_folio_and_a_refusal_loses_nothing(rig):
    reader = seat(rig, units(ALPHA, 100, 120), shares=[holding(TCS, 10, 3_500, 3_450)])
    assert await eod.record_upstox(rig.svc, FRIDAY, NOW) == "ok"
    (row,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("upstox_eod", "day"))
    assert "F-1" not in row["mutual_funds"] and "folio" not in row["mutual_funds"]
    assert mutual_funds.of_record(row) == [
        {"isin": ALPHA, "name": NAMED[ALPHA], "qty_u": 100 * U, "avg_price_u": 100 * RS,
         "last_price_u": 120 * RS, "nav_day": FRIDAY}
    ]  # fmt: skip
    data = await read(rig, "networth_close")
    assert data["day"] == FRIDAY and data["net_paise"] == (35_000 + 12_000 + CASH) * 100
    assert [p["key"] for p in data["parts"]] == ["shares", "cash", "mf"]
    reader.lose("mutual_funds")
    assert await eod.record_upstox(rig.svc, FRIDAY, NOW) == "ok, its mutual funds not read"
    (row,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("upstox_eod", "day"))
    assert row["mutual_funds"] is None and row["holdings_value_paise"] == 35_000 * 100


@scenario_of
async def test_the_line_begins_with_the_funds_and_a_day_they_were_not_read_is_a_gap(rig):
    base = 1_000 + CASH
    seat(rig, units(ALPHA, 10, 120))
    # before v0.31.0 nothing was kept: the first record that has the funds holds some, so what was
    # held before it is not known and the line begins there
    closes(rig, {20261020: None, 20261021: [units(ALPHA, 10, 110)], 20261022: None,
                 FRIDAY: [units(ALPHA, 10, 120)]})  # fmt: skip
    assert family(await read(rig)) == [
        [20261021, (base + 1_100) * 100], [20261022, None], [FRIDAY, (base + 1_200) * 100]]  # fmt: skip


@scenario_of
async def test_a_first_fund_bought_later_keeps_the_line_of_before(rig):
    base = 1_000 + CASH
    seat(rig, units(ALPHA, 10, 120))
    closes(rig, {20261020: None, 20261021: [], 20261022: [], FRIDAY: [units(ALPHA, 10, 120)]})
    assert family(await read(rig)) == [
        [20261020, base * 100], [20261021, base * 100], [20261022, base * 100],
        [FRIDAY, (base + 1_200) * 100]]  # fmt: skip


@scenario_of
async def test_an_account_with_no_fund_has_the_line_it_had(rig):
    seat(rig)
    closes(rig, {20261020: None, 20261021: [], 20261022: None, FRIDAY: []})
    line = [[day, (1_000 + CASH) * 100] for day in (20261020, 20261021, 20261022, FRIDAY)]
    assert family(await read(rig)) == line


@scenario_of
async def test_funds_known_from_a_record_and_not_read_now_are_a_part_that_is_missing(rig):
    reader = seat(rig)
    closes(rig, {FRIDAY: [units(ALPHA, 10, 120)]})
    reader.lose("mutual_funds")
    data = await read(rig)
    assert data["figures"]["missing"] == ["Mutual funds at Upstox"]
    assert part(data, "mf")[0]["note"] == "Upstox did not answer."


# ---- the risk page -----------------------------------------------------------------------------------
@scenario_of
async def test_the_funds_are_in_the_bars_once_and_in_no_series(rig):
    on(rig)
    schemes(rig)
    own_fund(rig, 30, 3_000, "b-1")
    records(rig, {FRIDAY: [(TCS, 10, 300)]})
    before = (await rig.call("risk"))["data"]

    def keep(tx):
        text = mutual_funds.kept_text([units(ALPHA, 100, 10)])
        table = tx._t("upstox_eod")
        tx.conn.execute(table.update().values(mutual_funds=text, updated_at=NOW + 1))

    rig.svc.store.write(OWNER, keep)
    data = (await rig.call("risk"))["data"]
    # AMFI's newer NAV of 4 Nov: 100 x 123.4568 = 12,345.68; TCS 3,000; the tab's 30 are the same
    assert bars(data) == [(NAMED[ALPHA], "80.4505"), ("Tata Consultancy Services", "19.5495")]
    assert data["risk"]["drawdown"] == before["risk"]["drawdown"]
    assert data["risk"]["days"] == before["risk"]["days"]
    assert data["upstox"]["words"][-1] == words.risk_upstox_funds(20261104)
    (said,) = data["upstox"]["shared"]
    assert (said["kind"], said["once"]) == ("mf", True)
    await others(rig, rig.tab)
    both = (await rig.call("risk"))["data"]
    # 12,345.68 and the tab's 3,000 (at cost) under one name, beside 3,000
    assert bars(both) == [(NAMED[ALPHA], "83.6474"), ("Tata Consultancy Services", "16.3526")]
    mine = (await rig.call("risk", tab=rig.tab["id"]))["data"]
    assert mine["upstox"] is None
    (overlap,) = mine["risk"]["overlap"]
    assert overlap["names"] == [NAMED[ALPHA]] and overlap["weight_pct"] == "80.4505"


@scenario_of
async def test_the_choice_is_a_list_of_tabs_or_refused_in_words(rig):
    on(rig)
    for bad in ("x", [0], [1, 1], [True], None):
        answer = await rig.call("settings_set", version=0, values={"upstox_other_fund_tabs": bad})
        assert answer["code"] == "bad_request" and "Reload the page" in answer["message"], bad
    assert (await rig.call("settings_get"))["data"]["upstox_other_fund_tabs"] == []
