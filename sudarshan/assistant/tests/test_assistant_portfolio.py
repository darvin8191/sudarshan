"""The portfolio's tools against the real portfolio service on 127.0.0.1 (M17.3, A2), with
Upstox's answers put through the service's own reader's parsers. Every figure is synthetic."""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from sudarshan.alerts import loopback
from sudarshan.assistant import portfolio, ring, scrub
from sudarshan.assistant.tests.ring_fakes import FakeRing, Running
from sudarshan.autologin.handoff import seal
from sudarshan.portfolio import config, upstox
from sudarshan.portfolio import store as store_module
from sudarshan.portfolio.core.kinds import DEFAULT_HTTP_PORT
from sudarshan.portfolio.service import Service
from sudarshan.portfolio.store import DB_FILENAME, PortfolioStore
from sudarshan.portfolio.views import Prices
from sudarshan.vault import PORTFOLIO_API_INFO, fernet_for
from utils.thread_safe_cache import LockedTTLCache

IST = ZoneInfo("Asia/Kolkata")
READ_AT = 1_797_998_525_000  # 23 Dec 2026, 09:32:05 IST


def days_ago(n: int) -> int:
    """A day as the store keeps it. The service works its returns out on the day it runs, and says
    a yearly one only once a year has passed, so the entries are dated from that day too."""
    return int((datetime.now(IST) - timedelta(days=n)).strftime("%Y%m%d"))


HOLDINGS = [
    {"instrument_token": "NSE_EQ|INE000Z01011", "company_name": "Small Company", "isin": "INE0",
     "quantity": 100, "t1_quantity": 0, "average_price": 100, "last_price": 110,
     "close_price": 108, "pnl": 1000, "collateral_quantity": 40},
    {"instrument_token": "NSE_EQ|INE467B01029", "company_name": "Tata Consultancy Services",
     "quantity": 10, "t1_quantity": 5, "average_price": 4000, "last_price": 3900,
     "close_price": 3950, "pnl": -1000},
]  # fmt: skip
POSITIONS = [{"instrument_token": "NSE_FO|1", "trading_symbol": "NIFTY25DEC2624000CE",
              "quantity": 65, "last_price": 120, "pnl": 650, "product": "I"}]  # fmt: skip


FUNDS = [{"instrument_key": "INF000A01011", "fund": "Alpha Fund", "quantity": 10,
          "last_price": "120.5", "last_price_date": "2026-12-22"},
         {"instrument_key": None, "fund": "No Nav Fund", "quantity": 1}]  # fmt: skip


class FakeReader:
    """The Upstox reader's ``book``, its data parsed as the real one parses Upstox's answer."""

    def __init__(self):
        self.state, self.note, self.asked = "ok", None, []

    def _part(self, data):
        if self.state == "unavailable":
            data = None
        return {"state": self.state, "read_at": READ_AT, "note": self.note, "data": data}

    async def book(self, parts, max_age=5, **_):
        self.asked.append(list(parts))
        rows = {
            "holdings": [{**upstox.parse_holding(h), "symbol": s, "exchange": "NSE"}
                         for h, s in zip(HOLDINGS, ("SMALLCO", "TCS"), strict=True)],
            "positions": [upstox.parse_position(p) for p in POSITIONS],
            "mtf": [],
            "funds": upstox.parse_funds({"available_to_trade": {"total": "250000.5"}}),
            "mutual_funds": [upstox.parse_mutual_fund(f) for f in FUNDS],
        }  # fmt: skip
        return {part: self._part(rows[part]) for part in parts}

    async def aclose(self):
        pass


class Owner:
    """What the owner did on his Portfolio page, sealed as its bridge seals it."""

    def __init__(self, url: str):
        self.url, self.key = url, fernet_for(os.environ["API_KEY_PEPPER"], PORTFOLIO_API_INFO)

    def __call__(self, op: str, **args):
        answer = httpx.post(f"{self.url}/v1/{op}", timeout=20, trust_env=False,
                            content=seal(self.key, op, principal="owner", args=args)).json()  # fmt: skip
        assert answer["status"] == "success", answer
        return answer["data"]


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    """The real portfolio: the Upstox tab, "Gold for Asha" (a coin with a price, one without) and
    an archived tab."""
    here = tmp_path_factory.mktemp("portfolio")
    settings = config.Settings(enabled=True, http_port=0, deployed_tag_file=here / "tag",
                               state_dir=here, feed_url="http://127.0.0.1:9", insights=True)  # fmt: skip
    svc = Service(settings, fernet_for(os.environ["API_KEY_PEPPER"], PORTFOLIO_API_INFO), jobs={})
    svc.store, svc.prices, svc.upstox = PortfolioStore(here / DB_FILENAME), Prices(), FakeReader()
    running = Running(svc.api)
    owner = Owner(running.url)
    me = owner("state")["members"][0]["id"]
    owner("member_create", request_id="m-1", name="Asha Example")
    bank = owner(
        "account_create", request_id="a-1", member_id=me, name="Locker of Asha", kind="physical"
    )
    tab = owner("tab_create", request_id="t-1", name="Gold for Asha", kind="gold", pinned=True)
    version = tab["version"]
    for n, (name, grams, rupees) in enumerate(
        (("Gold coins", 20, 140_000), ("Gold bar", 5, 36_000))
    ):
        asset = owner(
            "asset_create",
            request_id=f"s-{n}",
            kind="manual",
            name=name,
            asset_class="gold",
            unit_label="g",
        )
        entry = {
            "kind": "BUY",
            "trade_date": days_ago(200 - n),
            "account_id": bank["id"],
            "asset_id": asset["id"],
            "qty_u": grams * 1_000_000,
            "amount_paise": rupees * 100,
        }
        saved = owner(
            "activity_create", id=tab["id"], version=version, request_id=f"e-{n}", entry=entry
        )
        version = (
            saved["tab"]["version"] if "tab" in saved else saved.get("tab_version", version + 1)
        )
        if n == 0:
            owner("price_point_set", id=asset["id"], day=days_ago(20), price_u=8_000 * 10_000)
    old = owner("tab_create", request_id="t-2", name="Old funds", kind="mf", pinned=False)
    owner("tab_create", request_id="t-3", name="Cash", kind="cash", pinned=False)
    owner("tab_update", id=old["id"], version=old["version"], archived=True)
    yield svc, running
    running.close()
    svc.store.close()
    store_module.stop()  # fmt: skip


@pytest.fixture
def asked(desk, monkeypatch):
    svc, running = desk
    svc.upstox.state, svc.upstox.note = "ok", None
    svc.settings = dataclasses.replace(svc.settings, insights=True)
    monkeypatch.setenv("SUDARSHAN_PORTFOLIO_API_URL", running.url)

    def holder(service, url):
        """The portfolio answers; the family view was never set up here, so it has nobody. (On
        but silent is its own test below: a tab's own name is then not said at all.)"""
        if service.port == DEFAULT_HTTP_PORT:
            return loopback.holder(url)
        raise ring.Off("It was never set up on this server.")

    monkeypatch.setattr(ring, "_holder", holder)
    monkeypatch.setattr(ring, "_warned", LockedTTLCache(maxsize=32, ttl=600))
    monkeypatch.setattr(scrub, "_fresh", LockedTTLCache(maxsize=1, ttl=600))
    monkeypatch.setattr(scrub, "_tried", LockedTTLCache(maxsize=1, ttl=600))
    monkeypatch.setattr(scrub, "_last", {})
    return lambda tool, **args: json.loads(tool(**args))


def test_every_tab_at_a_glance_without_a_family_members_name(asked):
    said = asked(portfolio.portfolio_summary)
    upstox_tab, gold = said["rows"]
    assert upstox_tab == {
        "tab": "Upstox", "kind": "Upstox", "value": "₹50,000.00", "invested": "₹50,000.00",
        "gain": "₹0.00 (0.00%)", "today": "−₹300.00 (−0.60%)", "holdings": "2",
    }  # fmt: skip
    assert gold["tab"] == "Gold for a family member" and gold["kind"] == "Gold and silver"
    assert (gold["value"], gold["invested"]) == ("₹1,96,000.00", "₹1,76,000.00")
    assert gold["gain"].startswith("+₹20,000.00 (+11.36%)")
    assert "today" not in gold  # a value kept by hand has no move of the day
    assert gold["counted at cost, no price yet"] == "1 holding"
    assert said["notes"] == [
        portfolio.NOT_ADDED, "Not on the dashboard card, so not read here: Cash.",
    ]  # fmt: skip
    assert "Asha" not in json.dumps(said)


def test_the_upstox_tab_with_its_holdings_positions_and_funds(asked):
    said = asked(portfolio.portfolio_tab)
    assert said["read_at"] == "23 Dec 2026, 09:32:05 IST"
    assert said["figures"] == {
        "value": "₹50,000.00", "invested": "₹50,000.00", "gain": "₹0.00 (0.00%)",
        "today": "−₹300.00 (−0.60%)", "holdings": "2", "open positions": "1",
        "positions' profit or loss today": "+₹650.00", "funds available to trade": "₹2,50,000.50",
        "mutual funds held there, at their last NAV": "₹1,205.00",
    }  # fmt: skip
    first, second = said["rows"]
    assert (first["what"], first["not yet delivered"], first["gain"]) == (
        "TCS", "5", "−₹1,000.00 (−2.50%)",
    )  # fmt: skip
    assert (second["what"], second["pledged"], second["price"]) == ("SMALLCO", "40", "₹110.00")


def test_upstox_not_answering_is_said_and_no_figure_is_a_nought(asked, desk):
    reader = desk[0].upstox
    reader.state, reader.note = "unavailable", "Upstox did not answer. Try again in a minute."
    said = asked(portfolio.portfolio_tab, tab="upstox")
    assert "figures" not in said and "rows" not in said
    assert said["notes"] == ["Upstox did not answer. Try again in a minute."]
    summary = asked(portfolio.portfolio_summary)
    assert summary["rows"][0] == {"tab": "Upstox", "kind": "Upstox"}
    assert "Upstox did not answer. Try again in a minute." in summary["notes"]


def test_one_tab_by_a_part_of_its_name(asked):
    said = asked(portfolio.portfolio_tab, tab="gold")
    assert said["about"].startswith("Gold for a family member, a tab the owner keeps himself")
    coins, bar = said["rows"]
    assert (coins["what"], coins["quantity"], coins["price"]) == ("Gold coins", "20 g", "₹8,000.00")
    assert (coins["gain"], coins["share of the tab"]) == ("+₹20,000.00 (+14.29%)", "81.63%")
    assert bar["price"] == "no price yet, counted at its cost" and "gain" not in bar
    assert said["figures"]["by kind"] == "Gold and silver 100.00%"
    assert "account" not in json.dumps(said) and "Locker" not in json.dumps(said)


def test_a_tab_it_cannot_find_names_the_ones_there_are(asked):
    said = asked(portfolio.portfolio_tab, tab="crypto")
    assert said["words"] == (
        "There is no one tab called that. The tabs are: Upstox, Gold for a family member, Cash."
    )
    assert asked(portfolio.portfolio_tab, tab="Old funds")["about"].endswith("holds nothing now.")


def test_the_returns_say_why_a_figure_is_not_there_yet(asked):
    said = asked(portfolio.portfolio_returns, tab="Gold")
    figures = said["figures"]
    assert figures["put in, less taken out"] == "₹1,76,000.00"
    assert figures["total gain"].startswith("+₹20,000.00")
    assert figures["XIRR a year"].endswith(".")  # the sentence: a year has not passed
    assert "None" not in json.dumps(said)


def test_the_risk_of_every_tab_as_one_and_the_switch_that_is_off(asked, desk):
    said = asked(portfolio.portfolio_risk)
    assert said["about"].startswith("Risk of every tab the owner keeps")
    assert said["figures"]["volatility a year"].endswith(".")  # a sentence: too few days
    held = [r for r in said["rows"] if "holding" in r]
    assert held[0]["share"] == "81.63%" and held[0]["over the owner's limit"] == "yes"
    svc = desk[0]
    svc.settings = dataclasses.replace(svc.settings, insights=False)
    assert asked(portfolio.portfolio_risk)["words"] == (
        "This part of the portfolio is not ready yet."
    )


def test_the_risk_says_when_the_upstox_account_is_counted_in_it(monkeypatch):
    fake = FakeRing()
    fake.point(monkeypatch, "portfolio")
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    fake.answers["portfolio", "state"] = {"tabs": [
        {"id": 1, "name": "Upstox", "system": True, "archived": False, "kind": "upstox"}]}  # fmt: skip
    counted = "Your Upstox shares are those of its closing record of 22 Dec 2026."
    fake.answers["portfolio", "risk"] = {
        "basis": "On closing values.", "words": [], "risk": {"days": 90},
        "upstox": {"from_day": 20260901, "as_of_day": 20261222, "words": [counted]}}  # fmt: skip
    said = json.loads(portfolio.portfolio_risk())
    assert said["about"] == "Risk of every tab the owner keeps and his Upstox account, as one."
    assert said["notes"] == ["On closing values.", counted]
    assert json.loads(portfolio.portfolio_risk(tab="upstox"))["about"] == "Risk of Upstox."
    assert [args for op, args in fake.asked("portfolio") if op == "risk"] == [{}, {"tab": 1}]
    fake.answers["portfolio", "risk"] = {"risk": {}, "upstox": {"as_of_day": None, "words": ["No record."]}}  # fmt: skip
    said = json.loads(portfolio.portfolio_risk())
    assert said["about"] == "Risk of every tab the owner keeps, as one."
    assert said["notes"] == ["No record."]
    fake.close()


def test_the_upstox_accounts_returns_or_why_not(monkeypatch):
    fake = FakeRing()
    fake.point(monkeypatch, "portfolio")
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    fake.answers["portfolio", "state"] = {"tabs": [
        {"id": 1, "name": "Upstox", "system": True, "archived": False, "kind": "upstox"}]}  # fmt: skip
    fake.answers["portfolio", "upstox_performance"] = {
        "state": "waiting", "note": "The first closing record is taken today after 15:55.",
        "data": None, "words": [], "uncounted": []}  # fmt: skip
    said = json.loads(portfolio.portfolio_returns(tab="upstox"))
    assert said["words"] == "The first closing record is taken today after 15:55."
    index = {"label": "NIFTY 50", "value_paise": 11_000_000, "xirr_pct": None, "excess_pct": "2.5000",
             "beta": "0.9100", "words": ["Dividends not included"]}  # fmt: skip
    fake.answers["portfolio", "upstox_performance"] = {
        "state": "ok", "note": None, "from": 20240401, "read_at": READ_AT, "words": ["One share is not counted."],
        "data": {"valuation_day": 20261222, "value_paise": 12_000_000, "net_put_in_paise": 10_000_000,
                 "total_gain_paise": 2_000_000, "absolute_return_pct": "20.0000",
                 "xirr": {"pct": "14.2000", "words": None}, "twr": {"pct": "18.0000",
                 "annualised_pct": "9.1000", "words": None}, "benchmarks": [index]}}  # fmt: skip
    said = json.loads(portfolio.portfolio_returns(tab=""))
    assert said["about"].endswith("trade history since Mon 1 Apr 2024.")
    assert said["figures"]["XIRR a year"] == "+14.20%"
    assert said["figures"]["the same money in NIFTY 50"] == (
        "₹1,10,000.00, the tab's time-weighted return less the index's +2.50%, beta 0.91"
    )
    assert said["notes"] == ["One share is not counted.", "Dividends not included"]
    fake.close()


def test_a_tab_the_owner_named_is_only_a_portfolio_tab_while_a_names_book_is_silent(monkeypatch):
    """The family view is on and has not answered: its members are not known, so a tab named
    after one of them cannot be cleaned. Its name is not said, in any of the four tools, and the
    answer says why. The Upstox tab keeps its name; with the book answering, so does every tab."""
    fake = FakeRing()
    fake.point(monkeypatch, "portfolio")
    own = {"id": 2, "name": "Gold for Bela", "kind": "gold", "system": False, "archived": False}
    off_card = {"id": 3, "name": "Bela's FDs", "kind": "fd", "system": False, "archived": False}
    upstox_tab = {"id": 1, "name": "Upstox", "system": True, "archived": False, "kind": "upstox"}
    totals = {"value_paise": 19_600_000, "cost_paise": 17_600_000, "overall_gain_paise": 2_000_000,
              "absolute_return_pct": "11.3600", "today": {"state": "none"}, "unpriced": 0}  # fmt: skip
    live = {"rows": [], "totals": totals, "fixed": {"liabilities_paise": 0}}
    fake.answers.update({
        ("portfolio", "state"): {"tabs": [upstox_tab, own, off_card]},
        ("portfolio", "summary"): {"read_at": READ_AT, "entries": [
            {"tab": own, "live": live, "upstox": None}]},
        ("portfolio", "tab_get"): {**live, "read_at": READ_AT, "allocation": {}},
        ("portfolio", "performance"): {"value_paise": 19_600_000, "by_fy": []},
        ("portfolio", "risk"): {"risk": {"days": 3}, "basis": "On closing values."},
    })  # fmt: skip
    asks = (
        lambda: portfolio.portfolio_summary(),
        lambda: portfolio.portfolio_tab(tab="Gold for Bela"),
        lambda: portfolio.portfolio_returns(tab="Gold for Bela"),
        lambda: portfolio.portfolio_risk(tab="Gold for Bela"),
        lambda: portfolio.portfolio_tab(tab="no such tab"),
        lambda: portfolio.portfolio_risk(tab="upstox"),
    )
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Me",), False))
    silent = [ask() for ask in asks]
    for text in silent:
        assert "Bela" not in text, text
    summary, tab, returns, risk, missing, upstox_risk = (json.loads(text) for text in silent)
    assert summary["rows"][0]["tab"] == portfolio.ANY_TAB
    assert "Not on the dashboard card, so not read here: Upstox, a portfolio tab." in summary["notes"]
    assert tab["about"].startswith("A portfolio tab the owner keeps himself (")
    assert returns["about"] == "Returns of a portfolio tab, a tab the owner keeps himself."
    assert risk["about"] == "Risk of a portfolio tab."
    for said in (summary, tab, returns, risk):
        assert portfolio.NAMES_LEFT_OUT in said["notes"], said
    assert missing["words"].endswith("The tabs are: Upstox, a portfolio tab.")
    assert upstox_risk["about"] == "Risk of Upstox."
    assert portfolio.NAMES_LEFT_OUT not in upstox_risk.get("notes", [])

    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Me",), True))
    known = [json.loads(ask()) for ask in asks]
    assert known[0]["rows"][0]["tab"] == "Gold for Bela"
    assert known[1]["about"].startswith("Gold for Bela, a tab the owner keeps himself (")
    assert known[3]["about"] == "Risk of Gold for Bela."
    assert all(portfolio.NAMES_LEFT_OUT not in said.get("notes", []) for said in known)
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(("Bela Sample",), True))
    assert json.loads(portfolio.portfolio_summary())["rows"][0]["tab"] == "Gold for a family member"
    assert not portfolio.names_whole(), "outside a tool a doubt hides"
    fake.close()


def test_shares_sold_out_of_the_holdings_are_no_open_position(monkeypatch):
    """E61: neither for the assistant's own reading nor on the card it draws of the share."""
    from types import SimpleNamespace

    from services.agent.tools.instrument import InstrumentToolkit

    sold = {"symbol": "GOLDBEES", "side": "sold", "pnl_paise": -4000}
    monkeypatch.setattr(portfolio, "_book", lambda *parts: {"positions": {"data": [sold]}})
    said = portfolio._upstox({"name": "Upstox"}, 0)
    assert said["figures"]["open positions"] == "0"

    row = {"symbol": "GOLDBEES", "exchange": "NSE", "product": "CNC", "quantity": -40}
    book = {"status": "success", "data": [row]}
    card = SimpleNamespace(service_call=lambda read: book)
    assert InstrumentToolkit._position(card, "GOLDBEES", "NSE") == ({"held": False}, None)
    book["data"].append({**row, "product": "MIS", "quantity": -10})
    section, _ = InstrumentToolkit._position(card, "GOLDBEES", "NSE")
    assert (section["side"], section["quantity"]) == ("short", -10)
