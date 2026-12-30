"""What each switch of the Features page is, in the owner's words (D25). Pure: no I/O.

``SWITCHES`` here has one entry for each switch of root's list (``root/helper.py``; a test holds the
two to the same names). It says what the feature does and what to know before switching it; it
decides nothing: the setting, the files and the services are root's list alone.

``FIXED`` are the settings the page shows and never changes: everything that can send, change or
cancel an order or that changes a guard, the AI assistant, and the order alerts that tell the owner
what happens. They are changed on the server.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Words:
    title: str
    what: str  # what it does, in one or two sentences
    note: str = ""  # good to know before turning it on
    off: str = ""  # what else stops when it is turned off


#: The page's headings, and the switches under each; the page shows them in this order.
GROUPS: dict[str, tuple[str, ...]] = {
    "Alerts": ("market_alerts", "sandbox_alerts", "push"),
    "Screener, watchlists and charts": (
        "screener",
        "screener_record",
        "watchlists",
        "charts_sync",
        "order_flow",
    ),  # fmt: skip
    "Portfolio and journal": ("portfolio", "journal", "tax", "insights", "goals"),
    "TRINETRA, prices and family": ("signals", "feed_rest", "family"),
}

SWITCHES: dict[str, Words] = {
    "market_alerts": Words(
        "Market alerts",
        "Watches the prices and levels you set on the Market alerts page, and tells you on Telegram "
        "and in the app.",
        off="Your alerts and their history are kept.",
    ),
    "sandbox_alerts": Words(
        "Analyze mode orders on Telegram",
        "Tells you about fills and rejections of Analyze mode's sandbox orders too. Each of those "
        "lines starts with Sandbox.",
    ),
    "push": Words(
        "Phone notifications",
        "Sends notifications to this app on your phone, beside Telegram. You choose which on the "
        "phone.",
        note="Telegram stays the sure way: a phone can delay or drop a notification.",
    ),
    "screener": Words(
        "Screener",
        "Runs your screens through the day on the price feed's candles and fills the lists you "
        "chose.",
        note="The first time, turn it on before 09:00 on a day without an expiry (not a Tuesday "
        "or a Thursday).",
        off="Your screens and their results are kept.",
    ),
    "screener_record": Words(
        "Closing record",
        "Keeps NIFTY's and BANKNIFTY's IV, straddle, put-call ratio and max pain at each day's "
        "close while the screener is off. While the screener is on, it is kept anyway.",
    ),
    "watchlists": Words(
        "Watchlist sections and lists that follow",
        "Sections, flags, notes, rows that follow the ATM strike, import and export on the Watchlist "
        "page.",
        off="The Watchlist page goes back to the simpler one. What you made is kept.",
    ),
    "charts_sync": Words(
        "Charts on every device",
        "Keeps your drawings, the phone chart's indicators and your saved layouts on the server, so "
        "every device you sign in on shows the same ones.",
        off="Each device keeps the copy it has.",
    ),
    "order_flow": Words(
        "Order flow",
        "The Order flow page: who bought and who sold, minute by minute, for NIFTY's and BANKNIFTY's "
        "futures and up to 8 instruments you add.",
        note="It counts from the moment it is on. Turned on before 09:15, it has the whole day.",
        off="The last 10 trading days it counted are kept.",
    ),
    "portfolio": Words(
        "Portfolio",
        "The Portfolio page: your Upstox account and your own portfolios.",
        off="The Journal, the tax view and the family view read your account through it, so they "
        "stop getting new figures too.",
    ),
    "journal": Words(
        "Journal and reports",
        "Pairs your fills into trades, works out the journal's figures, and makes the day report, "
        "the morning brief and the other reports.",
        off="No report is made and no fill is recorded while it is off.",
    ),
    "tax": Words(
        "Tax view and actual charges",
        "The Tax view, the tax working paper, and Upstox's actual charges beside the estimate.",
    ),
    "insights": Words(
        "Calendar, dividends and risk",
        "The Calendar and Risk views and the dividends, from Upstox's corporate actions.",
    ),
    "goals": Words(
        "Goals and exports",
        "The Goals view, and Export this tab as a CSV file or a PDF.",
    ),
    "signals": Words(
        "TRINETRA view",
        "Shows the readings TRINETRA publishes, and tells you when they change.",
        note="It only reads what TRINETRA leaves for it. It never asks or changes TRINETRA.",
    ),
    "feed_rest": Words(
        "Past candles from Upstox",
        "Lets SUDARSHAN's services ask Upstox for past candles, quotes and option chains, at most "
        "40% of what Upstox allows your account.",
        note="TRINETRA asks Upstox on the same account; the other 60% is left to it and to your "
        "own screens.",
    ),
    "family": Words(
        "Family view",
        "Lets the family members you invited open the app and see what you share with them. They "
        "can only look.",
        note="Look at the Family page first: who is invited, and what each may see.",
        off="Members, what you share and their privacy are kept.",
    ),
}


@dataclass(frozen=True)
class Service:
    """A service a change restarts, and what is felt while it does."""

    name: str
    restarts: str


SERVICES: dict[str, Service] = {
    "openalgo": Service(
        "SUDARSHAN itself", "SUDARSHAN itself restarts: the app is away for up to a minute."
    ),
    "feed": Service("the price feed", "The price feed restarts: prices stop for some seconds."),
    "alerts": Service(
        "the alerts service",
        "The alerts service restarts: order alerts pause for some seconds, then it catches up from "
        "the order book.",
    ),
    "portfolio": Service("the portfolio service", "The portfolio service restarts."),
    "screener": Service("the screener", "The screener restarts."),
    "family": Service("the family view", "The family view restarts."),
    "journal": Service("the journal", "The journal restarts."),
    "signals": Service("the TRINETRA reader", "The TRINETRA reader restarts."),
    "push": Service("the notification service", "The notification service restarts."),
    "flow": Service("the order flow service", "The order flow service restarts."),
}

# ---- what is changed on the server ---------------------------------------------------------------

#: How the page says the stage a setting is at.
OFF, SANDBOX, ON = "Off", "Sandbox only", "On"


@dataclass(frozen=True)
class Fixed:
    """A setting the page shows and never changes. Without a ``why`` of its own it decides which
    orders are sent, changed or cancelled, which the page says once for all of them."""

    title: str
    key: str  # the setting's name; the page never shows it
    why: str = ""
    part: str = ""  # a file of the release that has the feature; "" = every release has it
    on: str = "on"  # how the setting says on
    sandbox: bool = True  # it has the stage between off and on


FIXED: dict[str, Fixed] = {
    "risk_guard": Fixed("Risk guard", "SUDARSHAN_RISK_GUARD", "It is the guard on your orders."),
    "automation": Fixed("TradingView automation", "SUDARSHAN_AUTOMATION"),
    "protect": Fixed("Protect on a holding", "SUDARSHAN_GTT_PROTECT"),
    "cancel_all": Fixed(
        "Cancel all takes every working order", "SUDARSHAN_CANCEL_ALL_EVERY_OPEN", sandbox=False
    ),
    "reversal": Fixed(
        "Reversal from the day's fills", "SUDARSHAN_REVERSAL_FROM_FILLS", sandbox=False
    ),
    "legs": Fixed(
        "Option legs placed together",
        "SUDARSHAN_LEGS_TOGETHER",
        part="sudarshan/books/order_flags.py",
    ),
    "leftover": Fixed(
        "Leftover orders cancelled by themselves",
        "SUDARSHAN_LEFTOVER_CANCEL",
        part="sudarshan/books/order_flags.py",
    ),
    "convert": Fixed(
        "Convert a position", "SUDARSHAN_CONVERT_POSITION", part="sudarshan/books/order_flags.py"
    ),
    "scalp_stop": Fixed(
        "Scalping stops go at once in Semi-Auto",
        "SUDARSHAN_SCALP_STOP_AT_ONCE",
        part="sudarshan/books/scalp_stops.py",
    ),
    "bracket": Fixed(
        "Stop, target and trailing stop kept by the server",
        "SUDARSHAN_BRACKET",
        part="sudarshan/bracket/flag.py",
    ),
    "assistant": Fixed(
        "AI assistant",
        "MCP_HTTP_ENABLED",
        "It lets an AI app read your account.",
        on="true",
        sandbox=False,
    ),
    "order_alerts": Fixed(
        "Order alerts on Telegram",
        "SUDARSHAN_ORDER_ALERTS",
        "They tell you of every fill, and of every change made on this page.",
        sandbox=False,
    ),
}
