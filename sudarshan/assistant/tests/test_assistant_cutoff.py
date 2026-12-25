"""Ending the assistant's access at once (M17.9): ``cutoff.py`` and the column it keeps.

The real transport's side (a token that worked is refused, an open stream closes) is in
test_assistant_locks.py, on the real app. The kill switch's step is in the guard's own tests.
"""

from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy.exc import OperationalError

from sudarshan.assistant import cutoff
from sudarshan.tests.fdwatch import FdWatch


class Refused(Exception):
    pass


def test_nothing_is_refused_until_access_is_first_ended(risk_store):
    assert cutoff.valid_after_ms() is None
    assert not cutoff.refuses({"iat": 1})
    assert not cutoff.refuses({})  # upstream's own check has already passed it


def test_a_token_from_before_the_cutoff_is_refused_and_a_later_one_is_not(risk_store):
    moment = cutoff.set_now(lambda: 1_000.5)
    assert moment == 1_000_500 == cutoff.valid_after_ms()
    assert cutoff.refuses({"iat": 900})
    assert cutoff.refuses({"iat": 1_000}), "issued in the cutoff's own second: refused"
    assert not cutoff.refuses({"iat": 1_001})
    for doubtful in ({}, {"iat": None}, {"iat": "1001"}, {"iat": True}, None):
        assert cutoff.refuses(doubtful), doubtful


def test_the_cutoff_never_moves_back(risk_store):
    assert cutoff.set_now(lambda: 2_000.0) == 2_000_000
    assert cutoff.set_now(lambda: 1_500.0) == 2_000_000, "a clock set back ends nothing early"
    assert cutoff.set_now(lambda: 2_500.0) == 2_500_000
    assert risk_store.mcp_valid_after() == 2_500_000


def test_a_thousand_calls_read_the_file_once_a_second(risk_store, monkeypatch):
    cutoff.set_now(lambda: 1_000.0)
    reads = []
    real = risk_store.mcp_valid_after
    monkeypatch.setattr(risk_store, "mcp_valid_after", lambda: reads.append(1) or real())
    started = time.monotonic()
    for _ in range(1000):
        assert cutoff.refuses({"iat": 999})
    assert len(reads) <= 1 + int((time.monotonic() - started) / cutoff.CACHE_TTL_S)
    time.sleep(cutoff.CACHE_TTL_S + 0.05)
    before = len(reads)
    assert cutoff.refuses({"iat": 999}) and len(reads) == before + 1, "and it is read again"


def test_a_cutoff_that_cannot_be_read_refuses_and_is_asked_again(risk_store, monkeypatch):
    broken = [True]

    def read():
        if broken[0]:
            raise OperationalError("SELECT", {}, Exception("disk I/O error"))
        return None

    monkeypatch.setattr(risk_store, "mcp_valid_after", read)
    assert cutoff.refuses({"iat": 10**10}), "a doubt refuses, whenever the token was issued"
    broken[0] = False
    assert not cutoff.refuses({"iat": 1}), "the failure was not kept: the next call reads again"


def test_the_writer_drops_the_cached_moment_after_its_commit(risk_store):
    assert cutoff.valid_after_ms() is None  # cached
    cutoff.set_now(lambda: 3_000.0)
    assert cutoff.refuses({"iat": 2_999}), "no second of the old answer"


def test_checked_refuses_as_an_expired_token_is_refused(risk_store):
    verify = cutoff.checked(lambda token: {"iat": int(token)}, Refused)
    assert verify("5") == {"iat": 5}
    cutoff.set_now(lambda: 10.0)
    with pytest.raises(Refused) as refusal:
        verify("5")
    assert str(refusal.value) == "invalid_token"
    assert verify("11") == {"iat": 11}

    def upstream_refuses(token):
        raise Refused("invalid_request")

    with pytest.raises(Refused, match="invalid_request"):
        cutoff.checked(upstream_refuses, Refused)("x")


def test_a_pass_of_an_app_the_owner_revoked_is_refused_and_no_other(risk_store, monkeypatch):
    """The row of the app the pass names decides, read at every call: nothing is kept."""
    rows = {"kept": (None,), "revoked": ("2026-12-25 10:00:00",)}
    asked = []
    monkeypatch.setattr(cutoff, "_revoked_at", lambda app: asked.append(app) or rows.get(app))
    verify = cutoff.checked(lambda app: {"iat": 5, "client_id": app}, Refused)
    assert verify("kept") == {"iat": 5, "client_id": "kept"}
    with pytest.raises(Refused, match="invalid_token"):
        verify("revoked")
    assert verify("no-row")["client_id"] == "no-row", "OpenAlgo's device sign-in has no row"
    rows["kept"] = ("2026-12-25 10:00:01",)
    with pytest.raises(Refused, match="invalid_token"):
        verify("kept")  # revoked a moment ago: the next call sees it, with no second's grace
    assert asked == ["kept", "revoked", "no-row", "kept"]
    assert not cutoff.app_revoked({}) and not cutoff.app_revoked({"client_id": None})


def test_a_revocation_that_cannot_be_read_refuses(risk_store, monkeypatch):
    def broken(app):
        raise OperationalError("SELECT", {}, Exception("disk I/O error"))

    monkeypatch.setattr(cutoff, "_revoked_at", broken)
    assert cutoff.app_revoked({"client_id": "any"}), "a doubt refuses"


def test_the_apps_row_is_read_from_openalgos_own_table(risk_store):
    """The real query on upstream's model, so a renamed column fails here and not on the server."""
    from datetime import datetime

    from database import oauth_db

    oauth_db.init_db()
    try:
        for app, when in (("row-live", None), ("row-revoked", datetime(2026, 12, 25))):
            oauth_db.db_session.add(oauth_db.OAuthClient(
                client_id=app, client_name="Claude", redirect_uris="[]", approved=True,
                revoked_at=when))  # fmt: skip
        oauth_db.db_session.commit()
        assert not cutoff.app_revoked({"client_id": "row-live"})
        assert cutoff.app_revoked({"client_id": "row-revoked"})
        assert not cutoff.app_revoked({"client_id": "row-unknown"})
        oauth_db.revoke_client("row-live", "admin_revoke")
        assert cutoff.app_revoked({"client_id": "row-live"})
    finally:
        oauth_db.db_session.remove()


def test_closing_the_streams_moves_the_count_and_records_no_moment(risk_store):
    before = cutoff.ended_count()
    cutoff.close_streams()
    assert cutoff.ended_count() != before
    assert cutoff.valid_after_ms() is None and not cutoff.refuses({"iat": 1})


def _code():
    from utils import oauth_codes

    return oauth_codes.issue(
        client_id="probe", redirect_uri="https://example.invalid/cb", scope="read:market",
        user_id=1, code_challenge="c", code_challenge_method="S256", state=None,
    )  # fmt: skip


def test_a_consent_code_from_before_the_cutoff_cannot_be_exchanged_after_it(risk_store):
    """A consent given, then access ended (the kill switch, a logout), then the exchange: refused,
    and the code is spent. A consent given after the ending is exchanged as before."""
    from utils import oauth_codes

    consume = cutoff.checked_code(oauth_codes.consume)
    untouched = _code()
    assert consume(untouched.code) is untouched, "nothing was ever ended: upstream's answer"
    early = _code()
    cutoff.set_now(lambda: early.issued_at + 0.002)
    time.sleep(0.02)
    assert consume(early.code) is None
    assert oauth_codes.consume(early.code) is None, "and it is spent, not left to be tried again"
    late = _code()  # issued after that moment
    assert consume(late.code) is late
    assert consume(late.code) is None and consume("") is None, "one use, as upstream"


def test_a_code_is_refused_when_the_cutoff_cannot_be_read(risk_store, monkeypatch):
    from utils import oauth_codes

    def read():
        raise OperationalError("SELECT", {}, Exception("disk I/O error"))

    code = _code()
    monkeypatch.setattr(risk_store, "mcp_valid_after", read)
    assert cutoff.checked_code(oauth_codes.consume)(code.code) is None


def test_ending_access_records_the_cutoff_and_revokes_the_sign_ins(risk_store, monkeypatch):
    from database import oauth_db

    asked = []
    monkeypatch.setattr(oauth_db, "revoke_all_tokens", lambda reason: asked.append(reason) or 3)
    before = cutoff.ended_count()
    assert cutoff.end_all_access("a_reason") == {"cutoff": True, "revoked": 3}
    assert asked == ["a_reason"] and cutoff.ended_count() != before
    assert risk_store.mcp_valid_after() is not None
    assert cutoff.end_all_access("again", revoke=False) == {"cutoff": True, "revoked": None}
    assert asked == ["a_reason"]


def test_each_half_is_tried_whatever_the_other_did(risk_store, monkeypatch):
    from database import oauth_db

    def broke(*args, **kwargs):
        raise RuntimeError("broke")

    monkeypatch.setattr(oauth_db, "revoke_all_tokens", broke)
    assert cutoff.end_all_access("r") == {"cutoff": True, "revoked": None}
    monkeypatch.setattr(oauth_db, "revoke_all_tokens", lambda reason: 2)
    monkeypatch.setattr(risk_store, "set_mcp_valid_after", broke)
    assert cutoff.end_all_access("r") == {"cutoff": False, "revoked": 2}


def test_where_remote_mcp_was_never_on_there_is_nothing_to_revoke(risk_store, monkeypatch):
    from database import oauth_db

    def no_table(reason):
        raise OperationalError("UPDATE", {}, Exception("no such table: oauth_refresh_tokens"))

    monkeypatch.setattr(oauth_db, "revoke_all_tokens", no_table)
    assert cutoff.end_all_access("r") == {"cutoff": True, "revoked": 0}


def test_ending_the_owners_sessions_ends_ai_access_too(risk_store, monkeypatch):
    """A logout, a password change or a reset: the consent's session has ended (P8 4.5)."""
    import database.auth_db as auth_db
    from database import oauth_db
    from utils import session as sessions

    # Written for real it stamps the real clock, and every later test's session with an earlier
    # one reads as ended.
    monkeypatch.setattr(auth_db, "revoke_all_sessions", lambda username: True)
    monkeypatch.setattr(auth_db, "clear_browser_sessions", lambda username: None)
    monkeypatch.setattr(auth_db, "clear_user_sessions", lambda username: None)
    reasons = []
    monkeypatch.setattr(oauth_db, "revoke_all_tokens", lambda reason: reasons.append(reason) or 1)
    for keep in (True, False):
        before = risk_store.mcp_valid_after() or 0
        assert sessions.end_every_session("owner", keep_server_logins=keep) is True
        assert risk_store.mcp_valid_after() >= before > -1
    assert reasons == ["owner_sessions_ended"] * 2 and risk_store.mcp_valid_after()
    # and a cutoff that cannot be written never breaks the logout itself
    monkeypatch.setattr(risk_store, "set_mcp_valid_after", lambda moment: 1 / 0)
    assert sessions.end_every_session("owner") is True


def test_two_enders_at_once_both_count_and_the_later_moment_stays(risk_store):
    start = threading.Barrier(2)
    before = cutoff.ended_count()

    def end(at):
        start.wait(timeout=10)
        cutoff.set_now(lambda: at)

    threads = [threading.Thread(target=end, args=(at,)) for at in (5_000.0, 6_000.0)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert risk_store.mcp_valid_after() == 6_000_000
    assert cutoff.ended_count() >= before + 2
    assert cutoff.refuses({"iat": 5_999})


def test_reads_and_writes_leave_no_descriptor_open(risk_store):
    cutoff.set_now(lambda: 1.0)  # the engine and the file exist before the window
    watch = FdWatch()
    for n in range(200):
        cutoff.set_now(lambda n=n: 10.0 + n)
        cutoff._cache.clear()
        assert cutoff.refuses({"iat": 1})
    watch.assert_clean()
