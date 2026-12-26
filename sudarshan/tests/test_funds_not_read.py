"""M3.1: a funds figure that was not read is said in a sentence, never shown as 0.00.

From midnight to 5:30 Upstox's funds service is closed, and OpenAlgo's plugin answers its five
figures at "0.00": the login check rests on them. The answer is marked now, and whoever shows a
figure or judges by one (the two bots, Flow's Fund Check, the assistant, the Dashboard) says the
sentence instead. The broker is played at the HTTP transport; no network. Figures are invented.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import blueprints.auth as auth_module
import services.telegram_bot_service as telegram
from services import flow_executor_service as flow
from services import funds_service
from services.agent.tools import ToolContext
from services.agent.tools.account import AccountToolkit
from services.whatsapp_bot_service import WhatsAppBotService
from sudarshan.common import funds_words
from utils import httpx_client

ZEROS = dict.fromkeys(
    ("availablecash", "collateral", "m2munrealized", "m2mrealized", "utiliseddebits"), "0.00"
)
READ = {"availablecash": "48320.50", "collateral": "1000.00", "m2munrealized": "-650.75",
        "m2mrealized": "1800.00", "utiliseddebits": "12400.00"}  # fmt: skip
CLOSED = {"status": "success", "data": {**ZEROS, "service_closed": True}}
NOTHING = {"status": "success", "data": {}}
UNREAD = [(CLOSED, funds_words.CLOSED), (NOTHING, funds_words.NOT_READ)]


def answered(**figures):
    return {"status": "success", "data": figures}


@pytest.fixture
def upstox(monkeypatch):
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


def test_a_login_check_at_night_still_counts_the_login_as_good(upstox):
    from broker.upstox.api.funds import get_margin_data

    upstox.answer = closed_hours()
    assert get_margin_data("token") == CLOSED["data"]  # the keys and zeros of before, and the mark
    upstox.answer = closed_hours()
    assert auth_module._token_check("upstox", "token") == ("valid", "")
    # The same check tells a refused login from it.
    upstox.answer = httpx.Response(401, json={"status": "error", "errors": []})
    assert auth_module._token_check("upstox", "token")[0] == "refused"


@pytest.fixture
def telegram_says(monkeypatch):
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

        async def reply_text(text, **_):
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
def test_telegram_says_why_there_is_no_figure(telegram_says, command, answer, sentence):
    assert telegram_says(command, answer) == (sentence, sentence)


def test_telegram_shows_what_was_read_as_before(telegram_says):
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


def test_telegram_leaves_out_a_figure_the_answer_lacks_and_a_total_that_needs_it(telegram_says):
    for said in telegram_says("funds", answered(availablecash="48320.50", utiliseddebits="n/a")):
        assert "48,320.50" in said
        assert not any(word in said for word in ("Collateral", "Utilized", "Total", "0.00\n"))
    for said in telegram_says("pnl", answered(availablecash="1.00", m2mrealized="1800.00")):
        assert "Realized P&L*\n└ ₹1,800.00" in said
        assert "Unrealized" not in said and "Total" not in said


@pytest.mark.parametrize(("answer", "sentence"), [*UNREAD, (answered(collateral="5"), None)])
def test_a_fund_check_does_not_judge_by_a_figure_that_was_not_read(answer, sentence):
    logs: list = []
    check = flow.NodeExecutor(SimpleNamespace(funds=lambda: answer), flow.WorkflowContext(), logs)
    for minimum in (0, 10_000):
        assert check.execute_fund_check({"minAvailable": minimum}) == {
            "status": "error", "condition": False, "message": sentence or funds_words.NOT_READ,
        }  # fmt: skip
    assert "available=" not in json.dumps(logs)


@pytest.mark.parametrize(("answer", "sentence"), UNREAD)
def test_the_assistant_gets_no_figure_and_the_sentence_for_its_card(monkeypatch, answer, sentence):
    monkeypatch.setattr(funds_service, "get_funds", lambda api_key=None: (True, answer, 200))
    said = AccountToolkit(ToolContext(api_key="k")).get_funds(display=False)
    result = json.loads(said.split("\n", 1)[1].rsplit("\n", 1)[0])
    assert (result["funds"], result["unread"]) == ({}, sentence)
    assert "rather than reporting zero" in result["note"]
    assert "0.00" not in said


def test_whatsapp_says_the_sentence_and_shows_the_rest_as_before(monkeypatch):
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


def test_the_dashboard_has_the_same_two_sentences_and_reads_the_same_mark():
    page = Path(__file__).parents[2] / "frontend/src/sudarshan/dashboard/fundsWords.ts"
    words = page.read_text(encoding="utf-8")
    for one in (funds_words.CLOSED, funds_words.NOT_READ, funds_words.CLOSED_MARK):
        assert one in words
