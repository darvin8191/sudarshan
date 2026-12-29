"""M2.1: the key of the login codes on the Profile page (``blueprints/sudarshan_login_key.py``).

The routes run beside OpenAlgo's own auth routes on an app of their own, with a real account in a
throwaway database, so "the new key counts" is judged by the sign-in, the 2FA switches and the
password reset themselves. Every password and key is made up here.
"""

from __future__ import annotations

import base64
import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace

import pyotp
import pytest
from flask import Flask
from sqlalchemy.exc import OperationalError

import blueprints.auth as auth_module
import blueprints.sudarshan_login_key as bridge
import utils.session as session_utils
from database import auth_db, user_db
from limiter import limiter
from sudarshan.guard import gate
from sudarshan.tests.session_clock import login_stamp
from utils.thread_safe_cache import LockedTTLCache

API = "/sudarshan/login-key/api"
NAME, MAIL = "trader", "trader@example.invalid"
PASSWORD = "Fake-Pass-123!"  # pragma: allowlist secret
NOW = 1_798_446_000  # inside one 30-second step of the codes, 28 Dec 2026


class Clock:
    """The moment the codes are made and checked at, on the phone and on the server."""

    at = NOW


@pytest.fixture
def world(monkeypatch):
    user_db.Base.metadata.create_all(user_db.engine)
    auth_db.Base.metadata.create_all(auth_db.engine)
    for model in (user_db.PasswordResetGrant, user_db.User):
        model.query.delete()
    user_db.db_session.commit()
    user_db.username_cache.clear()
    user_db.add_user(NAME, MAIL, PASSWORD, is_admin=True)

    told: list[str] = []
    noted: list[tuple] = []
    note = lambda who, *a, **kw: noted.append((who, kw["login_type"], kw.get("failure_reason")))  # noqa: E731
    verify = pyotp.TOTP.verify

    def at_the_clock(totp, code, for_time=None, valid_window=0):
        return verify(totp, code, for_time or datetime.fromtimestamp(Clock.at), valid_window)

    monkeypatch.setattr(Clock, "at", NOW)
    monkeypatch.setattr(pyotp.TOTP, "verify", at_the_clock)
    monkeypatch.setattr(gate, "_tell_owner", told.append)
    monkeypatch.setattr(bridge, "log_login_attempt", note)
    monkeypatch.setattr(auth_db, "log_login_attempt", note)
    monkeypatch.setattr(bridge, "_waiting", LockedTTLCache(maxsize=8, ttl=1e9))
    monkeypatch.setattr(session_utils, "sign_in_revoked", lambda: False)
    monkeypatch.setattr(auth_module, "_try_resume_broker_session", lambda username: None)

    limited_before = limiter.initialized and limiter.enabled
    app = Flask("sudarshan-login-key-tests")
    app.secret_key = "test-only-secret-key-" + "5" * 32  # pragma: allowlist secret
    app.config.update(TESTING=True, RATELIMIT_ENABLED=True)
    limiter.init_app(app)
    monkeypatch.setattr(limiter, "enabled", False)
    app.register_blueprint(auth_module.auth_bp)
    app.register_blueprint(bridge.sudarshan_login_key_bp)

    @app.teardown_appcontext
    def remove_sessions(exception=None):
        user_db.db_session.remove()
        auth_db.db_session.remove()

    def account():
        user_db.db_session.expire_all()
        return user_db.find_user_by_exact_username(NAME)

    def signed_in(name=NAME):
        web = app.test_client()
        with web.session_transaction() as cookie:
            cookie.update(user=name, logged_in=True, broker="upstox", login_time=login_stamp())
        return web

    def two_factor(on: bool):
        user = account()
        user.totp_enabled = user.totp_required_for_login = on
        user_db.db_session.commit()

    web = signed_in()
    ask = lambda what, **body: web.post(f"{API}/{what}", json=body)  # noqa: E731
    yield SimpleNamespace(app=app, web=web, ask=ask, signed_in=signed_in, account=account,
                          two_factor=two_factor, told=told, noted=noted)  # fmt: skip
    user_db.db_session.remove()
    monkeypatch.undo()
    limiter.enabled = limited_before  # one limiter serves the process: other tests' are not counted


def code_of(key: str) -> str:
    return pyotp.TOTP(key).at(Clock.at)


def signs_in_with(world, key: str) -> bool:
    """Whether a fresh browser gets in with the password and a code of this key."""
    web = world.app.test_client()
    first = web.post("/auth/login", data={"username": NAME, "password": PASSWORD})
    assert first.get_json()["status"] == "totp_required"
    return web.post("/auth/login/totp", json={"totp_code": code_of(key)}).status_code == 200


def state_of(world) -> dict:
    return world.web.get(f"{API}/state").get_json()["data"]


def words(answer) -> tuple[int, str]:
    return answer.status_code, answer.get_json()["message"]


# ------------------------------------------------------------------------------ the key in use


def test_the_key_is_shown_for_the_password_only(world):
    old = world.account().get_totp_secret()
    for body in ({}, {"password": ""}, {"password": "Wrong-Pass-123!"}, {"password": ["x"]}):
        assert words(world.ask("show", **body)) == (403, bridge.WRONG_PASSWORD)
    assert world.noted == [(NAME, "login key", "wrong password")] * 4 and world.told == []
    answer = world.ask("show", password=PASSWORD)
    data = answer.get_json()["data"]
    assert data["key"] == old and answer.headers["Cache-Control"] == "no-store"
    assert world.told == [bridge.TOLD_SHOWN]  # whoever saw it can make the codes
    assert data["link"].startswith("otpauth://totp/SUDARSHAN:trader%40example.invalid?secret=")
    assert f"secret={old}&" in data["link"] and data["link"].endswith("issuer=SUDARSHAN")
    assert base64.b64decode(data["qr"]).startswith(b"\x89PNG")


def test_the_profile_page_is_given_no_key(world, monkeypatch):
    monkeypatch.setattr(auth_module, "get_smtp_settings", lambda: None)
    answer = world.web.get("/auth/profile-data")
    assert answer.get_json()["data"]["username"] == NAME
    assert world.account().get_totp_secret() not in answer.get_data(as_text=True)
    assert not answer.get_json()["data"].get("qr_code")


def test_nobody_else_is_answered(world):
    stranger = world.app.test_client()
    assert stranger.get(f"{API}/state").headers["Location"] == "/auth/login"
    for what in ("show", "new", "confirm", "drop"):
        answer = stranger.post(f"{API}/{what}", json={"password": PASSWORD})
        assert answer.status_code == 401 and "data" not in answer.get_json()
        assert world.web.get(f"{API}/{what}").status_code == 405
    user_db.add_user("family-viewer", "viewer@example.invalid", PASSWORD, is_admin=False)
    viewer = world.signed_in("family-viewer")
    assert words(viewer.get(f"{API}/state")) == (403, bridge.OWNER_ONLY)
    for what in ("show", "new", "confirm", "drop"):
        answer = viewer.post(f"{API}/{what}", json={"password": PASSWORD, "code": "123456"})
        assert words(answer) == (403, bridge.OWNER_ONLY)


# ----------------------------------------------------------------------------------- a new key


@pytest.mark.parametrize("two_factor", [False, True])
def test_a_new_key_counts_once_its_first_code_was_right_and_the_old_one_no_more(world, two_factor):
    world.two_factor(True)  # so that a sign-in asks for a code
    old = world.account().get_totp_secret()
    if not two_factor:
        world.two_factor(False)
    new = world.ask("new", password=PASSWORD, code=code_of(old)).get_json()["data"]["key"]
    assert new != old and len(new) == 32
    assert world.account().get_totp_secret() == old and world.told == []  # it only waits
    world.two_factor(True)
    assert signs_in_with(world, old) and not signs_in_with(world, new)

    answer = world.ask("confirm", code=f"{code_of(new)[:3]} {code_of(new)[3:]}")
    assert answer.get_json()["status"] == "success"
    user = world.account()
    assert user.get_totp_secret() == new and new not in user.totp_secret  # sealed as before
    assert user.totp_enabled and user.totp_required_for_login  # the switches stay
    assert signs_in_with(world, new) and not signs_in_with(world, old)
    assert world.told == [bridge.TOLD]
    # The switches and the password reset go by the new key too.
    said = {"totp_enabled": True, "totp_required_for_login": True}
    turn = lambda key: world.web.post(  # noqa: E731
        "/auth/2fa/configure", json={**said, "totp_code": code_of(key)}).status_code  # fmt: skip
    assert (turn(old), turn(new)) == (401, 200)
    reset = {"step": "totp", "email": MAIL}
    asks = lambda key: world.app.test_client().post(  # noqa: E731
        "/auth/reset-password", json={**reset, "totp_code": code_of(key)}).status_code  # fmt: skip
    assert (asks(old), asks(new)) == (400, 200)
    # Sent again because its answer was lost: it is in use, and that is told once.
    assert world.ask("confirm", code=code_of(new)).status_code == 200
    assert world.told == [bridge.TOLD] and not state_of(world)["waiting"]


def test_while_2fa_is_on_a_new_key_needs_the_code_of_now_beside_the_password(world):
    world.two_factor(True)
    old = world.account().get_totp_secret()
    assert words(world.ask("new", password="no", code=code_of(old))) == (403, bridge.WRONG_PASSWORD)
    for typed in (None, "", "12345", "12a456", "１２３４５６", 123456):
        assert words(world.ask("new", password=PASSWORD, code=typed)) == (400, bridge.NEEDS_CODE)
    late = code_of(old)
    Clock.at += 60
    assert words(world.ask("new", password=PASSWORD, code=late)) == (403, bridge.WRONG_CODE)
    assert world.noted == [(NAME, "login key", "wrong password"), (NAME, "login key", "wrong code")]


def test_a_wrong_first_code_changes_nothing_and_the_old_keys_own_is_named(world):
    old = world.account().get_totp_secret()
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    wrong = next(c for c in ("000000", "111111", "222222") if c not in (code_of(new), code_of(old)))
    assert words(world.ask("confirm", code=wrong)) == (403, bridge.WRONG_NEW_CODE)
    assert words(world.ask("confirm")) == (403, bridge.WRONG_NEW_CODE)
    assert words(world.ask("confirm", code=code_of(old))) == (403, bridge.OLD_KEYS_CODE)
    assert world.account().get_totp_secret() == old and world.told == []
    # A second start replaces the first: only the key shown last can take the old one's place.
    newer = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    assert world.ask("confirm", code=code_of(new)).status_code == 403
    assert world.ask("confirm", code=code_of(newer)).status_code == 200


def test_the_code_a_phone_makes_must_be_the_one_sign_in_would_take(world):
    """A phone a minute off would pass a kinder check here and then be refused at every sign-in."""
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    a_minute_ago = code_of(new)
    Clock.at += 60
    assert words(world.ask("confirm", code=a_minute_ago)) == (403, bridge.WRONG_NEW_CODE)
    assert world.ask("confirm", code=code_of(new)).status_code == 200


def test_a_code_that_ran_out_as_it_was_typed_is_not_called_another_keys(world, monkeypatch):
    """Second look at v0.29.1: the form that says which entry to keep named the right one wrong."""
    old = world.account().get_totp_secret()
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    late, olds = code_of(new), code_of(old)
    Clock.at += 30
    assert words(world.ask("confirm", code=late)) == (403, bridge.RAN_OUT)
    assert words(world.ask("confirm", code=olds)) == (403, bridge.OLD_KEYS_CODE)
    assert world.account().get_totp_secret() == old  # the words only: it is still refused
    forget_what_waits(monkeypatch)
    late = code_of(old)
    Clock.at += 30
    assert refusal(world.ask("confirm", code=late)) == (409, bridge.RAN_OUT, "nothing_waits")
    assert refusal(world.ask("confirm", code=code_of(old))) == (409, bridge.THIS_ONE, "in_use")


@pytest.mark.parametrize("used", [False, True])
def test_a_key_is_put_in_the_place_of_the_one_it_was_made_over_only(world, used):
    """The kit on the laptop makes a key of its own, within the ten minutes of a change that went
    wrong: a code of the key before it put that one back, with no password asked."""
    first = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    if used:
        assert world.ask("confirm", code=code_of(first)).status_code == 200
    by_the_kit = pyotp.random_base32()
    user = world.account()
    user.totp_secret = auth_db.encrypt_token(by_the_kit)
    user_db.db_session.commit()
    assert not state_of(world)["waiting"]
    assert refusal(world.ask("confirm", code=code_of(first)))[2] == "nothing_waits"
    assert refusal(world.ask("drop"))[2] == "nothing_waits"
    assert world.account().get_totp_secret() == by_the_kit


def refusal(answer) -> tuple[int, str, str]:
    return *words(answer), answer.get_json()["kind"]


def forget_what_waits(monkeypatch):
    """Ten minutes later, or after a restart."""
    monkeypatch.setattr(bridge, "_waiting", LockedTTLCache(maxsize=8, ttl=bridge.WAITS_S))


def test_a_key_waits_ten_minutes_and_not_over_a_restart(world, monkeypatch):
    old = world.account().get_totp_secret()
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    forget_what_waits(monkeypatch)
    lapsed = refusal(world.ask("confirm", code=code_of(new)))
    assert lapsed == (409, bridge.NOT_THIS_ONE, "nothing_waits")
    assert refusal(world.ask("drop")) == (409, bridge.NOT_WAITING, "nothing_waits")
    # The entry that is right is named by its own code, and by nothing else.
    assert refusal(world.ask("confirm", code=code_of(old))) == (409, bridge.THIS_ONE, "in_use")
    assert world.account().get_totp_secret() == old and world.told == []
    assert bridge.WAITS_S == 600
    assert "10 minutes" in bridge.NOT_WAITING and "10 minutes" in bridge.NOT_THIS_ONE


@pytest.mark.parametrize("later", [False, True])
def test_a_change_whose_answer_was_lost_is_never_said_to_have_kept_the_old_key(
    world, monkeypatch, later
):
    """Review of v0.29.1: "Keep the old key" said yes, and a code sent after ten minutes was told
    "the old key still works", while only the new one signed in."""
    world.two_factor(True)
    old = world.account().get_totp_secret()
    data = world.ask("new", password=PASSWORD, code=code_of(old)).get_json()["data"]
    new, in_use = data["key"], bridge.IN_USE.format(made=data["made"])
    assert world.ask("confirm", code=code_of(new)).status_code == 200  # and the phone never heard
    if later:
        forget_what_waits(monkeypatch)
        assert refusal(world.ask("drop")) == (409, bridge.NOT_WAITING, "nothing_waits")
        assert refusal(world.ask("confirm", code=code_of(old)))[2] == "nothing_waits"
        assert refusal(world.ask("confirm", code=code_of(new))) == (409, bridge.THIS_ONE, "in_use")
    else:
        assert refusal(world.ask("drop")) == (409, in_use, "in_use")
        assert refusal(world.ask("confirm", code=code_of(old))) == (409, in_use, "in_use")
        assert world.ask("confirm", code=code_of(new)).status_code == 200
    assert signs_in_with(world, new) and not signs_in_with(world, old)
    assert world.told == [bridge.TOLD]


@pytest.mark.parametrize("two_factor", [False, True])
def test_a_code_of_any_entry_is_told_whether_its_key_is_in_use_at_any_later_time(
    world, monkeypatch, two_factor
):
    """E33: "The new key is in use" was gone with the page, and nothing said later which entry of
    the app was right. A check changes nothing."""
    world.two_factor(two_factor)
    old = world.account().get_totp_secret()
    new = world.ask("new", password=PASSWORD, code=code_of(old)).get_json()["data"]["key"]
    # While the new one waits: the old one is in use, and the new one's code is named for what it is.
    assert world.ask("check", code=code_of(old)).get_json()["data"] == {"words": bridge.THIS_ONE}
    assert words(world.ask("check", code=code_of(new))) == (403, bridge.WAITS_YET)
    assert world.account().get_totp_secret() == old and state_of(world)["waiting"]
    assert world.ask("confirm", code=code_of(new)).status_code == 200
    forget_what_waits(monkeypatch)
    world.noted.clear()
    world.told.clear()
    answer = world.ask("check", code=f" {code_of(new)[:3]} {code_of(new)[3:]}")
    assert answer.status_code == 200 and answer.get_json()["data"] == {"words": bridge.THIS_ONE}
    assert world.noted == []
    assert words(world.ask("check", code=code_of(old))) == (403, bridge.NOT_IN_USE)
    for typed in ("", "12345", "abcdef", None):
        assert words(world.ask("check", code=typed)) == (403, bridge.NOT_IN_USE)
    assert world.noted == [(NAME, "login key", "wrong code")] * 5
    at = Clock.at
    monkeypatch.setattr(Clock, "at", at + 31)
    late = pyotp.TOTP(new).at(at)
    assert words(world.ask("check", code=late)) == (403, bridge.RAN_OUT)
    assert world.account().get_totp_secret() == new and world.told == []
    # Nobody is sent to delete an entry by a check that found nothing.
    assert "delete" not in bridge.NOT_IN_USE and "delete" not in bridge.WAITS_YET


def test_a_page_that_was_closed_finds_the_key_still_waiting_and_can_drop_it(world):
    assert state_of(world) == {"two_factor": False, "waiting": False, "made": ""}
    world.two_factor(True)
    old = world.account().get_totp_secret()
    data = world.ask("new", password=PASSWORD, code=code_of(old)).get_json()["data"]
    waits = {"two_factor": True, "waiting": True, "made": data["made"]}
    assert state_of(world) == waits  # that it waits and its name, not the key
    assert world.ask("drop").status_code == 200 and not state_of(world)["waiting"]
    assert world.ask("confirm", code=code_of(data["key"])).status_code == 409
    assert world.account().get_totp_secret() == old


def test_each_new_entry_has_its_own_name_in_the_app(world, monkeypatch):
    """Two entries of one name, and "Delete the old entry": the wrong one is a lock-out."""
    at = {"now": datetime(2026, 12, 28, 16, 40, 5, tzinfo=bridge.IST)}
    clock = SimpleNamespace(now=lambda zone: at["now"].astimezone(zone))
    monkeypatch.setattr(bridge, "datetime", clock)
    first = world.ask("new", password=PASSWORD).get_json()["data"]
    at["now"] = datetime(2027, 1, 3, 9, 5, tzinfo=bridge.IST)
    second = world.ask("new", password=PASSWORD).get_json()["data"]
    assert (first["made"], second["made"]) == ("28 Dec 16.40", "3 Jan 09.05")
    for data in (first, second):
        entry = pyotp.parse_uri(data["link"])
        assert (entry.issuer, entry.name) == ("SUDARSHAN", f"{MAIL} {data['made']}")
        assert entry.secret == data["key"]
    answer = world.ask("confirm", code=code_of(second["key"]))
    assert answer.get_json()["data"] == {"made": "3 Jan 09.05"}


def test_a_change_that_cannot_be_saved_says_so_and_can_be_tried_again(world, monkeypatch, caplog):
    old = world.account().get_totp_secret()
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    sealed = bridge._waiting.get(world.account().id).sealed

    def locked():
        # As SQLAlchemy says it: with the statement's values, the sealed key among them.
        raise OperationalError("UPDATE users SET totp_secret=?", (sealed, 1), OSError("locked"))

    with monkeypatch.context() as patch:
        patch.setattr(user_db.db_session, "commit", locked, raising=False)
        assert words(world.ask("confirm", code=code_of(new))) == (500, bridge.NOT_SAVED)
    assert "could not be saved (OperationalError)" in caplog.text and sealed not in caplog.text
    assert world.account().get_totp_secret() == old and world.told == []
    assert world.ask("confirm", code=code_of(new)).status_code == 200


def test_a_reset_the_old_key_approved_ends_with_it(world):
    old = world.account().get_totp_secret()
    thief = world.app.test_client()
    approved = thief.post("/auth/reset-password",
                          json={"step": "totp", "email": MAIL, "totp_code": code_of(old)})  # fmt: skip
    token = approved.get_json()["token"]
    assert user_db.PasswordResetGrant.query.count() == 1
    new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
    assert world.ask("confirm", code=code_of(new)).status_code == 200
    assert user_db.PasswordResetGrant.query.count() == 0  # in the change itself, not after it
    late = thief.post("/auth/reset-password", json={
        "step": "password", "email": MAIL, "token": token, "password": "Other-Pass-123!"})  # fmt: skip
    assert late.status_code == 400 and world.account().check_password(PASSWORD)


def test_no_key_is_in_the_log_or_in_the_cookie(world, caplog):
    with caplog.at_level(logging.DEBUG):
        old = world.ask("show", password=PASSWORD).get_json()["data"]["key"]
        new = world.ask("new", password=PASSWORD).get_json()["data"]["key"]
        with world.web.session_transaction() as cookie:
            held = json.dumps(dict(cookie), default=str)
        assert world.ask("confirm", code=code_of(new)).status_code == 200
    for key in (old, new):
        assert key not in caplog.text and key not in held
    assert "the new one is in use" in caplog.text


def test_a_flood_of_tries_is_told_to_wait_in_words(world, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", True)
    limiter.reset()
    answers = [world.ask("show", password="no") for _ in range(6)]
    assert [a.status_code for a in answers] == [403] * 5 + [429]
    assert answers[-1].get_json()["message"] == bridge.TOO_MANY
    limiter.reset()


def test_a_visitor_who_is_not_signed_in_uses_up_none_of_the_owners_tries(world, monkeypatch):
    """Behind nginx everybody has the one address that the tries are counted by."""
    monkeypatch.setattr(limiter, "enabled", True)
    limiter.reset()
    stranger = world.app.test_client()
    routes = ("show", "new", "confirm", "check")
    for what in routes:
        for _ in range(8):
            assert stranger.post(f"{API}/{what}", json={"password": "no"}).status_code == 401
    answers = [world.ask(what, password="no").status_code for what in routes]
    assert answers == [403, 403, 409, 403]
    limiter.reset()


# ------------------------------------------------------------------------------- the last code


def test_the_last_codes_time_has_its_zone(world):
    with world.web.session_transaction() as cookie:
        cookie["totp_verified_at"] = "2026-12-28T08:12:05.123456"
    said = world.web.get("/auth/2fa/status").get_json()["last_totp_verified_at"]
    assert datetime.fromisoformat(said) == datetime(2026, 12, 28, 8, 12, 5, 123456, tzinfo=UTC)
    assert world.signed_in().get("/auth/2fa/status").get_json()["last_totp_verified_at"] is None
