"""The tax lots against the Upstox holdings (design p7 4.3, 6.3; review H3).

A bonus or a split reaches the tax lots through the owner's one tap, on a ratio whose direction
Upstox does not say. So after any applied action, and every night, the quantity the lots hold of
each share is compared with what the Upstox account held, and a difference is said in words: on a
"Check" card that names the share and both figures, and in the working paper, which marks that
share's sales "to check".

* **Like against like.** Upstox's trade history is read once a night, and a day's trades may reach
  it only the next day (design 6.4 item 1). So the record compared is the last closing record at
  least ``SETTLE_DAYS`` before the day the history was read, and the lots are replayed up to that
  day: never today's holdings against yesterday's trades.
* **Only what one record can say.** A closing record is taken at 15:55, when that day's own trades
  may still sit in the day's positions rather than in the holdings, and a bonus's or a split's new
  shares reach the demat account some days after the ex-date. So a share traded on the day
  compared, or with a bonus or a split in the ``core.EVE_REACH_DAYS`` up to it, is left out of
  that night's comparison and compared on a later one.
* **It translates and never decides.** The lots are the tax core's own replay
  (``sudarshan.tax.lots``) of the inputs the working paper uses (``tax_adapter.inputs``).
* **A share with no purchase in the records is not a mismatch.** Upstox keeps three financial
  years of trades; a share bought before them and never sold since has no lot at all. Those are
  only counted, unless a bonus or a split was applied to them.
* **The one fix it can prove.** Where an applied bonus or split explains a difference, and its
  other reading would make the lots and the holdings agree, the row carries that change
  (``fix``): the phone offers it as one tap through ``ca_decide``. Leaving it out is offered
  only where another applied event could be the same one counted twice (the same kind and
  ratio, ex-dates within ``TWICE_DAYS``): holdings equal to the lots without it are otherwise
  what a late credit of the new shares, or a sale not yet in Upstox's trade history, looks
  like, and the row says so.
* **Only what the paper computes.** An ETF the owner has not tagged as an equity one, a bond or a
  fund has no lots here and is passed over.
* **One share under two ISINs is compared as one** once the owner joined them (``joins.py``).
  Before that, the row of the old one says that the two look like one share and where to join
  them.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from sudarshan.tax import lots as tax_lots
from sudarshan.tax.classify import is_equity_share
from sudarshan.tax.units import fy_first, fy_label

from . import corpactions, etfs, joins, tax_adapter
from .core import corpactions as core
from .core.days import add_days, day_of_instant, days_between, financial_year
from .core.kinds import REPORT_YEARS
from .core.words import date as day_words
from .core.words import quantity
from .store import Tx

log = logging.getLogger("sudarshan.portfolio.lotcheck")

#: The record compared is at least this many days older than the last read of the trades.
SETTLE_DAYS = 2
WAITING_TRADES = (
    "The check of the tax lots against your Upstox holdings waits until Upstox's share trades "
    "of this year are read in full."
)
WAITING_RECORD = (
    "The check of the tax lots against your Upstox holdings waits for a closing record of the "
    "Upstox account from two days or more before its trades were last read."
)
#: A fault inside the check never takes the paper or the Calendar down with it (v0.14.0
#: verification L7); the journal has the detail.
UNCHECKED = (
    "SUDARSHAN could not check the tax lots against your Upstox holdings this time. The rest of "
    "this page is not affected, and the check runs again when you open it next."
)
#: The same sentences as a file says them (the kept Tax pack, a CSV): of the paper as it was
#: made, never of a page to open again (v0.13.0 verification N3).
FILE_WORDS = {
    WAITING_TRADES: (
        "The tax lots were not checked against the Upstox holdings for this paper: Upstox's "
        "share trades of this year were not read in full when it was made."
    ),
    WAITING_RECORD: (
        "The tax lots were not checked against the Upstox holdings for this paper: when it was "
        "made, no closing record of the Upstox account was there from two days or more before "
        "its trades were last read."
    ),
    UNCHECKED: (
        "The tax lots could not be checked against the Upstox holdings when this paper was made. "
        "The rest of the paper is not affected."
    ),
}


class TaxLots:
    """The Upstox account's tax lots, replayed up to any day. Built once per transaction: the
    inputs are the working paper's own for the running year (every complete year of history),
    and the paper passes the ones it already read (``given``) rather than have them read twice.
    Each share's trades, purchases and actions are sorted out once, so a share is replayed from
    its own alone: the check costs one pass over the history, not one pass per share (v0.14.0
    verification L7)."""

    def __init__(self, tx: Tx, today: int, now: int, given: Any = None):
        upstox = next((a for a in tx.rows("account") if a["kind"] == "upstox"), None)
        self.account = upstox["id"] if upstox else None
        self.given = self.read_at = None
        #: The first year of share trades the lots are replayed from, and the earlier years
        #: Upstox keeps that are not read in full (a purchase in them is missing until they are).
        self.first_year, self.unread = financial_year(today), []
        self._etfs, self.joined = etfs.counted(tx), joins.read(tx)
        self._trades: dict[str, list] = {}
        self._opening: dict[str, list] = {}
        self._actions: dict[str, list] = {}
        if upstox is None or (upstox.get("tax_mode") or "reports") != "reports":
            return
        fy, mine = financial_year(today), upstox["id"]
        if given is None or (given.fy, given.taxpayer) != (fy, upstox["member_id"]):
            given = tax_adapter.inputs(tx, upstox["member_id"], fy, today, now)
        shares = [s for s in given.sources if (s["kind"], s["segment"]) == ("trades", "EQ")]
        if shares and shares[0]["state"] == "ok":
            self.given, self.read_at = given, shares[0]["read_at"]
            self.first_year = (tax_adapter.read_years(tx, fy) or [fy])[0]
            self.unread = [year for year in range(fy - REPORT_YEARS + 1, self.first_year)
                           if not tax_adapter.read_years(tx, year)]  # fmt: skip
            for trade in given.trades:
                if trade.account == mine:
                    self._trades.setdefault(trade.instrument, []).append(trade)
            for lot in given.opening:
                if lot.account == mine:
                    self._opening.setdefault(lot.instrument, []).append(lot)
            for action in given.actions:
                if action.account in (None, mine):
                    self._actions.setdefault(action.instrument, []).append(action)

    @property
    def ready(self) -> bool:
        """Whether the year's share trades are read in full: without them the lots say nothing."""
        return self.given is not None

    def computed(self, isin: str) -> bool:
        """Whether the paper keeps lots of it: a company's share, or an ETF the owner tagged."""
        return is_equity_share(isin) or isin in self._etfs

    def isins(self) -> set[str]:
        """Every share the replay could hold a lot of."""
        if self.given is None:
            return set()
        found = {t.instrument for t in self.given.trades if isinstance(t.instrument, str)}
        return found | {lot.instrument for lot in self.given.opening}

    def mine(self) -> set[str]:
        """The shares the Upstox account traded, or has a purchase entered for."""
        return {isin for isin in {*self._trades, *self._opening} if isinstance(isin, str)}

    def moves(self, isin: str) -> list[tuple[int, int]]:
        """The Upstox account's trades of a share as ``(day, units: a sale negative)``."""
        return [
            (t.day, t.qty_u if t.side == "BUY" else -t.qty_u)
            for t in self._trades.get(self.joined.name(isin), ())
        ]

    def traded_on(self, day: int) -> set[str]:
        """The shares the Upstox account traded on ``day``."""
        if self.given is None:
            return set()
        return {t.instrument for t in self.given.trades
                if t.day == day and t.account == self.account}  # fmt: skip

    def qty(self, isin: str, up_to: int, actions: Any = None) -> int | None:
        """The quantity the lots hold of ``isin`` at the close of ``up_to``: its trades and
        purchases up to that day and the actions the owner applied with an ex-date up to it
        (``actions`` in their place, to try another reading). None when the lots cannot say."""
        given, mine, isin = self.given, self.account, self.joined.name(isin)
        if given is None:
            return None
        if actions is None:
            actions = self._actions.get(isin, ())
        book = tax_lots.replay(
            [t for t in self._trades.get(isin, ()) if t.day <= up_to],
            [lot for lot in self._opening.get(isin, ()) if lot.acquired_day <= up_to],
            [a for a in actions
             if a.instrument == isin and a.account in (None, mine) and a.ex_day <= up_to],
            given.all_delivery,
            given.aliases,
        )  # fmt: skip
        return sum(lot.qty_u for lot in book.open_lots if lot.account == mine)

    def qty_turned(self, isin: str, up_to: int, action: dict, way: tuple[int, int] | None):
        """``qty`` with one applied action (``core.action_row``) read another way, or left out
        when ``way`` is None."""
        if self.given is None:
            return None
        key = (action["kind"], action["instrument"], action["ex_day"])
        mine = [a for a in self.given.actions
                if a.account == self.account and (a.kind, a.instrument, a.ex_day) == key]  # fmt: skip
        if len(mine) != 1:
            return None
        others = [a for a in self.given.actions if a is not mine[0]]
        if way is not None:
            others.append(replace(mine[0], num=way[0], den=way[1]))
        return self.qty(isin, up_to, others)


def _record(tx: Tx, day: int, joined: joins.Joined) -> dict[str, int]:
    held: dict[str, int] = {}
    for isin, units in corpactions.record_of(tx, day).items():
        now = joined.on(isin, day)
        held[now] = held.get(now, 0) + units
    return held


def _actions(
    tx: Tx, up_to: int, joined: joins.Joined
) -> tuple[dict, dict, dict, set[str], set[str]]:
    """The Upstox account's bonuses and splits up to a day, one per event however Upstox worded
    it (``core.groups``): per share, the one the owner applied last (its action as the tax core
    gets it, the decision and the event decided: the likelier mistake when one was applied twice),
    the last one still waiting, the last one he left out of the lots (dated as Upstox lists it
    now, with the event the decision was made on), the shares with one in the
    ``core.EVE_REACH_DAYS`` up to the day, and the shares where the last one applied may have
    been counted twice (``_twice``). A share is named by the ISIN it goes by now (``joined``)."""
    decided = corpactions.decisions(tx)
    applied: dict[str, tuple[dict, dict, dict]] = {}
    every: dict[str, list[tuple[dict, dict]]] = {}
    pending: dict[str, dict] = {}
    left: dict[str, tuple[int, dict, int]] = {}
    recent: set[str] = set()
    for group in core.groups(tx.ca_events(to_day=up_to, gone=True), joins.same(tx)):
        if any(0 <= days_between(e["ex_day"], up_to) < core.EVE_REACH_DAYS for e in group):
            recent |= {joined.name(e["isin"]) for e in group}
        row = corpactions.standing(group, decided, corpactions.UPSTOX_SCOPE)
        live = [event for event in group if event["gone_at"] is None]
        if row is not None and row["state"] == "applied":
            event = next(e for e in group if e["id"] == row["event_id"])
            isin = joined.name(event["isin"])
            dated = live[-1] if live else event  # dated as accepted_actions dates it
            action = core.action_row(dated, row["ratio_num"], row["ratio_den"], True)
            action["instrument"] = isin
            every.setdefault(isin, []).append((action, row))
            if isin not in applied or applied[isin][1]["id"] < row["id"]:
                applied[isin] = (action, row, event)
        elif row is not None:
            event = next(e for e in group if e["id"] == row["event_id"])
            isin = joined.name(event["isin"])
            if isin not in left or left[isin][0] < row["id"]:
                left[isin] = (row["id"], live[-1] if live else event, event["id"])
        elif live:
            pending[joined.name(live[-1]["isin"])] = live[-1]
    twice = {isin for isin, (action, row, _) in applied.items()
             if _twice(action, row, every[isin])}  # fmt: skip
    return applied, pending, {isin: (e, made) for isin, (_, e, made) in left.items()}, recent, twice


#: Two applied events this near each other (days) may be one event Upstox listed twice.
TWICE_DAYS = 60


def _twice(action: dict, row: dict, every: list[tuple[dict, dict]]) -> bool:
    """Whether another applied event of the share could be the same one as ``action``, counted
    twice: the same kind, applied at the same ratio, with ex-dates within ``TWICE_DAYS``
    (Upstox listed it again, too far apart to be known as the same). Two real bonuses of one
    share months apart are not that (v0.14.0 verification N2)."""
    return any(
        other_row["id"] != row["id"]
        and other["kind"] == action["kind"]
        and other_row["ratio_num"] * row["ratio_den"] == row["ratio_num"] * other_row["ratio_den"]
        and abs(days_between(other["ex_day"], action["ex_day"])) <= TWICE_DAYS
        for other, other_row in every
    )


def _fix(lots: TaxLots, isin: str, day: int, held: int, applied: tuple,
         twice: bool) -> tuple[dict | None, bool]:  # fmt: skip
    """The change to an applied action that makes the lots agree with the holdings, if one does,
    and whether the lots would agree without the action although nothing proves it was counted
    twice. Its other reading is offered; leaving it out only when another applied event of its
    kind could be the same one (v0.14.0 verification H2). Otherwise holdings equal to the lots
    without it are what a late credit of the new shares looks like, or a sale not yet in
    Upstox's trade history: taking the action out would remove a right one."""
    action, row, event = applied
    ways = core.readings(event["kind"], event["ratio_num"], event["ratio_den"])
    turned = [way for way in ways if way != (row["ratio_num"], row["ratio_den"])]
    for way in turned[:1]:
        if lots.qty_turned(isin, day, action, way) == held:
            return {"event_id": event["id"], "version": row["version"], "state": "applied",
                    "ratio_num": way[0], "ratio_den": way[1]}, False  # fmt: skip
    if lots.qty_turned(isin, day, action, None) != held:
        return None, False
    if not twice:
        return None, True
    return {"event_id": event["id"], "version": row["version"], "state": "dismissed",
            "ratio_num": None, "ratio_den": None}, False  # fmt: skip


#: Lots below the holdings: the commoner cause first (v0.13.0 verification H1). A bonus or a split
#: since the purchase reaches the lots only once the owner confirms it, and a purchase entered for
#: its shares would carry a made-up cost and date. Before the Calendar is switched on, and after.
BONUS_LATER = (
    "If the company gave a bonus or split its shares since you bought, do nothing: that is "
    "confirmed in the Calendar in a later release."
)
BONUS_CALENDAR = (
    "If the company gave a bonus or split its shares since you bought, confirm it in the "
    "Calendar; do not add a purchase for it."
)


def _purchase(lots: TaxLots) -> str:
    """Where a purchase may really be missing: bought before the share trades SUDARSHAN has read,
    or moved in. Never a day the records do not reach: while Upstox keeps earlier years that are
    not read in full, the sentence says to read them first."""
    first = day_words(fy_first(lots.first_year))
    if not lots.unread:
        return (f"Add a purchase under Tax, Inputs only for shares bought before {first}, "
                "where the trades SUDARSHAN has read begin, or moved in from another "
                "account.")  # fmt: skip
    years = " and ".join(fy_label(year) for year in lots.unread)
    return (f"SUDARSHAN has read Upstox's trades from {first} only: read {years} on the Upstox "
            "tab's Trades view first. Then add a purchase under Tax, Inputs only for shares "
            "bought before the first day read, or moved in from another account.")  # fmt: skip


def _row(isin: str, name: str | None, held: int, lots: int, purchase: str, applied, pending,
         left, fix: dict | None, late: bool, insights: bool,
         offer: dict | None = None) -> dict[str, Any]:  # fmt: skip
    label, have, said = name or isin, quantity(held), quantity(lots)
    review = None  # the decision whose reading the owner is sent to look at again
    if offer is not None:
        words = (f"{label}: the lots say {said} under an ISIN that Upstox no longer holds. The "
                 f"share has a new one since the split of {day_words(offer['ex_day'])}: join the "
                 "two under To confirm in the Calendar.")  # fmt: skip
    elif applied is not None:
        action = applied[0]
        what = f"the {action['kind'].lower()} of {day_words(action['ex_day'])}"
        words = f"{label}: after {what} the lots say {said} and Upstox holds {have}."
        if fix is not None and fix["state"] == "applied":
            words += (f" Read the other way round, the lots would say {have}: it was likely "
                      "confirmed the wrong way round.")  # fmt: skip
        elif fix is not None:
            words += (f" Without it the lots would say {have}: it may have been counted "
                      "twice.")  # fmt: skip
        elif late:
            words += (f" Without it the lots would say {have} too, but Upstox may not have "
                      "credited the new shares yet, or a sale may not be in its trade history "
                      "yet. Compare with the Upstox app; this clears by itself once they "
                      "are.")  # fmt: skip
        else:
            words += (" Neither reading of it makes the two agree: a purchase or a sale may "
                      "be missing from the records.")  # fmt: skip
            if insights:  # v0.14.0 verification N1: whatever its day, it is listed there
                words += (" You can see the reading you confirmed, and change it, under "
                          "Confirmed in the Calendar.")  # fmt: skip
                review = applied[2]["id"]
    elif pending is not None:
        words = (f"{label}: Upstox holds {have} and the lots say {said}. The {pending['kind']} "
                 f"of {day_words(pending['ex_day'])} waits for you under To confirm.")  # fmt: skip
    elif lots < held:
        cause = BONUS_CALENDAR if insights else BONUS_LATER
        if insights and left is not None:  # v0.14.0 verification M3 and N1: the way back
            event, review = left
            cause = (f"You left the {event['kind']} of {day_words(event['ex_day'])} out of your "
                     "lots: if the company did give it, change that under Confirmed in the "
                     "Calendar.")  # fmt: skip
        words = f"{label}: Upstox holds {have} and the lots say {said}. {cause} {purchase}"
    else:
        words = (f"{label}: Upstox holds {have} and the lots say {said}. A sale, a transfer "
                 "out or a bonus or split may be missing from the records.")  # fmt: skip
    return {
        "isin": isin,
        "name": name,
        "held_qty_u": held,
        "lots_qty_u": lots,
        "ex_day": applied[0]["ex_day"] if applied is not None else None,
        "words": words,
        "fix": fix,
        "event_id": review,
    }


def check(tx: Tx, today: int, now: int, lots: TaxLots | None = None, *, insights: bool,
          taxpayer: int | None = None, given: Any = None, names: dict[str, str] | None = None,
          offered: list[dict] | None = None) -> dict[str, Any]:  # fmt: skip
    """``LotCheck`` (types.ts): the shares whose tax lots and Upstox holdings differ. ``given``
    and ``names`` are the running year's inputs and the share names the paper already read, if
    it did, and ``offered`` the pairs of ISINs a split explains (``joins.offers``), if the
    caller found them. A fault inside it is logged and answered as ``waiting`` with
    ``UNCHECKED``: never the whole page down."""
    try:
        return _check(tx, today, now, lots, insights=insights, taxpayer=taxpayer, given=given,
                      names=names, offered=offered)  # fmt: skip
    except Exception:
        log.exception("the tax lots could not be checked against the Upstox holdings")
        return {"state": "waiting", "account_id": None, "day": None, "words": UNCHECKED,
                "rows": [], "unrecorded_count": 0}  # fmt: skip


def _check(tx: Tx, today: int, now: int, lots: TaxLots | None, *, insights: bool,
           taxpayer: int | None, given: Any, names: dict | None,
           offered: list[dict] | None) -> dict[str, Any]:  # fmt: skip
    """``LotCheck`` (types.ts): the shares whose tax lots and Upstox holdings differ.

    ``state`` is ``ok`` (compared; ``rows`` may be empty), ``waiting`` (it cannot compare yet,
    and ``words`` says for what) or ``none`` (no Upstox account that counts by its reports, or
    a ``taxpayer`` who does not own it: the check belongs on its owner's paper only, never on
    another family member's, which goes to that member's CA). ``day`` is the closing record
    compared with. ``words`` is the headline when rows differ: "Lots and holdings differ for 2
    shares: ABC 100 held, 90 in lots; ...". ``unrecorded_count`` is how many shares are held
    with no purchase in the records at all. ``insights`` is whether the Calendar, where a bonus
    or a split is confirmed, is switched on."""
    out: dict[str, Any] = {"state": "none", "account_id": None, "day": None, "words": None,
                           "rows": [], "unrecorded_count": 0}  # fmt: skip
    upstox = next((a for a in tx.rows("account") if a["kind"] == "upstox"), None)
    if taxpayer is not None and (upstox is None or upstox["member_id"] != taxpayer):
        return out
    lots = lots or TaxLots(tx, today, now, given)
    out["account_id"] = lots.account
    if lots.account is None:
        return out
    if not lots.ready or lots.read_at is None:
        return {**out, "state": "waiting", "words": WAITING_TRADES}
    last = add_days(day_of_instant(lots.read_at), -SETTLE_DAYS)
    days = [day for day in corpactions.holdings_days(tx) if day <= last]
    if not days:
        return {**out, "state": "waiting", "words": WAITING_RECORD}
    day = days[-1]
    held = _record(tx, day, lots.joined)
    applied, pending, left, recent, twice = _actions(tx, day, lots.joined)
    names = corpactions.share_names(tx) if names is None else names
    purchase = _purchase(lots)
    skip = recent | lots.traded_on(day)
    rows, unrecorded = [], 0
    for isin in sorted(set(held) | lots.isins() | set(applied)):
        if not lots.computed(isin) or isin in skip:
            continue
        have, in_lots = held.get(isin, 0), lots.qty(isin, day) or 0
        if have == in_lots:
            continue
        if in_lots == 0 and isin not in applied:
            unrecorded += 1  # bought before the records reach, or moved in: no lot to compare
            continue
        done = applied.get(isin)
        fix, late = _fix(lots, isin, day, have, done, isin in twice) if done else (None, False)
        # With the Calendar switched off (a release rolled back), To confirm is not there and
        # ``ca_decide`` answers "not ready": the row says what it found and offers no tap
        # (v0.14.0 verification L5).
        waits = pending.get(isin) if insights else None
        if offered is None and insights and not have:
            offered = joins.offers(tx, today, lots)  # read once, and only where one may explain it
        offer = next((o for o in offered or () if o["old_isin"] == isin), None)
        row = _row(isin, names.get(isin), have, in_lots, purchase, done, waits, left.get(isin),
                   fix, late, insights, offer if insights and not have else None)  # fmt: skip
        rows.append({**row, "fix": fix if insights else None})
    words = None
    if rows:
        listed = "; ".join(
            f"{r['name'] or r['isin']} {quantity(r['held_qty_u'])} held, "
            f"{quantity(r['lots_qty_u'])} in lots"
            for r in rows
        )
        words = (
            f"Lots and holdings differ for {len(rows)} {'share' if len(rows) == 1 else 'shares'}"
            f": {listed}. Compared at the close of {day_words(day)}."
        )
    return {**out, "state": "ok", "day": day, "words": words, "rows": rows,
            "unrecorded_count": unrecorded}  # fmt: skip


__all__ = ["SETTLE_DAYS", "TaxLots", "check"]
