"""The NIFTY lists the owner gave (NIFTY 100, 200 and 500), as the screener keeps them (M9.2 D4).

    screener.db    the truth: one row of ``meta`` a list (its symbols, the day it is of, when it
                   was kept), so the nightly backup has it and no table was added for three rows
    memory         what the universes and the page read (``Lists``)
    a typed file   ``<state folder>/universes/NIFTY500.txt``, "# as of" and one symbol a line: what
                   the watchlist's built-in lists read (``watchlists/presets/typed_lists.py``).
                   Written from the store, and again at start when it differs

Every symbol of the file is kept, the ones the contract list does not have too: a share that is
renamed or listed again is found on the day the contract list has it (``universe.index_list`` says
which are missing, each morning).
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

from . import listfile, universe
from .contract import GIVEN_LISTS, LIST_OLD_DAYS
from .store import OWNER, StoreError

log = logging.getLogger("sudarshan.screener")

FOLDER = "universes"
META = "nifty_list:"


class Kept(NamedTuple):
    id: str
    as_of: date
    symbols: tuple[str, ...]
    kept_at: int

    def days_old(self, today: date) -> int:
        return (today - self.as_of).days

    def old(self, today: date) -> bool:
        return self.days_old(today) > LIST_OLD_DAYS


def stored(kept: Kept) -> str:
    return json.dumps(
        {"as_of": kept.as_of.isoformat(), "symbols": list(kept.symbols), "kept_at": kept.kept_at},
        separators=(",", ":"),
    )


def unstored(list_id: str, text: str | None) -> Kept | None:
    """What the store holds, held to the file's rules again; None when there is none, or it cannot
    be read (said in the journal: the list is then to be given again)."""
    if text is None:
        return None
    try:
        row = json.loads(text)
        symbols = listfile.checked(row["symbols"], list_id)
        return Kept(list_id, date.fromisoformat(row["as_of"]), symbols, int(row["kept_at"]))
    except (ValueError, KeyError, TypeError):
        log.error("the kept %s list could not be read; give its file again", list_id)
        return None


def typed(kept: Kept) -> str:
    """The typed file of the watchlist's built-in lists."""
    name = GIVEN_LISTS[kept.id][0]
    head = f"# {name}, given on the Screener page. Written by the screener.\n# as of {kept.as_of}\n"
    return head + "".join(f"{symbol}\n" for symbol in kept.symbols)


class Lists:
    """The lists a screen can look at: those of the release, and those the owner gave."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder
        self.kept: dict[str, Kept] = {}

    def load(self, store: Any) -> None:
        try:
            rows = store.read(OWNER, lambda tx: {k: tx.meta_get(META + k) for k in GIVEN_LISTS})
        except StoreError:
            log.exception("the NIFTY lists could not be read from the store")
            return
        found = {k: unstored(k, text) for k, text in rows.items()}
        self.kept = {k: kept for k, kept in found.items() if kept is not None}
        for kept in self.kept.values():
            self._write(kept)

    async def keep(self, store: Any, kept: Kept) -> None:
        """Kept in the store first: nothing is believed kept that the store did not take."""
        text = stored(kept)
        await store.awrite(OWNER, lambda tx: tx.meta_set(META + kept.id, text, kept.kept_at))
        self.kept = {**self.kept, kept.id: kept}
        self._write(kept)
        log.info("the %s list of %s is kept: %d shares", kept.id, kept.as_of, len(kept.symbols))

    def _write(self, kept: Kept) -> None:
        if self.folder is None:
            return
        path, text = self.folder / f"{kept.id}.txt", typed(kept)
        try:
            if path.is_file() and path.read_text(encoding="utf-8") == text:
                return
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_text(text, encoding="utf-8")
            os.replace(part, path)
        except (OSError, ValueError):
            log.exception("the watchlist's copy of the %s list could not be written", kept.id)

    def there(self) -> frozenset[str]:
        return universe.shipped_lists() | frozenset(self.kept)

    def kept_names(self, list_id: str) -> Sequence[str] | None:
        """The symbols the owner gave for the list; None: the release's file is read, if any."""
        kept = self.kept.get(list_id)
        return kept.symbols if kept is not None else None

    def status(self) -> dict[str, Any]:
        """/health: the lists given, their day and how many shares each holds."""
        return {
            k: {"as_of": kept.as_of.isoformat(), "shares": len(kept.symbols)}
            for k, kept in sorted(self.kept.items())
        }


NONE_GIVEN = Lists()


def of(ctx: Any) -> Lists:
    """The service's lists; those of the release alone where there is no service (a test, a
    replay)."""
    found = (getattr(ctx, "parts", None) or {}).get("lists")
    return found if found is not None else NONE_GIVEN


__all__ = ["Kept", "Lists", "of", "stored", "typed", "unstored"]
