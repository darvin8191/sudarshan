"""D13, point 1: the owner's notifications and the family's are two services that share a library and
nothing else. Both senders are run here beside one fake push service: each phone gets its own
messages only, can open no other, and is signed for with its own service's key; neither service takes
the other's phone; and neither one's code knows the other's."""

from __future__ import annotations

import ast
import asyncio
import json
import sys
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from owner_push_kit import (
    NOW,
    Clock,
    FakePushService,
    Phone,
    add_phone,
    call,
    item,
    page,
    put,
    running,
    settings_for,
    turn_on,
    until,
)

from sudarshan.push.owner import contract as c

REPO = Path(__file__).resolve().parents[4]
FAMILY_TESTS = REPO / "sudarshan" / "family" / "tests"


def signer_of(request) -> str:
    """The public key a push was signed for (RFC 8292's ``k=``)."""
    return request.headers["authorization"].partition("k=")[2]


def test_both_senders_at_work_and_each_phone_gets_only_its_own(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(FAMILY_TESTS))
    from family_botkit import fake_service
    from family_pushkit import write_vapid
    from family_testkit import close, open_store
    from test_family_push import signed

    from sudarshan.family.push import Push

    async def scenario():
        fake, clock = FakePushService(), Clock()
        his, members = Phone(1), Phone(2)
        opened = open_store(tmp_path / "family")
        http = fake.http()
        try:
            member, session = signed(opened, clock())
            family = Push(fake_service(opened, clock, tmp_path), write_vapid(tmp_path / "etc"))
            family.start(http)
            given = members.args(family.vapid.public_key)
            subscription = {"endpoint": given["endpoint"], "keys": given["keys"]}
            await family.route_push_subscribe(None, subscription, session)
            async with running(settings_for(tmp_path / "owner"), fake, clock) as service:
                port = service.settings.http_port
                await add_phone(service, his)
                await turn_on(service, "orders", hide=False)
                await put(port, item(1))
                await until(lambda: len(fake.seen) == 1)
                done = await family.to_member(member["id"], b'{"title": "The day"}',
                                              expiry=clock() + 60_000, urgency="low",
                                              topic="digest")  # fmt: skip
                assert done.sent == 1 and len(fake.seen) == 2
                ((to_him,), (to_member,)) = fake.to(his), fake.to(members)
                assert his.reads(to_him.content)["title"] == f"Order filled · {c.BRAND}"
                assert members.reads(to_member.content) == {"title": "The day"}
                for phone, body in ((members, to_him.content), (his, to_member.content)):
                    with pytest.raises(InvalidTag):  # and a body sent astray opens nowhere
                        phone.reads(body)
                assert signer_of(to_him) == service.vapid.public_key
                assert signer_of(to_member) == family.vapid.public_key != signer_of(to_him)
                # a member's phone cannot be added to the owner's list, and his list has only his
                status, body = await call(port, "device_put", given)
                assert status == 400 and body["message"] == c.WORDS["other_key"]
                assert len((await page(port, "state"))["phones"]) == 1
                kept = await opened.read(lambda tx: tx.rows("push_subscription"))
                assert [row["endpoint"] for row in kept] == [members.endpoint]
        finally:
            await http.aclose()
            close(opened)

    asyncio.run(scenario())


def imports_of(folder: Path) -> dict[str, set[str]]:
    """Each module's absolute imports, tests aside."""
    found = {}
    for path in sorted(folder.rglob("*.py")):
        if "tests" in path.parts:
            continue
        names = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names |= {f"{node.module}.{alias.name}" for alias in node.names}
        found[str(path.relative_to(REPO))] = names
    return found


def test_neither_services_code_knows_the_others():
    owner = imports_of(REPO / "sudarshan/push/owner")
    family = imports_of(REPO / "sudarshan/family")
    assert len(owner) >= 12 and len(family) >= 20, "the scan reads the real modules"
    for name, names in owner.items():
        assert not [each for each in names if each.startswith("sudarshan.family")], name
    for name, names in family.items():
        assert not [each for each in names if each.startswith("sudarshan.push.owner")], name
    # nor do the two places that write messages for the owner's phone
    for name, names in imports_of(REPO / "sudarshan/alerts").items():
        if "phone" in name:
            assert not [each for each in names if each.startswith("sudarshan.family")], name


def test_a_message_can_open_only_the_owners_pages():
    assert not [name for name in c.PAGES if name.startswith("family")]
    for url in ("/family/", "/family/positions", "/family", "https://example.invalid/orderbook"):
        read = c.Item.read(item(1, url=url, at=NOW))
        assert read.url == "/orderbook", url
    assert json.dumps(c.WORDS).count("/family") == 0


def test_what_the_readme_says_comes_on_telegram_only_has_no_way_to_the_phone():
    """The server watch writes to Telegram through its own teller and never to this service's inbox:
    the owner reads so before he leaves the phone's notifications as his only look."""
    readme = (REPO / "sudarshan/push/README.md").read_text(encoding="utf-8")
    assert "The server watch's own messages also come on Telegram only." in readme
    watch = imports_of(REPO / "sudarshan/bracket")
    assert "sudarshan/bracket/telling.py" in watch, "the scan reads the watch's own teller"
    for name, names in watch.items():
        assert not [each for each in names if each.startswith("sudarshan.push")], name
        assert not [each for each in names if each.endswith("alerts.phone")], name
