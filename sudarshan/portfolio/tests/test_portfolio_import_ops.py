"""Import, undo and export through the sealed API against a temporary store (M7.22, design 4.11)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from portfolio_fakes import FakeResolver
from test_portfolio_service import FERNET, post, sealed, settings_for

from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.book import Book
from sudarshan.portfolio.service import Service
from sudarshan.portfolio.store import DB_FILENAME, PortfolioStore, Scope
from sudarshan.portfolio.views import Prices

NOW = 1_793_000_000_000  # 26 Oct 2026
HOUR = 3_600_000
OWNER = Scope.owner()
FILE = (
    "date,action,symbol,quantity,price,account\n"
    "2026-10-01,BUY,RELIANCE,10,1000,Zerodha\n"
    "2026-10-05,BUY,RELIANCE,5,1100,Zerodha\n"
    "2026-10-07,BUY,NOSUCH,5,1100,Zerodha\n"
)


@pytest.fixture(autouse=True)
def _stop_thread():
    yield
    store_module.stop()


class Rig:
    """A service with a real store in a temporary folder, its sealed API on a free port."""

    def __init__(self, tmp_path):
        self.svc = Service(settings_for(tmp_path), FERNET, jobs={})
        self.svc.store = PortfolioStore(tmp_path / "s" / DB_FILENAME, now=NOW)
        self.svc.clock = lambda: self.now
        self.svc.resolver = FakeResolver()
        self.svc.prices = Prices()
        self.now = NOW
        self.book = Book(self.svc.store)
        me = self.book.members(OWNER)[0]
        self.account = self.book.account_create(OWNER, "a-1", me["id"], "Zerodha", "demat", now=NOW)
        self.share = self.book.asset_create(
            OWNER, "s-1", "listed", now=NOW, exchange="NSE", symbol="RELIANCE",
            isin="INE002A01018", name="Reliance Industries",
        )  # fmt: skip
        self.tab = self.book.tab_create(OWNER, "t-1", "Long term", "stocks", now=NOW)

    def version(self) -> int:
        return next(t for t in self.book.tabs(OWNER) if t["id"] == self.tab["id"])["version"]

    async def call(self, op: str, **fields) -> dict:
        async with httpx.AsyncClient(trust_env=False) as client:
            answer = await client.post(
                f"http://127.0.0.1:{self.svc.api.port}/v1/{op}",
                content=sealed(op, **fields),
                timeout=20,
            )
        return answer.json()

    async def preview(self, text: str = FILE, fmt: str = "generic") -> dict:
        return await self.call(
            "import_preview", id=self.tab["id"], format=fmt, filename="t.csv", text=text
        )


def scenario_of(test):
    def wrapped(tmp_path):
        async def go():
            rig = Rig(tmp_path)
            await rig.svc.api.start(0)
            try:
                await test(rig)
            finally:
                await rig.svc.api.close()
                rig.svc.store.close()

        asyncio.run(go())

    wrapped.__name__ = test.__name__
    return wrapped


@scenario_of
async def test_preview_writes_nothing_to_the_ledger_and_keeps_no_file(rig):
    before = rig.version()
    answer = await rig.preview()
    data = answer["data"]
    assert (data["rows_total"], data["rows_new"], data["rows_dup"], data["rows_bad"]) == (
        3,
        2,
        0,
        1,
    )
    assert data["tab_version"] == before and data["expires_at"] == NOW + 24 * HOUR
    assert rig.version() == before
    assert rig.book.activities_list(OWNER, rig.tab["id"])["items"] == []
    stored = rig.svc.store.read(OWNER, lambda tx: tx.get("import_batch", data["batch_id"]))
    assert set(stored["preview"]) == {"filename", "rows"}
    assert "date,action,symbol" not in json.dumps(stored["preview"])  # normalised rows only
    assert all("key" in r for r in stored["preview"]["rows"])


@scenario_of
async def test_commit_writes_every_row_with_its_batch_and_the_same_file_is_then_all_duplicates(rig):
    shown = (await rig.preview())["data"]
    done = await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    assert done["status"] == "success"
    assert done["data"]["added"] == 2 and done["data"]["tab_version"] == shown["tab_version"] + 1
    rows = rig.book.activities_list(OWNER, rig.tab["id"])["items"]
    assert [r["source"] for r in rows] == ["import", "import"]
    assert {r["batch_id"] for r in rows} == {shown["batch_id"]}
    assert all(r["import_key"] for r in rows) and sorted(r["seq"] for r in rows) == [1, 2]
    again = (await rig.preview())["data"]
    assert (again["rows_new"], again["rows_dup"]) == (0, 2)
    refused = await rig.call("import_commit", id=again["batch_id"], version=again["tab_version"])
    assert refused["code"] == "bad_request" and "nothing new" in refused["message"]


@scenario_of
async def test_commit_after_the_tab_moved_says_so_and_writes_nothing(rig):
    shown = (await rig.preview())["data"]
    rig.book.activity_create(
        OWNER, rig.tab["id"], rig.version(),
        {"kind": "FEE", "trade_date": 20261001, "account_id": rig.account["id"], "amount_paise": 100},
        "r-1", now=NOW,
    )  # fmt: skip
    answer = await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    assert answer["code"] == "version_conflict" and "changed" in answer["message"].lower()
    assert len(rig.book.activities_list(OWNER, rig.tab["id"])["items"]) == 1


@scenario_of
async def test_a_preview_older_than_a_day_is_dropped(rig):
    shown = (await rig.preview())["data"]
    rig.now = NOW + 25 * HOUR
    answer = await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    assert answer["code"] == "not_found" and "no longer available" in answer["message"]
    kept = rig.svc.store.read(OWNER, lambda tx: tx.rows("import_batch"))
    assert kept == []


@scenario_of
async def test_a_preview_can_be_discarded_and_then_cannot_be_committed(rig):
    shown = (await rig.preview())["data"]
    gone = await rig.call("import_discard", id=shown["batch_id"])
    assert gone["data"] == {
        "batch_id": shown["batch_id"], "status": "discarded", "removed": 0, "tab_version": None,
    }  # fmt: skip
    again = await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    assert again["code"] == "not_found"


@scenario_of
async def test_undo_names_the_entry_that_depends_on_the_batch_then_succeeds_once_it_is_gone(rig):
    shown = (await rig.preview())["data"]
    done = (await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"]))[
        "data"
    ]
    sale = rig.book.activity_create(
        OWNER, rig.tab["id"], done["tab_version"],
        {"kind": "SELL", "trade_date": 20261010, "account_id": rig.account["id"],
         "asset_id": rig.share["id"], "qty_u": 12_000_000, "price_u": 12_000_000},
        "r-2", now=NOW,
    )  # fmt: skip
    version = sale["tab_version"]
    stuck = await rig.call("import_discard", id=shown["batch_id"], version=version)
    assert stuck["code"] == "refused" and stuck["entry_id"] == sale["activity"]["id"]
    assert "sale" in stuck["message"].lower() and "Reliance" in stuck["message"]
    assert len(rig.book.activities_list(OWNER, rig.tab["id"])["items"]) == 3  # nothing was removed
    version = rig.book.activity_delete(OWNER, sale["activity"]["id"], version, now=NOW)[
        "tab_version"
    ]
    undone = await rig.call("import_discard", id=shown["batch_id"], version=version)
    assert undone["data"] == {
        "batch_id": shown["batch_id"], "status": "undone", "removed": 2, "tab_version": version + 1,
    }  # fmt: skip
    assert rig.book.activities_list(OWNER, rig.tab["id"])["items"] == []
    back = (await rig.preview())["data"]
    assert back["rows_new"] == 2  # the keys went with the rows: the file can be imported again


@scenario_of
async def test_undo_needs_the_tab_version(rig):
    shown = (await rig.preview())["data"]
    await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    answer = await rig.call("import_discard", id=shown["batch_id"])
    assert answer["code"] == "bad_request"
    stale = await rig.call("import_discard", id=shown["batch_id"], version=shown["tab_version"])
    assert stale["code"] == "version_conflict"


@scenario_of
async def test_refusals_come_in_the_owners_words(rig):
    kind = await rig.preview(fmt="pdf")
    assert kind["code"] == "bad_request" and "Choose the kind of file" in kind["message"]
    missing = await rig.call("import_preview", id=999, format="generic", filename="a", text=FILE)
    assert missing["code"] == "not_found"
    junk = await rig.preview(text="nothing,useful\n1,2\n")
    assert junk["status"] == "error" and junk["code"] == "bad_request"
    for answer in (kind, missing, junk):
        for term in ("HTTP", "Traceback", "Error", "500", "sqlite"):
            assert term not in answer["message"]


@scenario_of
async def test_export_reads_back_as_the_same_ledger(rig):
    shown = (await rig.preview())["data"]
    await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    out = (await rig.call("export_csv", id=rig.tab["id"]))["data"]
    assert out["filename"] == f"SUDARSHAN_Portfolio_{rig.tab['id']}_2026-10-26.csv"
    again = (await rig.preview(text=out["text"]))["data"]
    assert (again["rows_new"], again["rows_dup"]) == (0, 2)  # the same two trades, already here


@scenario_of
async def test_repeated_identical_rows_get_their_own_occurrence_and_both_import(rig):
    twice = (
        "date,action,symbol,quantity,price,account\n"
        "2026-10-01,BUY,RELIANCE,10,1000,Zerodha\n"
        "2026-10-01,BUY,RELIANCE,10,1000,Zerodha\n"
    )
    shown = (await rig.preview(text=twice))["data"]
    assert shown["rows_new"] == 2
    await rig.call("import_commit", id=shown["batch_id"], version=shown["tab_version"])
    keys = [r["import_key"] for r in rig.book.activities_list(OWNER, rig.tab["id"])["items"]]
    assert len(set(keys)) == 2
    assert (await rig.preview(text=twice))["data"]["rows_dup"] == 2


def test_the_ops_are_registered():
    from sudarshan.portfolio import ops

    assert {"import_preview", "import_commit", "import_discard", "export_csv"} <= set(ops.REGISTRY)


@scenario_of
async def test_a_first_file_brings_its_shares_into_the_list_and_comes_in_once(rig):
    """A tradebook names shares the owner has never entered: every row of one was a problem, "not in
    today's instrument list", though the list had it."""
    known = rig.svc.resolver
    asked = []
    known.find = lambda s, e, find=known.find: (asked.append((s, e)), find(s, e))[1]
    head = "date,action,symbol,exchange,isin,quantity,price,account\n"
    text = head + (
        "2026-10-01,BUY,TATACS,NSE,INE467B01029,2,3000,Zerodha\n"  # its name before a change
        "2026-10-05,SELL,TCS,,,1,3100,Zerodha\n"
        "2026-10-06,BUY,tcs,NSE,,1,3050,Zerodha\n"
        "2026-10-07,BUY,NOSUCH,NSE,,1,10,Zerodha\n"
        "2026-10-08,BUY,NOSUCH,NSE,,1,11,Zerodha\n"
    )
    shown = (await rig.preview(text))["data"]
    assert (shown["rows_new"], shown["rows_bad"]) == (3, 2), shown
    tcs = rig.book.asset_find(OWNER, symbol="TCS")
    assert tcs["name"] == "Tata Consultancy Services" and tcs["isin"] == "INE467B01029"
    assert {r["entry"]["asset_id"] for r in shown["rows"] if r["status"] == "new"} == {tcs["id"]}
    assert asked.count(("NOSUCH", "NSE")) == 1  # one question a file, however many rows
    # Only looked at so far: it is on no portfolio until the rows are added.
    assert (await rig.call("tab_get", id=rig.tab["id"]))["data"]["assets"] == []
    done = await rig.call("import_commit", id=shown["batch_id"], version=rig.version())
    assert done["data"]["added"] == 3
    again = (await rig.preview(text))["data"]
    assert (again["rows_new"], again["rows_dup"]) == (0, 3)


HEAD = "date,action,symbol,exchange,isin,quantity,price,account\n"


def _listed(rig, symbol: str, isin: str, name: str) -> None:
    from sudarshan.portfolio.resolver import Listing

    rig.svc.resolver.listings[(symbol, "NSE")] = Listing(
        symbol, "NSE", f"NSE_EQ|{isin}", name, isin, 1000
    )


@scenario_of
async def test_a_symbol_another_company_has_today_is_not_taken_for_the_row_s_share(rig):
    """The row names a company that is listed no more; its symbol is another one's now. It came in
    as "new" under the other company, without a word (review of v0.30.0, M1)."""
    _listed(rig, "ACME", "INE999Z01019", "Acme New Company")
    text = HEAD + "2026-10-01,BUY,ACME,NSE,INE111A01011,2,3000,Zerodha\n"
    trendlyne = (
        "NSE Code,ISIN,Transaction Type,Date,Quantity,Price\n"
        "ACME,INE111A01011,Buy,2026-10-01,2,3000\n"
    )

    async def refused() -> None:
        for name, file in (("generic", text), ("trendlyne", trendlyne)):
            shown = await rig.call(
                "import_preview", id=rig.tab["id"], format=name, filename="t.csv", text=file,
                account_id=rig.account["id"],
            )  # fmt: skip
            [row] = shown["data"]["rows"]
            assert row["status"] not in ("new", "duplicate"), row
            assert "ACME is another company's symbol today" in row["words"], row
            assert "INE111A01011" in row["words"]

    await refused()
    assert not [a for a in rig.book.assets(OWNER) if a["symbol"] == "ACME"]
    # The same symbol kept in the book already is no reason to book it there either.
    kept = rig.book.asset_create(
        OWNER, "s-2", "listed", now=NOW, exchange="NSE", symbol="ACME", isin="INE999Z01019",
        name="Acme New Company",
    )  # fmt: skip
    await refused()
    # And with its own ISIN, or none, the row is that company's: a dash, a word or a BSE code in the
    # cell names no company (second look, S2: each such row was "another company's symbol").
    for isin in ("INE999Z01019", "", "-", "NA", "0", "500325"):
        row = HEAD + f"2026-10-01,BUY,ACME,NSE,{isin},2,3000,Zerodha\n"
        [found] = (await rig.preview(row))["data"]["rows"]
        assert (found["status"], found["entry"]["asset_id"]) == ("new", kept["id"]), isin


@scenario_of
async def test_a_holding_of_his_own_is_found_by_its_name_beside_an_isin_cell(rig):
    """A gold bond he typed himself, in a file that has an ISIN for every row (second look, S3)."""
    bond = rig.book.asset_create(OWNER, "s-3", "manual", now=NOW, name="My gold bond")
    for isin in ("IN0020200088", ""):
        shown = await rig.call(
            "import_preview", id=rig.tab["id"], format="trendlyne", filename="t.csv",
            account_id=rig.account["id"],
            text="NSE Code,ISIN,Transaction Type,Date,Quantity,Price\n"
            f"My gold bond,{isin},Buy,2026-10-01,2,3000\n",
        )  # fmt: skip
        [row] = shown["data"]["rows"]
        assert (row["status"], row["entry"]["asset_id"]) == ("new", bond["id"]), (isin, row)


@scenario_of
async def test_an_isin_from_before_a_split_or_a_new_fund_house_is_the_same_holding(rig):
    """An old tradebook has the old ISIN, today's list the new one. A company's share keeps its
    first nine characters; an ETF's ISIN goes with its fund house, and the symbol stays."""
    _listed(rig, "INFY", "INE009A01021", "Infosys")
    _listed(rig, "NIFTYBEES", "INF204KB14I2", "Nippon India ETF Nifty 50 BeES")
    text = HEAD + (
        "2016-10-03,BUY,INFY,NSE,INE009A01013,2,3000,Zerodha\n"
        "2016-10-03,BUY,NIFTYBEES,NSE,INF732E01011,2,900,Zerodha\n"
    )
    for _again in range(2):  # as they join the book, and with them in it
        shown = (await rig.preview(text))["data"]
        assert (shown["rows_new"], shown["rows_bad"]) == (2, 0), shown
    assert len([a for a in rig.book.assets(OWNER) if a["symbol"] in ("INFY", "NIFTYBEES")]) == 2


@scenario_of
async def test_a_share_kept_under_its_isin_from_before_a_split_does_not_join_twice(rig):
    """The book has RELIANCE by its old ISIN, today's list the new one, and the file names it by the
    new one and a symbol the book does not know (review of v0.30.0, L6)."""
    _listed(rig, "RELIANCE", "INE002A01026", "Reliance Industries")
    text = HEAD + "2026-10-01,BUY,RIL,NSE,INE002A01026,2,3000,Zerodha\n"
    [row] = (await rig.preview(text))["data"]["rows"]
    assert (row["status"], row["entry"]["asset_id"]) == ("new", rig.share["id"])
    assert len([a for a in rig.book.assets(OWNER) if a["symbol"] == "RELIANCE"]) == 1


@scenario_of
async def test_a_symbol_the_book_does_not_know_matches_through_the_master_contract_isin(rig):
    """The book holds RELIANCE under its ISIN; the file uses another symbol the contract maps to
    the same ISIN. Without a resolver that row is unmatched."""
    from sudarshan.portfolio.resolver import Listing

    rig.svc.resolver.listings[("RELIND", "NSE")] = Listing(
        "RELIND", "NSE", "NSE_EQ|INE002A01018", "Reliance", "INE002A01018", 1000
    )
    text = "date,action,symbol,quantity,price,account\n2026-10-01,BUY,RELIND,10,1000,Zerodha\n"
    matched = (await rig.preview(text))["data"]
    assert (matched["rows_new"], matched["rows_bad"]) == (1, 0)
    rig.svc.resolver.down = True  # an unreadable contract only means "not found"
    again = (await rig.preview(text))["data"]
    assert (again["rows_new"], again["rows_bad"]) == (0, 1)
