"""Generator of etf.json (v0.26.0): ETFs the owner tagged "Equity ETF (taxed like shares)".

Imports nothing from sudarshan. A tagged ETF's unit takes a listed share's rules, so every figure
here is a share's own, worked by hand in each case's note: more than 12 months is long-term, 20%
short and 12.5% long (15% and 10% before 23 Jul 2024), one yearly exemption of Rs 1,25,000 with
the shares, the highest price of 31 Jan 2018 for units from before 1 Feb 2018. The same trades
without the tag are in no figure. Rupees in the notes, paise in the file. Run: python3 make_etf.py
"""

import json
from pathlib import Path

U = 10**6
P = 10**4
ETF, OTHER, NEW = "INF000D01015", "INF000E01013", "INF000D01023"
SHARE = "INE000A01010"
TAG = "equity_etf"


def t(day, side, qty, rupees, isin=ETF, tag=TAG):
    row = {"taxpayer": 1, "account": 1, "day": day, "seq": day, "side": side, "segment": "EQ"}
    row.update(instrument=isin, qty_u=qty * U, price_u=rupees * P, amount_paise=qty * rupees * 100)
    if tag and isin != SHARE:
        row["asset_class"] = tag
    return row


def figures(**given):
    """The year's figures of a case, in rupees; what is not given is nil."""
    keys = ("st_gain", "st_loss", "lt_gain", "lt_loss", "exemption", "st_taxable", "lt_taxable",
            "tax", "cess", "intraday", "turnover")  # fmt: skip
    assert set(given) <= set(keys), given
    return {key: round(given.get(key, 0) * 100) for key in keys}


def row(day, bought, qty, cost, gain, term, rate, **more):
    out = {"sale_day": day, "acquired_day": bought, "qty_u": qty * U, "cost_paise": cost * 100}
    out.update(gain_paise=gain * 100, term=term, rate_bp=rate, status="ok", fmv_used=False)
    return {**out, **more}


def case(name, note, trades, sales, out, etfs=(ETF,), fy=2026, **more):
    given = {"fy": fy, "taxpayer": 1, "as_of_day": 20261223, "as_of_ms": 0, "trades": trades}
    given.update(more)
    return {"id": name, "note": note, "in": given,
            "out": {"sales": sales, "figures": out, "etfs": list(etfs)}}  # fmt: skip


OLD_LOT = {"taxpayer": 1, "account": 1, "instrument": ETF, "acquired_day": 20150312,
           "qty_u": 500 * U, "cost_paise": 4_250_000, "source": "owner"}  # fmt: skip
E1 = [t(20260505, "BUY", 1000, 250), t(20260810, "SELL", 1000, 280)]
E2 = [t(20250203, "BUY", 2000, 200), t(20261020, "SELL", 2000, 290)]

CASES = [
    case("E-SHORT", "bought at 2,50,000 and sold 97 days on at 2,80,000: 30,000 short-term, 20% is "
         "6,000 and the cess 4% of it, 240", E1,
         [row(20260810, 20260505, 1000, 250_000, 30_000, "short", 2000)],
         figures(st_gain=30_000, st_taxable=30_000, tax=6_000, cess=240)),
    case("E-LONG", "4,00,000 to 5,80,000 over 20 months: 1,80,000 long-term, less the exemption of "
         "1,25,000 leaves 55,000; 12.5% is 6,875 and the cess 275", E2,
         [row(20261020, 20250203, 2000, 400_000, 180_000, "long", 1250)],
         figures(lt_gain=180_000, exemption=125_000, lt_taxable=55_000, tax=6_875, cess=275)),
    case("E-TWELVE-MONTHS", "200 bought 10 Aug 2025 at 200: 100 sold on the anniversary are still "
         "short-term (5,000 at 20% is 1,000, cess 40), 100 sold the day after are long-term "
         "(5,000, inside the exemption)",
         [t(20250810, "BUY", 200, 200), t(20260810, "SELL", 100, 250),
          t(20260811, "SELL", 100, 250)],
         [row(20260810, 20250810, 100, 20_000, 5_000, "short", 2000),
          row(20260811, 20250810, 100, 20_000, 5_000, "long", 1250)],
         figures(st_gain=5_000, st_taxable=5_000, lt_gain=5_000, exemption=5_000, tax=1_000,
                 cess=40)),
    case("E-2018-PRICE", "500 bought in 2015 for 42,500; 114.20 on 31 Jan 2018 is 57,100; sold at "
         "1,40,000: the cost is the higher of 42,500 and the lower of 57,100 and 1,40,000, so "
         "82,900 long-term, all of it inside the exemption",
         [t(20260706, "SELL", 500, 280)],
         [row(20260706, 20150312, 500, 57_100, 82_900, "long", 1250, fmv_used=True)],
         figures(lt_gain=82_900, exemption=82_900), opening=[OLD_LOT], fmv={ETF: 1_142_000}),
    case("E-2018-PRICE-UNKNOWN", "the same sale with no 31 Jan 2018 price: listed as needing it "
         "and in no total, though the tag counts it", [t(20260706, "SELL", 500, 280)],
         [{"sale_day": 20260706, "status": "needs_fmv", "gain_paise": None}], figures(),
         opening=[OLD_LOT]),
    case("E-RATE-CHANGE", "FY 2024-25, sold on 22 and 23 Jul 2024. ETF one, held since Apr 2023: "
         "6,000 at 10% and 6,000 at 12.5%, both inside the exemption. ETF two, bought in June: "
         "1,000 at 15% is 150 and 1,000 at 20% is 200; tax 350, cess 14",
         [t(20230403, "BUY", 200, 200), t(20240722, "SELL", 100, 260),
          t(20240723, "SELL", 100, 260), t(20240603, "BUY", 200, 100, OTHER),
          t(20240722, "SELL", 100, 110, OTHER), t(20240723, "SELL", 100, 110, OTHER)],
         [row(20240722, 20230403, 100, 20_000, 6_000, "long", 1000),
          row(20240722, 20240603, 100, 10_000, 1_000, "short", 1500),
          row(20240723, 20230403, 100, 20_000, 6_000, "long", 1250),
          row(20240723, 20240603, 100, 10_000, 1_000, "short", 2000)],
         figures(lt_gain=12_000, st_gain=2_000, exemption=12_000, st_taxable=2_000, tax=350,
                 cess=14), etfs=(ETF, OTHER), fy=2024),
    case("E-ONE-EXEMPTION", "the ETF's 1,80,000 and a share's loss of 40,000 (1,00,000 to 60,000) "
         "are one schedule: 1,40,000 less one exemption of 1,25,000 leaves 15,000; 12.5% is 1,875 "
         "and the cess 75",
         [*E2, t(20250203, "BUY", 100, 1000, SHARE), t(20261020, "SELL", 100, 600, SHARE)],
         [row(20261020, 20250203, 2000, 400_000, 180_000, "long", 1250),
          row(20261020, 20250203, 100, 100_000, -40_000, "long", 1250)],
         figures(lt_gain=180_000, lt_loss=40_000, exemption=125_000, lt_taxable=15_000, tax=1_875,
                 cess=75)),
    case("E-INTRADAY", "bought and sold on one day, 25,000 to 25,200: nothing was delivered, so it "
         "is intraday (speculative): 200, turnover 200, and no capital gain",
         [t(20260810, "BUY", 100, 250), t(20260810, "SELL", 100, 252)], [],
         figures(intraday=200, turnover=200)),
    case("E-SPLIT", "10 units for 12,000 become 100 on 1 Dec 2025 (each becomes 10); 50 sold at "
         "7,500 cost 6,000: 1,500 long-term, held from the first purchase",
         [t(20250102, "BUY", 10, 1200), t(20260504, "SELL", 50, 150)],
         [row(20260504, 20250102, 50, 6_000, 1_500, "long", 1250)],
         figures(lt_gain=1_500, exemption=1_500),
         actions=[{"kind": "SPLIT", "instrument": ETF, "ex_day": 20251201, "num": 10, "den": 1}]),
    case("E-NEW-ISIN", "the same split with a new ISIN: bought under the old one, sold under the "
         "new, one ETF and one lot",
         [t(20250102, "BUY", 10, 1200), t(20260504, "SELL", 50, 150, NEW)],
         [row(20260504, 20250102, 50, 6_000, 1_500, "long", 1250)],
         figures(lt_gain=1_500, exemption=1_500), etfs=(NEW,),
         actions=[{"kind": "SPLIT", "instrument": ETF, "ex_day": 20251201, "num": 10, "den": 1,
                   "new_isin": NEW}]),
    case("E-BOUGHT-ONLY", "bought in the year and not sold: nothing is taxed, so nothing is "
         "counted by the tag yet", E1[:1], [], figures(), etfs=()),
    case("E-UNTAGGED", "E-SHORT's trades with no tag: in no figure, listed with the sale's value",
         [{k: v for k, v in one.items() if k != "asset_class"} for one in E1], [], figures(),
         etfs=()),
    case("E-CLASS-IS-NOT-A-TAG", "a listed asset's class is equity until changed: still no tag",
         [{**one, "asset_class": "equity"} for one in E1], [], figures(), etfs=()),
]  # fmt: skip

assert 1000 * 280 - 1000 * 250 == 30_000 and 30_000 * 20 // 100 == 6_000 and 6_000 * 4 // 100 == 240
assert 580_000 - 400_000 == 180_000 and 55_000 * 125 // 1000 == 6_875 and 6_875 * 4 // 100 == 275
assert 500 * 11420 // 100 == 57_100 and 140_000 - 57_100 == 82_900
assert 180_000 - 40_000 - 125_000 == 15_000 and 15_000 * 125 // 1000 == 1_875
assert 1_000 * 15 // 100 + 1_000 * 20 // 100 == 350 and 350 * 4 // 100 == 14

FILES = {"etf.json": CASES}

if __name__ == "__main__":
    for name, data in FILES.items():
        (Path(__file__).parent / name).write_text(json.dumps(data, indent=1) + "\n")
