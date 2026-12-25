"""Equity ETFs in the tax paper, by the owner's tag (v0.26.0, M7.27; ``etfs.py``).

Upstox's history sells units bought in January 2024 (its P&L pair says so). Without a tag the sale is
listed with its value and in no figure; tagged "Equity ETF (taxed like shares)" it takes a share's
rules, the paper says how many holdings were counted that way for the CA to confirm, and the CSV
marks each sale. A gold, silver, liquid, bond or overseas ETF is never offered the tag and is refused
if asked. Every figure is worked by hand beside it. Synthetic data only.
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest
from test_portfolio_migrate_v5 import OWNED, columns, rows, snapshot, status, tables
from test_portfolio_tax_adapter import EQ_SALE, ISIN, NOW, PAIRS, TRADES, U, cache
from test_portfolio_tax_files import table
from test_portfolio_tax_ops import call, refused
from test_portfolio_tax_ops import ctx as ctx  # noqa: F401  (the store fixture)

from sudarshan.portfolio import etfs, migrations, upstox_views
from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.core import kinds
from sudarshan.portfolio.resolver import Listing
from sudarshan.portfolio.store import DB_FILENAME, PortfolioStore, Scope
from sudarshan.tax import words

OWNER = Scope.owner()
NIFTY, GOLD, BANK = "INF204KB14I2", "INF204KB17I5", "INF204KB15I9"


@pytest.fixture(autouse=True)
def _stop():
    yield
    store_module.stop()


def sale(isin, name, symbol, trade_id="50020", qty=1000, price=280.0):
    return {**EQ_SALE, "isin": isin, "trade_id": trade_id, "scrip_name": name, "symbol": symbol,
            "quantity": qty, "price": price, "amount": qty * price}  # fmt: skip


def pair(isin, name, qty=1000, bought=200.0, sold=280.0):
    return {**PAIRS["EQ"][0], "isin": isin, "scrip_name": name, "quantity": qty,
            "buy_average": bought, "buy_amount": qty * bought, "sell_average": sold,
            "sell_amount": qty * sold}  # fmt: skip


@pytest.fixture
def paper(ctx, monkeypatch):
    """The year's history with 1,000 units of a NIFTY ETF and 100 of a gold ETF sold too."""
    monkeypatch.setitem(TRADES, "EQ", [
        EQ_SALE, sale(NIFTY, "NIP IND ETF NIFTY BEES", "NIFTYBEES"),
        sale(GOLD, "NIP IND ETF GOLD BEES", "GOLDBEES", "50021", 100, 90.0),
    ])  # fmt: skip
    monkeypatch.setitem(PAIRS, "EQ", [
        PAIRS["EQ"][0], pair(NIFTY, "NIP IND ETF NIFTY BEES"),
        pair(GOLD, "NIP IND ETF GOLD BEES", 100, 50.0, 90.0),
    ])  # fmt: skip
    cache(ctx.store)
    return ctx


def tag(ctx, isin=NIFTY, **more):
    return call(ctx, "tax_input_set", kind="equity_etf", row={"isin": isin}, **more)


def outside(pack) -> dict:
    return {row["instrument"]: row for row in pack["not_computed_sales"]}


# ---- the whole way: offered, tried, tagged, counted, taken back ---------------------------------
def test_an_equity_etf_is_counted_once_the_owner_tags_it_and_not_before(paper):
    before = call(paper, "tax_get")
    row = outside(before)[NIFTY]
    assert (row["amount_paise"], row["etf"], row["why"]) == (
        28_000_000, "offer", words.WHY_NOT["etf_unit"],
    )  # fmt: skip
    assert before["equity_etfs"] == [] and len(before["not_computed_sales"]) == 2
    # The dry run says what the tag would do and writes nothing. 2,80,000 less 2,00,000 is
    # 80,000 long-term, less its part of the year's charges without STT: 1,400 paise shared by
    # sale value over 26,000 and 2,80,000 after the gold ETF's part is left out.
    tried = tag(paper, dry_run=True)
    assert tried["row"] is None and tried["effect"][-1] == (
        "In FY 2026-27 this changes the number of sales listed and not computed from 2 to 1."
    )
    assert any("long-term gain from" in line for line in tried["effect"])
    assert call(paper, "tax_get") == before

    kept = tag(paper, request_id="t-1")["row"]
    assert (kept["isin"], kept["treat"], kept["version"]) == (NIFTY, "equity_etf", 1)
    pack = call(paper, "tax_get")
    assert set(outside(pack)) == {GOLD}
    sold = {g["isin"]: g for g in pack["capital_gains"]["schedule"]}[NIFTY]
    assert (sold["acquired_day"], sold["cost_paise"], sold["term"], sold["rate_bp"]) == (
        20240110, 20_000_000, "long", 1250,
    )  # fmt: skip
    assert sold["gain_paise"] == 8_000_000 - sold["expenses_paise"] and sold["equity_etf"] is True
    assert pack["equity_etfs"] == [{"isin": NIFTY, "name": "NIP IND ETF NIFTY BEES"}]
    assert (
        "1 holding is counted as an equity ETF, taxed like shares, by your own tag: NIP IND ETF "
        "NIFTY BEES. Your CA should confirm that it is an equity ETF."
    ) in pack["notes"]
    share = next(g for g in pack["capital_gains"]["schedule"] if g["isin"] == ISIN)
    assert share["equity_etf"] is False
    # The journal's Tax pack is the same paper.
    assert call(paper, "tax_pack")["equity_etfs"] == pack["equity_etfs"]

    call(paper, "tax_input_delete", kind="equity_etf", id=kept["id"], version=1)
    assert call(paper, "tax_get") == before


def test_the_csv_marks_each_sale_counted_by_the_tag_and_says_how_many(paper):
    plain = table(call(paper, "tax_csv", schedule="capital_gains"))
    assert "Equity ETF by your own tag" in plain[3]
    assert not [line for line in plain if line and "by your own tag:" in line[0]]
    tag(paper)
    lines = table(call(paper, "tax_csv", schedule="capital_gains"))
    sold = [dict(zip(lines[3], line, strict=True)) for line in lines[4:6]]
    assert {s["ISIN"]: s["Equity ETF by your own tag"] for s in sold} == {ISIN: "", NIFTY: "Yes"}
    said = [line[0] for line in lines if line and "by your own tag:" in line[0]]
    assert said == [words.equity_etfs(["NIP IND ETF NIFTY BEES"])]


def test_gold_and_its_like_are_never_offered_and_a_tag_asked_for_one_is_refused(paper):
    row = outside(call(paper, "tax_get"))[GOLD]
    assert (row["etf"], row["why"]) == (
        "gold",
        "This is a gold ETF by its name or class. It is not taxed like shares, so it is not "
        "counted here: ask your CA.",
    )
    for more in ({"dry_run": True}, {}):
        wrong = refused(paper, "tax_input_set", kind="equity_etf", row={"isin": GOLD}, **more)
        assert (wrong.code, wrong.message) == ("refused", words.etf_not_equity("gold"))
    assert call(paper, "tax_inputs")["etfs"][-1]["not_equity"] == "gold"


def test_what_is_no_etf_or_named_nowhere_is_refused_in_words(paper):
    for isin, said in ((ISIN, etfs.WORDS["not_etf"]), ("INF000Z01019", etfs.WORDS["unknown"])):
        wrong = refused(paper, "tax_input_set", kind="equity_etf", row={"isin": isin})
        assert (wrong.code, wrong.message) == ("refused", said)
    wrong = refused(paper, "tax_input_set", kind="equity_etf", row={"isin": "NIFTYBEES"})
    assert (wrong.code, wrong.field) == ("bad_request", "isin")


def test_one_tag_an_etf_and_the_same_save_sent_again_is_the_same_row(paper):
    first = tag(paper, request_id="t-1")["row"]
    assert tag(paper, request_id="t-1")["row"] == first
    wrong = refused(paper, "tax_input_set", kind="equity_etf", row={"isin": NIFTY})
    assert wrong.message == "This ETF is already tagged as an equity ETF."


def test_the_choice_has_one_wording():
    assert kinds.EQUITY_ETF_LABEL == words.EQUITY_ETF == "Equity ETF (taxed like shares)"


# ---- an ETF the records do not name: today's list of shares, the holdings last read --------------
class Listed:
    """The master contract's answer to a key, for two ISINs the records do not hold."""

    ROWS = {
        f"NSE_EQ|{BANK}": Listing("BANKBEES", "NSE", f"NSE_EQ|{BANK}", "BANK BEES", BANK, 100),
        "NSE_EQ|INF000S01019": Listing("TATSILV", "NSE", "NSE_EQ|INF000S01019", "TATA ETF",
                                       "INF000S01019", 100),
    }  # fmt: skip

    def by_keys(self, keys):
        return {key: self.ROWS[key] for key in keys if key in self.ROWS}


def test_todays_list_of_shares_names_an_etf_no_record_does(paper):
    paper.ensure_resolver = Listed
    assert tag(paper, BANK)["row"]["isin"] == BANK
    wrong = refused(paper, "tax_input_set", kind="equity_etf", row={"isin": "INF000S01019"})
    assert wrong.message == words.etf_not_equity("silver")  # by its symbol


def test_the_inputs_list_every_etf_the_records_know_tagged_first_and_the_five_kinds_last(paper):
    held = [{"isin": BANK, "name": "NIP IND ETF BANK BEES", "symbol": "BANKBEES"},
            {"isin": ISIN, "name": "Reliance", "symbol": "RELIANCE"}]  # fmt: skip
    paper.upstox = SimpleNamespace(_memory={"holdings": SimpleNamespace(data=held)})
    listed = call(paper, "tax_inputs")["etfs"]
    assert [(e["symbol"], e["not_equity"], e["id"]) for e in listed] == [
        ("BANKBEES", None, None), ("NIFTYBEES", None, None), ("GOLDBEES", "gold", None),
    ]  # fmt: skip
    assert listed[2]["words"] == words.etf_not_equity("gold") and listed[0]["words"] is None
    kept = tag(paper)["row"]
    first = call(paper, "tax_inputs")["etfs"][0]
    assert (first["isin"], first["id"], first["version"]) == (NIFTY, kept["id"], 1)


# ---- the owner's own tabs ------------------------------------------------------------------------
def own_tab(ctx, isin=NIFTY, asset_class="equity"):
    """A tab of the owner's own with 10 units bought in May 2026 at 250 and sold in June at 260."""

    def put(tx):
        tab = tx.insert("tab", {"name": "T", "kind": "stocks", "icon": "chart", "colour": "brand"},
                        NOW)  # fmt: skip
        account = tx.insert("account", {"member_id": 1, "name": "Zerodha", "kind": "demat"}, NOW)
        asset = tx.insert("asset", {"kind": "listed", "name": "Nifty Bees", "symbol": "NIFTYBEES",
                                    "isin": isin, "asset_class": asset_class}, NOW)  # fmt: skip
        tx.add_alias(asset["id"], "isin", isin, NOW)
        for n, (kind, day, paise) in enumerate(
            (("BUY", 20260505, 250_000), ("SELL", 20260610, 260_000)), start=1
        ):
            tx.insert("activity", {
                "tab_id": tab["id"], "seq": n, "kind": kind, "trade_date": day,
                "account_id": account["id"], "asset_id": asset["id"], "qty_u": 10 * U,
                "amount_paise": paise,
            }, NOW)  # fmt: skip
        return asset["id"]

    return ctx.store.write(OWNER, put)


def test_one_tag_counts_the_etf_in_the_owners_tabs_and_at_upstox_alike(paper):
    own_tab(paper)
    assert len(call(paper, "tax_get")["not_computed_sales"]) == 3
    tag(paper)
    pack = call(paper, "tax_get")
    assert set(outside(pack)) == {GOLD}
    sold = [g for g in pack["capital_gains"]["schedule"] if g["isin"] == NIFTY]
    assert sorted((g["qty_u"], g["term"]) for g in sold) == [(10 * U, "short"), (1000 * U, "long")]
    assert [e["isin"] for e in pack["equity_etfs"]] == [NIFTY]  # one ETF, two accounts


def test_a_class_that_says_gold_or_bonds_wins_over_the_tag(paper):
    """The owner classed the holding as bonds in his own list after tagging it: the newer word
    of the two says it is no equity ETF, so the paper stops counting it and says why."""
    asset = own_tab(paper)
    tag(paper)
    assert call(paper, "tax_get")["equity_etfs"]
    paper.store.write(OWNER, lambda tx: tx.change("asset", asset, 1, {"asset_class": "bonds"}, NOW))
    pack = call(paper, "tax_get")
    assert pack["equity_etfs"] == []
    assert outside(pack)[NIFTY]["why"] == words.etf_not_equity("bond")
    row = call(paper, "tax_inputs")["etfs"][0]
    assert (row["isin"], row["not_equity"]) == (NIFTY, "bond") and row["id"] is not None


def test_the_tag_follows_the_holding_through_a_change_of_isin(paper):
    """Tagged under the old ISIN; the holding goes by a new one since (its alias keeps the old)."""
    asset, new = own_tab(paper), "INF204KB1AB9"
    tag(paper)

    def move(tx):
        tx.change("asset", asset, 1, {"isin": new}, NOW)
        tx.add_alias(asset, "isin", new, NOW)

    paper.store.write(OWNER, move)
    assert paper.store.read(OWNER, etfs.counted) == {NIFTY, new}
    assert {e["isin"] for e in call(paper, "tax_get")["equity_etfs"]} == {NIFTY, new}


# ---- the lot check, and the choice on an Upstox holding -------------------------------------------
def test_the_lots_of_a_tagged_etf_are_checked_against_the_holdings(paper):
    """10 of the NIFTY ETF at the close of 12 Nov, none in the lots (all 1,000 were sold): not a
    word while it is not tagged, since the paper keeps no lots of it."""

    def record(tx):
        head = {"read_at": NOW, "positions_pnl_paise": 0, "holdings_value_paise": 1}
        line = {"instrument_key": f"NSE_EQ|{NIFTY}", "qty": 10 * U}
        tx.upstox_eod_put(20261112, head, [line], NOW)

    call(paper, "tax_input_set", kind="opening_lot", request_id="lot", row={
        "member_id": 1, "account_id": paper.upstox_id, "isin": NIFTY, "acquired_day": 20230110,
        "qty_u": 1030 * U, "cost_paise": 20_600_000,
    })  # fmt: skip
    paper.store.write(OWNER, record)
    assert call(paper, "tax_get")["lot_check"]["rows"] == []
    tag(paper)
    (found,) = call(paper, "tax_get")["lot_check"]["rows"]  # 1,030 less the 1,000 sold is 30
    assert (found["isin"], found["held_qty_u"], found["lots_qty_u"]) == (NIFTY, 10 * U, 30 * U)


def test_allocation_carries_the_choice_on_each_etf_held_and_on_nothing_else(paper):
    row = {"qty_u": U, "last_price_u": 10_000}
    part = {"state": "ok", "read_at": NOW, "note": None, "data": [
        {**row, "instrument_key": f"NSE_EQ|{NIFTY}", "symbol": "NIFTYBEES", "name": "Nifty"},
        {**row, "instrument_key": f"NSE_EQ|{GOLD}", "symbol": "GOLDBEES", "name": "Gold"},
        {**row, "instrument_key": f"NSE_EQ|{ISIN}", "symbol": "RELIANCE", "name": "Reliance"},
    ]}  # fmt: skip

    def shown(tax=True):
        found = paper.store.read(OWNER, lambda tx: upstox_views.allocation(tx, part, tax=tax))
        return [c.get("etf") for c in found["classes"]]

    nifty, gold, share = shown()
    assert (nifty["isin"], nifty["not_equity"], nifty["id"]) == (NIFTY, None, None)
    assert (gold["not_equity"], gold["words"]) == ("gold", words.etf_not_equity("gold"))
    assert share is None
    kept = tag(paper)["row"]
    assert shown()[0]["id"] == kept["id"]
    assert shown(tax=False) == [None, None, None]  # nothing to save it with while tax is off


# ---- schema step 6 -------------------------------------------------------------------------------
def at_step_five(tmp_path):
    """A store of v0.25.1 with rows in it: every table but step 6's."""
    path = tmp_path / "s" / DB_FILENAME
    made = PortfolioStore(path, now=NOW)

    def put(tx):
        account = tx.insert("account", {"member_id": 1, "name": "Demat", "kind": "demat",
                                        "tax_mode": "none"}, NOW)  # fmt: skip
        tab = tx.insert("tab", {"name": "T", "kind": "stocks", "icon": "chart", "colour": "brand"},
                        NOW)  # fmt: skip
        asset = tx.insert("asset", {"kind": "listed", "name": "Nifty Bees", "isin": NIFTY,
                                    "asset_class": "equity"}, NOW)  # fmt: skip
        tx.add_alias(asset["id"], "isin", NIFTY, NOW)
        tx.insert("activity", {"tab_id": tab["id"], "seq": 1, "kind": "BUY", "qty_u": U,
                               "trade_date": 20260505, "account_id": account["id"],
                               "asset_id": asset["id"], "amount_paise": 1}, NOW)  # fmt: skip

    made.write(OWNER, put)
    made.close()
    store_module.stop()
    with sqlite3.connect(path) as conn:
        for name in ("tax_etf", "fo_entry", "fo_contract"):
            conn.execute(f"DROP TABLE {name}")
        conn.execute("PRAGMA user_version = 5")
    return path


def test_step_six_adds_one_table_and_touches_no_row_and_runs_twice(tmp_path, capsys):
    path = at_step_five(tmp_path)
    before = snapshot(path)
    said = status(path, capsys)
    assert f"version: file 5, code {migrations.LATEST}" in said and "pending: [6" in said
    assert "tax_etf" not in tables(path) and snapshot(path) == before  # --status wrote nothing
    opened = PortfolioStore(path, now=NOW)
    assert opened.applied[0] == 6
    opened.write(OWNER, lambda tx: tx.insert(etfs.TABLE, {"isin": NIFTY, "treat": "equity_etf"},
                                             NOW))  # fmt: skip
    opened.close()
    store_module.stop()
    kept = rows(path, "SELECT * FROM tax_etf")
    rows(path, "PRAGMA user_version = 5")  # asked to run again on the same file
    again = PortfolioStore(path, now=NOW + 5)
    with again.engine.begin() as conn:
        migrations._v6(conn)
    again.close()
    assert rows(path, "SELECT * FROM tax_etf") == kept and len(kept) == 1
    assert snapshot(path, before) == before and set(OWNED) <= tables(path)
    assert {"principal", "id", "request_id", "version"} <= set(columns(path, "tax_etf"))
    with sqlite3.connect(path) as conn:  # one tag an ETF, and no other word than the rule's
        put = "INSERT INTO tax_etf (principal, isin, treat, created_at, updated_at) VALUES "
        for values in (f"('owner', '{NIFTY}', 'equity_etf', 1, 1)", "('owner', 'X', 'gold', 1, 1)"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(put + values)
