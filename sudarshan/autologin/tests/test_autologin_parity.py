"""The auto-login stores a token the way a manual Upstox login does, and keeps doing so.

``_apply_token`` repeats the persistence half of ``utils.auth_utils.handle_auth_success`` rather
than calling it, because that function also writes a browser session cookie, which an unattended
login must not create. Two tests keep the copy honest:

* behaviour: both run against the same recorders and must make the same calls, in the same order,
  with the same token arguments. The documented differences: the device label and type; the
  active-session row, which the auto-login writes before the token, not after it (v0.19.0 server
  review L1, ``test_autologin_row_window.py``), and writes again under the commit guard if a stale
  cookie's teardown cleared it meanwhile (v0.19.0 verifier V1, ``test_autologin_teardown_race.py``);
  and the login's own record, which goes in the token's commit, not after it (v0.26.0 review,
  ``test_autologin_e2e.py``);
* upstream drift: the set of calls inside ``handle_auth_success`` is pinned. When OpenAlgo adds a
  step there, this fails and says what to re-check, instead of the auto-login silently skipping it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from autologin_app import OWNER, FakeSocketIO, Recorder, WallClock, reset_openalgo_db
from autologin_fakes import FAKE_TOKEN, MONDAY_0835
from flask import Flask

import blueprints.sudarshan_autologin as bp_module
import database.auth_db as auth_db
import extensions
import utils.auth_utils as auth_utils

REPO = Path(__file__).resolve().parents[3]

#: Everything handle_auth_success calls, as of OpenAlgo 2.0.4.4. Browser-only: _refused_login (the
#: page a refused login is sent to), g.get (what a browser's login staged: nothing for the
#: auto-login), get_real_ip, get_session_expiry_time, is_ajax_request, jsonify, mark_signed_in
#: (the browser's sign-in stamp), redirect, request.headers.get, set_session_login_time, url_for.
#: Persistence (mirrored by _apply_token): the rest, among them the commit guard, the fence's
#: checks (_commit_refusal), the broker keys' publication and the deferred feed teardown (effect).
HANDLE_AUTH_SUCCESS_CALLS = {
    "_commit_refusal",
    "_refused_login",
    "auth_commit_guard",
    "effect",
    "end_broker_session_for_switch",
    "g.get",
    "get_active_sessions",
    "get_real_ip",
    "get_session_expiry_time",
    "is_ajax_request",
    "jsonify",
    "len",
    "live_broker",
    "log_login_attempt",
    "logger.error",
    "logger.exception",
    "logger.info",
    "mark_signed_in",
    "publish_broker_keys",
    "published.pop",
    "published_snapshot",
    "redirect",
    "register_session",
    "request.headers.get",
    "resolve",
    "restore_published",
    "secrets.token_hex",
    "set_session_login_time",
    "socketio.emit",
    "start_master_contract_for_login",
    "upsert_auth",
    "url_for",
}


def _calls_in(path: Path, function: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function)
    names = set()
    for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
        func, parts = call.func, []
        while isinstance(func, ast.Attribute):
            parts.append(func.attr)
            func = func.value
        if isinstance(func, ast.Name):
            parts.append(func.id)
            names.add(".".join(reversed(parts)))
    return names


def test_handle_auth_success_has_not_changed_under_us():
    found = _calls_in(REPO / "utils" / "auth_utils.py", "handle_auth_success")
    assert found == HANDLE_AUTH_SUCCESS_CALLS, (
        "utils.auth_utils.handle_auth_success changed upstream. Compare it with "
        "blueprints/sudarshan_autologin._apply_token, mirror any new persistence step there, "
        f"then update HANDLE_AUTH_SUCCESS_CALLS. Added: {sorted(found - HANDLE_AUTH_SUCCESS_CALLS)}, "
        f"removed: {sorted(HANDLE_AUTH_SUCCESS_CALLS - found)}"
    )


#: The keys resolve() hands both paths, so both can be seen publishing the same keys.
KEYS = object()


class _Upsert(Recorder):
    """upsert_auth as the real one runs its fence: the login's final checks and the keys'
    publication, under the guard, immediately before the write; a refusal stores nothing."""

    def __call__(self, *args, **kwargs):
        fence = kwargs.get("fence")
        if fence is not None and fence() is not None:
            raise AssertionError("the fence refused the parity login")
        return super().__call__(*args, **kwargs)


def _recorders(monkeypatch, module, log):
    """Point every persistence call of ``module``'s login path at shared recorders."""
    import utils.broker_keys as broker_keys

    targets = {
        "upsert_auth": _Upsert("upsert_auth", log, 1),
        "start_master_contract_for_login": Recorder(
            "start_master_contract_for_login", log, "cached"
        ),
    }
    for name, recorder in targets.items():
        monkeypatch.setattr(module, name, recorder)
    # The fence's checks and the keys' publication, read at call time by both paths. The keys
    # are a marker: both paths must publish the keys resolve() gave them.
    monkeypatch.setattr(auth_utils, "_commit_refusal", Recorder("_commit_refusal", log, None))
    monkeypatch.setattr(broker_keys, "resolve", Recorder("resolve", log, KEYS))
    monkeypatch.setattr(broker_keys, "live_broker", Recorder("live_broker", log, "upstox"))
    monkeypatch.setattr(broker_keys, "published_snapshot", Recorder("published_snapshot", log, {}))
    monkeypatch.setattr(broker_keys, "publish_broker_keys", Recorder("publish_broker_keys", log, True))
    monkeypatch.setattr(broker_keys, "restore_published", Recorder("restore_published", log))
    sessions = Recorder("get_active_sessions", log, [{"session_id": "s"}])
    register = Recorder("register_session", log, True)
    attempt = Recorder("log_login_attempt", log)
    socket = FakeSocketIO(log)
    if module is auth_utils:  # handle_auth_success imports these at call time
        monkeypatch.setattr(auth_db, "register_session", register)
        monkeypatch.setattr(auth_db, "get_active_sessions", sessions)
        monkeypatch.setattr(auth_db, "log_login_attempt", attempt)
        monkeypatch.setattr(extensions, "socketio", socket)
    else:
        monkeypatch.setattr(module, "register_session", register)
        monkeypatch.setattr(module, "get_active_sessions", sessions)
        monkeypatch.setattr(module, "_record_login", attempt)
        monkeypatch.setattr(module, "socketio", socket)
        monkeypatch.setattr(module, "remove_session", Recorder("remove_session", log))
        monkeypatch.setattr(module, "_keep_session_row", Recorder("_keep_session_row", log))


def _manual_upstox_login(monkeypatch):
    """What brlogin's generic OAuth branch does for Upstox after a successful code exchange."""
    log: list = []
    _recorders(monkeypatch, auth_utils, log)
    app = Flask("parity")
    app.secret_key = "test-only"  # pragma: allowlist secret
    with app.test_request_context(
        "/upstox/callback", headers={"Accept": "application/json", "User-Agent": "phone"}
    ):
        auth_utils.handle_auth_success(FAKE_TOKEN, OWNER, "upstox", feed_token=None)
    return log


def _auto_login(monkeypatch, vault):
    """The auto-login's store, inside a request as the worker's report runs it (no cookie)."""
    log: list = []
    _recorders(monkeypatch, bp_module, log)
    monkeypatch.setattr(bp_module, "_vault", lambda: vault)
    app = Flask("parity")
    app.secret_key = "test-only"  # pragma: allowlist secret
    with app.test_request_context("/sudarshan/autologin/internal/report", method="POST"):
        bp_module._apply_token(OWNER, FAKE_TOKEN)
    return [entry for entry in log if entry[0] != "remove_session"]


def _as_the_auto_login_orders_them(names: list[str]) -> list[str]:
    """A manual login's calls with its two records moved to where the auto-login writes them.

    The session row after the login's first checks, before anything under the commit guard, and,
    under the guard, the check that it is still on record (written again if not). The login
    record last in the write's fence, so the token's own commit stores it.
    """
    moved = [name for name in names if name not in ("register_session", "log_login_attempt")]
    assert len(moved) == len(names) - 2, names
    moved.insert(moved.index("live_broker"), "register_session")
    moved.insert(moved.index("live_broker") + 1, "_keep_session_row")
    moved.insert(moved.index("upsert_auth"), "log_login_attempt")
    return moved


def test_same_calls_same_order_same_token_arguments(monkeypatch, vault):
    manual = _manual_upstox_login(monkeypatch)
    monkeypatch.undo()
    auto = _auto_login(monkeypatch, vault)

    assert [name for name, _, _ in auto] == _as_the_auto_login_orders_them(
        [name for name, _, _ in manual]
    )
    by_name = {name: (args, kwargs) for name, args, kwargs in manual}
    for name, args, kwargs in auto:
        if name == "upsert_auth":
            manual_args, manual_kwargs = by_name[name]
            plain = {k: v for k, v in kwargs.items() if k not in ("fence", "defer")}
            manual_plain = {k: v for k, v in manual_kwargs.items() if k not in ("fence", "defer")}
            assert (
                (args, plain)
                == (manual_args, manual_plain)
                == ((OWNER, FAKE_TOKEN, "upstox"), {"feed_token": None, "user_id": None})
            )
            # Both write under the guard with a fence and hand the feed teardown back.
            assert callable(kwargs["fence"]) and callable(manual_kwargs["fence"])
            assert isinstance(kwargs["defer"], list) and isinstance(manual_kwargs["defer"], list)
        elif name in ("_commit_refusal", "resolve"):
            assert (args, kwargs) == by_name[name]
        elif name == "publish_broker_keys":
            # The keys resolve() gave; a browser's login may also name the generation it read
            # (if_generation), which is None for one that staged nothing, as here.
            manual_args, manual_kwargs = by_name[name]
            assert args == manual_args == (KEYS,)
            assert manual_kwargs.get("if_generation") is None and kwargs == {}
        elif name in (
            "start_master_contract_for_login",
            "get_active_sessions",
            "socketio.emit",
        ):
            assert (args, kwargs) == by_name[name]
        elif name == "_keep_session_row":
            assert args[0] == OWNER and len(args[1]) == 64
        elif name == "register_session":
            manual_kwargs = by_name[name][1]
            assert kwargs["username"] == manual_kwargs["username"] == OWNER
            assert kwargs["broker"] == manual_kwargs["broker"] == "upstox"
            assert kwargs["device_info"] == bp_module.AUTOLOGIN_DEVICE
            assert len(kwargs["session_id"]) == len(manual_kwargs["session_id"]) == 64
        elif name == "log_login_attempt":
            # What it writes: test_the_login_record_is_the_one_openalgo_writes.
            assert (args, kwargs) == ((OWNER,), {})
            assert by_name[name][1]["login_type"] == "oauth"


def test_the_login_record_is_the_one_openalgo_writes(monkeypatch):
    """The auto-login adds its Login activity row itself, so that the token's commit stores it.
    Every column but the row's id is what ``log_login_attempt`` writes for the same login."""
    reset_openalgo_db()
    clock = WallClock(monkeypatch, MONDAY_0835)
    auth_db.log_login_attempt(
        username=OWNER,
        ip_address=None,
        device_info=bp_module.AUTOLOGIN_DEVICE,
        status="success",
        login_type=bp_module.LOGIN_TYPE,
        broker=bp_module.BROKER,
    )
    bp_module._record_login(OWNER)
    auth_db.db_session.commit()
    auth_db.db_session.remove()
    columns = [c.name for c in auth_db.LoginAttempt.__table__.columns if c.name != "id"]
    openalgos, ours = (
        {name: getattr(row, name) for name in columns}
        for row in auth_db.LoginAttempt.query.order_by(auth_db.LoginAttempt.id).all()
    )
    auth_db.db_session.remove()
    assert ours == openalgos
    assert ours["timestamp"].replace(tzinfo=None) == clock.at.replace(tzinfo=None)


def test_the_upstox_oauth_callback_passes_no_feed_token_or_user_id():
    """brlogin's generic branch, which Upstox takes, hands handle_auth_success no user id."""
    source = (REPO / "blueprints" / "brlogin.py").read_text(encoding="utf-8")
    generic = source.split('    else:\n        code = request.args.get("code")', 1)[1]
    assert "auth_token, error_message = auth_function(code)" in generic
    special = 'if broker in ["angel", "compositedge", "pocketful", "definedge", "dhan", "motilal", "rmoney", "iiflcapital", "nuvama"]'
    assert special in source and '"upstox"' not in special
    # Since upstream 2.0.3.3 the callback stores through _complete_login, which claims the
    # server-started login and then calls handle_auth_success with what it was given.
    assert (
        'return _complete_login(auth_token, session["user"], broker, feed_token=feed_token)'
        in source
    )
    assert (
        "return handle_auth_success(auth_token, username, broker, feed_token=feed_token, user_id=user_id)"
        in source
    )
