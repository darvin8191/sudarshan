"""TRINETRA's regime at each trade's entry (J1, J2): kept once a trade from what was in effect at
that moment, "not known" where nothing fresh stood, silent while the view is switched off, and the
results split by it with how many trades each group has. The signals service is a stand-in on
127.0.0.1 that answers ``state_at`` from a timeline; every value is invented."""

from __future__ import annotations

import sqlite3

import pytest
from journal_fakes import PEPPER, trade_row
from test_journal_capture import DAY, STOCK, Rig, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_reports import call
from test_journal_signals_ro import FakeSignals
from test_journal_unseen import record

from sudarshan.journal import context, migrate, migrations, store
from sudarshan.journal.core import kinds
from sudarshan.journal.signals_ro import SignalsReader
from sudarshan.journal.store import JournalStore, Scope
from sudarshan.vault import SIGNALS_JOURNAL_INFO, fernet_for

OWNER = Scope.owner()
UP, RANGE = ("MARKUP", "Mark-up"), ("RANGE", "Sideways")


class Timeline(FakeSignals):
    """``state_at`` from ``spans``: (from, until, NIFTY's regime, BANKNIFTY's), each a pair of a
    state and its label, or None for a module that had lapsed; outside every span nothing stood."""

    spans: tuple = ()

    @property
    def answer(self):
        ts = self.asked[-1]["args"]["ts"] if self.asked else 0
        for start, until, *found in self.spans:
            if start <= ts < until:
                return {"status": "success", "data": {"ts_ms": ts, "fresh": True, "readings": [
                    {"module": module, "instrument": name, "state": (pair or UP)[0],
                     "label": (pair or UP)[1], "bias": "bull", "confidence": 0.712,
                     "since_ms": start, "lapsed": pair is None}
                    for name, pair in zip(("NIFTY", "BANKNIFTY"), found, strict=True)
                    for module in ("gap_bias", "regime")
                ]}}  # fmt: skip
        return {"status": "success", "data": {"ts_ms": ts, "fresh": False, "readings": []}}

    @answer.setter
    def answer(self, value):
        pass  # the stand-in's own default


@pytest.fixture
def rig(tmp_path, files):  # noqa: F811
    made, fake = Rig(tmp_path, files), Timeline()
    fake.spans = (
        (ist_ms(DAY, "09:15:00"), ist_ms(DAY, "11:00:00"), UP, RANGE),
        (ist_ms(DAY, "11:00:00"), ist_ms(DAY, "12:00:00"), RANGE, None),
    )
    object.__setattr__(made.svc.settings, "signals", True)
    made.svc.parts["signals"] = SignalsReader(
        fake.start(), fernet_for(PEPPER, SIGNALS_JOURNAL_INFO)
    )
    made.signals = fake
    yield made
    fake.stop()
    made.stop()


def share(rig, trade, at, qty=10, out=None, **more):
    """An intraday trade of a share, opened at ``at`` and closed at ``out``."""
    row = {"key": STOCK["token"], "symbol": "ACME", "product": "I", "qty": qty}
    rows = [trade_row(trade, "o" + trade, side="BUY", price_u=2_500_000, at=ist_ms(DAY, at), **row)]
    if out is not None:
        rows.append(trade_row(trade + "x", "x" + trade, side="SELL", price_u=2_510_000,
                              at=ist_ms(DAY, out), **row, **more))  # fmt: skip
    return rows


def fill(rig, clock="14:00:00", **more):
    rig.now = ist_ms(DAY, clock)
    return scenario(rig, lambda: context.fill(rig.svc, rig.now, **more))


def sheet(rig, trip_id):
    return call(rig, "trip_get", id=trip_id)["context"]


def test_a_trades_regime_is_the_one_in_effect_at_its_entry_and_is_asked_once(rig):
    record(rig, [*share(rig, "a", "10:05:00", out="10:30:00"), *share(rig, "b", "11:20:00")])
    first, second = sorted(call(rig, "trips"), key=lambda t: t["opened_ms"])
    assert sheet(rig, first["id"]) is None  # not asked yet: nothing is said
    assert fill(rig) == 2
    assert sheet(rig, first["id"]) == {
        "instrument": "NIFTY", "known": True, "label": "Mark-up", "bias": "bull",
        "confidence": "0.71",
    }  # fmt: skip
    assert sheet(rig, second["id"])["label"] == "Sideways"
    assert sorted(m["args"]["ts"] for m in rig.signals.asked) == [
        first["opened_ms"], second["opened_ms"],
    ]  # fmt: skip
    assert {m["op"] for m in rig.signals.asked} == {"state_at"}
    assert fill(rig) == 0 and len(rig.signals.asked) == 2  # once a trade


def test_an_entry_with_nothing_fresh_is_not_known_and_stays_so(rig):
    record(rig, share(rig, "a", "13:10:00"))  # TRINETRA had published nothing since 12:00
    (trip,) = call(rig, "trips")
    assert fill(rig) == 1
    assert sheet(rig, trip["id"]) == {
        "instrument": "NIFTY", "known": False, "label": None, "bias": None, "confidence": None,
    }  # fmt: skip
    rig.signals.spans = ((0, 10**13, UP, UP),)  # a later look would find something: not asked
    assert fill(rig) == 0 and sheet(rig, trip["id"])["known"] is False


def test_an_entry_of_the_last_two_minutes_waits(rig):
    record(rig, share(rig, "a", "10:05:00"))
    assert fill(rig, "10:06:30") == 0 and rig.signals.asked == []
    assert fill(rig, "10:07:01") == 1


@pytest.mark.parametrize(("exchange", "symbol", "index"), [
    ("NFO", "NIFTY25NOV2625000CE", "NIFTY"), ("NFO", "BANKNIFTY25NOV26FUT", "BANKNIFTY"),
    ("NFO", "FINNIFTY25NOV2624000PE", "NIFTY"), ("NSE", "ACME", "NIFTY"),
    ("BFO", "SENSEX26NOV2685000CE", "NIFTY"), ("MCX", "CRUDEOIL18NOV26FUT", None),
    ("CDS", "USDINR27NOV26FUT", None),
])  # fmt: skip
def test_which_index_a_trade_is_set_beside(exchange, symbol, index):
    assert context.instrument_of({"exchange": exchange, "symbol": symbol}) == index


def test_a_lapsed_reading_is_not_in_effect(rig):
    answer = {"fresh": True, "readings": [
        {"module": "regime", "instrument": "BANKNIFTY", "state": "X", "label": "X", "lapsed": True},
        {"module": "gap_bias", "instrument": "NIFTY", "state": "Y", "label": "Y", "lapsed": False},
    ]}  # fmt: skip
    for name in ("NIFTY", "BANKNIFTY"):
        assert context.reading_of(answer, name)["state"] is None


def test_switched_off_nothing_is_asked_and_nothing_kept_before_is_shown(rig):
    record(rig, share(rig, "a", "10:05:00", out="10:30:00"))
    (trip,) = call(rig, "trips")
    fill(rig)
    assert sheet(rig, trip["id"]) and call(rig, "analytics", period="all")["by_regime"]
    object.__setattr__(rig.svc.settings, "signals", False)
    asked = len(rig.signals.asked)
    record(rig, [*share(rig, "a", "10:05:00", out="10:30:00"), *share(rig, "b", "11:20:00")])
    assert fill(rig) == 0 and len(rig.signals.asked) == asked
    assert sheet(rig, trip["id"]) is None
    assert call(rig, "analytics", period="all")["by_regime"] is None


def test_a_service_that_does_not_answer_leaves_the_trades_waiting(rig):
    record(rig, share(rig, "a", "10:05:00"))
    url = rig.svc.parts["signals"].url
    rig.svc.parts["signals"].url = "http://127.0.0.1:9"  # nobody listens there
    assert fill(rig) == 0
    rig.svc.parts["signals"].url = url
    assert fill(rig) == 1


def test_a_trade_rebuilt_from_history_has_a_day_and_no_time_so_nothing_is_asked(rig):
    record(rig, share(rig, "a", "10:05:00"))
    (trip,) = call(rig, "trips")
    with sqlite3.connect(rig.svc.store.path) as conn:
        conn.execute("UPDATE fill SET source = 'history'")
    assert fill(rig) == 1 and rig.signals.asked == []
    assert sheet(rig, trip["id"])["known"] is False


def test_an_old_journal_is_asked_about_a_round_at_a_time(rig):
    record(rig, [row for n in range(5) for row in
                 share(rig, f"t{n}", f"10:{10 + n * 4}:00", out=f"10:{12 + n * 4}:00")])  # fmt: skip
    assert [fill(rig, most=2) for _ in range(4)] == [2, 2, 1, 0]


def test_the_results_by_regime_say_how_many_trades_each_group_has(rig):
    record(rig, [
        *share(rig, "a", "10:05:00", out="10:10:00"), *share(rig, "b", "10:20:00", out="10:25:00"),
        *share(rig, "c", "11:20:00", out="11:30:00"), *share(rig, "d", "13:10:00", out="13:20:00"),
    ])  # fmt: skip
    fill(rig)
    split = call(rig, "analytics", period="all")["by_regime"]
    assert [(row["name"], row["metrics"]["trips"]) for row in split["rows"]] == [
        ("Mark-up", 2), ("Sideways", 1),
    ]  # fmt: skip
    assert split["without"] == 1 and split["few"] == kinds.LIMITS["few_trades"] == 20
    whole = call(rig, "analytics", period="all")["metrics"]
    assert whole["trips"] == sum(r["metrics"]["trips"] for r in split["rows"]) + split["without"]


def test_two_labels_of_one_state_are_one_group_named_as_the_newest():
    rows = [{"id": n, "net_paise": 100, "charges_paise": 0, "gross_paise": 100, "side": "long",
             "hold_s": 60, "close_day": DAY, "strategy": "", "strategy_override": None}
            for n in (1, 2)]  # fmt: skip
    contexts = {1: {"state": "MARKUP", "label": "Mark-up", "at_ms": 5},
                2: {"state": "MARKUP", "label": "Up move", "at_ms": 9}}  # fmt: skip
    (row,) = context.split(rows, contexts)["rows"]
    assert row["name"] == "Up move" and row["metrics"]["trips"] == 2


def test_a_trade_that_goes_takes_its_context_along(rig):
    record(rig, share(rig, "a", "10:05:00"))
    (trip,) = call(rig, "trips")
    fill(rig)
    rig.svc.store.write(OWNER, lambda tx: tx.trip_forget(trip["id"]))
    assert rig.svc.store.read(OWNER, lambda tx: tx.contexts_of([trip["id"]])) == {}


def test_step_11_adds_an_empty_table_to_a_kept_journal(tmp_path, capsys):
    path = tmp_path / store.DB_FILENAME
    engine = store.engine(path)
    try:
        migrations.migrate(engine, migrations.STEPS[:10])
    finally:
        engine.dispose()
    assert migrate.main(["--status", "--path", str(path)]) == 0
    assert "pending: [11" in capsys.readouterr().out
    opened = JournalStore(path, now=1)
    try:
        assert opened.applied == [n for n, _ in migrations.STEPS if n > 10]
        assert opened.read(OWNER, lambda tx: tx.contexts_of([1])) == {}
    finally:
        opened.close()
        store.stop()
