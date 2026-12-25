"""What a trader reads about a position the server watches (M5.20). Pure: no I/O, no clock.

Every sentence names the cause and the next step. None carries a code, an id, a file or a
program's name; the log keeps those. "Sandbox" leads every message about a sandbox position.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from sudarshan.alerts.messages import clean, contract_words, money, quantity
from sudarshan.autologin.schedule import IST
from sudarshan.bracket import contract as c

TITLE = "Server watch"

#: What to do while the server cannot watch, said where the book is not known (a refusal of the
#: page's). Stop on the position rests at Upstox for a Live one, in the sandbox for a sandbox one.
ON_THE_SHEET = (
    "Until then use Stop on the position to place a stop order of your own, or close the position."
)
#: The same for one position, by where it is. SUDARSHAN's own Stop and Exit still work.
INSTEAD = {
    c.LIVE: "Until then set a stop order at Upstox (Stop on the position), or close the position "
    "from the Upstox app if you need to.",
    c.SANDBOX: "Until then use Stop or Exit on the position itself.",
}
#: While SUDARSHAN itself cannot place an order: only Upstox's own app can, and a sandbox position
#: is not there.
CANNOT_ORDER = {
    c.LIVE: "Until then set a stop order in the Upstox app, or close the position there if you "
    "need to.",
    c.SANDBOX: "It is a sandbox position, so no money is at risk meanwhile.",
}
#: How a refusal that will be tried again says to close by hand. Live: a market order is seen in the
#: books and nothing more is sent; a limit order left waiting is not, and both would fill
#: (sudarshan/books/exit_guard.CLOSE_BY_HAND says the same for the other surfaces).
BY_HAND = {
    c.LIVE: "If you want out now, close it in the Upstox app with a market order; the server then "
    "sends nothing. Do not leave a limit order waiting there: both could fill.",
    c.SANDBOX: "If you want out now, use Exit on the position.",
}


def not_filled(book: str, left: int, *, confirmed: bool) -> str:
    """An exit that ended with the position still open: taken, then rejected a moment later or
    cancelled (the order's own row says why); or one nobody can say was ever taken."""
    if not confirmed:
        return f"The exit that was not confirmed did not close it: {quantity(left)} are still open."
    who = "The sandbox" if book == c.SANDBOX else "Upstox"
    return (
        f"{who} took the exit order, but it ended with {quantity(left)} still open. Orders shows "
        "why."
    )


#: Why what the owner typed is refused (rules.Unusable.code).
PROBLEMS = {
    "nothing_set": "Set a stop, a target or a trail first.",
    "price_unreadable": "Enter a price above 0.",
    "trail_unreadable": "The trail could not be read. Set it again.",
    "gap_missing": "Enter how far behind the best price the stop should follow.",
    "gap_small": "The gap is smaller than one price step of this contract. Make it wider.",
    "gap_large": "The gap is as large as the price itself, so it would protect nothing. Make it "
    "smaller.",
    "start_unreadable": "Enter the profit from which the stop should start to follow, or 0.",
    "no_price": "There is no price for this contract yet, so the levels cannot be checked. Try "
    "again when it trades.",
    "stop_side": "The stop is on the wrong side of the price: it would close the position at once.",
    "target_side": "The target is on the wrong side of the price: it would close the position at "
    "once.",
    "sells_at_once": "With this trail the stop would already be reached, and the position would be "
    "closed at once. Widen the gap, or start it later.",
}

REFUSALS = {
    "off": "The server watch is switched off.",
    "live_off": "For now the server watches sandbox positions only. Turn Analyze mode on to try it.",
    "no_position": "There is no open position to watch here.",
    "holdings": "These shares were sold from your holdings: there is no position to close.",
    "unsized": "How much you hold could not be worked out just now, so nothing was set. Try again "
    "in a minute.",
    "no_login": "SUDARSHAN is not logged in to Upstox, so the position could not be read. Log in, "
    "then set it again.",
    "not_watchable": "The server cannot watch this one. It watches intraday and delivery shares, and "
    "futures and options, of NSE and BSE.",
    "stopped": "This contract has stopped trading, so there is nothing left to watch.",
    "hours": "This contract's trading hours are not known yet. Try again in a minute.",
    "contract": "This contract is not in today's instrument list yet. Try again in a few minutes.",
    "already": "The server already watches this position. Change it instead of setting it again.",
    "old_copy": "This changed since you opened it, so nothing was saved. Check it and try again.",
    "exit_out": "An exit for this position is on its way, so nothing can be changed now. Check "
    "Orders.",
    "gone": "The server no longer watches this position.",
    "full": f"The server already watches {c.MAX_OPEN} positions, which is the most it can. Remove "
    "one first.",
    "not_answering": "The server watch is not answering, so nothing is being watched. "
    + ON_THE_SHEET,
    "not_confirmed": "Not confirmed: open the position again to see whether it was saved.",
    "failed": "The server watch could not do that just now. Try again in a minute.",
    "bad_request": "That request could not be read. Open the position again, then repeat it.",
    "too_big": "That is too large to send to the server watch.",
    "unauthorized": "Your session has ended. Log in again.",
    "forbidden": "Only the account owner can use the server watch.",
    "rate_limited": "Too many requests. Wait a minute, then try again.",
    "sealed": "The server watch could not confirm that this request came from SUDARSHAN. Restart "
    "the server watch if OpenAlgo's settings were changed.",
    "held_port": "Another program on this server holds the server watch's place, so nothing was "
    "sent to it. Nothing is being watched. " + ON_THE_SHEET,
    "store_newer": "The server watch's record was written by a newer release, so nothing is being "
    "watched. Install the latest release. " + ON_THE_SHEET,
    "store_failed": "The server watch's record could not be opened, so nothing is being watched. "
    "Check that the server has free disk space. " + ON_THE_SHEET,
}


def clock(at_ms: int, *, seconds: bool = False) -> str:
    shape = "%H:%M:%S" if seconds else "%H:%M"
    return datetime.fromtimestamp(at_ms / 1000, IST).strftime(shape)


def day(at_ms: int) -> str:
    """ "Thu 24 Dec"."""
    at = datetime.fromtimestamp(at_ms / 1000, IST)
    return f"{at.strftime('%a')} {at.day} {at.strftime('%b')}"


def name(symbol: str, today: date) -> str:
    return contract_words(symbol, today) or clean(symbol, 40).upper()


def rupees(price: float | None) -> str:
    return money(price) if price is not None else "no price yet"


def verb(side: str) -> str:
    """What closes a position held ``side``."""
    return "sell" if c.closing_side(side) == "SELL" else "buy"


def level_name(leg: str) -> str:
    return {c.STOP: "stop", c.TARGET: "target", c.TRAIL: "trailing stop"}[leg]


#: Why the exit waits a moment in the sandbox: a GTT's own order is being placed.
GTT_GOING = "A GTT on this position has just reached its price, and its order is on its way."


def own_rests(orders: str, book: str = c.LIVE) -> str:
    """Why the exit did not go: the owner's own closing order could not be cancelled first."""
    where = "Orders" if book == c.SANDBOX else "Orders, or in the Upstox app"
    return (
        f"{orders} could not be cancelled and still rests, so the server did not send its exit "
        "beside it: the two could fill together and leave you short. The position is still "
        f"open. Cancel that order in {where}; the server tries again by itself and sends the "
        "exit once it is gone."
    )


# ---- the sheet's status line -------------------------------------------------------------------
def status(code: str, book: str = c.LIVE, **facts: Any) -> tuple[str, str]:
    """(what is so, what to do) for one watched position in ``book``. ``do`` is empty when nothing
    is needed."""
    since = facts.get("since")
    opens = facts.get("opens")
    last = facts.get("last")
    at = f" Last price {money(last[0])} at {clock(last[1])}." if last else ""
    instead, sandbox = INSTEAD[book], book == c.SANDBOX
    texts = {
        "watching": (f"The server is watching.{at}", ""),
        "exiting": ("An exit is on its way. Check Orders for its fill.", ""),
        "unconfirmed": (
            f"The exit is not confirmed: it may have {'been placed' if sandbox else 'reached Upstox'}"
            ". The server sends nothing more until your orders show what became of it.",
            "Check Orders.",
        ),
        "closed": (
            f"The market is closed for this contract. The server watches it again from {opens}."
            if opens
            else "The market is closed for this contract.",
            "",
        ),
        "first_price": (
            "Waiting for the first price of this contract today. The server judges it as soon as "
            "it trades.",
            "",
        ),
        "next_price": (
            "Waiting for the next price of this contract: the last one is from before the price "
            "feed was lost or your levels were changed. The server judges the next one as soon "
            f"as it comes.{at}",
            "",
        ),
        "no_price": (
            "The server is not watching: the price feed is connected but is not sending this "
            f"contract's prices.{at}",
            "It is asked for again by itself. " + instead,
        ),
        "checking": ("The server is checking your position before it watches.", ""),
        "books": (
            "The server is not watching: your position could not be read"
            + ("." if sandbox else " from Upstox."),
            "It is tried again by itself. " + CANNOT_ORDER[book],
        ),
        "feed_down": (
            "The server is not watching: the price feed is not connected"
            + (f" since {since}." if since else "."),
            "It connects again by itself. " + instead,
        ),
        "feed_silent": (
            "The server is not watching: no prices have arrived"
            + (f" since {since}." if since else "."),
            "It goes on by itself when they do. " + instead,
        ),
        "claim": (
            "The server is not watching: the price feed did not take this contract.",
            "It is asked again every minute. " + instead,
        ),
        "openalgo": (
            "The server sees the price but could not send an exit: SUDARSHAN's main app is not "
            "answering.",
            "It is tried again by itself. " + CANNOT_ORDER[book],
        ),
        "login": (
            "The server sees the price but could not send an exit: SUDARSHAN is not logged in to "
            "Upstox.",
            "Log in to Upstox in SUDARSHAN. " + CANNOT_ORDER[book],
        ),
        "fault": (
            "The server is not watching this position: something in the server watch itself went "
            "wrong with it.",
            "Remove it here, then set it again. " + instead,
        ),
        "off": (
            "The server is not watching this position: the server watch is switched off for it.",
            "Use Stop on the position if you want a stop.",
        ),
    }
    return texts[code]


# ---- Telegram ----------------------------------------------------------------------------------
class Told:
    """The messages about one position, each one text. ``today`` is the server's IST day."""

    def __init__(self, record: Any, today: date):
        self.r = record
        self.name = name(record.symbol, today)

    def _head(self, what: str) -> str:
        lead = "Sandbox: " if self.r.book == c.SANDBOX else ""
        return f"{lead}{TITLE}: {what}\n{self.name} ({self.r.product})"

    def exit_sent(
        self, claim: Any, *, gapped: bool, resting: str = "", gtts_unread: bool = False
    ) -> str:
        """``claim``: what was sent, and what was held then (the rest goes with the next part).
        ``resting``: the closing orders and GTTs that stay behind; one that fills with nothing
        held opens a new position. ``gtts_unread``: whether one stays could not be read."""
        where = "in the sandbox" if self.r.book == c.SANDBOX else "at market"
        far = " The price had already jumped past it." if gapped else ""
        rest = claim.held - claim.quantity
        more = f" The other {quantity(rest)} go when it fills." if rest > 0 else ""
        return (
            f"{self._head(f'{level_name(claim.leg)} reached')}\n"
            f"{self._due(claim.leg, claim.level, claim.price)}{far} Exit sent: {verb(self.r.side)} "
            f"{quantity(claim.quantity)} {where}.{more} Check Orders for its fill."
            + (f" {clean(resting, 300)} Cancel it once this exit has filled: left there it could "
               "open a new position." if resting else "")
            + (" Upstox did not show your GTTs just now. If you have one on this contract, cancel "
               "it in Orders: left there it could open a new position." if gtts_unread else "")
        )  # fmt: skip

    def _due(self, leg: str, level: float, price: float) -> str:
        return f"Price {money(price)}, {level_name(leg)} {money(level)}."

    def refused(self, leg: str, level: float, price: float, why: str) -> str:
        return (
            f"{self._head('exit NOT sent')}\n{self._due(leg, level, price)} The exit was refused: "
            f"{why} The position is still open. The server tries again while the price "
            f"is past the {level_name(leg)}. {BY_HAND[self.r.book]}"
        )

    def not_closed(self, leg: str, level: float, price: float, why: str) -> str:
        """Told after "exit sent": the order went, and ended with the position still open."""
        return (
            f"{self._head('exit did not close it')}\n{self._due(leg, level, price)} {why} The "
            f"server tries again while the price is past the {level_name(leg)}. "
            f"{BY_HAND[self.r.book]}"
        )

    def held_back(self, leg: str, level: float, price: float) -> str:
        """The level is reached and another exit of the position holds the server's back."""
        return (
            f"{self._head(f'{level_name(leg)} reached, an earlier exit comes first')}\n"
            f"{self._due(leg, level, price)} An earlier exit of this position has not ended yet, so "
            "the server sends none beside it. It tries again by itself while the price is past the "
            f"{level_name(leg)}. Check Orders: if that exit waits there, change it to a market "
            "order."
        )

    def still_refused(self, leg: str, minutes: int, why: str) -> str:
        for_ = "under a minute" if minutes < 1 else f"{minutes} min"
        return (
            f"{self._head(f'still open, {for_} now')}\nThe {level_name(leg)} is reached "
            f"and the position is still open. Last answer: {why} {BY_HAND[self.r.book]}"
        )

    def cannot_send(self, leg: str, level: float, price: float, code: str) -> str:
        """The level is reached now, so the way out comes first, not a stop order."""
        past = f"if the price is still past the {level_name(leg)}"
        then = {
            "login": f"Log in, and the server sends the exit {past}.",
            "openalgo": f"The server tries again by itself, {past}.",
            "off": "The server does not send it.",
        }[code]
        return (
            f"{self._head('exit NOT sent')}\n{self._due(leg, level, price)} "
            f"{status(code, self.r.book)[0]} The position is still open. {then} "
            f"{BY_HAND[self.r.book]}"
        )

    def unconfirmed(self, leg: str, level: float, price: float) -> str:
        return (
            f"{self._head('exit NOT confirmed')}\n{self._due(leg, level, price)} The exit may have "
            f"{'been placed' if self.r.book == c.SANDBOX else 'reached Upstox'}, but no answer "
            "came. The server sends nothing more until your orders show what became of it. Check "
            "Orders now."
        )

    def no_answer_yet(self, leg: str, level: float, price: float) -> str:
        return (
            f"{self._head('no answer to the exit yet')}\n{self._due(leg, level, price)} The exit "
            "was asked for, but SUDARSHAN's main app has not answered yet. The server waits for it "
            "and sends nothing more meanwhile. Check your orders"
            f"{'' if self.r.book == c.SANDBOX else ' in the Upstox app'} before you close anything "
            "by hand: the exit may still go, and both could fill."
        )

    def own_order(self, leg: str, level: float, price: float, said: str) -> str:
        return (
            f"{self._head('your own order closes this one')}\n{self._due(leg, level, price)} "
            f"{_sentence(said)} The server sends no second order beside it. If it does not fill, "
            "cancel it in Orders and the server closes the position at market, or change it there."
        )

    def own_rests(self, leg: str, level: float, price: float, why: str) -> str:
        return f"{self._head('exit NOT sent')}\n{self._due(leg, level, price)} {why}"

    def own_cancelled(self, orders: str, *, sent: bool, closed: bool = False) -> str:
        """The owner's own order was cancelled for the server's exit: it is gone, whatever became
        of the exit."""
        if sent:
            then = "The server's exit went after it, so the two cannot both fill."
        elif closed:
            then = "Nothing is held any more."
        else:
            then = (
                "The server's exit did NOT go (the next message says why): the position has no "
                f"order of yours protecting it now. {BY_HAND[self.r.book]}"
            )
        return f"{self._head('your order was cancelled')}\n{orders} was cancelled first. {then}"

    def still_working(self, qty: int, minutes: int = 0) -> str:
        for_ = f", {minutes} min now" if minutes else ""
        return (
            f"{self._head(f'exit still working{for_}')}\nThe exit was sent but {quantity(qty)} are still "
            "open. The server sends nothing beside it. Change it to a market order or cancel it in "
            "Orders; if you cancel it, the server tries again while the price is past the level."
        )

    def part_filled(self, left: int, *, trading: bool = True) -> str:
        then = (
            "The server watches them and closes them too while the price is past the level."
            if trading
            else "The market is closed now: the server watches them again when it opens."
        )
        return f"{self._head('exit filled in part')}\n{quantity(left)} are still open. {then}"

    def done(self, leg: str) -> str:
        return (
            f"{self._head('closed')}\nThe {level_name(leg)} closed the position. Nothing is held."
        )

    def done_and_bought_again(self, leg: str, held: int) -> str:
        return (
            f"{self._head('closed')}\nThe {level_name(leg)} closed the position. The "
            f"{quantity(held)} held now were bought after it: the server is not watching them. "
            "Set a new watch on the position if you want one."
        )

    def settled(self) -> str:
        """After an exit that was not confirmed: closed, by that order or by another."""
        return (
            f"{self._head('closed')}\nNothing is held any more. The server's exit was not "
            "confirmed, so check Orders to see which order closed it."
        )

    def left_behind(self, orders: str) -> str:
        return (
            f"{self._head('an order is left')}\n{orders} Cancel it in Orders: if it fills now it "
            "opens a new position."
        )

    def ended(self, code: str, others: Sequence[str] = (), **facts: Any) -> str:
        return f"{self._head('stopped watching')}{_also(others)}\n{ended(self.r, code, **facts)}"

    def cannot_watch(self, code: str, others: Sequence[str] = (), **facts: Any) -> str:
        """One message for every position the same cause holds up."""
        text, do = status(code, self.r.book, **facts)
        return f"{self._head('NOT watching')}{_also(others)}\n{text} {do}".rstrip()

    def watching_again(self, minutes: int, others: Sequence[str] = ()) -> str:
        for_ = "under a minute" if minutes < 1 else f"{minutes} min"
        return f"{self._head('watching again')}{_also(others)}\nIt could not for {for_}."

    def not_recorded(self) -> str:
        return (
            f"{self._head('check the server')}\nThe server could not write its record just now. "
            "The exit goes all the same. Check that the server has free disk space."
        )


def ended(record: Any, code: str, **facts: Any) -> str:
    """Why the server stopped watching a position, for the sheet and for Telegram."""
    if code == c.DONE:
        if facts.get("bought_after"):
            return ("Closed by the server's exit. What is held now was bought after it and is "
                    "not watched.")  # fmt: skip
        return "Closed after the server sent its exit. Nothing is held."
    if code == c.CLOSED:
        return "The position was closed elsewhere, so the server sent nothing."
    if code == c.REVERSED:
        side = "long" if (facts.get("held") or 0) > 0 else "short"
        held = quantity(abs(facts.get("held") or 0))
        return (
            f"The position was turned the other way (now {side} {held}), so the old levels mean "
            "nothing for it and the server sent nothing. Set new ones if you want them."
        )
    if code == c.ELSEWHERE:
        product = facts.get("product") or "another product"
        return (
            f"The position was converted and is now held as {product}, so the server sent nothing. "
            "Set the watch again on that position."
        )
    if code == c.EXPIRED:
        return (
            "This contract has stopped trading. What is still held is settled by the exchange; "
            "the server sends nothing."
        )
    if code == c.DELIVERED:
        return (
            "The market has closed, and the server watches shares bought for delivery only on the "
            "day they are bought. From tomorrow they are in Holdings: set Protect there if you want "
            "a sell order kept for them."
        )
    if code == c.OFF:
        return (
            "The server watch was switched off, so nothing is being watched. The position itself "
            "was not touched: use Stop on it if you want a stop."
        )
    return "You removed it. The position itself was not touched."


def _also(names: Sequence[str]) -> str:
    return "".join(f"\n{each}" for each in names)


def covers_now(qty: int) -> str:
    return f"The server now covers {quantity(qty)}, all that is held."


#: Upstox's own code in front of its words ("UDAPI100060: ..."): the log's, never a trader's.
_CODE = re.compile(r"\b[A-Z]{3,}[0-9]+\s*:\s*")


def why_refused(said: str, resting: str = "") -> str:
    """Upstox's reason, and the owner's own order that rests beside the exit and may be it."""
    if not resting:
        return _sentence(said)
    return (
        f"{_sentence(said)} {clean(resting, 300)} Upstox may refuse a second exit beside it: "
        "cancel it in Orders, and the server's exit can go."
    )


def _sentence(said: str) -> str:
    """Upstox's or the app's own words as one sentence, without a code, safe to show."""
    text = clean(_CODE.sub("", str(said or "")), 300)
    if not text:
        return "no reason was given."
    return text if text.endswith((".", "!", "?")) else f"{text}."
