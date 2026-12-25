"""What a member's own privacy, and the level of the owner's switch, leave of a part's figures.

One rule, applied twice by two processes that do not trust each other: OpenAlgo's publisher
(``publish/``) on OpenAlgo's own note of the member's privacy and of the switch, before the answer
is sealed, and the family service on its own rows, before anything leaves for the phone. The
stricter wins, because each only ever takes figures away. Pure: an answer in the contract's shape
in, the same shape out. No I/O, no clock.

* **The journal.** P&L hidden: no money, and no won, lost, even or share. Orders hidden: nothing
  from which the number of trades can be worked out, so not the number itself, not won, lost and
  even (they add up to it), not a day's count, and not how many trades have no charges counted;
  the share that won stays, as a whole percent (finer, it would narrow the number down). A day is
  listed only where something of it is still shown.
* **A goal.** Everything that moves with the portfolio goes while P&L is hidden. How far it has come
  is given only with the amounts: a member who is shown the portfolio's value could work the
  target out from the two, so without the amounts they get its name, its date, the months left
  and whether it is on track.
* **The household's total** moves with the portfolio, so it goes with the P&L. While the member's
  funds are hidden the trading account's cash is taken out of it and it says so: beside the tabs a
  member sees, a total with the cash in it would give the cash away by one subtraction.
* **TRINETRA's label** is passed only when every word of it is one of the known words of a market
  reading (``REGIME_LABEL_WORDS``); anything else, a number or a name among it, is left out and
  the phone says which way the reading leans instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .contract import REGIME_LABEL_WORDS

COUNTS = ("won", "lost", "flat")
AMOUNTS = ("value_paise", "target_paise", "monthly_paise")
LABEL_MAX = 40
_WORD = re.compile(r"[A-Za-z]+")
#: Words set apart by a space, a hyphen or a comma and a space; nothing else.
_SHAPE = re.compile(r"[A-Za-z]+(?:(?: |-|, )[A-Za-z]+)*")


def journal(
    totals: Mapping[str, Any] | None,
    money: Mapping[str, Any] | None,
    days: Iterable[Mapping[str, Any]],
    *,
    pnl: bool,
    orders: bool,
    amounts: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, Any]]]:
    """The journal's totals, money and days as a member may see them: ``pnl`` and ``orders`` say
    whether those categories are shown to them, ``amounts`` whether the switch gives the money."""
    amounts, counts = amounts and pnl, pnl and orders
    cut = None
    if totals is not None:
        share = totals.get("won_percent") if pnl else None
        if share is not None and not orders:
            share = float(round(share))
        cut = {"trades": totals.get("trades") if orders else None,
               **{name: totals.get(name) if counts else None for name in COUNTS},
               "won_percent": share}  # fmt: skip
    cash = dict(money) if amounts and money is not None else None
    if cash is not None and not orders and cash.get("charges_missing"):
        cash["charges_missing"] = None  # some are missing; how many is a count of trades
    listed = []
    for row in days if orders or amounts else ():
        listed.append({"day": row["day"], "trades": row.get("trades") if orders else None,
                       "won": row.get("won") if counts else None,
                       "net_paise": row.get("net_paise") if amounts else None})  # fmt: skip
    return cut, cash, listed


def goal(found: Mapping[str, Any], *, pnl: bool, amounts: bool) -> dict[str, Any]:
    """A goal as a member may see it: ``amounts`` is the level of its own switch for them."""
    figures = pnl and found.get("problem") is not True
    amounts = figures and amounts
    return {**found,
            "percent": found.get("percent") if amounts else None,
            "on_track": found.get("on_track") if figures else None,
            **{name: found.get(name) if amounts else None for name in AMOUNTS}}  # fmt: skip


def household(day: int | None, total: int | None, cash: int | None, *, pnl: bool,
              funds: bool) -> dict[str, Any]:  # fmt: skip
    """The one figure of the household as a member may see it. ``cash`` is the trading account's part
    of ``total``; with the funds hidden and that part not known, there is no figure to give."""
    if not funds:
        total = None if total is None or cash is None else total - cash
    shown = pnl and day is not None and total is not None
    return {"day": day if shown else None, "total_paise": total if shown else None,
            "with_cash": funds}  # fmt: skip


def label(value: Any) -> str | None:
    """TRINETRA's short words for a reading, or None for anything that is not made of the known
    words alone."""
    if not isinstance(value, str):
        return None
    text = re.sub(" +", " ", value.strip(" "))  # spaces only: a line break is not a word's gap
    if not 0 < len(text) <= LABEL_MAX or not _SHAPE.fullmatch(text):
        return None
    if not all(word.lower() in REGIME_LABEL_WORDS for word in _WORD.findall(text)):
        return None
    return text
