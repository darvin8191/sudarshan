"""A share whose ISIN changed in a split joins its old purchases at Upstox (v0.26.0; M7.36, M7.26).

A split gives a company's shares a new face value and, with it, a new ISIN. Upstox's trade
history keeps the purchases under the old one and lists every later sale under the new one, so
without more the old share's tax lots stay open for ever and a sale of the new one has no
purchase. Here the two become one share, by the owner's word:

* **Offered, never assumed.** ``offers`` names a pair only where a split Upstox lists explains it
  and the records agree: the same company and kind of security (the first ``SAME`` characters of
  an ISIN), the old one last traded before the ex-date and no longer held, the new one neither
  held, traded nor entered before it, and the units credited under the new one those that a reading
  of the split (and of a bonus given with it) makes of what was held under the old one the day
  before. Anything less is not offered.
* **Confirmed by the owner.** ``decide`` keeps his answer (``isin_join``): "joined", or "left" for
  two shares that are not the same. It can be changed. Joining confirms the split for the Upstox
  account as well when he has not decided it yet, in the reading the units prove.
* **Never without its split.** A joined pair counts only while the split stands applied: old
  purchases beside new sales with no split between them would give every sale a wrong cost.
* **The Upstox account only.** A custom tab's entries hang on the asset, and the asset follows
  the exchange's own list to the new ISIN (``resolver.reresolve``), so a tab needs no answer.
  The asset, where the owner has one, gets the old ISIN as its alias here too, so that an old
  file still finds it.

``read`` is what the readers of the Upstox account use (the tax adapter, the lot check, the
performance view): a purchase, a sale or a holding under the old ISIN before the split's day is
the new one's. ``same`` is for telling one corporate action from two, when Upstox lists it under
both ISINs.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sudarshan.tax.classify import is_equity_share

from . import corpactions
from .core import corpactions as core
from .core.days import add_days
from .core.kinds import QTY_SCALE
from .core.words import date as day_words
from .core.words import quantity
from .store import Invalid, Refused, Tx

TABLE = "isin_join"
STATES = ("joined", "left")
#: The country, the company and the kind of security; the two digits after them count a company's
#: issues of one kind, and a split takes the next one.
SAME = 9
#: The new units reach the account within days of the split, so this many closing records from its
#: ex-date on (and the last one there is) say what was credited.
RECORDS = 15
SAY = {
    "ask": "The request was incomplete. Reload the page.",
    "gone": (
        "SUDARSHAN can no longer show that these two are the same share, so nothing was joined. "
        "Reload the page to see what it finds now."
    ),
    "suspended": (
        "The split is left out of your lots, so the two are not counted together. Change that "
        "under Confirmed in the Calendar."
    ),
}


class Joined:
    """The joined shares that count now: each old ISIN with the one that took its place and the
    first day of the new one (the split's ex-date)."""

    def __init__(self, steps: Iterable[tuple[str, str, int]] = ()):
        self._next = {old: (new, day) for old, new, day in steps}
        self._from = dict(self._next.values())

    def __bool__(self) -> bool:
        return bool(self._next)

    def __iter__(self):
        """Every step as ``(old, new, day)``."""
        return iter([(old, new, day) for old, (new, day) in self._next.items()])

    def name(self, isin: Any) -> Any:
        """The ISIN a share goes by now, whichever of its ISINs is given."""
        seen = {isin}
        while (step := self._next.get(isin)) is not None and step[0] not in seen:
            isin = step[0]
            seen.add(isin)
        return isin

    def on(self, isin: Any, day: int) -> Any:
        """The ISIN that what was held or traded under ``isin`` on ``day`` counts under now. From
        the split's day on, units still under the old ISIN are left there: they are the old
        units, and nothing adds them to the new ones."""
        seen = {isin}
        while (step := self._next.get(isin)) is not None and day < step[1]:
            isin = step[0]
            if isin in seen:
                break
            seen.add(isin)
        return isin

    def had(self, isin: str, day: int) -> bool:
        """Whether the share went by ``isin`` on ``day`` (True for a share of no join)."""
        step = self._next.get(isin)
        return not (step is not None and day >= step[1] or day < self._from.get(isin, 0))


NONE = Joined()


def same(tx: Tx) -> dict[str, str]:
    """Each joined old ISIN with the one its share goes by now, for ``core.corpactions.groups``:
    a split Upstox lists under both is one event, whatever the owner decided on it."""
    rows = tx.rows(TABLE, state="joined")
    if not rows:
        return {}
    every = Joined((row["old_isin"], row["new_isin"], 0) for row in rows)
    return {row["old_isin"]: every.name(row["old_isin"]) for row in rows}


def _splits(tx: Tx, rows: list[dict], decided: Mapping[int, list[dict]] | None = None) -> dict:
    """Each row's split as ``{row id: (event as listed now, the owner's decision or None)}``; a
    row whose event is not there is left out."""
    if not rows:
        return {}
    decided = corpactions.decisions(tx) if decided is None else decided
    found = {}
    groups = core.groups(tx.ca_events(gone=True), same(tx))
    for row in rows:
        group = next((g for g in groups if any(e["id"] == row["event_id"] for e in g)), None)
        if group is not None:
            live = [event for event in group if event["gone_at"] is None]
            made_on = next(e for e in group if e["id"] == row["event_id"])
            standing = corpactions.standing(group, decided, corpactions.UPSTOX_SCOPE)
            found[row["id"]] = (live[-1] if live else made_on, standing)
    return found


def _stands(found: tuple | None) -> bool:
    return found is not None and found[1] is not None and found[1]["state"] == "applied"


def read(tx: Tx) -> Joined:
    """The joins that count: the owner's "joined", while the split that explains it is applied."""
    rows = tx.rows(TABLE, state="joined")
    if not rows:
        return NONE
    splits = _splits(tx, rows)
    return Joined(
        (row["old_isin"], row["new_isin"], splits[row["id"]][0]["ex_day"])
        for row in rows
        if _stands(splits.get(row["id"]))
    )


def paper_notes(joined: Joined, sales: Iterable[Mapping[str, Any]], names: Mapping) -> list[str]:
    """What a tax paper says of a joined share it lists a sale of from before the split: the paper
    puts all its sales under the new ISIN, while Upstox's own report has that one under the old.
    ``sales`` are the paper's rows (``isin``, ``sale_day``)."""
    rows, out = list(sales), []
    for old, new, day in joined:
        now = joined.name(new)
        if any(row["isin"] == now and row["sale_day"] < day for row in rows):
            out.append(
                f"{names.get(now) or 'A share'} had the ISIN {old} until its split of "
                f"{day_words(day)} and has {new} since. This paper lists all its sales under "
                f"{now}; in Upstox's own report the sales before that day are under {old}."
            )
    return out


def alike(old: Any, new: Any) -> bool:
    """Whether two ISINs are one company's equity share, one issue after another."""
    return is_equity_share(old) and is_equity_share(new) and old != new and old[:SAME] == new[:SAME]


# ---- what is offered ---------------------------------------------------------------------------
class _Records:
    """The closing records of the Upstox account, each read once."""

    def __init__(self, tx: Tx, today: int):
        self.tx, self.today = tx, today
        self.days = corpactions.holdings_days(tx)
        self._held: dict[int, dict[str, int]] = {}

    def held(self, day: int) -> dict[str, int]:
        if day not in self._held:
            self._held[day] = corpactions.record_of(self.tx, day)
        return self._held[day]

    def since(self, ex_day: int) -> list[int]:
        """The records that say what a split credited, oldest first (``RECORDS``)."""
        after = [day for day in self.days if day >= ex_day]
        return after if len(after) <= RECORDS else [*after[:RECORDS], after[-1]]


def _credited(records: _Records, moves: list[tuple[int, int]], new: str, ex_day: int):
    """The units that reached the account under ``new`` other than by its trades, as each closing
    record from the ex-date on shows them: ``(day, units)``, without the days that show none."""
    for day in records.since(ex_day):
        net = sum(units for at, units in moves if ex_day <= at <= day)
        if (units := records.held(day).get(new, 0) - net) > 0:
            yield day, units


def _pair(records: _Records, lots: Any, event: dict[str, Any]) -> tuple[str, str, int] | None:
    """The one old and the one new ISIN an ex-date may lie between, with the units held under the
    old one the day before; None when the records name none, or more than one."""
    ex_day, company, after = event["ex_day"], event["isin"][:SAME], records.since(event["ex_day"])
    if not after or not is_equity_share(event["isin"]):
        return None  # no closing record since the split: nothing can say what became of it
    now, seen = records.held(after[-1]), lots.mine()
    if not any(isin[:SAME] == company for isin in {*seen, *now}):
        return None  # a share of a watchlist, say: never one of this account
    eve_day, eve_of = core.eve_record(records.days, ex_day, records.today), add_days(ex_day, -1)
    eve = {} if eve_day is None else records.held(eve_day)
    seen = seen.union(eve, *(records.held(day) for day in after))
    old, new = [], []
    for isin in sorted(seen):
        if isin[:SAME] != company or not is_equity_share(isin):
            continue
        traded, in_lots = [day for day, _ in lots.moves(isin)], lots.qty(isin, eve_of) or 0
        before = in_lots if eve_day is None else eve.get(isin, 0)
        if before > 0 and not now.get(isin) and all(day < ex_day for day in traded):
            old.append((isin, before))
        elif before == in_lots == 0 and all(day >= ex_day for day in traded):
            new.append(isin)
    return (old[0][0], new[0], old[0][1]) if len(old) == len(new) == 1 else None


def _became(before: int, way: tuple[int, int], bonuses: list[tuple[int, list]], day: int):
    """Every quantity ``before`` could be at the close of ``day``: the split read as ``way``, then
    each bonus since its ex-date in each of its readings, credited by then or not yet; whole
    shares, or with the part of a share the company pays in cash."""
    found = {core.effect("split", before, *way)["after_qty_u"]}
    for ex_day, ways in bonuses:
        if ex_day <= day and ways:
            found |= {core.effect("bonus", u, *w)["after_qty_u"] for u in found for w in ways}
    return found | {units // QTY_SCALE * QTY_SCALE for units in found}


def offers(tx: Tx, today: int, lots: Any) -> list[dict[str, Any]]:
    """The pairs of ISINs a split explains (the module's first point), whether or not the owner
    has answered already: ``old_isin``, ``new_isin``, the split, the reading that the units prove,
    the units before and after, and whether he has confirmed the split already (``decided``).
    ``lots`` is ``lotcheck.TaxLots``; while the running year's share trades are not read in full
    nothing is offered, since nothing can be proved."""
    if not lots.ready:
        return []
    records, decided = _Records(tx, today), corpactions.decisions(tx)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    #: The events Upstox lists now, each with what the owner decided on it and its readings: the
    #: one he applied, else both ways. One he left out of his lots is no event here.
    events = []
    for group in core.groups(tx.ca_events(to_day=today, gone=True), same(tx)):
        live = [event for event in group if event["gone_at"] is None]
        made = corpactions.standing(group, decided, corpactions.UPSTOX_SCOPE)
        if live and (made is None or made["state"] == "applied"):
            event = live[-1]
            ways = core.readings(event["kind"], event["ratio_num"], event["ratio_den"])
            ways = [(made["ratio_num"], made["ratio_den"])] if made else ways
            events.append((event, made, ways))
    for event, made, ways in events:
        if event["kind"] != "split":
            continue
        found = _pair(records, lots, event)
        if found is None:
            continue
        old, new, before = found
        credited = list(_credited(records, lots.moves(new), new, event["ex_day"]))
        # Listed under both ISINs, a bonus is given once: one for each of its ex-dates.
        bonuses = {e["ex_day"]: (e["ex_day"], w) for e, _, w in events
                   if e["kind"] == "bonus" and e["isin"] in (old, new)
                   and e["ex_day"] >= event["ex_day"]}  # fmt: skip
        given = [bonuses[day] for day in sorted(bonuses)]
        for num, den in ways:
            units = next((u for day, u in credited
                          if u in _became(before, (num, den), given, day)), None)  # fmt: skip
            if units and (made is not None or (old, new) not in out):
                # Listed under both ISINs it is still one pair: the wording he decided, if any.
                out[(old, new)] = {
                    "event_id": event["id"], "old_isin": old, "new_isin": new,
                    "ex_day": event["ex_day"], "ratio_num": num, "ratio_den": den,
                    "old_qty_u": before, "new_qty_u": units, "decided": made is not None,
                }  # fmt: skip
            if units:
                break
    return list(out.values())


def _label(names: Mapping[str, str], old: str, new: str) -> str | None:
    return names.get(new) or names.get(old)


def offer_words(offer: Mapping[str, Any], name: str | None) -> str:
    also = "" if offer["decided"] else " Joining confirms the split too."
    return (
        f"{name or 'This share'} has a new ISIN since its split of {day_words(offer['ex_day'])}. "
        f"The {quantity(offer['old_qty_u'])} you held under the old one became "
        f"{quantity(offer['new_qty_u'])} under the new one. Join them, and what you paid before "
        f"the split counts for the shares you hold and sell now.{also}"
    )


def _kept_words(row: Mapping[str, Any], found: tuple | None) -> str:
    if row["state"] == "left":
        return "You said these are two different shares, so they are counted apart."
    if not _stands(found):
        return SAY["suspended"]
    return (
        f"Joined: what you bought under the old ISIN before {day_words(found[0]['ex_day'])} counts "
        "for the new one."
    )


def listing(tx: Tx, offered: list[dict[str, Any]], names: Mapping[str, str]) -> list[dict]:
    """``CaJoin`` rows (types.ts): what waits for the owner's answer (``offered``), then what he
    answered, newest first, each with its words and the version it is changed from."""
    rows = tx.rows(TABLE)
    answered = {row["old_isin"] for row in rows}
    out = [
        {**{key: value for key, value in offer.items() if key != "decided"},
         "state": "offered", "version": None,
         "name": (name := _label(names, offer["old_isin"], offer["new_isin"])),
         "words": offer_words(offer, name)}
        for offer in offered
        if offer["old_isin"] not in answered
    ]  # fmt: skip
    splits = _splits(tx, rows)
    for row in reversed(rows):
        found = splits.get(row["id"])
        out.append({
            "event_id": row["event_id"], "old_isin": row["old_isin"], "new_isin": row["new_isin"],
            "ex_day": found[0]["ex_day"] if found else None, "ratio_num": None, "ratio_den": None,
            "old_qty_u": None, "new_qty_u": None, "state": row["state"], "version": row["version"],
            "name": _label(names, row["old_isin"], row["new_isin"]),
            "words": _kept_words(row, found),
        })  # fmt: skip
    return out


# ---- the owner's answer ------------------------------------------------------------------------
def _put_alias(tx: Tx, old: str, new: str, now: int) -> bool:
    """The old ISIN as an alias of the owner's asset for the share, where he has one and neither
    another asset nor another alias holds it. Whether it was put."""
    assets = tx.rows("asset", kind="listed")
    asset = next((a for a in assets if a["isin"] == new), None)
    if asset is None or any(a["isin"] == old for a in assets) or tx.find_alias("isin", old):
        return False
    tx.add_alias(asset["id"], "isin", old, now)
    return True


def _drop_alias(tx: Tx, old: str) -> None:
    alias = tx.find_alias("isin", old)
    if alias is not None:
        tx.remove("asset_alias", alias["id"])


def decide(tx: Tx, event_id: int, args: Mapping[str, Any], today: int, now: int, lots: Any) -> dict:
    """``ca_join``: the owner's answer on one pair. "joined" is taken only while the pair is still
    one ``offers`` finds; the split is confirmed with it when he had not decided it. "left" keeps
    the two apart and takes the alias off again. An answer is changed from its version only."""
    old, new, state = args.get("old_isin"), args.get("new_isin"), args.get("state")
    if not alike(old, new) or state not in STATES:
        raise Invalid(SAY["ask"])
    request_id = args.get("request_id") if isinstance(args.get("request_id"), str) else None
    if request_id and (again := tx.by_request(TABLE, request_id)) is not None:
        if again["state"] == state:
            return again
    have = next(iter(tx.rows(TABLE, old_isin=old)), None)
    if have is not None and (have["new_isin"], have["state"]) == (new, state):
        return have  # said already: nothing is written
    offer = next(
        (o for o in offers(tx, today, lots) if (o["old_isin"], o["new_isin"]) == (old, new)), None
    )
    values = {"new_isin": new, "state": state, "aliased": False}
    if state == "left":
        if have is None and offer is None:
            raise Refused(SAY["gone"], reason="no_offer")
        values["event_id"] = have["event_id"] if have else offer["event_id"]
        if have is not None and have["aliased"]:
            _drop_alias(tx, old)
    else:
        if offer is None or offer["event_id"] != event_id:
            raise Refused(SAY["gone"], reason="no_offer")
        values["event_id"] = event_id
        _confirm_split(tx, offer, today, now)
        values["aliased"] = _put_alias(tx, old, new, now)
    if have is not None:
        return tx.change(TABLE, have["id"], args.get("version"), values, now)
    return tx.insert(TABLE, {**values, "old_isin": old}, now, request_id)


def _confirm_split(tx: Tx, offer: Mapping[str, Any], today: int, now: int) -> None:
    """Apply the offer's split for the Upstox account in the reading its units prove, unless the
    owner has applied it already."""
    group = next(
        g for g in core.groups(tx.ca_events(gone=True), same(tx))
        if any(e["id"] == offer["event_id"] for e in g)
    )  # fmt: skip
    if corpactions.standing(group, corpactions.decisions(tx), corpactions.UPSTOX_SCOPE) is None:
        way = {"ratio_num": offer["ratio_num"], "ratio_den": offer["ratio_den"]}
        corpactions.decide(
            tx, offer["event_id"],
            {"scope": corpactions.UPSTOX_SCOPE, "state": "applied", **way}, today, now,
        )  # fmt: skip


__all__ = ["Joined", "NONE", "alike", "decide", "listing", "offers", "read", "same"]
