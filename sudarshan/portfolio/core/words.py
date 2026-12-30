"""The owner's words for dates, money and quantities, and for what the ledger says (M7.20, M7.26).

Every sentence is built from integers, with Indian digit grouping (1,42,825.00) as the phone's
en-IN numbers have, and says what is wrong and what to do about it, never a code. The words are
here and not in the engines so that one rule has one sentence: the ledger, the dry run, the import
preview and the entry form all use these.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .kinds import IMPORT_ACTIONS, PRICE_SCALE, QTY_SCALE, WORDS
from .money import unit_price_u

RUPEE = chr(0x20B9)
#: Between the parts of one line ("... at 1,510.00 · gain 1,234.00").
DOT = " " + chr(0xB7) + " "
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

#: What each kind of entry is called in a sentence.
NOUNS = {
    "BUY": "purchase",
    "SELL": "sale",
    "RIGHTS": "rights purchase",
    "DIVIDEND": "dividend",
    "INTEREST": "interest entry",
    "FEE": "fee",
    "TRANSFER": "transfer",
    "SPLIT": "split",
    "BONUS": "bonus",
}
#: What a field is called when a form is missing it or has too much of it.
LABELS = {
    "account_id": "an account",
    "to_account_id": "a second account",
    "asset_id": "an asset",
    "qty_u": "a quantity",
    "price_u": "a price",
    "amount_paise": "an amount",
    "charges_paise": "charges",
    "tds_paise": "TDS",
    "value_paise": "a value",
    "ratio_num": "a ratio",
    "ratio_den": "a ratio",
    "lot_date": "an original purchase date",
}


def group_in(number: int) -> str:
    """Digits in the Indian grouping: 1428250 -> "14,28,250"."""
    text = str(abs(number))
    if len(text) > 3:
        head, tail = text[:-3], text[-3:]
        groups = []
        while head:
            groups.append(head[-2:])
            head = head[:-2]
        text = ",".join([*reversed(groups), tail])
    return f"-{text}" if number < 0 else text


def date(day: int) -> str:
    """20250312 -> "12 Mar 2025"."""
    return f"{day % 100} {MONTHS[day // 100 % 100 - 1]} {day // 10000}"


def date_short(day: int, today: int) -> str:
    """A day without its year when it is this year's: "28 Oct", or "28 Oct 2025"."""
    text = date(day)
    return text.rpartition(" ")[0] if day // 10000 == today // 10000 else text


def rupees(paise: int) -> str:
    """142825 -> "₹1,428.25"; a loss is "-₹500.00"."""
    whole, part = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}{RUPEE}{group_in(whole)}.{part:02d}"


def price(price_u: int) -> str:
    """A price with two decimals, or the four it needs: "₹1,428.25", "₹45.6789"."""
    whole, part = divmod(abs(price_u), PRICE_SCALE)
    decimals = f"{part:04d}".rstrip("0").ljust(2, "0")
    return f"{'-' if price_u < 0 else ''}{RUPEE}{group_in(whole)}.{decimals}"


def quantity(qty_u: int) -> str:
    """10 shares -> "10"; 109.459 fund units -> "109.459"."""
    whole, part = divmod(abs(qty_u), QTY_SCALE)
    decimals = f"{part:06d}".rstrip("0")
    sign = "-" if qty_u < 0 else ""
    return f"{sign}{group_in(whole)}" + (f".{decimals}" if decimals else "")


@dataclass(frozen=True, slots=True)
class Names:
    """What the owner calls the accounts and holdings a sentence names, by id.

    ``units`` says what one unit of a holding is ("shares" unless it is "units" or "grams").
    """

    accounts: Mapping[int, str] = field(default_factory=dict)
    assets: Mapping[int, str] = field(default_factory=dict)
    units: Mapping[int, str] = field(default_factory=dict)

    def account(self, account_id: int | None) -> str:
        return self.accounts.get(account_id) or "The account"

    def asset(self, asset_id: int | None) -> str:
        return self.assets.get(asset_id) or "this holding"

    def unit(self, asset_id: int | None) -> str:
        return self.units.get(asset_id) or "shares"


def short_of_units(
    names: Names,
    kind: str,
    account_id: int,
    asset_id: int,
    day: int,
    have_qty_u: int,
    want_qty_u: int,
) -> str:
    """A sale or a transfer of more than the account holds that day."""
    holds = "no" if have_qty_u == 0 else quantity(have_qty_u)
    what = "a sale" if kind == "SELL" else "a transfer"
    return (
        f"{names.account(account_id)} holds {holds} {names.asset(asset_id)} on {date(day)}, "
        f"so {what} of {quantity(want_qty_u)} cannot be saved. Add the missing purchase first."
    )


def not_held(names: Names, kind: str, account_id: int | None, asset_id: int, day: int) -> str:
    """A split or a bonus on a holding that the account does not hold on that day."""
    who = "No account holds" if account_id is None else f"{names.account(account_id)} holds no"
    return (
        f"{who} {names.asset(asset_id)} on {date(day)}, so a {NOUNS[kind]} cannot be saved. "
        "Check the date, or add the missing purchase first."
    )


def fraction_left(names: Names, account_id: int, asset_id: int, left_qty_u: int) -> str:
    """A split that would leave part of a share (or less than the asset's smallest unit)."""
    return (
        f"This split would leave {quantity(left_qty_u)} {names.unit(asset_id)} in "
        f"{names.account(account_id)}. Record the sale of the fraction first, then the split."
    )


#: What the XIRR line says when it has no figure (design 4.7, X4): nothing was paid in or nothing is
#: worth anything; or the money in and out has no single yearly rate (it paid in, took out at a
#: profit and then lost the lot).
XIRR_NEEDS_A_PURCHASE = "Return needs at least one purchase and a value."
XIRR_NO_RATE = "These purchases and sales do not give a single yearly return."
#: The time-weighted return waits for closing prices for two days.
TWR_NEEDS_PRICES = "TWR needs closing prices for at least two days."


def xirr_later(day: int) -> str:
    """The XIRR is a year of money away: "XIRR appears after one year (from 1 May 2027)."."""
    return f"XIRR appears after one year (from {date(day)})."


def twr_since(day: int) -> str:
    """The label of a time-weighted return: "TWR since 3 Nov 2026"."""
    return f"TWR since {date(day)}"


#: The daily value chart waits for closing prices (design 5.6).
SERIES_WAITING = "Daily history starts once every holding here has a closing price."


def series_from(day: int) -> str:
    """Where the daily history begins when it cannot begin with the tab (design 5.6)."""
    return f"Daily history from {date(day)}, the first day every holding here had a closing price."


#: What goes with every index comparison, and what goes with one that is only approximate (design
#: 4.7): the index is a price index, and it may not have been able to pay every withdrawal.
DIVIDENDS_NOT_INCLUDED = "Dividends not included"
INDEX_COULD_NOT_PAY = (
    "The index could not have paid every withdrawal; the comparison is approximate."
)


def index_starts(label: str, day: int) -> str:
    """The index has no closing price for the day of some entry or for the start of the TWR."""
    return f"{label} prices start {date(day)}; this comparison needs every entry after that."


def index_missing(label: str) -> str:
    """No closing price of the index has been downloaded yet."""
    return f"{label} prices are not available yet; the comparison appears when they are."


def stats_on(count: int, day: int) -> str:
    """What beta and correlation rest on (design p7 9.2): "On 60 trading days to 13 Nov 2026"."""
    return f"On {count} trading days to {date(day)}"


def stats_after(need: int, ready_day: int) -> str:
    """Too few days yet for beta and correlation, and the day there will be enough."""
    return f"Shown after {need} trading days (from {date(ready_day)})"


def stats_flat(label: str) -> str:
    """The index closed at one level on every day read, so there is nothing to compare with."""
    return f"{label} did not move on these days, so there is no beta yet."


STATS_TAB_FLAT = "This tab's value did not move on these days, so there is no correlation yet."


# ---- risk and X-ray (M7.32; design p7 4.7, 9.3) ----
RISK_NEEDS_YEAR = "Not yet: needs a year of daily history."
RISK_NO_FALL = "No fall from a high yet."
RISK_NO_SWING = "The value did not move on these days, so there is no ratio yet."
RISK_NO_DOWN_DAY = "No losing day yet, so there is no Sortino ratio."
RISK_SET_EXPENSES = "Set your monthly expenses to check this"


def _hundredths(pct_text: str) -> int:
    """A figure of four decimals in hundredths, half up, its sign kept: "22.5650" -> 2257."""
    count = int(pct_text.replace(".", "").lstrip("-"))
    hundredths = count // 100 + (count % 100 >= 50)
    return -hundredths if pct_text.startswith("-") else hundredths


def _said(hundredths: int) -> str:
    """Hundredths as a sentence says them; a whole number stays whole: 1500 -> "15"."""
    sign, whole = ("-" if hundredths < 0 else ""), abs(hundredths)
    if whole % 100 == 0:
        return f"{sign}{whole // 100}"
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def _two(pct_text: str) -> str:
    """A figure of four decimals as a sentence says it, to two, half up: "22.5650" -> "22.57";
    one that is whole stays whole: "15.0000" -> "15"."""
    return _said(_hundredths(pct_text))


def risk_days_more(need: int, have: int) -> str:
    """A risk figure waits for ``need`` day returns and has ``have``."""
    return f"Shown after {need} trading days of closing values: {need - have} more to go."


def risk_basis(day: int) -> str:
    """What every risk figure rests on: never the tick, always the closing values."""
    return f"On closing values up to {date(day)}."


def risk_over(label: str, weight_pct: str, limit_pct: str, *, sector: bool) -> str:
    """One holding, or one sector tag, is a larger share than the owner's limit."""
    what = f"The sector {label}" if sector else label
    # Review L2: a share only just above the limit never reads as the limit itself ("15.0040"
    # against 15 is said as 15.01, never 15); every other figure is rounded half up as ever.
    limit = _hundredths(limit_pct)
    weight = max(_hundredths(weight_pct), limit + 1)
    return f"{what} is {_said(weight)}% of what is held here, above your {_said(limit)}% limit."


def risk_untagged(weight_pct: str) -> str:
    return f"Untagged: {_two(weight_pct)}%; tag them to check sectors."


def risk_months(months: str, target: int, enough: bool) -> str:
    """How long the cash-like value lasts at the owner's monthly expenses, against his target."""
    if enough:
        return f"Covers {_two(months)} months of your expenses: at or above your target of {target}."
    # Review L2: below the target it never reads as the target ("5.9999" is 5.99, never 6).
    below = min(_hundredths(months), target * 100 - 1)
    return f"Covers {_said(below)} months of your expenses; your target is {target}."


def risk_typed(count: int) -> str:
    """Said beside the volatility when a tab holds values the owner types (review L1): between
    two typed values a holding counts as unchanged, so the swings read steadier than they are."""
    held = (
        "1 holding here has a typed value"
        if count == 1
        else f"{count} holdings here have typed values"
    )
    return f"{held}; days without a new value count as no change, so the swings read steadier."


#: The Upstox account in the risk figures (v0.26.0): its shares come from the closing records.
RISK_UPSTOX_NONE = (
    "Your Upstox shares are not in these figures yet: there is no closing record of them. "
    "SUDARSHAN takes one after the close of each trading day on which Upstox answers."
)
RISK_UPSTOX_NO_VALUE = (
    "The fall and the swings leave your Upstox shares out for now: no closing record of them is "
    "complete yet. The next one is taken after the close of a trading day."
)
#: How many shares a sentence names before it counts the rest.
RISK_NAMED = 6


def risk_upstox(as_of_day: int) -> str:
    """Which closing record the quantities of the Upstox account are from."""
    return (
        f"Your Upstox shares are those of its closing record of {date(as_of_day)}; what you buy "
        "or sell after it shows from the next record."
    )


def risk_upstox_from(from_day: int) -> str:
    """From which day the Upstox account is part of the figures that rest on daily values."""
    return (
        f"In the fall and the swings your Upstox shares count from {date(from_day)}, the first "
        "day with a complete closing record."
    )


def risk_upstox_trades(since: int) -> str:
    """The money between two records is Upstox's share trades: unread, there is no return."""
    return (
        "The fall and the swings leave your Upstox shares out for now: Upstox's share trades "
        f"since {date(since)} are not read in full yet. Open Trades on the Upstox tab, choose "
        "this year and the EQ segment, and read them."
    )


#: The owner's choice on an own tab that holds a share the Upstox account holds too, word for
#: word on the Risk page. Off, the tab is another account and both are added.
RISK_SAME_TAB = "This tab lists my Upstox shares too: count them once"


def _listed(names: Sequence[str]) -> str:
    """The first names of a list and how many more there are, as a sentence says them."""
    shown, more = list(names[:RISK_NAMED]), len(names) - RISK_NAMED
    if more > 0:
        shown.append(f"{more} more")
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else shown[0]


def risk_both(names: Sequence[str], tab: str, once: bool) -> str:
    """The shares one own tab and the Upstox account both hold, and which way they are counted:
    added (an own tab is another account) unless the owner said the tab lists the same shares."""
    listed, one = _listed(names), len(names) == 1
    are, each = ("is", "it") if one else ("are", "each")
    if once:
        return (
            f"{listed} {are} in your tab {tab} and at Upstox. You said this tab lists your "
            f"Upstox shares too, so {each} is counted once, with the larger of the two "
            "quantities."
        )
    return (
        f"{listed} {are} in your tab {tab} and at Upstox. Both are added: a tab of your own "
        f"counts as another account. If {tab} only repeats your Upstox shares, turn on "
        f'"{RISK_SAME_TAB}" for it.'
    )


#: The same choice for the mutual funds (D27), word for word on the page: on until he says that
#: the tab's units are in other folios.
FUND_SAME_TAB = "The funds in this tab are the ones at Upstox: count them once"


def fund_both(names: Sequence[str], tab: str, once: bool) -> str:
    """The mutual funds one own tab and the Upstox account both hold, and which way they are
    counted: once, unless the owner said that the tab's units are in other folios."""
    listed, one = _listed(names), len(names) == 1
    are, each = ("is", "it") if one else ("are", "each")
    if once:
        return (
            f"{listed} {are} in your tab {tab} and at Upstox, so {each} is counted once, with the "
            "larger of the two quantities. If the tab's units are in another folio, turn off "
            f'"{FUND_SAME_TAB}" for it.'
        )
    return (
        f"{listed} {are} in your tab {tab} and at Upstox. You said the tab's units are in another "
        "folio, so both are added."
    )


def risk_upstox_funds(nav_day: int | None) -> str:
    """Where the mutual funds held at Upstox stand in the risk figures."""
    at = f"at their NAV (the oldest is of {date(nav_day)})" if nav_day else "at what they cost"
    return (
        f"Your mutual funds at Upstox are in the bars, {at}. They are not in the fall and the "
        "swings."
    )


def risk_upstox_unpriced(count: int) -> str:
    """Upstox holdings the closing record has no price and no cost for."""
    held = "1 Upstox holding has" if count == 1 else f"{count} Upstox holdings have"
    return f"{held} no price in the closing record, so what it is worth is not known here."


#: The names of the bars that hold what has no sector, no cap size or no tag (design 4.8), and the
#: cap sizes an asset can carry.
MCAP_LABELS = {"large": "Large cap", "mid": "Mid cap", "small": "Small cap"}
NO_SECTOR = "No sector set"
#: A holding of the Upstox book the owner has not given a class in his own tabs (M7.15).
NOT_CLASSIFIED = "Not classified"
NO_CAP = "No cap size set"
NO_TAG = "No tag"

#: A filter that cannot be read (design 4.8). The phone offers only choices, so these are for a
#: view saved by an older release or a request made by hand.
FILTER_SHAPE = (
    "This filter cannot be read. Choose accounts, kinds of asset and tags from the lists."
)
FILTER_ACCOUNT = "Choose the accounts from the list."
FILTER_CLASS = "Choose the kinds of asset from the list."
FILTER_HELD = "Choose held over a year or held under a year."
FILTER_DAY = "Enter a valid date."


def filter_tags(longest: int, most: int) -> str:
    return (
        f"A tag is 1 to {longest} characters with no comma, and a filter takes at most {most} tags."
    )


def knock_on(action: str, changed_kind: str, failing_kind: str, failing_day: int, unit: str) -> str:
    """Why a change is refused because of a later entry it would leave without units.

    ``action`` is "delete", "change" or "add" (a new entry that a later one cannot stand with).
    """
    verb = {"delete": "Deleting", "change": "Changing", "add": "Saving"}[action]
    fix = "Delete or change" if action == "delete" else "Change or delete"
    later = NOUNS[failing_kind]
    return (
        f"{verb} this {NOUNS[changed_kind]} would leave the {later} on {date(failing_day)} "
        f"without {unit}. {fix} that {later} first."
    )


def _lots(pieces) -> str:
    """The lots a sale or a transfer took: "From 10 Jan 2025: 10 at ₹1,428.25; from ..."."""
    return "; ".join(
        f"{'from' if n else 'From'} {date(piece.day)}: {quantity(piece.qty_u)} at "
        f"{price(unit_price_u(piece.cost_paise, piece.qty_u))}"
        for n, piece in enumerate(pieces)
    )


def describe(move) -> str:
    """What an entry did, in a line: the dry run's answer and the activity list's detail.

    ``move`` is a model.Move; only its attributes are read.
    """
    kind, entry = move.kind, move.entry
    if kind in ("BUY", "RIGHTS"):
        text = f"Cost {rupees(move.cost_paise)}"
        return text + (
            f" with {rupees(entry.charges_paise)} charges" if entry.charges_paise else ""
        )
    if kind == "SELL":
        gain = move.gain_paise
        if gain:
            result = f"gain {rupees(gain)}" if gain > 0 else f"loss {rupees(-gain)}"
        else:
            result = "no gain or loss"
        return _lots(move.used) + DOT + result
    if kind in ("DIVIDEND", "INTEREST"):
        text = f"Income {rupees(move.paise)}"
        return text + (f" before {rupees(entry.tds_paise)} TDS" if entry.tds_paise else "")
    if kind == "FEE":
        return f"Fee {rupees(move.paise)}"
    if kind == "SPLIT":
        after = sum(piece.qty_u for piece in move.used)
        num, den = entry.ratio_num, entry.ratio_den
        ratio = f"Each share becomes {num}" if den == 1 else f"{num} new for every {den} old"
        became = f"{quantity(after - move.qty_u)} become {quantity(after)}"
        return f"{ratio}{DOT}{became}{DOT}cost and dates kept"
    if kind == "BONUS":
        return f"Bonus {quantity(entry.qty_u)} at no cost"
    if entry.account_id is None:  # shares brought in from outside
        text = f"Cost {rupees(move.cost_paise)}"
        if entry.lot_date and entry.lot_date != entry.trade_date:
            text += f"{DOT}bought {date(entry.lot_date)}"
        if entry.value_paise is not None and entry.value_paise != move.cost_paise:
            text += f"{DOT}valued at {rupees(entry.value_paise)}"
        return text
    if entry.to_account_id is None:  # shares taken out
        return _lots(move.used) + DOT + "left at cost, no gain or loss"
    return _lots(move.used) + DOT + "cost and dates kept"


# ---- importing a file of entries (design 4.11) --------------------------------------------------
#: A file that cannot be read at all, and what a row says when it cannot be used. Every sentence
#: names the row (the header is row 1) and what to change, and never a code or a cell's whole
#: text: ``shown`` keeps what a cell echoes short.
IMPORT_EMPTY = "The file is empty. Choose a CSV file whose first row names the columns."
IMPORT_UNREADABLE = (
    "This file could not be read as a CSV table. "
    "Save it as CSV (UTF-8) from your spreadsheet and try again."
)
#: An Excel workbook (v0.26.0).
XLSX_UNREADABLE = (
    "This Excel file could not be read. Open it in Excel, save it again as .xlsx or as CSV "
    "(UTF-8), and import that file."
)
XLSX_OLD = (
    "This is an older Excel file (.xls) or one with a password. Open it in Excel, save it as "
    ".xlsx with no password or as CSV (UTF-8), and import that file."
)
XLSX_TOO_LARGE = (
    "This Excel file holds more than SUDARSHAN reads at once. Keep only the sheet with the "
    "entries, split it into shorter date ranges and import each part."
)
XLSX_EMPTY = "This Excel file has no sheet with anything in it. Choose the file with the entries."


def import_sheet(name: str) -> str:
    """Which sheet of a workbook was read: only the first with something in it is."""
    return f"Read from the sheet '{shown(name)}'."


ROW_CELLS = (
    "This row has more columns than the first row. A note with a comma needs quotes around it."
)
ROW_NO_ACCOUNT = "No account is named. Choose an account for the rows that do not name one."
ROW_NO_SECOND_ACCOUNT = (
    "A transfer between two accounts needs the second account in the to_account column."
)
ROW_ONE_ACCOUNT = (
    "A transfer from outside or to outside takes one account. Leave the to_account column empty."
)
ROW_NO_ASSET = "No share or fund is named. Fill in the symbol or the ISIN."


def shown(text: str, longest: int = 30) -> str:
    """What a sentence echoes of a cell: one line, and cut short if it is long."""
    flat = " ".join(text.split())
    return flat if len(flat) <= longest else flat[: longest - 3] + "..."


def _list(names: list[str]) -> str:
    """Names quoted and joined: 'date'; 'date' and 'action'; 'a', 'b' and 'c'."""
    quoted = [f"'{name}'" for name in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]


def import_columns(missing: list[str]) -> str:
    """The first row does not name a column the format cannot do without."""
    verb = "column is" if len(missing) == 1 else "columns are"
    return (
        f"The first row of the file must name its columns, and the {_list(missing)} {verb} needed."
    )


def import_column_twice(name: str) -> str:
    return f"The column '{name}' appears twice in the first row. Keep one of them."


def import_too_many_rows(most: int) -> str:
    return (
        f"This file has more than {group_in(most)} rows. "
        "Download it in shorter date ranges and import each part."
    )


def row_says(number: int, sentence: str) -> str:
    """A sentence about a row of the file, led by its number (the header is row 1)."""
    return f"Row {number}: {sentence}"


def row_date(text: str) -> str:
    return (
        f"The date '{shown(text)}' is not a real date. "
        "Write it as 2026-03-10, 10-03-2026 or 10/03/2026 (day first)."
    )


def row_future(day: int) -> str:
    return f"{date(day)} is after today. {WORDS['future_date']}"


def row_action(text: str) -> str:
    allowed = ", ".join(IMPORT_ACTIONS[:-1]) + " or " + IMPORT_ACTIONS[-1]
    return f"The action '{shown(text)}' is not one this file can use. Use {allowed}."


def row_number(label: str, text: str) -> str:
    return (
        f"The {label} '{shown(text)}' is not a number. "
        "Write it with digits and a decimal point only, without commas or a currency sign."
    )


def row_negative(label: str, text: str) -> str:
    hint = " The action says whether it is a purchase or a sale." if label == "quantity" else ""
    return f"The {label} '{shown(text)}' cannot be negative.{hint}"


def row_decimals(label: str, text: str, most: int) -> str:
    return f"The {label} '{shown(text)}' has more than {most} decimals."


def row_ratio(text: str) -> str:
    return (
        f"The ratio '{shown(text)}' must be two whole numbers such as 5:1 (each share becomes 5) "
        "or 1:10 (one new for every ten old)."
    )


def row_note(most: int) -> str:
    return f"The note is longer than {most} characters. Shorten it."


def row_account(name: str) -> str:
    return (
        f"There is no account called '{shown(name)}' in this portfolio. "
        "Check the name, or add the account first."
    )


def row_account_twice(name: str) -> str:
    return f"More than one account is called '{shown(name)}'. Rename one of them first."


def row_symbol(symbol: str) -> str:
    return f"{shown(symbol)} is not in today's instrument list. Check the symbol."


def row_isin(isin: str) -> str:
    return f"The ISIN {shown(isin)} is not in today's instrument list. Check the ISIN."


def row_step(asset: str, decimals: int) -> str:
    """A quantity with more decimals than the holding takes."""
    if decimals == 0:
        return WORDS["whole_shares"]
    return f"A quantity of {asset} takes at most {decimals} decimals."


def row_amount(amount_paise: int, computed_paise: int) -> str:
    """A note on a row that gives an amount and a quantity and price that do not agree."""
    return (
        f"The amount {rupees(amount_paise)} is used, "
        f"not quantity times price ({rupees(computed_paise)})."
    )


def row_dup(number: int, imported: int, today: int) -> str:
    return f"Row {number} is already in this tab (imported {date_short(imported, today)})."


def row_repeat(number: int, first: int) -> str:
    return f"Row {number} is the same trade as row {first}, which is in this file too."


def import_clash(asset: str, kind: str, day: int, reason: str, unit: str) -> str:
    """The rows of one holding cannot join the tab: an entry already there would no longer stand.

    ``kind`` and ``day`` name that entry; ``reason`` is the refusal's (short, not_held, fraction).
    """
    breaks = (
        f"make the {NOUNS[kind]} on {date(day)} leave part of a share"
        if reason == "fraction"
        else f"leave the {NOUNS[kind]} on {date(day)} without {unit}"
    )
    return (
        f"The rows for {asset} do not fit the entries already in this tab: they would {breaks}. "
        "None of them is imported. Check whether the same trades are already in this tab, "
        "or fix that entry first."
    )


def import_summary(new: int, dup: int, bad: int) -> str:
    """The counts in a line (42 new, 3 already in this tab, 2 with problems), zeros left out."""
    parts = []
    if new:
        parts.append(f"{group_in(new)} new")
    if dup:
        parts.append(f"{group_in(dup)} already in this tab")
    if bad:
        parts.append("1 with a problem" if bad == 1 else f"{group_in(bad)} with problems")
    return ", ".join(parts) or "The file has no rows."


def import_unused(names: Sequence[str]) -> str:
    """The columns of the file that nothing is read from (a misspelt name is the usual cause)."""
    return f"Not used: {', '.join(shown(name, 20) for name in names)}."


# ---- the Zerodha tradebook (design 4.11) -------------------------------------------------------
ROW_NO_TRADE_ID = "This trade has no trade id, so it cannot be told from another trade."


def import_not_tradebook(missing: Sequence[str]) -> str:
    """The first row is not a Zerodha tradebook's: it lacks columns the tradebook always has."""
    return (
        "This does not look like a Zerodha tradebook. "
        f"Its first row has no {_list(list(missing))} column{'' if len(missing) == 1 else 's'}. "
        "Download the tradebook from Zerodha Console as CSV and choose that file."
    )


# ---- a TradingView or a Trendlyne portfolio's transactions (v0.26.0) ------------------------------
ROW_CASH = "Cash put in or taken out is not an entry here. The row is left out."


def import_not_export(site: str, missing: Sequence[str]) -> str:
    """The file has no table of purchases and sales: a list of holdings is the usual cause."""
    lacks = "column" if len(missing) == 1 else "columns"
    return (
        f"No table of trades was found in this file: it has no {_list(list(missing))} {lacks}. "
        f"In {site}, export the portfolio's transactions, not its holdings, and choose that file."
    )


def row_not_a_trade(text: str) -> str:
    if not text.strip():
        return "It does not say whether it is a purchase or a sale."
    return (
        f"'{shown(text)}' is not a purchase or a sale. Only those are read from this file; enter "
        "this one in the tab yourself."
    )


def row_day_unclear(text: str) -> str:
    return (
        f"The date '{shown(text)}' can be read two ways, and this file writes some dates with "
        "the day first and others with the month first. Write it with the year first, as "
        "2026-03-10, in the file and choose it again."
    )


#: The choice on the import sheet, word for word, that the sentence below sends the owner to.
IMPORT_DATES_LABEL = "Dates in the file"
IMPORT_DATE_ORDER_WORDS = {"dmy": "Day first", "mdy": "Month first"}
IMPORT_DATE_ORDER = "Choose how the dates in the file are written, then choose the file again."


def import_date_order(text: str, day_first: int | None, month_first: int | None) -> str:
    """No date of the file says whether its day or its month comes first: asked, never guessed."""
    ways = " or ".join(
        f"{date(day)} with the {name} first"
        for day, name in ((day_first, "day"), (month_first, "month"))
        if day is not None
    )
    return (
        f"The dates in this file can be read two ways: '{shown(text)}' is {ways}, and no date "
        f"in the file settles it. Under \"{IMPORT_DATES_LABEL}\" choose "
        f"\"{IMPORT_DATE_ORDER_WORDS['dmy']}\" or \"{IMPORT_DATE_ORDER_WORDS['mdy']}\", then "
        "choose the file again."
    )


def row_other_market(symbol: str) -> str:
    return f"'{shown(symbol)}' is not a share on NSE or BSE, so it cannot be entered here."


def row_price_kept(price_u: int) -> str:
    """An average price has more decimals than a price keeps; the amount is not touched by it."""
    text = f"{price_u // PRICE_SCALE}.{price_u % PRICE_SCALE:04d}"
    return f"The price is kept as {text}; the amount is worked out from the price as written."


def row_segment(segment: str) -> str:
    return (
        f"This is a {shown(segment)} trade. "
        "Only equity trades (segment EQ) can be imported for now."
    )


def row_trade_type(text: str) -> str:
    return f"The trade type '{shown(text)}' is not buy or sell."
