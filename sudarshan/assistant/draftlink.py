"""The link that opens a drafted screen on the Screener page (D35).

    https://<the app>/screener?new=1#draft=<text>

``<text>`` is the draft's JSON, compressed (zlib, whose checksum tells a copy with a wrong letter)
and written in the letters an address may hold. What stands after ``#`` stays in the browser: it is
in no request, so in no log of the server. The page reads it (``frontend/src/sudarshan/screener/
draftLink.ts``), has the screener's own compiler check it, and fills in the rule builder; nothing is
saved until the owner presses Save.

* **The address** is the server's own setting, by the helper of the button under a Telegram message
  (``sudarshan/alerts/app_link.py``): a phone must be able to open it, else there is no link.
* **Short**, because the AI app writes the link out letter by letter: what the screener fills in by
  itself is left out (``shortened``), and what is left checks to the very same screen.
* **The net under every answer** (``scrub.py``) hides addresses, and lets exactly this one through:
  the app's own address, this page, and a text that holds nothing the net would hide.

Pure but for the environment lookup.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import zlib
from collections.abc import Callable, Mapping
from typing import Any

from sudarshan.alerts import app_link
from sudarshan.screener import catalog as cat
from sudarshan.screener import spec
from sudarshan.screener.types import DAY, MARKET_OPEN, plain

PAGE = "/screener?new=1#draft="
#: No link is longer: a screen of 20 long conditions is about 2,000 letters.
MAX_LETTERS = 6_000
#: No draft is longer once it is unpacked (the page holds to the same).
MAX_BYTES = 32_000
_LINK = re.compile(r"https://[^\s\"'\\<>#]+#draft=[A-Za-z0-9_-]+")
#: Stands where a link was while the net passes over the rest: letters no answer holds.
_MARK = re.compile("\ue000(\\d+)\ue001")


# ---- the draft without what the screener fills in --------------------------------------------------
def shortened(stored: Mapping[str, Any]) -> dict[str, Any]:
    """The smallest form that checks to ``stored``; ``stored`` itself if leaving anything out would
    change the screen."""
    short = _short(stored)
    try:
        return short if spec.check(short) == stored else dict(stored)
    except spec.SpecError:
        return dict(stored)


def _short(stored: Mapping[str, Any]) -> dict[str, Any]:
    run = stored["run"]
    candle = run.get("tf", 1 if run["on"] == MARKET_OPEN else DAY)
    blank = spec.check({
        "name": "x", "universe": stored["universe"], "run": run, "target": None,
        "where": {"left": {"field": "close"}, "op": "gt", "right": {"num": "1"}},
    })  # fmt: skip
    out = {name: stored[name] for name in ("name", "universe", "run")}
    out["where"] = _node(stored["where"], candle)
    out["target"] = stored["target"]
    if stored["rank"] != blank["rank"]:
        out["rank"] = stored["rank"]
    alerts = {k: v for k, v in stored["alerts"].items() if v != blank["alerts"][k]}
    if alerts:
        out["alerts"] = alerts
    return out


def _node(node: Mapping[str, Any], candle: Any) -> dict[str, Any]:
    for kind in ("all", "any", "none"):
        if kind in node:
            return {kind: [_node(item, candle) for item in node[kind]]}
    if "not" in node:
        return {"not": _node(node["not"], candle)}
    out = {name: value for name, value in node.items() if name not in ("id", "on")}
    for side in ("left", "right"):
        if side in out:
            out[side] = _operand(out[side], candle)
    return out if node.get("on", True) else {**out, "on": False}


def _operand(value: Mapping[str, Any], candle: Any) -> dict[str, Any]:
    if "math" in value:
        return {**value, "args": [_operand(item, candle) for item in value["args"]]}
    out = dict(value)
    for name, usual in (("tf", candle), ("at", 0)):
        if out.get(name) == usual:
            del out[name]
    item = cat.IND.get(value.get("ind", ""))
    if item is not None:
        usual = {p.name: plain(p.default) if p.kind == "dec" else p.default for p in item.params}
        kept = {k: v for k, v in (out.pop("p", None) or {}).items() if v != usual.get(k)}
        out |= {"p": kept} if kept else {}
        if out.get("out") == item.default_out:
            del out["out"]
    return out


# ---- the letters --------------------------------------------------------------------------------------
def pack(draft: Mapping[str, Any]) -> str:
    text = json.dumps(draft, ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(zlib.compress(text.encode(), 9)).decode().rstrip("=")


def unpack(letters: str) -> str | None:
    """The draft's JSON text; None when the letters are none of ours, damaged, or too much."""
    try:
        raw = base64.b64decode(letters + "=" * (-len(letters) % 4), altchars=b"-_", validate=True)
        opened = zlib.decompressobj()
        text = opened.decompress(raw, MAX_BYTES)
        return text.decode() if opened.eof and not opened.unused_data else None
    except (binascii.Error, zlib.error, UnicodeDecodeError, ValueError):
        return None


def link(stored: Mapping[str, Any], env: Mapping[str, str] = os.environ) -> str:
    """The link that opens this checked screen as a draft; "" without an address a phone can open."""
    base = app_link.address(env)
    letters = pack(shortened(stored)) if base else ""
    return f"{base}{PAGE}{letters}" if letters and len(letters) <= MAX_LETTERS else ""


# ---- through the net -----------------------------------------------------------------------------------
def aside(text: str, env: Mapping[str, str], clean: Callable[[str], bool]) -> tuple[str, list[str]]:
    """``text`` with this app's own draft links put aside for the net to pass over the rest, and the
    links. One whose draft holds anything the net would hide (``clean`` says) stays where it is, and
    is hidden as any address."""
    start, links = f"{app_link.address(env)}{PAGE}", []
    text = _MARK.sub("", text)

    def one(found: re.Match[str]) -> str:
        whole = found[0]
        draft = unpack(whole[len(start) :]) if len(start) > len(PAGE) else None
        if draft is None or not whole.startswith(start) or not clean(draft):
            return whole
        links.append(whole)
        return f"\ue000{len(links) - 1}\ue001"

    return _LINK.sub(one, text), links


def back(text: str, links: list[str]) -> str:
    return _MARK.sub(lambda found: links[int(found[1])], text) if links else text


__all__ = [
    "MAX_BYTES",
    "MAX_LETTERS",
    "PAGE",
    "aside",
    "back",
    "link",
    "pack",
    "shortened",
    "unpack",
]
