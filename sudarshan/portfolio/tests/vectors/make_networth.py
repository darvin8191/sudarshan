"""Generator of networth.json: what the household is worth, the line over time, the trading cash.

Every expected rupee figure of a case is typed here by hand, worked out in the case's ``why``; the
rest of the answer (Today, the bars, the members) comes from the evaluator in portfolio_vector_tools
and from the sums below, and the two must agree or nothing is written. Imports nothing from
sudarshan. The phone's networth.ts and the service's core/networth.py both run ``figures``.

Run: python3 make_networth.py
"""

from pathlib import Path

from portfolio_vector_tools import U, figures_of, held, totals_of, write_all

ME, B = 1, 2  # the account owner, and a second member


def line(account, shares, cost_rupees, opened=None, inn=0, out=0):
    qty = round(shares * U)
    return {"account_id": account, "qty_u": qty, "open_qty_u": qty if opened is None else opened * U,
            "cost_paise": cost_rupees * 100, "in_today_paise": inn, "out_today_paise": out,
            "over_year_qty_u": 0}  # fmt: skip


def row(ident, kind, asset_class, price, prev, *lines, mode=None, known=True):
    """``price`` and ``prev`` in rupees (None: not known)."""
    mode = mode or {"listed": "ok", "mf": "ok", "manual": "none"}[kind]
    return {"asset": {"id": ident, "kind": kind, "asset_class": asset_class}, "known_class": known,
            "today_mode": mode,
            "price": {"price_u": None if price is None else round(price * 10_000),
                      "prev_close_u": None if prev is None else round(prev * 10_000)},
            "lines": list(lines)}  # fmt: skip


def part(key, name, member, rows=(), cash=None, loans=(), state="ok", closed=0, base=0, tab=None):
    return {"key": key, "tab_id": tab, "name": name, "member_id": member, "state": state,
            "rows": list(rows), "cash_paise": cash, "closed_today_paise": closed,
            "closed_today_base_paise": base,
            "loans": [{"asset_id": 900 + n, "outstanding_paise": rupees * 100}
                      for n, rupees in enumerate(loans)]}  # fmt: skip


def shares(*rows, state="ok"):
    return part("shares", "Upstox shares", ME, rows, state=state)


def cash(rupees, state="ok"):
    return part("cash", "Cash at Upstox", ME, cash=None if rupees is None else round(rupees * 100),
                state=state)  # fmt: skip


def evaluated(parts, member):
    """The answer worked out again: one flat list of rows, then sums by kind and by member."""
    mine = [p for p in parts if member is None or p["member_id"] == member]
    known = [p for p in mine if p["state"] != "unavailable"]
    rows = [r for p in known for r in p["rows"]]
    sold = [p["closed_today_paise"] for p in known if p["closed_today_paise"] is not None]
    blind = sum(p["closed_today_paise"] is None for p in known)
    fx = {"closed_today_paise": sum(sold),
          "closed_today_base_paise": sum(p["closed_today_base_paise"] for p in known
                                         if p["closed_today_paise"] is not None),
          "money_in_paise": 0, "money_out_paise": 0, "fees_paise": 0, "realised_paise": 0,
          "income_paise": 0}  # fmt: skip
    tab = totals_of(rows, fx)
    if tab["today"]["state"] != "ok" and blind:
        tab["today"]["state"] = "unknown"
    kinds, members = {}, {}
    for p in mine:
        have = members.setdefault(p["member_id"], [0, 0])
        have[1] += sum(loan["outstanding_paise"] for loan in p["loans"])
        if p not in known:
            continue
        for r in filter(held, p["rows"]):
            value = figures_of(r)["value_paise"]
            key = r["asset"]["asset_class"] if r["known_class"] else ""
            kinds[key] = kinds.get(key, 0) + value
            have[0] += value
        if p["cash_paise"] is not None:
            kinds["cash"] = kinds.get("cash", 0) + p["cash_paise"]
            have[0] += p["cash_paise"]
    order = sorted((k for k in kinds if kinds[k]), key=lambda k: (-kinds[k], k))
    people = sorted(members, key=lambda m: 10**9 if m is None else m)
    return {"unpriced": tab["unpriced"], "today": tab["today"], "sold_unknown": blind,
            "missing": sorted({p["name"] for p in mine if p not in known},
                              key=[p["name"] for p in mine].index),
            "kinds": [{"key": k, "paise": kinds[k]} for k in order],
            "members": [{"member_id": m, "assets_paise": members[m][0],
                         "loans_paise": members[m][1],
                         "net_paise": members[m][0] - members[m][1]} for m in people]}  # fmt: skip


def case(cid, why, parts, *asked):
    """``asked``: (member or None, assets in rupees, loans in rupees, Today in rupees or None)."""
    out = []
    for member, assets, loans, today in asked:
        rest = evaluated(parts, member)
        a, b = round(assets * 100), round(loans * 100)
        assert sum(m["assets_paise"] for m in rest["members"]) == a, (cid, member, "assets", rest)
        assert sum(m["loans_paise"] for m in rest["members"]) == b, (cid, member, "loans")
        assert sum(k["paise"] for k in rest["kinds"]) == a, (cid, member, "kinds")
        want = None if today is None else round(today * 100)
        assert rest["today"]["paise"] == want, (cid, member, "today", rest["today"])
        out.append({"member_id": member, "expect": {"assets_paise": a, "loans_paise": b,
                                                    "net_paise": a - b, **rest}})  # fmt: skip
    return {"id": cid, "why": why, "parts": parts, "asked": out}


HOUSE = [
    shares(row(1, "listed", "equity", 1500, 1480, line(1, 100, 120_000)),
           row(-2, "listed", "other", 60, 61, line(1, 500, 25_000), known=False)),
    cash(40_000.50),
    part("tab", "Family demat", ME, [row(3, "listed", "equity", 250, 250, line(2, 40, 8_000))], tab=3),
    part("tab", "Family demat", B, [row(3, "listed", "equity", 250, 250, line(3, 60, 9_000))], tab=3),
    part("tab", "Funds", B, [row(4, "mf", "mf_equity", 45.6789, 45, line(4, 109.459, 4_000))], tab=4),
    part("tab", "Home", ME, [row(5, "manual", "real_estate", 5_000_000, None, line(5, 1, 4_000_000))],
         loans=[3_000_000], tab=5),
]  # fmt: skip
FIGURES = [
    case("H1", "Shares 1,50,000 + 30,000; cash 40,000.50; the demat 10,000 of one member and 15,000 "
         "of the other; 109.459 units at 45.6789 are 4,999.97 (4,999.9666...); the flat 50,00,000 less "
         "its loan of 30,00,000. Today: +2,000, -500, 0, 0, and the fund 109.459 x 0.6789: 4,999.97 less "
         "4,925.66 (4,925.655 rounds up) is 74.31.", HOUSE,
         (None, 5_250_000.47, 3_000_000, 1_574.31), (ME, 5_230_000.50, 3_000_000, 1_500),
         (B, 19_999.97, 0, 74.31)),
    case("H2", "The Upstox shares could not be read: they are left out and named, never 0. Assets "
         "are H1's less 1,80,000, and Today has no share of theirs.",
         [shares(state="unavailable"), *HOUSE[1:]],
         (None, 5_070_000.47, 3_000_000, 74.31), (ME, 5_050_000.50, 3_000_000, 0),
         (B, 19_999.97, 0, 74.31)),
    case("H3", "Neither the shares nor the cash could be read and there is nothing else: no asset, "
         "both named, and no Today.",
         [shares(state="unavailable"), cash(None, "unavailable")], (None, 0, 0, None)),
    case("H4", "A holding with no price is counted at what it cost (9,000) and said; one with no "
         "previous close has a value (2,000) and no Today; the third moves by 10.",
         [part("tab", "Stocks", ME, [row(1, "listed", "equity", None, None, line(2, 10, 9_000)),
                                     row(2, "listed", "equity", 200, None, line(2, 10, 1_500)),
                                     row(3, "listed", "equity", 101, 100, line(2, 10, 900))], tab=2)],
         (None, 12_010, 0, 10)),
    case("H5", "A fund whose NAV of the day is not out waits; gold typed by hand has no Today: the "
         "whole has none either.",
         [part("tab", "Slow", ME, [row(1, "mf", "mf_debt", 20, None, line(2, 100, 1_900), mode="pending"),
                                   row(2, "manual", "gold", 6_000, None, line(2, 10, 50_000))], tab=2)],
         (None, 62_000, 0, None)),
    case("H6", "Sold out today: 150 of Today with nothing held; in the second tab a sale has no "
         "previous close, so its part of Today is not known and is counted as such.",
         [part("tab", "One", ME, [], closed=15_000, base=100_000, tab=2),
          part("tab", "Two", ME, [], closed=None, tab=3)], (None, 0, 0, 150)),
    case("H7", "Only the sale without a previous close: Today is not known, never 0.",
         [part("tab", "Two", ME, [], closed=None, tab=3)], (None, 0, 0, None)),
    case("H8", "Each line is rounded on its own, as on its tab: 1 unit at 0.0050 is half a paisa and "
         "rounds up to 0.01 in each of the three lines, 0.03 and not 0.02.",
         [part("tab", "Dust", ME, [row(1, "listed", "equity", 0.005, 0.005, line(2, 1, 0), line(3, 1, 0))],
               tab=2),
          part("tab", "Dust", B, [row(1, "listed", "equity", 0.005, 0.005, line(4, 1, 0))], tab=2)],
         (None, 0.03, 0, 0), (ME, 0.02, 0, 0), (B, 0.01, 0, 0)),
    case("H9", "More is owed than held, and the trading account is 1,250 short: 10,000 less 1,250 "
         "less 25,000 is -16,250. The second loan is no one member's.",
         [cash(-1_250), part("tab", "Mixed", ME, [row(1, "manual", "other", 10_000, None, line(2, 1, 9_000))],
                             loans=[20_000], tab=2),
          part("tab", "Mixed", None, loans=[5_000], tab=2)],
         (None, 8_750, 25_000, None), (ME, 8_750, 20_000, None)),
    case("H10", "Nobody holds anything yet.", [shares(), cash(0)], (None, 0, 0, None)),
]  # fmt: skip


def group(key, total, **lines):
    return {"key": key, "label": key, "total_paise": None if total is None else total * 100,
            "lines": [{"key": k.replace("__", "."), "label": k, "paise": v * 100}
                      for k, v in lines.items()]}  # fmt: skip


FREE, LATER = "cash_available_to_trade", "cash_unavailable_to_trade"
CASH = [
    {"id": "C1", "why": "Free 60,000; margin 45,000 of which 5,000 is a loss already made, so 40,000 "
     "is held; 2,000 of profit comes tomorrow and 500 from before. The pledge's 25,000 is not money.",
     "funds": {"available_paise": 8_500_000, "groups": [
         group(FREE, 60_000, cash__opening_balance=105_000, margin_used__total=45_000,
               margin_used__loss__total=5_000),
         group("pledge_available_to_trade", 25_000, margin_from_pledge__total=25_000),
         group(LATER, None, unsettled_profit__todays_profit=2_000, unsettled_profit__previous_days=500)]},
     "expect": {"free": 6_000_000, "held": 4_000_000, "unsettled": 250_000, "paise": 10_250_000}},
    {"id": "C2", "why": "Upstox does not say what is held as margin: only the free cash counts, and "
     "held is not known, not 0.",
     "funds": {"available_paise": 100, "groups": [group(FREE, 1_000)]},
     "expect": {"free": 100_000, "held": None, "unsettled": 0, "paise": 100_000}},
    {"id": "C3", "why": "The margin is a loss and nothing else: no money is held behind it.",
     "funds": {"available_paise": 100, "groups": [
         group(FREE, 9_000, margin_used__total=1_000, margin_used__loss__total=1_000)]},
     "expect": {"free": 900_000, "held": 0, "unsettled": 0, "paise": 900_000}},
    {"id": "C4", "why": "Pledged shares alone, and no figure for the free cash: not known.",
     "funds": {"available_paise": 2_500_000, "groups": [
         group(FREE, None), group("pledge_available_to_trade", 25_000)]}, "expect": None},
    {"id": "C5", "why": "The funds were not read.", "funds": None, "expect": None},
]  # fmt: skip
D = [20261102, 20261103, 20261104, 20261105, 20261106, 20261109]
LINES = [
    {"id": "L1", "why": "The line starts on the first day both have a figure. The 5th was not "
     "recorded: a gap, not a drop to the tab's 20; the 9th goes on.", "days": D,
     "layers": [[[20261103, 1_000], [20261104, 1_100], [20261105, None], [20261106, 1_200],
                 [20261109, 1_250]], [[d, 2_000] for d in D]], "loans": [],
     "expect": [[20261103, 3_000], [20261104, 3_100], [20261105, None], [20261106, 3_200],
                [20261109, 3_250]]},
    {"id": "L2", "why": "A loan of 500 taken on the 4th and paid down to 300 on the 8th, a Sunday; "
     "before the 4th nothing was owed. A layer that does not name a day has no figure for it.",
     "days": D, "layers": [[[d, 1_000] for d in D if d != 20261106]],
     "loans": [[[20261104, 500], [20261108, 300]]],
     "expect": [[20261102, 1_000], [20261103, 1_000], [20261104, 500], [20261105, 500],
                [20261106, None], [20261109, 700]]},
    {"id": "L3", "why": "No day has every figure: no line at all.", "days": D,
     "layers": [[], [[d, 1] for d in D]], "loans": [], "expect": []},
]  # fmt: skip
S = U  # one share
VALUES = [
    {"id": "V1", "why": "10 shares bought on the 3rd at a close of 100, 4 sold on the 5th, the rest "
     "on the 9th. The 4th has no close of its own: not known. After the last sale: nothing, known.",
     "days": D, "changes": [[20261103, 1, 7, 10 * S], [20261105, 1, 7, -4 * S], [20261109, 1, 7, -6 * S]],
     "quotes": {"7": {"kind": "listed", "prices": [[20261103, 1_000_000], [20261105, 1_100_000],
                                                   [20261106, 1_200_000]]}},
     "expect": [[20261102, 0], [20261103, 100_000], [20261104, None], [20261105, 66_000],
                [20261106, 72_000], [20261109, 0]]},
    {"id": "V2", "why": "Gold typed at 6,000 on 28 Oct and 6,100 on the 5th; the newest value holds. "
     "Moved from one account of the member to another on the 4th, it is still 2 units.", "days": D,
     "changes": [[20261028, 1, 8, 2 * S], [20261104, 1, 8, -2 * S], [20261104, 2, 8, 2 * S]],
     "quotes": {"8": {"kind": "manual", "prices": [[20261028, 60_000_000], [20261105, 61_000_000]]}},
     "expect": [[20261102, 1_200_000], [20261103, 1_200_000], [20261104, 1_200_000],
                [20261105, 1_220_000], [20261106, 1_220_000], [20261109, 1_220_000]]},
]  # fmt: skip

if __name__ == "__main__":
    write_all({"networth.json": {"figures": FIGURES, "cash": CASH, "lines": LINES, "values": VALUES}},
              Path(__file__).parent)  # fmt: skip
