"""The one shape of every answer SUDARSHAN gives an AI app (M17.3, A0).

    read_at   when the figures were read: "23 Dec 2026, 10:42:05 IST"
    about     one sentence: what this is, whose book, what period
    figures   label -> text, each with its unit
    rows      at most a chat's worth of lines, the most useful first
    more      "and 12 more. Ask for a shorter period to see them.", when rows were left out
    notes     what the owner should know of the whole answer

A service that is switched off, or does not answer, is an answer too: ``{"read_at", "available":
false, "words"}`` with one plain sentence the AI app can repeat, never a code and never an error
that sends the owner looking for a fault.

``fit`` keeps the whole within MAX_CHARS by leaving out rows from the end and counting them in
``more``. Figures and notes are never cut: each tool keeps them few. Pure.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from . import fmt

#: About 4,000 words of model text: a screenful of rows and room for the talk around it.
MAX_CHARS = 14_000
MAX_ROWS = 25


class NotNow(Exception):
    """The tool has no figures to give, and one sentence says why (a service switched off, a
    record that is not there, an argument it could not read)."""

    def __init__(self, words: str):
        super().__init__(words)
        self.words = words


def _known(values: Mapping[str, Any]) -> dict[str, Any]:
    """The entries that have something to say: what is not known is left out, never 0."""
    return {name: value for name, value in values.items() if value not in (None, "", [], {})}


def reading(
    about: str,
    *,
    now_ms: int,
    figures: Mapping[str, Any] | None = None,
    rows: Iterable[Mapping[str, Any]] | None = None,
    total: int | None = None,
    at_least: bool = False,
    hint: str = "",
    notes: Sequence[str | None] = (),
) -> dict[str, Any]:
    """An answer. ``total`` is how many rows there are in all (the rows given are all of them when
    it is left out), ``at_least`` says the service itself stopped counting there, and ``hint`` is
    the sentence that says how to see the rest."""
    said: dict[str, Any] = {"read_at": fmt.stamp(now_ms), "about": about}
    kept = _known(figures or {})
    if kept:
        said["figures"] = kept
    if rows is not None:
        listed = [_known(row) for row in rows]
        said["rows"] = listed
        said["_total"] = max(len(listed), total if total is not None else len(listed))
        said["_at_least"], said["_hint"] = at_least, hint
    words = [note for note in notes if note]
    if words:
        said["notes"] = words
    return said


#: Where a tool puts what the owner wrote himself, or a text that may repeat it.
OWN_WORDS = frozenset({"his note", "report"})
LEFT_OUT = (
    "The owner's own words are left out just now: SUDARSHAN could not read the family members' "
    "names, so it could not take them out. Try again in a minute."
)


def without_own_words(said: Mapping[str, Any]) -> dict[str, Any]:
    """The answer less what the owner wrote, with the sentence that says so if anything went."""
    kept, went = dict(said), False
    for part in ("figures", "rows"):
        held = said.get(part)
        for one in (held,) if isinstance(held, Mapping) else held or ():
            went = went or bool(OWN_WORDS & one.keys())
        if isinstance(held, Mapping):
            kept[part] = {k: v for k, v in held.items() if k not in OWN_WORDS}
        elif held:
            kept[part] = [{k: v for k, v in r.items() if k not in OWN_WORDS} for r in held]
    if went:
        kept["notes"] = [*said.get("notes", ()), LEFT_OUT]
    return kept


def not_now(words: str, *, now_ms: int) -> dict[str, Any]:
    return {"read_at": fmt.stamp(now_ms), "available": False, "words": words}


def more(hidden: int, at_least: bool, hint: str) -> str | None:
    if hidden <= 0:
        return None
    lead = f"and {'at least ' if at_least else ''}{fmt.quantity(hidden)} more."
    return f"{lead} {hint}".strip()


def _finished(said: Mapping[str, Any], rows: list | None) -> dict[str, Any]:
    done = {}
    for name, value in said.items():
        if name == "rows":
            done["rows"] = rows
            left = more(said["_total"] - len(rows or ()), said["_at_least"], said["_hint"])
            if left:
                done["more"] = left
        elif not name.startswith("_"):
            done[name] = value
    return done


def text(said: Mapping[str, Any], *, limit: int = MAX_CHARS, max_rows: int = MAX_ROWS) -> str:
    """The answer as the JSON text the tool returns, within ``limit`` characters."""

    def written(rows: list | None) -> str:
        return json.dumps(_finished(said, rows), ensure_ascii=False, default=str)

    if "rows" not in said:
        return written(None)
    rows = list(said["rows"])[:max_rows]
    whole = written(rows)
    while rows and len(whole) > limit:
        rows = rows[: min(len(rows) - 1, len(rows) * limit // len(whole))]
        whole = written(rows)
    return whole
