"""Every sentence the automation says to the owner (M12.1, M6.8). Pure.

Each names the strategy, says what was not done and what to check, in a trader's words: no status
code, no route, no exception name. Fixed vocabulary: Active, Stopped, Live, Sandbox, alert,
strategy, "not sent", "not confirmed". The sentence scan in the tests walks every function here
with sample values and the source itself for words that must never appear.
"""

from __future__ import annotations

import re

from . import chart as charts
from . import hours, rules
from . import model as m

_MONTHS = {
    "JAN": "Jan", "FEB": "Feb", "MAR": "Mar", "APR": "Apr", "MAY": "May", "JUN": "Jun",
    "JUL": "Jul", "AUG": "Aug", "SEP": "Sep", "OCT": "Oct", "NOV": "Nov", "DEC": "Dec",
}  # fmt: skip
_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip
_CONTRACT = re.compile(r"([A-Z0-9&-]+?)(\d{2})([A-Z]{3})(\d{2})(?:FUT|(\d+(?:\.\d+)?)(CE|PE))")
_INDIA_S = 19_800  # +5:30
_SIDE = {1: "long", -1: "short", 0: "flat"}
_ORDER = {1: "buy", -1: "sell", 0: "exit"}


def clock(epoch_s: float) -> str:
    """HH:MM:SS in India."""
    seconds = int(epoch_s + _INDIA_S) % 86_400
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def span(seconds: float) -> str:
    """A length of time as a trader says it: 45 s, 2 min 10 s, 3 h 5 min."""
    whole = abs(int(seconds))
    if whole < 60:
        return f"{whole} s"
    if whole < 3600:
        return f"{whole // 60} min {whole % 60} s" if whole % 60 else f"{whole // 60} min"
    return f"{whole // 3600} h {whole % 3600 // 60} min"


def contract_name(symbol: str | None) -> str:
    """``NIFTY24NOV26FUT`` as ``NIFTY 24 Nov FUT``; ``NIFTY24NOV2625000CE`` as
    ``NIFTY 24 Nov 25000 CE``; a share's symbol as it is."""
    found = _CONTRACT.fullmatch(symbol or "")
    if not found or found.group(3) not in _MONTHS:
        return symbol or "the contract"
    base, day, month, _year, strike, side = found.groups()
    tail = f"{strike} {side}" if strike else "FUT"
    return f"{base} {int(day)} {_MONTHS[month]} {tail}"


def _is_option(symbol: str | None) -> bool:
    """An option's symbol, never a share whose name happens to end in CE or PE (RELIANCE)."""
    found = _CONTRACT.fullmatch(symbol or "")
    return bool(found and found.group(6))


def side(target: int) -> str:
    return _SIDE[(target > 0) - (target < 0)]


def _what(target: int) -> str:
    return _ORDER[(target > 0) - (target < 0)]


def product_name(product: str) -> str:
    return {"MIS": "Intraday", "NRML": "Carry", "CNC": "Delivery"}.get(product, product)


def trades(strategy: m.Strategy) -> str:
    """The card's line: what the strategy trades, how, and how much."""
    if strategy.size_mode == m.SCALED:
        unit = "lot" if strategy.exchange in ("NFO", "BFO") else "share"
        most = strategy.max_lots or 0
        size = f"chart size x {strategy.multiplier:g}, at most {most} {unit}" + (
            "" if most == 1 else "s"
        )
    elif strategy.lots:
        size = f"{strategy.lots} lot" + ("" if strategy.lots == 1 else "s")
    else:
        size = f"{strategy.quantity} share" + ("" if strategy.quantity == 1 else "s")
    if strategy.kind == m.OPTION:
        when = {"nearest": "nearest expiry", "next": "next expiry", "month": "this month"}
        what = (
            f"{strategy.underlying} option, {when.get(strategy.expiry_rule or '', 'nearest expiry')}, "
            f"{strategy.strike_offset or 'ATM'}"
        )
    elif strategy.expiry_rule in ("month", "next_month"):
        when = "this month" if strategy.expiry_rule == "month" else "next month"
        what = f"{strategy.underlying} future, {when}"
    else:
        what = (
            contract_name(strategy.underlying) if strategy.kind == m.SAME else strategy.underlying
        )
        named = charts.read(strategy.chart) if strategy.kind == m.SAME else None
        if named is not None and named.month:
            what = f"{strategy.underlying} future, {_month_year(named.month)}"
        elif named is not None:
            what = named.ticker
    return f"{what} · {product_name(strategy.product)} · {size}"


# ---- the market's hours (hours.py) ---------------------------------------------------------------

#: Each exchange as the dashboard's market hours name it.
EXCHANGES = {
    "NSE": "NSE cash",
    "BSE": "BSE cash",
    "NFO": "NSE F&O",
    "BFO": "BSE F&O",
    "MCX": "MCX",
}


def moment(at_ms: int, now_ms: int) -> str:
    """A moment as a trader says it: ``09:15`` today, ``09:15 on Thu 24 Dec`` on another day."""
    at = hours.india(at_ms)
    if at.date() == hours.india(now_ms).date():
        return f"{at:%H:%M}"
    return f"{at:%H:%M} on {at:%a} {at.day} {at:%b}"


def shut(session: hours.Session) -> str:
    """Why the exchange is closed and when it opens: ``NSE F&O closed at 15:45 and opens at 09:15
    on Thu 24 Dec``."""
    who = EXCHANGES.get(session.exchange, session.exchange)
    then = ""
    if session.next_open_ms is not None:
        then = f"opens at {moment(session.next_open_ms, session.at_ms)}"
    if session.ended:
        why = f"closed at {moment(session.closes_ms, session.at_ms)}"
    elif session.opens_ms is not None:  # before today's open
        return f"{who} {then}"
    else:
        day = _plain(session.holiday) or f"{hours.india(session.at_ms):%A}"
        why = f"is closed today ({day})"
    return f"{who} {why} and {then}" if then else f"{who} {why}"


def market_closed(name: str, target: int, session: hours.Session, fired_s: int,
                  symbol: str | None = None, side_: str | None = None, points: int = 0,
                  intraday: bool = False, scaled: bool = False) -> str:  # fmt: skip
    """An alert that came while its exchange was closed. Nothing was sent, and nothing is sent
    later: what the owner has to do himself is said.

    ``symbol`` and ``side_`` are what the strategy holds (none: nothing); ``points`` is the way that
    position points on the chart (+1 long, -1 short; an option strategy's put is short)."""
    came = f"{'an' if target == 0 else 'a'} {_what(target)} alert"
    if session.ended and session.opens_ms <= fired_s * 1000 < session.closes_ms:
        # Fired inside the session and here after it: the two times say how close it was.
        came += (
            f" fired at {clock(fired_s)} came at {clock(session.at_ms // 1000)}, after the close,"
        )
    else:
        came += " came while the market was closed"
    first, when = f"{name}: {came} and was not sent.", f"{shut(session)}."
    then = "then" if session.next_open_ms is not None else "when it opens"
    if symbol is None:
        return f"{first} {when} Enter by hand {then} if you still want it."
    held = contract_name(symbol)
    if points == (target > 0) - (target < 0):
        more = (
            f" The chart's size may have changed: check it in Positions {then}." if scaled else ""
        )  # with a fixed size the position is already what the chart says
        return f"{first} {when} {name} already holds {side_} {held}.{more}"
    if intraday and session.ended:
        return (
            f"{first} {when} {held} was intraday, and intraday positions are closed before the "
            "session ends. Check Positions: if it is still open, close it there."
        )
    if target == 0:
        return (
            f"{first} {name} still holds {side_} {held}. {when} Close it yourself in Positions "
            f"{then}: SUDARSHAN does not send this exit later."
        )
    return (
        f"{first} The chart says {side(target)} and {name} still holds {side_} {held}. {when} Set "
        f"the position by hand {then}: SUDARSHAN does not send this alert later."
    )


def later_ones() -> str:
    """Said on Telegram with the first entry refused while the market is closed."""
    return "Other entry alerts until it opens are only in the Log."


def hours_unread(
    name: str, target: int, symbol: str | None = None, side_: str | None = None
) -> str:
    """The market's hours could not be read: an order that opens, adds or reverses is not sent on
    a guess. An exit is: a closed market refuses it, and that is said."""
    said = (
        f"{name}: the market's hours could not be read, so its {_what(target)} alert was not sent."
    )
    if symbol is None:
        return f"{said} Enter by hand if the market is open and you still want it."
    return (
        f"{said} {name} still holds {side_} {contract_name(symbol)}. Set the position by hand if "
        "the market is open."
    )


def not_now(session: hours.Session) -> str:
    """The Check sheet's line while the exchange is closed. What the pasted alert would do is
    said as in market hours."""
    return f"{shut(session)}. An alert that comes before that is not sent."


def unsent(name: str, target: int, at_ms: int, now_ms: int, symbol: str, side_: str,
           intraday: bool = False) -> str:  # fmt: skip
    """The card's line while a position stands that the chart no longer has."""
    what = f"{'An' if target == 0 else 'A'} {_what(target)} alert"
    first = f"{what} came at {moment(at_ms, now_ms)} while the market was closed and was not sent."
    held = contract_name(symbol)
    if intraday:
        return (
            f"{first} {held} was intraday, and intraday positions are closed before the session "
            "ends. If it is still open, close it in Positions."
        )
    do = "Close it yourself in Positions" if target == 0 else "Set it by hand in Positions"
    return f"{first} {name} still holds {side_} {held}. {do}."


def unsent_short(target: int) -> str:
    """The same, in ``/auto``'s one line for a strategy."""
    article = "an" if target == 0 else "a"
    return (
        f"{article} {_what(target)} alert came while the market was closed and was not sent: "
        "check Positions"
    )


def _plain(text: str) -> str:
    """The calendar's own name for a day, as one short line."""
    return " ".join(re.sub(r"[^\w ,.'()/&-]|_", " ", str(text or "")).split())[:60]


# ---- one alert's verdict ------------------------------------------------------------------------


def repeat(fired_s: int) -> str:
    return f"Repeat of the alert fired at {clock(fired_s)}. Nothing was sent."


def out_of_order(name: str, fired_s: int) -> str:
    return (
        f"{name}: an alert fired at {clock(fired_s)} arrived after a newer one and was not applied."
    )


def late(name: str, target: int, late_s: int, last_target: int) -> str:
    if late_s < 0:
        return (
            f"{name}: a {_what(target)} alert carries a time {span(late_s)} ahead of this server's "
            "clock and was not sent. Check the alert message in Alert set-up."
        )
    return (
        f"{name}: a {_what(target)} alert arrived {span(late_s)} late and was not sent. The chart "
        f"says {side(target)}; SUDARSHAN last left {name} {side(last_target)}. Enter by hand if "
        "you still want it."
    )


def late_note(late_s: int) -> str:
    if late_s < 0:
        return (
            f"(the alert carries a time {span(late_s)} ahead of this server's clock; check the "
            "alert message in Alert set-up)"
        )
    return f"(alert was {span(late_s)} late)"


def stopped(name: str, exits_only: bool, target: int) -> str:
    if exits_only:
        return (
            f"{name} is stopped for new entries, so its {_what(target)} alert was not sent. Its "
            "exit alert still goes."
        )
    return f"{name} is stopped. Its alerts are being ignored."


def capped(name: str, most: int) -> str:
    return (
        f"{name} sent {most} alerts today, the most you allow. It will take no new entries today. "
        "Its exit alert still goes."
    )


def gap(name: str, target: int, went: bool | None = True) -> str:
    """An alert that shows the one before it is missing. ``went``: whether its own order did, or
    None when that is not confirmed (E59: it said "applied" over an order that was refused)."""
    first = f"{name}: an earlier alert did not arrive"
    if went:
        return f"{first}. This one was applied: now {side(target)}."
    how = "was not sent" if went is False else "is not confirmed"
    return f"{first}, and the order of this one {how}."


BAD = {
    "not_json": "the alert message is not the one SUDARSHAN gave you",
    "not_object": "the alert message is not the one SUDARSHAN gave you",
    "version": "the alert message is from another version of SUDARSHAN",
    "unknown_key": "the alert message has a part SUDARSHAN did not give you",
    "too_long": "a value in the alert message is too long",
    "position": "the alert message does not say long, short or flat",
    "before": "the alert message does not say where the strategy was before",
    "fired": "the alert message does not carry the time it fired",
    "bar": "the alert message carries a bar time that cannot be read",
    "number": "a quantity in the alert message is not a number",
    "mismatch": "the direction and the size in the alert message disagree",
}


def bad_message(name: str, reason: str, what: str = "") -> str:
    if reason == "placeholder":
        left = what if what.startswith("{{") and what.endswith("}}") else "a placeholder"
        return (
            f"{name}: the alert message still has {left.replace('{{', '').replace('}}', '')} in "
            "it, not filled in. That placeholder works only in a strategy's alert. Nothing was "
            "sent. Copy the message for your kind of alert from Alert set-up."
        )
    return f"{name}: {BAD.get(reason, BAD['not_json'])}. Nothing was sent. Copy it again from Alert set-up."


def wrong_chart(name: str, sent: str, chart: str) -> str:
    return (
        f"{name}: the alert came from the chart {sent}, and this strategy is set up for {chart}. "
        "Nothing was sent. Put the alert on the right chart, or change the chart in the strategy."
    )


def delayed_chart(name: str) -> str:
    return (
        f"{name}: this chart shows delayed prices, so its alert was not sent to Upstox. Use a "
        "chart with real-time prices for a Live strategy."
    )


def _unread(chart: str) -> tuple[str, str]:
    """Why a chart's name is not read, and what to choose in its place."""
    named = charts.read(chart)
    if named is not None and named.form == charts.OPTION:
        return (
            f"SUDARSHAN cannot read the chart name of a BSE option yet ({chart}).",
            "Choose An option as what the strategy trades, and name its index, such as SENSEX, and "
            "BFO: a long alert then buys a call and a short one a put.",
        )
    return (
        f"SUDARSHAN cannot tell whose future {chart} is, because BSE's charts name a share by a "
        "code.",
        "Choose A future as what the strategy trades, and name the share, such as RELIANCE, and "
        "BFO.",
    )


def unread_chart(chart: str) -> str:
    """The refusal to save a strategy on a chart whose name is not read."""
    return " ".join(_unread(chart))


def _month_year(month: str) -> str:
    """``2026-12`` as ``December 2026``."""
    return f"{_MONTH_NAMES[int(month[5:]) - 1]} {month[:4]}"


def _months_future(chart: str) -> tuple[str, str]:
    """A dated chart's contract as a trader says it, and the chart that moves on by itself:
    ``NSE:NIFTYZ2026`` is ``the December 2026 future of NIFTY`` and ``NSE:NIFTY1!``."""
    named = charts.read(chart)
    if named is None or named.month is None:
        return f"the future {chart}", "that ends in 1!"
    return f"the {_month_year(named.month)} future of {named.name}", named.follows


def not_mapped(name: str, reason: str, what: str = "") -> str:
    future, follows = _months_future(what)
    said = {
        "unknown": (
            f"TradingView sent {what}, which SUDARSHAN cannot match to a contract. Nothing was "
            "sent. Open the strategy and choose what it trades."
        ),
        "no_chart": (
            "the alert does not name its chart, and this strategy trades what its chart shows. "
            "Nothing was sent. Copy the alert message again from Alert set-up."
        ),
        "not_listed": (
            f"{contract_name(what)} is not in today's contract list yet. Nothing was sent."
        ),
        "no_expiry": (
            f"no open {what} future is in today's contract list. Nothing was sent. Check the name "
            f"in the strategy, and that {what} still has futures."
        ),
        "no_option_expiry": (
            f"no open {what} option expiry is in today's contract list. Nothing was sent."
        ),
        "no_price": (
            f"the last price of {what} could not be read, so no strike was chosen. Nothing was "
            "sent."
        ),
        "no_strike": (
            f"the strike this strategy asks for is not in today's contract list for {what}. "
            "Nothing was sent."
        ),
        "master": (
            "today's contract list is not loaded yet. Nothing was sent. It loads when you log in "
            "to Upstox."
        ),
        "commodity": "Commodity strategies are not supported yet. Nothing was sent.",
        "index": (
            f"{what} is an index and cannot be traded itself. Nothing was sent. Open the strategy "
            "and choose its future as what it trades."
        ),
        "unread": " Nothing was sent. Open the strategy. ".join(_unread(what)),
        "expired": (
            f"{future} has stopped trading. Nothing was sent. Put the alert on the chart {follows}, "
            "which moves to the next month by itself, and write that chart in the strategy."
        ),
        "not_yet": (
            f"{future} is not in today's contract list yet. Nothing was sent. Until it is, put the "
            f"alert on the chart {follows} and write that chart in the strategy."
        ),
        "last_day": (
            f"{future} stops trading today, and a carry position is not opened in it on its last "
            f"day. Nothing was sent. Put the alert on the chart {follows} and write that chart in "
            "the strategy: from the expiry day on it trades the next month's future."
        ),
    }
    return f"{name}: {said.get(reason, said['unknown'])}"


def too_close(name: str, symbol: str, stop_s: int) -> str:
    return (
        f"{name}: {contract_name(symbol)} stops trading at {clock(stop_s)[:5]}. Too close for a "
        "new position. Nothing was sent."
    )


def not_sized(name: str, reason: str, symbol: str = "", figure: int = 0) -> str:
    if reason == "no_size":
        return (
            f"{name}: this alert does not carry the chart's position size, and {name} takes its "
            "size from it. Nothing was sent. Use the strategy alert message from Alert set-up, or "
            "give the strategy a fixed size."
        )
    if reason == "not_whole":
        unit = "a whole number of shares" if figure <= 1 else f"whole lots of {figure}"
        return (
            f"{name}: the chart's size times this strategy's multiplier does not come to {unit} "
            f"of {contract_name(symbol)}. Nothing was sent. Check the multiplier in the strategy."
        )
    if reason == "cap":
        return (
            f"{name}: the chart's size times this strategy's multiplier is above its cap for "
            f"{contract_name(symbol)} ({figure}). Nothing was sent. Raise the cap in the strategy "
            "if you mean to trade this size."
        )
    if reason == "freeze":
        return (
            f"{name}: its size is above the most the exchange takes in one order for "
            f"{contract_name(symbol)} ({figure}). Nothing was sent. Make the strategy smaller."
        )
    return (
        f"{name}: the lot size of {contract_name(symbol)} could not be read from today's contract "
        "list. Nothing was sent."
    )


def mode_refused(name: str, reason: str, target: int) -> str:
    what = _what(target)
    if reason == "app_in_analyze":
        return (
            f"The app is in Analyze mode, so {name}'s {what} was not sent. Its exit alerts still "
            "go to Upstox."
        )
    if reason == "guard_not_on":
        return (
            f"{name}'s {what} was not sent: Live automation waits for the risk guard to cover "
            "Live orders. Its exit alerts still go to Upstox."
        )
    if reason == "semi_auto":
        return (
            f"{name}'s {what} was not sent: the app is set to hold orders in the Action Center "
            "for your tap, and automation does not use it. Set order mode to Auto, or trade this "
            "one by hand."
        )
    if reason == "mode_unread":
        return (
            f"{name}'s {what} was not sent: the app could not read whether it holds orders for "
            "your tap. If you still want this trade, place it by hand."
        )
    return (
        f"{name} is a Live strategy, and automation on this server is in Sandbox only, so its "
        f"{what} was not sent anywhere. If {name} still has a position at Upstox, close it "
        "yourself in Positions."
    )


def busy(name: str) -> str:
    return (
        f"{name}: an earlier alert of this strategy is still being handled, so this one was not "
        "sent. If the chart and your position now differ, set the position by hand."
    )


def expires_today(symbol: str) -> str:
    return f"{contract_name(symbol)} expires today."


def holds_nothing(name: str, option: bool = False) -> str:
    """A flat alert for a strategy that holds nothing: a strategy only closes what it opened."""
    if option:
        return f"{name} holds no option. Nothing to send."
    return f"{name} holds no position of its own. Nothing to send."


def expired(name: str, symbol: str) -> str:
    return f"{contract_name(symbol)} expired. {name} now holds nothing."


def day_ended(name: str, symbol: str) -> str:
    return (
        f"{contract_name(symbol)} was an intraday position of an earlier day, and intraday "
        f"positions are closed before the session ends. {name} now holds nothing. If it is "
        "still open, close it in Positions."
    )


# ---- the order's answer -------------------------------------------------------------------------


def sent(name: str, target: int, quantity: int, symbol: str) -> str:
    if target == 0:
        return f"{name}: exit sent for {contract_name(symbol)}."
    if _is_option(symbol):
        return f"{name}: order sent to buy {quantity} {contract_name(symbol)}."
    return f"{name}: order sent to be {side(target)} {quantity} {contract_name(symbol)}."


def two_step_sent(name: str, held: str) -> str:
    """Both orders of a two-step were placed. Placed is not filled: the entry goes once the
    exit's order is accepted, and an exit the exchange rejects afterwards leaves the old
    contract open. The sentence says exactly that much."""
    return (
        f"The exit of {contract_name(held)} was placed first. Placed is not filled: check both "
        "in Orders."
    )


def cut_to_exit(name: str, symbol: str, said: str) -> str:
    """The risk gate cut a reversal to its exit; its own sentence says what went and why."""
    passed_on = _service(said)
    return f"{name}: {passed_on or f'only the exit of {contract_name(symbol)} was sent.'}"


def no_action(name: str, target: int, quantity: int, symbol: str, flat_found: bool) -> str:
    if target == 0 or flat_found:
        return f"{name}: no open position in {contract_name(symbol)}. Nothing to send."
    if _is_option(symbol):
        return f"{name}: already holds {quantity} {contract_name(symbol)}. Nothing to send."
    return f"{name}: already {side(target)} {quantity} {contract_name(symbol)}. Nothing to send."


def order_refused(name: str, said: str) -> str:
    return f"{name}: the order was not sent. {_service(said)}".rstrip()


def not_confirmed(name: str, said: str = "") -> str:
    return f"{name}: the order is not confirmed. Check Orders. {_service(said)}".rstrip()


def exit_first_refused(name: str, held: str, wanted: str, refused: bool) -> str:
    """A two-step whose exit did not go, or may not have: its entry was then not sent."""
    how, look = ("was not sent", "") if refused else ("is not confirmed", " Check Orders.")
    return (
        f"{name}: the exit of {contract_name(held)} {how}, so {contract_name(wanted)} was not "
        f"entered.{look}"
    )


def entry_after_exit(name: str, held: str, wanted: str, said: str, refused: bool) -> str:
    """A two-step whose exit went and whose entry did not, or may not have (E59)."""
    how = "was not sent." if refused else "is not confirmed. Check Orders."
    return (
        f"{name}: the exit of {contract_name(held)} was sent. The order for "
        f"{contract_name(wanted)} {how} {_service(said)}"
    ).rstrip()


def by_hand(
    name: str, sentence: str, target: int, symbol: str | None, side_: str | None, refused: bool,
    *, read: bool = True, said: str = "",
) -> str:  # fmt: skip
    """The alert's own sentence, and what the owner has to do now that its order was refused or is
    not confirmed (E59): for his Telegram, when nobody else tells him. ``symbol`` and ``side_`` are
    what the strategy holds after it (none: nothing). An alert's order is never sent again.

    ``read``: whether the position was read before an exit's refusal: an exit goes only from one.
    When it was not (no login to Upstox, say), and of an order that opens the other side, which goes
    from flat too, what is held is only the strategy's own note: the owner may have closed it.
    ``said`` is the reason, kept out of ``sentence``: a phone shows some 200 characters, so it comes
    last where something may still be held."""
    reason = _service(said)
    if symbol is None or (target != 0 and not refused):
        do = "Enter by hand if you still want it." if target != 0 and refused else ""
        return " ".join(part for part in (sentence, reason, do) if part)
    contract = contract_name(symbol)
    if target == 0 and refused and read:
        do = (
            f"{name} still holds {side_} {contract}. Close it yourself in Positions: SUDARSHAN "
            "does not send this exit again."
        )
    elif target == 0:
        again = ": SUDARSHAN does not send this exit again." if refused else "."
        do = f"If {contract} is still open in Positions, close it there{again}"
    else:
        do = (
            f"The chart says {side(target)}. Look in Positions and set it by hand: SUDARSHAN does "
            "not send this alert again."
        )
    return " ".join(part for part in (sentence, do, reason) if part)


def interrupted(name: str) -> str:
    return (
        f"{name}: the server stopped while this alert was being handled, so its order is not "
        "confirmed. Check Orders."
    )


def unrecorded(name: str, said: str = "") -> str:
    """An order's answer could not be written: what is known is said, and what happens next."""
    return (
        f"{name}: an alert's order was handled but SUDARSHAN could not record the result. "
        f"{said} Check Orders. Before the next alert is applied, {name}'s position is read "
        "again."
    ).replace("  ", " ")


def settled(name: str, symbol: str | None, side_: str | None) -> str:
    """What the books showed for an alert whose answer was never recorded."""
    holds = f"{side_} {contract_name(symbol)}" if symbol else "nothing"
    return (
        f"{name}: the result of an earlier alert was not recorded, so Positions was read: "
        f"{name} holds {holds}. Check Orders if that is not what you expect."
    )


def unsettled(name: str, target: int) -> str:
    """The books could not be read to settle an earlier alert: an entry waits, an exit goes."""
    return (
        f"{name}: the result of an earlier alert was not recorded and Positions could not be "
        f"read, so this {_what(target)} alert was not sent. Check Positions and Orders."
    )


def unsettled_gave_up(name: str) -> str:
    return (
        f"{name}: the result of an earlier alert was never recorded, and its position could not "
        "be read since. Its order is not confirmed. Check Orders."
    )


def still_unsettled(name: str, days: int) -> str:
    """A further day has gone and the books still could not be read for an unrecorded alert."""
    since = "a day" if days <= 1 else f"{days} days"
    return (
        f"{name}: the result of an alert from {since} ago is still not recorded, and Positions "
        f"could not be read. Until it can be, {name} sends no new entry; an exit alert still "
        "goes. Check Positions and Orders."
    )


def settle_failed(name: str) -> str:
    """Settling an earlier alert failed in SUDARSHAN's own records, not in the books."""
    return (
        f"{name}: the result of an earlier alert could still not be recorded. Until it is, "
        f"{name} sends no new entry; an exit alert still goes. Check Positions and Orders."
    )


def unsettled_unwritten(name: str, target: int) -> str:
    """An entry refused while an earlier alert's result could not be written."""
    return (
        f"{name}: the result of an earlier alert could still not be recorded, so this "
        f"{_what(target)} alert was not sent. Check Positions and Orders."
    )


def not_recorded(name: str) -> str:
    """An alert that could not be written down at all: nothing was sent for it."""
    return (
        f"{name}: an alert arrived but SUDARSHAN could not record it, so nothing was sent for "
        "it. If the chart and your position now differ, set the position by hand."
    )


def day_closed(symbol: str, yesterday: bool) -> str:
    """The page's line for an intraday position of an earlier day, before the day's first
    alert clears its note."""
    when = "yesterday's session end" if yesterday else "its session's end"
    return (
        f"Holds nothing: {contract_name(symbol)} was intraday and was closed at {when}. If it "
        "is still open, close it in Positions."
    )


# ---- the step before Live (readiness.py) ---------------------------------------------------------

#: Why alerts sent nothing, for "2 came late": after a count.
_REFUSED = {
    "late": "came late",
    "market_closed": "came while the market was closed",
    "out_of_order": "came after a newer one",
    "not_mapped": "named no contract that could be traded",
    "not_sized": "gave no size that could be traded",
    "mode_refused": "met a mode of the app that automation does not use",
    "capped": "came after the day's most alerts",
    "order_refused": "had their order refused",
    "bad_message": "could not be read",
}


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def ready_days(days: int, option: bool = False) -> str:
    said = f"It sent orders on {_count(days, 'market day', 'market days')}"
    if days >= rules.SOUND_DAYS:
        return f"{said}."
    more = f"Let it run there for {rules.SOUND_DAYS} or more"
    more += ", an expiry day among them." if option else "."
    if days == 0:
        return f"It has sent no order in the Sandbox yet. {more}"
    return f"{said} so far. {more}"


def ready_exits(exits: int) -> str:
    if exits:
        return f"Its exit alert works: {_count(exits, 'exit', 'exits')} sent."
    return (
        "No exit alert of it has closed a position yet. See one work first: an exit that does not "
        "come leaves a real position open."
    )


def ready_refused(refusals: dict[str, int]) -> str:
    """``refusals``: how many alerts sent nothing, by the reason's key."""
    if not refusals:
        return "No alert was refused."
    total = sum(refusals.values())
    parts = [f"{count} {_REFUSED[key]}" for key, count in refusals.items()]
    return f"{_count(total, 'alert', 'alerts')} sent nothing: {', '.join(parts)}. Read each in the Log."


def ready_not_confirmed(count: int) -> str:
    which, became = ("order was", "it") if count == 1 else ("orders were", "them")
    return f"{count} {which} not confirmed. See in the Log what became of {became}."


def ready_guard(guarded: bool) -> str:
    if guarded:
        return "The risk guard covers Live orders: your limits and the kill switch apply to it."
    return (
        "The risk guard does not cover Live orders yet, so no daily loss limit would stop this "
        "strategy. Live waits for it."
    )


READY_KILL_SWITCH = (
    "The kill switch is on. While it is, only exits go. Turn it off on the Risk page first."
)
READY_ANALYZE = (
    "The app is in Analyze mode. While it is, a Live strategy's entries are not sent; its exits go "
    "to Upstox."
)
READY_SEMI_AUTO = (
    "Order mode is Semi-Auto, which automation does not use: every alert of it would be refused. "
    "Set order mode to Auto."
)
READY_MODE_UNREAD = (
    "The app could not read its order mode (Auto or Semi-Auto) just now, and every alert is "
    "refused until it can. Open the Action Center page and choose Auto there, then read this "
    "again."
)


def live_orders(strategy: m.Strategy, symbol: str | None, lot: int | None) -> list[str]:
    """What a strategy's orders are in Live: the size, the contract, the product. ``symbol`` and
    ``lot`` are the contract an entry takes today and its lot size, when they are known."""
    product = {"MIS": "Intraday (MIS)", "NRML": "Carry (NRML)", "CNC": "Delivery (CNC)"}.get(
        strategy.product, strategy.product
    )
    how = f"{product}, at the market price"
    if strategy.kind == m.OPTION:
        size = _count(strategy.lots or 0, "lot", "lots")
        units = f" ({strategy.lots * lot})" if lot and strategy.lots else ""
        return [
            f"Each entry buys {size}{units} of a {strategy.underlying} option, {how}: a call for a "
            "long alert, a put for a short one. It never sells an option to open."
        ]
    what = contract_name(symbol) if symbol else trades(strategy).split(" · ")[0]
    in_lots = strategy.exchange in ("NFO", "BFO")
    if strategy.size_mode == m.SCALED:
        most = strategy.max_lots or 0
        cap = _count(most, "lot", "lots") if in_lots else _count(most, "share", "shares")
        units = f" ({most * lot})" if in_lots and lot else ""
        return [
            f"Each order is the chart's size times {strategy.multiplier:g}, at most {cap}{units} of "
            f"{what}, {how}."
        ]
    if in_lots:
        quantity = strategy.lots * lot if lot and strategy.lots else None
        units = f" ({quantity})" if quantity else ""
        said = [
            f"Each entry is {_count(strategy.lots or 0, 'lot', 'lots')}{units} of {what}, {how}."
        ]
    else:
        quantity = strategy.quantity
        said = [f"Each entry is {_count(quantity or 0, 'share', 'shares')} of {what}, {how}."]
    if strategy.direction == m.BOTH and quantity:
        said.append(
            f"An alert that turns it the other way sends {2 * quantity} in one order: {quantity} "
            f"to close and {quantity} to open."
        )
    return said


def live_next(name: str, state: str) -> str:
    """What setting it to Live changes at once."""
    if state == m.STOPPED:
        return f"{name} is Stopped: nothing goes to Upstox until you start it, with your phrase."
    if state == m.EXITS_ONLY:
        return f"{name} is Stopped for new entries: nothing is bought or sold until you start it."
    return (
        f"Once Live, {name} stays Active: its next alert in market hours goes to Upstox, with real "
        "money."
    )


#: What the order services say when the broker gave no reason. It adds nothing to a refusal, and of
#: an order that may have gone it says the opposite of "not confirmed" (E59).
_NO_REASON = re.compile(
    r"failed to place (smart )?order( due to internal error)?\.?", re.IGNORECASE
)
#: Upstox's error code before its words ("UDAPI100050: "): nothing a trader can act on.
_ERROR_CODE = re.compile(r"\b[A-Z]{3,}\d{3,}\s*:\s*")


def _service(said: str) -> str:
    """The order service's own sentence, passed on; never a code or a brace."""
    text = " ".join(re.sub(r"[{}]", "", _ERROR_CODE.sub("", str(said or ""))).split())
    if not text or _NO_REASON.fullmatch(text):
        return ""
    if len(text) > 300:
        return f"{text[:297].rstrip()}..."
    return text if text.endswith((".", "!", "?")) else f"{text}."


# ---- the switch, for Telegram and the log -------------------------------------------------------


def switched(name: str, state: str, surface: str) -> str:
    said = {
        m.ACTIVE: f"{name} is Active.",
        m.EXITS_ONLY: f"{name} is Stopped for new entries. Its exit alert still goes.",
        m.STOPPED: f"{name} is Stopped. Its alerts are ignored.",
    }[state]
    return f"{said} Changed from {surface}."


def mode_changed(name: str, mode: str, surface: str) -> str:
    return f"{name} now sends to {'Upstox (Live)' if mode == m.LIVE else 'the Sandbox'}. Changed from {surface}."


def new_link(name: str, surface: str) -> str:
    return f"{name} has a new alert link. The old one no longer works. Changed from {surface}."


def deleted(name: str) -> str:
    return (
        f"{name} is deleted. Its alert link no longer works, so remove its alert in TradingView "
        "too. Its log is kept."
    )


def delete_holds(name: str, symbol: str, side_: str, mode: str) -> str:
    """Why a strategy with an open position stays: no alert would ever close it."""
    where = "at Upstox" if mode == m.LIVE else "in the Sandbox"
    return (
        f"{name} was not deleted: it holds {contract_name(symbol)} {side_} {where}, and with "
        f"{name} gone no alert would close it. Close it in Positions first."
    )


def delete_unread(name: str) -> str:
    return (
        f"{name} was not deleted: whether its position is closed could not be read just now. Look "
        "at Positions, and try again in a minute."
    )


def delete_working(name: str, symbol: str) -> str:
    """An order of today has not filled: a fill after the delete is a position nobody closes."""
    return (
        f"{name} was not deleted: its order for {contract_name(symbol)} is still open and could "
        f"fill, and with {name} gone no alert would close that position. Cancel it in Orders first."
    )


def delete_unsure(name: str, symbol: str) -> str:
    return (
        f"{name} was not deleted: whether its order for {contract_name(symbol)} today can still "
        "fill could not be read. Check Orders and Positions, then try again. From tomorrow it can "
        "be deleted: an order ends with its day."
    )


def name_deleted_today(name: str) -> str:
    return (
        f"A strategy named {name} was deleted today, and its trades of today are in the journal "
        "under that name. Choose another name now; from tomorrow this one can be used again."
    )


def _where(mode: str) -> str:
    return "at Upstox" if mode == m.LIVE else "in the Sandbox"


def delete_shares_unread(name: str, mode: str) -> str:
    return (
        f"{name} was not deleted: your Holdings {_where(mode)} could not be read just now, so it "
        "is not known whether shares it bought are still there. Look at Holdings, and try again "
        "in a minute."
    )


def delete_leaves_shares(name: str, shares: list[tuple]) -> list[str]:
    """What a deleted Delivery strategy leaves: (quantity, symbol, mode) in Holdings. Said with the
    delete, on the page and on Telegram, so the shares are never left without a word."""
    if not shares:
        return []
    listed = ", ".join(f"{quantity} {symbol} {_where(mode)}" for quantity, symbol, mode in shares)
    return [
        f"Your Holdings show {listed}. They stay: deleting {name} sold nothing, and no alert will "
        "sell them. Sell them yourself from Holdings when you want them sold."
    ]


def exit_in_holdings(name: str, quantity: int, symbol: str, mode: str) -> str:
    """An exit alert of a Delivery strategy that found no position while the share is a holding."""
    return (
        f"{name}'s exit was not sent, and nothing was sold: {quantity} {symbol} are in your "
        f"Holdings {_where(mode)}, and an alert does not sell a holding. A share bought for "
        "delivery can be sold by its alert only on the day it was bought. Sell it yourself from "
        f"Holdings if you want it sold. {name} now reads as holding nothing."
    )


def exit_beside_a_sale(name: str, symbol: str, mode: str) -> str:
    """The same on a day when he sold shares of it out of his Holdings himself (E64)."""
    return (
        f"{name}'s exit was not sent, and nothing was sold: you sold {symbol} from your Holdings "
        f"{_where(mode)} today, and what {name} bought cannot be told apart from that sale. Look at "
        "Positions and Holdings, and sell it yourself if you want it sold. "
        f"{name} now reads as holding nothing."
    )


def exit_holdings_unread(name: str, symbol: str, mode: str) -> str:
    return (
        f"{name}'s exit was not sent: there is no open position in {symbol} today, and your "
        f"Holdings {_where(mode)} could not be read. If {symbol} is in Holdings it was not sold: "
        "an alert does not sell a holding. Look at Holdings, and sell it yourself if you want it "
        f"sold. {name} now reads as holding nothing."
    )


def contract_taken(name: str, other: str) -> str:
    return (
        f"{name} was not started: {other} already trades the same contract and product. Two "
        "strategies cannot share one position. Stop the other first, or choose another product."
    )


def holds_position(name: str, symbol: str, side_: str, mode: str) -> str:
    where = "at Upstox" if mode == m.LIVE else "in the Sandbox"
    return f"{name} holds {contract_name(symbol)} {side_} {where}. Close it, then change this."


LIVE_WAITS_FOR_GUARD = "Live automation waits for the risk guard to cover Live orders."
LIVE_WAITS_FOR_STAGE = "Automation is in Sandbox only. Live comes in a later release."
WRONG_PHRASE = "That is not your confirm phrase. Nothing was changed."
CHANGED_ELSEWHERE = "This strategy was changed on another screen. Reload and try again."
NOT_FOUND = "This strategy is no longer there. Reload the page."
OWNER_ONLY = "Only the account owner can use Automation."
TOO_MANY_REQUESTS = "Too many requests. Try again in a minute."
SENDER_HIDDEN = (
    "An alert reached this server without its sender's address, so it was refused. The server's "
    "proxy setting needs a check: see The fence around the alert links in the README."
)
SENDER_BANNED = (
    "A TradingView address is on this server's ban list, so alerts from it never arrive. Remove "
    "it under Security, in Banned addresses."
)
STAGE_WORDS = {
    "off": "Automation is switched off.",
    "sandbox": "Automation is in Sandbox only.",
    "on": "Automation may send Live orders for strategies you set to Live.",
}
