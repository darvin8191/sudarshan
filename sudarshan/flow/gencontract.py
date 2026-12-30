"""Writes ``frontend/src/sudarshan/flow/contract.json`` from ``contract.py`` (D17).

``python -m sudarshan.flow.gencontract`` writes the file; ``--check`` writes nothing and exits 1 when the
file on disk differs from what the contract makes, which a test also asserts. The page reads its
names, limits, routes and sentences from it, so the two never say different things.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sudarshan.flow import contract as c

TARGET = (
    Path(__file__).resolve().parents[2] / "frontend/src/sudarshan/flow/contract.json"
)  # fmt: skip


def text() -> str:
    page = {
        "about": "Written by python -m sudarshan.flow.gencontract from sudarshan/flow/contract.py. "
        "Do not edit by hand.",
        "api": c.API_PREFIX,
        "event": c.EVENT_UPDATE,
        "join": c.JOIN_EVENT,
        "near": list(c.NEAR),
        "maxAdded": c.MAX_ADDED,
        "keepDays": c.KEEP_DAYS,
        "leaseS": c.LEASE_S,
        "states": list(c.STATES),
        "gapWhys": list(c.GAP_WHYS),
        "ops": {op.name: {"method": op.method, "route": op.route, "cls": op.cls} for op in c.OPS},
        "errorStatus": c.ERROR_STATUS,
        "words": c.WORDS,
    }
    return json.dumps(page, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    check = "--check" in (sys.argv[1:] if argv is None else argv)
    made, had = text(), TARGET.read_text(encoding="utf-8") if TARGET.exists() else None
    if check:
        return 0 if made == had else 1
    TARGET.write_text(made, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
