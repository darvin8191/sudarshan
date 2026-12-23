"""A share whose ISIN changed in a split joins its old purchases at Upstox (v0.26.0, M7.36, M7.26):
offered only where the split and the account's own records explain it, joined only by the owner's
word, taken back the same way, and never counted without its split. Through the sealed API on a
temporary store; no network, no real broker. Every figure is worked out by hand:

    100 bought at Rs 1,000 under the old ISIN on 10 Jun 2026 (cost 1,00,000.00)
    split 1:5 on 6 Oct 2026: 500 under the new ISIN, Rs 200 each
    200 sold at Rs 250 on 8 Oct 2026: sale 50,000.00, cost 40,000.00, gain 10,000.00
"""

from __future__ import annotations

import asyncio
import dataclasses
import sqlite3
from types import SimpleNamespace

import httpx
import pytest
from test_portfolio_ca_ops import TODAY, U, event
from test_portfolio_corpactions_reader import Night
from test_portfolio_import_ops import NOW, OWNER
from test_portfolio_migrate_v5 import columns, rows, snapshot, status, tables
from test_portfolio_purposes import FAM, JOURNAL, JRN

from sudarshan.autologin.handoff import seal
from sudarshan.portfolio import corpactions as ca
from sudarshan.portfolio import dividends, joins, lotcheck, migrations, tax_adapter, upstox_views
from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.core import kinds
from sudarshan.portfolio.store import DB_FILENAME, PortfolioStore

OLD, NEW, NEXT = "INE000C01012", "INE000C01020", "INE000C01038"
OTHER = "INE000D01028"  # another company's
BOUGHT, EVE, EX, SOLD, LAST = 20260610, 20261005, 20261006, 20261008, 20261023


@pytest.fixture(autouse=True)
def _stop_thread():
    yield
    store_module.stop()


def scenario(test):
    def wrapped(tmp_path):
        async def go():
            n = Night(tmp_path)
            n.svc.settings = dataclasses.replace(n.svc.settings, insights=True, tax=True)
            n.svc.api.purposes += [("family", FAM), ("journal", JRN)]
            await n.svc.api.start(0)
            try:
                await test(n)
            finally:
                await n.svc.api.close()
                await n.client.aclose()
                n.svc.store.close()

        asyncio.run(go())

    wrapped.__name__ = test.__name__
    return wrapped


def record(n, day, price=200, **held) -> None:
    """The Upstox account's closing record of a day: ``isin=shares``, at a price in rupees."""
    lines = [
        {"instrument_key": f"NSE_EQ|{isin}", "qty": shares * U, "price_u": price * 10_000}
        for isin, shares in held.items()
    ]
    head = {"read_at": NOW, "holdings_value_paise": sum(held.values()) * price * 100}
    n.svc.store.write(OWNER, lambda tx: tx.upstox_eod_put(day, head, lines, NOW))


def traded(n, *trades, state="ok") -> None:
    """Upstox's share trades of FY 2026-27: ``(day, "BUY" | "SELL", shares, rupees, isin)``."""
    found = [
        {"trade_date": day, "trade_id": str(50_000 + i), "exchange": "NSE", "segment": "EQ",
         "transaction_type": side, "scrip_name": "PROBE LTD", "symbol": "PROBE", "isin": isin,
         "option_type": None, "strike_price_u": None, "expiry": None, "qty_u": shares * U,
         "price_u": rupees * 10_000, "amount_paise": shares * rupees * 100}
        for i, (day, side, shares, rupees, isin) in enumerate(trades)
    ]  # fmt: skip
    payload = {"rows": found}
    n.svc.store.write(
        OWNER, lambda tx: tx.report_put("trades", 2026, "EQ", state, NOW, None, payload, NOW)
    )


BUY = (BOUGHT, "BUY", 100, 1000, OLD)
SELL = (SOLD, "SELL", 200, 250, NEW)


def usual(n, ratio=(1, 5), isin=OLD) -> int:
    """The purchase, the split, the new units credited a day later, and the sale."""
    traded(n, BUY, SELL)
    record(n, EVE, 1000, **{OLD: 100})
    record(n, EX)  # neither ISIN shows on the ex-date
    record(n, 20261007, **{NEW: 500})
    record(n, SOLD, **{NEW: 300})
    record(n, LAST, **{NEW: 300})
    return split_of(n, ratio, isin)


def split_of(n, ratio=(1, 5), isin=OLD) -> int:
    return event(n, "split", ex_day=EX, ratio=ratio, isin=isin)


async def listed(n, **args) -> dict:
    answer = await n.rig.call("ca_list", **args)
    assert answer["status"] == "success", answer
    return answer["data"]


async def join(n, split, state="joined", old=OLD, new=NEW, **more) -> dict:
    return await n.rig.call("ca_join", id=split, old_isin=old, new_isin=new, state=state, **more)


async def paper(n) -> dict:
    answer = await n.rig.call("tax_get")
    assert answer["status"] == "success", answer
    return answer["data"]


def known_as(n, share) -> set[str]:
    """The ISINs one of the owner's assets is known by."""
    found = n.read(lambda tx: tx.aliases(share["id"]))
    return {alias["value"] for alias in found if alias["kind"] == "isin"}


def pack_inputs(n):
    return n.read(lambda tx: tax_adapter.inputs(tx, 1, 2026, TODAY, NOW))


# ---- offered, then joined ----------------------------------------------------------------------
@scenario
async def test_a_split_explains_the_new_isin_and_the_owner_joins_the_two(n):
    split = usual(n)
    before = await paper(n)
    # Today's defect: the sale of the new ISIN has no purchase, the old one's lot stays open.
    (sale,) = before["capital_gains"]["unknown_cost"]
    assert (sale["isin"], sale["sale_paise"]) == (NEW, 50_000_00)
    (offer,) = (await listed(n))["joins"]
    assert offer == {
        "event_id": split, "old_isin": OLD, "new_isin": NEW, "name": "PROBE LTD", "ex_day": EX,
        "state": "offered", "version": None, "ratio_num": 5, "ratio_den": 1,
        "old_qty_u": 100 * U, "new_qty_u": 500 * U,
        "words": "PROBE LTD has a new ISIN since its split of 6 Oct 2026. The 100 you held under "
        "the old one became 500 under the new one. Join them, and what you paid before the split "
        "counts for the shares you hold and sell now. Joining confirms the split too.",
    }  # fmt: skip
    assert n.read(lambda tx: tx.rows("ca_decision")) == []  # looking decides nothing
    said = await join(n, split, request_id="j-1")
    assert said["data"] == {"id": 1, "event_id": split, "old_isin": OLD, "new_isin": NEW,
                            "state": "joined", "version": 1}  # fmt: skip
    after = await paper(n)
    assert after["capital_gains"]["unknown_cost"] == []
    (sale,) = after["capital_gains"]["schedule"]
    assert (sale["isin"], sale["acquired_day"], sale["qty_u"]) == (NEW, BOUGHT, 200 * U)
    assert (sale["sale_paise"], sale["cost_paise"], sale["gain_paise"]) == (
        50_000_00, 40_000_00, 10_000_00,
    )  # fmt: skip
    # The lots and the holdings agree: 300 left of 500, under one ISIN.
    assert (after["lot_check"]["state"], after["lot_check"]["rows"]) == ("ok", [])
    (kept,) = (await listed(n))["joins"]
    assert (kept["state"], kept["version"]) == ("joined", 1)
    assert kept["words"] == (
        "Joined: what you bought under the old ISIN before 6 Oct 2026 counts for the new one."
    )
    assert kept["old_qty_u"] is kept["new_qty_u"] is None


@scenario
async def test_joining_confirms_the_split_in_the_reading_the_units_prove(n):
    split = usual(n, ratio=(5, 1))  # written the other way round: SUDARSHAN proposes 5 become 1
    (offer,) = (await listed(n))["joins"]
    assert (offer["ratio_num"], offer["ratio_den"]) == (5, 1)
    assert (await join(n, split))["status"] == "success"
    (made,) = n.read(lambda tx: tx.rows("ca_decision"))
    assert (made["scope"], made["state"], made["ratio_num"], made["ratio_den"]) == (
        "upstox", "applied", 5, 1,
    )  # fmt: skip
    answer = await listed(n)
    assert answer["to_confirm"] == [] and len(answer["confirmed"]) == 1


@scenario
async def test_a_split_confirmed_before_is_kept_as_it_is(n):
    split = usual(n)
    done = await n.rig.call("ca_decide", id=split, scope="upstox", state="applied", ratio_num=5,
                            ratio_den=1, request_id="d-1")  # fmt: skip
    assert done["status"] == "success"
    # Until the two are joined the Check names the old one and where to join it.
    answer = await listed(n)
    assert "confirms the split" not in answer["joins"][0]["words"]
    (row,) = answer["lot_check"]["rows"]
    assert row["isin"] == OLD and row["words"] == (
        "PROBE LTD: the lots say 500 under an ISIN that Upstox no longer holds. The share has a "
        "new one since the split of 6 Oct 2026: join the two under To confirm in the Calendar."
    )
    assert (await join(n, split))["status"] == "success"
    (made,) = n.read(lambda tx: tx.rows("ca_decision"))
    assert made["version"] == 1
    assert (await listed(n))["lot_check"]["rows"] == []


@scenario
async def test_a_split_confirmed_the_wrong_way_round_is_not_offered(n):
    split = usual(n)
    await n.rig.call("ca_decide", id=split, scope="upstox", state="applied", ratio_num=1,
                     ratio_den=5, request_id="d-1")  # fmt: skip
    assert (await listed(n))["joins"] == []
    refused = await join(n, split)
    assert refused["status"] != "success" and "no longer show" in refused["message"]


# ---- nothing less is offered -------------------------------------------------------------------
def held_after(n, **after) -> None:
    for day in (20261007, SOLD, LAST):
        record(n, day, **after)


NOT_OFFERED = {
    "the units do not agree": lambda n: held_after(n, **{NEW: 340}),
    "the old one is still held": lambda n: held_after(n, **{OLD: 100, NEW: 300}),
    "the old one was traded after the split": lambda n: traded(
        n, BUY, SELL, (LAST, "BUY", 1, 200, OLD)
    ),
    "the new one was traded before the split": lambda n: traded(
        n, BUY, SELL, (20261001, "BUY", 1, 200, NEW)
    ),
    "the year is not read in full": lambda n: traded(n, BUY, SELL, state="partial"),
    "two new ones": lambda n: held_after(n, **{NEW: 300, NEXT: 500}),
    "another company": lambda n: (
        traded(n, BUY, (SOLD, "SELL", 200, 250, OTHER)), held_after(n, **{OTHER: 300})
    ),
}  # fmt: skip


@pytest.mark.parametrize("why", list(NOT_OFFERED))
def test_nothing_is_offered_where(tmp_path, why):
    async def test(n):
        split = usual(n)
        assert len((await listed(n))["joins"]) == 1
        NOT_OFFERED[why](n)
        assert (await listed(n))["joins"] == []
        assert (await join(n, split))["status"] != "success"
        assert n.read(lambda tx: (tx.rows("isin_join"), tx.rows("ca_decision"))) == ([], [])

    scenario(test)(tmp_path)


@scenario
async def test_no_split_no_offer_and_a_split_left_out_of_the_lots_is_not_one(n):
    traded(n, BUY, SELL)
    record(n, EVE, **{OLD: 100})
    record(n, LAST, **{NEW: 300})
    event(n, "bonus", ex_day=EX, ratio=(4, 1), isin=OLD)  # 500 as well, but it brings no ISIN
    assert (await listed(n))["joins"] == []
    split = split_of(n)
    assert len((await listed(n))["joins"]) == 1
    await n.rig.call("ca_decide", id=split, scope="upstox", state="dismissed", request_id="d-1")
    assert (await listed(n))["joins"] == []


@scenario
async def test_the_part_of_a_share_a_split_leaves_over_is_paid_in_cash(n):
    """7 held, every 2 become 5: 17.5, of which 17 reach the account."""
    traded(n, (BOUGHT, "BUY", 7, 1000, OLD))
    record(n, EVE, **{OLD: 7})
    record(n, LAST, **{NEW: 17})
    split_of(n, (2, 5))
    (offer,) = (await listed(n))["joins"]
    assert (offer["old_qty_u"], offer["new_qty_u"]) == (7 * U, 17 * U)


@scenario
async def test_a_bonus_given_with_the_split_is_reckoned_in(n):
    """100, every 1 become 2, then 4 new for 1 held: 1,000. The bonus still waits for his tap."""
    traded(n, BUY, (SOLD, "SELL", 400, 250, NEW))
    record(n, EVE, **{OLD: 100})
    record(n, EX)
    record(n, 20261007, **{NEW: 1000})
    record(n, LAST, **{NEW: 600})
    split = split_of(n, (1, 2))
    assert (await listed(n))["joins"] == []  # the split alone does not make 1,000 of 100
    for isin in (OLD, NEW):  # Upstox lists it under both
        event(n, "bonus", ex_day=EX, ratio=(4, 1), isin=isin)
    (offer,) = (await listed(n))["joins"]
    assert (offer["event_id"], offer["ratio_num"], offer["ratio_den"]) == (split, 2, 1)
    assert (offer["old_qty_u"], offer["new_qty_u"]) == (100 * U, 1000 * U)
    await join(n, split)
    (waits,) = (await listed(n))["to_confirm"]
    assert waits["kind"] == "bonus"
    done = await n.rig.call("ca_decide", id=waits["id"], scope="upstox", state="applied",
                            ratio_num=4, ratio_den=1, request_id="d-1")  # fmt: skip
    assert done["status"] == "success"
    pack = await paper(n)
    assert pack["lot_check"]["rows"] == []  # 600 left in the lots and in the holdings
    # The first 400 sold are of the 200 bought (cost 1,00,000) and 200 of the bonus (cost nil).
    assert [(r["qty_u"], r["cost_paise"]) for r in pack["capital_gains"]["schedule"]] == [
        (200 * U, 100_000_00), (200 * U, 0),
    ]  # fmt: skip


@scenario
async def test_a_purchase_he_entered_under_the_new_isin_is_not_counted_twice(n):
    """The way round it before this release: the old purchase typed in under the new ISIN."""
    usual(n)

    def put(tx):
        upstox = next(a for a in tx.rows("account") if a["kind"] == "upstox")["id"]
        tx.insert("tax_opening_lot", {
            "member_id": 1, "account_id": upstox, "isin": NEW, "acquired_day": BOUGHT,
            "qty_u": 500 * U, "cost_paise": 100_000_00, "source": "owner"}, NOW)  # fmt: skip

    n.svc.store.write(OWNER, put)
    assert (await listed(n))["joins"] == []


@scenario
async def test_what_a_tab_holds_of_the_company_is_not_the_accounts(n):
    """Another ISIN of the company in a tab of his own neither makes an offer nor stops one."""
    split = usual(n)
    share = n.rig.book.asset_create(OWNER, "s-9", "listed", now=NOW, exchange="NSE",
                                    symbol="PROBE", isin=NEXT, name="Probe")  # fmt: skip
    n.rig.book.activity_create(
        OWNER, n.rig.tab["id"], n.rig.version(),
        {"kind": "BUY", "trade_date": BOUGHT, "account_id": n.rig.account["id"],
         "asset_id": share["id"], "qty_u": 10 * U, "price_u": 1000 * 10_000}, "e-9", now=NOW,
    )  # fmt: skip
    assert [o["event_id"] for o in (await listed(n))["joins"]] == [split]


@scenario
async def test_a_split_from_before_the_first_closing_record_rests_on_the_trades(n):
    """No record reaches the day before: the lots of the trade history say what was held."""
    traded(n, (20260410, "BUY", 100, 1000, OLD), (20260720, "SELL", 200, 250, NEW))
    split = event(n, "split", ex_day=20260701, ratio=(1, 5), isin=NEW)  # listed under the new one
    record(n, LAST, **{NEW: 300})
    (offer,) = (await listed(n))["joins"]
    assert (offer["old_qty_u"], offer["new_qty_u"], offer["event_id"]) == (100 * U, 500 * U, split)
    assert (await join(n, split))["status"] == "success"
    (sale,) = (await paper(n))["capital_gains"]["schedule"]
    assert (sale["cost_paise"], sale["gain_paise"]) == (40_000_00, 10_000_00)


# ---- the owner's answer ------------------------------------------------------------------------
@scenario
async def test_left_apart_is_remembered_and_can_be_changed(n):
    split = usual(n)
    said = await join(n, split, state="left", request_id="j-1")
    assert (said["data"]["state"], said["data"]["version"]) == ("left", 1)
    assert n.read(lambda tx: tx.rows("ca_decision")) == []  # nothing else is decided by it
    (row,) = (await listed(n))["joins"]
    assert (row["state"], row["words"]) == (
        "left", "You said these are two different shares, so they are counted apart."
    )  # fmt: skip
    assert len((await paper(n))["capital_gains"]["unknown_cost"]) == 1
    stale = await join(n, split, version=9)
    assert stale["code"] == "version_conflict"
    assert (await join(n, split, version=1))["data"]["version"] == 2
    assert (await paper(n))["capital_gains"]["unknown_cost"] == []


@scenario
async def test_one_answer_however_often_it_is_sent(n):
    split = usual(n)
    first = await join(n, split, request_id="j-1")
    assert await join(n, split, request_id="j-1") == first
    assert await join(n, split) == first  # already joined: nothing is written
    # The answer to the first tap was lost and he says the other thing: never taken for the first.
    other = await join(n, split, state="left", request_id="j-1")
    assert other["code"] == "version_conflict"
    (row,) = n.read(lambda tx: tx.rows("isin_join"))
    assert (row["state"], row["version"]) == ("joined", 1)


@scenario
async def test_taken_back_the_figures_are_as_they_were(n):
    split = usual(n)
    apart = await paper(n)
    await join(n, split)
    assert (await paper(n)) != apart
    back = await join(n, split, state="left", version=1)
    assert back["data"]["state"] == "left"
    again = await paper(n)
    assert again["capital_gains"]["unknown_cost"] == apart["capital_gains"]["unknown_cost"]
    # The split he confirmed with it stays confirmed: it is his to change under Confirmed.
    assert len((await listed(n))["confirmed"]) == 1


@scenario
async def test_the_pair_counts_only_while_its_split_stands_applied(n):
    split = usual(n)
    await join(n, split)
    (made,) = n.read(lambda tx: tx.rows("ca_decision"))
    out = await n.rig.call("ca_decide", id=split, scope="upstox", state="dismissed",
                           version=made["version"])  # fmt: skip
    assert out["status"] == "success"
    assert not n.read(joins.read)
    assert len((await paper(n))["capital_gains"]["unknown_cost"]) == 1
    (row,) = (await listed(n))["joins"]
    assert (row["state"], row["words"]) == ("joined", joins.SAY["suspended"])
    # Confirmed again, the two are one again: nothing is asked a second time.
    await n.rig.call("ca_decide", id=split, scope="upstox", state="applied", ratio_num=5,
                     ratio_den=1, version=made["version"] + 1)  # fmt: skip
    assert (await paper(n))["capital_gains"]["unknown_cost"] == []


@scenario
async def test_only_the_owner_is_answered_and_a_wrong_pair_is_refused(n):
    split = usual(n)
    assert "ca_join" not in {*kinds.FAMILY_OPS, *kinds.JOURNAL_OPS, *kinds.SHARING_OPS}
    fields = {"id": split, "old_isin": OLD, "new_isin": NEW, "state": "joined"}
    async with httpx.AsyncClient(trust_env=False) as client:
        for fernet, who in ((FAM, "viewer:7"), (JRN, JOURNAL)):
            answer = await client.post(
                f"http://127.0.0.1:{n.svc.api.port}/v1/ca_join",
                content=seal(fernet, "ca_join", principal=who, args=fields), timeout=20,
            )  # fmt: skip
            assert answer.status_code == 403, who
    for change in ({"old": NEW, "new": OLD}, {"new": OTHER}, {"new": OLD}, {"old": None},
                   {"state": "applied"}):  # fmt: skip
        assert (await join(n, split, **change))["status"] != "success", change
    assert (await join(n, 999))["status"] != "success"  # not the split that explains it
    assert n.read(lambda tx: (tx.rows("isin_join"), tx.rows("ca_decision"))) == ([], [])


# ---- one event under two ISINs -----------------------------------------------------------------
@scenario
async def test_a_split_listed_under_both_isins_is_asked_once_and_applied_once(n):
    split, twin = usual(n), split_of(n, isin=NEW)
    answer = await listed(n)
    assert [e["id"] for e in answer["to_confirm"]] == [split]  # held under the old one that day
    (offer,) = answer["joins"]
    assert (await join(n, offer["event_id"]))["status"] == "success"
    actions = n.read(ca.accepted_actions)
    assert [(a["instrument"], a["num"], a["den"], a["accepted"]) for a in actions] == [
        (NEW, 5, 1, True)
    ]
    answer = await listed(n)
    assert answer["to_confirm"] == [] and answer["lot_check"]["rows"] == []
    (kept,) = answer["confirmed"]
    assert kept["event_id"] == twin  # as Upstox lists it now
    assert kept["decided"]["words"] == "You applied this split as every 1 made 5: 100 became 500."
    refused = await n.rig.call("ca_decide", id=twin if offer["event_id"] == split else split,
                               scope="upstox", state="applied", ratio_num=5, ratio_den=1,
                               request_id="d-2")  # fmt: skip
    assert "already applied" in refused["message"]


@scenario
async def test_a_dividend_listed_under_both_isins_is_expected_once(n):
    """A dividend from before the split, which Upstox lists under the old ISIN and the new."""
    usual(n)
    for isin in (OLD, NEW):
        event(n, "dividend", ex_day=20260901, isin=isin, amount_u=10 * 10_000)
    split = next(e["id"] for e in n.read(lambda tx: tx.ca_events([OLD])) if e["kind"] == "split")

    def expected():
        lines = n.svc.store.write(
            OWNER, lambda tx: (dividends.sync(tx, TODAY, NOW), tx.rows("dividend_line"))[1]
        )
        return [(line["isin"], line["qty_u"]) for line in lines]

    # No closing record reaches 31 Aug: held by the lots, so a line without a quantity.
    assert expected() == [(OLD, 0)]
    assert (await join(n, split))["status"] == "success"
    assert expected() == [(OLD, 0)]


# ---- the owner's own inputs, his tabs and the other readers -------------------------------------
@scenario
async def test_what_he_entered_under_the_old_isin_counts_too(n):
    split = usual(n)

    def put(tx):
        upstox = next(a for a in tx.rows("account") if a["kind"] == "upstox")["id"]
        tx.insert("tax_opening_lot", {
            "member_id": 1, "account_id": upstox, "isin": OLD, "acquired_day": 20170105,
            "qty_u": 10 * U, "cost_paise": 1_000_00, "source": "owner"}, NOW)  # fmt: skip
        tx.insert("tax_fmv", {"isin": OLD, "fmv_u": 300 * 10_000, "source": "owner"}, NOW)
        for day in (BOUGHT, SOLD):
            isin = OLD if day == BOUGHT else NEW
            tx.insert("tax_day_override", {
                "member_id": 1, "account_id": upstox, "isin": isin, "day": day,
                "treat": "delivery"}, NOW)  # fmt: skip
        return upstox

    upstox = n.svc.store.write(OWNER, put)
    apart = pack_inputs(n)
    assert {lot.instrument for lot in apart.opening} == {OLD} and set(apart.fmv) == {OLD}
    await join(n, split)
    given = pack_inputs(n)
    assert [lot.instrument for lot in given.opening] == [NEW]
    assert given.fmv == {OLD: 300 * 10_000, NEW: 300 * 10_000}
    assert given.all_delivery == {(1, upstox, NEW, BOUGHT), (1, upstox, NEW, SOLD)}
    assert {t.instrument for t in given.trades} == {NEW}
    assert [(a.instrument, a.account) for a in given.actions] == [(NEW, upstox)]


@scenario
async def test_a_tab_keeps_its_own_isin(n):
    """The answer is about the Upstox account: an entry in a tab goes by its asset's ISIN."""
    split = usual(n)
    share = n.rig.book.asset_create(OWNER, "s-9", "listed", now=NOW, exchange="NSE",
                                    symbol="PROBE", isin=OLD, name="Probe")  # fmt: skip
    n.rig.book.activity_create(
        OWNER, n.rig.tab["id"], n.rig.version(),
        {"kind": "BUY", "trade_date": BOUGHT, "account_id": n.rig.account["id"],
         "asset_id": share["id"], "qty_u": 10 * U, "price_u": 1000 * 10_000}, "e-9", now=NOW,
    )  # fmt: skip
    await join(n, split)
    given = pack_inputs(n)
    mine = {t.instrument for t in given.trades if t.account == n.rig.account["id"]}
    assert mine == {OLD}
    assert known_as(n, share) == {OLD}  # as the asset was made


@scenario
async def test_the_asset_gets_the_old_isin_as_its_alias_and_gives_it_back(n):
    split = usual(n)
    share = n.rig.book.asset_create(OWNER, "s-9", "listed", now=NOW, exchange="NSE",
                                    symbol="PROBE", isin=NEW, name="Probe Ltd")  # fmt: skip

    assert known_as(n, share) == {NEW}
    await join(n, split)
    assert known_as(n, share) == {OLD, NEW}
    assert (await paper(n))["capital_gains"]["schedule"][0]["name"] == "Probe Ltd"
    await join(n, split, state="left", version=1)
    assert known_as(n, share) == {NEW}


@scenario
async def test_an_alias_that_was_there_already_is_not_taken_off(n):
    """The exchange's own list gave the asset its new ISIN one morning and kept the old one."""
    split = usual(n)
    share = n.rig.book.asset_create(OWNER, "s-9", "listed", now=NOW, exchange="NSE",
                                    symbol="PROBE", isin=NEW, name="Probe Ltd")  # fmt: skip
    n.rig.book.asset_alias_add(OWNER, share["id"], "isin", OLD, now=NOW)
    await join(n, split)
    await join(n, split, state="left", version=1)
    assert known_as(n, share) == {OLD, NEW}


@scenario
async def test_the_return_of_the_upstox_account_counts_the_old_purchases(n):
    split = usual(n)

    def report():
        def run(tx):
            shown = [{**r, "rows": r["payload"]["rows"]} for r in tx.report_list("trades")]
            return upstox_views.performance_report(tx, shown)

        return n.read(run)

    apart = report()
    # Held with no purchase: 300 at Rs 200, left out; and the sale's money with them.
    assert [(u["isin"], u["value_paise"]) for u in apart["uncounted"]] == [(NEW, 60_000_00)]
    await join(n, split)
    one = report()
    assert one["uncounted"] == [] and one["uncounted_value_paise"] == 0
    # 1,00,000 put in, 50,000 taken out, 60,000 left: 10,000 made.
    data = one["data"]
    assert (data["money_in_paise"], data["money_out_paise"]) == (100_000_00, 50_000_00)
    assert (data["value_paise"], data["total_gain_paise"]) == (60_000_00, 10_000_00)


@scenario
async def test_the_paper_says_which_isin_an_earlier_sale_is_under(n):
    traded(n, BUY, (20260901, "SELL", 40, 1100, OLD), (SOLD, "SELL", 100, 250, NEW))
    record(n, EVE, **{OLD: 60})
    for day in (20261007, SOLD, LAST):
        record(n, day, **{NEW: 300 if day < SOLD else 200})
    split = split_of(n)
    said = "had the ISIN"
    assert not any(said in note for note in (await paper(n))["notes"])
    await join(n, split)
    pack = await paper(n)
    assert [row["isin"] for row in pack["capital_gains"]["schedule"]] == [NEW, NEW]
    (note,) = [note for note in pack["notes"] if said in note]
    assert note == (
        f"PROBE LTD had the ISIN {OLD} until its split of 6 Oct 2026 and has {NEW} since. This "
        f"paper lists all its sales under {NEW}; in Upstox's own report the sales before that day "
        f"are under {OLD}."
    )


# ---- the pure part -----------------------------------------------------------------------------
def test_a_day_says_which_isin_a_share_goes_by():
    joined = joins.Joined([(OLD, NEW, 20250701), (NEW, NEXT, 20261020)])  # two splits
    assert [joined.name(isin) for isin in (OLD, NEW, NEXT, OTHER, None)] == [
        NEXT, NEXT, NEXT, OTHER, None,
    ]  # fmt: skip
    assert joined.on(OLD, 20250630) == joined.on(NEW, 20261019) == NEXT
    # From the split on, units still under the old ISIN are not the new ones.
    assert (joined.on(OLD, 20250701), joined.on(NEW, 20261020)) == (OLD, NEW)
    assert joined.had(OLD, 20250630) and not joined.had(OLD, 20250701)
    assert not joined.had(NEW, 20250630) and joined.had(NEW, 20250701)
    assert not joined.had(NEW, 20261020) and joined.had(NEXT, 20261020) and joined.had(OTHER, 1)
    loop = joins.Joined([(OLD, NEW, 20250701), (NEW, OLD, 20261020)])
    assert loop.name(OLD) == NEW and loop.on(OLD, 20250101) in (OLD, NEW)  # it ends
    assert not joins.NONE and joins.NONE.on(OLD, 1) == OLD


def test_two_isins_are_alike_only_for_one_companys_equity_shares():
    assert joins.alike(OLD, NEW)
    for old, new in ((OLD, OLD), (OLD, OTHER), (OLD, "INE000C07020"), ("INF204KB14I2", OLD),
                     (None, NEW), (OLD, "")):  # fmt: skip
        assert not joins.alike(old, new)


def test_nothing_is_read_or_changed_where_nothing_was_joined():
    """The usual store has no join: one short read, and every reader gets the ISIN it gave."""
    asked = []
    tx = SimpleNamespace(rows=lambda table, **kw: asked.append(table) or [])
    assert joins.read(tx) is joins.NONE and joins.same(tx) == {}
    assert asked == ["isin_join", "isin_join"]


# ---- step 8 of the schema ----------------------------------------------------------------------
def test_step_eight_adds_one_table_and_touches_no_row_and_runs_twice(tmp_path, capsys):
    path = tmp_path / "s" / DB_FILENAME
    made = PortfolioStore(path, now=NOW)

    def put(tx):
        tx.insert("asset", {"kind": "listed", "name": "Alpha", "isin": NEW,
                            "asset_class": "equity"}, NOW)  # fmt: skip
        tx.insert("tax_fmv", {"isin": OLD, "fmv_u": 1, "source": "owner"}, NOW)
        tx.ca_event_put({"isin": OLD, "kind": "split", "ex_day": EX, "amount_u": None,
                         "ratio_num": 1, "ratio_den": 5, "details": [], "raw_hash": "h"}, NOW)  # fmt: skip

    made.write(OWNER, put)
    made.close()
    store_module.stop()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE isin_join")
        conn.execute("PRAGMA user_version = 7")
    before = snapshot(path)
    said = status(path, capsys)
    assert f"version: file 7, code {migrations.LATEST}" in said and "pending: [8" in said
    assert "isin_join" not in tables(path) and snapshot(path) == before  # --status wrote nothing
    opened = PortfolioStore(path, now=NOW)
    assert opened.applied[0] == 8
    row = {"old_isin": OLD, "new_isin": NEW, "event_id": 1, "state": "joined"}
    opened.write(OWNER, lambda tx: tx.insert("isin_join", row, NOW, "j-1"))
    opened.close()
    store_module.stop()
    kept = rows(path, "SELECT * FROM isin_join")
    rows(path, "PRAGMA user_version = 7")  # asked to run again on the same file
    PortfolioStore(path, now=NOW + 5).close()
    assert rows(path, "SELECT * FROM isin_join") == kept and len(kept) == 1
    assert snapshot(path, before) == before
    assert {"principal", "id", "version", "created_at"} <= set(columns(path, "isin_join"))
    with sqlite3.connect(path) as conn:  # the schema knows no other answer, and one per old ISIN
        for sql in ("UPDATE isin_join SET state = 'maybe'",
                    "INSERT INTO isin_join (principal, old_isin, new_isin, event_id, state, "
                    f"created_at, updated_at) SELECT principal, old_isin, '{NEXT}', 1, 'left', 1, "
                    "1 FROM isin_join"):  # fmt: skip
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)
