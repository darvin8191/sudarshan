"""The link that opens a drafted screen (D35): short, exact, only to an address a phone can open, and
let through the net under every answer only when nothing in it needs hiding."""

from __future__ import annotations

import base64
import json
import re
import zlib
from pathlib import Path

import pytest

from sudarshan.assistant import draftlink, drafts, scrub
from sudarshan.screener import presets, spec

VECTORS = json.loads((Path(__file__).parent / "vectors" / "draft_links.json").read_text("utf-8"))
HERE = {"HOST_SERVER": "https://app.example-desk.in"}
PAGE = "https://app.example-desk.in/screener?new=1#draft="
SCREENS = {p.key: p.spec for p in presets.PRESETS if p.spec} | {
    "example": {"target": None, **drafts.EXAMPLE},
    "options": {
        "name": "Calls", "universe": {"kind": "options", "underlying": "NIFTY"}, "target": None,
        "run": {"on": "close", "tf": 5},
        "where": {"none": [
            {"left": {"opt": "delta"}, "op": "lt", "right": {"num": "-0.4"}},
            {"not": {"left": {"oi": "oi_change_pct", "window": {"kind": "minutes", "n": 30}},
                     "op": "gte", "right": {"num": "5"}}},
        ]},
    },
}  # fmt: skip


def letters_of(link: str) -> str:
    assert link.startswith(PAGE)
    return link[len(PAGE) :]


@pytest.mark.parametrize("name", SCREENS)
def test_what_is_left_out_is_filled_in_again_to_the_very_same_screen(name):
    stored = spec.check(SCREENS[name])
    link = draftlink.link(stored, HERE)
    draft = json.loads(draftlink.unpack(letters_of(link)))
    assert spec.check(draft) == stored
    whole = json.dumps(stored, separators=(",", ":"))
    assert len(json.dumps(draft, separators=(",", ":"))) < len(whole), "something was left out"
    assert len(link) < 600 and re.fullmatch(r"[A-Za-z0-9_-]+", letters_of(link))


def test_a_screen_that_does_not_come_back_the_same_is_linked_whole(monkeypatch):
    stored = spec.check(SCREENS["example"])
    monkeypatch.setattr(draftlink, "_short", lambda stored: {"name": "another"})
    assert draftlink.shortened(stored) == stored
    monkeypatch.setattr(draftlink, "_short", lambda stored: {**stored, "name": "Another"})
    assert draftlink.shortened(stored) == stored


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda case: case["id"])
def test_the_letters_the_page_reads(case):
    assert json.loads(draftlink.unpack(case["letters"])) == case["draft"]
    assert draftlink.unpack(draftlink.pack(case["draft"])) == draftlink.unpack(case["letters"])


def test_a_copy_with_one_wrong_letter_is_no_draft():
    letters = VECTORS["cases"][0]["letters"]
    for at in range(len(letters)):
        wrong = letters[:at] + ("A" if letters[at] != "A" else "B") + letters[at + 1 :]
        found = draftlink.unpack(wrong)
        assert found is None or (at == len(letters) - 1 and found == draftlink.unpack(letters))
    assert draftlink.unpack(letters[:-9]) is None and draftlink.unpack("") is None
    assert draftlink.unpack("not a link!") is None


def test_a_small_link_never_unpacks_to_a_large_text():
    bomb = base64.urlsafe_b64encode(zlib.compress(b"[" * 5_000_000, 9)).decode().rstrip("=")
    assert len(bomb) < 7_000 and draftlink.unpack(bomb) is None


@pytest.mark.parametrize(
    "host",
    [
        "",
        "http://app.example-desk.in",
        "https://127.0.0.1",
        "https://192.168.1.9",
        "https://desk.local",
    ],
)
def test_without_an_address_a_phone_can_open_there_is_no_link(host):
    assert draftlink.link(spec.check(SCREENS["example"]), {"HOST_SERVER": host}) == ""


# ---- the net under every answer ------------------------------------------------------------------
def test_the_net_lets_this_link_through_and_no_other_address():
    link = draftlink.link(spec.check(SCREENS["example"]), HERE)
    text = json.dumps({"open": link, "also": "https://app.example-desk.in/orderbook", "n": 7})
    kept = json.loads(scrub.clean(text, names=(), environ=HERE))
    assert kept == {"open": link, "also": "[hidden]", "n": 7}
    assert scrub.clean(scrub.clean(text, environ=HERE), environ=HERE) == scrub.clean(
        text, environ=HERE
    )


def test_a_link_to_another_host_page_or_with_something_to_hide_is_hidden():
    letters = letters_of(draftlink.link(spec.check(SCREENS["example"]), HERE))
    for link in (
        f"https://other.example-desk.in/screener?new=1#draft={letters}",
        f"https://app.example-desk.in/orderbook?new=1#draft={letters}",
        f"https://app.example-desk.in/screener?new=1&x=2#draft={letters}",
        f"{PAGE}{letters[:-12]}",
        PAGE + draftlink.pack({"name": "the key is s3cret-value-of-a-key"}),
        PAGE + draftlink.pack({"name": "see 10.20.30.40"}),
    ):
        secret = {**HERE, "APP_KEY": "s3cret-value-of-a-key"}
        got = scrub.clean(f"look at {link} now", environ=secret)
        assert letters[:40] not in got and "app.example-desk" not in got and "[hidden]" in got, link
    # nor without an address of its own
    assert "draft=" not in scrub.clean(f"{PAGE}{letters}", environ={})


def test_letters_that_stand_for_a_link_cannot_be_smuggled_in():
    link = draftlink.link(spec.check(SCREENS["example"]), HERE)
    text = f"\ue0000\ue001 {link} \ue0007\ue001"
    assert scrub.clean(text, environ=HERE) == f" {link} "


# ---- the tool ------------------------------------------------------------------------------------
def drafted(monkeypatch, env: dict, names=(), **screen) -> dict:
    monkeypatch.setenv("HOST_SERVER", env.get("HOST_SERVER", ""))
    monkeypatch.setattr(scrub, "member_names", lambda: scrub.Names(tuple(names)))
    given = {"name": "RSI up", "universe": {"kind": "fno_stocks"}, **screen,
             "where": {"left": {"ind": "rsi"}, "op": "crosses_above", "right": {"num": "60"}}}  # fmt: skip
    return json.loads(drafts.screener_draft(json.dumps(given)))


def test_a_draft_comes_with_the_link_that_opens_it(monkeypatch):
    got = drafted(monkeypatch, HERE)
    link = got["figures"]["open it in SUDARSHAN"]
    assert spec.check(json.loads(draftlink.unpack(letters_of(link)))) == got["figures"]["json"]
    assert got["notes"] == [drafts.OPENS, drafts.SAVES]
    assert "Nothing is saved until he presses Save" in drafts.SAVES


def test_without_an_address_the_answer_says_to_paste_it(monkeypatch):
    got = drafted(monkeypatch, {})
    assert "open it in SUDARSHAN" not in got["figures"]
    assert got["notes"] == [drafts.PASTES, drafts.SAVES] and "Paste a draft" in drafts.PASTES


def test_a_name_the_net_would_hide_gives_no_link_rather_than_a_hidden_one(monkeypatch):
    got = drafted(monkeypatch, HERE, names=("Zed Example",), name="Zed's scan")
    assert "open it in SUDARSHAN" not in got["figures"] and got["notes"][0] == drafts.PASTES
    assert "Zed" not in json.dumps(got)
