"""Generator of classify.json (T1): which head a trade, a day and a round trip belong to.

Imports nothing from sudarshan. Every expected value is typed from the rule as the design states
it, with the reason in the case's note. Run: python3 make_classify.py
"""

import json
from pathlib import Path

U = 10**6
FUT = ["NFO", "NIFTY", 20261126, 0, "FUT"]
CALL = ["NFO", "NIFTY", 20261126, 245000000, "CE"]


def trade(segment, instrument="INE000A01010", **more):
    row = {"taxpayer": 1, "account": 1, "day": 20260803, "seq": 1, "side": "BUY", "qty_u": U}
    row.update(segment=segment, instrument=instrument, price_u=1000000, amount_paise=10000)
    row.update(more)
    return row


def head(case, note, row, out):
    return {"id": case, "note": note, "in": row, "out": out}


HEAD_OF = [
    head("H-EQ", "a share trade alone is delivery; the day decides intraday", trade("EQ"),
         "delivery_equity"),
    head("H-EQ-PARTLY-PAID", "a company's partly paid equity share (IN9, kind 01) is a share",
         trade("EQ", "IN9000A01018"), "delivery_equity"),
    head("H-EQ-TAGGED", "a share tagged equity by its ledger is a share",
         trade("EQ", asset_class="equity"), "delivery_equity"),
    head("H-GOLD-ETF", "a gold ETF's unit (INF) trades in the cash segment and is no share",
         trade("EQ", "INF000B01019"), "not_computed"),
    head("H-LIQUID-ETF", "a liquid ETF's unit, often held as F&O margin, is taxed at slab",
         trade("EQ", "INF000C01017"), "not_computed"),
    head("H-EQUITY-ETF", "an equity ETF's unit is a fund unit; no list of them is kept here",
         trade("EQ", "INF000D01015"), "not_computed"),
    head("H-ETF-TAGGED", "a listed asset's class is equity until changed, so the class of an ETF "
         "unit cannot make it a share", trade("EQ", "INF000B01019", asset_class="equity"),
         "not_computed"),
    head("H-ETF-OWNERS-TAG", "the owner tagged the ETF as an equity one: a listed unit of an "
         "equity oriented fund takes a listed share's rules",
         trade("EQ", "INF000D01015", asset_class="equity_etf"), "delivery_equity"),
    head("H-TAG-ON-A-REIT", "the tag says nothing of what is no fund's unit",
         trade("EQ", "INE000R25014", asset_class="equity_etf"), "not_computed"),
    head("H-TAG-ON-A-NAME", "nor of a thing with no ISIN: a name can be anything",
         trade("EQ", "Nifty ETF", asset_class="equity_etf"), "not_computed"),
    head("H-TAG-OFF-THE-EXCHANGE", "nor of a fund's unit bought from the fund itself: that is "
         "the fund class's to say", trade("MF", "INF000D01015", asset_class="equity_etf"),
         "not_computed"),
    head("H-TAG-ON-A-SHARE", "a share is a share with or without it",
         trade("EQ", asset_class="equity_etf"), "delivery_equity"),
    head("H-REIT", "a REIT's unit: a company's ISIN (INE) of another kind (25)",
         trade("EQ", "INE000R25014"), "not_computed"),
    head("H-INVIT", "an InvIT's unit: a company's ISIN of another kind (23)",
         trade("EQ", "INE000V23012"), "not_computed"),
    head("H-GOLD-BOND", "a sovereign gold bond is a government security (IN0)",
         trade("EQ", "IN0020200013"), "not_computed"),
    head("H-GSEC", "a government security or treasury bill", trade("EQ", "IN0020230010"),
         "not_computed"),
    head("H-DEBENTURE", "a company's debenture: kind 07", trade("EQ", "INE000A07017"),
         "not_computed"),
    head("H-PREFERENCE", "a company's preference share: kind 04", trade("EQ", "INE000A04014"),
         "not_computed"),
    head("H-UNKNOWN-ISIN", "an ISIN of no known shape is never assumed to be a share",
         trade("EQ", "XX0000000000"), "not_computed"),
    head("H-FOREIGN-ISIN", "another country's ISIN, though its later characters match",
         trade("EQ", "US000A010100"), "not_computed"),
    head("H-NAME", "a ledger asset with no ISIN goes by its name: unknown, so not computed",
         trade("EQ", "Some Company Ltd", asset_class="equity"), "not_computed"),
    head("H-SHORT", "a cut-off ISIN is unknown", trade("EQ", "INE000A0101"), "not_computed"),
    head("H-FO-FUT", "a future is business, not speculative", trade("FO", FUT), "derivative"),
    head("H-FO-OPT", "an option is business, not speculative", trade("FO", CALL), "derivative"),
    head("H-COM", "a commodity derivative", trade("COM", ["MCX", "GOLDM", 20261205, 0, "FUT"]),
         "derivative"),
    head("H-CD", "a currency derivative", trade("CD", ["CDS", "USDINR", 20261127, 0, "FUT"]),
         "derivative"),
    head("H-MF-EQ", "a fund unit tagged equity", trade("MF", "INF000A01011", asset_class="equity"),
         "equity_mf"),
    head("H-MF-NONE", "a fund unit with no tag is not assumed equity", trade("MF", "INF000A01011"),
         "not_computed"),
    head("H-MF-DEBT", "a debt fund is outside this engine",
         trade("MF", "INF000A01011", asset_class="debt"), "not_computed"),
    head("H-MANUAL", "a hand-kept asset is never computed, whatever its segment",
         trade("EQ", asset_class="manual"), "not_computed"),
    head("H-LIAB", "a liability is never computed", trade("EQ", asset_class="liability"),
         "not_computed"),
]  # fmt: skip


def day(case, note, bought, sold, all_delivery, out):
    row = {"bought_u": bought * U, "sold_u": sold * U, "all_delivery": all_delivery}
    return {"id": case, "note": note, "in": row, "out": out * U}


INTRADAY = [
    day("D-I1", "I1: bought 50, sold 80: min(50, 80) = 50 intraday", 50, 80, False, 50),
    day("D-MORE-BUY", "bought 120, sold 70: min = 70 intraday, 50 delivered", 120, 70, False, 70),
    day("D-EQUAL", "a same-day round trip, CNC or not: min(100, 100) = 100", 100, 100, False, 100),
    day("D-BUY-ONLY", "nothing sold: min(40, 0) = 0", 40, 0, False, 0),
    day("D-SELL-ONLY", "nothing bought: min(0, 40) = 0", 0, 40, False, 0),
    day("D-I2", "I2: the owner marked the day as all delivery: 0", 50, 80, True, 0),
]


def trip(case, note, exchange, product, same_day, out, isin="INE000A01010"):
    row = {"exchange": exchange, "symbol": "XYZ", "product": product, "same_day": same_day}
    if isin is not None:
        row["isin"] = isin
    return {"id": case, "note": note, "in": row, "out": out}


PRODUCT = [
    trip("P-MIS", "MIS on a cash exchange is intraday", "NSE", "MIS", True, "intraday_equity"),
    trip("P-CNC", "CNC held overnight is delivery", "NSE", "CNC", False, "delivery_equity"),
    trip("P-CNC-SAME-DAY", "a CNC round trip inside one day delivered nothing: intraday", "BSE",
         "CNC", True, "intraday_equity"),
    trip("P-NFO-NRML", "an F&O trip is a derivative whatever the product", "NFO", "NRML", False,
         "derivative"),
    trip("P-NFO-MIS", "an intraday F&O trip is still not speculative", "NFO", "MIS", True,
         "derivative"),
    trip("P-BFO", "BSE derivatives", "BFO", "NRML", False, "derivative"),
    trip("P-MCX", "commodity derivatives", "MCX", "NRML", False, "derivative"),
    trip("P-CDS", "currency derivatives", "CDS", "MIS", True, "derivative"),
    trip("P-INDEX", "an index is not traded: not computed", "NSE_INDEX", "CNC", False,
         "not_computed"),
    trip("P-GOLD-ETF", "a gold ETF's trip held overnight is no share's: not computed", "NSE", "CNC",
         False, "not_computed", "INF000B01019"),
    trip("P-LIQUID-ETF-DAY", "a liquid ETF bought and sold in a day is no intraday share trade",
         "NSE", "MIS", True, "not_computed", "INF000C01017"),
    trip("P-REIT", "a REIT's unit", "NSE", "CNC", False, "not_computed", "INE000R25014"),
    trip("P-GOLD-BOND", "a gold bond", "NSE", "CNC", False, "not_computed", "IN0020200013"),
    trip("P-NO-ISIN", "a cash trip whose ISIN is not known is not assumed to be a share's", "BSE",
         "CNC", False, "not_computed", None),
    trip("P-NFO-NO-ISIN", "a derivative has no ISIN and needs none", "NFO", "NRML", False,
         "derivative", None),
    trip("P-NSE-NRML", "NRML is not a cash-market product: not computed", "NSE", "NRML", False,
         "not_computed"),
]  # fmt: skip


def kind(case, note, names, out):
    return {"id": case, "note": note, "in": {"names": names}, "out": out}


#: Names and symbols as the exchange's list and Upstox write them; the fund houses are public.
ETF_KIND = [
    kind("K-NIFTY", "an ETF of the NIFTY 50: no word of the five kinds, so the owner may be asked",
         ["NIFTYBEES", "NIP IND ETF NIFTY BEES"], None),
    kind("K-BANK", "a bank index's ETF; BANKING SECTOR has G and SEC side by side and is no G-Sec",
         ["BANKBEES", "NIFTY BANKING SECTOR ETF"], None),
    kind("K-CPSE", "public-sector shares are shares", ["CPSEETF", "CPSE ETF"], None),
    kind("K-BHARAT22", "BHARAT 22 holds shares; only BHARAT BOND is debt", ["ICICIB22",
         "BHARAT 22 ETF"], None),
    kind("K-SENSEX", "S&P BSE is the Indian index's name, not the American one",
         ["SENSEXIETF", "S&P BSE 500 ETF"], None),
    kind("K-GS", "a fund house once called Goldman is no gold", ["GOLDMAN SACHS NIFTY ETS"], None),
    kind("K-NO-NAME", "with no name at all nothing is said", ["", None], None),
    kind("K-GOLD", "gold: the word inside a symbol", ["GOLDBEES"], "gold"),
    kind("K-GOLD-NAME", "gold in the name alone", ["BSLGLD", "BIRLA SL GOLD ETF"], "gold"),
    kind("K-SILVER", "silver, also as TATSILV writes it", ["TATSILV"], "silver"),
    kind("K-SILVER-SHORT", "and as SLVR", ["GROWWSLVR"], "silver"),
    kind("K-LIQUID", "liquid, often held as F&O margin", ["LIQUIDBEES"], "liquid"),
    kind("K-LIQUID-INSIDE", "the word run into the fund house's", ["HDFCLIQUID"], "liquid"),
    kind("K-LIQUID-RATE", "the overnight rate's index", ["LQ1", "NIFTY 1D RATE LIQ ETF"], "liquid"),
    kind("K-CASH", "a money-market ETF by its symbol", ["CASHIETF"], "liquid"),
    kind("K-BOND", "Bharat Bond by its symbol", ["EBBETF0430"], "bond"),
    kind("K-GILT", "gilts, by the symbol", ["GILT5YBEES"], "bond"),
    kind("K-GSEC", "G-Sec with its dash", ["LICNETFGSC", "LIC MF G-SEC LONG TERM ETF"], "bond"),
    kind("K-SDL", "loans to the states", ["SDL26BEES"], "bond"),
    kind("K-TBILL", "treasury bills, spaced", ["TB1", "T BILL ETF"], "bond"),
    kind("K-BILLION", "BILLION is no bill", ["NIFTY NEXT BILLION ETF"], None),
    kind("K-NASDAQ", "an American index: shares, but not of Indian companies",
         ["MON100", "MOTILAL OS NASDAQ100 ETF"], "overseas"),
    kind("K-FANG", "by its symbol alone", ["MAFANG"], "overseas"),
    kind("K-SP500", "the American S&P 500", ["MASPTOP50", "S&P 500 TOP 50 ETF"], "overseas"),
    kind("K-HANG-SENG", "Hong Kong, as HNGSNG", ["HNGSNGBEES"], "overseas"),
    kind("K-GOLD-SILVER", "both words: told as the first kind", ["GOLD SILVER ETF"], "gold"),
    kind("K-LOWER", "small letters and wide spaces are the same words",
         ["nippon india  etf   gold bees"], "gold"),
]  # fmt: skip

FILES = {
    "classify.json": {
        "head_of": HEAD_OF,
        "intraday_qty": INTRADAY,
        "head_of_product": PRODUCT,
        "etf_kind": ETF_KIND,
    }  # fmt: skip
}

if __name__ == "__main__":
    for name, data in FILES.items():
        (Path(__file__).parent / name).write_text(json.dumps(data, indent=1) + "\n")
