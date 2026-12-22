"""TRINETRA's published readings, for the assistant (M17.3, A4).

Only what TRINETRA itself published to SUDARSHAN's letterbox and ``sudarshan-signals`` keeps:
nothing here reaches TRINETRA. Every reading is told under the sentence that says how old it is,
and an old or a lapsed one is never told as current. TRINETRA's own words are data.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudarshan.signals import contract as c
from sudarshan.signals import words as signal_words

from . import fmt, ring
from .answer import NotNow, reading
from .tools import now_ms, one_of, pick, today, tool

CHANGES = 25
WHY = 600


def _module(module: object) -> str:
    return c.module_name(str(module or ""))


def _levels(levels: Mapping[str, Any] | None) -> str | None:
    """``trigger 24,050.00, invalid below 23,900.00``: index points."""
    said = [
        f"{key} {fmt.money(value).removeprefix(fmt.RUPEE)}"
        for key, value in ((k, (levels or {}).get(k)) for k in c.LEVEL_KEYS)
        if fmt.money(value)
    ]
    return ", ".join(said) or None


def _why(row: Mapping[str, Any], lang: str) -> str | None:
    text, _, _ = signal_words.pick_why(row.get("why"), lang)
    return signal_words.cut(text, WHY)


def _confidence(value: object) -> str | None:
    return fmt.ratio(value) if not isinstance(value, str) else None


def _reading_row(row: Mapping[str, Any], lang: str, at: int, on) -> dict[str, Any]:
    known = [f"{i.get('name')}: {i.get('value')}" for i in (row.get("inputs") or [])[:8]]
    return {
        "index": row.get("instrument"),
        "reading": f"{_module(row.get('module'))}: {row.get('label')}",
        "leans": c.BIAS_WORDS.get(row.get("bias")),
        "for": c.HORIZON_WORDS.get(row.get("horizon")),
        "confidence": _confidence(row.get("confidence")),
        "trading days it has stood": fmt.quantity(row.get("sessions")),
        "since": fmt.when(row.get("since_ms"), on),
        "levels": _levels(row.get("levels")),
        "rests on": known,
        "why": _why(row, lang),
        "careful": " ".join(signal_words.card_words(row, bool(row.get("lapsed")), at)),
    }


@tool("TRINETRA: its readings now")
def trinetra_readings() -> dict[str, Any]:
    """TRINETRA's current published readings on NIFTY and BANKNIFTY: the market regime, the gap
    at the open and the swing readings, each with its confidence, levels and TRINETRA's own
    explanation. The first figure says how fresh they are.
    """
    on = today()
    state = ring.ask("signals", "state") or {}
    at = int(state.get("now_ms") or now_ms())
    lang = state.get("lang") if state.get("lang") in c.LANGS else c.DEFAULT_LANG
    rows = sorted(state.get("readings") or [], key=lambda r: bool(r.get("lapsed")))
    alerts = [
        f"{fmt.when(a.get('at_ms'), on)} {c.LEVEL_WORDS.get(a.get('level'), '')}: {a.get('title')}"
        for a in (state.get("alerts") or [])[:5]
    ]
    return reading(
        "TRINETRA's readings as it published them. They describe the market and are no advice.",
        now_ms=at,
        figures={"how fresh": (state.get("freshness") or {}).get("words"),
                 "its latest alerts": alerts},
        rows=[_reading_row(row, lang, at, on) for row in rows],
        hint="The TRINETRA page in SUDARSHAN has them all.",
        notes=[str(n.get("words")) for n in state.get("notes") or [] if n.get("words")],
    )  # fmt: skip


@tool("TRINETRA: what changed")
def trinetra_changes(index: str = "both", reading_of: str = "") -> dict[str, Any]:
    """The latest changes of TRINETRA's readings, newest first: from what to what, when, and why.

    Args:
        index: NIFTY, BANKNIFTY or both.
        reading_of: Only one kind of reading, such as regime, gap or swing. Left out, every kind.
    """
    on = today()
    which = one_of(index, {"both": None, "nifty": "NIFTY", "banknifty": "BANKNIFTY"}, "The index")
    module = None
    if str(reading_of or "").strip():
        module = pick(reading_of, c.KNOWN_MODULES,
                      lambda m: (m, m.replace("_", " "), c.MODULE_NAMES[m]))  # fmt: skip
        if module is None:
            names = ", ".join(
                f"{m.replace('_', ' ')} ({c.MODULE_NAMES[m]})" for m in c.KNOWN_MODULES
            )
            raise NotNow(f"TRINETRA's kinds of reading are: {names}.")
    page = ring.ask("signals", "timeline", {"module": module, "instrument": which,
                                            "limit": CHANGES}) or {}  # fmt: skip
    rows = [
        {
            "at": fmt.when(row.get("at_ms"), on),
            "index": row.get("instrument"),
            "what": f"{c.CHANGE_WORDS.get(row.get('kind'), 'Changed')}: {_module(row.get('module'))}",
            "from": row.get("from_label"),
            "to": row.get("to_label"),
            "leans": c.BIAS_WORDS.get(row.get("bias")),
            "confidence": _confidence(row.get("confidence")),
            "why": signal_words.cut(_why(row, c.DEFAULT_LANG), 300),
        }
        for row in page.get("changes") or []
    ]
    return reading(
        "Changes of TRINETRA's readings, newest first." + ("" if rows else " There are none yet."),
        now_ms=now_ms(),
        rows=rows,
        total=len(rows) + 1 if page.get("next_before") else len(rows),
        at_least=bool(page.get("next_before")),
        hint="The TRINETRA page in SUDARSHAN has the whole timeline.",
    )
