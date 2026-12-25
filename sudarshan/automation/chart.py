"""A TradingView chart's name, read (M12.10). Pure.

What the name says and nothing more: whether today's contract list has the contract is
``symbols.py``'s question. One reader for the form the owner fills in and the contract a strategy
owns (``contract.py``) and for what an alert trades (``symbols.py``), so they cannot read one name
in two ways.

The forms TradingView documents for Indian charts, on its help pages and its symbol pages
(sudarshan/README.md says which of them an alert has confirmed):

- ``NSE:RELIANCE``: a share, with ``_`` for ``&`` and ``-`` (``M_M``, ``BAJAJ_AUTO``);
- ``NSE:RELIANCE1!``: the future of this month, and ``2!`` the next month's;
- ``NSE:RELIANCEZ2026``: one month's future, by the exchanges' month letter and the year;
- ``NSE:NIFTY261124C25000``: an option, by its expiry as YYMMDD, C or P, and the strike;
- ``BSE:BSX1!``: a BSE index future, under BSE's own product code and not the index's name.

Two kinds of name are recognised and not read (``names`` is empty). BSE's stock futures carry BSE's
own codes too (``BSE:RELI1!``): nothing here turns a code into a share, and a code may be another
company's name on NSE, so none is guessed. And no page found says how TradingView names a BSE
option.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from sudarshan.watchlists.tvimport import INDEX_ALIASES

SHARE, MONTHLY, DATED, OPTION = "share", "monthly", "dated", "option"
#: The derivatives exchange behind the exchange TradingView names.
FO = {"NSE": "NFO", "BSE": "BFO"}
#: January to December, as the exchanges letter a future's month.
MONTH_LETTERS = "FGHJKMNQUVXZ"
RULES = {"1": "month", "2": "next_month"}
#: BSE's product codes, which TradingView uses for the index futures there. The index's own name
#: is read too: it can mean nothing else, and an owner may well type it.
BSE_INDEX_FUTURES = {
    "BSX": "SENSEX", "BKX": "BANKEX", "SX50": "SENSEX50",
    "SENSEX": "SENSEX", "BANKEX": "BANKEX", "SENSEX50": "SENSEX50",
}  # fmt: skip

_NAME = re.compile(r"([A-Z]{2,12}):([A-Z0-9&_!.-]{1,40})")
_MONTHLY = re.compile(r"(.+?)([12])!")
_DATED = re.compile(rf"([A-Z0-9&_-]+?)([{MONTH_LETTERS}])(20\d{{2}})")
_OPTION = re.compile(r"([A-Z0-9&_-]+?)(\d{2})(\d{2})(\d{2})([CP])(\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class Chart:
    """One chart name, read."""

    exchange: str  # NSE or BSE
    ticker: str  # as TradingView writes it, in capitals
    form: str  # SHARE, MONTHLY, DATED or OPTION
    root: str  # the ticker without its month, or its option's terms
    names: tuple[str, ...]  # what the contract list may call it, likeliest first; none: not read
    rule: str | None = None  # MONTHLY: month or next_month
    month: str | None = None  # DATED: 2026-12
    expiry: str | None = None  # OPTION: its ISO date; None when the digits are no date
    side: str | None = None  # OPTION: CE or PE
    strike: str | None = None

    @property
    def fo(self) -> str:
        """The exchange its future or option trades on: NFO or BFO."""
        return FO[self.exchange]

    @property
    def is_future(self) -> bool:
        return self.form in (MONTHLY, DATED)

    @property
    def name(self) -> str:
        """What to call the share or the underlying before the contract list is asked."""
        return self.names[0] if self.names else self.root

    @property
    def follows(self) -> str:
        """The chart of the same future that moves to the next month by itself."""
        return f"{self.exchange}:{self.root}1!"

    @property
    def identity(self) -> tuple:
        """Equal for two spellings of one chart: ``BSE:BSX1!`` and ``BSE:SENSEX1!``."""
        terms = (self.rule, self.month, self.expiry, self.side, self.strike)
        return (self.exchange, self.form, spelled(self.name), *terms)


def spelled(name: str) -> str:
    """A name in the one spelling every writer of it shares: TradingView has ``_`` where the
    contract list has ``&`` or ``-``."""
    return re.sub(r"[&-]", "_", name)


def parts(text: str | None) -> tuple[str, str] | None:
    """``NSE:NIFTY1!`` as (exchange, ticker), or ``None`` when it is not such a name."""
    found = _NAME.fullmatch((text or "").strip().upper())
    return (found.group(1), found.group(2)) if found else None


def _names(exchange: str, root: str) -> tuple[str, ...]:
    """The underlying's possible names in the contract list."""
    if exchange == "BSE":
        return (BSE_INDEX_FUTURES[root],) if root in BSE_INDEX_FUTURES else ()
    return (INDEX_ALIASES[root],) if root in INDEX_ALIASES else _share_names(root)


def _share_names(ticker: str) -> tuple[str, ...]:
    if "_" not in ticker:
        return (ticker,)
    return ticker, ticker.replace("_", "-"), ticker.replace("_", "&")


def read(text: str | None) -> Chart | None:
    """An NSE or BSE chart's name, read; ``None`` for anything else."""
    found = parts(text)
    if found is None or found[0] not in FO:
        return None
    exchange, ticker = found
    monthly = _MONTHLY.fullmatch(ticker)
    if monthly and monthly.group(1)[-1] in RULES:
        # ``RELIANCE12!``: read as it stands, it is next month's future of "RELIANCE1". No share
        # or index here ends in 1 or 2, so it is a slip of the hand, and no month is guessed for
        # it: it is no future's name, and the form refuses it with the two endings that are.
        monthly = None
    if monthly:
        root, which = monthly.groups()
        return Chart(exchange, ticker, MONTHLY, root, _names(exchange, root), rule=RULES[which])
    dated = _DATED.fullmatch(ticker)
    if dated:
        root, letter, year = dated.groups()
        month = f"{year}-{MONTH_LETTERS.index(letter) + 1:02d}"
        return Chart(exchange, ticker, DATED, root, _names(exchange, root), month=month)
    option = _OPTION.fullmatch(ticker)
    if option:
        root, yy, mm, dd, side, strike = option.groups()
        try:
            expiry = date(2000 + int(yy), int(mm), int(dd)).isoformat()
        except ValueError:
            expiry = None
        return Chart(
            exchange, ticker, OPTION, root, () if exchange == "BSE" else _names(exchange, root),
            expiry=expiry, side={"C": "CE", "P": "PE"}[side],
            strike=strike[:-2] if strike.endswith(".0") else strike,
        )  # fmt: skip
    return Chart(exchange, ticker, SHARE, ticker, _share_names(ticker))


def same(mine: str, sent: str) -> bool:
    """Whether two names are one chart. The strategy names it as the owner typed it, the alert as
    TradingView writes it: ``NSE:M&M`` is ``NSE:M_M``, and ``BSE:SENSEX1!`` is ``BSE:BSX1!``."""
    if mine.strip().upper() == sent.strip().upper():
        return True
    one, other = read(mine), read(sent)
    return one is not None and other is not None and one.identity == other.identity
