"""A screen from a sentence, as a draft only (M17.3, D1, D35).

The AI app turns the owner's sentence into a screen; these two tools give it the words a screen can
be made of and check what it wrote with the screener's own compiler (``sudarshan/screener/spec.py``).
Nothing is sent to the screener, so nothing is saved, run or previewed: what comes back is the
screen's JSON, complete, the same screen in words, and a link that opens the Screener page with the
draft filled in (``draftlink.py``), where only the owner's Save keeps it. Without an address a phone
can open, the answer says how to paste the draft there. A screen that cannot be is refused with the
compiler's own sentence, which says what to put right. No service is asked for it and no file is
opened.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sudarshan.screener import catalog as cat
from sudarshan.screener import presets, spec
from sudarshan.screener.types import AFTER_CLOSE, DAY, MARKET_CLOSE, MARKET_OPEN, WEEK, plain

from . import draftlink, screenwords, scrub
from .answer import NotNow, reading
from .tools import now_ms, tool

#: More text than any screen of 20 conditions needs.
MAX_CHARS = 12_000
EXAMPLE = {
    "name": "Volume breakout",
    "universe": {"kind": "fno_stocks"},
    "run": {"on": "close", "tf": 15},
    "where": {"all": [
        {"left": {"field": "close"}, "op": "crosses_above",
         "right": {"ind": "highest", "p": {"length": 20, "source": "high"}, "at": {"ago": 1}}},
        {"left": {"field": "volume"}, "op": "gt", "right": {"math": "mul", "args": [
            {"ind": "sma", "p": {"length": 20, "source": "volume"}}, {"num": "2"}]}},
        {"left": {"ind": "rsi", "p": {"length": 14}}, "op": "between",
         "args": {"low": "50", "high": "75"}},
    ]},
}  # fmt: skip


#: The market's breadth, once the catalog has it (v0.26.0).
BREADTH = getattr(cat, "BREADTH", {})
#: A screen that checks once a day: when, for the app to choose by.
ONCE = {
    MARKET_OPEN: "at market open, on the day's first minute",
    MARKET_CLOSE: "at market close, on the finished day",
    AFTER_CLOSE: "at 16:05, on day and week candles only",
}
_WINDOWS = {
    "day": "since yesterday's close", "open": "since the open",
    "minutes": "the last n minutes: 15, 30 or 60", "candles": "the last n candles, takes tf",
}  # fmt: skip


def _setting(param: cat.Param) -> str:
    """``length 14 (2 to 200)``, ``source close (close, open, ...)``."""
    default = param.default if param.kind != "dec" else plain(param.default)
    if param.choices:
        return f"{param.name} {default} ({', '.join(str(c) for c in param.choices)})"
    low, high = (v if param.kind != "dec" else plain(v) for v in (param.low, param.high))
    return f"{param.name} {default} ({low} to {high})"


def _indicator(item: cat.IndSpec) -> str:
    text = item.label
    if item.params:
        text += f": p {', '.join(_setting(p) for p in item.params)}"
    if len(item.outs) > 1:
        text += f"; out {', '.join(item.outs)}"
    if item.tfs:
        text += "; day candles only" if item.tfs == (DAY,) else "; minute candles only"
    return text


def _figure(item: cat.OptSpec) -> str:
    """An option figure with what is particular to it: ``ATM delta (side CE or PE)``. The Greeks,
    the sides and the strikes near the money came in v0.26.0; a catalog without them says nothing."""
    particular = [
        "option strikes only: the row's own" if getattr(item, "row", False) else "",
        "side CE or PE" if getattr(item, "side", False) else "",
        "strikes 0 to 3 each side, window open or minutes" if getattr(item, "near", False) else "",
        "takes tf" if item.timed else "",
    ]
    text = ", ".join(part for part in particular if part)
    return f"{item.words} ({text})" if text else item.words


def _operator(item: cat.OpSpec) -> str:
    needs = "right" if item.arity == cat.BINARY else ""
    args = f"args {', '.join(item.args)}" if item.args else ""
    return f"{item.words} ({' and '.join(part for part in (needs, args) if part)})"


@tool("Screener: what a screen can be made of")
def screener_language() -> dict[str, Any]:
    """Everything a screen can say, for writing one from the owner's sentence: the fields,
    indicators with their settings, operators, places to look and an example. Read it before
    screener_draft.
    """
    figures = {
        "a screen": "name, universe, run, where; rank, target and alerts are optional",
        "universe": {
            **{kind: presets_words(kind) for kind in cat.UNIVERSES},
            "index_list ids": {k: v[0] for k, v in cat.INDEX_LISTS.items()},
        },
        "run": {
            '{"on": "close", "tf": n}': "at each candle close; n is "
            f"{', '.join(map(str, cat.RUN_TFS[:-1]))} or {cat.RUN_TFS[-1]} minutes",
            **{f'{{"on": "{name}"}}': ONCE[name] for name in cat.RUN_ON if name != "close"},
        },
        "where": '{"all": [...]}, {"any": [...]}, {"none": [...]} or {"not": ...} of conditions, '
        f"{cat.MAX_DEPTH} levels and {cat.MAX_CLAUSES} conditions at most",
        "a condition": '{"left": operand, "op": operator, "right": operand, "args": {...}}',
        "an operand": 'one of {"num": "60"}, {"field": ...}, {"ind": ..., "p": {...}, "out": ...}, '
        '{"oi": ..., "window": {"kind": ..., "n": ...}}, {"opt": ..., "underlying": "NIFTY", '
        '"BANKNIFTY" or "self"}, {"event": ...}, '
        + ('{"breadth": ...}, ' if BREADTH else "")
        + '{"math": "add", "sub", "mul" or "div", "args": [operand, operand]}',
        "candles": f'any field or indicator takes "tf": {", ".join(map(str, cat.RUN_TFS))}, "{DAY}" '
        f'or "{WEEK}" (left out: the run\'s own) and "at": {{"ago": 1}} for the candle before',
        "fields": {name: item.words for name, item in cat.FIELDS.items()},
        "indicators": {name: _indicator(item) for name, item in cat.IND.items()},
        "operators": {name: _operator(item) for name, item in cat.OPS.items()},
        "states for 'is'": {name: ", ".join(names) for name, names in cat.STATES.items()},
        "open interest": {
            "oi": ", ".join(cat.OI_WHATS),
            "window kind": {name: _WINDOWS.get(name, name) for name in cat.OI_WINDOWS},
        },
        "options": {name: _figure(item) for name, item in cat.OPT.items()},
        "breadth": {name: item.words for name, item in BREADTH.items()} or None,
        "events": {
            name: f"{item.words} (in {', '.join(sorted(item.universes))})"
            for name, item in cat.EVENTS.items()
        },
        "example": EXAMPLE,
    }
    return reading(
        "What a screen of SUDARSHAN's screener can be made of. Prices are typed in rupees, "
        "changes in percent.",
        now_ms=now_ms(),
        figures=figures,
    )


def presets_words(kind: str) -> str:
    """Where a universe looks, as the Screener page says it."""
    extra = {"options": {"underlying": "NIFTY"}, "index_list": {"id": "NIFTY50"},
             "watchlist": {"list_id": 1}}.get(kind, {})  # fmt: skip
    said = presets.where({"universe": {"kind": kind, **extra}, "run": {"on": "after_close"}})
    needs = f' (needs "{next(iter(extra))}")' if extra else ""
    return said.partition(" · ")[0].replace("NIFTY option", "NIFTY or BANKNIFTY option") + needs


@tool("Screener: draft a screen, nothing is saved")
def screener_draft(screen: str) -> dict[str, Any]:
    """Check a screen you wrote from the owner's sentence. It comes back complete, as JSON and in
    words, with a link that opens it in SUDARSHAN, or with the one thing to put right. Nothing is
    saved, run or switched on: read the words back to the owner and give him the link whole, every
    letter of it. It opens the Screener page with the draft filled in, and only his Save keeps it.

    Args:
        screen: The screen as JSON text. screener_language says what it can hold and gives an
            example.
    """
    now, fields = now_ms(), _parsed(screen)
    try:
        # a draft that names no list fills none: the screener's default would make one
        stored, plan = spec.build({"target": None, **fields})
    except spec.SpecError as exc:
        raise NotNow(f"Not a screen yet, at {exc.field}: {exc.message}") from None
    rank = (stored.get("rank") or {}).get("by")
    needs = ", ".join(f"{count} {cat.candles_of(tf)}" for tf, count in plan.need.items())
    link = _link(stored)
    return reading(
        f"A draft of a screen called {stored['name']}. Nothing was saved.",
        now_ms=now,
        figures={
            "conditions": screenwords.conditions(stored["where"]),
            "looks at": presets.where(stored),
            "ranked by": f"{screenwords.operand(rank)}, "
            f"{'highest' if stored['rank']['order'] == 'desc' else 'lowest'} first"
            if rank else None,
            "history it needs before it is ready": needs,
            "fills the list": (stored.get("target") or {}).get("create_name"),
            "alerts": "on" if stored["alerts"]["on"] else "off",
            "open it in SUDARSHAN": link or None,
            "json": stored,
        },
        notes=[OPENS if link else PASTES, SAVES],
    )  # fmt: skip


OPENS = "The link opens the Screener page with this draft filled in. Give it to the owner whole."
PASTES = (
    "To use it, the owner opens the Screener page in SUDARSHAN, presses New, then Paste a draft, and "
    "pastes the JSON. Give him the JSON whole."
)
SAVES = (
    "Nothing is saved until he presses Save there. Then it starts checking, as any new screen does."
)


def _link(stored: Mapping[str, Any]) -> str:
    """The draft's link; "" when there is no address to open, or when the net under every answer
    would hide it (a family member's name in the screen's own name)."""
    link = draftlink.link(stored)
    return link if link and scrub.clean(link, names=scrub.member_names().known) == link else ""


def _parsed(screen: object) -> dict[str, Any]:
    if isinstance(screen, str):
        if len(screen) > MAX_CHARS:
            raise NotNow("That is longer than any screen. Write it with fewer conditions.")
        try:
            screen = json.loads(screen)
        except ValueError:
            raise NotNow("The screen is not JSON. screener_language gives an example.") from None
    if not isinstance(screen, Mapping):
        raise NotNow("The screen is a JSON object. screener_language gives an example.")
    return dict(screen)
