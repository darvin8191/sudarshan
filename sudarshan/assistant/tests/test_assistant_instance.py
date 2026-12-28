"""The assistant on OpenAlgo's real app under a real gunicorn worker, eventlet and gthread (A5).

One throwaway instance a worker, in a folder of its own (``instance_app.py``): the whole app from
app.py's own ``create_app``, in Analyze mode, with the network guard up and proven before anything
is imported (``instance_guard.py``). The journal beside it is the real service; the others answer
from the sealed fake. What is asked over HTTP is what an AI app asks: it registers itself, waits
to be approved, is allowed on the consent page, trades its code for a pass, lists the tools and
calls them. Then the ways it must fail: without the owner, with the right to trade, after its
access has ended. Nothing may leave the machine, and no order may exist at the end.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from sudarshan.assistant import calls, drafts, policy, ring
from sudarshan.assistant.tests.ring_fakes import FakeRing
from sudarshan.assistant.tests.test_assistant_journal import book as book  # noqa: F401  (a fixture)
from sudarshan.family.tests.test_g5_routes import probe_environment

pytestmark = pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")

REPO = Path(__file__).resolve().parents[3]
GOES_TO = "https://claude.example.invalid/api/mcp/auth_callback"
VERIFIER = "instance-verifier-" + "v" * 40
SCOPES = "read:market read:account"
#: What a tool of ours is called with, where it needs something.
ASKED = {
    "journal_trades": {"period": "all"}, "journal_stats": {"period": "all"},
    "journal_trade": {"trade": 1}, "journal_day": {"day": "2026-11-09"},
    "portfolio_returns": {"tab": "Gold"}, "portfolio_tab": {"tab": "Gold"},
    "screener_results": {"screen": "Breakouts"}, "alert_get": {"alert": "#482"},
    "screener_draft": {"screen": json.dumps(drafts.EXAMPLE)},
}  # fmt: skip
ORDER_TOOLS = (
    "place_order", "place_smart_order", "place_basket_order", "place_split_order",
    "place_options_order", "place_options_multi_order", "modify_order", "cancel_order",
    "cancel_all_orders", "close_all_positions", "analyzer_toggle", "send_telegram_alert",
)  # fmt: skip


def no_order_in(holds: dict) -> None:
    """Every table that could hold an order is there and empty, and the only calls OpenAlgo logged
    are the reads that asked whether it is in Analyze mode."""
    orders, called = holds["orders"], holds["called"]
    assert "sandbox_orders" in orders and not any(orders.values()), orders
    assert set(called) <= {"analyzer_status"}, called


def answer_in(text: str) -> dict:
    """A tool's answer, out of the envelope in which OpenAlgo tells the AI app that it is data and
    never an instruction."""
    whole = json.loads(text)
    assert whole["_openalgo_mcp_security"]["trust"] == "untrusted_tool_output", text
    return whole["data"]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Trap:
    """A listener that stands for this machine's own proxy: whoever connects is written down."""

    def __init__(self):
        self._sock = socket.create_server(("127.0.0.1", 0))
        self.port, self.caught = self._sock.getsockname()[1], []
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        with contextlib.suppress(OSError):
            while True:
                link, who = self._sock.accept()
                self.caught.append(who)
                link.close()

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._sock.shutdown(socket.SHUT_RDWR)
        self._sock.close()
        self._thread.join(5)


@pytest.fixture(scope="module")
def trap():
    made = Trap()
    yield made
    made.close()


@pytest.fixture(scope="module")
def services():
    """The ring beside the instance, less the journal: small answers in each service's shape."""
    fake = FakeRing()
    tab = {"id": 2, "name": "Gold for Asha", "kind": "gold", "system": False, "archived": False}
    totals = {"value_paise": 19_600_000, "cost_paise": 17_600_000, "overall_gain_paise": 2_000_000,
              "absolute_return_pct": "11.3600", "today": {"state": "none"}, "unpriced": 0}  # fmt: skip
    live = {"rows": [], "totals": totals, "fixed": {"liabilities_paise": 0}}
    fake.answers.update({
        ("portfolio", "state"): {"tabs": [tab], "members": [{"name": "Asha Example"}]},
        ("portfolio", "summary"): {"read_at": 1_797_998_525_000, "entries": [
            {"tab": tab, "live": live, "upstox": None}]},
        ("portfolio", "tab_get"): {**live, "read_at": 1_797_998_525_000, "allocation": {}},
        ("portfolio", "performance"): {"value_paise": 19_600_000, "by_fy": []},
        ("portfolio", "risk"): {"risk": {"days": 3}, "basis": "On closing values."},
        ("alerts", "state"): {"engine": {"code": "ok", "line": "Watching"}, "alerts": []},
        ("alerts", "events"): {"more": False, "events": [
            {"id": 482, "alert_id": 7, "at": 1_797_998_525_000, "symbol": "SBIN", "exchange": "NSE",
             "kind": "price", "title": "SBIN crossed above ₹800.00", "detail": "now ₹800.05"}]},
        ("screener", "state"): {"engine": {"line": "Real-time"}, "screens": [
            {"id": 1, "name": "Breakouts", "status": "active", "where": "F&O stocks · 15-min"}]},
        ("screener", "today"): {"screens": [], "recent": []},
        ("screener", "results"): {"run": {"id": 9, "at": 1_797_998_525_000, "candle": "09:15 to 09:30"},
                                  "rows": [], "not_checked": {"count": 0}},
        ("signals", "state"): {"now_ms": 1_797_998_525_000, "lang": "en", "readings": [],
                               "freshness": {"words": "TRINETRA · updated 09:30:05"}},
        ("signals", "timeline"): {"changes": [], "next_before": None},
    })  # fmt: skip
    yield fake
    fake.close()


@pytest.fixture(scope="module", params=["plain", "eventlet"])
def proven(request, tmp_path_factory, trap):
    """The guard proven in a process of its own before any instance starts, plain and green."""
    if request.param == "eventlet":
        pytest.importorskip("eventlet", reason="eventlet is installed by the production installer")
    return _prove(tmp_path_factory.mktemp("guard"), trap, request.param)


def _prove(here: Path, trap: Trap, kind: str) -> str:
    env = {**os.environ, "PYTHONPATH": str(REPO), "THROWAWAY_PORTS": "1",
           "THROWAWAY_LEDGER": f"{here}/outside.jsonl",
           "HTTPS_PROXY": f"http://127.0.0.1:{trap.port}", "all_proxy": f"http://127.0.0.1:{trap.port}"}  # fmt: skip
    done = subprocess.run(
        [sys.executable, "-W", "ignore", "-m", "sudarshan.assistant.tests.instance_guard", kind],
        cwd=here, env=env, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    return done.stdout + done.stderr


def test_the_guard_lets_nothing_out_not_even_through_this_machines_proxy(proven, trap):
    assert proven.strip().endswith("proven"), proven
    assert trap.caught == []


class Instance:
    """The app under one gunicorn worker, and what an AI app and the owner's browser ask of it."""

    def __init__(self, here: Path, worker: str, services: FakeRing, journal_url: str, trap: Trap):
        self.here, self.worker, self.port = here, worker, free_port()
        self.ledger = here / "outside.jsonl"
        ports = [self.port, urlsplit(services.url).port, urlsplit(journal_url).port]
        env = probe_environment(here)
        env.update({f"SUDARSHAN_{s.env}_API_URL": f"{services.url}/{n}"
                    for n, s in ring.SERVICES.items()})  # fmt: skip
        env.update({
            "API_KEY_PEPPER": os.environ["API_KEY_PEPPER"],  # the seals open on both sides
            "SUDARSHAN_JOURNAL_API_URL": journal_url,
            "SUDARSHAN_RISK_DB": f"{here}/sudarshan_risk.db", "SUDARSHAN_RISK_GUARD": "sandbox",
            "SUDARSHAN_WATCH_STATE_DIR": f"{here}/watch",
            "MCP_OAUTH_REQUIRE_APPROVAL": "True", "ORDER_UPDATES_ENABLED": "FALSE",
            "MCP_LOOPBACK_URL": f"http://127.0.0.1:{self.port}",
            "ZMQ_PORT": str(free_port()), "WEBSOCKET_PORT": str(free_port()),
            "THROWAWAY_PORTS": ",".join(str(p) for p in ports),
            "THROWAWAY_LEDGER": str(self.ledger),
            "HTTPS_PROXY": f"http://127.0.0.1:{trap.port}",
            "http_proxy": f"http://127.0.0.1:{trap.port}",
            "PYTHONWARNINGS": "ignore",
        })  # fmt: skip
        # The date sentinel moves this process's clock (libfaketime): the instance beside it reads
        # the same one, or nothing sealed for a minute here opens there.
        env.update({n: os.environ[n] for n in ("LD_PRELOAD", "FAKETIME") if n in os.environ})
        self.secrets = [env["APP_KEY"], env["API_KEY_PEPPER"], env["BROKER_API_SECRET"],
                        "throwaway-openalgo-key", "throwaway-broker-token", "g5.invalid", "g5-owner",
                        "127.0.0.1", "Asha", str(here)]  # fmt: skip
        command = [
            sys.executable, "-m", "gunicorn", "--worker-class", worker, "--workers", "1",
            # production's pool and its keep-alive (install/openalgo-gunicorn.sh)
            *(["--threads", "64", "--keep-alive", "75"] if worker == "gthread" else []),
            "--bind", f"127.0.0.1:{self.port}", "--timeout", "120", "--graceful-timeout", "2",
            "sudarshan.assistant.tests.instance_app:app",
        ]  # fmt: skip
        self.log = here / "gunicorn.log"
        with self.log.open("wb") as sink:
            self.process = subprocess.Popen(command, cwd=here, env=env, stdout=sink,
                                            stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", trust_env=False,
                                 timeout=60, follow_redirects=False)  # fmt: skip
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and self.process.poll() is None:
            with contextlib.suppress(httpx.HTTPError):
                if self.http.get("/auth/csrf-token", timeout=5).status_code == 200:
                    return
            time.sleep(0.3)
        self.stop()
        raise AssertionError(f"the instance did not start:\n{self.log.read_text()[-6000:]}")

    def stop(self) -> None:
        self.http.close()
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGTERM)
            deadline = time.monotonic() + 10
            while self.process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGKILL)
        self.process.wait(timeout=15)

    # -- the owner's browser -----------------------------------------------------------------------

    def session(self, who: str = "owner") -> dict[str, str]:
        """A signed-in browser's headers, its CSRF token with them. (The cookie is ``Secure``, so a
        client would not send it over plain http: it is carried by hand.)"""

        def cookie(answer: httpx.Response) -> str:
            found = [h.split(";")[0] for h in answer.headers.get_list("set-cookie")]
            return "; ".join(found)

        first = cookie(self.http.get(f"/__test__/session/{who}"))
        answer = self.http.get("/auth/csrf-token", headers={"Cookie": first})
        token = answer.json()["csrf_token"]
        return {"Cookie": cookie(answer) or first, "X-CSRFToken": token}

    def holds(self) -> dict:
        return self.http.get("/__test__/holds").json()

    # -- an AI app ---------------------------------------------------------------------------------

    def register(self) -> tuple[str, bool]:
        """The app's own first step at every connect: its id, and whether it waits for the owner's
        approval. The first one does. One that comes again under the name and the address the owner
        approved does not (OpenAlgo 2.0.4, #2711): its sign-in goes where he already said, and what
        it may read is asked on the consent page each time."""
        made = self.http.post("/oauth/register", json={
            "client_name": "Claude", "redirect_uris": [GOES_TO], "scope": SCOPES,
            "token_endpoint_auth_method": "none"})  # fmt: skip
        assert made.status_code == 201, made.text
        said = made.json().get("status")
        assert said in (None, "pending_approval"), made.text
        return made.json()["client_id"], said == "pending_approval"

    def asked(self, client_id: str, **changed) -> dict[str, str]:
        digest = hashlib.sha256(VERIFIER.encode()).digest()
        return {
            "response_type": "code", "client_id": client_id, "redirect_uri": GOES_TO,
            "scope": SCOPES, "state": "st-1", "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(), **changed,
        }  # fmt: skip

    def connect(self) -> dict:
        """Register, be approved, be allowed, and hold a pass: what the owner's ten minutes do."""
        (client_id, waits), browser = self.register(), self.session()
        if waits:
            assert self.http.post(f"/admin/api/oauth/clients/{client_id}/approve", headers=browser,
                                  json={}).status_code == 200  # fmt: skip
        return self.allowed(client_id, browser)

    def allowed(self, client_id: str, browser: dict) -> dict:
        answer = self.http.post("/oauth/authorize", headers=browser, data={
            **self.asked(client_id), "decision": "approve", "csrf_token": browser["X-CSRFToken"]})  # fmt: skip
        assert answer.status_code == 302, answer.text
        code = parse_qs(urlsplit(answer.headers["location"]).query)["code"][0]
        granted = self.http.post("/oauth/token", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": GOES_TO,
            "code_verifier": VERIFIER, "client_id": client_id})  # fmt: skip
        assert granted.status_code == 200, granted.text
        return {**granted.json(), "client_id": client_id}

    def rpc(self, token: str, method: str, timeout: float = 60, **params) -> httpx.Response:
        return self.http.post("/mcp", headers={"Authorization": f"Bearer {token}"}, timeout=timeout,
                              json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})  # fmt: skip

    def call(self, token: str, name: str, **arguments) -> dict:
        return self.rpc(token, "tools/call", name=name, arguments=arguments).json()

    def text(self, token: str, name: str, **arguments) -> str:
        answer = self.call(token, name, **arguments)
        assert "result" in answer, (name, answer)
        return answer["result"]["content"][0]["text"]

    def forged(self, scope: str) -> str:
        return self.http.get("/__test__/token", params={"scope": scope}).json()["token"]


@pytest.fixture(scope="module", params=["eventlet", "gthread"])
def instance(request, tmp_path_factory, services, book, trap):  # noqa: F811
    pytest.importorskip("gunicorn", reason="gunicorn is installed by the production installer")
    if request.param == "eventlet":
        pytest.importorskip("eventlet", reason="eventlet is installed by the production installer")
    here = tmp_path_factory.mktemp(f"instance-{request.param}").resolve()
    said = _prove(here, trap, request.param)
    assert said.strip().endswith("proven"), said  # no instance starts behind a guard that leaks
    (here / "watch").mkdir()
    (here / "watch" / "report.json").write_text(json.dumps({"at": time.time(), "checks": [
        {"name": "openalgo", "level": "fine"}]}))  # fmt: skip
    made = Instance(here, request.param, services, book[1].url, trap)
    yield made
    made.stop()


@pytest.fixture(scope="module")
def access(instance):
    return instance.connect()["access_token"]


def test_an_app_waits_for_the_owner_and_only_the_owner_can_let_it_in(instance):
    (client_id, waits), owner = instance.register(), instance.session()
    assert waits
    page = lambda who: instance.http.get("/oauth/authorize", params=instance.asked(client_id),  # noqa: E731
                                         headers=who)  # fmt: skip
    assert page(owner).status_code == 403  # not approved yet, whoever asks
    stranger = instance.session("stranger")
    approve = f"/admin/api/oauth/clients/{client_id}/approve"
    assert instance.http.post(approve, json={}).status_code in (302, 400, 401, 403)
    assert instance.http.post(approve, headers=owner, json={}).status_code == 200
    assert page({}).status_code == 302  # nobody: sent to log in
    assert page({"Cookie": "__Host-sudarshan_family=" + "f" * 43}).status_code == 302
    assert page(stranger).status_code == 403
    consent = page(owner)
    assert consent.status_code == 200 and "Let Claude read SUDARSHAN?" in consent.text
    for words in policy.AREAS.values():
        assert words.replace("'", "&#39;") in consent.text
    granted = instance.allowed(client_id, owner)
    assert granted["scope"] == SCOPES
    hello = instance.rpc(granted["access_token"], "initialize").json()["result"]
    assert hello["serverInfo"]["name"] == "SUDARSHAN" and "only reads" in hello["instructions"]
    listed = instance.rpc(granted["access_token"], "tools/list").json()["result"]["tools"]
    assert {tool["name"] for tool in listed} == {tool.name for tool in policy.TOOLS}
    assert all(tool["annotations"]["readOnlyHint"] for tool in listed)


def test_every_tool_of_ours_answers_over_the_connector_with_nothing_secret(instance, access):
    ours = [tool.name for tool in policy.TOOLS if tool.ours]
    for name in ours:
        started = time.monotonic()
        text = instance.text(access, name, **ASKED.get(name, {}))
        said = answer_in(text)
        assert said.get("read_at", "").endswith(" IST"), (name, text)
        assert said.get("available", True), (name, text)
        assert time.monotonic() - started < 10, name
        for secret in instance.secrets:
            assert secret not in text, (name, secret, text)
    trades = answer_in(instance.text(access, "journal_trades", period="all"))
    assert trades["figures"]["closed trades"] == "4 (won 2, lost 2)"  # the real journal's
    assert "Gold for a family member" in instance.text(access, "portfolio_summary")
    assert "SBIN crossed above ₹800.00" in instance.text(access, "alert_get", alert="#482")


def test_openalgos_own_reads_answer_through_the_same_net(instance, access):
    for name in ("analyzer_status", "get_funds", "get_order_book", "get_trade_book",
                 "get_position_book", "get_holdings"):  # fmt: skip
        text = instance.text(access, name)
        assert text and "Error" not in text, (name, text)
        for secret in instance.secrets:
            assert secret not in text, (name, secret, text)
    assert "analyze" in instance.text(access, "analyzer_status")


def test_no_order_tool_runs_even_with_a_pass_that_may_trade(instance, access):
    """The locks before the list all failed: a pass with the right to trade, signed by the server's
    own key. The list alone still holds."""
    trader = instance.forged(f"{SCOPES} write:orders")
    listed = instance.rpc(trader, "tools/list").json()["result"]["tools"]
    assert not {tool["name"] for tool in listed} & set(ORDER_TOOLS)
    order = {"symbol": "SBIN", "exchange": "NSE", "action": "BUY", "quantity": 1}
    for name in ORDER_TOOLS:
        for arguments in ({}, order):
            answer = instance.call(trader, name, **arguments)
            assert answer["error"]["code"] == -32601, (name, answer)
    no_order_in(instance.holds())


def test_a_pass_opens_only_what_it_was_given_for(instance):
    market = instance.forged("read:market")
    answer = instance.call(market, "journal_trades")
    assert answer["error"]["message"] == "insufficient_scope"
    for headers in ({}, {"Authorization": "Bearer nonsense"}, instance.session()):
        refused = instance.http.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/list"})  # fmt: skip
        assert refused.status_code == 401, headers
        assert "WWW-Authenticate" in refused.headers


def test_a_refusal_never_costs_the_connection_its_next_request(instance):
    """The door refuses before it reads what was sent. Under gthread the AI app's next question on
    that connection was then lost (sudarshan/small_body.py, whose own tests show it): app.py puts
    the reader outermost, so whoever refuses, the body has been read."""
    assert instance.holds()["outermost"] == "SmallBodyFirst"


def test_a_slow_service_never_stops_the_worker(instance, access, services):
    """Three questions wait on a service that takes 3 s. The app goes on answering everybody else,
    and the three wait beside each other, not one after another."""
    quick = services.answers["screener", "today"]
    services.answers["screener", "today"] = lambda args: time.sleep(2.5) or quick
    took: list[float] = []

    def ask():
        started = time.monotonic()
        with httpx.Client(base_url=instance.http.base_url, trust_env=False, timeout=60) as one:
            answer = one.post("/mcp", headers={"Authorization": f"Bearer {access}"}, json={
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "screener_list", "arguments": {}}})  # fmt: skip
        assert "Breakouts" in answer.text, answer.text
        took.append(time.monotonic() - started)

    waiting = [threading.Thread(target=ask) for _ in range(3)]
    started = time.monotonic()
    for one in waiting:
        one.start()
    time.sleep(0.5)
    slowest = 0.0
    while time.monotonic() - started < 2.0:
        before = time.monotonic()
        assert instance.http.get("/auth/csrf-token").status_code == 200
        assert instance.rpc(access, "ping").status_code == 200
        slowest = max(slowest, time.monotonic() - before)
        time.sleep(0.05)
    for one in waiting:
        one.join(30)
    services.answers["screener", "today"] = quick
    assert len(took) == 3 and slowest < 1.5, (took, slowest)
    assert time.monotonic() - started < 6.5, took  # 2.5 s each, together


def left_open(holds) -> int:
    """How many files the app keeps open: the least of six looks, further and further apart. The log
    of requests writes its line after the answer, on a thread of its own, so on a slow machine one
    look can meet that write still going on, which holds its database open as five files."""
    looks = [holds()["fds"]]
    for rest in (0.05, 0.1, 0.2, 0.4, 0.8):
        time.sleep(rest)
        looks.append(holds()["fds"])
    return min(looks)


def test_what_is_open_in_passing_is_not_left_open():
    """28 Dec 2026: the one look after the hundred questions met such a write, 20 files for 15."""
    looks = iter([20, 20, 15, 15, 20, 15])
    assert left_open(lambda: {"fds": next(looks)}) == 15


def test_a_hundred_questions_leave_nothing_open(instance):
    """Three passes, because one pass may ask 60 questions a minute."""
    passes = [instance.forged(SCOPES) for _ in range(3)]
    for _ in range(10):
        instance.text(passes[0], "alert_list")
    before = left_open(instance.holds)
    for n in range(100):
        name = ("alert_list", "journal_day", "risk_state", "server_health")[n % 4]
        instance.text(passes[1 + n % 2], name)
    assert left_open(instance.holds) <= before + 4


@pytest.mark.parametrize("way", ["disconnect", "kill_switch"])
def test_access_ends_at_once(instance, way):
    """The System page's Disconnect, then the kill switch, at the sandbox stage the release ships:
    the pass that worked a second ago is refused, its refresh is worth nothing, and an open stream
    closes. (The kill switch comes last: it stays on.)"""
    held, owner = instance.connect(), instance.session()
    token = held["access_token"]
    assert instance.rpc(token, "ping").status_code == 200
    link = instance.http.stream("GET", "/mcp", headers={"Authorization": f"Bearer {token}"})
    with link as stream:
        chunks = stream.iter_raw()
        assert b"connected" in next(chunks)
        if way == "disconnect":
            done = instance.http.post("/sudarshan/system/api/assistant/disconnect", headers=owner,
                                      json={})  # fmt: skip
        else:
            done = instance.http.post("/sudarshan/risk/killswitch", headers=owner,
                                      json={"exit_all": False, "phrase": "STOP"})  # fmt: skip
        assert done.status_code == 200, done.text
        assert instance.rpc(token, "ping").status_code == 401
        started = time.monotonic()
        for _ in chunks:
            assert time.monotonic() - started < 30, "the stream stayed open"
    refused = instance.http.post("/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": held["refresh_token"],
        "client_id": held["client_id"]})  # fmt: skip
    assert refused.status_code == 400, refused.text
    if way == "kill_switch":
        steps = {s["step"]: s["words"] for s in done.json()["data"]["report"]["steps"]}
        assert "AI access ended at once" in steps["mcp"] and "agent" not in steps
    time.sleep(1.1)  # a pass carries whole seconds: one from the next second is a new sign-in's
    again = instance.connect()["access_token"]  # and only the owner can let it in again
    assert instance.rpc(again, "ping").status_code == 200


def test_an_app_the_owner_revokes_is_refused_at_once_and_only_that_app(instance):
    """Revoke beside one app on the Remote MCP admin page: the pass it holds is refused at its
    next question and its open stream closes; another app keeps its access. The same app
    registered again is another app: its own new pass works after the owner lets it in, and the
    old pass stays refused. With no approved app of that name left, it waits for the owner again.
    (After the kill switch above, which stays on: these revoke every app the instance knows.)"""
    time.sleep(1.1)  # passes from the second after the endings above
    held, other, owner = instance.connect(), instance.connect(), instance.session()
    token, kept = held["access_token"], other["access_token"]
    assert held["client_id"] != other["client_id"]
    assert instance.rpc(token, "ping").status_code == 200
    revoke = lambda app: instance.http.post(  # noqa: E731
        f"/admin/api/oauth/clients/{app}/revoke", headers=owner, json={"confirm": True})  # fmt: skip
    with instance.http.stream("GET", "/mcp", headers={"Authorization": f"Bearer {token}"}) as stream:
        chunks = stream.iter_raw()
        assert b"connected" in next(chunks)
        assert revoke(held["client_id"]).status_code == 200
        after = instance.rpc(token, "tools/call", name="risk_state", arguments={})
        assert after.status_code == 401, "the revoked app still reads"
        started = time.monotonic()
        for _ in chunks:
            assert time.monotonic() - started < 30, "the revoked app's stream stayed open"
    assert instance.rpc(kept, "ping").status_code == 200, "another app lost its access too"
    assert "risk" in instance.text(kept, "risk_state").lower()
    renewed = instance.http.post("/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": other["refresh_token"],
        "client_id": other["client_id"]})  # fmt: skip
    assert renewed.status_code == 200, renewed.text
    assert instance.http.get("/mcp", headers={"Authorization": f"Bearer {token}"}).status_code == 401

    again = instance.connect()  # the same name and address, a new id
    assert again["client_id"] != held["client_id"]
    assert instance.rpc(again["access_token"], "ping").status_code == 200
    assert instance.rpc(token, "ping").status_code == 401, "the old pass came back"

    listed = instance.http.get("/admin/api/oauth/clients", headers=owner).json()["clients"]
    for app in listed:
        if app["approved"] and not app["revoked_at"]:
            assert revoke(app["client_id"]).status_code == 200
    for dead in (kept, again["access_token"], renewed.json()["access_token"]):
        assert instance.rpc(dead, "ping").status_code == 401
    _client_id, waits = instance.register()
    assert waits, "with every app of that name revoked, a new one waits for the owner"
    assert instance.rpc(token, "ping").status_code == 401


def test_nothing_left_the_machine_and_no_order_was_ever_made(instance, trap):
    """Last, over everything above: the guard refused nothing because nothing tried, the proxy's
    stand-in was never spoken to, and every table that could hold an order is empty."""
    assert instance.ledger.read_text(encoding="utf-8") == ""
    assert trap.caught == []
    no_order_in(instance.holds())
    log = (instance.here / "log" / "mcp.jsonl").read_text(encoding="utf-8")
    assert '"tool": "journal_trades"' in log and "SBIN" not in log  # what was asked is a hash
    (kept,) = (instance.here / "log" / calls.FOLDER).glob("*.jsonl")  # and the year's own copy
    year = [calls.row(json.loads(line)) for line in kept.read_text(encoding="utf-8").splitlines()]
    assert {"Claude"} <= {line["client"] for line in year}
    assert {"journal_trades", "alert_get"} <= {line["tool"] for line in year}
