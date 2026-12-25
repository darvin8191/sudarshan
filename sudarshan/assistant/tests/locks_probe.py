"""What the real app registers under each setting of the assistant's locks (M17.9, P8 10.2 item 5).

test_assistant_locks.py runs this in an interpreter of its own, in an empty temporary folder, with
the environment the G5 walk uses:

    python -m sudarshan.assistant.tests.locks_probe <report.json>

It builds OpenAlgo's app from app.py's own ``create_app`` (the G5 probe's loader and stand-ins:
no thread, no connection, no process) once per case below, and writes what ``POST /mcp`` and
``GET /auth/csrf-token`` (a route every start has) answered and whether the MCP rules exist. It judges nothing.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from sudarshan.family.tests import g5_probe

#: name -> the lock settings of that start (None: the key is absent from the environment).
CASES = {
    "upstream_defaults": {"OPENALGO_MCP_READ_ONLY": None, "MCP_OAUTH_WRITE_SCOPE_ENABLED": None},
    "tools_not_read_only": {
        "OPENALGO_MCP_READ_ONLY": "0",
        "MCP_OAUTH_WRITE_SCOPE_ENABLED": "False",
    },
    "write_scope_on": {"OPENALGO_MCP_READ_ONLY": "1", "MCP_OAUTH_WRITE_SCOPE_ENABLED": "True"},
    "locked": {"OPENALGO_MCP_READ_ONLY": "1", "MCP_OAUTH_WRITE_SCOPE_ENABLED": "False"},
}


def _ask(client, token: str) -> int:
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": f"Bearer {token}"},
        base_url=g5_probe.BASE_URL,
    ).status_code


def cutoff_on_the_real_transport(app) -> dict:
    """M17.9 (P8 10.2 item 6): a token that worked a second ago is refused once access is ended,
    an open stream closes, and a token issued after it works."""
    import time

    from sudarshan.assistant import cutoff
    from utils.oauth_tokens import issue_access_token

    if not os.environ.get("SUDARSHAN_RISK_DB", "").startswith(f"{Path.cwd().resolve()}/"):
        raise SystemExit("SUDARSHAN_RISK_DB does not point into this folder: refusing to run")
    seen: dict = {}
    with app.app_context():
        token, _ttl, _jti = issue_access_token(
            user_id=1, client_id="probe", scope="read:market read:account"
        )
    client = app.test_client()
    seen["before"] = _ask(client, token)
    from blueprints import mcp_oauth
    from utils import oauth_codes

    def consent():
        return oauth_codes.issue(
            client_id="probe", redirect_uri="https://example.invalid/cb", scope="read:market",
            user_id=1, code_challenge="c", code_challenge_method="S256", state=None,
        ).code  # fmt: skip

    early = consent()
    stream = client.get(
        "/mcp",
        headers={"Authorization": f"Bearer {token}"},
        base_url=g5_probe.BASE_URL,
        buffered=False,
    )
    chunks = iter(stream.response)
    seen["stream_opened"] = stream.status_code == 200 and b"connected" in next(chunks)
    done = cutoff.end_all_access("probe", revoke=False)
    seen["cutoff_recorded"] = done["cutoff"]
    started = time.monotonic()
    seen["stream_rest"] = b"".join(chunks).decode()
    seen["stream_closed_in_s"] = round(time.monotonic() - started, 2)
    stream.close()
    refused = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": f"Bearer {token}"},
        base_url=g5_probe.BASE_URL,
    )
    seen["after"] = refused.status_code
    seen["after_challenge"] = refused.headers.get("WWW-Authenticate", "")
    seen["stream_after"] = client.get(
        "/mcp", headers={"Authorization": f"Bearer {token}"}, base_url=g5_probe.BASE_URL
    ).status_code
    time.sleep(1.1)  # tokens carry whole seconds: one from the next second is a new sign-in's
    with app.app_context():
        later, _ttl, _jti = issue_access_token(
            user_id=1, client_id="probe", scope="read:market read:account"
        )
    seen["new_token"] = _ask(client, later)
    # the token route's own read of a consent code (the name the route calls)
    seen["code_from_before"] = mcp_oauth.consume_code(early) is not None
    seen["code_from_after"] = mcp_oauth.consume_code(consent()) is not None
    return seen


APP_ID, GOES_TO = "probe-app", "https://claude.example.invalid/api/mcp/auth_callback"
VERIFIER = "probe-verifier-" + "v" * 40


def _rpc(client, token: str, method: str, **params) -> dict:
    answer = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        headers={"Authorization": f"Bearer {token}"},
        base_url=g5_probe.BASE_URL,
    )
    return answer.get_json()


def consent_on_the_real_app(app) -> dict:
    """M17.9 (S3a, S3b): the consent page as each caller gets it, and what the sign-in it gives
    can list and call."""
    import base64
    import hashlib
    from urllib.parse import parse_qs, urlsplit

    from database.oauth_db import OAuthClient, db_session

    seen: dict = {}
    with app.app_context():
        g5_probe.add_owner()
        db_session.add(
            OAuthClient(client_id=APP_ID, client_name="Claude <b>bold</b>", approved=True,
                        redirect_uris=json.dumps([GOES_TO]), client_secret_hash=None)
        )  # fmt: skip
        db_session.commit()
        db_session.remove()
    digest = hashlib.sha256(VERIFIER.encode()).digest()
    asked = {
        "response_type": "code", "client_id": APP_ID, "redirect_uri": GOES_TO, "state": "st-1",
        "scope": "read:market read:account", "code_challenge_method": "S256",
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
    }  # fmt: skip
    login = {"logged_in": True, "login_time": g5_probe.ist_now()}
    owner, token = g5_probe.session_cookie(app, {**login, "user": g5_probe.OWNER})
    other, _ = g5_probe.session_cookie(app, {**login, "user": g5_probe.NOT_THE_OWNER})
    client = app.test_client(use_cookies=False)

    def page(cookie=None, **changed):
        answer = client.get(
            "/oauth/authorize", query_string={**asked, **changed}, base_url=g5_probe.BASE_URL,
            headers={"Cookie": cookie} if cookie else {},
        )  # fmt: skip
        return {"status": answer.status_code, "to": answer.headers.get("Location", ""),
                "csp": answer.headers.get("Content-Security-Policy", ""),
                "body": answer.get_data(as_text=True)}  # fmt: skip

    seen["nobody"], seen["owner"], seen["other"] = page(), page(owner), page(other)
    seen["family"] = page(f"{g5_probe.FAMILY_COOKIE}=" + "f" * 43)
    seen["write"] = page(owner, scope="read:market write:orders")
    seen["registers"] = {}
    for scope in ("read:market", "write:orders"):
        answer = client.post(
            "/oauth/register", base_url=g5_probe.BASE_URL,
            json={"client_name": "x", "redirect_uris": [GOES_TO], "scope": scope},
        )  # fmt: skip
        seen["registers"][scope] = [answer.status_code, answer.get_json().get("error")]
    offered = client.get("/.well-known/oauth-authorization-server", base_url=g5_probe.BASE_URL)
    seen["offered"] = offered.get_json()["scopes_supported"]
    allowed = client.post(
        "/oauth/authorize", base_url=g5_probe.BASE_URL,
        data={**asked, "decision": "approve", "csrf_token": token},
        headers={"Cookie": owner, "Referer": f"{g5_probe.BASE_URL}/oauth/authorize"},
    )  # fmt: skip
    back = urlsplit(allowed.headers.get("Location", ""))
    code = parse_qs(back.query).get("code", [""])[0]
    seen["allowed"] = [allowed.status_code, f"{back.scheme}://{back.netloc}{back.path}", bool(code)]
    exchange = client.post(
        "/oauth/token", base_url=g5_probe.BASE_URL,
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": GOES_TO,
              "code_verifier": VERIFIER, "client_id": APP_ID},
    )  # fmt: skip
    granted = exchange.get_json()
    seen["granted"] = [exchange.status_code, granted.get("scope")]
    access = granted.get("access_token", "")
    seen["hello"] = _rpc(client, access, "initialize").get("result")
    listed = _rpc(client, access, "tools/list").get("result", {}).get("tools", [])
    seen["listed"] = {tool["name"]: tool.get("annotations", {}) for tool in listed}
    seen["refused"] = {
        name: _rpc(client, access, "tools/call", name=name, arguments={}).get("error")
        for name in ("place_order", "cancel_all_orders", "analyzer_toggle", "send_telegram_alert",
                     "get_instruments", "no_such_tool")
    }  # fmt: skip
    return seen


def main(argv: list[str]) -> int:
    report_path = Path(argv[1])
    g5_probe.refuse_unless_isolated(Path.cwd().resolve())
    import dotenv

    dotenv.load_dotenv = lambda *args, **kwargs: False
    dotenv.main.load_dotenv = dotenv.load_dotenv
    g5_probe.guard_the_machine()
    module = g5_probe.load_app_module()
    g5_probe.stub_start_up(module)
    report = {}
    for name, settings in CASES.items():  # the locked case last: it imports the MCP server
        for key, value in settings.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value
        app = g5_probe.build_app(module, react=False)
        if not report:
            g5_probe.create_tables(module, app)
        app.db_ready.set()
        client = app.test_client()
        call = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            base_url=g5_probe.BASE_URL,
        )
        report[name] = {
            # /oauth/device/ is upstream's device sign-in, not remote MCP: always registered, and
            # answered only while the admin has it on.
            "mcp_rules": sorted(
                rule.rule
                for rule in app.url_map.iter_rules()
                if rule.rule == "/mcp"
                or rule.rule.startswith(("/oauth/", "/.well-known/oauth"))
                and not rule.rule.startswith("/oauth/device/")
            ),
            "mcp_status": call.status_code,
            "mcp_challenge": call.headers.get("WWW-Authenticate", ""),
            "app_status": client.get("/auth/csrf-token", base_url=g5_probe.BASE_URL).status_code,
        }
        if name == "locked":
            report[name]["cutoff"] = cutoff_on_the_real_transport(app)
            report[name]["consent"] = consent_on_the_real_app(app)
            from utils.mcp_tool_registry import _load_mcpserver_module

            mcpserver = _load_mcpserver_module()
            report[name]["tools_registered"] = sorted(mcpserver.ACTIVE_TOOL_NAMES)
            report[name]["write_tools_registered"] = sorted(
                meta.name
                for meta in mcpserver.TOOL_META.values()
                if meta.registered and not meta.read_only
            )
    report_path.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
