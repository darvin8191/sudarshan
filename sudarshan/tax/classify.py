"""Which head a trade belongs to (M7.27, M7.28): the one rule the pack and a trip's label share.

Delivery shares and equity fund units are capital gains; a share bought and sold on one day
without delivery is speculative business; a derivative is non-speculative business; anything else
is listed as not computed, never as zero.

A cash-segment trade is a share only when its ISIN says so (``is_equity_share``). The cash
segment also carries ETF units (gold, liquid, debt and equity ones), REIT and InvIT units, gold
bonds, government securities, debentures and preference shares, none of which takes a listed
share's rates, its yearly exemption or the 31 January 2018 rule as a matter of course. So each of
those, and anything whose ISIN is missing or unknown, is not computed, whatever class its ledger
gives it (a listed asset's class is "equity" until the owner changes it, so the class cannot say).

**The one exception is the owner's own tag** (v0.26.0). An equity ETF's unit is a unit of an equity
oriented fund, sold on the exchange with STT, and takes a listed share's rules; nothing in its
ISIN tells it from a gold, liquid or bond ETF. So a trade whose class is ``EQUITY_ETF`` (the
owner tagged that ISIN "Equity ETF (taxed like shares)") and whose ISIN is a fund's unit is
computed as a share, and the pack says how many were, for the CA to confirm. The tag does
nothing on anything that is no fund's unit. ``etf_kind`` reads a name for the ETFs that must
never be offered that tag: gold, silver, liquid, bond and overseas ones.
"""

from __future__ import annotations

import re

from .model import Trade

DELIVERY, EQUITY_MF, INTRADAY, DERIVATIVE, NOT_COMPUTED = (
    "delivery_equity",
    "equity_mf",
    "intraday_equity",
    "derivative",
    "not_computed",
)
DERIVATIVE_SEGMENTS = ("FO", "COM", "CD")
NOT_COMPUTED_CLASSES = ("manual", "liability")
CASH_EXCHANGES = ("NSE", "BSE")
DERIVATIVE_EXCHANGES = ("NFO", "BFO", "MCX", "CDS", "BCD", "NCDEX", "NCO")
CASH_PRODUCTS = ("CNC", "MIS")
#: An Indian ISIN is "IN", the issuer's kind (E: a company; 9: a company's partly paid issue),
#: four characters for the issuer, two for the kind of security, two for the issue and a check
#: character. Kind "01" is an equity share. A fund's or ETF's unit begins INF, a government
#: security or gold bond IN0, and a company's other papers carry another kind (a preference
#: share, a debenture, a REIT's or an InvIT's unit).
EQUITY_ISSUERS = ("INE", "IN9")
EQUITY_SECURITY = "01"
FUND_ISSUER = "INF"
#: The class of a trade in an ETF the owner tagged "Equity ETF (taxed like shares)".
EQUITY_ETF = "equity_etf"


def is_equity_share(instrument: object) -> bool:
    """Whether an ISIN is a company's equity share, by its own characters; never a guess."""
    return (
        isinstance(instrument, str)
        and len(instrument) == 12
        and instrument.isascii()
        and instrument.isalnum()
        and instrument == instrument.upper()
        and instrument[:3] in EQUITY_ISSUERS
        and instrument[7:9] == EQUITY_SECURITY
    )


def is_etf_unit(instrument: object) -> bool:
    """Whether an ISIN is a fund's unit (INF). Traded in the cash segment, that is an ETF."""
    return looks_like_isin(instrument) and str(instrument).startswith(FUND_ISSUER)


def is_tagged_etf(trade: Trade) -> bool:
    """Whether a trade is computed as a share by the owner's tag alone: an ETF's unit in the
    cash segment that he tagged as an equity ETF. The tag on anything else says nothing."""
    return (
        trade.segment == "EQ" and trade.asset_class == EQUITY_ETF and is_etf_unit(trade.instrument)
    )


def head_of(trade: Trade) -> str:
    """The head of one trade by itself. An EQ trade of a company's equity share, or of an ETF the
    owner tagged as an equity one, is delivery here; how much of a day's buying and selling is
    intraday is ``intraday_qty``'s to say, because it needs the whole day. An EQ trade of anything
    else is not computed."""
    if trade.asset_class in NOT_COMPUTED_CLASSES:
        return NOT_COMPUTED
    if trade.segment in DERIVATIVE_SEGMENTS:
        return DERIVATIVE
    if trade.segment == "EQ":
        share = is_equity_share(trade.instrument) or is_tagged_etf(trade)
        return DELIVERY if share else NOT_COMPUTED
    if trade.segment == "MF" and trade.asset_class == "equity":
        return EQUITY_MF
    return NOT_COMPUTED


#: Why a sale is not computed, where the owner can be told more than "not computed" (v0.13.0
#: verify N9). Neither is computed; the words are in ``words.WHY_NOT``.
NO_ISIN, ETF_UNIT = "no_isin", "etf_unit"
#: An Indian ISIN's shape (``sudarshan/portfolio/book.py`` checks the same on an asset's save).
ISIN_SHAPE = re.compile(r"IN[A-Z0-9]{9}[0-9]")


def looks_like_isin(instrument: object) -> bool:
    """Whether a key is an Indian ISIN by its shape (any kind of security), not a name: "IN",
    nine capital letters or digits and a check digit, as the portfolio stores one. A name typed
    in a tab can be twelve letters starting "IN" ("INDUSINDBANK", "IndusIndBank"); it is none."""
    return isinstance(instrument, str) and ISIN_SHAPE.fullmatch(instrument) is not None


def why_not(trade: Trade) -> str | None:
    """Which of the two reasons the owner can act on or should know applies to a trade that is
    not computed: a share entered by hand in a tab whose asset has no ISIN (its key is its name,
    so the rule above cannot call it a share), or an ETF's unit (a fund's ISIN, INF, traded in
    the cash segment) he has not tagged as an equity one. None for anything else, and for a
    computed trade."""
    if head_of(trade) != NOT_COMPUTED or trade.segment != "EQ":
        return None
    instrument = trade.instrument
    if looks_like_isin(instrument):
        return ETF_UNIT if is_etf_unit(instrument) else None
    if trade.source == "ledger" and trade.asset_class == "equity" and isinstance(instrument, str):
        return NO_ISIN
    return None


#: The ETFs that are not equity-oriented, or not of Indian companies, by the words their names and
#: symbols are written with (a "gold and silver" fund is told as gold, the first that matches). A
#: share's rates never apply to one, so none is offered the tag, and one asked for is refused.
#: Symbols run words together (GOLDBEES, LIQUIDCASE, EBBETF0430, MON100), so a long word is looked
#: for anywhere; a short one must stand on its own ("BANKING SECTOR" is no G-Sec).
ETF_KINDS = {
    "gold": re.compile(r"GOLD(?!MAN)"),
    "silver": re.compile(r"SILV|SLVR"),
    "liquid": re.compile(
        r"LIQUID|LIQID|LIQETF|\bLIQ|OVERNIGHT|MONEY ?MARKET|\b1D RATE|CASHIETF|\bTREPS?\b"
    ),
    "bond": re.compile(
        r"BOND|BBETF|GILT|SDL|GSEC(?!TOR)|\bG[- ]SEC\b|NETFGSC|TBILL(?!ION)|\bT[- ]BILLS?\b"
        r"|TREASURY|\bDEBT\b"
    ),
    "overseas": re.compile(
        r"NASDAQ|MON100|MONQ50|\bN100\b|NYSE|FANG|S&P ?500|\bSP ?500|SPTOP50|HANG ?SENG|HNGSNG"
        r"|HKTECH|DOW JONES|NIKKEI|TOPIX|JAPAN|CHINA|TAIWAN|KOREA|EUROPE"
    ),
}


def etf_kind(names) -> str | None:
    """Which kind of non-equity ETF any of an ETF's names says it is (``ETF_KINDS``), or None when
    none of them does. None is no proof of an equity ETF: it only means the owner may be asked,
    and the tag stays his own word."""
    texts = [" ".join(str(name).upper().split()) for name in names if name]
    for kind, words in ETF_KINDS.items():
        if any(words.search(text) for text in texts):
            return kind
    return None


def intraday_qty(bought_u: int, sold_u: int, all_delivery: bool = False) -> int:
    """How much of one day's trading in one share, in one account, was intraday: the lesser of
    what was bought and what was sold (the exchange settles a day net), unless the owner marked
    the day as all delivery."""
    return 0 if all_delivery else min(bought_u, sold_u)


def kind_of_contract(contract: tuple) -> str:
    """ "options" or "futures", from the contract's option type."""
    return "options" if contract[4] in ("CE", "PE") else "futures"


def head_of_product(
    exchange: str, symbol: str, product: str, same_day: bool = False, isin: str | None = None
) -> str:
    """The head of a round trip whose product is known (the journal's label). On a cash exchange
    MIS is intraday, and so is a CNC trip opened and closed on one day (``same_day``): nothing was
    delivered. As for ``head_of``, a cash trip is a share's only when its ``isin`` is a company's
    equity share: an ETF's, a REIT's or a bond's trip, and one whose ISIN is not known, is not
    computed. ``symbol`` is taken so the rule can grow without its callers changing."""
    if exchange in DERIVATIVE_EXCHANGES:
        return DERIVATIVE
    if exchange in CASH_EXCHANGES and product in CASH_PRODUCTS and is_equity_share(isin):
        return INTRADAY if product == "MIS" or same_day else DELIVERY
    return NOT_COMPUTED
