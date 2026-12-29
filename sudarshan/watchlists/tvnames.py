"""How TradingView names the indices, futures and options of NSE and BSE (M8.12). Pure.

Read on TradingView's own symbol pages on 29 Dec 2026, each form for an index and a share where it
has both:

- an index's chart has a name of its own (``CNXFINANCE`` is FINNIFTY), but its future and its
  options go by the exchange's name for it: ``NSE:FINNIFTY1!``, ``NSE:FINNIFTY270125C24000``;
- on BSE they go by BSE's product code: ``BSE:BSX1!`` and ``BSE:BSX261231C82000`` are SENSEX's.
  The same with the index's name (``BSE:SENSEX261231C82000``) is no symbol there;
- one month's future is the name, the exchanges' letter for the month and the year:
  ``NSE:NIFTYF2027`` is January's;
- a share's future or option is its name, with ``_`` for ``&`` and ``-``: ``NSE:BAJAJ_AUTO1!``.
"""

from __future__ import annotations

#: An index's chart name to its name in the contract list.
INDEX_ALIASES = {
    "NIFTY": "NIFTY", "BANKNIFTY": "BANKNIFTY", "INDIAVIX": "INDIAVIX",
    "CNXFINANCE": "FINNIFTY", "NIFTY_MID_SELECT": "MIDCPNIFTY", "CNXIT": "NIFTYIT",
    "CNXAUTO": "NIFTYAUTO", "CNXPHARMA": "NIFTYPHARMA", "CNXFMCG": "NIFTYFMCG",
    "CNXMETAL": "NIFTYMETAL", "CNXREALTY": "NIFTYREALTY", "CNXPSUBANK": "NIFTYPSUBANK",
    "CNXMEDIA": "NIFTYMEDIA", "CNXENERGY": "NIFTYENERGY", "SENSEX": "SENSEX", "BANKEX": "BANKEX",
    "CNX500": "NIFTY500", "CNX100": "NIFTY100", "CNX200": "NIFTY200", "NIFTYJR": "NIFTYNXT50",
    "CNXSMALLCAP": "NIFTYSMLCAP100", "CNXMIDCAP": "NIFTYMIDCAP100",
}  # fmt: skip
#: BSE's product codes, by which its index futures and options are named.
BSE_CODES = {"BSX": "SENSEX", "BKX": "BANKEX", "SX50": "SENSEX50"}
#: January to December, as the exchanges letter a future's month.
MONTH_LETTERS = "FGHJKMNQUVXZ"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_CODE_OF = {index: code for code, index in BSE_CODES.items()}


def root(exchange: str, underlying: str) -> str | None:
    """The name a future or an option of ``underlying`` starts with; None for a share on BSE, whose
    code nothing here knows."""
    if exchange == "BSE":
        return _CODE_OF.get(underlying)
    return underlying.replace("-", "_").replace("&", "_")


def dated_future(root_name: str, expiry: str) -> str:
    """``NIFTYF2027`` for a future of NIFTY expiring on ``2027-01-25``."""
    year, month, _ = expiry.split("-")
    return f"{root_name}{MONTH_LETTERS[int(month) - 1]}{year}"


def option(root_name: str, expiry: str, side: str, strike: float) -> str:
    """``NIFTY270105C25250``: the expiry as YYMMDD, C or P, the strike."""
    year, month, day = expiry.split("-")
    size = str(int(strike)) if float(strike).is_integer() else repr(float(strike))
    return f"{root_name}{year[2:]}{month}{day}{side[0]}{size}"


def listed_option(underlying: str, expiry: str, side: str, strike: str) -> str:
    """The same contract as the contract list names it: ``NIFTY05JAN2725250CE``."""
    year, month, day = expiry.split("-")
    if "." in strike:
        strike = strike.rstrip("0").rstrip(".")
    return f"{underlying}{day}{MONTHS[int(month) - 1]}{year[2:]}{strike}{side}"
