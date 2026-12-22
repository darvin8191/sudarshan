"""The phone's catalogue (frontend/src/sudarshan/screener/catalog.ts) names what catalog.py names.

The service checks every screen against catalog.py, so a builder that offers a name the checker does
not know sends the owner a refusal, and one that lacks a name hides something the service can do.
The two tables are written apart; this fails when their names differ.
"""

from __future__ import annotations

import re
from pathlib import Path

from sudarshan.screener import catalog as cat
from sudarshan.screener import types, universe

UI = Path(__file__).resolve().parents[3] / "frontend" / "src" / "sudarshan" / "screener"
TS = (UI / "catalog.ts").read_text(encoding="utf-8")
EDITOR = (UI / "ScreenEditor.tsx").read_text(encoding="utf-8")


def _block(name: str) -> str:
    """The text of one exported table, however the formatter has laid it out."""
    start = TS.index(f"export const {name}")
    return TS[start : TS.index("\n]\n", start)]


def _ids(block: str) -> list[str]:
    return re.findall(r"\bid: '([^']+)'", _block(block))


def _chunks(block: str) -> dict[str, str]:
    """Each entry's text by its id."""
    parts = re.split(r"(?=\bid: ')", _block(block))[1:]
    return {re.match(r"id: '([^']+)'", part).group(1): part for part in parts}


def test_fields_match():
    assert _ids("FIELDS: FieldInfo[]") == list(cat.FIELDS)


def test_indicators_match_with_their_parameters_and_outputs():
    assert _ids("INDICATORS: IndicatorInfo[]") == list(cat.IND)
    chunks = _chunks("INDICATORS: IndicatorInfo[]")
    for key, spec in cat.IND.items():
        assert re.findall(r"\bname: '([^']+)'", chunks[key]) == [p.name for p in spec.params], key
        outs = re.search(r"outs: \[([^\]]*)\]", chunks[key]).group(1)
        assert re.findall(r"'([^']+)'", outs) == list(spec.outs), key


def test_operators_and_options_match():
    assert _ids("OPERATORS: OperatorInfo[]") == list(cat.OPS)
    assert _ids("OPTIONS: OptionInfo[]") == list(cat.OPT)


def _said(name: str) -> str:
    """The text of one of the page's constants, whichever quotes the formatter chose."""
    return re.search(rf"const {name} =\s+(['\"])(.*?)\1\n", TS, re.S).group(2)


def test_the_greeks_say_the_same_on_the_phone():
    """M9.10: the meaning and the sign convention are the catalogue's, word for word."""
    names = ("DELTA", "GAMMA", "THETA", "VEGA", "UPSTOX", "AT_MONEY", "NEAR", "UNUSUAL")
    said = {name: _said(name) for name in names}
    chunks = _chunks("OPTIONS: OptionInfo[]")
    for key, spec in cat.OPT.items():
        assert f"label: '{spec.words}'" in chunks[key], key
        if not spec.about:
            assert "about:" not in chunks[key], key
            continue
        parts = re.search(r"about: ([A-Z_ +]+)", chunks[key]).group(1).split(" + ")
        assert "".join(said[part.strip()] for part in parts) == spec.about, key
        assert ("...OWN" if spec.row else "...AT_ATM") in chunks[key], key
        assert ("near: true" in chunks[key]) is spec.near, key
    minutes = re.search(r"OI_MINUTES = \[([^\]]*)\]", TS).group(1)
    assert tuple(int(n) for n in minutes.split(",")) == cat.OI_MINUTES
    assert f"NEAR_EACH = {cat.NEAR_EACH}\n" in TS


def test_events_and_the_kinds_of_corporate_action_match():
    """M9.13 (GA8.3): the builder offers each event the checker takes, with its own label."""
    assert _ids("EVENTS: EventInfo[]") == list(cat.EVENTS)
    chunks = _chunks("EVENTS: EventInfo[]")
    for key, spec in cat.EVENTS.items():
        assert f"label: '{spec.words}'" in chunks[key], key
        assert f"kinds: {'true' if spec.kinds else 'false'}" in chunks[key], key
    kinds = re.search(r"EVENT_KINDS: [^=]*= \[(.*?)\n\]", TS, re.S).group(1)
    assert re.findall(r"id: '([^']+)'", kinds) == list(cat.EVENT_KINDS)


def test_the_open_interest_figures_of_the_moment_say_the_same_on_the_phone():
    """M9.9: the readings with no window, their labels and what each means are the catalogue's."""
    now = {what: spec for what, spec in cat.OI.items() if not spec.windowed}
    assert _ids("OI_NOW: OiNowInfo[]") == list(now)
    for what, chunk in _chunks("OI_NOW: OiNowInfo[]").items():
        assert re.search(r"label: '(.*?)',\n", chunk).group(1) == now[what].words, what
        about = re.search(r"about:\s+([\"'])(.*?)\1,\n", chunk, re.S).group(2)
        assert about == now[what].about, what


def test_the_breadth_says_the_same_on_the_phone():
    """M9.9: the names, their labels and what each counts are the catalogue's."""
    assert _ids("BREADTH: BreadthInfo[]") == list(cat.BREADTH)
    parts = {name: _said(name) for name in ("SHARE", "BUILDUPS")}
    for key, chunk in _chunks("BREADTH: BreadthInfo[]").items():
        spec = cat.BREADTH[key]
        assert re.search(r"label: (['\"])(.*?)\1,\n", chunk).group(2) == spec.words, key
        about = re.search(r"about: `(.*?)`", chunk).group(1)
        for name, text in parts.items():
            about = about.replace("${" + name + "}", text)
        assert about == spec.about, key


def test_the_candle_sizes_and_the_checks_once_a_day_match():
    """M9.14: what "When it checks" offers is what the service runs."""
    sizes = re.search(r"RUN_TIMEFRAMES: MinuteFrame\[\] = \[([^\]]*)\]", TS).group(1)
    assert tuple(int(n) for n in sizes.split(",")) == cat.RUN_TFS == types.MINUTE_TFS
    assert "TIMEFRAMES: TimeFrame[] = [...RUN_TIMEFRAMES, 'D', 'W']" in TS
    chunk = re.search(r"export const ONCE_A_DAY.*? = \[(.*?)\n\]", TS, re.S).group(1)
    assert re.findall(r"id: '([^']+)'", chunk) == list(cat.RUN_ON[1:])


def test_states_lists_and_limits_match():
    patterns = re.search(r"PATTERNS = \[([^\]]*)\]", TS, re.S).group(1)
    assert re.findall(r"'([^']+)'", patterns) == list(cat.PATTERNS)
    states = re.search(r"BUILDUP_STATES = \[([^\]]*)\]", TS, re.S).group(1)
    assert re.findall(r"'([^']+)'", states) == list(cat.BUILDUP_STATES)
    lists = re.search(r"INDEX_LISTS: [^=]*= \[(.*?)\n\]", TS, re.S).group(1)
    assert re.findall(r"id: '([^']+)'", lists) == list(cat.INDEX_LISTS)
    # the editor's own choices (shown while the service's list loads or fails) are the lists that
    # ship, in the catalog's order: v0.21.0 phone review L2
    shipped = re.search(r"SHIPPED_LISTS: [^=]*= \[([^\]]*)\]", TS).group(1)
    files = {path.stem for path in universe.LISTS_DIR.glob("*.txt")}
    assert re.findall(r"'([^']+)'", shipped) == [k for k in cat.INDEX_LISTS if k in files]
    assert "INDEX_LISTS.filter((list) => SHIPPED_LISTS.includes(list.id))" in EDITOR
    for name, value in (
        ("MAX_CLAUSES", cat.MAX_CLAUSES),
        ("MAX_DEPTH", cat.MAX_DEPTH),
        ("MAX_INSTANCES", cat.MAX_INSTANCES),
        ("NAME_MAX", cat.NAME_MAX),
    ):
        assert re.search(rf"export const {name} = {value}\b", TS), name
