"""The sentences the tax core says (M15.5). No section number of any Act appears in any of them."""

from __future__ import annotations

#: The label on every output. The journal imports this as its FY note.
WORKING_PAPER = (
    "A working paper: verify with your CA. The broker's own report is the filing source."
)

ACTION_NOUNS = {"BONUS": "bonus", "SPLIT": "split"}


def action_unconfirmed(kind: str, isin: str, day_text: str) -> str:
    return (
        f"A {ACTION_NOUNS.get(kind, 'corporate action')} of {isin} on {day_text} is not "
        "confirmed, so the lots were left as they were. Confirm it and the figures follow."
    )


def action_coming(kind: str, isin: str, day_text: str) -> str:
    """One still to come: it cannot be confirmed before its day (v0.14.0 verification L4)."""
    return (
        f"A {ACTION_NOUNS.get(kind, 'corporate action')} of {isin} on {day_text} is coming. "
        "The lots change once you confirm it, on or after that day."
    )


def fraction_left(kind: str, isin: str, day_text: str) -> str:
    return (
        f"The {ACTION_NOUNS.get(kind, 'corporate action')} of {isin} on {day_text} leaves part "
        "of a share. It is kept as a fraction, not rounded away: enter what the company paid for it."
    )


def bonus_part_left(isin: str, day_text: str, left_qty_u: int) -> str:
    """A bonus on whole shares that does not come out whole: the lots take the whole shares."""
    part = f"{left_qty_u:06d}".rstrip("0")
    return (
        f"The bonus of {isin} on {day_text} leaves 0.{part} of a share over. The lots hold "
        "the whole shares only; a company usually pays the rest in cash, which this paper does "
        "not count: check your bank entry for it."
    )


def audit_above_digital(limit: str) -> str:
    return (
        f"Turnover is above {limit}: a tax audit applies to exchange trading above this. "
        "Ask your CA."
    )


def audit_above_base(base: str, limit: str) -> str:
    return (
        f"Above {base}. The {limit} limit applies when cash dealings are 5% or less, which is "
        "so for exchange trading."
    )


LOW_MARGIN = "A loss or a low margin can need books and an audit in some cases. Ask your CA."
TURNOVER_METHODS = {
    "abs_pnl": "Sum of profits and losses, ICAI method",
    "abs_pnl_plus_sale_premium": "Sum of profits and losses plus premium on options sold",
}

BUCKET_NOUNS = {
    "stcl": "short-term capital loss",
    "ltcl": "long-term capital loss",
    "business": "F&O (business) loss",
    "speculative": "intraday (speculative) loss",
}
TARGET_NOUNS = {
    "short": "short-term gain",
    "long": "long-term gain",
    "business": "F&O profit",
    "speculative": "intraday profit",
}
BUCKET_USE = {
    "stcl": "against capital gains",
    "ltcl": "against long-term capital gains only",
    "business": "against business income only",
    "speculative": "against intraday (speculative) profit only",
}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def set_off_step(step: dict, amount: str, year: str) -> str:
    """One step of a set-off as a sentence; ``year`` is the label of the loss's own year."""
    whose = "This year's" if step["step"] == "same_year" else f"The {year}"
    noun = BUCKET_NOUNS[step["bucket"]]
    return f"{whose} {noun}: {amount} set against this year's {TARGET_NOUNS[step['against']]}."


def carried_on(row: dict, amount: str, year: str, last: str, years: int) -> str:
    noun, use = BUCKET_NOUNS[row["bucket"]], BUCKET_USE[row["bucket"]]
    return f"{_cap(noun)} of {year}: {amount} carried {years} years (to {last}), {use}."


def lapsed(row: dict, amount: str, year: str, last: str) -> str:
    noun = BUCKET_NOUNS[row["bucket"]]
    return f"{_cap(noun)} of {year}: {amount} could be used up to {last}. It has lapsed."


def own_figure(row: dict, amount: str, year: str) -> str:
    noun = BUCKET_NOUNS[row["bucket"]]
    return f"SUDARSHAN's own figure for the {noun} of {year} is {amount}; yours is used."


def other_heads(amount: str) -> str:
    return (
        f"Available against other income this year except salary: {amount}; what is not used "
        "is carried, against business income only."
    )


CAPITAL_ORDER = (
    "Order used: this year's losses first, then earlier years' oldest first, a short-term "
    "loss before a long-term one of the same year. Verify with your CA."
)
SPECULATIVE_STAYS = "An intraday (speculative) loss cannot reduce any other income."
SET_OFF_ORDER = (
    "Order used: this year's losses first, then earlier years' oldest first, an intraday "
    "(speculative) loss before a business loss. Verify with your CA."
)

#: What the working paper never works out, each as one line.
NOT_COMPUTED = (
    "Tax at slab rates, surcharge, rebate and the choice of regime.",
    "The unused basic exemption against these gains.",
    "Set-off of a business loss against other income, and of any loss across heads.",
    "The presumptive scheme, and whether books or an audit are needed.",
    "Other business expenses (data, software, internet, an office).",
    "Rules against wash sales and bonus or dividend stripping.",
    "The extra tax on a promoter in a buyback.",
    "ETF units you have not tagged as an equity ETF, REIT and InvIT units, gold bonds, "
    "government securities, debentures and preference shares: of what trades on the exchange, "
    "only a company's equity share, or an equity ETF by your own tag, is computed. A sale of any "
    "other is listed with its value.",
    "Debt funds, unlisted shares, property, gold, crypto and foreign assets.",
)
CESS_LABEL = "cess at 4%, before surcharge"
EXEMPT_ORDERS = {
    "highest_rate_first": "against the gains taxed at the higher rate first",
    "chronological": "against the earlier gains first",
}


def exempt_order(order: str) -> str:
    return (
        "This year has long-term gains at two rates. The exemption and losses were used "
        f"{EXEMPT_ORDERS[order]}. Verify the order with your CA."
    )


def count_of(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def unknown_cost(count: int) -> str:
    return count_of(count, "sale has", "sales have") + " no purchase record and is in no total."


def needs_fmv(count: int) -> str:
    return (
        count_of(count, "sale needs", "sales need")
        + " the price of 31 January 2018. Add it under Inputs; until then it is in no total."
    )


def assumed_zero(count: int) -> str:
    return (
        count_of(count, "option was", "options were")
        + " open past expiry with no settlement record and taken as expired worthless."
    )


def unknown_settlement(count: int, options: bool = False) -> str:
    """``options``: some of them are options that wait for the settlement the owner confirms."""
    what = ("contract was", "contracts were") if options else ("future was", "futures were")
    return (
        count_of(count, *what)
        + " open past expiry with no settlement price. It is listed and in no total."
    )


def not_computed_sales(count: int, amount: str) -> str:
    return (
        count_of(count, "sale", "sales")
        + f" of assets outside this working paper (sale value {amount}) are not computed."
    )


#: What a sale outside the paper is told, by ``classify.why_not`` (v0.13.0 verify N9). Neither
#: kind is computed.
WHY_NOT = {
    "no_isin": "Add its ISIN in the tab to have it computed.",
    "etf_unit": (
        "An ETF is counted only once you tag it as an equity ETF (taxed like shares). Tag it only "
        "if it holds Indian shares."
    ),
}
#: The owner's choice on an ETF, word for word wherever it is offered (types.ts has the twin).
EQUITY_ETF = "Equity ETF (taxed like shares)"
#: What each kind of ETF that is never offered the choice is called (``classify.ETF_KINDS``).
ETF_NOUNS = {
    "gold": "a gold ETF",
    "silver": "a silver ETF",
    "liquid": "a liquid ETF",
    "bond": "a bond ETF",
    "overseas": "an overseas ETF",
}


def etf_not_equity(kind: str) -> str:
    """Why the choice is not offered on an ETF whose name or class says what it is."""
    return (
        f"This is {ETF_NOUNS[kind]} by its name or class. It is not taxed like shares, so it is "
        "not counted here: ask your CA."
    )


def equity_etfs(isins: list[str]) -> str:
    """How many holdings the owner's tag alone put in the figures, for the CA to confirm."""
    one = len(isins) == 1
    return (
        f"{count_of(len(isins), 'holding is', 'holdings are')} counted as "
        f"{'an equity ETF' if one else 'equity ETFs'}, taxed like shares, by your own tag: "
        f"{', '.join(isins)}. Your CA should confirm that {'it is' if one else 'each is'} an "
        "equity ETF."
    )


EXPENSES_ALLOCATED = (
    "Share-market charges are Upstox's total for the year, shared between intraday and "
    "delivery by traded value and over delivery sales by sale value (allocated). STT is "
    "left out of capital gains and kept in business charges."
)
EXPENSES_LEFT_OUT = (
    "Charges are not taken off share gains here, so the gains shown are slightly larger."
)
CHARGES_OF_OTHERS = (
    "Upstox's share-market charges also cover the sales and purchases this paper does not "
    "compute. Their part, by traded value, is taken off nothing here."
)
CHARGES_UNKNOWN = "Upstox's charges for {segment} are not read yet; none are taken off."
BUYBACK_NOTE = (
    "A buyback is worked out by the rule of its date; from 1 April 2026 as an ordinary sale "
    "of a listed share. Verify with your CA."
)
BUSINESS_LOSS_AND_GAINS = (
    "A business loss of this year can also reduce these capital gains; that sum is your CA's "
    "and is not taken here."
)
