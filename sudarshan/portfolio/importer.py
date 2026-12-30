"""Importing a file of entries into a tab, and exporting a tab (M7.22, design 4.11 steps 1-4).

* **Preview.** The file is parsed in memory (a module of imports/ for each format; an Excel
  workbook is first read into the CSV text of its sheet, imports/xlsx.py), checked
  against the tab as it is now, and stored as an ``import_batch`` with status ``preview``: the
  normalised rows (the entry each row means, its words, its duplicate key) and never the file. A
  preview older than 24 h is dropped the next time anyone previews or commits.
* **Commit.** Names the tab version the preview saw. In one IMMEDIATE transaction the version is
  checked, the new rows are checked against the ledger once more, every row is written with its
  ``batch_id`` and ``import_key`` (so the same trade cannot enter twice, whatever happens), the tab
  moves one version and the batch becomes ``committed``.
* **Undo** (``discard`` of a committed batch). Removes the batch's rows if the tab stays valid;
  otherwise it says which entry stands in the way. A batch still at ``preview`` is simply dropped.
* **Export.** The posted entries of a tab in the generic format (imports/generic.export). A
  listed share is written by its symbol, exchange and ISIN; a holding with no symbol (gold, a
  plot, a deposit, a fund kept without an ISIN) by its name, and it is read back by its name, as
  long as the book has a holding of that name. What the file does not carry is said in
  ``export.ENTRIES_NOTE`` and in the README: the list of holdings itself, the values typed for
  them, loans, drafts and a charges breakdown.

Everything is one store transaction on the store's writer thread, so a check and the write it
guards see the same rows. No clock: ``now`` arrives by name, in epoch milliseconds.
"""

from __future__ import annotations

import base64
import binascii
import dataclasses
from typing import Any

from sudarshan.portfolio.book import _ISIN, _entry_fields, _names, _writable_tab
from sudarshan.portfolio.core import words
from sudarshan.portfolio.core.days import day_of_instant
from sudarshan.portfolio.core.kinds import (
    HOLDING_KINDS,
    IMPORT_BASE64,
    IMPORT_DATE_ORDERS,
    IMPORT_FORMATS,
)
from sudarshan.portfolio.core.ledger import replay
from sudarshan.portfolio.core.model import BadEntry, Entry, Refusal
from sudarshan.portfolio.imports import exports, generic, xlsx, zerodha
from sudarshan.portfolio.imports.csvutil import BadFile
from sudarshan.portfolio.imports.preview import Context, Preview, RowProblem
from sudarshan.portfolio.joins import alike
from sudarshan.portfolio.store import (
    Invalid,
    NotFound,
    PortfolioStore,
    Refused,
    Scope,
    Tx,
    VersionConflict,
)
from sudarshan.tax.classify import is_equity_share

PREVIEW_TTL_MS = 24 * 3600 * 1000
FORMATS = {
    "generic": generic.preview,
    "zerodha": zerodha.preview,
    "trendlyne": exports.trendlyne,
    "tradingview": exports.tradingview,
}
WORDS = {
    "gone": "This import is no longer available. Choose the file again.",
    "changed": "This portfolio changed after the file was checked. Choose the file again.",
    "format": "Choose the kind of file from the list.",
    "account": "Choose the account the entries belong to from the list.",
    "name": "Give the file a name.",
    "date_order": words.IMPORT_DATE_ORDER,
    "nothing": "There is nothing new in this file to add.",
}
#: Two sentences of a row (the row's number is put in front of them, as for every row's problem).
NAME_AND_SYMBOL = (
    "{name} is both a listed symbol and a holding you named yourself. Add the exchange (NSE or "
    "BSE) to the row for the listed one, or rename your own holding."
)
NAME_TWICE = (
    "{name} is the name of more than one of your holdings. Rename one of them, then choose the "
    "file again."
)
OTHER_COMPANY = (
    "{name} is another company's symbol today: the ISIN in this row, {isin}, is not its own. Enter "
    "this trade by hand."
)
assert set(FORMATS) == set(IMPORT_FORMATS)


def _plain_name(name: str) -> str:
    """A holding's name as it is compared: without regard to case and spacing."""
    return " ".join(name.split()).casefold()


class Importer:
    def __init__(self, store: PortfolioStore, resolver: Any = None):
        self.store = store
        #: The master-contract reader (resolver.py): a share the book does not know is asked for
        #: there. Its ISIN may be an old one the book kept as an alias; else it joins the book.
        self.resolver = resolver

    # ---- step 1 and 2: upload, preview --------------------------------------------------------
    def preview(
        self,
        scope: Scope,
        tab_id: int,
        fmt: str,
        filename: str,
        text: str,
        account_id: int | None,
        *,
        now: int,
        encoding: str | None = None,
        date_order: str | None = None,
    ) -> dict[str, Any]:
        """``text`` is the file: as it is, or an Excel workbook as base64 (``encoding``), which is
        read into the same CSV text here, before the store's one thread is asked for.
        ``date_order`` is the owner's word on a file whose dates do not say which number is the
        day (``exports.file_order``); it is used only for such a file."""
        if fmt not in FORMATS:
            raise Invalid(WORDS["format"])
        if date_order is not None and date_order not in IMPORT_DATE_ORDERS:
            raise Invalid(WORDS["date_order"])
        if not isinstance(text, str) or not isinstance(filename, str) or not filename.strip():
            raise Invalid(WORDS["name"])
        sheet = None
        if encoding == IMPORT_BASE64:
            sheet = _workbook(text)
            text = sheet.text

        def run(tx: Tx):
            _drop_old(tx, now)
            tab = tx.get("tab", tab_id)
            if tab is None:
                raise NotFound()
            _writable_tab(tx, tab_id, tab["version"])
            result = _read(tx, tab_id, fmt, text, account_id, now, self.resolver, date_order)
            made = self._store(tx, tab, fmt, filename.strip()[:200], result, now)
            if sheet is not None:
                made["words"] = f"{_stopped(made['words'])} {words.import_sheet(sheet.name)}"
            return made

        return self._guard(self.store.write, scope, run)

    @staticmethod
    def _store(tx: Tx, tab: dict, fmt: str, filename: str, result: Preview, now: int) -> dict:
        rows = [
            {"row": r.row, "status": r.status, "words": r.words, "entry": r.entry, "key": r.key}
            for r in result.rows
        ]
        counts = {s: result.count(s) for s in ("new", "dup", "bad")}
        batch = tx.insert(
            "import_batch",
            {
                "tab_id": tab["id"],
                "format": fmt,
                "rows_total": len(rows),
                "rows_new": counts["new"],
                "rows_dup": counts["dup"],
                "rows_bad": counts["bad"],
                "preview": {"filename": filename, "rows": rows},
                "status": "preview",
                "tab_version": tab["version"],
            },
            now,
        )
        shown, more = result.listing()
        return {
            "batch_id": batch["id"],
            "format": fmt,
            "filename": filename,
            "rows_total": len(rows),
            "rows_new": counts["new"],
            "rows_dup": counts["dup"],
            "rows_bad": counts["bad"],
            "words": result.summary,
            "rows": shown,
            "truncated": more,
            "tab_version": tab["version"],
            "expires_at": now + PREVIEW_TTL_MS,
        }

    # ---- step 3: commit -------------------------------------------------------------------------
    def commit(self, scope: Scope, batch_id: int, version: int, *, now: int) -> dict[str, Any]:
        def run(tx: Tx):
            _drop_old(tx, now)
            batch = tx.get("import_batch", batch_id)
            if batch is None or batch["status"] != "preview":
                return None  # swept just now, or never there: the sweep must still be saved
            tab = _writable_tab(tx, batch["tab_id"], version)
            if batch["tab_version"] != version:
                raise VersionConflict("version_conflict")
            new = [r for r in batch["preview"]["rows"] if r["status"] == "new"]
            if not new:
                raise Invalid(WORDS["nothing"])
            start = tx.next_seq(tab["id"])
            made = []
            for place, found in enumerate(new):
                fields = _entry_fields(tx, found["entry"], now)
                made.append((fields, start + place, found["key"]))
            _check(tx, tab["id"], [Entry.of({**f, "seq": s}) for f, s, _ in made])
            for fields, seq, key in made:
                values = {**fields, "tab_id": tab["id"], "seq": seq, "source": "import"}
                tx.insert("activity", {**values, "batch_id": batch_id, "import_key": key}, now)
            moved = tx.bump_tab(tab["id"], version, now)
            tx.change("import_batch", batch_id, None, {"status": "committed"}, now)
            return {"batch_id": batch_id, "added": len(made), "tab_version": moved["version"]}

        done = self._guard(self.store.write, scope, run)
        if done is None:
            raise NotFound(WORDS["gone"])
        return done

    # ---- step 4: discard or undo ----------------------------------------------------------------
    def discard(
        self, scope: Scope, batch_id: int, version: int | None, *, now: int
    ) -> dict[str, Any]:
        def run(tx: Tx):
            _drop_old(tx, now)
            batch = tx.get("import_batch", batch_id)
            if batch is None or batch["status"] in ("discarded", "undone"):
                return None
            if batch["status"] == "preview":
                tx.change(
                    "import_batch", batch_id, None, {"status": "discarded", "preview": None}, now
                )
                return {
                    "batch_id": batch_id,
                    "status": "discarded",
                    "removed": 0,
                    "tab_version": None,
                }
            if version is None:
                raise Invalid(WORDS["changed"])
            tab = _writable_tab(tx, batch["tab_id"], version)
            mine = [r for r in tx.entries(tab["id"]) if r["batch_id"] == batch_id]
            _undo_check(tx, tab["id"], {r["id"] for r in mine})
            for row in mine:
                tx.remove("activity", row["id"])
            moved = tx.bump_tab(tab["id"], version, now)
            tx.change("import_batch", batch_id, None, {"status": "undone", "preview": None}, now)
            return {
                "batch_id": batch_id,
                "status": "undone",
                "removed": len(mine),
                "tab_version": moved["version"],
            }

        done = self._guard(self.store.write, scope, run)
        if done is None:
            raise NotFound(WORDS["gone"])
        return done

    @staticmethod
    def _guard(call, scope, run):
        try:
            return call(scope, run)
        except BadEntry as exc:
            raise Invalid(str(exc)) from exc

    # ---- export ---------------------------------------------------------------------------------
    def export(self, scope: Scope, tab_id: int, *, today: int) -> dict[str, str]:
        def run(tx: Tx):
            if tx.get("tab", tab_id) is None:
                raise NotFound()
            accounts = {a["id"]: a["name"] for a in tx.rows("account")}
            assets = {
                a["id"]: generic.AssetRef(
                    a["symbol"] or a["name"], a["exchange"] or "", a["isin"] or ""
                )
                for a in tx.rows("asset")
            }
            return generic.export(tx.entries(tab_id), accounts, assets, tab_id, today)

        return self.store.read(scope, run).wire()


# ---- helpers ---------------------------------------------------------------------------------
def _workbook(text: str) -> xlsx.Sheet:
    try:
        return xlsx.sheet_of(base64.b64decode(text, validate=True))
    except binascii.Error:
        raise Invalid(words.XLSX_UNREADABLE) from None
    except BadFile as bad:
        raise Invalid(str(bad)) from None


def _other_company(row: str, known: Any) -> bool:
    """Whether a row's ISIN says that the share its symbol finds is another company's: a symbol can
    pass to one. A split or a new face value gives a company's share a new ISIN, which ``alike``
    knows. A fund's changes with its fund house while the symbol stays, so two funds are not told
    apart here. A cell that holds no ISIN ("-", "NA", a BSE code) says nothing."""
    row, known = row.strip().upper(), str(known or "").upper()
    if not _ISIN.match(row) or not known or row == known or alike(row, known):
        return False
    return is_equity_share(row) or is_equity_share(known)


def _stopped(line: str) -> str:
    return line if line.endswith(".") else f"{line}."


def _drop_old(tx: Tx, now: int) -> None:
    """Previews older than 24 h are dropped; committed batches keep their row (the undo needs it)."""
    for batch in tx.rows("import_batch", status="preview"):
        if batch["created_at"] < now - PREVIEW_TTL_MS:
            tx.remove("import_batch", batch["id"])


def _read(
    tx: Tx, tab_id: int, fmt: str, text: str, account_id: int | None, now: int,
    resolver: Any = None, date_order: str | None = None,
) -> Preview:  # fmt: skip
    accounts = {a["id"]: a["name"] for a in tx.rows("account") if not a["system"]}
    if account_id is not None and account_id not in accounts:
        raise Invalid(WORDS["account"])
    names, decimals = _names(tx)
    holding_names = dict(names.assets)
    names = dataclasses.replace(names, assets=holding_names)
    holdings = {a["id"] for a in tx.rows("asset") if a["kind"] in HOLDING_KINDS}
    isins = {a["id"]: a["isin"] for a in tx.rows("asset")}

    def book_asset(kind: str, value: str) -> int | None:
        alias = tx.find_alias(kind, value.strip().upper()) if value.strip() else None
        return alias["asset_id"] if alias and alias["asset_id"] in holdings else None

    def by_symbol(symbol: str, isin: str) -> int | None:
        """The holding the book keeps under a symbol, unless the row's ISIN is another company's."""
        found = book_asset("symbol", symbol)
        return None if _other_company(isin, isins.get(found)) else found

    # A holding with no symbol of its own (gold, a plot, a deposit the owner typed; a fund kept
    # without an ISIN) is written to an export by its name, so it is read back by its name.
    named: dict[str, list[int]] = {}
    for asset in tx.rows("asset"):
        if asset["id"] in holdings and not asset["symbol"]:
            named.setdefault(_plain_name(asset["name"]), []).append(asset["id"])

    asked: dict[tuple[str, str, str], Any] = {}

    def ask(kind: str, value: str, place: str) -> Any:
        """One question to the master contract, asked once a file. An unreadable one knows nothing."""
        if (kind, value, place) not in asked:
            try:
                by_isin = kind == "isin"
                found = (
                    resolver.by_key(f"{place}_EQ|{value}")
                    if by_isin
                    else resolver.find(value, place)
                )
            except Exception:  # an unreadable master contract only means "not found"
                found = None
            asked[kind, value, place] = found
        return asked[kind, value, place]

    def listing_of(symbol: str, exchange: str, isin: str) -> Any:
        """The listed share a row names, or None: by its ISIN, which stays with a company whose
        symbol has changed since the trade, then by its symbol, unless another company has it now."""
        if resolver is None:
            return None
        places = (exchange.strip().upper(),) if exchange.strip() else ("NSE", "BSE")
        for kind, cell in (("isin", isin), ("symbol", symbol)):
            for place in places if cell.strip() else ():
                found = ask(kind, cell.strip().upper(), place)
                if found is not None and (kind == "isin" or not _other_company(isin, found.isin)):
                    return found
        return None

    def join(listing: Any) -> int:
        """A share the book does not have yet joins it, on no portfolio until a row of it is added,
        as one that is chosen on the Add sheet does. (Every such row was refused as "not in today's
        instrument list", so a first tradebook could not come in at all.) It joins before the row's
        duplicate key is made, which holds the asset's id."""
        row = tx.insert(
            "asset",
            {
                "kind": "listed", "name": listing.name, "exchange": listing.exchange,
                "symbol": listing.symbol, "isin": listing.isin, "instrument_key": listing.key,
                "tick_size_u": listing.tick_size_u, "asset_class": "equity", "resolved_at": now,
            },
            now,
        )  # fmt: skip
        for kind, value in (("symbol", listing.symbol), ("isin", listing.isin)):
            if value and not tx.find_alias(kind, value):
                tx.add_alias(row["id"], kind, value, now)
        holdings.add(row["id"])
        holding_names[row["id"]] = row["name"]
        isins[row["id"]] = listing.isin
        return row["id"]

    def resolve(symbol: str, exchange: str, isin: str) -> int | None:
        found = by_symbol(symbol, isin) or book_asset("isin", isin)
        # A name is tried only for a row that says nothing else: an exchange or an ISIN means a
        # listed share, whatever the owner has called a holding of his own.
        bare = bool(symbol.strip()) and not exchange.strip() and not isin.strip()
        own = named.get(_plain_name(symbol), []) if bare else []
        if found is not None:
            if own and found not in own:
                # A row that could mean either is not guessed: the ledger would be another one.
                raise RowProblem(NAME_AND_SYMBOL.format(name=words.shown(symbol)))
            return found
        listing = listing_of(symbol, exchange, isin)
        if own:
            if listing is not None:  # the share is not in the book yet, and still it is one
                raise RowProblem(NAME_AND_SYMBOL.format(name=words.shown(symbol)))
            if len(own) > 1:
                raise RowProblem(NAME_TWICE.format(name=words.shown(symbol)))
            return own[0]
        if listing is None:
            if isin.strip() and (
                book_asset("symbol", symbol) is not None
                or listing_of(symbol, exchange, "") is not None
            ):
                raise RowProblem(
                    OTHER_COMPANY.format(name=words.shown(symbol), isin=words.shown(isin))
                )
            return None
        # Not in the book by name: the book may hold the listing's ISIN (an old one kept as an
        # alias) under another symbol, or the listing's symbol under an ISIN from before a split.
        kept = book_asset("isin", listing.isin) if listing.isin else None
        if kept is None:
            kept = by_symbol(listing.symbol, listing.isin or "")
        return kept if kept is not None else join(listing)

    rows = tx.entries(tab_id)
    ctx = Context(
        today=day_of_instant(now),
        resolve=resolve,
        accounts=accounts,
        default_account=account_id,
        existing=tuple(Entry.of(r) for r in rows if r["status"] == "posted"),
        keys={r["import_key"]: day_of_instant(r["created_at"]) for r in rows if r["import_key"]},
        names=names,
        decimals=decimals,
        date_order=date_order,
    )
    try:
        return FORMATS[fmt](text, ctx)
    except BadFile as bad:
        raise Invalid(str(bad)) from None


def _check(tx: Tx, tab_id: int, added: list[Entry]) -> None:
    """The tab's ledger with the new rows in, or Refused in the ledger's words."""
    entries = [Entry.of(r) for r in tx.entries(tab_id)]
    entries += [dataclasses.replace(e, id=-(n + 1)) for n, e in enumerate(added)]
    names, decimals = _names(tx)
    try:
        replay(entries, names=names, decimals=decimals)
    except Refusal as refusal:
        stuck = refusal.entry_id if refusal.entry_id and refusal.entry_id > 0 else None
        facts = refusal.facts
        text = words.import_clash(
            names.asset(facts.get("asset_id")),
            facts["kind"],
            facts["day"],
            refusal.reason,
            names.unit(facts.get("asset_id")),
        )
        raise Refused(text, entry_id=stuck, reason=refusal.reason) from refusal


def _undo_check(tx: Tx, tab_id: int, drop: set[int]) -> None:
    """The tab without the batch's rows must still replay; if not, the entry that depends on them."""
    entries = [Entry.of(r) for r in tx.entries(tab_id) if r["id"] not in drop]
    names, decimals = _names(tx)
    try:
        replay(entries, names=names, decimals=decimals)
    except Refusal as refusal:
        facts = refusal.facts
        unit = names.unit(facts.get("asset_id"))
        later = words.NOUNS[facts["kind"]]
        text = (
            f"Removing this import would leave the {later} on {words.date(facts['day'])} without "
            f"the {unit} of {names.asset(facts.get('asset_id'))} it needs. "
            f"Delete or change that {later} first."
        )
        raise Refused(text, entry_id=refusal.entry_id, reason=refusal.reason) from refusal
