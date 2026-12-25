"""Everything v0.27.0 adds ships switched off.

With its own setting absent, empty or a word it does not know, each part reads off, and the lists a
release writes into the settings files say off. Three parts have no setting on the server: Quick
order is turned on phone by phone (``frontend/src/sudarshan/scalp/setting.test.ts``), what the family
view may show is turned on member by member (``test_family_ownlist.py``), and the Features page
changes nothing until the owner has installed root's part of it by hand.

Two small things are there without a switch: a page opened signed out opens again after the login,
and a Telegram message carries a button that opens the app, on a server that knows its own public
address.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from sudarshan.alerts import app_link
from sudarshan.assistant import locks
from sudarshan.books import order_flags
from sudarshan.bracket import flag as server_watch
from sudarshan.bracket.config import Settings as BracketSettings
from sudarshan.family.config import Settings as FamilySettings
from sudarshan.feed.config import Settings as FeedSettings
from sudarshan.push.owner.config import Settings as PushSettings
from sudarshan.switches import state as switches
from sudarshan.switches.root import helper

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "sudarshan" / "ops" / "deploy"


def _stage_on(name: str) -> Callable[[Mapping[str, str]], bool]:
    """An order feature, read from this process's environment as OpenAlgo reads it."""

    def on(env: Mapping[str, str]) -> bool:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv(name, raising=False)
            for key, value in env.items():
                patch.setenv(key, value)
            return any(order_flags.covers(name, book) for book in ("live", "sandbox"))

    return on


#: The setting, whether the part does anything in an environment, and the list a release writes it
#: from (None: the owner alone writes it, and nothing the release ships does).
PARTS = {
    "SUDARSHAN_LEFTOVER_CANCEL": (_stage_on("SUDARSHAN_LEFTOVER_CANCEL"), "openalgo-env.conf"),
    "SUDARSHAN_LEGS_TOGETHER": (_stage_on("SUDARSHAN_LEGS_TOGETHER"), "openalgo-env.conf"),
    "SUDARSHAN_CONVERT_POSITION": (_stage_on("SUDARSHAN_CONVERT_POSITION"), "openalgo-env.conf"),
    "SUDARSHAN_BRACKET": (lambda env: server_watch.stage(env) != "off", "openalgo-env.conf"),
    "SUDARSHAN_PUSH": (lambda env: PushSettings.from_env(env).enabled, "push-env.conf"),
    "SUDARSHAN_FAMILY": (lambda env: FamilySettings.from_env(env).enabled, "family-env.conf"),
    # the days before today (M9.1 D4) come with the feed's request governor
    "SUDARSHAN_FEED_REST": (lambda env: FeedSettings.from_env(env).rest, None),
}
ON = {"SUDARSHAN_PUSH": "on", "SUDARSHAN_FAMILY": "on", "SUDARSHAN_FEED_REST": "on"}


@pytest.mark.parametrize("name", PARTS)
def test_without_its_setting_it_is_off(name):
    does, _ = PARTS[name]
    assert does({}) is False
    assert does({name: ""}) is False and does({name: "  "}) is False
    assert does({name: "off"}) is False
    # and the check sees it when it is on, so it cannot pass by reading nothing
    assert does({name: ON.get(name, "sandbox")}) is True


@pytest.mark.parametrize("name", [n for n in PARTS if n not in ON])
def test_an_order_feature_reads_a_word_it_does_not_know_as_off(name):
    does, _ = PARTS[name]
    assert not any(does({name: odd}) for odd in ("yes", "1", "true", "live", "ON!", "sand box"))


@pytest.mark.parametrize("name", PARTS)
def test_what_a_release_writes_is_off(name):
    _, file = PARTS[name]
    written = {
        path.name: re.findall(rf"(?m)^{name}\s+(\S+)", path.read_text("utf-8"))
        for path in DEPLOY.glob("*.conf")
    }
    assert {where: said for where, said in written.items() if said} == (
        {file: ["off"]} if file else {}
    )


def test_the_server_watch_reads_the_same_setting_at_both_ends():
    assert BracketSettings.from_env({}).enabled is False


def test_the_assistants_connection_stays_closed():
    """The assistant's tools exist only on the remote connection, which OpenAlgo ships closed and no
    release opens."""
    sample = (ROOT / ".sample.env").read_text("utf-8")
    assert re.findall(rf"(?m)^{locks.ENABLED}\s*=\s*'(\w+)'", sample) == ["False"]
    assert not any(
        locks.ENABLED in path.read_text("utf-8").split() for path in DEPLOY.glob("*.conf")
    )


def test_the_features_page_changes_nothing_until_the_owner_installs_roots_part(tmp_path):
    seen = switches.Seen(app=tmp_path, etc=tmp_path, state=tmp_path, units=tmp_path)
    assert seen.ready is False  # its one changing route answers 409 and leaves no note
    # and no unit of it comes with a release: the deploy tool installs what is in ops/systemd
    assert not list((ROOT / "sudarshan" / "ops" / "systemd").glob("*switches*"))


def test_the_features_page_never_turns_an_order_feature_on():
    order_features = {name for name in PARTS if name not in ON}
    listed = {name for switch in helper.SWITCHES.values() for name in _settings_of(switch)}
    assert "SUDARSHAN_PUSH" in listed and not order_features & listed


def _settings_of(switch) -> set[str]:
    """Every setting's name inside one entry of root's list, however it is held."""
    return set(re.findall(r"SUDARSHAN_[A-Z0-9_]+", repr(switch)))


def test_no_telegram_button_without_the_servers_own_public_address():
    for env in ({}, {"HOST_SERVER": ""}, {"HOST_SERVER": "http://127.0.0.1:5000"}):
        assert app_link.markup("orders", env) is None
