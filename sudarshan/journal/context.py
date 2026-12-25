"""The market's regime at each trade's entry (J1, J2; M14.3, M14.4): TRINETRA's own reading, kept
with the trade.

sudarshan-signals keeps TRINETRA's timeline and answers, for a moment in the past, the readings that
were in effect then (``state_at``: only when a fresh document stood at that moment). Every five
minutes the ``context`` job asks it about the entry of each trade that has no row yet and keeps
what it says (``trade_context``): the index, the regime's state and label in TRINETRA's own words,
its bias and its confidence. Where no fresh document stood, or the regime had lapsed, the row says
**not known**; it is never filled with a later reading or a guess.

* **Which index.** A NIFTY or BANKNIFTY contract takes its own index's regime. Another share or
  contract on NSE or BSE takes NIFTY's, as the market's, and the sheet names it. A commodity or
  currency trade takes none.
* **Which trades.** Live and sandbox, each once, two minutes after its entry (the document of that
  moment may still be on its way). A trade opened before the journal has no entry here to ask
  about; one rebuilt from Upstox's history has a day and no time, so its regime is not known.
* **The switch.** With the TRINETRA view off (``SUDARSHAN_SIGNALS``) nothing is asked, and nothing of
  what was kept before is shown: no line on the sheet, no split in the analytics.

The split of the results by regime (``split``) says how many trades each group has and how many
have no reading, so a group of three trades is not read as a rule.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from typing import Any

from sudarshan.signals import contract as c

from .core import kinds, metrics, settle
from .core.pairing import CASH_EXCHANGES
from .signals_ro import SignalsUnavailable, reader_for
from .store import Scope, Tx

log = logging.getLogger("sudarshan.journal.signals")

OWNER = Scope.owner()
MODULE = "regime"
MARKET = "NIFTY"
#: The exchanges whose trades the share market's regime is about.
SHARE_MARKET = frozenset({*CASH_EXCHANGES, "NFO", "BFO"})
#: TRINETRA's document of an entry's moment may still be on its way for this long.
WAIT_MS = 2 * 60_000
EVERY_S = 300.0
#: Reads in one round; an old journal is asked about over several.
A_ROUND = 60


def switched_on(service: Any) -> bool:
    return bool(getattr(getattr(service, "settings", None), "signals", False))


def instrument_of(trip: Mapping[str, Any]) -> str | None:
    """The index whose regime a trade is set beside, or None for a market it says nothing of."""
    if str(trip["exchange"]).upper() not in SHARE_MARKET:
        return None
    contract = settle.contract_of(trip["symbol"])
    if contract is not None and contract.underlying in c.INSTRUMENTS:
        return contract.underlying
    return MARKET


def reading_of(answer: Mapping[str, Any], instrument: str) -> dict[str, Any]:
    """The regime of ``instrument`` in one ``state_at`` answer as it is kept; every column empty
    when no fresh reading was in effect."""
    empty = {"state": None, "label": None, "bias": None, "confidence": None}
    if not answer.get("fresh"):
        return empty
    for found in answer.get("readings") or []:
        if not isinstance(found, Mapping) or found.get("lapsed"):
            continue
        if found.get("module") != MODULE or found.get("instrument") != instrument:
            continue
        state = str(found.get("state") or "")[:60]
        if not state:
            return empty
        sure = found.get("confidence")
        return {
            "state": state,
            "label": str(found.get("label") or state)[:120],
            "bias": found.get("bias") if found.get("bias") in c.BIASES else "neutral",
            "confidence": f"{sure:.2f}" if isinstance(sure, int | float) else None,
        }
    return empty


async def fill(service: Any, now: int, most: int = A_ROUND) -> int:
    """Keep the regime at the entry of the trades that have no row yet, at most ``most`` of them;
    how many were kept. Stops at the first question that is not answered: the rest wait."""
    if not switched_on(service) or getattr(service, "store", None) is None:
        return 0
    store, loop = service.store, asyncio.get_running_loop()
    waiting = await loop.run_in_executor(
        None, lambda: store.read(OWNER, lambda tx: tx.trips_without_context(now - WAIT_MS, most))
    )
    if not waiting:
        return 0
    reader, kept = reader_for(service), []
    for trip in waiting:
        name, at = instrument_of(trip), int(trip["opened_ms"])
        answer: Mapping[str, Any] = {}
        if name is not None and not trip["timeless"]:
            try:
                answer = await reader.state_at(at)
            except SignalsUnavailable:
                break  # said once by the reader; asked again next time
            if answer.get("enabled") is False:
                break  # switched off at the other end: nothing is known, so nothing is kept
        kept.append((int(trip["id"]), {"at_ms": at, "instrument": name or "",
                                       **reading_of(answer, name or "")}))  # fmt: skip

    def write(tx: Tx) -> None:
        for trip_id, values in kept:
            if tx.get("round_trip", trip_id) is not None:  # paired away meanwhile
                tx.context_put(trip_id, values, now)

    if kept:
        await loop.run_in_executor(None, lambda: store.write(OWNER, write))
        log.info("TRINETRA's regime at entry kept for %d trades", len(kept))
    return len(kept)


def shown(service: Any, row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """A trade's context for its sheet (``TripContext``); None while the view is off, before it
    was read, and for a market it says nothing of."""
    if row is None or not row["instrument"] or not switched_on(service):
        return None
    return {
        "instrument": row["instrument"],
        "known": row["state"] is not None,
        "label": row["label"],
        "bias": row["bias"],
        "confidence": row["confidence"],
    }


def split(rows: Iterable[Mapping[str, Any]],
          contexts: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:  # fmt: skip
    """The results by the regime at entry (``RegimeSplit``): a group for each state TRINETRA gave,
    named by the newest label it had, the largest group first, and the trades with no reading
    counted apart."""
    groups: dict[str, list[Mapping[str, Any]]] = {}
    labels: dict[str, tuple[int, str]] = {}
    without = 0
    for trip in rows:
        found = contexts.get(int(trip["id"]))
        if found is None or found["state"] is None:
            without += 1
            continue
        state = found["state"]
        groups.setdefault(state, []).append(trip)
        labels[state] = max(labels.get(state, (0, "")), (int(found["at_ms"]), found["label"]))
    ordered = sorted(groups, key=lambda state: (-len(groups[state]), labels[state][1]))
    return {
        "rows": [{"name": labels[state][1], "metrics": metrics.compute(groups[state])}
                 for state in ordered],
        "without": without,
        "few": kinds.LIMITS["few_trades"],
    }  # fmt: skip


def register_jobs() -> None:
    from .service import job

    @job("context")
    async def context(service) -> None:
        while True:
            try:
                while await fill(service, service.clock()) >= A_ROUND:
                    pass  # an old journal, a round at a time
            except Exception:
                log.exception("the regime at entry could not be kept; it is tried again")
            await asyncio.sleep(EVERY_S)
