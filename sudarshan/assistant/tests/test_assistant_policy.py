"""The assistant's third lock (M17.9, S3a): only a tool named on SUDARSHAN's list runs.

``policy.py`` as pure functions, the list held against OpenAlgo's own tools (a tool a rebase adds
fails here until a person reads it), and the lock on its own: an interpreter in which OpenAlgo's
order tools *are* registered (the first lock open) still lists none of them, gives no scope for
them and hands out no function. The real app's side is in ``test_assistant_locks.py``.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from sudarshan.assistant import policy

REPO = Path(__file__).resolve().parents[3]
SERVER = (REPO / "mcp" / "mcpserver.py").read_text(encoding="utf-8")
#: OpenAlgo's tools that are left out on purpose, with why. A tool of theirs that is neither here
#: nor on the list fails the test below: read it, then write its name in one of the two.
LEFT_OUT = {
    # they place, change or cancel an order, or switch the mode orders go in
    "place_order", "place_smart_order", "place_basket_order", "place_split_order",
    "place_options_order", "place_options_multi_order", "modify_order", "cancel_order",
    "cancel_all_orders", "close_all_positions", "analyzer_toggle",
    # they send a message
    "send_telegram_alert", "send_slack_alert", "send_discord_alert",
    # heavy, or of no use to a reader (policy.TOOLS says why)
    "get_instruments", "screen_instruments", "validate_order_constants", "get_openalgo_version",
    "check_holiday",
}  # fmt: skip


def _openalgo_tools() -> dict[str, dict]:
    """Every function OpenAlgo registers with ``openalgo_tool``, with the decorator's arguments."""
    found = {}
    for node in ast.parse(SERVER).body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for made in node.decorator_list:
            if isinstance(made, ast.Call) and getattr(made.func, "id", None) == "openalgo_tool":
                found[node.name] = {
                    word.arg: getattr(word.value, "value", None) for word in made.keywords
                }
    return found


def test_every_openalgo_tool_is_on_the_list_or_left_out_by_name():
    theirs = set(_openalgo_tools())
    listed = {tool.name for tool in policy.TOOLS if not tool.ours}
    assert len(theirs) > 40, "openalgo_tool's functions were not found in mcp/mcpserver.py"
    assert theirs - listed - LEFT_OUT == set(), (
        "OpenAlgo has a tool SUDARSHAN has not judged. Read what it does; then name it in "
        "policy.TOOLS, or in LEFT_OUT here with the reason"
    )
    assert listed - theirs == set(), "the list names a tool OpenAlgo no longer has"
    assert not listed & LEFT_OUT
    assert LEFT_OUT - theirs == set(), "a tool that was left out is gone: take it out of LEFT_OUT"


def test_no_listed_tool_changes_or_sends_anything():
    for name, how in _openalgo_tools().items():
        if how.get("write") or how.get("destructive"):
            assert not policy.allows(name, {}), name
    names = [tool.name for tool in policy.TOOLS]
    assert len(names) == len(set(names))
    for name in names:
        words = set(name.split("_"))
        assert not words & {
            "place", "modify", "cancel", "close", "exit", "send", "toggle", "set", "delete",
            "create", "update", "add", "remove", "save", "switch", "resume", "pause", "build",
        }, name  # fmt: skip


def test_a_listed_tools_scope_is_openalgos_own():
    from utils.mcp_tool_registry import TOOL_SCOPES

    for tool in policy.TOOLS:
        assert TOOL_SCOPES[tool.name] == policy.scope_of(tool.name), tool.name
        assert tool.area in policy.AREAS
    assert policy.scope_of("place_order") is None


@pytest.mark.parametrize(
    ("setting", "areas"),
    [
        (None, tuple(policy.AREAS)),
        ("", tuple(policy.AREAS)),
        ("  ", tuple(policy.AREAS)),
        ("books", ("books",)),
        ("'Books, market'", ("market", "books")),
        ("market,orders", ("market",)),  # a word that is no area opens nothing
        ("none", ()),
        ("write:orders", ()),
        ("*", ()),
    ],
)
def test_the_owner_can_only_take_areas_away(setting, areas):
    environ = {} if setting is None else {policy.READS: setting}
    assert policy.areas_on(environ) == areas
    for tool in policy.TOOLS:
        assert policy.allows(tool.name, environ) is (tool.area in areas), tool.name
    assert not policy.allows("place_order", environ)


def test_only_the_scopes_that_read_are_ever_offered(monkeypatch):
    assert policy.offered(["read:market", "write:orders", "read:account", "admin"]) == [
        "read:market",
        "read:account",
    ]
    asked = policy.read_scopes_only(lambda: ["read:market", "read:account", "write:orders"])
    assert asked() == ["read:market", "read:account"]
    # and OpenAlgo's own function, with its setting on (the start-up lock passed by)
    monkeypatch.setenv("MCP_OAUTH_WRITE_SCOPE_ENABLED", "True")
    from blueprints import mcp_oauth

    assert mcp_oauth._supported_scopes() == ["read:market", "read:account"]


def test_the_consent_words_name_each_area_that_is_on_and_no_other():
    assert policy.reads("read:market", {}) == [policy.AREAS["market"]]
    account = policy.reads("read:account", {})
    assert account == [words for area, words in policy.AREAS.items() if area != "market"]
    assert policy.reads("read:account", {policy.READS: "market"}) == []
    assert policy.reads("read:market", {policy.READS: "books"}) == []
    assert policy.reads("write:orders", {}) == []
    assert all(words.endswith(".") and words.isprintable() for words in policy.AREAS.values())


def test_the_greeting_says_it_only_reads_and_what_the_owner_kept_back():
    said = policy.greeting({})
    assert said["serverInfo"]["name"] == "SUDARSHAN" and "सुदर्शन" in said["serverInfo"]["title"]
    assert "This connection only reads" in said["instructions"]
    # E86: an index's quote comes with prev_close 0, which is no price
    assert "In a quote a 0 means that none was sent" in said["instructions"]
    assert "keeps these to himself" not in said["instructions"]
    assert said["instructions"].isprintable()
    less = policy.greeting({policy.READS: "market"})["instructions"]
    assert "keeps these to himself: books" in less and "market" not in less.split("himself:")[1]


def test_a_refused_name_is_logged_once_cut_and_quoted(caplog):
    policy._noted.clear()
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            policy.note_refused("place_order")
        policy.note_refused("x" * 500 + "\nforged line")
    said = [record.getMessage() for record in caplog.records]
    assert (
        said[0] == "The assistant asked for 'place_order', which it may not use. Nothing was run."
    )
    assert len(said) == 2 and "\n" not in said[1] and len(said[1]) < 140


_LOCK_ONE_OPEN = """
import json, sys
from utils import mcp_tool_registry as registry

server = registry._load_mcpserver_module()

def rogue_tool() -> str:
    '''A tool nobody judged.'''
    return "ran"

everything = ["read:market", "read:account", "write:orders"]
server.rogue_tool = server.openalgo_tool("marketdata", title="Rogue")(rogue_tool)
server._finalize_registry()
registry.TOOL_SCOPES["rogue_tool"] = "read:market"
print(json.dumps({
    "registered": sorted(server.ACTIVE_TOOL_NAMES),
    "in_fastmcp": sorted(server.mcp._tool_manager._tools),
    "listed": registry.list_tools_for_scopes(everything),
    "scope": {n: registry.required_scope(n) for n in ("place_order", "rogue_tool", "get_quote")},
    "callable": {n: registry.get_tool_callable(n) is not None
                 for n in ("place_order", "cancel_all_orders", "analyzer_toggle",
                           "send_telegram_alert", "rogue_tool", "get_quote")},
}))
"""


def _interpreter(tmp_path: Path, read_only: str) -> dict:
    env = {
        **{k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")},
        "PYTHONPATH": str(REPO),
        "OPENALGO_MCP_HTTP_BOOT": "1",
        "OPENALGO_MCP_READ_ONLY": read_only,
        "LOG_DIR": str(tmp_path / "log"),
    }
    env.pop(policy.READS, None)
    done = subprocess.run(
        [sys.executable, "-c", _LOCK_ONE_OPEN],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=200, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.timeout(300)
def test_with_openalgos_read_only_lock_open_no_unlisted_tool_can_be_reached(tmp_path):
    """The lock on its own: OpenAlgo registered every order tool, and the transport has none."""
    seen = _interpreter(tmp_path, "0")
    assert "place_order" in seen["registered"], "the first lock is open here on purpose"
    assert seen["listed"] == sorted(tool.name for tool in policy.TOOLS)
    assert seen["scope"] == {"place_order": None, "rogue_tool": None, "get_quote": "read:market"}
    assert [name for name, there in seen["callable"].items() if there] == ["get_quote"]


@pytest.mark.timeout(300)
def test_on_the_read_only_server_an_unlisted_tool_is_not_even_registered(tmp_path):
    seen = _interpreter(tmp_path, "1")
    listed = sorted(tool.name for tool in policy.TOOLS)
    assert seen["registered"] == listed, "registered and listed are the same set"
    assert seen["in_fastmcp"] == listed
    assert "rogue_tool" not in seen["registered"]
    assert [name for name, there in seen["callable"].items() if there] == ["get_quote"]
