"""The assistant's client to SUDARSHAN's services, which can only read (M17.3, A0), and the net
under every answer (M17.9). Against a sealed fake on 127.0.0.1."""

from __future__ import annotations

import ast
import inspect
import re

import httpx
import pytest

from sudarshan.alerts import loopback
from sudarshan.assistant import ring, scrub
from sudarshan.assistant.answer import NotNow
from sudarshan.assistant.tests.ring_fakes import FakeRing, Refused
from sudarshan.tests.fdwatch import FdWatch
from utils.thread_safe_cache import LockedTTLCache


@pytest.fixture
def services(monkeypatch):
    fake = FakeRing()
    fake.point(monkeypatch)
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.holder(url))
    monkeypatch.setattr(ring, "_warned", LockedTTLCache(maxsize=32, ttl=600))
    yield fake
    fake.close()


# -- what it may ask -------------------------------------------------------------------------------


def contracts() -> dict[str, set[str]]:
    """Per service, the ops its own page's bridge calls a read: a GET, of a class that writes
    nothing ("upstox" is a read that may ask Upstox)."""
    from blueprints import sudarshan_alerts, sudarshan_family, sudarshan_journal
    from sudarshan.portfolio.core import kinds as portfolio
    from sudarshan.screener import contract as screener
    from sudarshan.signals import contract as signals

    def reads(ops):
        return {op.name for op in ops if op.method == "GET" and op.cls in ("read", "upstox")}

    return {
        "journal": reads(sudarshan_journal.OPS),
        "portfolio": reads(portfolio.OPS),
        "family": set(sudarshan_family.READS),
        "screener": reads(screener.OPS),
        "signals": reads(signals.OPS),
        "alerts": _asked_by_get(inspect.getsource(sudarshan_alerts)),
    }


def _asked_by_get(source: str) -> set[str]:
    """The ops a bridge without a table asks for in the views it serves to a plain GET."""
    asked = set()
    for view in ast.parse(source).body:
        if not isinstance(view, ast.FunctionDef):
            continue
        said = " ".join(ast.unparse(made) for made in view.decorator_list)
        if ".route(" not in said or "'POST'" in said or "'GET'" not in said:
            continue
        for call in ast.walk(view):
            if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_call":
                asked.add(call.args[0].value)
    return asked


def test_every_op_it_may_ask_is_a_read_in_the_services_own_contract():
    known = contracts()
    assert set(known) == set(ring.SERVICES)
    for name, service in ring.SERVICES.items():
        assert set(service.reads) <= known[name], name
        assert all(0 < wait <= ring.SLOW_S for wait in service.reads.values())


@pytest.mark.parametrize("op", ["trip_update", "settings_set", "report_build", "../v1/trips", ""])
def test_any_other_op_is_refused_before_a_byte_leaves(services, op):
    with pytest.raises(ValueError, match="may not ask"):
        ring.ask("journal", op, {"id": 1})
    assert services.headers == []


def test_a_read_is_sealed_as_the_owners_own_page_seals_it(services):
    services.answers["journal", "trips"] = [{"id": 1}]
    assert ring.ask("journal", "trips", {"mode": "live", "status": None}) == [{"id": 1}]
    assert services.calls == [("journal", "trips", {"mode": "live"})]  # what is not given: unsent
    assert services.headers[0]["Content-Type"] == "application/octet-stream"


def test_the_familys_door_takes_its_fields_beside_the_op(services):
    services.answers["family", "member_list"] = []
    assert ring.ask("family", "member_list") == []
    assert services.calls == [("family", "member_list", {})]


def test_no_proxy_in_the_environment_is_ever_used(services, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.setattr(ring, "_client", ring.LazyInit(ring._client._factory, "test-ring"))
    services.answers["journal", "tags_list"] = []
    assert ring.ask("journal", "tags_list") == []
    ring._client.get().close()


def test_an_address_outside_this_server_is_never_asked(monkeypatch):
    journal = ring.SERVICES["journal"]
    monkeypatch.setenv("SUDARSHAN_JOURNAL_API_URL", "http://journal.example.invalid:5586")
    assert ring.address(journal) == "http://127.0.0.1:5586"
    monkeypatch.setenv("SUDARSHAN_JOURNAL_API_URL", "https://127.0.0.1:5586")
    assert ring.address(journal) == "http://127.0.0.1:5586"
    monkeypatch.delenv("SUDARSHAN_JOURNAL_API_URL")
    monkeypatch.setenv("SUDARSHAN_JOURNAL_HTTP_PORT", "6001")
    assert ring.address(journal) == "http://127.0.0.1:6001"


# -- when there is nothing to give ------------------------------------------------------------------


def words_of(op="trips", service="journal") -> str:
    with pytest.raises(NotNow) as caught:
        ring.ask(service, op)
    said = caught.value.words
    assert said.endswith(".") and not re.search(r"\b\d{3,4}\b|v1|http|Error|sealed", said), said
    return said


def test_a_service_that_is_not_running_says_so(monkeypatch):
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.NOBODY)
    assert words_of() == (
        "The journal is not answering just now. Nothing is lost; try again in a minute."
    )


def test_nothing_is_sent_to_another_programs_port(services, monkeypatch):
    monkeypatch.setattr(ring, "_holder", lambda service, url: loopback.OTHER)
    assert words_of().startswith("Another program on the server holds the port the journal uses")
    assert services.headers == []


def test_a_service_that_was_never_set_up_says_so(monkeypatch):
    def nobody(name):
        raise KeyError(name)

    monkeypatch.setattr(ring.pwd, "getpwnam", nobody)
    assert words_of("member_list", "family") == "The family view was never set up on this server."


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ({"enabled": False}, "The journal is switched off on the server."),
        ({"enabled": False, "engine": {"code": "off", "line": "Switched off on the server"}},
         "The journal is switched off on the server."),
        ({"enabled": False, "message": "The journal is switched off: settings."},
         "The journal is switched off: settings."),
        (Refused("not_found", "This trade is not in the journal.", 404),
         "This trade is not in the journal."),
        (Refused("off", "SQLITE_BUSY at 0x7f"),  # not a sentence: never repeated
         "The journal could not answer that just now. Try again in a minute."),
        (Refused("not_ready", "", 501),
         "The journal could not answer that just now. Try again in a minute."),
        (Refused("forbidden", "", 403),
         "The journal could not confirm that this request came from SUDARSHAN. If OpenAlgo's "
         "settings file was changed, restart the journal."),
    ],
)  # fmt: skip
def test_each_refusal_is_one_plain_sentence(services, said, want):
    services.answers["journal", "trips"] = said
    assert words_of() == want


@pytest.mark.parametrize(
    "raw", [(200, b"<html>"), (200, b"[]"), (502, b""), (302, b"{}"), (200, b'{"data": 1}')]
)
def test_an_answer_that_is_not_the_services_is_not_answering(services, raw):
    services.raw["journal"] = raw
    assert words_of().startswith("The journal is not answering just now")


def test_an_answer_larger_than_any_read_is_dropped(services, monkeypatch):
    monkeypatch.setattr(ring, "MAX_ANSWER", 10)
    services.answers["journal", "trips"] = ["x" * 50]
    assert words_of().startswith("The journal is not answering just now")


def test_a_slow_service_gives_way_in_its_time(services, monkeypatch):
    import threading

    held = threading.Event()
    slow = ring.SERVICES["journal"]._replace(reads={"trips": 0.2})
    monkeypatch.setitem(ring.SERVICES, "journal", slow)
    services.answers["journal", "trips"] = lambda args: held.wait(5) and []
    assert words_of().startswith("The journal is not answering just now")
    held.set()


def test_a_failed_and_a_good_read_leave_no_socket_behind(services, monkeypatch):
    monkeypatch.setattr(
        ring,
        "_client",
        ring.LazyInit(
            lambda: httpx.Client(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)),
            "test-ring",
        ),
    )
    services.answers["journal", "trips"] = []
    ring.ask("journal", "trips")
    watch = FdWatch()
    for _ in range(5):
        ring.ask("journal", "trips")
        with pytest.raises(NotNow):
            ring.ask("journal", "analytics")
    watch.assert_clean()
    ring._client.get().close()


# -- the net under every answer --------------------------------------------------------------------

ENV = {
    "APP_KEY": "0a1b2c3d4e5f60718293a4b5c6d7e8f9",  # pragma: allowlist secret
    "BROKER_API_SECRET": "'fake-secret-q9'",  # pragma: allowlist secret
    "TELEGRAM_BOT_TOKEN": "123456789:AAFakeFakeFakeFakeFakeFakeFakeFakeFak",
    "SOME_PIN": "482913",
    "HOST_SERVER": "https://trade.example.invalid",
    "VALID_BROKERS": "upstox",
    "LOG_KEYWORD_FOLDER": "/var/log/keys",
}


@pytest.mark.parametrize(
    "leak",
    [
        ENV["APP_KEY"], "fake-secret-q9", ENV["TELEGRAM_BOT_TOKEN"], "trade.example.invalid",
        "https://127.0.0.1:5000/api/v1/funds", "wss://feed.example.invalid/x", "203.0.113.9",
        "10.0.0.7:5586", "owner@example.invalid", "Bearer abcdefghijkl",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJvd25lciJ9.c2lnbmF0dXJlMTIzNDU2",
        "gAAAAABmFakeFakeFakeFakeFakeFakeFakeFakeFakeFake0", "f" * 64,
    ],
)  # fmt: skip
def test_a_secret_or_an_address_never_leaves(leak):
    said = scrub.clean(f'{{"notes": ["The read of {leak} failed."]}}', environ=ENV)
    assert leak not in said and scrub.HIDDEN in said and said.endswith('failed."]}')


def test_openalgos_own_api_key_never_leaves(monkeypatch):
    from types import SimpleNamespace

    key = "plain-openalgo-key"  # pragma: allowlist secret
    monkeypatch.setitem(scrub.sys.modules, "openalgo_mcp_server", SimpleNamespace(api_key=key))
    assert scrub.clean(f"used {key} here", environ={}) == f"used {scrub.HIDDEN} here"


@pytest.mark.parametrize(
    "plain",
    [
        '{"net": "−₹1,82,400.00", "volume": 9876543210, "ltp": 24050.35}',
        "NIFTY25NOV2625000CE BUY 1,300 at ₹112.50 on 9 Nov 2026, 10:42:05 IST",
        "upstox; a very long sentence without a single digit in it stays whole, as it should",
        "2026-12-23T03:15:00+05:30 and 0.0000123456",
    ],
)
def test_figures_and_words_pass_untouched(plain):
    assert scrub.clean(plain, environ=ENV) == plain


def test_a_long_answer_of_hyphens_and_dots_is_cleaned_in_no_time():
    """48,000 characters that look like the start of an e-mail address at every one of them:
    seconds on the pattern that tried an unbounded run from each (3.3 s on half of this)."""
    import time

    for text in ("a-" * 24_000, "a.b" * 16_000, "x+" * 24_000):
        started = time.process_time()
        assert scrub.clean(text, environ={}) == text
        assert time.process_time() - started < 1.5, text[:6]


def test_an_address_is_hidden_whatever_stands_before_it_and_however_long_it_is():
    hidden = scrub.HIDDEN
    assert scrub.clean("mail owner.name+tag@example.invalid now", environ={}) == f"mail {hidden} now"
    assert scrub.clean("a-" * 500 + "b@example.invalid", environ={}).endswith(hidden)
    long = scrub.clean("x" * 100 + "@example.invalid", environ={})
    assert long == "x" * 36 + hidden, "a run longer than a mailbox name loses its address too"
    assert scrub.clean("bought @ 24050.35 and sold", environ={}) == "bought @ 24050.35 and sold"


def test_a_members_name_becomes_a_family_member():
    text = "Talked it over with Member Asha; ASHA agreed. Ashapura Mills up 2%. Me and Joint."
    said = scrub.clean(text, names=("Asha Example", "Me", "Joint"), environ={})
    assert said == (
        "Talked it over with Member a family member; a family member agreed. Ashapura Mills up "
        "2%. Me and Joint."
    )


def test_a_phone_number_goes_from_the_owners_words_and_a_volume_stays():
    note = "call 98765 43210 or +91 9876543210, volume 9,876,543,210"
    assert scrub.clean(note, names=(), environ={}) == (
        f"call {scrub.HIDDEN} or {scrub.HIDDEN}, volume 9,876,543,210"
    )


@pytest.fixture
def books(services, monkeypatch):
    """The two books that know the family, and a memory that starts empty."""
    for name, value in (("_fresh", LockedTTLCache(maxsize=1, ttl=600)),
                        ("_tried", LockedTTLCache(maxsize=1, ttl=600)), ("_last", {})):  # fmt: skip
        monkeypatch.setattr(scrub, name, value)
    services.answers["portfolio", "state"] = {
        "members": [{"name": "Asha  Example"}, {"name": "Me"}]
    }
    services.answers["family", "member_list"] = [{"display_name": "Bela Sample"}]
    return services


def test_the_names_are_asked_of_both_books_and_kept_when_they_stop_answering(books):
    everybody = scrub.Names(("Asha Example", "Bela Sample", "Me"), True)
    assert scrub.member_names() == everybody
    asked = len(books.calls)
    assert scrub.member_names() == everybody
    assert len(books.calls) == asked  # once in ten minutes
    books.raw["portfolio"] = books.raw["family"] = (502, b"")
    scrub._fresh.clear(), scrub._tried.clear()
    assert scrub.member_names() == everybody


@pytest.mark.parametrize("how", ["silent", "refused"])
def test_a_book_that_should_answer_and_did_not_is_not_a_book_with_nobody_in_it(books, how):
    """Down since the start: whom to hide is not known, so what the owner wrote stays here."""
    told = books.answers["family", "member_list"]
    if how == "silent":
        books.raw["family"] = (502, b"")
    else:
        books.answers["family", "member_list"] = Refused("busy", "Try again in a minute.", 503)
    assert scrub.member_names() == scrub.Names(("Asha Example", "Me"), False)
    asked = len(books.calls)
    scrub.member_names()
    assert len(books.calls) == asked  # not asked again by every question
    books.raw.pop("family", None)
    books.answers["family", "member_list"] = told
    scrub._tried.clear()  # 15 s later
    assert scrub.member_names().whole


@pytest.mark.parametrize(
    "off", [{"enabled": False, "message": "It is switched off."}, "never set up"]
)
def test_a_book_that_is_switched_off_or_was_never_set_up_has_nobody(books, monkeypatch, off):
    if isinstance(off, dict):
        books.answers["family", "member_list"] = off
    else:
        real = ring._holder

        def holder(service, url):
            if service.account:
                raise ring.Off("It was never set up on this server.")
            return real(service, url)

        monkeypatch.setattr(ring, "_holder", holder)
    assert scrub.member_names() == scrub.Names(("Asha Example", "Me"), True)


def test_a_book_switched_off_later_still_hides_the_names_it_gave(books):
    everybody = scrub.member_names()
    books.answers["portfolio", "state"] = {"enabled": False, "message": "It is switched off."}
    scrub._fresh.clear(), scrub._tried.clear()
    assert scrub.member_names() == everybody
