"""M16.1, D25: the button under a Telegram message that opens the app on the right page.

The address is the server's own setting and nothing else gives one; without it every message is byte
for byte what it was. The link says a page and nothing more. A button Telegram does not take never
costs the message. The route and OpenAlgo's sender are the real ones, driven with a mocked Telegram.
"""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import httpx
import pytest
from flask import Flask
from flask_restx import Api
from test_alerts_notify_file import API_KEY, CHAT, OWNER, ROOT, ROUTES, linked  # noqa: F401

import services.telegram_alert_service as alert_service
from limiter import limiter
from sudarshan.alerts import app_link, loopback, notices, outbox
from sudarshan.alerts.market.lane import Line, MarketLane
from sudarshan.ops.events import Event

ADDRESS = "https://app.example.com"
HERE = {"HOST_SERVER": ADDRESS}

# ---- the address ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("setting", "gives"),
    [
        (ADDRESS, ADDRESS),
        ("  https://App.Example.com/ ", ADDRESS),
        ("https://app.example.com:8443", "https://app.example.com:8443"),
        ("https://app.example.com:443", ADDRESS),
        ("https://8.8.8.8", "https://8.8.8.8"),
        ("https://[2001:4860:4860::8888]", "https://[2001:4860:4860::8888]"),
        # none a phone could open, or none at all
        (None, ""), ("", ""), ("http://127.0.0.1:5000", ""), ("http://app.example.com", ""),
        ("https://127.0.0.1:5000", ""), ("https://localhost", ""), ("https://10.0.0.4", ""),
        ("https://192.168.1.5", ""), ("https://100.64.0.9", ""), ("https://[::1]", ""),
        ("https://myserver", ""), ("https://server.local", ""), ("https://box.lan", ""),
        # not a plain address: nothing of it reaches a link
        ("https://user:secret@app.example.com", ""), ("https://app.example.com/path", ""),
        ("https://app.example.com?token=abc", ""), ("https://app.example.com#x", ""),
        ("https://app.example.com:99999", ""), ("https://app.example.com:port", ""),
        ("https://app example.com", ""), ("https://-app.example.com", ""), ("https://[::1", ""),
        ("javascript:alert(1)", ""), ("tg://resolve?domain=x", ""), ("app.example.com", ""),
        ("https://app.example.com\nhttps://other.example.com", ""),
    ],
)  # fmt: skip
def test_only_an_address_a_phone_can_open_is_used(setting, gives):
    env = {} if setting is None else {"HOST_SERVER": setting}
    assert app_link.address(env) == gives
    assert (app_link.markup("orders", env) is None) == (gives == "")


def test_the_link_is_the_page_and_nothing_more():
    for word, (path, words) in app_link.PAGES.items():
        assert app_link.markup(word, HERE) == {
            "inline_keyboard": [[{"text": words, "url": ADDRESS + path}]]
        }
        assert re.fullmatch(r"/[a-z]+(?:-[a-z]+)*(?:/[a-z]+)?", path), "no query, no id"


@pytest.mark.parametrize("page", [None, "", "x", "/orderbook", "orders ", 7, ["orders"], {"a": 1}])
def test_a_page_that_is_not_one_of_them_gives_no_button(page):
    assert app_link.markup(page, HERE) is None


def test_no_address_is_in_the_code():
    text = (ROOT / "sudarshan" / "alerts" / "app_link.py").read_text(encoding="utf-8")
    assert not re.search(r"https?://[a-z0-9]", text)


def test_each_page_is_a_real_one_with_the_menus_own_name():
    app = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    menu = (ROOT / "frontend" / "src" / "config" / "navigation.ts").read_text(encoding="utf-8")
    for path, words in app_link.PAGES.values():
        assert f'<Route path="{path}"' in app, path
        assert f"href: '{path}', label: '{words.removeprefix('Open ')}'" in menu, path


# ---- OpenAlgo's route and its sender -------------------------------------------------------------------


class Telegram:
    """The Bot API: every message it is sent, and an answer a test chooses for each."""

    def __init__(self):
        self.sent: list[dict] = []
        self.refuse = lambda body: None

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.telegram.org" and request.url.path.endswith("/sendMessage")
        body = json.loads(request.read())
        self.sent.append(body)
        why = self.refuse(body)
        if why:
            return httpx.Response(400, json={"ok": False, "description": f"Bad Request: {why}"})
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def telegram(monkeypatch):
    fake = Telegram()
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    monkeypatch.setattr(alert_service, "_http_client", client)
    fake.queued = []
    monkeypatch.setattr(
        alert_service, "add_notification", lambda *args, **kw: fake.queued.append(args)
    )
    yield fake
    client.close()


@pytest.fixture
def client(linked, telegram, monkeypatch):  # noqa: F811  (the fixture of the file route's tests)
    monkeypatch.setenv("HOST_SERVER", ADDRESS)
    app = Flask("notify-button-tests")
    app.config.update(TESTING=True, RATELIMIT_ENABLED=False)
    limiter.init_app(app)
    Api(app).add_namespace(ROUTES.api, path="/api/v1/telegram")
    return app.test_client()


def notify(client, **over) -> str:
    body = {"apikey": API_KEY, "username": OWNER, "message": "INFY filled",
            "wait_for_delivery": True, **over}  # fmt: skip
    answer = client.post("/api/v1/telegram/notify", json=body)
    assert answer.status_code == 200
    return answer.get_json()["message"]


PLAIN = {"chat_id": CHAT, "text": "INFY filled", "parse_mode": "Markdown"}
BUTTON = {"inline_keyboard": [[{"text": "Open Orders", "url": f"{ADDRESS}/orderbook"}]]}


def test_a_message_about_a_page_carries_its_button(client, telegram):
    assert notify(client, open="orders") == "Notification sent successfully"
    assert telegram.sent == [{**PLAIN, "reply_markup": BUTTON}]


@pytest.mark.parametrize(
    ("setting", "over"),
    [
        (ADDRESS, {}),
        (ADDRESS, {"open": "somewhere"}),
        (ADDRESS, {"open": "https://other.example.com/x"}),
        ("http://127.0.0.1:5000", {"open": "orders"}),
        (None, {"open": "orders"}),
    ],
)
def test_without_a_page_or_an_address_the_message_is_what_it_always_was(
    client, telegram, monkeypatch, setting, over
):
    if setting is None:
        monkeypatch.delenv("HOST_SERVER")
    else:
        monkeypatch.setenv("HOST_SERVER", setting)
    calls = []
    real = ROUTES.telegram_alert.send_alert_sync
    monkeypatch.setattr(
        ROUTES.telegram_alert, "send_alert_sync", lambda *args: calls.append(args) or real(*args)
    )
    notify(client, **over)
    assert telegram.sent == [PLAIN]
    assert calls == [(CHAT, "INFY filled")], "the same call as before, with nothing more in it"


@pytest.mark.parametrize(
    ("refuse", "bodies"),
    [
        (  # the button: the message goes without it
            lambda body: "reply_markup" in body and "BUTTON_URL_INVALID",
            [{**PLAIN, "reply_markup": BUTTON}, PLAIN],
        ),
        (  # the Markdown: as plain text, and the button stays
            lambda body: "parse_mode" in body and "can't parse entities: byte 7",
            [{**PLAIN, "reply_markup": BUTTON},
             {"chat_id": CHAT, "text": "INFY filled", "reply_markup": BUTTON}],
        ),
        (  # both
            lambda body: "parse_mode" in body and "can't parse entities: byte 7"
            or "reply_markup" in body and "BUTTON_URL_INVALID",
            [{**PLAIN, "reply_markup": BUTTON},
             {"chat_id": CHAT, "text": "INFY filled", "reply_markup": BUTTON},
             {"chat_id": CHAT, "text": "INFY filled"}],
        ),
    ],
    ids=["the button", "the Markdown", "both"],
)  # fmt: skip
def test_a_button_never_costs_the_message(client, telegram, refuse, bodies):
    telegram.refuse = refuse
    assert notify(client, open="orders") == "Notification sent successfully"
    assert telegram.sent == bodies and telegram.queued == []


def test_a_message_refused_for_another_reason_ends_as_it_did(client, telegram):
    telegram.refuse = lambda body: "chat not found"
    assert notify(client) == "Notification queued for delivery"
    assert telegram.sent == [PLAIN] and telegram.queued == [(CHAT, "INFY filled")]


# ---- the alerts service names the page -------------------------------------------------------------------


def test_the_sender_names_its_page_and_a_plain_one_names_none(monkeypatch):
    monkeypatch.setattr(loopback, "refusal", lambda url: None)
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json={"message": "Notification sent successfully"})

    async def run():
        owner = SimpleNamespace(username=OWNER, api_key=API_KEY)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            sender = outbox.OpenAlgoTelegram("http://127.0.0.1:5000", http, lambda: owner, None)
            orders = sender.opening("orders")
            assert orders.throttle is sender.throttle, "one warning a minute, whichever lane"
            return [await orders.send("a"), await sender.send("b"),
                    await sender.opening("reports").send_with_reason("c")]  # fmt: skip

    assert asyncio.run(run()) == [outbox.SENT, outbox.SENT, (outbox.SENT, "")]
    plain = {"apikey": API_KEY, "username": OWNER, "wait_for_delivery": True}
    assert bodies == [
        {**plain, "message": "a", "open": "orders"},
        {**plain, "message": "b"},
        {**plain, "message": "c", "open": "reports"},
    ]


def event(kind: str, src: str = "watch", **facts) -> Event:
    return Event(f"e-{kind}-{len(facts)}", kind, 1.0, "run", src, facts)


@pytest.mark.parametrize(
    ("events", "page"),
    [
        ([event("installed", "deploy")], "system"),
        ([event("watch_failing", check="login")], "autologin"),
        ([event("watch_failing", check="disk")], "system"),
        ([event("watch_failing", check="login"), event("watch_fine", check="disk")], "system"),
        ([event("new_device", "family"), event("lockout", "family")], "family"),
        ([event("switch_done", "switches")], "features"),
        ([event("signals_quiet", "signals")], "trinetra"),
        ([event("new_device", "family"), event("backup_failed", "backup")], "system"),
    ],
)
def test_a_notice_opens_the_page_it_is_about(events, page):
    assert notices.page_of(events) == page
    assert page in app_link.PAGES


def test_a_market_message_opens_market_alerts_and_a_screeners_the_screener():
    asked = []
    lane = MarketLane(
        send=None, clock=None, pacer=SimpleNamespace(), on_result=None,
        opening=lambda page: SimpleNamespace(send_with_reason=asked.append(page) or page),
    )  # fmt: skip
    alert = Line(1, "NIFTY above 26,000", None)
    screen = Line(2, "3 entered Breakouts", None, page="screener")
    assert [lane._sender(batch) for batch in ([alert], [screen], [alert, screen])] == [
        "market_alerts", "screener", "market_alerts",
    ]  # fmt: skip
    assert set(asked) <= set(app_link.PAGES)


def test_the_server_watchs_messages_open_positions():
    from sudarshan.bracket import service

    settings = SimpleNamespace(openalgo_url="http://127.0.0.1:5000")
    send = service._owner_parts(settings, "openalgo.db", None)["send"]
    assert send.__self__.page == "positions" and send.__name__ == "send"


def test_every_page_a_sender_names_is_in_the_list():
    """The words are strings in several files: one that is mistyped would only lose its button."""
    found = set()
    for path in (ROOT / "sudarshan").rglob("*.py"):
        if "tests" not in path.parts:
            text = path.read_text(encoding="utf-8")
            found |= set(re.findall(r'(?:telegram\.opening|app_link\.markup)\("([a-z_]+)"\)', text))
    text = (ROOT / "blueprints" / "sudarshan_autologin.py").read_text(encoding="utf-8")
    found |= set(re.findall(r'app_link\.markup\("([a-z_]+)"\)', text))
    assert found == {"orders", "positions", "trinetra", "reports", "automation", "autologin"}
    assert found <= set(app_link.PAGES)
