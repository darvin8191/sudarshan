"""The futures list of the build-up board (M11.11, N6.3): who may read it, and what it lists.

The master is a synthetic one and the calendar is a table of stop times given by the test; nothing
is read from Upstox (there is no client to call) and every symbol is made up.
"""

from __future__ import annotations

import gc

import pytest
from options_master import Row, Snap
from test_options_bridge import OWNER, PASSWORD, VIEWER, make_app, sign_in

from database import user_db
from sudarshan.options import futures, words
from sudarshan.watchlists import master, search

PATH = "/sudarshan/options/api/futures"
DAY = 86_400_000
NOW = 1_796_000_000_000
INDICES = frozenset({"NIFTY", "SENSEX"})
#: When each expiry's contracts stop: the first has ended, the others have not.
STOPS = {"2026-11-24": NOW - 1, "2026-12-29": NOW + 20 * DAY, "2027-01-26": NOW + 48 * DAY}
DATES = {"2026-11-24": "24-NOV-26", "2026-12-29": "29-DEC-26", "2027-01-26": "26-JAN-27"}


def fut(underlying: str, iso: str, exchange: str = "NFO") -> Row:
    day, month, year = DATES[iso].split("-")
    symbol = f"{underlying}{day}{month}{year}FUT"
    return Row(symbol=symbol, name=symbol, exchange=exchange, instrumenttype="FUT",
               underlying=underlying, expiry=DATES[iso], strike=None, lotsize=10, tick_size=0.05,
               token=f"{exchange}|{symbol}")  # fmt: skip


def rows() -> list[Row]:
    return [
        fut("ZEDCO", "2026-12-29"), fut("ZEDCO", "2027-01-26"), fut("ZEDCO", "2026-11-24"),
        fut("ACME", "2026-11-24"), fut("ACME", "2026-12-29"),
        fut("NIFTY", "2026-12-29"), fut("NIFTY", "2027-01-26"),
        fut("SENSEX", "2026-12-29", "BFO"),
        fut("ACME", "2026-12-29", "BFO"),  # a stock future on BFO: not followed
        fut("GONE", "2026-11-24"),  # its only contract has stopped: left out
        Row(symbol="ACME", name="Acme Works", exchange="NSE", instrumenttype="EQ",
            underlying=None, expiry=None, strike=None, lotsize=1, tick_size=0.05,
            token="NSE_EQ|INE000A01018"),
    ]  # fmt: skip


def stops_of(dates, exchange):
    return {iso: STOPS[iso] for iso in dates}


@pytest.fixture(scope="module")
def users():
    user_db.Base.metadata.create_all(user_db.engine)
    user_db.User.query.delete()
    user_db.db_session.commit()
    user_db.add_user(OWNER, "owner@example.invalid", PASSWORD, is_admin=True)
    user_db.add_user(VIEWER, "viewer@example.invalid", PASSWORD, is_admin=False)
    user_db.db_session.remove()


@pytest.fixture
def world(monkeypatch, users):
    import utils.session as user_session

    held = {"rows": rows()}

    def snap():
        every = held["rows"]
        by_ex: dict = {}
        for r in every:
            by_ex.setdefault(r.exchange, []).append(r)
        return Snap(by_exchange={k: tuple(v) for k, v in by_ex.items()},
                    by_symbol_exchange={(r.symbol, r.exchange): r for r in every},
                    by_token={r.token: r for r in every}, session_start=None)  # fmt: skip

    monkeypatch.setattr(user_session, "session_ended_elsewhere", lambda: False)
    monkeypatch.setattr(master, "openalgo_snapshot", snap)
    monkeypatch.setattr(futures, "_closes", stops_of)
    monkeypatch.setattr(futures, "_indices", lambda: INDICES)
    monkeypatch.setattr(futures, "now_ms", lambda: NOW)
    # The stop of a day is the table's, whatever the regime of that day would say.
    from sudarshan.watchlists import dynamic

    monkeypatch.setattr(dynamic, "close_ms", lambda iso, closes=None, **kw: (closes or {})[iso])
    master.shared().drop()
    yield held
    master.shared().drop()
    gc.collect()


def data(answer):
    assert answer.status_code == 200, answer.get_json()
    body = answer.get_json()
    assert body["status"] == "success"
    assert answer.headers["Cache-Control"] == "no-store"
    return body["data"]


# -- who may read ------------------------------------------------------------------------------
def test_no_session_and_a_family_phone_are_refused(world):
    anonymous = make_app().test_client()
    refused = anonymous.get(PATH)
    assert refused.status_code == 401
    assert refused.get_json() == {"status": "error", "message": words.SESSION}
    anonymous.set_cookie("__Host-sudarshan_family", "a-viewer-session")
    assert anonymous.get(PATH).status_code == 401


def test_a_viewer_session_is_refused_and_is_told_no_contract(world):
    viewer = sign_in(make_app().test_client(), VIEWER)
    refused = viewer.get(PATH)
    assert refused.status_code == 403
    assert refused.get_json() == {"status": "error", "message": words.OWNER_ONLY}
    assert b"FUT" not in refused.data


def test_the_route_only_reads(world):
    owner = sign_in(make_app().test_client())
    for method in (owner.post, owner.put, owner.delete, owner.patch):
        assert method(PATH).status_code == 405


# -- what it lists -----------------------------------------------------------------------------
def test_the_nearest_future_still_trading_of_each_underlying_indices_first(world):
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert got["state"] == "ok" and got["words"] is None
    assert got["left_out"] == 0 and got["now"] == NOW
    assert got["futures"] == [
        {"symbol": "NIFTY29DEC26FUT", "exchange": "NFO", "underlying": "NIFTY",
         "expiry": "2026-12-29", "index": True},
        {"symbol": "SENSEX29DEC26FUT", "exchange": "BFO", "underlying": "SENSEX",
         "expiry": "2026-12-29", "index": True},
        # ACME's November contract has stopped, so December is its nearest; BFO's is not followed.
        {"symbol": "ACME29DEC26FUT", "exchange": "NFO", "underlying": "ACME",
         "expiry": "2026-12-29", "index": False},
        {"symbol": "ZEDCO29DEC26FUT", "exchange": "NFO", "underlying": "ZEDCO",
         "expiry": "2026-12-29", "index": False},
    ]  # fmt: skip
    assert all("GONE" not in each["symbol"] for each in got["futures"])


def test_a_contract_stops_being_the_nearest_the_moment_its_last_session_ends(world, monkeypatch):
    monkeypatch.setattr(futures, "now_ms", lambda: STOPS["2026-12-29"])
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert [each["symbol"] for each in got["futures"]] == ["NIFTY26JAN27FUT", "ZEDCO26JAN27FUT"]


def test_from_an_expiry_days_close_the_next_contract_is_marked_rolled(world, monkeypatch):
    """Review L5: the last session's record holds the contract that stopped today, so the next
    month's has no figure until the next close; the board is told which ones."""
    from datetime import datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    evening = int(datetime(2026, 12, 29, 15, 45, tzinfo=ist).timestamp() * 1000)
    monkeypatch.setitem(STOPS, "2026-12-29", evening - 15 * 60_000)
    monkeypatch.setitem(STOPS, "2027-01-26", evening + 28 * DAY)
    monkeypatch.setattr(futures, "now_ms", lambda: evening)
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert [(each["symbol"], each.get("rolled")) for each in got["futures"]] == [
        ("NIFTY26JAN27FUT", True), ("ZEDCO26JAN27FUT", True)]  # fmt: skip
    # the next morning nothing is marked: the record then holds the new contract
    monkeypatch.setattr(futures, "now_ms", lambda: evening + 18 * 3_600_000)
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert all("rolled" not in each for each in got["futures"]) and len(got["futures"]) == 2


def test_the_list_is_held_to_the_cap_and_says_how_many_it_left_out(world, monkeypatch):
    monkeypatch.setattr(futures, "CAP", 3)
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert len(got["futures"]) == 3 and got["left_out"] == 1
    assert [each["underlying"] for each in got["futures"]] == ["NIFTY", "SENSEX", "ACME"]


def test_the_cap_is_the_one_the_phone_already_follows():
    assert futures.CAP == 250


def test_no_master_yet_and_no_futures_are_sentences(world, monkeypatch):
    world["rows"] = [r for r in rows() if r.instrumenttype != "FUT"]
    master.shared().drop()
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert got == {"state": "none", "words": words.NO_FUTURES, "futures": [], "left_out": 0,
                   "now": NOW}  # fmt: skip
    monkeypatch.setattr(master.Master, "index", lambda self: None)
    got = data(sign_in(make_app().test_client()).get(PATH))
    assert got["state"] == "unavailable" and got["words"] == words.FUTURES_NOT_LOADED


def test_a_failure_inside_the_read_is_a_sentence_never_the_error_s_text(world, monkeypatch):
    def broken(*args):
        raise RuntimeError("calendar table locked")

    monkeypatch.setattr(futures, "_closes", broken)
    answer = sign_in(make_app().test_client()).get(PATH)
    got = data(answer)
    assert got["state"] == "unavailable" and got["words"] == words.FUTURES_FAILED
    assert got["futures"] == [] and "locked" not in answer.get_data(as_text=True)


def test_the_pure_rule_reads_only_what_it_is_given():
    ix = search.build_index(rows())
    asked = []

    def closes(dates, exchange):
        asked.append((exchange, sorted(dates)))
        return stops_of(dates, exchange)

    import sudarshan.watchlists.dynamic as dynamic

    real = dynamic.close_ms
    dynamic.close_ms = lambda iso, closes=None, **kw: (closes or {})[iso]
    try:
        got = futures.nearest(ix, NOW, INDICES, closes)
    finally:
        dynamic.close_ms = real
    # One calendar read an exchange, never one a contract.
    assert [exchange for exchange, _ in asked] == ["NFO", "BFO"]
    assert len(got) == 4
