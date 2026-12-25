"""An Excel workbook as the CSV text the formats read (M7.22, v0.26.0).

An ``.xlsx`` file is a zip of XML parts. This reads the cells of its first visible sheet that has
any and writes them out as CSV text, so that every format (generic.py, zerodha.py, exports.py)
takes an Excel file with the same columns and the same rules as its CSV. The standard library
only: no spreadsheet package is in the lock, and none is needed for the values of one sheet.

* **What is read.** The shown value of a cell: shared and in-cell text, numbers, a formula's last
  result, true and false, and an error such as #N/A as its text (the row then says it is no number).
  A number with a date format is written as YYYY-MM-DD, its time of day dropped, in the workbook's
  own day count (1900 or 1904). Any other number is written plainly to 15 digits, which is all
  that Excel keeps: a figure it stored as 1428.2499999999999 is 1428.25.
* **Rows keep their number**, blank ones too, so a sentence about row 12 means row 12 in Excel.
* **It is bounded before it is believed.** The file is at most ``IMPORT_MAX_FILE_BYTES``; the zip has
  at most ``MAX_PARTS`` parts, none encrypted, packed by deflate or not at all; a part that says
  it is larger than ``MAX_PART`` is not opened, and what it says is not believed either: it is
  unpacked a piece at a time and given up past ``MAX_PART`` bytes, and all of them together past
  ``MAX_TOTAL`` (a small file that unpacks to gigabytes stops there); a part that declares a
  document type or an entity is refused, so nothing in it can expand or point outside; and a sheet
  has at most ``MAX_ROWS`` rows with something in them and ``MAX_COLUMNS`` columns.
* **What is kept is counted as it is kept**, never after. Every cell can point at one long shared
  text, so the rows and columns alone bound nothing (5,020 x 100 cells of 2,000 characters are a
  gigabyte): the characters kept of a sheet are added up cell by cell and the sheet is refused
  past ``IMPORT_MAX_FILE_BYTES``, the size its CSV text may have. The same holds for every list
  made from a part: the sheets and links of the workbook (``MAX_SHEETS``), its styles and number
  formats (``MAX_STYLES``), its shared texts (``MAX_STRINGS`` of them, ``MAX_STRING_CHARS`` in
  all), and the text of one cell, which is dropped past ``MAX_CELL_CHARS`` as it arrives. A
  part is given up past ``MAX_ELEMENTS`` elements, so that the time is bounded too. A
  number in the file (a row, a style, a text's place) is read only when it is plain digits of a
  sensible length.
* Nothing is run, fetched or written: links, macros and formulas are not looked at.

Like the rest of ``imports/``, no I/O: the bytes arrive as an argument.
"""

from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
import zlib
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Context as Digits
from decimal import Decimal, InvalidOperation
from typing import NamedTuple
from xml.parsers import expat

from ..core import words
from ..core.kinds import IMPORT_MAX_FILE_BYTES, IMPORT_MAX_ROWS, WORDS
from .csvutil import BadFile

MAGIC = b"PK\x03\x04"
#: The older Excel file (.xls), and any workbook with a password on it.
OLD_MAGIC = b"\xd0\xcf\x11\xe0"
MAX_PARTS = 1_000
MAX_PART = 24 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
#: The elements of one part that are looked at. A full sheet (``MAX_ROWS`` x ``MAX_COLUMNS``
#: cells, each with its value and an in-cell text) has about 1.5 million.
MAX_ELEMENTS = 2_000_000
#: Sheets, and links to parts, a workbook may list (Excel itself has no need of more).
MAX_SHEETS = 500
#: Cell styles and number formats (Excel stops at 65,490 styles).
MAX_STYLES = 70_000
PIECE = 64 * 1024
#: The header and a few title rows more than an import may have.
MAX_ROWS = IMPORT_MAX_ROWS + 20
MAX_ROW_NUMBER = 4 * MAX_ROWS
MAX_COLUMNS = 100
MAX_CELL_CHARS = 2_000
MAX_STRINGS = 200_000
#: The characters of all the shared texts kept. A sheet's own may come to
#: IMPORT_MAX_FILE_BYTES; the rest is for the other sheets of the workbook.
MAX_STRING_CHARS = 8 * 1024 * 1024
#: The largest power of ten a cell's number may have (Excel's own largest is 1e308; no price,
#: quantity or day comes near 1e30).
MAX_EXPONENT = 30
#: The digits a number of the file's own (a row, a style, a text's place) may have.
MAX_DIGITS = 9
#: Number formats that show a date, of the ones Excel numbers itself (18 to 21 and 45 to 47 are
#: times of day).
DATE_FORMATS = {14, 15, 16, 17, 22, *range(27, 37), *range(50, 59)}
_DIGITS = Digits(prec=15)
_CELL = re.compile(r"([A-Z]{1,3})([0-9]{1,7})")
#: What a number format holds that is no format: quoted text, a colour or a condition, an escape.
_NOT_FORMAT = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.')


class Sheet(NamedTuple):
    """The CSV text of a sheet, and the sheet's name."""

    text: str
    name: str


class _Parts:
    """The parts of the zip, unpacked a piece at a time within the bounds."""

    def __init__(self, raw: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(raw))
            self.names = {info.filename: info for info in self.zip.infolist()}
        except (zipfile.BadZipFile, ValueError, OSError, NotImplementedError) as error:
            raise BadFile(words.XLSX_UNREADABLE) from error
        if len(self.names) > MAX_PARTS:
            raise BadFile(words.XLSX_TOO_LARGE)
        self.total = 0

    def feed(self, name: str, start: Callable, end: Callable, data: Callable) -> bool:
        """Parse one part; False when the workbook has none of that name."""
        info = self.names.get(name)
        if info is None:
            return False
        if info.flag_bits & 1:
            raise BadFile(words.XLSX_OLD)
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise BadFile(words.XLSX_UNREADABLE)
        # The size the part says it has: an honest large one is refused before a byte of it is
        # unpacked. A part that says less than it holds is stopped below, as it is read.
        if info.file_size > MAX_PART or self.total + info.file_size > MAX_TOTAL:
            raise BadFile(words.XLSX_TOO_LARGE)
        parser = expat.ParserCreate(namespace_separator="}")
        parser.buffer_text = True
        seen = [0]

        def opened(tag, attrs):
            # Time is bounded as memory is: a part of millions of empty elements packs to a
            # few kilobytes and would be looked at for most of a minute.
            seen[0] += 1
            if seen[0] > MAX_ELEMENTS:
                raise BadFile(words.XLSX_TOO_LARGE)
            start(_local(tag), {_local(key): value for key, value in attrs.items()})

        parser.StartElementHandler = opened
        parser.EndElementHandler = lambda tag: end(_local(tag))
        parser.CharacterDataHandler = data
        parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = _no_document_type
        read = 0
        try:
            with self.zip.open(info) as part:
                while piece := part.read(PIECE):
                    read += len(piece)
                    self.total += len(piece)
                    if read > MAX_PART or self.total > MAX_TOTAL:
                        raise BadFile(words.XLSX_TOO_LARGE)
                    parser.Parse(piece, False)
                parser.Parse(b"", True)
        except (expat.ExpatError, zipfile.BadZipFile, zlib.error, EOFError, OSError,
                NotImplementedError, RuntimeError) as error:  # fmt: skip
            raise BadFile(words.XLSX_UNREADABLE) from error
        return True


def _local(name: str) -> str:
    return name.rpartition("}")[2]


def _no_document_type(*_):
    raise BadFile(words.XLSX_UNREADABLE)


def _nothing(*_) -> None:
    pass


def _whole(text: str) -> int | None:
    """A number of the file's own as an int: plain digits, a sensible length; else None."""
    text = text.strip()
    if text.isascii() and text.isdigit() and len(text) <= MAX_DIGITS:
        return int(text)
    return None


# ---- the parts around the sheet ------------------------------------------------------------
def _sheets(parts: _Parts) -> tuple[list[tuple[str, str]], bool]:
    """The visible sheets in the workbook's order, as (name, part), and its 1904 day count."""
    listed: list[tuple[str, str]] = []
    targets: dict[str, str] = {}
    from_1904 = []

    def sheet(tag, attrs):
        if tag == "sheet" and attrs.get("state", "visible") == "visible":
            if len(listed) >= MAX_SHEETS:
                raise BadFile(words.XLSX_TOO_LARGE)
            listed.append((attrs.get("name", ""), attrs.get("id", "")))
        elif tag == "workbookPr" and attrs.get("date1904") in ("1", "true"):
            from_1904.append(True)

    def relation(tag, attrs):
        if tag == "Relationship" and attrs.get("TargetMode") != "External":
            if len(targets) >= MAX_PARTS:
                raise BadFile(words.XLSX_TOO_LARGE)
            targets[attrs.get("Id", "")] = attrs.get("Target", "")

    if not parts.feed("xl/workbook.xml", sheet, _nothing, _nothing):
        raise BadFile(words.XLSX_UNREADABLE)
    parts.feed("xl/_rels/workbook.xml.rels", relation, _nothing, _nothing)
    found = []
    for name, link in listed:
        target = targets.get(link)
        if target:
            path = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
            found.append((name, posixpath.normpath(path)))
    return found, bool(from_1904)


def _strings(parts: _Parts) -> list[str]:
    """The workbook's shared texts, each with its runs joined and its phonetic guide left out."""
    found: list[str] = []
    piece: list[str] = []
    state = {"text": False, "guide": 0, "piece": 0, "all": 0}

    def start(tag, _):
        if tag == "si":
            piece.clear()
            state["piece"] = 0
        elif tag == "rPh":
            state["guide"] += 1
        elif tag == "t" and not state["guide"]:
            state["text"] = True

    def end(tag):
        if tag == "t":
            state["text"] = False
        elif tag == "rPh":
            state["guide"] -= 1
        elif tag == "si":
            kept = "".join(piece)[:MAX_CELL_CHARS]
            state["all"] += len(kept)
            if len(found) >= MAX_STRINGS or state["all"] > MAX_STRING_CHARS:
                raise BadFile(words.XLSX_TOO_LARGE)
            found.append(kept)

    def data(text):
        # No more of one text is held than is kept of it.
        if state["text"] and state["piece"] < MAX_CELL_CHARS:
            piece.append(text)
            state["piece"] += len(text)

    parts.feed("xl/sharedStrings.xml", start, end, data)
    return found


def shows_a_date(code: str) -> bool:
    """Whether a number format written by hand shows a day: it has a day or a year in it."""
    return bool(re.search(r"[dy]", _NOT_FORMAT.sub("", code).lower()))


def _date_styles(parts: _Parts) -> set[int]:
    """The cell styles whose number format shows a date, by their place in the list."""
    codes: dict[int, str] = {}
    styles: list[int] = []
    inside: list[bool] = [False]

    def number(attrs) -> int:
        found = _whole(attrs.get("numFmtId", "0"))
        if found is None or len(codes) >= MAX_STYLES or len(styles) >= MAX_STYLES:
            raise BadFile(words.XLSX_TOO_LARGE if found is not None else words.XLSX_UNREADABLE)
        return found

    def start(tag, attrs):
        if tag == "numFmt":
            codes[number(attrs)] = attrs.get("formatCode", "")[:MAX_CELL_CHARS]
        elif tag == "cellXfs":
            inside[0] = True
        elif tag == "xf" and inside[0]:
            styles.append(number(attrs))

    def end(tag):
        if tag == "cellXfs":
            inside[0] = False

    parts.feed("xl/styles.xml", start, end, _nothing)
    return {
        at
        for at, number in enumerate(styles)
        if (shows_a_date(codes[number]) if number in codes else number in DATE_FORMATS)
    }


# ---- the cells -------------------------------------------------------------------------------
def _sized(value: Decimal) -> bool:
    """Whether a number is one a sheet can hold: finite, and of a size that is cheap to write
    out. ``1e9999999`` is neither a quantity nor a day, and its digits would be ten million."""
    return value.is_finite() and (value == 0 or abs(value.adjusted()) <= MAX_EXPONENT)


def day_of_serial(value: Decimal, from_1904: bool) -> str | None:
    """Excel's day number as YYYY-MM-DD; None for one that is no day of 1990 to 2200."""
    if not _sized(value):
        return None
    try:
        whole = int(value)
        first = date(1904, 1, 1) if from_1904 else date(1899, 12, 30)
        found = first + timedelta(days=whole)
    except (OverflowError, ValueError, InvalidOperation):
        return None
    return found.isoformat() if 1990 <= found.year <= 2200 else None


def plain(text: str) -> str:
    """A stored number as plain digits, to the 15 that Excel keeps: ``1.5E3`` is 1500."""
    try:
        value = Decimal(text)
    except InvalidOperation:
        return text
    if not _sized(value):
        return text
    written = format(_DIGITS.create_decimal(value), "f")
    return (written.rstrip("0").rstrip(".") if "." in written else written) or "0"


def _column(letters: str) -> int:
    found = 0
    for letter in letters:
        found = found * 26 + ord(letter) - 64
    return found - 1


class _Grid:
    """The rows of a sheet with something in them, as they are parsed."""

    def __init__(self, strings: list[str], dates: set[int], from_1904: bool):
        self.strings, self.dates, self.from_1904 = strings, dates, from_1904
        self.rows: dict[int, dict[int, str]] = {}
        self.number, self.at = 0, -1
        self.kind, self.style, self.taking, self.guide = "n", 0, False, 0
        self.text: list[str] = []
        #: The characters held of the cell being read, and those kept of the whole sheet (each
        #: cell with the comma its CSV gives it).
        self.held, self.chars = 0, 0

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if tag == "row":
            given = _whole(attrs.get("r", ""))
            self.number = self.number + 1 if given is None else given
            self.at = -1
        elif tag == "c":
            place = _CELL.fullmatch(attrs.get("r", ""))
            self.at = _column(place[1]) if place else self.at + 1
            self.kind, self.text, self.held = attrs.get("t", "n"), [], 0
            self.style = _whole(attrs.get("s", "0")) or 0
        elif tag == "rPh":
            self.guide += 1
        elif tag == "v" or (tag == "t" and self.kind == "inlineStr" and not self.guide):
            self.taking = True

    def data(self, text: str) -> None:
        if self.taking and self.held < MAX_CELL_CHARS + PIECE:  # no more than is kept
            self.text.append(text)
            self.held += len(text)

    def end(self, tag: str) -> None:
        if tag in ("v", "t"):
            self.taking = False
        elif tag == "rPh":
            self.guide -= 1
        elif tag == "c":
            shown = self.shown("".join(self.text)).strip()
            if shown:
                self.keep(shown)

    def keep(self, shown: str) -> None:
        if self.at >= MAX_COLUMNS:
            raise BadFile(words.XLSX_TOO_LARGE)
        if self.number > MAX_ROW_NUMBER or (
            self.number not in self.rows and len(self.rows) >= MAX_ROWS
        ):
            raise BadFile(words.import_too_many_rows(IMPORT_MAX_ROWS))
        shown = shown[:MAX_CELL_CHARS]
        row = self.rows.setdefault(self.number, {})
        # Counted as it is kept (review rv-money 2): the CSV text of these cells is at least
        # this long, and it is refused past the same size once written.
        self.chars += len(shown) - (len(row[self.at]) if self.at in row else -1)
        if self.chars > IMPORT_MAX_FILE_BYTES:
            raise BadFile(words.XLSX_TOO_LARGE)
        row[self.at] = shown

    def shown(self, text: str) -> str:
        if self.kind == "s":
            at = _whole(text)
            return self.strings[at] if at is not None and at < len(self.strings) else ""
        if self.kind == "b":
            return {"1": "TRUE", "0": "FALSE"}.get(text.strip(), "")
        if self.kind == "d":
            return text.strip()[:10]
        if self.kind != "n":  # in-cell text, a formula's text, an error
            return text
        text = text.strip()
        if text and self.style in self.dates:
            try:
                day = day_of_serial(Decimal(text), self.from_1904)
            except InvalidOperation:
                day = None
            if day is not None:
                return day
        return plain(text) if text else ""


def sheet_of(raw: bytes) -> Sheet:
    """The first visible sheet with something in it as CSV text; ``BadFile`` (a sentence for the
    owner) for a file that is no workbook, is too large, or has nothing in it."""
    if len(raw) > IMPORT_MAX_FILE_BYTES:
        raise BadFile(WORDS["import_too_big"])
    if raw.startswith(OLD_MAGIC):
        raise BadFile(words.XLSX_OLD)
    if not raw.startswith(MAGIC):
        raise BadFile(words.XLSX_UNREADABLE)
    parts = _Parts(raw)
    sheets, from_1904 = _sheets(parts)
    strings, dates = _strings(parts), _date_styles(parts)
    for name, part in sheets:
        grid = _Grid(strings, dates, from_1904)
        if not parts.feed(part, grid.start, grid.end, grid.data):
            continue
        if grid.rows:
            return Sheet(_csv(grid.rows), name)
    raise BadFile(words.XLSX_EMPTY)


def _csv(rows: dict[int, dict[int, str]]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    for number in range(1, max(rows) + 1):
        cells = rows.get(number, {})
        writer.writerow([cells.get(at, "") for at in range(max(cells) + 1)] if cells else [])
    text = out.getvalue()
    if len(text.encode("utf-8", "replace")) > IMPORT_MAX_FILE_BYTES:
        raise BadFile(words.XLSX_TOO_LARGE)
    return text
