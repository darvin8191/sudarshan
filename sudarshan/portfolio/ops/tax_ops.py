"""The tax working paper (phase P7, lane P: M7.27; design p7 8, 9.1).

``tax_get`` is one taxpayer's financial year: the adapter (``tax_adapter``) gathers the inputs and
the tax core (``sudarshan/tax``) works out every figure; nothing here computes tax. Each sale is
given its share's name beside the ISIN (``_named``), the same name the CSV writes. A loss carried
from an earlier year comes from that year's own paper, worked out from the oldest year Upstox
keeps up to the year asked, and a loss the owner entered for a year wins over the computed one.
The view starts no read of Upstox: it works on what the reader keeps and says what is not read.

``tax_inputs``, ``tax_input_set`` and ``tax_input_delete`` keep what the reports cannot say: the
31 Jan 2018 prices, purchases from before the records, losses brought forward, days of delivery,
buyback tenders and the readings of the open rules, and how an account of the owner's own counts
(``account_mode``: from its entries, or "not for tax"; owner decision 9). ``equity_etf`` is his tag
on an ETF, "Equity ETF (taxed like shares)" (v0.26.0, ``etfs.py``): one whose name or class says
gold, silver, liquid, bond or overseas is refused, and so is an ISIN nothing names. A dry run of a
save says what it would change in the year's figures and writes nothing. Every op waits for
``SUDARSHAN_TAX`` (``ops.switched``).

``tax_csv`` writes one schedule of the paper for the CA, under the working-paper sentence;
``report_csv`` writes Upstox's report rows as the reader kept them. A number is written plain and
any text that a spreadsheet would read as a formula gets an apostrophe (``csvutil.guard``).
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from sudarshan.tax.model import Carry
from sudarshan.tax.pack import build_pack
from sudarshan.tax.units import day_text, fy_label, rupees
from sudarshan.tax.words import ETF_NOUNS, equity_etfs, etf_not_equity

from .. import corpactions, dividends, etfs, joins, lotcheck, reports, tax_adapter
from ..config import switch_on
from ..core.days import day_of_instant, financial_year, is_day
from ..core.kinds import (
    CARRY_BUCKETS,
    EXEMPT_ORDERS,
    LT_BOUNDARIES,
    REPORT_KINDS,
    REPORT_SEGMENTS,
    REPORT_YEARS,
    TAX_INPUT_KINDS,
    TAX_MODES,
    TAX_SCHEDULES,
    TURNOVER_METHODS,
    WORDS,
)
from ..errors import ApiError
from ..imports.csvutil import guard
from ..migrations import tax_mode_of
from ..resolver import SEGMENT, ResolverUnavailable
from ..store import Invalid, NotFound, Refused, VersionConflict
from . import op
from .common import OWNER, answer, maybe_whole, need, whole

log = logging.getLogger(__name__)

ASK = "The request was incomplete. Reload the page."
CHOOSE = "Choose one of the readings offered."
NO_MEMBER = "That family member is not in your portfolio. Reload the page."
NOT_THEIRS = "That account is not one of this member's. Choose another."
UPSTOX_COUNTS = (
    "The Upstox account always counts from Upstox's reports. Only an account of your own tabs "
    "can be set as not for tax."
)
#: How an account of the owner's own can count: every mode but the Upstox account's.
OWN_MODES = tuple(mode for mode in TAX_MODES if mode != "reports")
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
TRADE_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
MAX = 10**15
#: The columns a stored input row keeps to itself.
PRIVATE = frozenset({"principal", "request_id", "created_at", "updated_at"})

#: Each kind of input: its table (None: an owner setting, ``tax:<member id>``) and its fields.
INPUTS: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "opening_lot": ("tax_opening_lot", ("member_id", "account_id", "isin", "acquired_day", "qty_u",
                                        "cost_paise", "note")),
    "fmv": ("tax_fmv", ("isin", "fmv_u")),
    "carry": ("tax_carry", ("member_id", "loss_fy", "bucket", "paise", "note")),
    "day_override": ("tax_day_override", ("member_id", "account_id", "isin", "day")),
    "trade_mark": ("tax_trade_mark", ("member_id", "account_id", "isin", "day", "qty_u", "price_u",
                                      "trade_id")),
    "settings": (None, ("member_id", "turnover_method", "exempt_order", "lt_boundary",
                        "allocate_expenses")),
    "account_mode": ("account", ("member_id", "account_id", "tax_mode")),
    "equity_etf": (etfs.TABLE, ("isin",)),
}  # fmt: skip
#: The kinds that change a row that is always there: saved from the version it was read at, and
#: never deleted here (deleting ``account_mode`` would be deleting the account).
STANDING = frozenset({"settings", "account_mode"})
#: What an entry of the owner's always says; rows of another source are not his to write.
FIXED = {"opening_lot": {"source": "owner"}, "fmv": {"source": "owner"},
         "carry": {"source": "owner"}, "day_override": {"treat": "delivery"},
         "trade_mark": {"mark": "buyback"}, "equity_etf": {"treat": etfs.EQUITY_ETF}}  # fmt: skip
#: One row per key in these tables, and the sentence when a new one would make two.
UNIQUE = {
    "tax_fmv": (("isin",), "A 31 Jan 2018 price for this share is already entered. Edit that one."),
    "tax_carry": (("member_id", "loss_fy", "bucket", "source"),
                  "A loss of this year and kind is already entered. Edit that one."),
    "tax_day_override": (("member_id", "account_id", "isin", "day"),
                         "This day is already marked as delivery for this share."),
    etfs.TABLE: (("isin",), "This ETF is already tagged as an equity ETF."),
}  # fmt: skip


def _int(low: int, high: int = MAX) -> Callable[[Any, int], bool]:
    return lambda v, today: v.__class__ is int and low <= v <= high


def _one_of(names: tuple[str, ...]) -> Callable[[Any, int], bool]:
    return lambda v, today: v is None or v in names


#: How each field is checked (its value and today), and the sentence when it is not right.
CHECKS: dict[str, tuple[Callable[[Any, int], bool], str]] = {
    "member_id": (_int(1), ASK),
    "account_id": (_int(1), ASK),
    "isin": (lambda v, t: isinstance(v, str) and ISIN.fullmatch(v) is not None,
             "An ISIN is 12 letters and digits, such as INE002A01018."),
    "acquired_day": (lambda v, t: is_day(v) and v <= t,
                     "Enter the day it was bought: a real date, not after today."),
    "day": (lambda v, t: is_day(v) and v <= t, "Enter a real date, not after today."),
    "qty_u": (_int(1), "Enter the quantity as a number above zero."),
    "cost_paise": (_int(0), "Enter the cost as an amount of zero or more."),
    "fmv_u": (_int(1), "Enter the price of 31 Jan 2018 as a number above zero."),
    "price_u": (_int(1), "Enter the price as a number above zero."),
    "paise": (_int(1), "Enter the loss as an amount above zero."),
    "loss_fy": (lambda v, t: v.__class__ is int and 2000 <= v < financial_year(t),
                "Choose the financial year of the loss: one before this year."),
    "bucket": (lambda v, t: v in CARRY_BUCKETS,
               "Choose the kind of loss: short-term, long-term, business or speculative."),
    "note": (lambda v, t: v is None or (isinstance(v, str) and len(v) <= 200),
             "A note can have up to 200 characters."),
    "trade_id": (lambda v, t: v is None or (isinstance(v, str) and bool(TRADE_ID.fullmatch(v))),
                 "Enter Upstox's trade id as the trade history shows it, or leave it empty."),
    "turnover_method": (_one_of(TURNOVER_METHODS), CHOOSE),
    "exempt_order": (_one_of(EXEMPT_ORDERS), CHOOSE),
    "lt_boundary": (_one_of(LT_BOUNDARIES), CHOOSE),
    "allocate_expenses": (lambda v, t: isinstance(v, bool), CHOOSE),
    "tax_mode": (lambda v, t: v in OWN_MODES,
                 "Choose how this account counts: from its entries, or not for tax."),
}  # fmt: skip
#: The figures a dry run compares, each named as a sentence names it (True: an amount).
HEADLINES: tuple[tuple[str, Callable[[dict], int], bool], ...] = (
    ("short-term gain", lambda p: p["capital_gains"]["st_gain_paise"]
     - p["capital_gains"]["st_loss_paise"], True),
    ("long-term gain", lambda p: p["capital_gains"]["lt_gain_paise"]
     - p["capital_gains"]["lt_loss_paise"], True),
    ("taxable short-term gain", lambda p: p["capital_gains"]["taxable"]["st_paise"], True),
    ("taxable long-term gain", lambda p: p["capital_gains"]["taxable"]["lt_paise"], True),
    ("tax on gains at the special rates",
     lambda p: p["capital_gains"]["indicative_tax"]["tax_paise"], True),
    ("F&O income after charges", lambda p: p["business"]["non_speculative"]["net_paise"], True),
    ("intraday income after charges", lambda p: p["business"]["speculative"]["net_paise"], True),
    ("losses carried forward",
     lambda p: sum(r["paise"] for r in p["capital_gains"]["carried"] + p["business"]["carried"]),
     True),
    ("the number of sales with no purchase record",
     lambda p: len(p["capital_gains"]["unknown_cost"]), False),
    ("the number of sales that need the 31 Jan 2018 price",
     lambda p: len(p["capital_gains"]["needs_fmv"]), False),
    ("the number of sales listed and not computed",
     lambda p: len(p["not_computed_sales"]), False),
)  # fmt: skip


class _Undone(Exception):
    """A dry run's way out of its transaction, carrying the inputs before and after the change."""

    def __init__(self, before: list, after: list):
        super().__init__("dry run")
        self.before, self.after = before, after


def _bad(field: str) -> ApiError:
    return ApiError(400, "bad_request", ASK, field)


def _today(ctx) -> int:
    return day_of_instant(ctx.clock())


def _year(message, today: int) -> int:
    fy = message.get("fy")
    fy = financial_year(today) if fy is None else fy
    if fy.__class__ is not int or not reports.year_ok(fy, today):
        raise ApiError(400, "bad_request", WORDS["tax_years"], "fy")
    return fy


def _taxpayer(tx, member: int | None) -> int:
    """The member asked for, or the owner (the first member, made with the portfolio)."""
    ids = [m["id"] for m in tx.rows("member")]
    if member is None and ids:
        return ids[0]
    if member not in ids:
        raise NotFound(NO_MEMBER)
    return member


def _gather(tx, member: int | None, fy: int, today: int, now: int) -> list:
    """The core's inputs of each year from the oldest Upstox keeps up to ``fy``."""
    taxpayer, first = _taxpayer(tx, member), financial_year(today) - REPORT_YEARS + 1
    return [tax_adapter.inputs(tx, taxpayer, year, today, now) for year in range(first, fy + 1)]


def _chain(years: list, reading: bool = False) -> dict:
    """The last year's pack, each year's carried losses brought into the next. The owner's own
    rows join in the year after their loss, where they win over the computed figure."""
    owned, gaps = years[0].carries, [g.fy for g in years[:-1] if g.missing]
    carries, pack = owned, {}
    for n, given in enumerate(years):
        missing = given.missing
        if n == len(years) - 1:
            if gaps:
                listed, one = " and ".join(fy_label(y) for y in gaps), len(gaps) == 1
                missing += (f"Losses brought forward from {listed} come from what is read of "
                            f"{'that year' if one else 'those years'} so far, and part of "
                            f"{'it' if one else 'them'} is not read in full. If a return you "
                            "filed shows other figures, enter them under Inputs.",)  # fmt: skip
            if reading:
                missing = (WORDS["tax_reading"], *missing)
        pack = build_pack(replace(given, carries=carries, missing=missing))
        rows = pack["capital_gains"]["carried"] + pack["business"]["carried"]
        carries = tuple(
            Carry(given.taxpayer, r["loss_fy"], r["bucket"], r["paise"], r["source"]) for r in rows
        ) + tuple(c for c in owned if c.loss_fy == given.fy)
    return pack


def _with_dividends(store, pack: dict, today: int, insights: bool) -> dict:
    """The year's dividends of the taxpayer's accounts that count (``dividends.for_pack``),
    with the buyback's receipt the core worked out beside them. What the paper cannot count is
    said in its notes too, so every form of the paper (the phone, the CSV, the PDF and the
    journal's Tax pack) carries it; ``insights`` is whether Upstox's dividends are read at all."""
    buyback = pack["dividends"]["buyback_paise"]
    block = pack["dividends"] = store.read(
        OWNER,
        lambda tx: dividends.for_pack(
            tx, pack["fy"], pack["taxpayer"], buyback, today, insights=insights
        ),
    )
    if block["uncounted_count"]:
        n = block["uncounted_count"]
        one = n == 1
        pack["notes"].append(
            f"{n} {'dividend' if one else 'dividends'} of {pack['fy_label']} could not be "
            f"counted and {'is' if one else 'are'} in no total; {'it is' if one else 'each is'} "
            "listed under Dividends with its date."
        )
    if block.get("note"):
        pack["notes"].append(block["note"])
    return pack


def _checked(pack: dict, check: dict, file: bool = False) -> dict:
    """The tax lots against the Upstox holdings (``lotcheck.check``; design p7 4.3): the paper
    carries the check, says a difference first among its notes, and marks every sale of a share
    that differs "to check" (the Upstox account's only: the lots compared are its own). A check
    that waits, or could not be made, says so among the notes, and marks nothing; in a ``file``
    (the kept Tax pack, a CSV) in the words of a paper as it was made (``lotcheck.FILE_WORDS``)."""
    differ = {row["isin"] for row in check["rows"]}
    for key in SALE_LISTS:
        for row in pack["capital_gains"][key]:
            row["to_check"] = row["isin"] in differ and row["account"] == check["account_id"]
    pack["lot_check"] = check
    if check["rows"]:
        pack["notes"].insert(0, f"{check['words']} Sales of these shares are marked to check.")
    elif check["words"]:
        words = check["words"]
        pack["notes"].insert(0, lotcheck.FILE_WORDS.get(words, words) if file else words)
    return pack


def _lot_check(tx, years: list, names: dict, today: int, now: int, insights: bool) -> dict:
    """The check for the paper's taxpayer, on the running year's inputs and the share names
    the paper has already read (v0.14.0 verification L7): the history is not read twice."""
    given = years[-1] if years[-1].fy == financial_year(today) else None
    return lotcheck.check(tx, today, now, insights=insights, taxpayer=years[-1].taxpayer,
                          given=given, names=names)  # fmt: skip


#: The lists of the pack whose rows are sales of a share or a fund, each named by its ISIN.
SALE_LISTS = ("schedule", "needs_fmv", "unknown_cost", "exempt_buybacks")
#: An ISIN as a word of a sentence.
ISIN_WORD = re.compile(r"\bIN[A-Z0-9]{10}\b")


def _share_names(tx) -> dict[str, str]:
    """A name for each ISIN: the holding's own (under each ISIN it has had), else the scrip name
    of Upstox's trade history. One rule for the paper, the calendar and the dividends
    (``corpactions.share_names``)."""
    return corpactions.share_names(tx)


def _named(pack: dict, names: dict[str, str], kinds: dict[str, str | None] | None = None) -> dict:
    """Each sale of the pack with its share's name beside the ISIN (None where no record names
    it; the ISIN is always kept). The core knows a share by its ISIN only, so its notes ("A
    bonus of <ISIN> on ...") name the share too, where a record names it (v0.14.0 verification
    L4). ``kinds`` (``etfs.states``) says of each ETF whether the tag "Equity ETF (taxed like
    shares)" may be offered on it (None) or which other kind it is: a sale of one the paper does
    not compute carries it as ``etf``, "offer" or the kind, and a kind says why in words."""
    tagged = {row["isin"] for row in pack.get("equity_etfs") or ()}
    for row in pack.get("equity_etfs") or ():
        row["name"] = names.get(row["isin"])
    for key in SALE_LISTS:
        for row in pack["capital_gains"][key]:
            row["name"] = names.get(row["isin"])
            row["equity_etf"] = row["isin"] in tagged
    if "notes" in pack:
        pack["notes"] = [
            ISIN_WORD.sub(lambda found: names.get(found.group(0), found.group(0)), note)
            for note in pack["notes"]
        ]
    # A sale the paper does not compute (an ETF, a REIT, a bond) is named too: an ISIN alone
    # does not say what was sold. A derivative's instrument is its contract and names itself.
    for row in pack.get("not_computed_sales") or ():
        if isinstance(row.get("instrument"), str):
            row["name"] = names.get(row["instrument"])
            if row["instrument"] in (kinds or {}):
                row["etf"] = kinds[row["instrument"]] or "offer"
                if row["etf"] in ETF_NOUNS:
                    row["why"] = etf_not_equity(row["etf"])
    return pack


def _paper(store, member: int | None, fy: int, today: int, now: int, reading: bool,
           insights: bool, file: bool = False) -> dict:  # fmt: skip
    def run(tx):
        years, names = _gather(tx, member, fy, today, now), _share_names(tx)
        check = _lot_check(tx, years, names, today, now, insights)
        return years, names, etfs.states(tx, names), check, joins.read(tx)

    years, names, kinds, check, joined = store.read(OWNER, run)
    pack = _checked(_named(_chain(years, reading), names, kinds), check, file)
    if check["account_id"] is not None:  # only the paper of the Upstox account's member
        sales = [row for key in SALE_LISTS for row in pack["capital_gains"][key]
                 if row["account"] == check["account_id"]]  # fmt: skip
        pack["notes"] += joins.paper_notes(joined, sales, names)
    return _with_dividends(store, pack, today, insights)


def _reading(ctx, fy: int) -> bool:
    """Whether the reader is reading one of the year's reports just now."""
    tasks = getattr(getattr(ctx, "reports", None), "_tasks", None) or {}
    return any(key[1] == fy and not task.done() for key, task in tasks.items())


def _shown(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in PRIVATE}


def _settings(tx, taxpayer: int) -> dict:
    stored = tx.setting_get(f"tax:{taxpayer}")
    value = (stored or {}).get("value") or {}
    return {
        "member_id": taxpayer,
        **{k: value.get(k) for k in ("turnover_method", "exempt_order", "lt_boundary")},
        "allocate_expenses": tax_adapter.settings_of(stored).allocate_expenses,
        "version": (stored or {}).get("version", 0),
    }


ACCOUNT_SHOWN = ("id", "name", "kind", "tax_mode", "version")


def _account_mode(tx, values: dict, version, now: int, changed: list | None = None) -> dict:
    """Set how one of the taxpayer's own accounts counts, from the version it was read at. The
    Upstox account is not the owner's to set. A change is noted in ``changed`` (ids and modes,
    never a name) for the caller to log once it is saved: nothing is logged from here, because
    this also runs inside a dry run that is undone and before a commit that may fail."""
    account = tx.get("account", values["account_id"])
    if account is None or account["member_id"] != values["member_id"]:
        raise Invalid(NOT_THEIRS)
    if account["system"] or account["kind"] == "upstox":
        raise Refused(UPSTOX_COUNTS)
    if account["version"] != version:
        raise VersionConflict("version_conflict_item")
    was, mode = tax_mode_of(account), values["tax_mode"]
    if was != mode:
        account = tx.change("account", account["id"], version, {"tax_mode": mode}, now)
        if changed is not None:
            changed.append((account["id"], account["member_id"], mode, was))
    return {**{k: account[k] for k in ACCOUNT_SHOWN if k != "tax_mode"}, "tax_mode": mode}


def _held_now(ctx) -> list[dict]:
    """The Upstox holdings the reader last read, for an ETF held there and never sold; nothing
    is read for it."""
    memory = getattr(getattr(ctx, "upstox", None), "_memory", {}).get("holdings")
    return list(getattr(memory, "data", None) or [])


async def _listed_names(ctx, isin: Any) -> list[str]:
    """What today's list of shares and the Upstox holdings last read call an ISIN."""
    held = [row for row in _held_now(ctx) if row.get("isin") == isin]
    names = [str(row[key]) for row in held for key in ("name", "symbol") if row.get(key)]
    resolver = ctx.ensure_resolver() if hasattr(ctx, "ensure_resolver") else None
    if resolver is None or not isinstance(isin, str):
        return names
    keys = [f"{segment}|{isin}" for segment in SEGMENT.values()]
    try:
        found = await asyncio.get_running_loop().run_in_executor(None, resolver.by_keys, keys)
    except ResolverUnavailable:  # the records may name it all the same
        return names
    return names + [text for row in found.values() for text in (row.name, row.symbol)]


def _inputs(tx, member: int | None, held_now=()) -> dict:
    taxpayer = _taxpayer(tx, member)
    own = tx.tax_inputs(taxpayer)
    return {
        "member_id": taxpayer,
        "accounts": [{k: a[k] for k in ACCOUNT_SHOWN} for a in tx.tax_accounts(taxpayer)],
        "opening_lots": [_shown(r) for r in own["tax_opening_lot"]],
        "fmvs": [_shown(r) for r in tx.rows("tax_fmv")],
        "carries": [_shown(r) for r in own["tax_carry"]],
        "day_overrides": [_shown(r) for r in own["tax_day_override"]],
        "trade_marks": [_shown(r) for r in own["tax_trade_mark"]],
        "etfs": etfs.listing(tx, held_now),
        "settings": _settings(tx, taxpayer),
    }


def _read_row(kind: str, row: dict, today: int) -> dict:
    """The row's fields as the kind takes them, each checked, with what the owner's entry says."""
    values = {}
    for name in INPUTS[kind][1]:
        value = row.get(name)
        if isinstance(value, str):
            value = (value.strip().upper() if name == "isin" else value.strip()) or None
        check, sentence = CHECKS[name]
        if not check(value, today):
            raise ApiError(400, "bad_request", sentence, name)
        values[name] = value
    return {**values, **FIXED.get(kind, {})}


def _save(tx, kind: str, values: dict, row_id, version, request_id, now: int, changed=None,
          listed=()):  # fmt: skip
    """Write one input: a new row, or an existing one from the version it was read at.
    ``listed``: an ETF's names outside the store (``_listed_names``), for its tag's check."""
    table = INPUTS[kind][0]
    if "member_id" in values:
        _taxpayer(tx, values["member_id"])
    if table is None:
        member, value = values["member_id"], {k: v for k, v in values.items() if k != "member_id"}
        tx.setting_put(f"tax:{member}", value, version or 0, now)
        return _settings(tx, member)
    if kind == "account_mode":
        return _account_mode(tx, values, version, now, changed)
    if "account_id" in values:
        account = tx.get("account", values["account_id"])
        if account is None or account["member_id"] != values["member_id"]:
            raise Invalid(NOT_THEIRS)
    earlier = tx.by_request(table, request_id) if request_id and row_id is None else None
    if earlier is not None:  # the same save sent again: the row the first one made
        return _shown(earlier)
    if table == etfs.TABLE and (why := etfs.refusal(tx, values["isin"], listed)) is not None:
        raise Refused(why)
    keys, sentence = UNIQUE.get(table, ((), ""))
    if keys and any(r["id"] != row_id for r in tx.rows(table, **{k: values[k] for k in keys})):
        raise Refused(sentence)
    if row_id is not None:
        return _shown(tx.change(table, row_id, version, values, now, "version_conflict_item"))
    return _shown(tx.insert(table, values, now, request_id))


def _effect(before: dict, after: dict) -> list[str]:
    """What a change does to the year's figures, in sentences."""
    said = []
    for label, figure, money in HEADLINES:
        was, now = figure(before), figure(after)
        if was != now:
            was, now = (rupees(was), rupees(now)) if money else (was, now)
            said.append(f"In {after['fy_label']} this changes {label} from {was} to {now}.")
    return said or [f"This changes no figure of {after['fy_label']}."]


def _dry(store, kind, values, row_id, version, fy: int, today: int, now: int, member=None,
         listed=()) -> dict:  # fmt: skip
    member = values.get("member_id", member)

    def run(tx):
        before = _gather(tx, member, fy, today, now)
        _save(tx, kind, values, row_id, version, None, now, listed=listed)
        raise _Undone(before, _gather(tx, member, fy, today, now))

    try:
        store.write(OWNER, run)
    except _Undone as undone:
        return {"kind": kind, "row": None,
                "effect": _effect(_chain(undone.before), _chain(undone.after))}  # fmt: skip
    raise AssertionError("a dry run writes nothing")  # pragma: no cover


def _remove(tx, kind: str, row_id: int, version: int) -> dict:
    table = INPUTS[kind][0]
    row = tx.get(table, row_id)
    if row is None:
        raise NotFound()
    if row["version"] != version:
        raise VersionConflict("version_conflict_item")
    tx.remove(table, row_id)
    return {"id": row_id}


@op("tax_get")
async def tax_get(ctx, message):
    return await _get(ctx, message, file=False)


@op("tax_pack")
async def tax_pack(ctx, message):
    """The journal's FY pack asks for the same paper over its own purpose (owner scope). It is
    printed and kept whole in the archive, so it is said as a file says it."""
    return await _get(ctx, message, file=True)


async def _get(ctx, message, file: bool):
    store, today = need(ctx), _today(ctx)
    fy, member, now = _year(message, today), maybe_whole(message, "member"), ctx.clock()
    reading, insights = _reading(ctx, fy), switch_on(ctx, "insights")
    return await answer(lambda: _paper(store, member, fy, today, now, reading, insights, file))


@op("tax_inputs")
async def tax_inputs(ctx, message):
    store, member, held = need(ctx), maybe_whole(message, "member"), _held_now(ctx)
    return await answer(lambda: store.read(OWNER, lambda tx: _inputs(tx, member, held)))


@op("tax_input_set")
async def tax_input_set(ctx, message):
    store, today, now = need(ctx), _today(ctx), ctx.clock()
    kind, row = message.get("kind"), message.get("row")
    if kind not in TAX_INPUT_KINDS:
        raise _bad("kind")
    if not isinstance(row, dict):
        raise _bad("row")
    values = _read_row(kind, row, today)
    row_id, version = maybe_whole(message, "id"), maybe_whole(message, "version")
    if (row_id is not None or kind in STANDING) and version is None:
        raise _bad("version")
    request_id = message.get("request_id")
    if request_id is not None and not (isinstance(request_id, str) and 0 < len(request_id) <= 64):
        raise _bad("request_id")
    listed = await _listed_names(ctx, values["isin"]) if kind == "equity_etf" else ()
    if message.get("dry_run") is True:
        fy, member = _year(message, today), maybe_whole(message, "member")
        return await answer(
            lambda: _dry(store, kind, values, row_id, version, fy, today, now, member, listed)
        )

    changed: list = []

    def save(tx):
        changed.clear()
        saved = _save(tx, kind, values, row_id, version, request_id, now, changed, listed)
        return {"kind": kind, "row": saved, "effect": []}

    return await answer(lambda: _logged(store.write(OWNER, save), changed))


def _logged(done: dict, changed: list) -> dict:
    """The audit line of a saved "counts for tax" change. It is called with the answer of
    ``store.write``, so it runs only after the commit; a save that raised never reaches it."""
    for line in changed:
        log.info("account %s of member %s now counts for tax as %s (was %s)", *line)
    return done


@op("tax_input_delete")
async def tax_input_delete(ctx, message):
    store, kind = need(ctx), message.get("kind")
    if kind not in TAX_INPUT_KINDS or kind in STANDING:
        raise _bad("kind")
    row_id, version = whole(message, "id"), whole(message, "version")
    return await answer(lambda: store.write(OWNER, lambda tx: _remove(tx, kind, row_id, version)))


# ---- the downloads -----------------------------------------------------------------------------
HEADER = "सुदर्शन · SUDARSHAN"
NOT_READ = (
    "Upstox's report for this year and segment is not read yet. Read it on the Upstox tab, then "
    "download it."
)
PLAIN = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
TERMS = {"short": "Short-term", "long": "Long-term"}
STATUS = {"ok": "Counted", "needs_fmv": "Needs the 31 Jan 2018 price",
          "unknown_cost": "No purchase record", "exempt_buyback": "Buyback, exempt"}  # fmt: skip
BUYBACK = {"exempt": "Exempt", "capital_gain": "Capital gain",
           "dividend_and_loss": "Taxed as a dividend; the cost a capital loss"}  # fmt: skip
BUCKETS = {"stcl": "Short-term capital loss", "ltcl": "Long-term capital loss",
           "business": "Business loss", "speculative": "Speculative loss"}  # fmt: skip
AGAINST = {"short": "Short-term gain", "long": "Long-term gain", "business": "F&O income",
           "speculative": "Intraday income"}  # fmt: skip
BLOCKS = (("non_speculative", "F&O and other derivatives"),
          ("speculative", "Intraday shares (speculative)"))  # fmt: skip
CHARGES = (("total", "Total"), ("brokerage", "Brokerage"), ("gst", "GST"), ("stt", "STT"),
           ("stamp_duty", "Stamp duty"), ("transaction", "Exchange transaction"),
           ("clearing", "Clearing"), ("ipft", "IPFT"), ("others", "Others"),
           ("sebi_turnover", "SEBI turnover fee"),
           ("demat_transaction", "Demat transaction"))  # fmt: skip


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text if PLAIN.fullmatch(text) else guard(text)


def _csv(rows: list[list[Any]]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerows([_cell(value) for value in row] for row in rows)
    return out.getvalue()


def _num(value: int | None, decimals: int, least: int = 0) -> str:
    """A whole number of 10^-decimals as plain text, its sign kept: -105025, 2 is "-1050.25"."""
    if value is None:
        return ""
    whole, part = divmod(abs(value), 10**decimals)
    digits = f"{part:0{decimals}d}".rstrip("0").ljust(least, "0")
    return ("-" if value < 0 else "") + (f"{whole}.{digits}" if digits else str(whole))


def _money(paise: int | None) -> str:
    return _num(paise, 2, 2)


def _iso(day: int | None) -> str:
    return "" if day is None else f"{day // 10000:04d}-{day // 100 % 100:02d}-{day % 100:02d}"


def _gains(pack: dict, names: dict, accounts: dict) -> list[list[Any]]:
    capital = pack["capital_gains"]
    tagged = [row["isin"] for row in pack["equity_etfs"]]
    rows = [["Sale day", "ISIN", "Name", "Account", "Bought", "Quantity", "Received", "Sale value",
             "Cost", "Expenses", "Gain", "Term", "Rate %", "Status", "31 Jan 2018 price used",
             "Expenses shared from the year's charges", "Buyback", "Equity ETF by your own tag",
             "To check: lots and holdings differ"]]  # fmt: skip
    every = (*capital["schedule"], *capital["needs_fmv"], *capital["unknown_cost"],
             *capital["exempt_buybacks"])  # fmt: skip
    for g in sorted(every, key=lambda g: (g["sale_day"], g["isin"], g["acquired_day"] or 0)):
        rows.append([
            _iso(g["sale_day"]), g["isin"], names.get(g["isin"], ""),
            accounts.get(g["account"], ""), _iso(g["acquired_day"]), _num(g["qty_u"], 6),
            _money(g["receipt_paise"]), _money(g["sale_paise"]), _money(g["cost_paise"]),
            _money(g["expenses_paise"]), _money(g["gain_paise"]), TERMS.get(g["term"], ""),
            _num(g["rate_bp"], 2), STATUS[g["status"]], "Yes" if g["fmv_used"] else "No",
            "Yes" if g["allocated"] else "No", BUYBACK.get(g["buyback"], ""),
            "Yes" if g["isin"] in tagged else "", "To check" if g.get("to_check") else "",
        ])  # fmt: skip
    tax = capital["indicative_tax"]
    if tagged:  # how many, for the CA to confirm, before the totals they are in
        said = [names.get(isin) or isin for isin in tagged]
        rows += [[], [equity_etfs(said)]]
    return rows + [[]] + [[label, _money(paise)] for label, paise in (
        ("Short-term gains", capital["st_gain_paise"]),
        ("Short-term losses", capital["st_loss_paise"]),
        ("Long-term gains", capital["lt_gain_paise"]),
        ("Long-term losses", capital["lt_loss_paise"]),
        ("Exemption used", capital["exemption"]["used_paise"]),
        ("Taxable short-term gain", capital["taxable"]["st_paise"]),
        ("Taxable long-term gain", capital["taxable"]["lt_paise"]),
        ("Tax at the special rates", tax["tax_paise"]),
        (f"Cess ({tax['cess_label']})", tax["cess_paise"]),
    )]  # fmt: skip


def _business(pack: dict, names: dict, accounts: dict) -> list[list[Any]]:
    business = pack["business"]
    rows = [["Bucket", "Line", "Count", "Amount", "Turnover"]]
    for key, label in BLOCKS:
        block = business[key]
        for kind, row in sorted(block["by_kind"].items()):
            rows.append([label, kind.capitalize(), row["count"], _money(row["gross_paise"]),
                         _money(row["turnover_paise"])])  # fmt: skip
        rows += [[label, "Gross", "", _money(block["gross_paise"]),
                  _money(block["turnover_paise"])],
                 [label, "Charges", "", _money(block["charges_paise"]), ""],
                 [label, "Net", "", _money(block["net_paise"]), ""]]  # fmt: skip
    rows += [[], ["Turnover method", business["turnover_method_label"]],
             ["Turnover", _money(business["turnover_paise"])]]  # fmt: skip
    rows += [["Check with your CA", flag] for flag in business["flags"]]
    if business["assumed_zero_count"]:
        rows.append(["Options taken as expired worthless", business["assumed_zero_count"]])
    for position in business["unknown_settlement"]:
        contract = position[2]
        rows.append(["No settlement price, left out", f"{contract[1]} {_iso(contract[2])}",
                     position[3], _num(position[5], 6)])  # fmt: skip
    if business["differs"]:
        rows += [[], ["Scrip", "Worked out here", "Upstox's report"]]
        rows += [[d["scrip"], _money(d["own_paise"]), _money(d["upstox_paise"])]
                 for d in business["differs"]]  # fmt: skip
    return rows


def _losses(pack: dict, names: dict, accounts: dict) -> list[list[Any]]:
    rows = [["Head", "Line", "Kind of loss", "Year of loss", "Against", "Usable to", "Amount",
             "Source"]]  # fmt: skip
    words = []
    for head, block in (("Capital gains", pack["capital_gains"]), ("Business", pack["business"])):
        for step in block["set_off"]:
            against = AGAINST[step["against"]]
            if step.get("rate_bp"):
                against += f" at {_num(step['rate_bp'], 2)}%"
            line = "Set off this year" if step["step"] == "same_year" else "Brought forward"
            rows.append([head, line, BUCKETS[step["bucket"]], fy_label(step["loss_fy"]), against,
                         "", _money(step["paise"]), ""])  # fmt: skip
        for key, line in (("carried", "Carried forward"), ("lapsed", "Lapsed"),
                          ("own_figures", "Worked out here, beside your own figure")):  # fmt: skip
            for r in block[key]:
                source = "You entered it" if r["source"] == "owner" else "Worked out here"
                rows.append([head, line, BUCKETS[r["bucket"]], fy_label(r["loss_fy"]), "",
                             fy_label(r["last_fy"]), _money(r["paise"]), source])  # fmt: skip
        words += block["set_off_words"]
    return rows + ([[], *[[w] for w in words]] if words else [])


def _dividends(pack: dict, names: dict, accounts: dict) -> list[list[Any]]:
    block = pack["dividends"]
    rows = [["Payer ISIN", "Name", "Expected", "Confirmed", "Counted for the year", "TDS likely"]]
    rows += [[p["isin"], p.get("name") or names.get(p["isin"], ""),
              _money(p.get("expected_paise")), _money(p.get("confirmed_paise")),
              _money(p.get("total_paise")), "Yes" if p.get("tds_likely") else "No"]
             for p in block["by_payer"]]  # fmt: skip
    rows += [[], ["Buyback receipts taxed as a dividend", _money(block["buyback_paise"])],
             ["Total", _money(block["total_paise"])]]  # fmt: skip
    if block.get("tds_expected_paise"):
        rows.append(
            ["Tax the companies likely deducted, about", _money(block["tds_expected_paise"])]
        )
    if block.get("unconfirmed_count"):
        rows.append(["Lines not confirmed yet, counted as expected", block["unconfirmed_count"]])
    if block.get("note"):
        rows += [[], [block["note"]]]
    if block.get("uncounted"):
        rows += [[], ["Not counted", block["uncounted_count"]], ["Payer ISIN", "Name", "Ex-date",
                                                                   "Why"]]  # fmt: skip
        rows += [[u["isin"], u.get("name") or names.get(u["isin"], ""), _iso(u["ex_day"]),
                  f"{u['words']}."] for u in block["uncounted"]]  # fmt: skip
    return rows


SCHEDULES = {"capital_gains": _gains, "business": _business, "losses": _losses,
             "dividends": _dividends}  # fmt: skip


def _labels(tx, taxpayer: int) -> tuple[str, dict, dict]:
    """The taxpayer's name, a name for each ISIN (the holding's own, else Upstox's scrip name)
    and each account's name."""
    member = tx.get("member", taxpayer) or {}
    accounts = {a["id"]: a["name"] for a in tx.rows("account")}
    return member.get("name") or "", _share_names(tx), accounts


def _paper_file(store, member, fy: int, schedule: str, today: int, now: int,
                insights: bool) -> dict:  # fmt: skip
    def run(tx):
        years = _gather(tx, member, fy, today, now)
        labels = _labels(tx, years[-1].taxpayer)
        return years, labels, _lot_check(tx, years, labels[1], today, now, insights)

    years, (who, names, accounts), check = store.read(OWNER, run)
    pack = _with_dividends(store, _checked(_chain(years), check, file=True), today, insights)
    title = f"{HEADER} · Tax working paper · {pack['fy_label']} · {who}"
    if pack["running"]:
        title += f" · year to date, as of {day_text(pack['as_of_day'])}"
    rows = [[title], [pack["note"]], [], *SCHEDULES[schedule](pack, names, accounts)]
    label = pack["fy_label"].replace(" ", "")
    name = f"SUDARSHAN_Tax_{label}_member{pack['taxpayer']}_{schedule}.csv"
    return {"filename": name, "text": "\ufeff" + _csv(rows)}


def _report_file(store, kind: str, fy: int, segment: str) -> dict:
    record = store.read(OWNER, lambda tx: tx.report_get(kind, fy, segment))
    if record is None or not record.get("payload"):
        raise NotFound(NOT_READ)
    payload = record["payload"]
    if kind == "trades":
        rows = [["Trade date", "Trade id", "Exchange", "Segment", "Side", "Scrip", "Symbol", "ISIN",
                 "Option type", "Strike", "Expiry", "Quantity", "Price", "Amount"]]  # fmt: skip
        rows += [[_iso(r["trade_date"]), r["trade_id"], r["exchange"], r["segment"],
                  r["transaction_type"], r["scrip_name"], r.get("symbol"), r.get("isin"),
                  r.get("option_type"), _num(r.get("strike_price_u"), 4, 2), _iso(r.get("expiry")),
                  _num(r["qty_u"], 6), _num(r["price_u"], 4, 2), _money(r["amount_paise"])]
                 for r in payload.get("rows") or []]  # fmt: skip
    else:
        rows = [["Scrip", "ISIN", "Type", "Quantity", "Buy date", "Buy average", "Buy amount",
                 "Sell date", "Sell average", "Sell amount", "Profit or loss"]]  # fmt: skip
        rows += [[r["scrip_name"], r.get("isin"), r["trade_type"], _num(r["qty_u"], 6),
                  _iso(r.get("buy_date")), _num(r["buy_average_u"], 4, 2),
                  _money(r["buy_amount_paise"]), _iso(r.get("sell_date")),
                  _num(r["sell_average_u"], 4, 2), _money(r["sell_amount_paise"]),
                  _money(r["pnl_paise"])] for r in payload.get("rows") or []]  # fmt: skip
        charges = payload.get("charges")
        if charges:
            rows += [[], ["Charges for the year", ""]]
            rows += [[label, _money(charges.get(f"{key}_paise")) or "not given"]
                     for key, label in CHARGES]  # fmt: skip
    partial = "" if record.get("state") == "ok" else "_partial"
    label = reports.fy_label(fy).replace(" ", "")
    return {"filename": f"SUDARSHAN_Upstox_{kind}_{label}_{segment}{partial}.csv",
            "text": _csv(rows)}  # fmt: skip


@op("tax_csv")
async def tax_csv(ctx, message):
    store, today = need(ctx), _today(ctx)
    fy, member, now = _year(message, today), maybe_whole(message, "member"), ctx.clock()
    schedule = message.get("schedule")
    if schedule not in TAX_SCHEDULES:
        raise ApiError(400, "bad_request", "Choose a schedule to download.", "schedule")
    insights = switch_on(ctx, "insights")
    return await answer(lambda: _paper_file(store, member, fy, schedule, today, now, insights))


@op("report_csv")
async def report_csv(ctx, message):
    store, today = need(ctx), _today(ctx)
    kind, fy = message.get("kind"), message.get("fy")
    segment = str(message.get("segment") or "").upper()
    if kind not in REPORT_KINDS:
        raise _bad("kind")
    if fy.__class__ is not int or not reports.year_ok(fy, today):
        raise ApiError(400, "bad_request", WORDS["tax_years"], "fy")
    if segment not in REPORT_SEGMENTS:
        raise ApiError(400, "bad_request", reports.WORDS["segment"], "segment")
    if kind == "pnl" and segment not in reports.PNL_SEGMENTS:
        raise ApiError(400, "bad_request", reports.WORDS["no_pnl_mf"], "segment")
    return await answer(lambda: _report_file(store, kind, fy, segment))
