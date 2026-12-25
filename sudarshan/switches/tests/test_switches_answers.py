"""D25: what the page's own tests are given is what the server says.

``frontend/src/sudarshan/system/switches/state.answers.json`` holds the state the two routes' code
gives for six moments of a pretend server; the page's unit tests and its phone spec read it, so
they run on the real sentences and the real field names. Written again with::

    SUDARSHAN_WRITE_ANSWERS=1 uv run pytest sudarshan/switches/tests/test_switches_answers.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from switches_server import MARKET, Server

from sudarshan.switches import ask, catalogue, state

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
    return state.page(server.seen(), ENV)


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
    server.watching = False
    out["stopped"] = said(server)

    server = Server(folder / "waits")
    server.install()
    whole(server)
    server.cut_off("feed_rest", "on", ident=IDENTS[5])
    server.now = MARKET + 24 * 3600
    server.host.run()
    out["waits"] = said(server)
    return out


def test_the_pages_fixture_is_what_the_server_says(tmp_path):
    for name in ("new", "evening", "market", "waits"):
        (tmp_path / name).mkdir()
    found = answers(tmp_path)
    assert {name for name, page in found.items() if not page["ready"]} == {
        "not_installed",
        "stopped",
    }
    assert found["stopped"]["installed"] and not found["not_installed"]["installed"]
    assert [one["id"] for one in found["waits"]["switches"] if one["waits"]] == ["feed_rest"]
    assert found["market"]["market_until"] == "15:45" and found["changing"]["change"]
    text = json.dumps(found, indent=2, ensure_ascii=False) + "\n"
    if os.environ.get("SUDARSHAN_WRITE_ANSWERS"):
        FILE.write_text(text, encoding="utf-8")
    assert FILE.read_text(encoding="utf-8") == text, (
        "The page's fixture is not what the server says now: write it again (this file's head)."
    )
