"""M7.22 (v0.26.0): Excel workbooks, and the exports of a TradingView and a Trendlyne portfolio.

The workbooks are built here part by part, as Excel writes them: no real file of anybody's is in
the tree. A workbook is worth nothing until it is bounded, so half of these are about files made
to do harm: a zip that unpacks to gigabytes, an entity that expands, a sheet with a million rows.
"""

from __future__ import annotations

import base64
import dataclasses
import io
import time
import tracemalloc
import zipfile
from decimal import Decimal

import pytest
from test_portfolio_import import context
from test_portfolio_import_ops import NOW, OWNER, scenario_of
from test_portfolio_tab_ops import clean

from sudarshan.portfolio.core import kinds, words
from sudarshan.portfolio.imports import exports, generic, xlsx
from sudarshan.portfolio.imports.csvutil import BadFile

MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
LINKS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
#: Style 0 is General; 1 is Excel's own date (14); 2 a date written by hand; 3 a time of day (20);
#: 4 a number with a colour and the letter d only inside quotes.
STYLES = (
    f'{HEAD}<styleSheet {MAIN}><numFmts count="2">'
    '<numFmt numFmtId="164" formatCode="[$-409]dd\\-mmm\\-yyyy;@"/>'
    '<numFmt numFmtId="165" formatCode="[Red]#,##0.00&quot; day&quot;"/></numFmts>'
    '<cellStyleXfs count="1"><xf numFmtId="14"/></cellStyleXfs><cellXfs count="5">'
    '<xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="20"/>'
    '<xf numFmtId="165"/></cellXfs></styleSheet>'
)


def sheet(rows: str) -> str:
    return f"{HEAD}<worksheet {MAIN}><sheetData>{rows}</sheetData></worksheet>"


def workbook(sheets, *, strings=(), date1904=False, extra=None, rels=None, drop=()) -> bytes:
    """An .xlsx: ``sheets`` are (name, XML of the sheet, state)."""
    listed = "".join(
        f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}" state="{state}"/>'
        for n, (name, _, state) in enumerate(sheets, start=1)
    )
    links = rels or "".join(
        f'<Relationship Id="rId{n}" Type="worksheet" Target="worksheets/sheet{n}.xml"/>'
        for n in range(1, len(sheets) + 1)
    )
    properties = '<workbookPr date1904="1"/>' if date1904 else ""
    parts = {
        "[Content_Types].xml": f"{HEAD}<Types/>",
        "xl/workbook.xml": f"{HEAD}<workbook {MAIN} {LINKS}>{properties}<sheets>{listed}</sheets>"
        "</workbook>",
        "xl/_rels/workbook.xml.rels": f"{HEAD}<Relationships>{links}</Relationships>",
        "xl/styles.xml": STYLES,
        "xl/sharedStrings.xml": f"{HEAD}<sst {MAIN}>{''.join(strings)}</sst>",
    }
    parts |= {f"xl/worksheets/sheet{n}.xml": xml for n, (_, xml, _) in enumerate(sheets, start=1)}
    parts |= extra or {}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as made:
        for name, body in parts.items():
            if name not in drop:
                made.writestr(name, body)
    return out.getvalue()


def book_of(rows: str, **more) -> bytes:
    return workbook([("Entries", sheet(rows), "visible")], **more)


def text(value: str) -> str:
    return f"<si><t>{value}</t></si>"


def refused(raw: bytes) -> str:
    with pytest.raises(BadFile) as caught:
        xlsx.sheet_of(raw)
    return str(caught.value)


# ---- what a workbook says --------------------------------------------------------------------
STRINGS = [
    text("Date"), text("Action"), text("Symbol"), text("Quantity"), text("Price"),
    text("Account"), text("Note"), text("BUY"),
    # A text in two runs, with a phonetic guide that is not part of it.
    '<si><r><t>RELI</t></r><r><rPr/><t xml:space="preserve">ANCE</t></r><rPh sb="0" eb="1"><t>x</t></rPh></si>',
    text("Zerodha"), text("long, and &quot;kept&quot;"),
]  # fmt: skip
#: 46296 is 1 Oct 2026 in the 1900 count; .39 of a day is 09:21. 1000.4499999999999 is how Excel
#: stores 1000.45. Row 3 is blank, and row 4's quantity is a formula with its last result.
ROWS = (
    '<row r="1">' + "".join(f'<c r="{c}1" t="s"><v>{n}</v></c>' for n, c in enumerate("ABCDEFG"))
    + '</row><row r="2"><c r="A2" s="1"><v>46296.39</v></c><c r="B2" t="s"><v>7</v></c>'
    '<c r="C2" t="s"><v>8</v></c><c r="D2"><v>10</v></c><c r="E2" s="4"><v>1000.4499999999999</v></c>'
    '<c r="F2" t="s"><v>9</v></c><c r="G2" t="s"><v>10</v></c></row>'
    '<row r="4"><c r="A4" s="2"><v>46300</v></c><c r="B4" t="inlineStr"><is><t>BUY</t></is></c>'
    '<c r="C4" t="str"><f>UPPER("reliance")</f><v>RELIANCE</v></c><c r="D4"><f>2+3</f><v>5</v></c>'
    '<c r="E4"><v>1.1E3</v></c><c r="F4" t="s"><v>9</v></c><c r="H4" t="e"><v>#N/A</v></c></row>'
)  # fmt: skip
SAID = (
    "Date,Action,Symbol,Quantity,Price,Account,Note\r\n"
    '2026-10-01,BUY,RELIANCE,10,1000.45,Zerodha,"long, and ""kept"""\r\n'
    "\r\n"
    "2026-10-05,BUY,RELIANCE,5,1100,Zerodha,,#N/A\r\n"
)


def test_the_first_visible_sheet_with_something_in_it_is_read_as_its_csv():
    raw = workbook(
        [("Old", sheet('<row r="1"><c r="A1"><v>1</v></c></row>'), "hidden"),
         ("Empty", sheet('<row r="9"><c r="A9" s="1"/></row>'), "visible"),
         ("Entries", sheet(ROWS), "visible"),
         ("Later", sheet('<row r="1"><c r="A1"><v>2</v></c></row>'), "visible")],
        strings=STRINGS,
    )  # fmt: skip
    assert xlsx.sheet_of(raw) == xlsx.Sheet(SAID, "Entries")


def test_a_workbook_gives_the_same_preview_as_its_csv():
    """The generic reader on both: same rows, same numbers, same duplicate keys."""
    raw = book_of(ROWS.replace('<c r="H4" t="e"><v>#N/A</v></c>', ""), strings=STRINGS)
    ctx = context()
    typed = SAID.replace(",,#N/A", ",").replace("Zerodha", "zerodha")
    from_sheet, from_csv = (generic.preview(t, ctx) for t in (xlsx.sheet_of(raw).text, typed))
    assert from_sheet == from_csv
    assert [(r.row, r.status) for r in from_sheet.rows] == [(2, "new"), (4, "new")]
    assert from_sheet.rows[0].entry["price_u"] == 10_004_500


@pytest.mark.parametrize(
    ("given", "want"),
    [("10", "10"), ("1428.2499999999999", "1428.25"), ("1.5E3", "1500"), ("5.0000000000000003E-2",
     "0.05"), ("-3.10", "-3.1"), ("0", "0"), ("0.0", "0"), ("123456789012", "123456789012"),
     ("nan", "nan"), ("x", "x")],
)  # fmt: skip
def test_a_stored_number_is_written_as_excel_shows_it(given, want):
    assert xlsx.plain(given) == want


def test_a_day_number_is_a_day_in_either_count():
    assert xlsx.day_of_serial(Decimal("46296.99"), False) == "2026-10-01"
    assert xlsx.day_of_serial(Decimal("44834"), True) == "2026-10-01"  # 1,462 days fewer
    for no_day in ("0", "2", "9999999999", "-5"):
        assert xlsx.day_of_serial(Decimal(no_day), False) is None
    raw = book_of('<row r="1"><c r="A1" s="1"><v>44834</v></c></row>', date1904=True)
    assert xlsx.sheet_of(raw).text == "2026-10-01\r\n"


@pytest.mark.parametrize(
    ("code", "want"),
    [("dd/mm/yyyy", True), ("[$-409]d-mmm-yy;@", True), ("yyyy", True), ("General", False),
     ("#,##0.00", False), ("[Red]0.00", False), ('0.00" days"', False), ("h:mm:ss", False),
     ("\\d0", False)],
)  # fmt: skip
def test_a_format_shows_a_day_only_when_it_has_one(code, want):
    assert xlsx.shows_a_date(code) is want


# ---- files made to do harm -------------------------------------------------------------------
def test_a_small_file_that_unpacks_to_a_large_one_is_given_up_on_the_way():
    """400 MB of blanks pack into under 900 KB. The reader stops at its bound and never holds more
    than a few pieces of it."""
    blanks = sheet(" " * (400 * 1024 * 1024))
    raw = book_of("", extra={"xl/worksheets/sheet1.xml": blanks})
    del blanks
    assert len(raw) < kinds.IMPORT_MAX_FILE_BYTES
    tracemalloc.start()
    began = time.monotonic()
    assert refused(raw) == words.XLSX_TOO_LARGE
    took, (_, peak) = time.monotonic() - began, tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert took < 10 and peak < 16 * 1024 * 1024


def test_the_bound_is_of_all_the_parts_together():
    big = f"{HEAD}<sst {MAIN}>{' ' * (20 * 1024 * 1024)}</sst>"
    rows = sheet(" " * (20 * 1024 * 1024))
    raw = book_of("", extra={"xl/sharedStrings.xml": big, "xl/worksheets/sheet1.xml": rows})
    assert refused(raw) == words.XLSX_TOO_LARGE


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_part_that_declares_an_entity_is_refused_unread(encoding):
    laughs = (
        f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE x [<!ENTITY a "ha">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c SYSTEM "file:///etc/hostname">]>'
        f'<worksheet {MAIN}><sheetData><row r="1"><c r="A1" t="str"><v>&b;&c;</v></c></row>'
        "</sheetData></worksheet>"
    ).encode(encoding)
    for part in ("xl/worksheets/sheet1.xml", "xl/workbook.xml", "xl/sharedStrings.xml"):
        assert refused(book_of(ROWS, extra={part: laughs})) == words.XLSX_UNREADABLE


def test_more_rows_columns_and_parts_than_an_import_has_are_refused():
    row = '<row r="{n}"><c r="A{n}"><v>1</v></c></row>'
    many = "".join(row.format(n=n) for n in range(1, xlsx.MAX_ROWS + 3))
    assert refused(book_of(many)) == words.import_too_many_rows(kinds.IMPORT_MAX_ROWS)
    far = row.format(n=1) + row.format(n=1_048_576)
    assert refused(book_of(far)) == words.import_too_many_rows(kinds.IMPORT_MAX_ROWS)
    wide = '<row r="1"><c r="XFD1"><v>1</v></c></row>'
    assert refused(book_of(wide)) == words.XLSX_TOO_LARGE
    parts = {f"xl/media/{n}": b"" for n in range(xlsx.MAX_PARTS)}
    assert refused(book_of(ROWS, extra=parts)) == words.XLSX_TOO_LARGE


def test_a_sheet_whose_every_cell_is_one_long_text_is_refused_as_it_is_read():
    """Review rv-money 2: 1,500 rows of 100 cells, each pointing at one shared text of 2,000
    characters, are a 300 KB file and 300 MB of cells. The old reader kept them all and looked at
    the size once the CSV text was written (971 MB at its peak); the count now runs as cells are
    kept."""
    names = [f"{chr(65 + n // 26 - 1) if n >= 26 else ''}{chr(65 + n % 26)}" for n in range(100)]
    rows = "".join(
        f'<row r="{r}">' + "".join(f'<c r="{n}{r}" t="s"><v>0</v></c>' for n in names) + "</row>"
        for r in range(1, 1501)
    )
    raw = book_of(rows, strings=[text("x" * 2000)])
    assert len(raw) < kinds.IMPORT_MAX_FILE_BYTES
    tracemalloc.start()
    try:
        assert refused(raw) == words.XLSX_TOO_LARGE
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 48 * 1024 * 1024  # the sheet's own XML, never the cells it stands for


def test_a_sheet_of_the_size_an_import_may_have_is_read_and_one_cell_more_is_not():
    cell = "y" * 1799  # with its comma, 1,800 characters: 500 of them are the 900,000 allowed
    rows = "".join(f'<row r="{r}"><c r="A{r}" t="inlineStr"><is><t>{cell}</t></is></c></row>'
                   for r in range(1, 501))  # fmt: skip
    assert refused(book_of(rows)) == words.XLSX_TOO_LARGE  # 500 line ends more than the limit
    assert xlsx.sheet_of(book_of(rows[: rows.index('<row r="500">')])).text.count("\r\n") == 499
    twice = '<row r="1">' + '<c r="A1" t="inlineStr"><is><t>z</t></is></c>' * 5 + "</row>"
    assert xlsx.sheet_of(book_of(twice)).text == "z\r\n"  # a cell written again counts once


def test_every_list_made_from_a_part_has_its_bound():
    many = [(f"S{n}", sheet(ROWS), "visible") for n in range(xlsx.MAX_SHEETS + 1)]
    assert refused(workbook(many, strings=STRINGS)) == words.XLSX_TOO_LARGE
    links = "".join(f'<Relationship Id="x{n}" Target="worksheets/sheet1.xml"/>'
                    for n in range(xlsx.MAX_PARTS + 1))  # fmt: skip
    assert refused(book_of(ROWS, rels=links)) == words.XLSX_TOO_LARGE
    styles = (f"{HEAD}<styleSheet {MAIN}><cellXfs>" + '<xf numFmtId="0"/>' * (xlsx.MAX_STYLES + 1)
              + "</cellXfs></styleSheet>")  # fmt: skip
    assert refused(book_of(ROWS, extra={"xl/styles.xml": styles})) == words.XLSX_TOO_LARGE
    long = text("x" * xlsx.MAX_CELL_CHARS)
    texts = [long] * (xlsx.MAX_STRING_CHARS // xlsx.MAX_CELL_CHARS + 1)
    assert refused(book_of(ROWS, strings=texts)) == words.XLSX_TOO_LARGE
    assert xlsx.sheet_of(book_of(ROWS, strings=[*STRINGS, *texts[:-1]])).name == "Entries"


def test_a_sheet_of_millions_of_empty_cells_is_given_up(monkeypatch):
    """6 million ``<c/>`` are a 24 KB file and were looked at for 25 seconds; the bridge waits 15."""
    monkeypatch.setattr(xlsx, "MAX_ELEMENTS", 5_000)
    assert refused(book_of('<row r="1">' + "<c/>" * 5_000 + "</row>")) == words.XLSX_TOO_LARGE
    assert xlsx.sheet_of(book_of(ROWS, strings=STRINGS)).name == "Entries"
    assert xlsx.MAX_ELEMENTS * 4 < xlsx.MAX_PART  # reached before a part's own size is


def test_a_part_that_says_it_is_too_large_is_not_unpacked():
    raw = book_of(ROWS, extra={"xl/worksheets/sheet1.xml": " " * (xlsx.MAX_PART + 1)})
    assert len(raw) < 100_000
    parts = xlsx._Parts(raw)
    with pytest.raises(BadFile) as caught:
        parts.feed("xl/worksheets/sheet1.xml", print, print, print)
    assert str(caught.value) == words.XLSX_TOO_LARGE and parts.total == 0


@pytest.mark.parametrize("number", ["1e9999999", "-1E+99999999", "1e-9999999", "9" * 400])
def test_a_number_no_sheet_holds_is_text_and_costs_nothing(number):
    """As a day (style 1) its ten million digits were worked out, for minutes; as a plain number
    it ended the read with an error that was no sentence."""
    rows = f'<row r="1"><c r="A1" s="1"><v>{number}</v></c><c r="B1"><v>{number}</v></c></row>'
    began = time.monotonic()
    assert xlsx.sheet_of(book_of(rows)).text == f"{number},{number}\r\n"
    assert time.monotonic() - began < 2


def test_a_row_style_or_text_number_that_is_no_plain_number_is_passed_over():
    digits = "9" * 5000  # more digits than Python turns into a number
    rows = (
        f'<row r="\u00b2"><c r="A1" s="\u00b2" t="s"><v>0</v></c><c t="s"><v>\u00b2</v></c></row>'
        f'<row r="{digits}"><c s="{digits}" t="s"><v>1</v></c><c t="s"><v>{digits}</v></c></row>'
    )
    assert xlsx.sheet_of(book_of(rows, strings=STRINGS)).text == "Date\r\nAction\r\n"
    styles = f'{HEAD}<styleSheet {MAIN}><cellXfs><xf numFmtId="{digits}"/></cellXfs></styleSheet>'
    assert refused(book_of(ROWS, extra={"xl/styles.xml": styles})) == words.XLSX_UNREADABLE


def test_what_is_no_workbook_says_what_to_do():
    good = book_of(ROWS, strings=STRINGS)
    assert refused(b"PK\x03\x04" + b"\x00" * 50) == words.XLSX_UNREADABLE
    assert refused(good[: len(good) // 2]) == words.XLSX_UNREADABLE
    assert refused(b"date,action\n") == words.XLSX_UNREADABLE
    assert refused(b"\xd0\xcf\x11\xe0" + b"\x00" * 50) == words.XLSX_OLD
    assert refused(b"\x00" * (kinds.IMPORT_MAX_FILE_BYTES + 1)) == kinds.WORDS["import_too_big"]
    assert refused(book_of(ROWS, drop=("xl/workbook.xml",))) == words.XLSX_UNREADABLE
    assert refused(book_of("")) == words.XLSX_EMPTY
    broken = book_of("", extra={"xl/worksheets/sheet1.xml": "<worksheet><sheetData>"})
    assert refused(broken) == words.XLSX_UNREADABLE
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_LZMA) as made:  # packed as Excel never does
        made.writestr("xl/workbook.xml", "<workbook/>")
    assert refused(out.getvalue()) == words.XLSX_UNREADABLE


def test_a_link_out_of_the_workbook_is_never_followed():
    links = '<Relationship Id="rId1" Type="worksheet" TargetMode="External" Target="http://x.invalid/a"/>'
    assert refused(book_of(ROWS, rels=links)) == words.XLSX_EMPTY
    up = '<Relationship Id="rId1" Type="worksheet" Target="../../../../etc/hostname"/>'
    assert refused(book_of(ROWS, rels=up)) == words.XLSX_EMPTY  # no such part in the file


def test_five_thousand_rows_are_read_in_time():
    row = (
        '<row r="{n}"><c r="A{n}" s="1"><v>46296</v></c><c r="B{n}" t="s"><v>7</v></c>'
        '<c r="C{n}" t="s"><v>8</v></c><c r="D{n}"><v>{n}</v></c><c r="E{n}"><v>100.25</v></c></row>'
    )
    rows = ROWS[: ROWS.index('<row r="2">')] + "".join(row.format(n=n) for n in range(2, 5002))
    raw = book_of(rows, strings=STRINGS)
    began = time.monotonic()
    found = xlsx.sheet_of(raw)
    assert time.monotonic() - began < 5  # the bridge waits 15 seconds for an import
    assert found.text.count("\r\n") == 5001


# ---- TradingView ------------------------------------------------------------------------------
def world():
    """RELIANCE, M&M and BAJAJ-AUTO are in the book; the one account takes every row."""
    known = {"RELIANCE": 1, "INE002A01018": 1, "M&M": 2, "BAJAJ-AUTO": 3}
    asked = []

    def resolve(symbol, exchange, isin):
        asked.append((symbol, exchange, isin))
        return known.get(symbol.upper()) or known.get(isin.upper())

    ctx = context(resolve=resolve, today=20261026)
    return ctx, asked


def entries(preview):
    return [
        (r.entry["kind"], r.entry["trade_date"], r.entry["asset_id"], r.entry["qty_u"],
         r.entry["price_u"], r.entry["amount_paise"], r.entry.get("charges_paise"))
        for r in preview.rows if r.status == "new"
    ]  # fmt: skip


TV = (
    "Symbol,Side,Qty,Fill Price,Commission,Closing Time\n"
    "$CASH,Deposit,50000,,,2026-10-01 09:00:00\n"
    "NSE:RELIANCE,Buy,10,1000.5,20,2026-10-01 09:20:05\n"
    "NSE:M_M,buy,5,3000,,2026-10-05T10:00:00Z\n"
    "BSE:BAJAJ_AUTO,Buy,1,9000,0,2026-10-05\n"
    "NSE:RELIANCE,Sell,4,1100,20.25,2026-10-06 14:00:00\n"
    "NSE:RELIANCE,Dividend,10,5,,2026-10-07 00:00:00\n"
    "NASDAQ:AAPL,Buy,1,200,1,2026-10-07 20:00:00\n"
)


def test_a_tradingview_portfolio_s_transactions():
    ctx, asked = world()
    got = exports.tradingview(TV, ctx)
    u = 1_000_000
    assert entries(got) == [
        ("BUY", 20261001, 1, 10 * u, 10_005_000, 1_000_500, 2_000),
        ("BUY", 20261005, 2, 5 * u, 30_000_000, 1_500_000, None),
        ("BUY", 20261005, 3, 1 * u, 90_000_000, 900_000, None),
        ("SELL", 20261006, 1, 4 * u, 11_000_000, 440_000, 2_025),
    ]
    assert ("M&M", "NSE", "") in asked and ("BAJAJ-AUTO", "BSE", "") in asked
    said = {r.row: r.words for r in got.rows if r.status == "bad"}
    assert said == {
        2: "Row 2: Cash put in or taken out is not an entry here. The row is left out.",
        7: "Row 7: 'Dividend' is not a purchase or a sale. Only those are read from this file; "
        "enter this one in the tab yourself.",
        8: "Row 8: 'NASDAQ:AAPL' is not a share on NSE or BSE, so it cannot be entered here.",
    }
    assert got.unused == ()
    # The same file again adds nothing: each row has the key it had.
    again = exports.tradingview(TV, context(
        resolve=ctx.resolve, today=20261026, keys={r.key: 20261026 for r in got.additions()},
    ))  # fmt: skip
    assert [r.status for r in again.rows if r.status != "bad"] == ["dup"] * 4


TV_HEAD = "Symbol,Side,Qty,Fill Price,Commission,Closing Time\n"
TL_HEAD = "NSE Code,Transaction Type,Date,Qty.,Price (Rs.)\n"


def dated(site, days, **more):
    ctx, _ = world()
    ctx = dataclasses.replace(ctx, **more)
    if site == "tradingview":
        rows = "".join(f"RELIANCE,Buy,1,100,,{day}\n" for day in days)
        return exports.tradingview(TV_HEAD + rows, ctx)
    return exports.trendlyne(TL_HEAD + "".join(f"RELIANCE,Buy,{day},1,100\n" for day in days), ctx)


@pytest.mark.parametrize("site", ["tradingview", "trendlyne"])
def test_the_dates_of_a_file_say_which_number_is_the_day(site):
    """One date over 12 settles every date of the file: no question, and no row refused."""
    got = dated(site, ("03/04/2026", "04/04/2026 09:20", "25/04/2026"))
    assert [r.entry["trade_date"] for r in got.rows] == [20260403, 20260404, 20260425]
    got = dated(site, ("03-04-2026", "04-25-2026", "2026-04-26", "7 Apr 2026", "05/05/2026"))
    assert [r.entry["trade_date"] for r in got.rows] == [
        20260304, 20260425, 20260426, 20260407, 20260505,
    ]  # fmt: skip


@pytest.mark.parametrize("site", ["tradingview", "trendlyne"])
def test_a_file_whose_dates_cannot_tell_is_asked_about_and_never_guessed(site):
    """Review rv-money 7: 03/04/2026 in a Trendlyne file was read day first with no question;
    only a TradingView file was asked about (row by row, with no way to answer)."""
    days = ("03/04/2026", "2026-04-06", "05/05/2026", "09-04-2026 10:15:00")
    with pytest.raises(BadFile) as asked:
        dated(site, days)
    assert str(asked.value) == (
        "The dates in this file can be read two ways: '03/04/2026' is 3 Apr 2026 with the day "
        "first or 4 Mar 2026 with the month first, and no date in the file settles it. Under "
        '"Dates in the file" choose "Day first" or "Month first", then choose the file again.'
    )
    got = dated(site, days, date_order="dmy")
    assert [r.entry["trade_date"] for r in got.rows] == [20260403, 20260406, 20260505, 20260409]
    got = dated(site, days, date_order="mdy")
    assert [r.entry["trade_date"] for r in got.rows] == [20260304, 20260406, 20260505, 20260904]
    # What the file says goes before what was chosen for an earlier file.
    got = dated(site, ("03/04/2026", "25/04/2026"), date_order="mdy")
    assert [r.entry["trade_date"] for r in got.rows] == [20260403, 20260425]
    # Nothing to ask where no date could be two days.
    got = dated(site, ("05/05/2026", "2026-04-06", "7 Apr 2026"))
    assert [r.status for r in got.rows] == ["new", "new", "new"]


def test_a_file_with_dates_of_both_kinds_is_read_date_by_date():
    got = dated("trendlyne", ("25/04/2026", "04/25/2026", "03/04/2026", "31/31/2026"))
    assert [r.status for r in got.rows] == ["new", "new", "bad", "bad"]
    assert [r.entry["trade_date"] for r in got.rows[:2]] == [20260425, 20260425]
    assert got.rows[2].words == f"Row 4: {words.row_day_unclear('03/04/2026')}"
    assert got.rows[3].words == f"Row 5: {words.row_date('31/31/2026')}"


# ---- Trendlyne ---------------------------------------------------------------------------------
TL = (
    "My portfolio\n"
    "Transactions up to 26-10-2026,,,,,,,,\n"
    "\n"
    "Stock Name,NSE Code,ISIN,Transaction Type,Date,Qty.,Price (Rs.),Brokerage,Other Charges,Sector\n"
    'Reliance,RELIANCE,INE002A01018,Buy,01-10-2026,"1,000","1,428.25",20,5.50,Oil\n'
    "Mahindra,M&M,,Purchase,5 Oct 2026,3,3000.123456,,,Autos\n"
    'Reliance,RELIANCE,INE002A01018,Sold,06/10/2026,-400,"₹1,500.00",20,,Oil\n'
    "Reliance,RELIANCE,INE002A01018,Bonus,07-10-2026,100,0,,,Oil\n"
)


def test_a_trendlyne_portfolio_s_transactions_under_their_title():
    ctx, _ = world()
    with pytest.raises(BadFile):  # every date up to the 12th: which number is the day is asked
        exports.trendlyne(TL, ctx)
    got = exports.trendlyne(TL, dataclasses.replace(ctx, date_order="dmy"))
    u = 1_000_000
    assert entries(got) == [
        ("BUY", 20261001, 1, 1000 * u, 14_282_500, 142_825_000, 2_550),
        # 3 x 3,000.123456 = 9,000.370368: the amount is of the price as written.
        ("BUY", 20261005, 2, 3 * u, 30_001_235, 900_037, None),
        ("SELL", 20261006, 1, 400 * u, 15_000_000, 60_000_000, 2_000),
    ]
    assert got.rows[1].words == (
        "Row 6: The price is kept as 3000.1235; the amount is worked out from the price as written."
    )
    assert got.rows[3].words.startswith("Row 8: 'Bonus' is not a purchase or a sale.")
    assert got.unused == ("sector",) and "Not used: sector." in got.summary


def test_a_total_of_charges_is_not_added_to_its_parts():
    head = "Symbol,Type,Date,Quantity,Price,Brokerage,Total Charges\n"
    got = exports.trendlyne(f"{head}RELIANCE,B,2026-10-01,1,100,20,27.50\n", world()[0])
    assert entries(got)[0][-1] == 2_750


def test_a_sheet_of_purchases_with_no_side_and_a_list_of_holdings():
    ctx, _ = world()
    bought = "Stock,NSE Code,Buy Date,Quantity,Buy Price\nReliance,RELIANCE,2026-10-01,2,1000\n"
    assert entries(exports.trendlyne(bought, ctx))[0][:3] == ("BUY", 20261001, 1)
    # No day at all: what is held, not what was done. Nothing is dated for him.
    for site, read in (("Trendlyne", exports.trendlyne), ("TradingView", exports.tradingview)):
        with pytest.raises(BadFile) as caught:
            read("Symbol,Quantity,Average Price,LTP\nRELIANCE,2,1000,1100\n", ctx)
        assert str(caught.value) == (
            "No table of trades was found in this file: it has no 'date' column. In "
            f"{site}, export the portfolio's transactions, not its holdings, and choose that file."
        )
    with pytest.raises(BadFile) as caught:  # a day that does not say what was done on it
        exports.trendlyne("Symbol,Date,Quantity,Price\nRELIANCE,2026-10-01,2,1000\n", ctx)
    assert "no 'buy or sell' column" in str(caught.value)


@pytest.mark.parametrize(
    ("cell", "want"),
    [("1,428.25", "1428.25"), ("₹ 1,42,825", "142825"), ("Rs. 5", "5"), ("INR 7.5", "7.5"),
     ("-4", "-4"), ("−4", "-4"), (".5", "0.5"), ("1,2,3", None), ("", None), ("-", None),
     ("ten", None), ("1e5", None), ("9" * 31, None)],
)  # fmt: skip
def test_a_number_as_these_sites_write_one(cell, want):
    from fractions import Fraction

    assert exports.exact(cell) == (None if want is None else Fraction(want))


def test_every_new_sentence_is_a_trader_s():
    from test_portfolio_contract import _A_STATUS_CODE, _FORBIDDEN_WORDS

    for sentence in (
        words.XLSX_UNREADABLE, words.XLSX_OLD, words.XLSX_TOO_LARGE, words.XLSX_EMPTY,
        words.ROW_CASH, words.import_not_export("Trendlyne", ["date"]), words.row_not_a_trade(""),
        words.row_not_a_trade("Split"), words.row_other_market("X:Y"),
        words.row_day_unclear("03/04/2026"), words.row_price_kept(1), words.import_sheet("Sheet1"),
        words.import_date_order("03/04/2026", 20260403, 20260304), words.IMPORT_DATE_ORDER,
    ):  # fmt: skip
        assert sentence.isascii() and not _FORBIDDEN_WORDS.search(sentence), sentence
        assert not _A_STATUS_CODE.search(sentence), sentence


# ---- through the sealed API ----------------------------------------------------------------------
@scenario_of
async def test_a_workbook_is_previewed_and_added_like_any_file(rig):
    raw = book_of(ROWS.replace('<c r="H4" t="e"><v>#N/A</v></c>', ""), strings=STRINGS)
    sent = {"id": rig.tab["id"], "format": "generic", "filename": "trades.xlsx",
            "text": base64.b64encode(raw).decode(), "encoding": kinds.IMPORT_BASE64}  # fmt: skip
    data = (await rig.call("import_preview", **sent))["data"]
    assert (data["rows_new"], data["rows_bad"]) == (2, 0)
    assert data["words"] == "2 new. Read from the sheet 'Entries'."
    done = await rig.call("import_commit", id=data["batch_id"], version=data["tab_version"])
    assert done["data"]["added"] == 2
    kept = rig.book.activities_list(OWNER, rig.tab["id"])["items"]
    assert sorted(e["trade_date"] for e in kept) == [20261001, 20261005]
    # Neither the workbook nor its text is kept.
    batch = rig.svc.store.read(OWNER, lambda tx: tx.get("import_batch", data["batch_id"]))
    assert "sheet" not in str(batch["preview"]) and batch["format"] == "generic"
    again = (await rig.call("import_preview", **sent))["data"]
    assert (again["rows_new"], again["rows_dup"]) == (0, 2)
    for bad in ("not base64!", base64.b64encode(b"PK\x03\x04 broken").decode()):
        answer = clean(await rig.call("import_preview", **{**sent, "text": bad}))
        assert answer["code"] == "bad_request" and answer["message"] == words.XLSX_UNREADABLE


@scenario_of
async def test_the_owners_word_on_the_dates_goes_with_the_file(rig):
    text = "NSE Code,Transaction Type,Date,Qty.,Price (Rs.)\nRELIANCE,Buy,03/04/2026,1,100\n"
    sent = {"id": rig.tab["id"], "format": "trendlyne", "filename": "tl.csv", "text": text,
            "account_id": rig.account["id"]}  # fmt: skip
    asked = clean(await rig.call("import_preview", **sent))
    assert asked["code"] == "bad_request" and asked["message"] == words.import_date_order(
        "03/04/2026", 20260403, 20260304
    )
    for order, day in (("dmy", 20260403), ("mdy", 20260304)):
        data = (await rig.call("import_preview", **sent, date_order=order))["data"]
        assert [row["entry"]["trade_date"] for row in data["rows"]] == [day], order
    for bad in ("ymd", "", 1, ["dmy"]):
        answer = clean(await rig.call("import_preview", **sent, date_order=bad))
        assert answer["code"] == "bad_request" and answer["message"] == words.IMPORT_DATE_ORDER


def test_the_phone_names_the_choice_as_the_sentence_does():
    from test_portfolio_contract import TYPES_TS

    sheet = (TYPES_TS.parent / "sheets" / "ImportSheet.tsx").read_text(encoding="utf-8")
    assert f"DATES_LABEL = '{words.IMPORT_DATES_LABEL}'" in sheet
    for key, said in words.IMPORT_DATE_ORDER_WORDS.items():
        assert f"{key}: '{said} (" in sheet


def test_a_workbook_at_the_limit_fits_the_seal():
    import json

    from cryptography.fernet import Fernet

    body = {"op": "import_preview", "nonce": "0" * 32, "args": {
        "id": 1, "filename": "x" * 200, "encoding": "base64",
        "text": base64.b64encode(b"\xff" * kinds.IMPORT_MAX_FILE_BYTES).decode(),
    }}  # fmt: skip
    sealed = Fernet(Fernet.generate_key()).encrypt(json.dumps(body).encode())
    assert len(sealed) < kinds.IMPORT_MAX_BYTES


assert NOW  # the rig's day: 26 Oct 2026
