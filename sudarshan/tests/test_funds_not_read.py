"""M3.1: a funds figure that was not read is said in a sentence, never shown as 0.00.

From midnight to 5:30 Upstox's funds service is closed, and OpenAlgo's plugin answers its five
figures at "0.00": the login check rests on them. The answer is marked now, and whoever shows a
figure or judges by one (the two bots, Flow, the assistant with its order guard and its connector,
the Dashboard) says the sentence instead. The broker is played at the HTTP transport; no network.
Figures are invented.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

import blueprints.auth as auth_module
import services.telegram_bot_service as telegram
from services import flow_executor_service as flow
from services import funds_service
from services.agent.safety.risk import RiskCode, RiskGuard
from services.agent.settings import default_risk_limits
from services.agent.tools import ToolContext, orders
from services.agent.tools.account import AccountToolkit
from services.whatsapp_bot_service import WhatsAppBotService
from sudarshan.common import funds_words
from utils import httpx_client

ZEROS = dict.fromkeys(
    ("availablecash", "collateral", "m2munrealized", "m2mrealized", "utiliseddebits"), "0.00"
)
REPO = Path(__file__).resolve().parents[2]
READ = {"availablecash": "48320.50", "collateral": "1000.00", "m2munrealized": "-650.75",
        "m2mrealized": "1800.00", "utiliseddebits": "12400.00"}  # fmt: skip
CLOSED = {"status": "success", "data": {**ZEROS, "service_closed": True}}
NOTHING = {"status": "success", "data": {}}
UNREAD = [(CLOSED, funds_words.CLOSED), (NOTHING, funds_words.NOT_READ)]
MESSAGE = "Low cash: {{funds.data.availablecash}}"
Says = Callable[[str, dict], tuple[str, str]]


def answered(**figures: str) -> dict:
    return {"status": "success", "data": figures}


@pytest.fixture
def upstox(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """Upstox's side of every request of the shared client: ``answer`` is what it gives."""
    side = SimpleNamespace(answer=None)
    monkeypatch.setenv("BROKER_API_KEY", "invented")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: side.answer)
    client = httpx_client._create_http_client()
    monkeypatch.setattr("broker.upstox.api.funds.get_httpx_client", lambda: client)
    yield side
    client.close()


def closed_hours() -> httpx.Response:
    error = {"errorCode": "UDAPI100072", "message": "The service is open from 5:30 AM"}
    return httpx.Response(423, json={"status": "error", "errors": [error]})


def test_a_login_check_at_night_still_counts_the_login_as_good(upstox: SimpleNamespace) -> None:
    from broker.upstox.api.funds import get_margin_data

    upstox.answer = closed_hours()
    assert get_margin_data("token") == CLOSED["data"]  # the keys and zeros of before, and the mark
    upstox.answer = closed_hours()
    assert auth_module._token_check("upstox", "token") == ("valid", "")
    # The same check tells a refused login from it.
    upstox.answer = httpx.Response(401, json={"status": "error", "errors": []})
    assert auth_module._token_check("upstox", "token")[0] == "refused"


@pytest.fixture
def telegram_says(monkeypatch: pytest.MonkeyPatch) -> Says:
    """Every way the owner's bot answers for a funds answer: the command, and the menu's button."""
    monkeypatch.setattr(telegram, "get_telegram_user", lambda _: {"openalgo_username": "owner"})
    monkeypatch.setattr(telegram, "log_command", lambda *args, **kwargs: None)
    bot = telegram.TelegramBotService.__new__(telegram.TelegramBotService)
    client = SimpleNamespace()
    monkeypatch.setattr(bot, "_get_sdk_client", lambda _: client, raising=False)
    monkeypatch.setattr(bot, "_cs", lambda _: "₹", raising=False)

    def ask(command: str, answer: dict) -> tuple[str, str]:
        client.funds = lambda: answer
        said: list[str] = []

        async def reply_text(text: str, **_: object) -> None:
            said.append(text)

        update = SimpleNamespace(message=SimpleNamespace(reply_text=reply_text),
                                 effective_user=SimpleNamespace(id=7),
                                 effective_chat=SimpleNamespace(id=7))  # fmt: skip
        asyncio.run(getattr(bot, f"cmd_{command}")(update, None))
        button = bot._format_funds if command == "funds" else bot._format_pnl_funds
        return said[-1], button(answer)

    return ask


@pytest.mark.parametrize(("answer", "sentence"), UNREAD)
@pytest.mark.parametrize("command", ["funds", "pnl"])
def test_telegram_says_why_there_is_no_figure(
    telegram_says: Says, command: str, answer: dict, sentence: str
) -> None:
    assert telegram_says(command, answer) == (sentence, sentence)


def test_telegram_shows_what_was_read_as_before(telegram_says: Says) -> None:
    line = "━━━━━━━━━━━━━━━"
    long, short = telegram_says("funds", answered(**READ))
    assert long == (
        f"*FUNDS*\n{line}\n\n*Available Cash*\n└ ₹48,320.50\n\n*Collateral*\n└ ₹1,000.00\n\n"
        "*Utilized Margin*\n└ ₹12,400.00\n\n*Total Balance*\n└ ₹49,320.50"
    )
    assert short == (
        f"*FUNDS*\n{line}\n\nAvailable: ₹48,320.50\nCollateral: ₹1,000.00\n"
        "Utilized: ₹12,400.00\nTotal: ₹49,320.50"
    )
    pnl = (
        f"*PROFIT & LOSS*\n{line}\n\n[+] *Realized P&L*\n└ ₹1,800.00\n\n"
        "[-] *Unrealized P&L*\n└ ₹-650.75\n\n[+] *Total P&L*\n└ ₹1,149.25"
    )
    assert telegram_says("pnl", answered(**READ)) == (pnl, pnl)
    # A balance of nothing that was read is a figure: it is said as one.
    assert "Available: ₹0.00" in telegram_says("funds", answered(**ZEROS))[1]


def test_telegram_leaves_out_a_figure_the_answer_lacks_and_a_total_that_needs_it(
    telegram_says: Says,
) -> None:
    for said in telegram_says("funds", answered(availablecash="48320.50", utiliseddebits="n/a")):
        assert "48,320.50" in said
        assert not any(word in said for word in ("Collateral", "Utilized", "Total", "0.00\n"))
    for said in telegram_says("pnl", answered(availablecash="1.00", m2mrealized="1800.00")):
        assert "Realized P&L*\n└ ₹1,800.00" in said
        assert "Unrealized" not in said and "Total" not in said


@pytest.mark.parametrize(("answer", "sentence"), [*UNREAD, (answered(collateral="5"), None)])
def test_a_fund_check_does_not_judge_by_a_figure_that_was_not_read(
    answer: dict, sentence: str
) -> None:
    logs: list = []
    client: Any = SimpleNamespace(funds=lambda: answer)
    check = flow.NodeExecutor(client, flow.WorkflowContext(), logs)
    for minimum in (0, 10_000):
        assert check.execute_fund_check({"minAvailable": minimum}) == {
            "status": "error", "condition": False, "message": sentence or funds_words.NOT_READ,
        }  # fmt: skip
    assert "available=" not in json.dumps(logs)


@pytest.mark.parametrize(("answer", "sentence"), UNREAD)
def test_a_flow_stops_at_funds_that_were_not_read_and_no_message_says_0(
    answer: dict, sentence: str
) -> None:
    nodes = [
        {"id": "cash", "type": "funds", "data": {"outputVariable": "funds"}},
        {"id": "tell", "type": "telegramAlert", "data": {"message": MESSAGE}},
    ]

    def run(answer: dict) -> tuple[list, list, str]:
        sent: list[str] = []

        def telegram(message: str) -> dict:
            sent.append(message)
            return answered()

        client: Any = SimpleNamespace(funds=lambda: answer, telegram=telegram)
        context = flow.WorkflowContext()
        executor = flow.NodeExecutor(client, context, [])
        wires = {"cash": [{"source": "cash", "target": "tell"}]}
        flow.execute_node_chain("cash", nodes, wires, {}, executor, context, {})
        return sent, executor.errors, context.interpolate(MESSAGE)

    sent, errors, elsewhere = run(answer)
    assert sent == []
    assert errors == [{"node": "cash", "type": "funds", "message": sentence}]
    assert "0.00" not in elsewhere  # a message on another branch of the same flow
    assert run(answered(**READ))[:2] == (["Low cash: 48320.50"], [])


def guard_on(
    answer: dict, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[RiskGuard, Decimal | None]:
    """The order guard with room for the order, and the funds as its tools read them."""
    monkeypatch.setattr(funds_service, "get_funds", lambda api_key=None: (True, answer, 200))
    limits = replace(default_risk_limits(), trading_enabled=True, require_analyzer_mode=False,
                     max_order_quantity=100, max_order_value=Decimal(100_000),
                     kill_switch_file=str(tmp_path / "off"))  # fmt: skip
    return RiskGuard(session_id="invented", limits=limits), orders.available_funds("k")


ORDER: dict[str, Any] = {"symbol": "SBIN", "exchange": "NSE", "action": "BUY", "quantity": 1, "product": "CNC",
         "ltp": Decimal("800")}  # fmt: skip


def test_the_order_guard_still_refuses_a_buy_at_night_and_says_why(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    guard, cash = guard_on(CLOSED, monkeypatch, tmp_path)
    for verdict, what in (
        (guard.check_order(**ORDER, available_funds=cash), "BUY 1 SBIN on NSE"),
        (guard.check_basket([ORDER, {**ORDER, "symbol": "TCS"}], available_funds=cash), "2 legs"),
    ):
        said = json.dumps([verdict.as_message(), verdict.as_dict()], ensure_ascii=False)
        assert (verdict.allowed, verdict.code) == (False, RiskCode.FUNDS_UNREAD)
        assert what in said and funds_words.CLOSED in said
        assert " 0.00" not in said and '"0.00"' not in said and "available" not in said
    # What needs no cash is judged as before.
    sale = guard.check_order(**{**ORDER, "action": "SELL"}, available_funds=cash)
    assert sale.allowed


def test_a_balance_that_was_read_is_named_in_a_refusal_as_before(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    guard, cash = guard_on(answered(**ZEROS), monkeypatch, tmp_path)
    verdict = guard.check_order(**ORDER, available_funds=cash)
    assert verdict.code == RiskCode.INSUFFICIENT_FUNDS
    assert "0.00 available" in verdict.reason


CONNECTOR = """
import json, sys
from types import SimpleNamespace
from utils import mcp_tool_registry as registry

server = registry._load_mcpserver_module()
said = []
for answer in json.loads(sys.argv[1]):
    server.client = SimpleNamespace(funds=lambda: answer)
    said.append(json.loads(server.get_funds())[server.DATA_KEY])
print(json.dumps(said))
"""


@pytest.mark.timeout(300)
def test_the_connector_says_the_sentence_beside_the_marked_zeros(tmp_path: Path) -> None:
    given = [CLOSED, NOTHING, answered(**READ), {"status": "error", "message": "any reason"}]
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env |= {"PYTHONPATH": str(REPO), "OPENALGO_MCP_HTTP_BOOT": "1", "OPENALGO_MCP_READ_ONLY": "1",
            "LOG_DIR": str(tmp_path / "log")}  # fmt: skip
    done = subprocess.run([sys.executable, "-c", CONNECTOR, json.dumps(given)], cwd=tmp_path,
                          env=env, capture_output=True, text=True, timeout=200, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr[-3000:]
    said = json.loads(done.stdout.strip().splitlines()[-1])
    assert said[0] == {**CLOSED, "note": funds_words.CLOSED}
    assert said[1] == {**NOTHING, "note": funds_words.NOT_READ}
    assert said[2:] == given[2:]


@pytest.mark.parametrize(("answer", "sentence"), UNREAD)
def test_the_assistant_gets_no_figure_and_the_sentence_for_its_card(
    monkeypatch: pytest.MonkeyPatch, answer: dict, sentence: str
) -> None:
    monkeypatch.setattr(funds_service, "get_funds", lambda api_key=None: (True, answer, 200))
    said = AccountToolkit(ToolContext(api_key="k")).get_funds(display=False)
    result = json.loads(said.split("\n", 1)[1].rsplit("\n", 1)[0])
    assert (result["funds"], result["unread"]) == ({}, sentence)
    assert "rather than reporting zero" in result["note"]
    assert "0.00" not in said


def test_whatsapp_says_the_sentence_and_shows_the_rest_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bot, client, said = WhatsAppBotService.__new__(WhatsAppBotService), SimpleNamespace(), []
    monkeypatch.setattr(bot, "_sdk_client", lambda _: (client, None), raising=False)
    monkeypatch.setattr(bot, "send_sync", lambda _, text: said.append(text), raising=False)
    refused = {"status": "error", "message": "any reason"}
    for answer in (CLOSED, NOTHING, answered(**READ), refused):
        client.funds = lambda answer=answer: answer
        bot._cmd_funds(None, None, "chat", "owner", [])
    assert said[:2] == [funds_words.CLOSED, funds_words.NOT_READ]
    assert "48320.50" in said[2]
    assert "any reason" in said[3]


def test_the_dashboard_has_the_same_two_sentences_and_reads_the_same_mark() -> None:
    page = REPO / "frontend/src/sudarshan/dashboard/fundsWords.ts"
    words = page.read_text(encoding="utf-8")
    for one in (funds_words.CLOSED, funds_words.NOT_READ, funds_words.CLOSED_MARK):
        assert one in words
