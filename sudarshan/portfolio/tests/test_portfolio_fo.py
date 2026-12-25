"""M7.20 (v0.26.0): futures and options in the owner's own tabs, through the sealed API.

The prices are a table in the test (no feed), the list of contracts is a table too, and every
figure is worked out by hand beside it. Nothing here reaches a broker or leaves the machine.
"""

from __future__ import annotations

import asyncio
import dataclasses
import sqlite3

import pytest
from portfolio_fakes import FakeResolver
from test_portfolio_eod import ist, trade
from test_portfolio_eod import make as make  # noqa: F401  (the closing record's rig)
from test_portfolio_import_ops import NOW, OWNER, scenario_of
from test_portfolio_migrate_v5 import columns, rows, snapshot, status, tables
from test_portfolio_prices import Rig as PriceRig
from test_portfolio_prices import feed as feed  # noqa: F401  (the fake feed)
from test_portfolio_tab_ops import clean
from test_portfolio_tax_adapter import NOW as TAX_NOW
from test_portfolio_tax_ops import call as tax
from test_portfolio_tax_ops import ctx as ctx  # noqa: F401  (a store with Upstox's year)

from sudarshan.portfolio import eod, fo, migrations
from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.core import kinds
from sudarshan.portfolio.core.days import MS_PER_DAY
from sudarshan.portfolio.resolver import FoListing
from sudarshan.portfolio.store import DB_FILENAME, PortfolioStore
from sudarshan.portfolio.views import Prices

TODAY = 20261026  # the rig's day, a Monday, 13:03
P, U = 10_000, 1_000_000
CALL = {"exchange": "NFO", "underlying": "NIFTY", "expiry": 20261029, "strike_u": 24_000 * P,
        "option_type": "CE"}  # fmt: skip
FUTURE = {"exchange": "NFO", "underlying": "RELIANCE", "expiry": 20261029, "option_type": "FUT"}
CALL_SYMBOL, FUTURE_SYMBOL = "NIFTY29OCT2624000CE", "RELIANCE29OCT26FUT"


@pytest.fixture(autouse=True)
def _stop():
    yield
    store_module.stop()


class Contracts(FakeResolver):
    """Today's list of contracts: two of them."""

    def contracts(self, wanted):
        if self.down:
            from sudarshan.portfolio.resolver import ResolverUnavailable

            raise ResolverUnavailable
        listed = {
            ("NFO", CALL_SYMBOL): FoListing(CALL_SYMBOL, "NFO", "NSE_FO|1", 65),
            ("NFO", FUTURE_SYMBOL): FoListing(FUTURE_SYMBOL, "NFO", "NSE_FO|2", 500),
        }
        return {pair: listed[pair] for pair in wanted if pair in listed}


class Table(Prices):
    """Prices by instrument key, in rupees, of the day asked."""

    def __init__(self, table):
        self.table = table

    def now(self, tx, asset, today):
        rupees = self.table.get(asset.get("instrument_key")) if asset["kind"] == "listed" else None
        if rupees is None:
            return super().now(tx, asset, today)
        return {"price_u": round(rupees * P), "prev_close_u": None, "day": today, "at": NOW,
                "source": "feed", "basis": "last", "late": False}  # fmt: skip


def ready(rig, prices=None):
    rig.svc.resolver = Contracts()
    rig.svc.prices = Table(prices or {})
    return rig


def entry(rig, side, lots, rupees, day, **more):
    return {"side": side, "lots": lots, "price_u": round(rupees * P), "trade_date": day,
            "account_id": rig.account["id"], **more}  # fmt: skip


async def add(rig, contract, side, lots, rupees, day, request, tab=None, **more):
    kept = await rig.call(
        "fo_add", id=(tab or rig.tab)["id"], request_id=request, contract=contract,
        entry=entry(rig, side, lots, rupees, day, **more),
    )  # fmt: skip
    return kept["data"] if kept["status"] == "success" else clean(kept)


async def book_of(rig, tab=None):
    return (await rig.call("fo_get", id=(tab or rig.tab)["id"]))["data"]


# ---- long and short, first in first out ------------------------------------------------------------
@scenario_of
async def test_a_long_call_and_a_short_future_with_what_is_open_and_what_is_booked(rig):
    """2 lots of 65 bought at 120, one sold at 150: 65 x 30 = 1,950 booked. The other, bought for
    7,800, is worth 65 x 135.50 = 8,807.50: 1,007.50 up. A lot of 500 sold at 1,500 and now at
    1,480 is 10,000 up."""
    ready(rig, {"NSE_FO|1": 135.5, "NSE_FO|2": 1480})
    await add(rig, CALL, "BUY", 2, 120, 20261020, "r-1", charges_paise=4_000)
    await add(rig, CALL, "SELL", 1, 150, 20261021, "r-2", charges_paise=2_500)
    data = await add(rig, FUTURE, "SELL", 1, 1500, 20261022, "r-3", note="hedge")
    assert [(c["symbol"], c["name"], c["lot_size"], c["listed"]) for c in data["contracts"]] == [
        (CALL_SYMBOL, "NIFTY 29 Oct 2026 24,000 CE", 65, True),
        (FUTURE_SYMBOL, "RELIANCE 29 Oct 2026 FUT", 500, True),
    ]
    call, short = data["positions"]
    assert (call["side"], call["lots"], call["qty_u"]) == ("long", 1, 65 * U)
    assert (call["avg_price_u"], call["opened_paise"], call["pnl_paise"]) == (
        120 * P, 780_000, 100_750,
    )  # fmt: skip
    assert (short["side"], short["qty_u"], short["avg_price_u"]) == ("short", 500 * U, 1500 * P)
    assert short["pnl_paise"] == 1_000_000 and short["state"] == call["state"] == "open"
    assert data["pnl_paise"] == 1_100_750 and data["unpriced"] == data["to_settle"] == 0
    assert data["booked_paise"] == 195_000 and data["charges_paise"] == 6_500
    (closed,) = data["closed"]
    assert (closed["pnl_paise"], closed["qty_u"], closed["last_day"]) == (195_000, 65 * U, 20261021)
    assert [(e["side"], e["lots"], e["note"]) for e in data["entries"]] == [
        ("SELL", 1, "hedge"), ("SELL", 1, None), ("BUY", 2, None),
    ]  # fmt: skip
    # Selling past what is held turns the position round: 65 closes, 130 opens short.
    data = await add(rig, CALL, "SELL", 3, 140, 20261023, "r-4")
    turned = data["positions"][0]
    assert (turned["side"], turned["lots"], turned["avg_price_u"]) == ("short", 2, 140 * P)
    assert data["booked_paise"] == 195_000 + 65 * 2_000  # and 65 x 20 on the lot held


@scenario_of
async def test_a_price_nobody_knows_is_said_and_never_a_zero(rig):
    ready(rig, {"NSE_FO|2": 1480})
    data = await add(rig, CALL, "BUY", 1, 120, 20261020, "r-1")
    (one,) = data["positions"]
    assert one["pnl_paise"] is None and one["price"]["price_u"] is None
    assert one["fresh"] == {"state": "old", "words": "No price yet"}
    assert data["pnl_paise"] is None and data["unpriced"] == 1 and data["booked_paise"] is None
    data = await add(rig, FUTURE, "BUY", 1, 1500, 20261020, "r-2")
    assert data["pnl_paise"] == -1_000_000 and data["unpriced"] == 1  # the one that is known
    empty = await book_of(rig, rig.book.tab_create(OWNER, "t-9", "Empty", "stocks", now=NOW))
    assert (empty["positions"], empty["pnl_paise"], empty["booked_paise"]) == ([], None, None)


# ---- the settlement --------------------------------------------------------------------------------
@scenario_of
async def test_an_expired_contract_waits_for_the_settlement_the_owner_confirms(rig):
    ready(rig, {"NSE_FO|1": 135.5})
    other = rig.book.tab_create(OWNER, "t-2", "Second", "stocks", now=NOW)
    data = await add(rig, CALL, "BUY", 1, 120, 20261020, "r-1")
    await add(rig, CALL, "SELL", 1, 100, 20261020, "r-2", tab=other)
    contract = data["contracts"][0]
    early = clean(await rig.call("fo_settle", id=contract["id"], version=1, price_u=0))
    assert early["code"] == "refused" and early["message"] == (
        "NIFTY 29 Oct 2026 24,000 CE still trades. Its settlement can be entered once trading on "
        "29 Oct 2026 has ended."
    )
    rig.now = NOW + 3 * MS_PER_DAY  # 29 Oct, 13:03: it still trades
    assert (await book_of(rig))["positions"][0]["state"] == "open"
    rig.now += 3 * 3_600_000  # 16:03
    data = await book_of(rig)
    (waits,) = data["positions"]
    assert waits["state"] == "to_settle" and data["to_settle"] == 1 and data["unpriced"] == 0
    assert waits["pnl_paise"] is None and data["pnl_paise"] is None and data["closed"] == []
    assert waits["suggested_u"] == 1_355_000  # its last price that day, to check
    rig.now += 5 * MS_PER_DAY
    assert (await book_of(rig))["positions"][0]["suggested_u"] is None  # not a price of that day

    for price, said in ((-1, "settlement price"), ("0", "settlement price"), (True, "settlement")):
        bad = clean(await rig.call("fo_settle", id=contract["id"], version=1, price_u=price))
        assert bad["code"] == "bad_request" and said in bad["message"], price
    assert clean(await rig.call("fo_settle", id=contract["id"], version=1))["code"] == "bad_request"
    # Review rv-money 4: the index's own level typed for the worth of the 24,000 call (it was
    # kept, and the buyer of one lot had gained 15.5 lakh). Half the strike is the last accepted.
    for level in (24_150 * P, 12_000 * P + 1):
        far = clean(await rig.call("fo_settle", id=contract["id"], version=1, price_u=level))
        assert far["code"] == "bad_request", level
    assert far["message"] == (
        "12,000.0001 is more than half of this option's strike of 24,000, which looks like the "
        "price of the index or share. Enter what one unit of NIFTY 29 Oct 2026 24,000 CE itself "
        "was worth at expiry: for a call, how far the index or share settled above 24,000; for "
        "a put, how far below; 0 if it expired worthless."
    )
    kept = (await rig.call("fo_settle", id=contract["id"], version=1, price_u=0))["data"]
    assert kept["settle_price_u"] == 0 and kept["settled_at"] == rig.now and kept["version"] == 2
    # Worthless: the buyer lost 65 x 120, and in the other tab the seller kept 65 x 100.
    mine, theirs = await book_of(rig), await book_of(rig, other)
    assert mine["positions"] == theirs["positions"] == [] and mine["to_settle"] == 0
    assert (mine["booked_paise"], theirs["booked_paise"]) == (-780_000, 650_000)
    assert mine["closed"][0]["last_day"] == 20261029
    stale = clean(await rig.call("fo_settle", id=contract["id"], version=1, price_u=5 * P))
    assert stale["code"] == "version_conflict"
    back = (await rig.call("fo_settle", id=contract["id"], version=2, price_u=None))["data"]
    assert back["settle_price_u"] is None and back["settled_at"] is None
    assert (await book_of(rig))["to_settle"] == 1
    half = await rig.call("fo_settle", id=contract["id"], version=3, price_u=12_000 * P)
    assert half["data"]["settle_price_u"] == 12_000 * P  # the index half as far again above


@scenario_of
async def test_a_future_settles_at_a_price_and_never_at_nothing(rig):
    ready(rig)
    data = await add(rig, FUTURE, "BUY", 1, 1500, 20261020, "r-1")
    contract = data["contracts"][0]["id"]
    rig.now = NOW + 4 * MS_PER_DAY
    zero = clean(await rig.call("fo_settle", id=contract, version=1, price_u=0))
    assert zero["message"] == "A future settles at the price of its index or share, never at 0."
    await rig.call("fo_settle", id=contract, version=1, price_u=1520 * P)
    assert (await book_of(rig))["booked_paise"] == 1_000_000  # 500 x 20


# ---- a contract no longer listed, or not readable just now -------------------------------------------
@scenario_of
async def test_an_old_contract_needs_the_lot_size_of_the_contract_note(rig):
    ready(rig)
    old = {**CALL, "expiry": 20250327}
    asked = await add(rig, old, "BUY", 1, 120, 20250320, "r-1")
    assert asked["code"] == "bad_request" and "lot size from your contract note" in asked["message"]
    data = await add(rig, {**old, "lot_size": 75}, "BUY", 1, 120, 20250320, "r-1")
    (contract,) = data["contracts"]
    assert (contract["symbol"], contract["lot_size"], contract["listed"]) == (
        "NIFTY27MAR2524000CE", 75, False,
    )  # fmt: skip
    assert data["positions"][0]["state"] == "to_settle"
    differs = await add(rig, {**old, "lot_size": 50}, "SELL", 1, 130, 20250321, "r-2")
    assert differs["code"] == "refused" and "with a lot of 75" in differs["message"]


@scenario_of
async def test_a_contract_entered_while_the_list_was_away_is_priced_from_the_next_read(rig):
    ready(rig, {"NSE_FO|1": 130})
    rig.svc.resolver.down = True
    data = await add(rig, {**CALL, "lot_size": 65}, "BUY", 1, 120, 20261020, "r-1")
    assert data["contracts"][0]["listed"] is False and data["unpriced"] == 1
    rig.svc.resolver.down = False
    data = await book_of(rig)
    assert data["contracts"][0]["listed"] is True and data["contracts"][0]["version"] == 1
    assert data["positions"][0]["pnl_paise"] == 65_000


# ---- what is refused, in the owner's words ---------------------------------------------------------
@scenario_of
async def test_every_field_is_checked_and_nothing_is_written(rig):
    ready(rig)
    upstox = next(a for a in rig.book.accounts(OWNER) if a["system"])["id"]
    for contract, more, said in (
        ({**CALL, "exchange": "MCX"}, {}, "Commodity and currency contracts cannot be entered"),
        ({**CALL, "underlying": "NIFTY 50"}, {}, "for example NIFTY or RELIANCE"),
        ({**CALL, "expiry": 20261131}, {}, "expiry date"),
        ({**CALL, "option_type": "XX"}, {}, "a future, a call or a put"),
        ({**CALL, "strike_u": 0}, {}, "strike price"),
        ({**CALL, "lot_size": 0}, {}, "lot size as a whole number"),
        (CALL, {"side": "LONG"}, "bought or sold"),
        (CALL, {"lots": 0}, "from 1 to 10,000"),
        (CALL, {"lots": 1.5}, "from 1 to 10,000"),
        (CALL, {"trade_date": 20261027}, "after today"),
        (CALL, {"price_u": 0}, "price of one unit"),
        (CALL, {"charges_paise": -1}, "charges"),
        (CALL, {"account_id": 999}, "the account the trade was made in"),
        (CALL, {"account_id": upstox}, "read from Upstox itself"),
        ({**CALL, "expiry": 20261001, "lot_size": 65}, {}, "had expired by then"),
    ):
        got = clean(await rig.call(
            "fo_add", id=rig.tab["id"], request_id="r-x", contract=contract,
            entry={**entry(rig, "BUY", 1, 120, 20261020), **more},
        ))  # fmt: skip
        assert got["code"] in ("bad_request", "refused") and said in got["message"], (
            contract,
            more,
        )
    assert (await book_of(rig))["contracts"] == []  # a refused entry leaves no contract behind
    upstox_tab = next(t for t in rig.book.tabs(OWNER) if t["system"])
    got = clean(await rig.call("fo_get", id=upstox_tab["id"]))
    assert got["code"] == "refused" and "shows its own positions" in got["message"]
    assert clean(await rig.call("fo_get", id=999))["code"] == "not_found"


@scenario_of
async def test_an_entry_is_saved_once_changed_from_its_version_and_deleted(rig):
    ready(rig)
    await add(rig, CALL, "BUY", 1, 120, 20261020, "r-1")
    data = await add(rig, CALL, "BUY", 1, 120, 20261020, "r-1")  # the same request again
    (kept,) = data["entries"]
    changed = (await rig.call("fo_change", id=kept["id"], version=1,
                              entry=entry(rig, "SELL", 3, 118.25, 20261021)))["data"]  # fmt: skip
    (now,) = changed["entries"]
    assert (now["side"], now["lots"], now["price_u"], now["version"]) == ("SELL", 3, 1_182_500, 2)
    assert changed["positions"][0]["side"] == "short"
    for op, more in (("fo_change", {"entry": entry(rig, "BUY", 1, 1, TODAY)}), ("fo_delete", {})):
        stale = clean(await rig.call(op, id=kept["id"], version=1, **more))
        assert stale["code"] == "version_conflict", op
    gone = (await rig.call("fo_delete", id=kept["id"], version=2))["data"]
    # The contract goes with its last entry, so a wrong lot size can be entered again.
    assert gone["entries"] == gone["contracts"] == []
    assert clean(await rig.call("fo_delete", id=kept["id"], version=3))["code"] == "not_found"
    rig.book.tab_update(OWNER, rig.tab["id"], rig.version(), {"archived": True}, now=NOW)
    shut = await add(rig, CALL, "BUY", 1, 120, 20261020, "r-2")
    assert shut["code"] == "refused" and "archived" in shut["message"]


# ---- a class of its own ------------------------------------------------------------------------------
@scenario_of
async def test_nothing_of_it_reaches_the_figures_of_the_holdings(rig):
    rig.svc.settings = dataclasses.replace(rig.svc.settings, insights=True)
    ready(rig, {"NSE_FO|1": 135.5})
    gold = rig.book.asset_create(OWNER, "g-1", "manual", now=NOW, name="Gold", asset_class="gold",
                                 first_value={"day": 20261020, "price_u": 6_000 * P})  # fmt: skip
    buy = {"kind": "BUY", "trade_date": 20261020, "account_id": rig.account["id"],
           "asset_id": gold["id"], "qty_u": U, "amount_paise": 600_000}  # fmt: skip
    rig.book.activity_create(OWNER, rig.tab["id"], rig.version(), buy, "b-1", now=NOW)

    async def figures():
        asked = (("tab_get", {"id": rig.tab["id"]}), ("summary", {}), ("risk", {}),
                 ("performance", {"id": rig.tab["id"]}),
                 ("activities_list", {"id": rig.tab["id"]}))  # fmt: skip
        return [(await rig.call(name, **args))["data"] for name, args in asked]

    before = await figures()
    await add(rig, CALL, "BUY", 5, 120, 20261020, "r-1")
    await add(rig, FUTURE, "SELL", 2, 1500, 20261020, "r-2")
    assert await figures() == before


def test_none_of_it_is_for_a_family_member():
    names = {"fo_get", "fo_add", "fo_change", "fo_delete", "fo_settle"}
    assert names <= set(kinds.OP_NAMES)
    assert not names & {*kinds.FAMILY_OPS, *kinds.JOURNAL_OPS, *kinds.SCREENER_OPS}


@scenario_of
async def test_a_deleted_tab_takes_its_contracts_with_it(rig):
    ready(rig)
    other = rig.book.tab_create(OWNER, "t-2", "Second", "stocks", now=NOW)
    await add(rig, CALL, "BUY", 1, 120, 20261020, "r-1", tab=other)
    await add(rig, FUTURE, "BUY", 1, 1500, 20261020, "r-2", tab=other)
    await add(rig, CALL, "BUY", 1, 120, 20261020, "r-3")
    shelved = rig.book.tab_update(OWNER, other["id"], other["version"], {"archived": True}, now=NOW)
    rig.book.tab_delete(OWNER, other["id"], shelved["version"], "Second", now=NOW)
    left = rig.svc.store.read(OWNER, lambda tx: (tx.rows("fo_entry"), tx.rows("fo_contract")))
    assert len(left[0]) == 1 and [c["symbol"] for c in left[1]] == [CALL_SYMBOL]


def test_every_sentence_is_a_trader_s():
    from test_portfolio_contract import _A_STATUS_CODE, _FORBIDDEN_WORDS

    for sentence in (*fo.WORDS.values(), fo.waiting_words(["A", "B"])):
        assert sentence.isascii() and not _FORBIDDEN_WORDS.search(sentence), sentence
        assert not _A_STATUS_CODE.search(sentence), sentence


# ---- step 7 of the schema ----------------------------------------------------------------------------
def at_step_six(tmp_path):
    """A store as step 6 left it, with rows of the owner's in it."""
    path = tmp_path / "s" / DB_FILENAME
    made = PortfolioStore(path, now=NOW)

    def put(tx):
        account = tx.insert("account", {"member_id": 1, "name": "Demat", "kind": "demat"}, NOW)
        tab = tx.insert("tab", {"name": "T", "kind": "stocks", "icon": "chart", "colour": "brand"},
                        NOW)  # fmt: skip
        asset = tx.insert("asset", {"kind": "listed", "name": "Alpha", "isin": "INE000A01010",
                                    "asset_class": "equity"}, NOW)  # fmt: skip
        tx.insert("activity", {"tab_id": tab["id"], "seq": 1, "kind": "BUY", "qty_u": U,
                               "trade_date": 20260505, "account_id": account["id"],
                               "asset_id": asset["id"], "amount_paise": 1}, NOW)  # fmt: skip
        tx.insert("tax_etf", {"isin": "INF204KB14I2", "treat": "equity_etf"}, NOW)

    made.write(OWNER, put)
    made.close()
    store_module.stop()
    with sqlite3.connect(path) as conn:
        for sql in ("DROP TABLE fo_entry", "DROP TABLE fo_contract", "PRAGMA user_version = 6"):
            conn.execute(sql)
    return path


def test_step_seven_adds_two_tables_and_touches_no_row_and_runs_twice(tmp_path, capsys):
    path = at_step_six(tmp_path)
    before = snapshot(path)
    said = status(path, capsys)
    assert f"version: file 6, code {migrations.LATEST}" in said and "pending: [7" in said
    assert "fo_entry" not in tables(path) and snapshot(path) == before  # --status wrote nothing
    opened = PortfolioStore(path, now=NOW)
    assert opened.applied[0] == 7
    account = opened.read(OWNER, lambda tx: tx.rows("account", "id", kind="demat")[0])
    wanted = fo.contract_of({**CALL, "lot_size": 65})
    given = {"side": "BUY", "lots": 1, "price_u": 120 * P, "trade_date": 20261020,
             "account_id": account["id"]}  # fmt: skip
    tab = opened.read(OWNER, lambda tx: tx.rows("tab", "id", kind="stocks")[0]["id"])
    opened.write(OWNER, lambda tx: fo.add(tx, tab, "r-1", wanted, given, None, NOW))
    opened.close()
    store_module.stop()
    kept = [rows(path, f"SELECT * FROM {name}") for name in ("fo_contract", "fo_entry")]
    rows(path, "PRAGMA user_version = 6")  # asked to run again on the same file
    PortfolioStore(path, now=NOW + 5).close()
    assert [rows(path, f"SELECT * FROM {n}") for n in ("fo_contract", "fo_entry")] == kept
    assert [len(found) for found in kept] == [1, 1] and snapshot(path, before) == before
    for name in ("fo_contract", "fo_entry"):
        assert {"principal", "id", "version", "created_at"} <= set(columns(path, name))
    with sqlite3.connect(path) as conn:  # the schema itself knows no other exchange, kind or side
        for sql in ("UPDATE fo_contract SET exchange = 'MCX'",
                    "UPDATE fo_contract SET option_type = 'XX'",
                    "UPDATE fo_entry SET side = 'LONG'"):  # fmt: skip
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)
    store_module.stop()


# ---- the prices: the feed's claims and the day's closing record ------------------------------------------
def test_the_feed_follows_the_open_contracts_and_a_read_keeps_them(tmp_path, feed):
    """The claims job adds them; the claim a read makes used to drop whatever the job had added
    beside the owner's assets, until its next turn."""
    rig = PriceRig(tmp_path, feed)
    tcs = rig.share()
    store = rig.store
    me = rig.book.members(OWNER)[0]["id"]
    account = rig.book.account_create(OWNER, "a-9", me, "Demat", "demat", now=NOW)
    tab = rig.book.tab_create(OWNER, "t-9", "T", "stocks", now=NOW)
    for n, expiry in enumerate((20261029, 20261001)):  # one open, one expired before today
        wanted = fo.contract_of({**CALL, "expiry": expiry})
        listing = FoListing(wanted["symbol"], "NFO", f"NSE_FO|{n}", 65)
        given = {"side": "BUY", "lots": 1, "price_u": P, "trade_date": 20260930,
                 "account_id": account["id"]}  # fmt: skip
        store.write(
            OWNER, lambda tx, n=n, w=wanted, li=listing, g=given: fo.add(
                tx, tab["id"], f"r-{n}", w, g, li, NOW)
        )  # fmt: skip

    class Reader:
        def held_keys(self):
            return ["NSE_EQ|INE000Z01011"]

    async def go():
        assert await rig.pb.follow(store, NOW, Reader())
        first = set(feed.claims["sudarshan-portfolio"])
        await rig.pb.warm(store, NOW)
        await rig.pb.aclose()
        return first, set(feed.claims["sudarshan-portfolio"])

    first, after = asyncio.run(go())
    assert {tcs["instrument_key"], "NSE_FO|0", "NSE_EQ|INE000Z01011"} <= first
    assert "NSE_FO|1" not in first and after == first


def test_the_closing_record_keeps_a_contract_s_last_price_for_when_no_tick_comes(make):
    rig = make()
    trade(rig)
    me = rig.book.members(OWNER)[0]["id"]
    account = rig.book.account_create(OWNER, "a-9", me, "Demat", "demat", now=NOW)
    tab = rig.book.tab_create(OWNER, "t-9", "T", "stocks", now=NOW)
    given = {"side": "BUY", "lots": 1, "price_u": 120 * P, "trade_date": 20261020,
             "account_id": account["id"]}  # fmt: skip
    listing = FoListing(CALL_SYMBOL, "NFO", "NSE_FO|1", 65)
    rig.svc.store.write(OWNER, lambda tx: fo.add(tx, tab["id"], "r-1", fo.contract_of(CALL), given,
                                                 listing, NOW))  # fmt: skip
    rig.tick("NSE_FO|1", 135.5, ist(26, 15, 29, 50))
    assert rig.run(eod.eod_step, ist(26, 15, 55)) == "ok"
    (kept,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("fo_contract", "id"))
    assert (kept["close_price_u"], kept["close_day"], kept["version"]) == (1_355_000, 20261026, 1)
    # Next morning, before any tick, the position stands at that price and says from when.
    book = rig.svc.store.read(OWNER, lambda tx: fo.book(tx, tab["id"], Prices(), ist(27, 8)))
    (one,) = book["positions"]
    assert one["pnl_paise"] == 100_750 and one["price"]["day"] == 20261026
    assert one["fresh"] == {"state": "old", "words": "Price of 26 Oct; no newer price yet."}


# ---- the tax paper --------------------------------------------------------------------------------------
def test_the_paper_counts_it_as_business_income_and_waits_for_a_settlement(ctx):
    """Upstox's own year: two option trades that booked 1,625 and -2,437.50 before charges. In a
    tab: a call bought at 120 and sold at 150 (+1,950, charges 65), and a put bought at 40 that
    expired on 3 Nov and is not settled: unknown, never taken as worthless."""
    before = tax(ctx, "tax_get")
    account, tab = tab_with_account(ctx.store)
    own_trade(ctx.store, tab, account, CALL_OCT, "BUY", 120, 20261020, "r-1", 4_000)
    own_trade(ctx.store, tab, account, CALL_OCT, "SELL", 150, 20261021, "r-2", 2_500)
    own_trade(ctx.store, tab, account, PUT_NOV, "BUY", 40, 20261022, "r-3", 0)
    pack = tax(ctx, "tax_get")
    was, now = before["business"]["non_speculative"], pack["business"]["non_speculative"]
    assert now["gross_paise"] - was["gross_paise"] == 195_000
    assert now["charges_paise"] - was["charges_paise"] == 6_500
    assert now["net_paise"] - was["net_paise"] == 188_500
    assert pack["business"]["assumed_zero_count"] == before["business"]["assumed_zero_count"] == 0
    (waits,) = pack["business"]["unknown_settlement"]
    assert waits[2] == ["NFO", "NIFTY03NOV2623000PE", 20261103, 23_000 * P, "PE"]
    assert "1 contract was open past expiry with no settlement price." in " ".join(pack["notes"])
    assert (
        "1 F&O contract has expired in your own portfolios with no settlement confirmed: NIFTY 3 "
        "Nov 2026 23,000 PE. Open F&O on that portfolio and enter the settlement; until then it "
        "is in no figure."
    ) in pack["inputs"]["missing"]
    # Not a capital gain, and not a difference from Upstox's own report.
    assert pack["capital_gains"] == before["capital_gains"]
    assert pack["business"]["differs"] == before["business"]["differs"] == []

    contract = ctx.store.read(OWNER, lambda tx: tx.rows("fo_contract", "id"))[1]
    ctx.store.write(OWNER, lambda tx: fo.settle(tx, contract["id"], 1, 0, TAX_NOW))
    pack = tax(ctx, "tax_get")
    # Worthless, as he confirmed: 65 x 40 = 2,600 lost.
    after = pack["business"]["non_speculative"]["gross_paise"]
    assert after - was["gross_paise"] == 195_000 - 260_000
    assert pack["business"]["unknown_settlement"] == []
    assert not [line for line in pack["inputs"]["missing"] if "settlement" in line]
    # The tab and the paper say one figure.
    book = ctx.store.read(OWNER, lambda tx: fo.book(tx, tab, Prices(), TAX_NOW))
    assert book["booked_paise"] == -65_000 and book["charges_paise"] == 6_500


def test_an_account_that_is_not_counted_for_tax_leaves_its_f_and_o_out(ctx):
    before = tax(ctx, "tax_get")
    account, tab = tab_with_account(ctx.store, tax_mode="none")
    own_trade(ctx.store, tab, account, CALL_OCT, "BUY", 120, 20261020, "r-1", 4_000)
    own_trade(ctx.store, tab, account, PUT_NOV, "SELL", 40, 20261022, "r-2", 0)
    assert tax(ctx, "tax_get") == before


CALL_OCT = {**CALL, "lot_size": 65}
PUT_NOV = {**CALL, "expiry": 20261103, "strike_u": 23_000 * P, "option_type": "PE", "lot_size": 65}


def tab_with_account(store, **more) -> tuple[int, int]:
    def put(tx):
        row = {"member_id": 1, "name": "Demat", "kind": "demat", **more}
        tab = {"name": "T", "kind": "stocks", "icon": "chart", "colour": "brand"}
        return tx.insert("account", row, TAX_NOW)["id"], tx.insert("tab", tab, TAX_NOW)["id"]

    return store.write(OWNER, put)


def own_trade(store, tab, account, contract, side, rupees, day, request, charges) -> None:
    given = {"side": side, "lots": 1, "price_u": rupees * P, "trade_date": day,
             "account_id": account, "charges_paise": charges}  # fmt: skip
    wanted = fo.contract_of(contract)
    store.write(OWNER, lambda tx: fo.add(tx, tab, request, wanted, given, None, TAX_NOW))
