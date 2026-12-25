"""The outbox's channel "On this phone" (D13), first half: what the phone is told of each thing
Telegram is told. The words are Telegram's own, cut to a title and one line; the title never holds a
figure of the owner's; and each message opens its own page. The channel at work is in
test_alerts_phone_channel.py."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alerts_fakes import OPTION, ist, update

from sudarshan.alerts import messages, phone_words
from sudarshan.alerts.leftover import HELD
from sudarshan.alerts.market import words as market_words
from sudarshan.alerts.notices import KIND_ORDER
from sudarshan.alerts.orders import Alert, OrderTracker
from sudarshan.alerts.store import Store
from sudarshan.ops.events import Event
from sudarshan.push.owner import contract

AT = ist(2026, 10, 21, 10, 42, 5)
AT_MS = int(AT.timestamp() * 1000)
WORDS = Path(__file__).resolve().parents[2] / "journal" / "tests" / "vectors" / "words.json"


@pytest.fixture
def told(tmp_path):
    """Order updates through the real tracker, as the phone is told of them."""
    store = Store(tmp_path / "alerts.db")
    tracker = OrderTracker(store, cancelled="all", sandbox=True, settle_s=0)

    def tell(message: dict, *, later: float = 0, **more) -> list[dict]:
        alerts = tracker.on_update(message, AT, **more)
        if later:
            alerts += tracker.due(AT + timedelta(seconds=later))
        return phone_words.orders(alerts)

    yield tell
    store.close()


def test_each_kind_of_order_news_in_its_own_words(told):
    (filled,) = told(update("251021000000001"))
    assert filled["title"] == "Order filled"
    assert filled["line"] == "BUY 65 NIFTY 21 OCT 25900 CE at ₹123.45 (MIS, NFO)"
    assert filled["url"] == "/orderbook?row=251021000000001" and filled["at"] == AT_MS
    (part,) = told(update("2", "open", filled_quantity=30))
    assert part["title"] == "Order part filled" and part["renotify"] is False
    (rest,) = told(update("2", "cancelled", filled_quantity=30))
    assert rest["title"] == "Order part filled, the rest cancelled"
    assert rest["tag"] == part["tag"] != filled["tag"], "one order, one place on the phone"
    (gone,) = told(update("3", "cancelled"))
    assert gone["title"] == "Order cancelled" and gone["renotify"] is True
    (no,) = told(update("4", "rejected", rejection_reason="Insufficient funds " * 20))
    assert no["title"] == "Order rejected" and "Broker says: Insufficient funds" in no["line"]
    assert len(no["line"]) <= contract.LINE_MAX and no["line"].endswith("...")
    told(update("5", "trigger pending", pricetype="SL-M", trigger_price=120.0))
    (stop,) = told(update("5", "open", pricetype="SL-M", trigger_price=120.0), later=30)
    assert stop["title"] == "Stop triggered" and "at trigger ₹120.00" in stop["line"]


def test_sandbox_and_a_pause_are_said_in_the_title(told):
    (made,) = told(update("6", mode="analyze"))
    assert made["title"] == "Sandbox order filled" and made["url"] == "/orderbook?row=6"
    (late,) = told(update("7"), found_later=True)
    assert late["title"] == "Order filled (found after a pause)"
    assert messages.FOUND_LATER not in late["line"] and late["line"].endswith("(MIS, NFO)")


def test_what_a_fill_left_of_its_position_is_not_a_second_notification():
    today = AT.date()
    left = messages.leftover_line(
        OPTION, "NFO", 0, "opens_short",
        [{"action": "SELL", "remaining": 65, "pricetype": "SL-M", "trigger_price": 88.0}], today)  # fmt: skip
    more = messages.excess_line(OPTION, 65, True, 130, 65, today)
    alerts = [
        Alert("held:x", HELD, 0, messages.held_line(OPTION, 65, 0, today), AT),
        Alert("claim-1", "leftover", 0, left, AT),
        Alert("claim-2", "excess", 0, more, AT),
        Alert("gap:1", "gap", 0, messages.gap_line(AT, AT, "checked"), AT),
    ]
    working, excess, gap = phone_words.orders(alerts)
    assert working["title"] == "Order left working" and working["url"] == "/orderbook"
    assert working["line"].startswith("NIFTY 21 OCT 25900 CE is closed, but your SELL stop")
    assert excess["title"] == "Orders for more than you hold"
    assert gap["title"] == "Order alerts paused" and gap["line"].startswith("Order alerts paused")


def test_no_title_holds_a_figure_and_every_message_names_its_event_once(told):
    made = told(update("8", quantity=1300, filled_quantity=1300)) + told(update("9", "rejected"))
    for message in made:
        assert not re.search(r"\d|₹", message["title"]), message["title"]
        assert contract.Item.read(message) is not None
    assert len({message["id"] for message in made}) == 2
    assert told(update("8", quantity=1300, filled_quantity=1300)) == [], "told once, as Telegram is"


# ---- market alerts and the screener --------------------------------------------------------------
def firing(note: str = "", mark: str = "") -> tuple:
    alert = SimpleNamespace(id=7, note=note)
    fire = SimpleNamespace(claim="7:v2:20261021:1", at=AT_MS)
    title, detail = "NIFTY crossed above 25,900.00", "now 25,903.15"
    line = f"Alert: {title}: {detail} (index){mark}{market_words.note(alert)}"
    return alert, fire, {"title": title, "detail": detail, "note": note, "line": line}


def test_a_firing_opens_its_own_alert_and_keeps_the_owners_note_off_the_phone():
    made = phone_words.market(*firing(note="book half"))
    assert (made["title"], made["line"]) == (
        "NIFTY crossed above 25,900.00",
        "now 25,903.15 (index)",
    )
    assert made["url"] == "/market-alerts?alert=7" and "book half" not in json.dumps(made)
    pause = " (seen after a pause in market alerts, 10:01 to 10:05)"
    assert phone_words.market(*firing(mark=pause))["line"].endswith("10:01 to 10:05)")


def test_checking_that_stops_and_starts_again_shares_one_place():
    began = phone_words.market_pause(market_words.pause_started(AT_MS), AT_MS)
    ended = phone_words.market_pause(
        market_words.pause_ended(AT_MS, AT_MS + 60_000), AT_MS + 60_000
    )
    assert began["title"] == "Market alerts paused" and began["line"].startswith("Since 10:42:05")
    assert ended["title"] == "Market alerts are checking again"
    assert ended["line"].startswith("Paused 10:42:05 to 10:43:05") and ended["tag"] == began["tag"]


def test_an_alert_that_ended_or_stopped_is_not_checking_coming_back():
    ended = ("Alert ended: NIFTY 29 DEC 26000 CE: position at a profit of ₹5,000.00 or more (NRML). "
             "Position closed and turned at 10:42 on 21 Oct")  # fmt: skip
    made = phone_words.market_pause(ended, AT_MS)
    assert made["title"] == "Market alert ended", "no amount on a locked phone"
    assert made["line"] == ended.removeprefix("Alert ended: ") and made["url"] == "/market-alerts"
    split = "Alert stopped: SBIN, crosses above ₹812.40. The share was split 1:2 on 5 Jan."
    assert phone_words.market_pause(split, AT_MS)["title"] == "Market alert stopped"
    several = phone_words.market_pause("3 alerts on SBIN stopped. The share was split.", AT_MS)
    assert several["title"] == "Market alerts stopped" and several["line"].startswith("3 alerts on")
    assert len({made["tag"], several["tag"]}) == 2, "one never takes the other's place"


def test_a_screens_result_is_counts_and_opens_the_screen():
    digest = {"screen_id": 4, "run_key": "4:v2:20261021:15:6"}
    said = {"title": "Screener: 15-min EMA cross", "detail": "3 entered, 7 match now", "note": ""}
    made = phone_words.screener(digest, said, AT_MS)
    assert made["line"] == "3 entered, 7 match now" and made["url"] == "/screener?screen=4"
    later = phone_words.screener({**digest, "run_key": "next"}, {**said, "detail": ""}, AT_MS)
    assert later["tag"] == made["tag"] and later["id"] != made["id"] and later["line"]


# ---- the server's notices --------------------------------------------------------------------------
def event(kind: str, src: str = "deploy", **facts) -> Event:
    return Event(f"{kind}-1", kind, AT.timestamp(), "run-1", src, facts)


def test_every_kind_of_notice_has_words_for_the_phone():
    facts = {
        "tag": "v0.26.0", "release": "v0.26.0", "cause": "health", "unit": "sudarshan-feed.service",
        "item": "database", "level": "opened",
    }  # fmt: skip
    worded = []
    for kind in KIND_ORDER:
        src = "watch" if kind.startswith("watch_") else "deploy"
        made = phone_words.notice(
            event(kind, src, check="service_feed", what="connection", **facts), AT
        )
        if made is not None:
            worded.append(kind)
            assert not re.search(r"\d|₹", made["title"]) and made["url"] == "/system", made
            assert made["kind"] == "server"
    assert len(worded) >= 15 and {"rolled_back", "backup_failed", "watch_failing"} <= set(worded)


def test_a_login_problem_opens_the_auto_login_page_and_its_end_takes_its_place():
    down = phone_words.notice(
        event("watch_failing", "watch", check="login", when="before_open"), AT
    )
    back = phone_words.notice(event("watch_fine", "watch", check="login", was="failing"), AT)
    assert (down["title"], down["url"]) == ("Upstox login problem", "/autologin")
    assert back["title"] == "Upstox is connected again" and back["tag"] == down["tag"]
    assert down["urgent"] is True and back["urgent"] is True
    quiet = phone_words.notice(event("installed", tag="v0.26.0"), AT)
    assert quiet["urgent"] is False


# ---- the journal's reports ------------------------------------------------------------------------
def test_a_report_is_its_name_and_its_first_figures():
    day = json.loads(WORDS.read_text(encoding="utf-8"))["vectors"][0]["text"]
    made = phone_words.report(event("report", "journal", report_kind="eod"), 41, day)
    assert made["title"] == "Day report" and made["url"] == "/reports?report=41"
    assert made["line"].startswith("Mon 9 Nov. Realised +₹4,312.50")
    assert contract.shown(contract.Item.read(made), hide=True) == contract.HIDDEN
    level = "सुदर्शन · SUDARSHAN\nMon 9 Nov · Day's P&L\nToday's P&L reached −₹5,000.00 (your loss level) at 11:02:09."
    made = phone_words.report(event("report", "journal", report_kind="day_level"), 42, level)
    assert made["title"] == "A P&L level was reached" and made["url"] == "/reports"
    assert made["line"].startswith("Mon 9 Nov. Today's P&L reached") and made["urgent"] is True
