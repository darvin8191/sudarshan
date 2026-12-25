"""D25: what the page's own tests are given is what the server says.

``frontend/src/sudarshan/system/switches/state.answers.json`` holds the state the two routes' code
gives for four moments of a pretend server; the page's unit tests and its phone spec read it, so
they run on the real sentences and the real field names. Written again with::

    SUDARSHAN_WRITE_ANSWERS=1 uv run pytest sudarshan/switches/tests/test_switches_answers.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from switches_server import MARKET, Server

from sudarshan.switches import ask, catalogue, state
from sudarshan.switches.steps import INSTALL

REPO = Path(__file__).resolve().parents[3]
FILE = REPO / "frontend" / "src" / "sudarshan" / "system" / "switches" / "state.answers.json"
#: As a release ships them.
ENV = {
    "SUDARSHAN_RISK_GUARD": "sandbox",
    "SUDARSHAN_AUTOMATION": "sandbox",
    "SUDARSHAN_GTT_PROTECT": "sandbox",
}
IDENTS = [f"{n:032x}" for n in range(1, 9)]


def whole(server: Server) -> None:
    """A release that has every part of the list."""
    for part in {entry.part for entry in catalogue.FIXED.values() if entry.part}:
        (server.app / part).parent.mkdir(parents=True, exist_ok=True)
        (server.app / part).write_text("")


def said(server: Server) -> dict:
    page = state.page(server.seen(), ENV)
    return page | {"steps": [] if page["ready"] else [step._asdict() for step in INSTALL]}


def answers(folder: Path) -> dict[str, dict]:
    out = {}
    server = Server(folder / "new")
    server.release()
    whole(server)
    out["not_installed"] = said(server)

    server = Server(folder / "evening")
    server.install()
    whole(server)
    (server.etc / "signals.env").unlink()
    for ident, (switch, to) in zip(
        IDENTS, (("market_alerts", "on"), ("journal", "on"), ("tax", "on")), strict=False
    ):
        server.ask_for(switch, to, ident=ident)
    server.broken.add("screener")
    server.ask_for("screener", "on", ident=IDENTS[3])
    out["evening"] = said(server)

    ask.leave(server.seen(), "watchlists", "on")
    server.at_restart = lambda unit: out.update(changing=said(server))
    server.host.run()
    out["changing"]["change"]["id"] = IDENTS[4]

    server = Server(folder / "market", now=MARKET)
    server.install()
    whole(server)
    out["market"] = said(server)
    return out


def test_the_pages_fixture_is_what_the_server_says(tmp_path):
    for name in ("new", "evening", "market"):
        (tmp_path / name).mkdir()
    found = answers(tmp_path)
    assert [found[name]["ready"] for name in ("not_installed", "evening", "market")] == [
        False,
        True,
        True,
    ]
    assert found["market"]["market_until"] == "15:45" and found["changing"]["change"]
    text = json.dumps(found, indent=2, ensure_ascii=False) + "\n"
    if os.environ.get("SUDARSHAN_WRITE_ANSWERS"):
        FILE.write_text(text, encoding="utf-8")
    assert FILE.read_text(encoding="utf-8") == text, (
        "The page's fixture is not what the server says now: write it again (this file's head)."
    )
