"""The screener's, TRINETRA's and the server's tools (M17.3; A3, A4), the first two against the
real services on 127.0.0.1. Every screen, stock and reading here is invented."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pytest

from sudarshan.alerts import loopback
from sudarshan.assistant import drafts, ring, screener, screenwords, scrub, server, trinetra
from sudarshan.assistant.tests.ring_fakes import Running
from sudarshan.screener import spec
from sudarshan.screener.types import DAY
from sudarshan.vault import SCREENER_API_INFO, fernet_for

REPO = Path(__file__).resolve().parents[3]
PEPPER = os.environ["API_KEY_PEPPER"]


@pytest.fixture(autouse=True)
def _here(monkeypatch):
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(()))
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.holder(url))


def said(tool, **args):
    return json.loads(tool(**args))


# -- a screen in words -----------------------------------------------------------------------------


def checked(where, universe=None, run=None):
    return spec.check({"name": "S", "where": where, "target": None,
                       "universe": universe or {"kind": "fno_stocks"},
                       "run": run or {"on": "close", "tf": 15}})["where"]  # fmt: skip


RSI = {"left": {"ind": "rsi"}, "op": "crosses_above", "right": {"num": "60"}}
VOLUME = {"left": {"field": "volume"}, "op": "gt",
          "right": {"math": "mul", "args": [{"ind": "sma", "p": {"source": "volume"}}, {"num": "2"}]}}  # fmt: skip


@pytest.mark.parametrize(
    ("where", "words"),
    [
        (RSI, "RSI 14 on 15-min candles crosses above 60"),
        ({"all": [RSI, VOLUME]},
         "all of: RSI 14 on 15-min candles crosses above 60; Volume on 15-min candles is above "
         "(SMA 20 volume on 15-min candles times 2)"),
        ({"any": [RSI, {"not": VOLUME}]},
         "any of: RSI 14 on 15-min candles crosses above 60; not (Volume on 15-min candles is "
         "above (SMA 20 volume on 15-min candles times 2))"),
        ({"left": {"field": "close", "at": {"ago": 1}}, "op": "within_pct",
          "right": {"field": "year_high"}, "args": {"pct": "2"}},
         "Close on 15-min candles, 1 candle ago is within 2% of 52-week high"),
        ({"left": {"field": "gap_pct"}, "op": "between", "args": {"low": "1", "high": "3"}},
         "Opening gap % is between 1 and 3"),
        ({"left": {"ind": "ema", "p": {"length": 50}, "tf": DAY}, "op": "rising", "args": {"n": 3}},
         "EMA 50 on day candles is rising for 3 candles"),
        ({"left": {"ind": "pattern"}, "op": "is", "args": {"name": "bullish_engulfing"}},
         "Candle pattern on 15-min candles is bullish engulfing"),
        ({"all": [RSI, {**VOLUME, "on": False}]},
         "all of: RSI 14 on 15-min candles crosses above 60; Volume on 15-min candles is above "
         "(SMA 20 volume on 15-min candles times 2) (switched off)"),
    ],
)  # fmt: skip
def test_a_screens_conditions_read_as_its_page_shows_them(where, words):
    assert screenwords.conditions(checked(where)) == words


def test_every_ready_made_screen_can_be_said():
    from sudarshan.screener import presets

    for item in presets.PRESETS:
        try:
            stored = presets.use(item.key, futures_followed=True)
        except presets.Unavailable:
            continue
        fields = stored.get("spec", stored)
        text = screenwords.conditions(fields["where"])
        assert text and "None" not in text and "_" not in text, (item.key, text)


def test_open_interest_and_options_in_words():
    futures = {"kind": "index_futures"}
    build = {"left": {"oi": "buildup"}, "op": "is", "args": {"name": "long_buildup"}}
    assert screenwords.conditions(checked(build, futures)) == (
        "OI build-up over the day is long build-up"
    )
    pcr = {"left": {"opt": "pcr", "underlying": "NIFTY"}, "op": "lt", "right": {"num": "0.8"}}
    assert screenwords.conditions(checked(pcr)) == "PCR of NIFTY is below 0.8"


# -- a draft from a sentence (D1) -------------------------------------------------------------------


def test_the_language_names_everything_the_checker_takes_and_its_example_is_a_screen():
    from sudarshan.screener import catalog as cat

    text = drafts.screener_language()
    figures = json.loads(text)["figures"]
    assert len(text) < 14_000
    assert set(figures["fields"]) == set(cat.FIELDS)
    assert set(figures["indicators"]) == set(cat.IND)
    assert set(figures["operators"]) == set(cat.OPS)
    assert set(cat.UNIVERSES) < set(figures["universe"])
    assert figures["indicators"]["rsi"] == "RSI: p length 14 (2 to 200)"
    assert figures["operators"]["between"] == "Is between (args low, high)"
    said_of_runs = json.dumps(figures["run"])
    assert all(f'\\"on\\": \\"{name}\\"' in said_of_runs for name in cat.RUN_ON)
    assert f"{', '.join(map(str, cat.RUN_TFS[:-1]))} or {cat.RUN_TFS[-1]} minutes" in said_of_runs
    assert f'"tf": {", ".join(map(str, cat.RUN_TFS))}, "D" or "W"' in figures["candles"]
    assert set(figures["open interest"]["window kind"]) == set(cat.OI_WINDOWS)
    assert not {n for n, words in figures["open interest"]["window kind"].items() if n == words}
    assert set(figures["options"]) == set(cat.OPT)
    assert set(figures.get("breadth", {})) == set(getattr(cat, "BREADTH", {}))
    drafted = said(drafts.screener_draft, screen=json.dumps(figures["example"]))
    assert drafted["figures"]["json"]["name"] == "Volume breakout"


def _one_figure_operands():
    """Every operand that is one figure at a check, each with all it can name, and where."""
    from sudarshan.screener import catalog as cat

    for name in cat.OI_WHATS:
        for kind in cat.OI_WINDOWS:
            yield "fno_futures", {"oi": name, "window": {"kind": kind, "n": 15}}
    for name, item in cat.OPT.items():
        where = "options" if getattr(item, "row", False) else "fno_stocks"
        yield where, {"opt": name, "underlying": "NIFTY", "side": "PE", "strikes": 2,
                      "window": {"kind": "open"}}  # fmt: skip
    for name, item in cat.EVENTS.items():
        yield min(item.universes), {"event": name}
    for name in getattr(cat, "BREADTH", {}):
        yield "fno_stocks", {"breadth": name}


@pytest.mark.parametrize(("where", "left"), _one_figure_operands())
def test_every_figure_the_language_names_can_be_drafted_and_is_said_in_words(where, left):
    """A figure the screener gains is drafted and read out too, or this fails."""
    condition = {"left": left, "op": "gt", "right": {"num": "0"}}
    if left.get("oi") == "buildup":
        condition = {"left": left, "op": "is", "args": {"name": "long_buildup"}}
    universe = {"kind": where} | ({"underlying": "NIFTY"} if where == "options" else {})
    got = said(drafts.screener_draft, screen=json.dumps(
        {"name": "One", "universe": universe, "run": {"on": "close", "tf": 15},
         "where": {"all": [condition]}}))  # fmt: skip
    words = got.get("figures", {}).get("conditions", got)
    name = next(iter(left.values()))
    assert isinstance(words, str) and "{" not in words and "_" not in words, (name, words)


def test_a_draft_is_the_compilers_own_form_in_words_and_nothing_is_asked_or_saved(monkeypatch):
    monkeypatch.setattr(ring, "ask", lambda *a, **k: pytest.fail("a draft asks no service"))
    got = said(drafts.screener_draft, screen=json.dumps(
        {"name": "RSI up", "universe": {"kind": "fno_stocks"}, "where": RSI}))  # fmt: skip
    figures = got["figures"]
    assert got["about"] == "A draft of a screen called RSI up. Nothing was saved."
    assert figures["conditions"] == "RSI 14 on 15-min candles crosses above 60"
    assert figures["looks at"] == "F&O stocks · 15-min"
    assert figures["ranked by"] == "% change from the previous close on day candles, highest first"
    assert "15-min candles" in figures["history it needs before it is ready"]
    assert figures["json"] == spec.check(figures["json"])  # complete, as the screener keeps it
    assert figures["json"]["target"] is None  # it would fill no list
    assert "presses New, then Paste a draft" in got["notes"][0]  # no address set: no link (D35)


@pytest.mark.parametrize(
    ("screen", "words"),
    [
        ({"name": "x", "universe": {"kind": "fno_stocks"}, "where": {
            "left": {"field": "close"}, "op": "gt", "right": {"field": "volume"}}},
         "Not a screen yet, at c1.right: Compare like with like: a price with a price, a volume "
         "with a volume, a % with a %."),
        ({"name": "x"}, "Not a screen yet, at universe: Pick where to look: F&O stocks, futures, a "
         "NIFTY list, option strikes or a watchlist."),
        ([1], "The screen is a JSON object. screener_language gives an example."),
        ("RSI above 60", "The screen is not JSON. screener_language gives an example."),
        ("x" * 13_000, "That is longer than any screen. Write it with fewer conditions."),
    ],
)  # fmt: skip
def test_a_draft_that_cannot_be_says_what_to_put_right(screen, words):
    text = screen if isinstance(screen, str) else json.dumps(screen)
    assert said(drafts.screener_draft, screen=text)["words"] == words


# -- the real screener -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def screens(tmp_path_factory):
    """The real service with two screens: "Breakouts" checked three times today, one not yet."""
    sys.path.insert(0, str(REPO / "sudarshan" / "screener" / "tests"))
    from test_screener_results import judged, record
    from test_screener_runs import NOW, SPEC

    from sudarshan.screener import config
    from sudarshan.screener import store as store_module
    from sudarshan.screener.service import Service
    from sudarshan.screener.store import OWNER, ScreenerStore

    here = tmp_path_factory.mktemp("screener")
    settings = config.Settings.from_env({
        "SUDARSHAN_SCREENER": "on", "SUDARSHAN_SCREENER_STATE_DIR": str(here),
        "SUDARSHAN_DEPLOYED_TAG_FILE": str(here / "tag"),
        "SUDARSHAN_NSE_HOLIDAYS_FILE": str(here / "none.txt"),
        "SUDARSHAN_NSE_EXTRA_DAYS_FILE": str(here / "none2.txt")})  # fmt: skip
    svc = Service(settings, fernet_for(PEPPER, SCREENER_API_INFO), jobs={})
    svc.store = ScreenerStore(here / "screener.db")
    svc.clock = lambda: NOW
    stored = spec.check(SPEC)
    made = svc.store.write(OWNER, lambda tx: tx.screen_insert("Breakouts", stored, "active", NOW))
    svc.store.write(OWNER, lambda tx: tx.screen_insert("Quiet one", stored, "paused", NOW))
    record(svc, made, 1, judged({"AAA": 100, "BBB": 200}))
    record(svc, made, 2, judged({"AAA": 100, "BBB": 200, "CCC": 300}))
    record(svc, made, 3, judged({"AAA": 100, "CCC": 300}, missed=("BBB",)))
    running = Running(svc.api)
    yield running, NOW
    running.close()
    svc.store.close()
    store_module.stop()


@pytest.fixture
def screened(screens, monkeypatch):
    running, now = screens
    monkeypatch.setenv("SUDARSHAN_SCREENER_API_URL", running.url)
    monkeypatch.setattr(screener, "now_ms", lambda: now)
    monkeypatch.setattr(screener, "today", lambda: date(2026, 10, 28))


def test_every_screen_with_what_it_matches_now(screened):
    got = said(screener.screener_list)
    first, second = sorted(got["rows"], key=lambda row: row["screen"])
    assert (first["screen"], first["is"], first["looks at"]) == (
        "Breakouts", "Active", "F&O stocks · 15-min",
    )  # fmt: skip
    assert first["matches now"] == "2" and first["came in today"] == "3"
    assert second["is"] == "Paused" and got["figures"]["screener"]
    assert any(line.endswith("CCC came into Breakouts") for line in got["figures"]["latest today"])


def test_one_screens_matches_best_first_with_the_conditions_in_words(screened):
    got = said(screener.screener_results, screen="break")
    figures = got["figures"]
    assert figures["conditions"] == "Close on 15-min candles is above 100"
    assert figures["matches"] == "2" and figures["checked at"] and figures["candle"]
    assert [(r["rank"], r["symbol"], r["price at the check"]) for r in got["rows"]] == [
        (1, "CCC", "₹300.00"), (2, "AAA", "₹100.00"),
    ]  # fmt: skip
    assert got["rows"][0]["change on the day"] == "+233.33%"
    assert "A price here is the one at the check: get_quote has the price now." in got["notes"]


def test_an_earlier_check_of_today_and_a_time_there_was_none(screened):
    latest = said(screener.screener_results, screen="Breakouts")["figures"]["checked at"]
    runs = ring.ask("screener", "runs", {"id": 1, "limit": 100})["runs"]
    times = [screener.fmt.when(run["at"], date(2026, 10, 28)) for run in runs]
    assert times[0] == latest and len(times) == 3
    second = said(screener.screener_results, screen="Breakouts", check=times[1])
    assert [r["symbol"] for r in second["rows"]] == ["CCC", "BBB", "AAA"]
    none = said(screener.screener_results, screen="Breakouts", check="23:10")
    assert none["words"].startswith("Breakouts was not checked at 23:10 today. Its last checks")


def test_a_screen_not_checked_yet_and_one_that_is_not_there(screened):
    got = said(screener.screener_results, screen="Quiet")
    assert got["about"] == "Quiet one has not been checked yet." and "rows" not in got
    assert said(screener.screener_results, screen="gold")["words"] == (
        "There is no one screen called that. The screens are: Breakouts, Quiet one."
    )


# -- the real TRINETRA reader ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def signals(tmp_path_factory):
    sys.path.insert(0, str(REPO / "sudarshan" / "signals" / "tests"))
    from signals_fakes import AT, KEYS, Box, document, free_port, reading, settings_for, until

    from sudarshan.signals.service import Service

    here, port = tmp_path_factory.mktemp("signals"), free_port()
    box, loop, ready = Box(here / "in"), asyncio.new_event_loop(), threading.Event()
    svc = Service(settings_for(here, port), KEYS, hooks={}, jobs={}, letterbox=box.reader,
                  scan_s=0.02, setup_every_s=0.05)  # fmt: skip
    svc.clock = lambda: AT + 60_000
    alert = {"id": "a-1", "module": "regime", "instrument": "NIFTY", "level": "watch",
             "title": "Distribution goes on", "text": "Invented.", "lang": "en"}  # fmt: skip

    async def life():
        task = asyncio.create_task(svc.run())
        await until(lambda: svc.state == "running")
        box.drop(document(alerts=[alert], signals=[
            reading(levels={"trigger": 25900.0, "invalid": 26120.0},
                    inputs=[{"name": "FII index futures, net", "value": "-1.2 lakh contracts"}]),
            reading("gap_bias", "BANKNIFTY", bias="bull", label="Gap up", quality="degraded",
                    horizon="open", confidence=0.55)]), written_ms=AT)  # fmt: skip
        await until(lambda: svc.last is not None)
        ready.set()
        await task

    thread = threading.Thread(target=lambda: loop.run_until_complete(life()), daemon=True)
    thread.start()
    assert ready.wait(20)
    yield f"http://127.0.0.1:{port}"
    loop.call_soon_threadsafe(svc.stop)
    thread.join(20)
    loop.close()


@pytest.fixture
def published(signals, monkeypatch):
    monkeypatch.setenv("SUDARSHAN_SIGNALS_API_URL", signals)
    monkeypatch.setattr(trinetra, "today", lambda: date(2026, 11, 16))


def test_trinetras_readings_under_how_fresh_they_are(published):
    got = said(trinetra.trinetra_readings)
    assert got["read_at"] == "16 Nov 2026, 09:16:12 IST"
    assert got["figures"]["how fresh"] == "TRINETRA · updated 09:15:12"
    assert got["figures"]["its latest alerts"] == ["09:15 Watch: Distribution goes on"]
    regime, gap = got["rows"]
    assert (regime["index"], regime["reading"], regime["leans"], regime["confidence"]) == (
        "NIFTY", "DRISHTI: FII distribution", "bearish", "0.71",
    )  # fmt: skip
    assert regime["levels"] == "trigger 25,900.00, invalid 26,120.00"
    assert regime["rests on"] == ["FII index futures, net: -1.2 lakh contracts"]
    assert regime["why"] == "Banaya hua."  # the owner's language, as his page shows it
    assert gap["reading"] == "PRABHAT: Gap up" and "incomplete data" in gap["careful"]


def test_what_changed_and_one_kind_of_it(published):
    got = said(trinetra.trinetra_changes)
    assert {row["what"] for row in got["rows"]} == {
        "First reading: DRISHTI", "First reading: PRABHAT",
    }  # fmt: skip
    only = said(trinetra.trinetra_changes, index="NIFTY", reading_of="regime")
    assert [row["to"] for row in only["rows"]] == ["FII distribution"]
    assert said(trinetra.trinetra_changes, index="NIFTY", reading_of="gap")["rows"] == []
    assert said(trinetra.trinetra_changes, reading_of="moon")["words"].startswith(
        "TRINETRA's kinds of reading are: regime (DRISHTI)"
    )


# -- the server ------------------------------------------------------------------------------------


@pytest.fixture
def report(tmp_path, monkeypatch):
    monkeypatch.setenv("SUDARSHAN_WATCH_STATE_DIR", str(tmp_path))

    def write(age_s=60.0, **over):
        (tmp_path / "report.json").write_text(json.dumps({
            "at": time.time() - age_s, "release": "v0.26.0", "heartbeat": {"state": "sent"},
            "checks": [
                {"name": "openalgo", "level": "fine", "detail": "answers on 127.0.0.1:5000"},
                {"name": "disk", "level": "warning", "detail": "/var/lib/secret-folder at 91%"},
                {"name": "backup", "level": "failing", "detail": "rclone: 10.1.2.3 refused"},
                {"name": "service_family", "level": "off", "detail": ""},
                {"name": "later_check", "level": "warning", "detail": ""},
            ], **over}), encoding="utf-8")  # fmt: skip

    return write


def test_the_servers_checks_what_needs_the_owner_first(report):
    report()
    got = said(server.server_health)
    assert got["figures"] == {"release": "v0.26.0", "not working": "1", "to look at": "2",
                              "switched off": "1", "fine": "1"}  # fmt: skip
    assert got["rows"] == [
        {"check": "nightly backup", "state": "not working"},
        {"check": "disk space", "state": "to look at"},
        {"check": "a server check", "state": "to look at"},
        {"check": "family view", "state": "switched off"},
    ]
    whole = json.dumps(got)
    assert "127.0.0.1" not in whole and "secret-folder" not in whole and "10.1.2.3" not in whole


def test_what_is_only_looked_at_in_market_hours_is_not_switched_off_in_the_evening(report):
    """E85: the owner's first question from Claude, 31 Dec 19:54, was answered "Upstox login: switched
    off". The login, the feed's connection and the instrument list are looked at in market hours."""
    names = ("login", "feed", "instrument_list", "service_family", "openalgo")
    levels = ("off", "off", "off", "off", "fine")
    report(checks=[{"name": n, "level": level} for n, level in zip(names, levels, strict=True)])
    got = said(server.server_health)
    resting = "not looked at while the market is closed"
    assert got["figures"] == {"release": "v0.26.0", "switched off": "1", resting: "3", "fine": "1"}
    assert [(row["check"], row["state"]) for row in got["rows"]] == [
        ("family view", "switched off"),
        ("Upstox login", resting),
        ("price feed's connection", resting),
        ("instrument list", resting),
    ]


def test_the_day_the_upstox_token_is_valid_until_is_a_figure(report):
    """E96: the token's check carries the instant the token says it ends, and the owner can ask
    for the day. 1818477000 is 17 Aug 2027 at 10:00 in India, a Tuesday."""
    token = {"name": "analytics_token", "level": "fine",
             "facts": {"when": "1793770000", "ends": "1818477000"}}  # fmt: skip
    report(checks=[{"name": "openalgo", "level": "fine"}, token])
    got = said(server.server_health)
    assert got["figures"] == {"release": "v0.26.0", "fine": "2",
                              "Upstox read-only token valid until": "Tue 17 Aug 2027"}  # fmt: skip
    assert "1818477000" not in json.dumps(got)
    # The day is India's: ten past midnight there on the 17th is still the 16th in UTC.
    token["facts"]["ends"] = "1818441600"
    report(checks=[token])
    assert said(server.server_health)["figures"][server.TOKEN_UNTIL] == "Tue 17 Aug 2027"
    # No such fact, or one that is not an instant: the figure is left out, never guessed.
    for facts in ({"when": "1793770000"}, {"ends": "soon"}, {"ends": 1818477000}, {"ends": "5"},
                  {"ends": "-181847700"}, {"ends": "181847700"}, {"ends": "9" * 11}, None, "x"):  # fmt: skip
        report(checks=[{"name": "analytics_token", "level": "fine", "facts": facts}])
        assert said(server.server_health)["figures"] == {"release": "v0.26.0", "fine": "1"}
    # Another check's fact of that name is not the token's.
    report(checks=[{"name": "certificate", "level": "fine", "facts": {"ends": "1818477000"}}])
    assert server.TOKEN_UNTIL not in said(server.server_health)["figures"]


def test_an_old_report_says_so_and_a_missing_one_is_not_a_healthy_server(report, tmp_path):
    report(age_s=3_600)
    old = said(server.server_health)
    assert old["notes"][0].startswith("The server check has not looked since then")
    (tmp_path / "report.json").unlink()
    got = said(server.server_health)
    assert got["available"] is False and got["words"].startswith(
        "The server check has not reported"
    )
    # "the server watch" keeps the owner's stops (M5.20): "the watch has stopped" is not said here
    assert "watch" not in json.dumps([old, got]).lower()
