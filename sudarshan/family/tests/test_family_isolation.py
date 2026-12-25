"""The family process stays apart from what trades (v0.27.0): what it loads, what it may ask for,
and where it may connect. Each part added to the family view is held to these, so a new screen
cannot bring the owner's credentials, books or order code into the internet-facing process.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

FAMILY = Path(__file__).resolve().parents[1]
REPO = FAMILY.parents[1]
PUBLISHER = "sudarshan.family.publish"
#: The one part of OpenAlgo's ``database`` package the service uses: the engine family.db opens with.
ENGINE = ("database", "database.engine_factory")
#: Loaded in the family process, each of these would be a way to an order, the owner's books or
#: OpenAlgo's databases. ``publish`` is OpenAlgo's own half of the parts.
NEVER = ("database", "blueprints", "services", "broker", "restx_api", "sandbox", "extensions",
         "app", "sudarshan.books", "sudarshan.risk", "sudarshan.orders", PUBLISHER)  # fmt: skip


def modules() -> list[str]:
    """Every module of the family service itself: the publisher's half and the tests left out."""
    found = []
    for path in sorted(FAMILY.rglob("*.py")):
        relative = path.relative_to(FAMILY)
        if relative.parts[0] in ("tests", "publish") or path.name in ("__main__.py",):
            continue
        name = ".".join(("sudarshan", "family", *relative.with_suffix("").parts))
        found.append(name.removesuffix(".__init__"))
    return found


def is_under(name: str, tops: tuple[str, ...]) -> bool:
    return any(name == top or name.startswith(top + ".") for top in tops)


def test_the_family_process_loads_nothing_that_trades_or_holds_the_owners_records():
    """Every module of the service, imported in a process of its own: not one of ``NEVER`` is
    loaded by any of them, directly or through another."""
    script = (
        "import importlib, json, sys\n"
        f"for name in {modules()!r}:\n"
        "    importlib.import_module(name)\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    done = subprocess.run([sys.executable, "-c", script], cwd=REPO, capture_output=True, text=True,
                          timeout=120)  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    loaded = json.loads(done.stdout.strip().splitlines()[-1])
    assert "sudarshan.family.service" in loaded and "sudarshan.family.switches" in loaded
    assert not [name for name in loaded if is_under(name, NEVER) and name not in ENGINE]


def test_no_family_module_names_the_publishers_half():
    """The rule above, read from the source too: an import inside a function loads later."""
    for path in sorted(FAMILY.rglob("*.py")):
        relative = path.relative_to(FAMILY)
        if relative.parts[0] in ("tests", "publish"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = [f"{'.' * node.level}{node.module or ''}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            assert not [n for n in names if "publish" in n.split(".")], f"{relative}: {names}"


def constants(path: Path) -> set[str]:
    """The strings, numbers and names a module's code uses (its docstrings and comments are not
    code)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    documents = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body and isinstance(node.body[0], ast.Expr)
    }  # fmt: skip
    found = {str(node.value) for node in ast.walk(tree)
             if isinstance(node, ast.Constant) and id(node) not in documents}  # fmt: skip
    found |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return found | {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}


def test_the_service_names_no_other_port_and_no_other_secret():
    """A part that needs something new gets it from the publisher. ``check.py`` is left out: it
    names the ports the firewall must refuse, to try each."""
    ports = ("5582", "5584", "5588", "5555", "8765")  # alerts, screener, signals, OpenAlgo's bus
    secrets = ("SCREENER_API_INFO", "JOURNAL_API_INFO", "SIGNALS_API_INFO", "RISK_API_INFO",
               "BROKER_API_KEY", "BROKER_API_SECRET")  # fmt: skip
    for path in sorted(FAMILY.glob("*.py")):
        if path.name == "check.py":
            continue
        used = constants(path)
        assert not used & set(secrets), path.name
        assert not [text for text in used for port in ports if port in text], path.name


def test_the_check_above_finds_what_it_looks_for(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text(
        '"""5584 here is prose."""\nURL = "http://127.0.0.1:5584"\nx = SCREENER_API_INFO\n'
    )
    used = constants(probe)
    assert "http://127.0.0.1:5584" in used and "SCREENER_API_INFO" in used
    assert not any("prose" in text for text in used)
