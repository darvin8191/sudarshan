"""The agent's screens, its messages and what its bots are told say Sandbox, never paper (M17.9).

OpenAlgo 2.0.4's bots can "trade on paper". This platform has one word for that, and a trader who
meets a second one has to wonder whether it is a second thing. The field stays named ``paper``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORD = re.compile(r"\bpaper\b", re.IGNORECASE)

#: Strings that are not read as words: the field's name, alone or in the error about a bot file
#: ("bots[0] paper"), and two lines of the log.
NOT_WORDS = {
    "paper",
    " paper",
    "The sandbox execution engine did not start for a paper bot: %s",
    "Could not start the sandbox for a paper bot",
}

#: The word beside another word, or alone as a label; not ``bot.paper``, ``paper: boolean``,
#: ``{ paper }`` or ``(paper) =>``.
ON_A_SCREEN = re.compile(r"[A-Za-z,]\s+paper\b|\b[Pp]aper\s+[a-z]|['\"`>]Paper\b")


def _strings(path: Path) -> list[str]:
    """Every string of a Python file but its docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_no_message_of_the_agents_says_paper():
    sources = [
        *(REPO / "services" / "agent").rglob("*.py"),
        *(REPO / "blueprints").glob("agent*.py"),
    ]
    assert len(sources) > 50
    found = [
        f"{path.relative_to(REPO)}: {said}"
        for path in sources
        for said in _strings(path)
        if WORD.search(said) and said not in NOT_WORDS
    ]
    assert found == []


def test_no_agent_screen_says_paper():
    sources = [
        path
        for folder in ("components/agent", "lib/agent", "pages/agent")
        for path in (REPO / "frontend" / "src" / folder).rglob("*.ts*")
        # The chart library's drawing area is called paper too: components/agent/viz.
        if ".test." not in path.name and "viz" not in path.parts
    ]
    assert len(sources) > 50
    found = []
    for path in sources:
        code = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        for line in code.splitlines():
            words = re.sub(r"(^|\s)//.*", "", line)
            if ON_A_SCREEN.search(words):
                found.append(f"{path.relative_to(REPO)}: {line.strip()}")
    assert found == []


def test_the_screen_check_knows_a_sentence_from_a_field():
    for said in (
        "This bot trades on paper. An approved order goes to the sandbox.",
        'title="Trade on paper"',
        "  return call.paper ? 'Paper' : 'Live'",
        "<p>A paper bot</p>",
    ):
        assert ON_A_SCREEN.search(said), said
    for code in (
        "  paper: boolean",
        "checked={bot.paper}",
        "onChange={(paper) => onPatch({ paper })}",
        "paper: entry.paper === true,",
        "Pick<JournalCall, 'paper'>",
        "if (call.paper === null) return null",
    ):
        assert not ON_A_SCREEN.search(code), code
