"""Which shares NIFTY 50 and NIFTY Bank hold, and what each weighs (D24), from typed files.

The shares are the lists the watchlists and the screener use (``typed_lists.load``: the server's
own copy in ``/etc/sudarshan/universes/`` wins over the release's). The weights are a file of the
same kind, typed by a person from what NSE's index company published, never fetched:

    # as of 2026-11-30
    # from NSE Indices, factsheet of NIFTY 50
    HDFCBANK 12.34

one share and its weight in per cent a line, the heaviest first; ten are enough, because the page
adds up the rest from the index's own move. ``NIFTY50-weights.txt`` and ``NIFTYBANK-weights.txt``
in the server's folder win over the release's (``sudarshan/market/weights/``), so a newer month can
be typed without waiting for a release. A file whose date is missing, or that holds a line that is
not a share and a weight, or whose weights pass 100 per cent, is not used at all: a wrong weight
would move a share's points without anything to show for it.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import NamedTuple

from sudarshan.watchlists.presets import typed_lists
from utils.logging import get_logger

logger = get_logger(__name__)

REPO_DIR = Path(__file__).resolve().parent / "weights"
MAX_BYTES = 20_000
_LINE = re.compile(r"([A-Z0-9][A-Z0-9&_-]*)\s+(\d{1,2}(?:\.\d{1,4})?)")
_AS_OF = re.compile(r"#\s*as\s+of\s+(\d{4}-\d{2}-\d{2})\s*", re.IGNORECASE)
_FROM = re.compile(r"#\s*from\s+(\S.*?)\s*", re.IGNORECASE)


class Index(NamedTuple):
    label: str
    list_id: str
    weights_file: str


INDICES = {
    "NIFTY": Index("NIFTY 50", "nifty50", "NIFTY50-weights.txt"),
    "BANKNIFTY": Index("NIFTY BANK", "niftybank", "NIFTYBANK-weights.txt"),
}
_SPECS = {spec.id: spec for spec in typed_lists.SPECS}
#: The files already logged as unusable, each once.
_logged: set[str] = set()


class Weights(NamedTuple):
    as_of: str
    source: str | None
    rows: tuple[tuple[str, float], ...]


def parse(text: str) -> Weights:
    """The typed weights, heaviest first. ``ValueError`` names what is wrong with the file."""
    as_of = source = None
    rows: dict[str, float] = {}
    for number, raw in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if (found := _AS_OF.fullmatch(line)) and as_of is None:
                as_of = date.fromisoformat(found.group(1)).isoformat()
            elif (found := _FROM.fullmatch(line)) and source is None:
                source = found.group(1)
            continue
        found = _LINE.fullmatch(line.split("#", 1)[0].strip())
        if found is None or found.group(1) in rows or float(found.group(2)) <= 0:
            raise ValueError(f"line {number} is not one share and its weight")
        rows[found.group(1)] = float(found.group(2))
    if as_of is None:
        raise ValueError("no line says which day the weights are of")
    if not rows or sum(rows.values()) > 100.5:  # rounding can take a whole index a little past
        raise ValueError("the weights are missing or pass 100 per cent")
    return Weights(as_of, source, tuple(sorted(rows.items(), key=lambda row: -row[1])))


def _weights(file: str) -> Weights | None:
    for folder in (typed_lists.server_dir(), REPO_DIR):
        path = folder / file
        try:
            if path.stat().st_size > MAX_BYTES:
                raise ValueError("the file is too large")
            got = parse(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError) as exc:
            if str(path) not in _logged:
                _logged.add(str(path))
                logger.warning("Market: the typed weights in %s are not used: %s", path, exc)
            continue
        _logged.discard(str(path))
        return got
    return None


def of(name: str) -> dict | None:
    """The index's shares with the date of the list, and the weights of those among them with
    theirs. None when the list itself cannot be read."""
    index = INDICES[name]
    loaded = typed_lists.load(_SPECS[index.list_id])
    if loaded is None or not loaded.typed.symbols:
        return None
    shares = loaded.typed.symbols
    weights = _weights(index.weights_file)
    held = set(shares)
    return {
        "name": name,
        "label": index.label,
        "shares": list(shares),
        "shares_as_of": loaded.typed.as_of,
        "weights": [{"symbol": s, "weight": w} for s, w in weights.rows if s in held]
        if weights else [],
        "weights_as_of": weights.as_of if weights else None,
        "weights_from": weights.source if weights else None,
    }  # fmt: skip
