"""M16.1: the owner's bot names the two books as the app does, Orders and Trades.

Its buttons, its headings, its help and its two new commands say so; the old commands and the
buttons under old messages do what they did; and a read that failed is said, never shown as an
empty book. The handlers are driven with fake Update objects and a stand-in client; no network.
Every order is invented.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.telegram_bot_service as bot_service

OLD_NAMES = re.compile(r"order\s?book|trade\s?book", re.IGNORECASE)
ORDER = {"symbol": "NIFTY29DEC2625900CE", "exchange": "NFO", "action": "BUY", "quantity": 65,
         "price": 88.0, "pricetype": "LIMIT", "order_status": "open", "orderid": "1"}  # fmt: skip
TRADE = {"symbol": "NIFTY29DEC2625900CE", "exchange": "NFO", "action": "BUY", "quantity": 65,
         "average_price": 88.0, "trade_value": 5720.0, "orderid": "1"}  # fmt: skip
FAILED = {"status": "error", "message": "any reason"}


class Chat:
    """Stands for the message a command came in, and for the message a button sits under."""

    def __init__(self):
        self.said: list[tuple[str, dict]] = []

    async def reply_text(self, text, **kwargs):
        self.said.append((text, kwargs))

    async def send_message(self, chat_id, text, **kwargs):
        self.said.append((text, kwargs))


@pytest.fixture
def bot(monkeypatch):
    """The service with an account linked, and a client whose answers the test sets."""
    monkeypatch.setattr(bot_service, "get_telegram_user", lambda _: {"openalgo_username": "owner"})
    monkeypatch.setattr(bot_service, "log_command", lambda *args, **kwargs: None)
    service = bot_service.TelegramBotService.__new__(bot_service.TelegramBotService)
    client = SimpleNamespace(orderbook=lambda: FAILED, tradebook=lambda: FAILED)
    monkeypatch.setattr(service, "_get_sdk_client", lambda _: client, raising=False)
    monkeypatch.setattr(service, "_cs", lambda _: "₹", raising=False)
    return SimpleNamespace(service=service, client=client)


def ask(handler) -> str:
    chat = Chat()
    update = SimpleNamespace(message=chat, effective_user=SimpleNamespace(id=7),
                             effective_chat=SimpleNamespace(id=7))  # fmt: skip
    asyncio.run(handler(update, None))
    return chat.said[-1][0]


def test_both_names_of_each_book_are_commands_of_the_bot():
    service = bot_service.TelegramBotService.__new__(bot_service.TelegramBotService)
    service.bot_token = "1:invented"
    handlers = {command: handler.callback.__name__
                for group in service._build_application().handlers.values()
                for handler in group for command in getattr(handler, "commands", ())}  # fmt: skip
    assert handlers["orders"] == handlers["orderbook"] == "cmd_orderbook"
    assert handlers["trades"] == handlers["tradebook"] == "cmd_tradebook"


def test_the_menus_buttons_say_orders_and_trades_and_ask_what_they_asked(bot):
    chat = Chat()
    update = SimpleNamespace(message=chat, effective_user=SimpleNamespace(id=7),
                             effective_chat=SimpleNamespace(id=7))  # fmt: skip
    asyncio.run(bot.service.cmd_menu(update, None))
    first_row = chat.said[-1][1]["reply_markup"].inline_keyboard[0]
    assert [(key.text, key.callback_data) for key in first_row] == [
        ("Orders", "orderbook"), ("Trades", "tradebook")]  # fmt: skip


@pytest.mark.parametrize(("command", "book", "heading", "none", "unread", "row"), [
    ("cmd_orderbook", "orderbook", "*ORDERS*", "No orders today", "Your orders could not be read",
     {"orders": [ORDER], "statistics": {}}),
    ("cmd_tradebook", "tradebook", "*TRADES*", "No trades today", "Your trades could not be read",
     [TRADE]),
])  # fmt: skip
def test_a_book_is_headed_by_its_pages_name_and_a_failed_read_is_not_an_empty_book(
    bot, command, book, heading, none, unread, row
):
    handler = getattr(bot.service, command)
    formatter = getattr(bot.service, f"_format_{book}")
    empty = {"status": "success", "data": {"orders": []} if book == "orderbook" else []}
    for answer, wanted in ((FAILED, unread), (None, unread), (empty, none),
                           ({"status": "success", "data": row}, "NIFTY29DEC2625900CE")):  # fmt: skip
        setattr(bot.client, book, lambda answer=answer: answer)
        for said in (ask(handler), formatter(answer)):  # the command, and the menu's button
            assert wanted in said
            assert not OLD_NAMES.search(said)
            assert said.startswith(heading) is (wanted != unread)


def test_the_help_and_the_menu_list_for_botfather_name_the_new_commands(bot):
    said = ask(bot.service.cmd_help)
    assert "/orders - Your orders today" in said
    assert "/trades - Your trades today" in said
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    menu = readme.split("Edit Bot, Edit Commands", 1)[1].split("```")[1].strip().splitlines()
    names = {line.split(" - ")[0] for line in menu}
    assert {"orders", "trades"} <= names
    assert not {"orderbook", "tradebook"} & names
