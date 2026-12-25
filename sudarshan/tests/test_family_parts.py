"""v0.27.0: OpenAlgo's side of what the owner switches on for one member of the family (M8.15, and
every part after it): the sealed door each part has, the note that alone decides whether a member
is given one, and the fields each may answer.

The family service is the internet-facing process, so none of this trusts it: a request it sealed
correctly for a member the owner gave nothing to is refused here.
"""

from __future__ import annotations

import ast
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from family_bridge_app import (
    FAMILY_COOKIE,
    csrf_headers,
    internal_seal,
    login_session,
    note_shares,
    reset_lists,
    reset_users,
)
from family_part_kit import (
    MEMBER,
    OTHER,
    ask,
    bridge,
    data_of,
    give,
    listed,
    now_ms,
    opened,
    privacy_of,
    refused,
    ring_service,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "family" / "tests"))

from family_shapes import assert_shape, names_in  # noqa: E402

from sudarshan.autologin.handoff import NonceBook  # noqa: E402
from sudarshan.family import contract, publish  # noqa: E402
from sudarshan.family.publish import ring  # noqa: E402
from sudarshan.tests.fdwatch import FdWatch  # noqa: E402
from sudarshan.vault import FAMILY_ADMIN_INFO, FAMILY_NUDGE_INFO, PORTFOLIO_API_INFO  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
PARTS = contract.INTERNAL_PARTS
ROWS = [
    listed("INFY", "NSE", "Infosys Limited", "NSE_EQ|INE009A01021"),
    listed("INFY", "BSE", "Infosys Limited", "BSE_EQ|INE009A01021"),
    listed("INFIBEAM", "NSE", "Infibeam Avenues", "NSE_EQ|INE483S01020"),
    listed("NIFTY", "NSE_INDEX", "NIFTY", "NSE_INDEX|Nifty 50", instrumenttype="INDEX"),
    listed("INFY29DEC26FUT", "NFO", "INFY", "NSE_FO|500001", expiry="29-DEC-26",
           instrumenttype="FUT", underlying="INFY", lotsize=400),
    listed("INFY29DEC261500CE", "NFO", "INFY", "NSE_FO|500002", expiry="29-DEC-26",
           instrumenttype="CE", underlying="INFY", strike=1500.0, lotsize=400),
]  # fmt: skip
#: Two expiries still to come and one that is over, whatever the day the suite runs on.
SOON, LATER, OVER = (date.today() + timedelta(days=n) for n in (10, 40, -10))
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def option(day: date, strike: int, side: str, **more):
    made = f"{day.day:02d}{MONTHS[day.month - 1]}{day.year % 100}"
    dashed = f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year % 100}"
    return listed(f"NIFTY{made}{strike}{side}", "NFO", "NIFTY", f"NSE_FO|{day:%m%d}{strike}{side}",
                  expiry=dashed, instrumenttype=side, underlying="NIFTY", strike=float(strike),
                  lotsize=65, **more)  # fmt: skip


ROWS += [option(day, strike, side) for day in (OVER, SOON, LATER)
         for strike in (24_000, 24_050, 24_100) for side in ("CE", "PE")
         if (strike, side) != (24_100, "PE")]  # fmt: skip
#: A request each part takes, by the contract.
SAMPLE = {"symbols": {"q": "INF"}, "chain": {"index": "NIFTY"}, "scans": {}, "scan": {"id": 7},
          "journal": {"period": "week"}, "goals": {}, "regime": {}, "household": {},
          "noted": {"kind": "chart", "ref": "prices"}}  # fmt: skip
#: The switch that opens each part.
OPENS = {"symbols": ("own_list", "own"), "chain": ("chain", "NIFTY"), "scans": ("scan", "7"),
         "scan": ("scan", "7"), "journal": ("journal", "trades"), "goals": ("goal", "7"),
         "household": ("household", "total"),
         "regime": ("regime", "market"), "noted": ("chart", "prices")}  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def _users():
    from database import market_calendar_db

    reset_users()
    market_calendar_db.Base.metadata.create_all(market_calendar_db.engine)


@pytest.fixture
def world(monkeypatch, tmp_path):
    """The bridge, with every service a part asks answering nothing (``test_family_ring.py`` has
    what each part makes of an answer)."""

    def silent(name, op, args=None):
        raise ring.Down(name)

    with opened(monkeypatch, tmp_path, ROWS) as made:
        monkeypatch.setattr(ring, "ask", silent)
        yield made


def as_owner(client) -> dict:
    login_session(client)
    return csrf_headers(client)


def set_switch(world, headers, answer, **fields):
    world.family.answers["share_set"] = answer
    return world.client.post(f"{bridge.API_PREFIX}/share_set", json=fields, headers=headers)


def share_row(share_id: int = 9, **fields) -> dict:
    return {"id": share_id, "kind": "own_list", "ref": "own", "member_id": MEMBER, "role": None,
            "level": "view", "expires_at": None, "created_at": 1, "version": 1, **fields}  # fmt: skip


# ---- the door, the same for every part -------------------------------------------------------------
def test_every_part_has_a_function_a_sample_and_a_switch():
    names = {op.name for op in PARTS}
    assert names == set(publish.parts()) == set(SAMPLE) == set(OPENS)


@pytest.mark.parametrize("op", PARTS, ids=lambda op: op.name)
def test_a_part_answers_only_a_request_this_servers_family_service_sealed(world, op):
    give(*OPENS[op.name])
    good = internal_seal(op=op.name, member_id=MEMBER, **SAMPLE[op.name])
    for header in (*bridge.PROXY_HEADERS, *bridge.BROWSER_HEADERS):
        refused(ask(world.client, op.name, {header: "198.51.100.7"}, blob=good), 404, "not_found")
    for info in (FAMILY_ADMIN_INFO, FAMILY_NUDGE_INFO, PORTFOLIO_API_INFO):
        blob = internal_seal(op=op.name, info=info, **SAMPLE[op.name])
        refused(ask(world.client, op.name, blob=blob), 403, "forbidden")
    for blob in (internal_seal(op="watchlists", list_ids=[1]), b"{}",
                 internal_seal(op=op.name, principal="owner", **SAMPLE[op.name])):  # fmt: skip
        refused(ask(world.client, op.name, blob=blob), 403, "forbidden")
    refused(
        ask(world.client, op.name, blob=b"x" * (bridge.INTERNAL_MAX_BYTES + 1)), 413, "too_large"
    )
    answered = ask(world.client, op.name, blob=good)  # the refusals above never spent its nonce
    assert_shape(data_of(answered), op.res)
    refused(ask(world.client, op.name, blob=good), 403, "forbidden")  # and it opens once


@pytest.mark.parametrize("op", PARTS, ids=lambda op: op.name)
def test_a_family_phone_reaches_no_part(world, op):
    give(*OPENS[op.name])
    for headers in ({"Cookie": FAMILY_COOKIE, "X-Forwarded-For": "198.51.100.7"},
                    {"Cookie": FAMILY_COOKIE}):  # fmt: skip
        response = ask(world.client, op.name, headers, blob=b"{}")
        assert response.status_code in (404, 403)


@pytest.mark.parametrize("op", PARTS, ids=lambda op: op.name)
def test_the_note_alone_decides_whatever_the_request_says(world, op):
    """A correctly sealed request for a member the owner gave nothing to: refused, and so is one
    whose switch is another member's, of another kind, ended, or of a ref the contract lacks."""
    kind, ref = OPENS[op.name]
    refused(ask(world.client, op.name, **SAMPLE[op.name]), 403, "not_shared")
    give(kind, ref, member=OTHER)
    give(kind, ref, until=now_ms() - 1)
    give(kind, "everything")
    give("watchlist", ref)
    give(kind, ref, level="all")
    refused(ask(world.client, op.name, **SAMPLE[op.name]), 403, "not_shared")
    data_of(ask(world.client, op.name, member_id=OTHER, **SAMPLE[op.name]))
    give(kind, ref)
    data_of(ask(world.client, op.name, **SAMPLE[op.name]))


def test_a_list_shared_with_the_member_opens_no_part(world):
    """The note's two kinds of entry never stand in for each other."""
    note_shares(reset_lists(), member_id=MEMBER)
    refused(ask(world.client, "symbols", q="INF"), 403, "not_shared")
    give("own_list", "own")
    assert set(bridge._noted_for(OTHER, "viewer")) == set()
    assert all(type(found) is int for found in bridge._noted_for(MEMBER, "viewer"))


@pytest.mark.parametrize("bad", [{"member_id": 0}, {"member_id": "2"}, {"member_id": True},
                                 {"member_id": 2**31}, {"role": "owner"}])  # fmt: skip
def test_a_part_must_say_which_member_it_is_for(world, bad):
    give("own_list", "own")
    refused(ask(world.client, "symbols", **{**SAMPLE["symbols"], **bad}), 400, "unreadable")


def test_each_member_has_a_pace_of_their_own_counted_after_the_seal(monkeypatch, tmp_path):
    """Family review of v0.27.0, finding 2: the parts' limit was one count for every member, so
    one member's phone could spend it for all. Fails on the old code: the other member's search,
    after the first member's 60, was answered 429."""
    with opened(monkeypatch, tmp_path, ROWS) as world:
        give("own_list", "own")
        give("own_list", "own", member=OTHER)
        for _ in range(80):
            refused(ask(world.client, "symbols", blob=b"x"), 403, "forbidden")
        for _ in range(bridge.MEMBER_PACE["symbols"]):
            data_of(ask(world.client, "symbols", q="INF"))
        spent = ask(world.client, "symbols", q="INF")
        assert spent.status_code == 429 and spent.get_json()["code"] == "busy"
        assert spent.get_json()["message"].endswith(".")
        data_of(ask(world.client, "symbols", member_id=OTHER, q="INF"))  # the other member's own
        # the member's other parts and shared lists keep a budget of their own
        data_of(ask(world.client, "noted", kind="own_list", ref="own"))
        lists = reset_lists()
        note_shares(lists, member_id=MEMBER)
        body = internal_seal(list_ids=[lists["swing"]])
        assert world.client.post(bridge.INTERNAL_PATH, data=body).status_code == 200


def test_one_members_reads_never_use_up_another_members_parts(monkeypatch, tmp_path):
    """Finding 2, the parts together: one member asking for a different journal day each time is
    stopped at their own pace, and another member's goals are answered after it."""
    with opened(monkeypatch, tmp_path, []) as world, \
            ring_service(monkeypatch, "journal") as journal, \
            ring_service(monkeypatch, "portfolio") as portfolio:  # fmt: skip
        journal.answers["analytics"] = {"metrics": {"trips": 1, "wins": 1},
                                        "calendar": {"days": []}}  # fmt: skip
        portfolio.answers["goals_list"] = {"goals": []}
        give("journal", "trades", "restricted")
        give("goal", "7", "restricted", member=OTHER)
        codes = [ask(world.client, "journal", day=20260101 + n % 28).status_code
                 for n in range(bridge.MEMBER_PACE["parts"] + 30)]  # fmt: skip
        assert codes.count(200) == len(journal.calls) == bridge.MEMBER_PACE["parts"]
        assert set(codes[bridge.MEMBER_PACE["parts"] :]) == {429}
        assert data_of(ask(world.client, "goals", member_id=OTHER)) == {"state": "ok", "goals": []}


def test_a_member_past_their_pace_keeps_no_nonce_so_the_book_stays_open(monkeypatch, tmp_path):
    """Finding 2, the nonce book: it was one for every sealed route and was filled before the
    limit was counted, so one member's requests closed the shared lists for everyone. A request is
    now counted against its member first; one past the pace keeps nothing. Fails on the old code:
    the other member's lists were answered 503 once the book was full."""
    with opened(monkeypatch, tmp_path, []) as world, \
            ring_service(monkeypatch, "journal") as journal:  # fmt: skip
        most = bridge.MEMBER_PACE["parts"]
        monkeypatch.setattr(bridge, "_nonces", NonceBook(most + 1))
        journal.answers["analytics"] = {"metrics": {}, "calendar": {"days": []}}
        give("journal", "trades", "restricted")
        codes = [ask(world.client, "journal", day=20260101 + n % 28).status_code
                 for n in range(most + 200)]  # fmt: skip
        assert (codes.count(200), codes.count(429)) == (most, 200)
        assert len(bridge._nonces) == most
        lists = reset_lists()
        note_shares(lists, member_id=OTHER)
        body = internal_seal(list_ids=[lists["swing"]], member_id=OTHER)
        assert world.client.post(bridge.INTERNAL_PATH, data=body).status_code == 200


def test_the_nonce_book_holds_every_member_at_full_pace():
    a_minute = sum(bridge.MEMBER_PACE.values())
    assert bridge._nonces.maxsize >= contract.LIMITS["max_members"] * a_minute * 2
    assert bridge._nonces.ttl_s == 120


def test_a_replay_is_refused_and_counts_against_its_member(world):
    give("own_list", "own")
    blob = internal_seal(op="symbols", member_id=MEMBER, q="INF")
    data_of(ask(world.client, "symbols", blob=blob))
    for _ in range(bridge.MEMBER_PACE["symbols"] - 1):
        refused(ask(world.client, "symbols", blob=blob), 403, "forbidden")
    assert ask(world.client, "symbols", blob=blob).status_code == 429


def test_the_pace_keeps_few_members_and_never_drops_a_busy_one():
    now = [0.0]
    pace = bridge._MemberPace({"parts": 2}, members=2, clock=lambda: now[0])
    assert [pace.take("parts", 1), pace.take("parts", 1), pace.take("parts", 1)] == [
        True,
        True,
        False,
    ]
    assert pace.take("parts", 2)
    assert not pace.take("parts", 3)  # both places are in use: no count is dropped for a new id
    now[0] = 59.9
    assert not pace.take("parts", 1)
    now[0] = 60.0
    assert pace.take("parts", 3)  # the two idle for a minute made room
    assert pace.take("parts", 1)


def test_two_requests_at_once_cannot_both_take_the_last_place():
    """Under gthread the check and the count must be one step: 16 threads let go together take
    exactly the places there are."""
    import threading

    pace = bridge._MemberPace({"parts": 5}, members=4)
    barrier, taken = threading.Barrier(16), []

    def go():
        barrier.wait()
        taken.append(pace.take("parts", 2))

    threads = [threading.Thread(target=go) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert taken.count(True) == 5 and len(taken) == 16


def test_a_part_that_fails_is_told_without_its_cause(world, monkeypatch):
    give("own_list", "own")

    def broken():
        raise RuntimeError("database is locked")

    monkeypatch.setattr(world.master, "index", broken)
    body = refused(ask(world.client, "symbols", q="INF"), 500, "failed")
    assert "database" not in body["message"]


def test_the_parts_leave_no_descriptor_open(world):
    give("own_list", "own")
    ask(world.client, "symbols", q="INF")
    watch = FdWatch()
    for _ in range(30):
        data_of(ask(world.client, "symbols", q="INF"))
    watch.assert_clean()


# ---- the note, as the owner's switches pass --------------------------------------------------------
def test_a_switch_is_noted_only_as_the_service_confirmed_it(world):
    headers = as_owner(world.client)
    fields = {"kind": "own_list", "ref": "own", "level": "view", "member_id": MEMBER}
    not_confirmed = [
        (200, {"status": "success", "data": {"enabled": False, "message": "Off."}}),
        (422, {"status": "error", "code": "limit", "message": "Too many."}),
        (200, {"status": "success", "data": share_row(ref="other")}),
        (200, {"status": "success", "data": share_row(kind="watchlist")}),
        (200, {"status": "success", "data": share_row(level="restricted")}),
        (200, {"status": "success", "data": share_row(member_id=OTHER)}),
        (200, {"status": "success", "data": share_row(member_id=None)}),
        (200, b"not json"),
    ]
    for answer in not_confirmed:
        set_switch(world, headers, answer, **fields)
        assert bridge._note() == {}, answer
    until = now_ms() + 60_000
    confirmed = (200, {"status": "success", "data": share_row(expires_at=until)})
    assert set_switch(world, headers, confirmed, **fields).status_code == 200
    assert bridge._note() == {"9": {"kind": "own_list", "ref": "own", "level": "view",
                                    "member": MEMBER, "until": until}}  # fmt: skip
    data_of(ask(world.client, "symbols", q="INF"))


def test_a_switch_that_cannot_be_noted_is_said(world, monkeypatch):
    headers = as_owner(world.client)

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(bridge._vault_lazy.get(), "set_secret", broken)
    answer = (200, {"status": "success", "data": share_row()})
    said = set_switch(world, headers, answer, kind="own_list", ref="own", level="view",
                      member_id=MEMBER)  # fmt: skip
    assert said.get_json()["message"] == bridge.NOTE_WORDS["switch_unnoted"]
    refused(ask(world.client, "symbols", q="INF"), 403, "not_shared")


def test_a_switch_is_forgotten_before_it_is_switched_off_and_with_its_member(world):
    headers = as_owner(world.client)
    ok = (200, {"status": "success", "data": {"ok": True, "words": None}})
    give("own_list", "own", key="9")
    seen: list[dict] = []
    world.family.answers["share_remove"] = lambda message: (seen.append(bridge._note()), ok)[1]
    world.client.post(f"{bridge.API_PREFIX}/share_remove", json={"id": 9, "version": 1},
                      headers=headers)  # fmt: skip
    assert seen == [{}] and bridge._note() == {}
    give("own_list", "own", key="9")
    give("own_list", "own", member=OTHER, key="10")
    world.family.answers["member_remove"] = ok
    world.client.post(f"{bridge.API_PREFIX}/member_remove", json={"id": MEMBER, "version": 1},
                      headers=headers)  # fmt: skip
    assert set(bridge._note()) == {"10"}


def test_a_switch_the_service_no_longer_has_is_forgotten_when_the_shares_are_read(world):
    headers = as_owner(world.client)
    give("own_list", "own", key="9")
    give("own_list", "own", member=OTHER, key="10")
    world.family.answers["share_list"] = (200, {"status": "success", "data": [share_row(9)]})
    world.client.get(f"{bridge.API_PREFIX}/share_list", headers=headers)
    assert set(bridge._note()) == {"9"}


# ---- the owner's page is told what a member really gets (family review, findings 7 and 8) -----------
def card(member: int = MEMBER, **privacy: bool) -> dict:
    return {"id": member, "handle": None, "display_name": "Member A", "role": "viewer",
            "status": "active", "language": "en", "devices": 0, "last_seen_at": None,
            "invite_expires_at": None, "invite_opened_at": None, "locked_until": None,
            "telegram_linked": False, "created_at": 1, "version": 2,
            "privacy": {c: privacy.get(c, True) for c in contract.CATEGORIES}}  # fmt: skip


def save_member(world, headers, op: str, answer, **fields):
    world.family.answers[op] = answer
    return world.client.post(f"{bridge.API_PREFIX}/{op}", json=fields, headers=headers)


def test_a_members_privacy_is_noted_only_as_the_owner_sent_it_and_the_service_confirmed_it(world):
    headers = as_owner(world.client)
    privacy_of(MEMBER, noted=False)
    sent = {"pnl": False, "qty": True, "funds": True, "orders": False}
    update = {"id": MEMBER, "version": 1, "privacy": sent}
    for answer in [
        (200, {"status": "success", "data": {"enabled": False, "message": "Off."}}),
        (409, {"status": "error", "code": "conflict", "message": "Changed elsewhere."}),
        (200, {"status": "success", "data": card(orders=False)}),  # not the choices he sent
        (200, b"not json"),
    ]:
        save_member(world, headers, "member_update", answer, **update)
        assert str(MEMBER) not in bridge._privacy_note(), answer
    # a change of the name alone notes nothing: the note is only ever what the owner sent
    told = save_member(world, headers, "member_update",
                       (200, {"status": "success", "data": card()}), id=MEMBER, version=1,
                       display_name="Member A")  # fmt: skip
    assert told.get_json()["data"]["privacy_noted"] is False
    assert str(MEMBER) not in bridge._privacy_note()
    confirmed = (200, {"status": "success", "data": card(pnl=False, orders=False)})
    told = save_member(world, headers, "member_update", confirmed, **update)
    assert told.get_json()["data"]["privacy_noted"] is True
    assert bridge._privacy_note()[str(MEMBER)] == sent
    made = save_member(world, headers, "member_create",
                       (200, {"status": "success", "data": card(7)}), display_name="Member B",
                       role="viewer", privacy=card()["privacy"])  # fmt: skip
    assert made.get_json()["data"]["privacy_noted"] is True
    assert bridge._granted(7, "viewer").hidden == frozenset()
    assert bridge._granted(MEMBER, "viewer").hidden == {"pnl", "orders"}
    assert bridge._granted(99, "viewer").hidden == set(contract.CATEGORIES)  # nobody's: nothing


def test_the_members_list_says_whose_privacy_openalgo_has_not_noted_and_forgets_the_gone(world):
    headers = as_owner(world.client)
    privacy_of(MEMBER, pnl=False, orders=False)  # the note; the service says everything is shown
    privacy_of(OTHER)
    privacy_of(41)  # a member the service no longer has
    world.family.answers["member_list"] = (200, {"status": "success",
                                                 "data": [card(MEMBER), card(OTHER), card(8)]})  # fmt: skip
    cards = world.client.get(f"{bridge.API_PREFIX}/member_list", headers=headers).get_json()["data"]
    assert [(c["id"], c["privacy_noted"]) for c in cards] == [(MEMBER, False), (OTHER, True),
                                                               (8, False)]  # fmt: skip
    assert set(bridge._privacy_note()) == {str(MEMBER), str(OTHER)}
    ok = (200, {"status": "success", "data": {"ok": True, "words": None}})
    save_member(world, headers, "member_remove", ok, id=OTHER, version=1)
    assert set(bridge._privacy_note()) == {str(MEMBER)}
    for off in [(200, {"status": "success", "data": {"enabled": False, "message": "Off."}}),
                (503, {"status": "error", "code": "busy", "message": "Busy. Wait a minute."})]:  # fmt: skip
        world.family.answers["member_list"] = off
        world.client.get(f"{bridge.API_PREFIX}/member_list", headers=headers)
        assert set(bridge._privacy_note()) == {str(MEMBER)}  # not the list: nothing forgotten


def test_the_shares_list_says_which_switch_openalgo_has_not_noted(world, monkeypatch):
    """Finding 8: a switch the service kept and OpenAlgo could not note showed as on after a
    reload, though the member is given nothing. Fails on the old code: no row said so."""
    headers = as_owner(world.client)

    def broken(*args, **kwargs):
        raise OSError("disk full")

    vault = bridge._vault_lazy.get()
    with monkeypatch.context() as patch:
        patch.setattr(vault, "set_secret", broken)
        said = set_switch(world, headers, (200, {"status": "success", "data": share_row(9)}),
                          kind="own_list", ref="own", level="view", member_id=MEMBER)  # fmt: skip
        assert said.get_json()["message"] == bridge.NOTE_WORDS["switch_unnoted"]
    give("journal", "trades", level="restricted", key="10")
    give("chart", "prices", key="11")
    rows = [share_row(9), share_row(10, kind="journal", ref="trades", level="view"),
            share_row(11, kind="chart", ref="prices")]  # fmt: skip
    world.family.answers["share_list"] = (200, {"status": "success", "data": rows})
    told = world.client.get(f"{bridge.API_PREFIX}/share_list", headers=headers).get_json()["data"]
    # not noted at all; noted at a lower level than the service has; noted as it is
    assert [(r["id"], r["noted"]) for r in told] == [(9, False), (10, False), (11, True)]
    assert [{k: v for k, v in r.items() if k != "noted"} for r in told] == rows


# ---- the symbols a member's own list may hold ------------------------------------------------------
def test_a_search_finds_shares_and_indices_and_never_a_contract(world):
    give("own_list", "own")
    found = data_of(ask(world.client, "symbols", q="inf"))
    assert_shape(found, "InternalSymbols")
    assert found["loaded"] is True
    assert {(h["symbol"], h["exchange"]) for h in found["hits"]} == {
        ("INFY", "NSE"), ("INFY", "BSE"), ("INFIBEAM", "NSE")}  # fmt: skip
    assert found["hits"][0]["instrument_key"].startswith("NSE_EQ|")
    by_name = data_of(ask(world.client, "symbols", q="Infibeam Avenues"))
    assert [h["symbol"] for h in by_name["hits"]] == ["INFIBEAM"]
    index = data_of(ask(world.client, "symbols", q="NIFTY"))
    assert ("NIFTY", "NSE_INDEX") in {(h["symbol"], h["exchange"]) for h in index["hits"]}
    for text in ("INFY29DEC26FUT", "INFY 1500 CE", "INFY DEC FUT"):
        hits = data_of(ask(world.client, "symbols", q=text))["hits"]
        assert all(h["exchange"] in ("NSE", "BSE", "NSE_INDEX", "BSE_INDEX") for h in hits), text


def test_a_pair_is_the_exact_row_or_nothing(world):
    give("own_list", "own")
    pairs = [{"symbol": "INFY", "exchange": "NSE"}, {"symbol": "INFY29DEC26FUT", "exchange": "NFO"},
             {"symbol": "INF", "exchange": "NSE"}, {"symbol": "infy", "exchange": "NSE"}]  # fmt: skip
    found = data_of(ask(world.client, "symbols", pairs=pairs))
    assert [(h["symbol"], h["instrument_key"]) for h in found["hits"]] == [
        ("INFY", "NSE_EQ|INE009A01021")]  # fmt: skip


@pytest.mark.parametrize("bad", [
    {}, {"q": "I"}, {"q": "x" * 41}, {"q": "INF", "pairs": [{"symbol": "INFY", "exchange": "NSE"}]},
    {"pairs": []}, {"pairs": [{"symbol": "INFY", "exchange": "NSE"}] * 11}, {"pairs": "INFY"},
    {"q": 7},
])  # fmt: skip
def test_the_search_takes_words_or_pairs_and_not_both(world, bad):
    give("own_list", "own")
    refused(ask(world.client, "symbols", **bad), 400, "unreadable")


def test_no_contract_list_is_not_the_same_as_nothing_found(monkeypatch, tmp_path):
    with opened(monkeypatch, tmp_path, None) as world:
        give("own_list", "own")
        assert data_of(ask(world.client, "symbols", q="INF")) == {"loaded": False, "hits": []}


def test_a_field_added_to_the_contract_list_never_reaches_the_family(monkeypatch, tmp_path):
    rows = [listed("INFY", "NSE", "Infosys Limited", "NSE_EQ|INE009A01021", my_quantity=400)]
    with opened(monkeypatch, tmp_path, rows) as world:
        give("own_list", "own")
        found = data_of(ask(world.client, "symbols", q="INFY"))
        assert_shape(found, "InternalSymbols")
        assert not names_in(found) & {"my_quantity", "brsymbol", "token"}


# ---- the contracts of an option chain ----------------------------------------------------------------
def test_a_chain_is_the_contracts_of_the_nearest_expiry_by_name_and_no_figure(world):
    give("chain", "NIFTY")
    found = data_of(ask(world.client, "chain", index="NIFTY"))
    assert_shape(found, "InternalChain")
    assert found["loaded"] and found["exchange"] == "NFO" and found["lot_size"] == 65
    assert (found["spot"]["symbol"], found["spot"]["instrument_key"]) == (
        "NIFTY",
        "NSE_INDEX|Nifty 50",
    )
    assert [e["date"] for e in found["expiries"]] == [str(SOON), str(LATER)]  # none that is over
    assert found["expiry"] == str(SOON)
    assert [row["strike"] for row in found["strikes"]] == [24_000.0, 24_050.0, 24_100.0]
    assert found["strikes"][0]["call"] == {
        "symbol": option(SOON, 24_000, "CE").symbol,
        "instrument_key": option(SOON, 24_000, "CE").token}  # fmt: skip
    assert found["strikes"][2]["put"] is None  # not listed: absent, not guessed
    assert not names_in(found) & {"ltp", "oi", "expiry_ts", "iv"}


def test_a_chain_answers_the_index_the_note_names_and_no_other(world):
    give("chain", "BANKNIFTY")
    refused(ask(world.client, "chain", index="NIFTY"), 403, "not_shared")
    assert data_of(ask(world.client, "chain", index="BANKNIFTY"))["strikes"] == []
    for bad in ("RELIANCE", "INFY", 7):
        refused(ask(world.client, "chain", index=bad), 400, "unreadable")


def test_another_expiry_has_its_own_contracts_and_one_that_is_over_has_none(world):
    give("chain", "NIFTY")
    later = data_of(ask(world.client, "chain", index="NIFTY", expiry=str(LATER)))
    assert later["expiry"] == str(LATER) and len(later["strikes"]) == 3
    over = data_of(ask(world.client, "chain", index="NIFTY", expiry=str(OVER)))
    assert (over["expiry"], over["strikes"]) == (None, []) and len(over["expiries"]) == 2
    refused(ask(world.client, "chain", index="NIFTY", expiry="next week"), 400, "unreadable")


def test_a_chain_without_a_contract_list_is_not_loaded(monkeypatch, tmp_path):
    with opened(monkeypatch, tmp_path, None) as world:
        give("chain", "NIFTY")
        found = data_of(ask(world.client, "chain", index="NIFTY"))
        assert_shape(found, "InternalChain")
        assert found["loaded"] is False and found["strikes"] == []


# ---- what the publisher may touch ------------------------------------------------------------------
#: Every module of SUDARSHAN or OpenAlgo a part may name. Nothing here sends an order, reads the
#: books or holds the owner's daily token; a new line is a decision, not a convenience.
MAY_IMPORT = {
    "sudarshan.watchlists": {"master", "search", "dynamic", "sessions"},
    "sudarshan.options": {"mapping"},  # the ladder of an expiry: pure, no token and no read
    # ring.py: the sealed read of a service on this server, and where each one is
    "sudarshan.alerts": {"loopback"},
    "sudarshan.autologin.config": {"is_loopback_url"},
    "sudarshan.autologin.handoff": {"seal"},
    "sudarshan.vault": {"SCREENER_API_INFO", "JOURNAL_API_INFO", "PORTFOLIO_API_INFO",
                        "SIGNALS_API_INFO", "fernet_for", "pepper_from"},
}  # fmt: skip


def test_a_part_imports_nothing_that_can_order_or_read_the_books():
    for path in sorted((REPO / "sudarshan" / "family" / "publish").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [(alias.name, None) for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [(node.module or "", alias.name) for alias in node.names]
            else:
                continue
            for module, what in names:
                top = module.split(".")[0]
                assert top not in ("services", "broker", "restx_api", "database", "blueprints",
                                   "openalgo"), f"{path.name}: {module}"  # fmt: skip
                if top == "sudarshan":
                    allowed = MAY_IMPORT.get(module)
                    assert allowed is not None and what in allowed, f"{path.name}: {module} {what}"
