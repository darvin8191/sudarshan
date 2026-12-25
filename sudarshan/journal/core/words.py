"""The words of the owner's reports and the family line (JA7, M15.1-M15.3; design 5.7 and 6.4).

Pure templates: every number arrives in paise or as a ready ratio string and the text comes back.
``tests/vectors/words.json`` pins a sample of each.

* The first line of every report is "सुदर्शन · SUDARSHAN" (binding product rule 2).
* Money is Indian grouping (1,82,400.00) with the rupee sign; a profit or loss carries its sign,
  and the minus is the true minus U+2212, never a hyphen. Zero has no sign.
* A trade that ends at exactly zero is "flat" on screen; "scratch" is the code's word only.
* No icons, no emojis. "est." marks every estimated charge.
* A word never claims what was not read: a figure that is not available says so.

The family line (cross-design Y16, Y24) is built from a member's four privacy categories
(``pnl``, ``qty``, ``funds``, ``orders``, each shown or hidden): the trade count only when orders
are shown, won and lost only when the P&L is shown too (P&L is only ever offered together with
quantities, so it counts as hidden while quantities are), and never a word with money in it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from sudarshan.journal.core import money
from sudarshan.signals.contract import BIAS_WORDS, INSTRUMENTS
from sudarshan.tax.words import WORKING_PAPER

HEADER = "सुदर्शन · SUDARSHAN"
MINUS = "−"
SEP = " · "
RUPEE = "₹"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
OPEN_FULL_REPORT = "Open the full report: SUDARSHAN > Reports"
#: The tax core's own sentence (``sudarshan.tax.words``), so one string labels the working
#: paper on the phone's Tax view and on the Tax pack.
FY_NOTE = WORKING_PAPER


# ---- numbers ---------------------------------------------------------------------------------
def group_en_in(digits: str) -> str:
    """``"182400"`` as ``"1,82,400"`` (the last three digits, then pairs)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    pairs.insert(0, head)
    return ",".join([*pairs, tail])


def rupees(paise: int, signed: bool = False) -> str:
    """Paise as ``₹1,82,400.00``; with ``signed`` a profit is ``+₹..`` and a loss ``−₹..``."""
    whole, cents = divmod(abs(int(paise)), 100)
    text = f"{RUPEE}{group_en_in(str(whole))}.{cents:02d}"
    if not signed or paise == 0:
        return text
    return ("+" if paise > 0 else MINUS) + text


def day_label(day: int) -> str:
    """``20261109`` as ``Mon 9 Nov``."""
    d = money.to_date(day)
    return f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


def day_label_year(day: int) -> str:
    """``20261109`` as ``9 Nov 2026``."""
    d = money.to_date(day)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def plural(n: int, one: str, many: str | None = None) -> str:
    """``1 trade``, ``6 trades``."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def signed_pct(text: str) -> str:
    """A ratio string ``"1.20"`` as ``+1.20%`` and ``"-2.50"`` as ``−2.50%``."""
    if text.startswith("-"):
        return f"{MINUS}{text[1:]}%"
    return f"{'+' if text.strip('0.') else ''}{text}%"


def _positions(items: Sequence[Mapping[str, Any]]) -> str:
    if not items:
        return "none"
    inner = "; ".join(f"{p['label']}, {p['qty']}" for p in items)
    return f"{plural(len(items), 'position')} ({inner})"


def _kill_switch(state: bool | None) -> str:
    if state is None:
        return "Kill switch not read"
    return "Kill switch on" if state else "Kill switch off"


def _trades_line(trades: int, wins: int, losses: int, flats: int) -> str:
    if not trades:
        return "No trades"
    text = f"Trades {trades}{SEP}won {wins}, lost {losses}"
    return text + (f", {flats} flat" if flats else "")


def _lines(*lines: str | None) -> str:
    return "\n".join(line for line in lines if line)


def left_out_line(unmatched: int, expired: int, lead: str = "Not in these figures",
                  unclosed: int = 0) -> str | None:  # fmt: skip
    """What a report's figures leave out (review B1), or None when nothing: positions the
    journal did not see opened, contracts that ended at expiry whose settlement value is not
    known, and trades the journal did not see closed (verification N2). The first two count once
    the owner types what is missing, so the line says what and where."""
    parts = []
    if unmatched:
        parts.append(f"{plural(unmatched, 'position')} opened before the journal started")
    if expired:
        parts.append(f"{plural(expired, 'contract')} that ended at expiry")
    if unclosed:
        parts.append(f"{plural(unclosed, 'trade')} the journal did not see closed")
    if not parts:
        return None
    them = "it" if unmatched + expired + unclosed == 1 else "them"
    missing = " or ".join(
        word for count, word in ((unmatched, "the opening price"), (expired, "the settlement value"))
        if count
    )  # fmt: skip
    own = f"Upstox's own report has {them}."
    if missing:
        own = f"Type {missing} on a trade's sheet and it counts; {own}"
    return f"{lead}: {', '.join(parts)}. {own}"


def at_expiry_line(at_expiry: Mapping[str, Any] | None, in_unrealised: bool = False) -> str | None:
    """The contracts held to their expiry among a report's trades (``contracts``, their
    ``net_paise``, how many of them are ``estimated``), or None when there are none.
    ``in_unrealised``: the day report's own, whose unrealised figure Upstox took while it still
    listed them, so nobody adds the two."""
    count = int((at_expiry or {}).get("contracts") or 0)
    if not count:
        return None
    line = (
        f"Held to expiry: {plural(count, 'contract')}, net {rupees(at_expiry['net_paise'], True)}"
    )
    estimated = int(at_expiry.get("estimated") or 0)
    if estimated:
        which = "" if estimated == count else f" for {estimated} of them"
        line += f", on an estimated settlement value{which}"
    if in_unrealised:
        line += f"; Upstox's unrealised above still holds {'it' if count == 1 else 'them'}"
    return line


# ---- the owner's reports ---------------------------------------------------------------------
def eod(
    day: int,
    realised_paise: int,
    unrealised_paise: int,
    charges_est_paise: int,
    trades: int,
    wins: int,
    losses: int,
    flats: int,
    by_strategy: Sequence[Mapping[str, Any]] = (),
    carried: Sequence[Mapping[str, Any]] = (),
    kill_switch: bool | None = False,
    daily_lock_at: str | None = None,
    fills_recorded: int = 0,
    check_at: str | None = None,
    close_check: Mapping[str, Any] | None = None,
    left_out: Mapping[str, int] | None = None,
    positions_read: bool = True,
    corrected_at: str | None = None,
    at_expiry: Mapping[str, Any] | None = None,
) -> str:
    """The day report (M15.2). ``by_strategy`` rows are ``{name, net_paise, trades}``;
    ``left_out`` the counts the trade count leaves out (``unmatched``, ``expired``, ``unclosed``);
    ``corrected_at`` (v0.25.0) the time the evening read corrected the day's figures, said in the
    title, so a copy sent again reads as the correction it is (``eod_correction`` says what);
    ``at_expiry`` the contracts held to their expiry among the day's trades (``at_expiry_line``).
    N17.2: beside the net before charges, the net after the charges the journal estimated for the
    day's fills, so the subtraction is not left to the reader; with no charges there is none, nor
    when Upstox's positions were not read at the close (``positions_read`` False, v0.24.0 review
    L1): unrealised is then not known, so neither is a net after charges. It is said as "net after
    est. charges" (review L2): the week's, month's and tax pack's "(after est. charges ₹87.79)" is
    the charges themselves, and the day's figure after the same words must not read as them."""
    net = realised_paise + unrealised_paise
    after = (
        f"{SEP}net after est. charges {rupees(net - charges_est_paise, True)}"
        if charges_est_paise and positions_read
        else ""
    )
    trades_line = _trades_line(trades, wins, losses, flats) if trades else "No trades today"
    strategies = SEP.join(
        f"{s['name']} {rupees(s['net_paise'], True)} ({s['trades']})" for s in by_strategy
    )
    if daily_lock_at:
        lock = f"Daily loss limit reached at {daily_lock_at}; new orders refused for the day"
    else:
        lock = "Daily loss limit not reached"
    fills = f"Fills: {fills_recorded} recorded live"
    if close_check and close_check.get("state") == "agreed":
        fills += "; the close check agreed."
    elif close_check and close_check.get("state") == "found":
        more = int(close_check["more"])
        fills += f"; the close check found {plural(more, 'more fill', 'more fills')}; the journal is corrected."  # fmt: skip
    elif check_at:
        fills += f"; the day's book is checked at {check_at}."
    else:
        fills += "."
    corrected = f"{SEP}corrected at {corrected_at}" if corrected_at else ""
    return _lines(
        HEADER,
        f"{day_label(day)}{SEP}Day report{corrected}",
        f"Realised {rupees(realised_paise, True)}{SEP}Unrealised {rupees(unrealised_paise, True)}"
        f"{SEP}Net {rupees(net, True)} (before charges, est. {rupees(charges_est_paise)}){after}",
        trades_line,
        f"By strategy: {strategies}" if strategies and trades else None,
        at_expiry_line(at_expiry, in_unrealised=positions_read),
        left_out_line(
            int((left_out or {}).get("unmatched") or 0),
            int((left_out or {}).get("expired") or 0),
            "Not in the trade count",
            unclosed=int((left_out or {}).get("unclosed") or 0),
        ),
        f"Carried overnight: {_positions(carried)}",
        f"{_kill_switch(kill_switch)}{SEP}{lock}",
        fills,
    )


def eod_correction(at: str, made: int = 0, fixed: int = 0) -> str:
    """The day report's last line once the 22:00 catch-up worked the day's figures out again
    (``at``, ``22:04``) because the fills no longer agreed with them: ``made`` fills recorded
    after the close check, whichever read recorded them (the evening read, the read after a fill,
    Check now, a restart), and ``fixed`` ones recorded before it that Upstox now lists
    differently. With neither counted (the close check has not run, so there is no moment to
    count from, or an order's label or the charges plan changed what the fills come to), it says
    only that the figures were worked out again (v0.25.0 review 2, M1: it said "the evening read
    of the day's trades found 1 more fill" of a read that had found none)."""
    parts = []
    if made:
        parts.append(f"{plural(made, 'more fill was', 'more fills were')} recorded")
    if fixed:
        parts.append(f"{plural(fixed, 'fill was', 'fills were')} corrected")
    if not parts:
        return (
            f"Corrected at {at}: the figures above are worked out again from the fills the "
            "journal holds now."
        )
    them = "it" if made + fixed == 1 else "them"
    return (
        f"Corrected at {at}: {' and '.join(parts)} after the close check; the figures above "
        f"count {them}."
    )


def eod_finished(at: str) -> str:
    """The day report's last line once a trade that ended that day was given its result later
    (v0.26.0: a settlement value found or typed, an opening price typed)."""
    return (
        f"Corrected at {at}: a trade that ended that day has its result now; the figures above "
        "count it."
    )


# ---- the day's P&L levels (N12.3, M16.6) ------------------------------------------------------
LEVEL_WORDS = {"loss": "your loss level", "profit": "your profit level"}
DAY_APPROXIMATE = (
    "Approximate: a position carried from an earlier day has no previous close here, so it is "
    "measured from its entry price."
)


def clock_hms(ms: int) -> str:
    """An instant as ``11:42:07`` (IST)."""
    h, m, sec = money.ist_clock(ms)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def clock_hm(ms: int) -> str:
    """An instant as ``10:42`` (IST)."""
    return clock_hms(ms)[:5]


def day_level(
    name: str,
    level: int,
    day: int,
    pnl_paise: int,
    at_ms: int,
    open_trades: int,
    closed_trades: int,
    charges_est_paise: int | None,
    best: Sequence[int] | None = None,
    approximate: bool = False,
) -> str:
    """The message for a level the day's P&L reached: ``level`` in paise for the loss and the
    profit level, per cent for "gave back"; ``best`` the day's best as ``[paise, ms]``."""
    counted = f"{plural(open_trades, 'open position')} and {closed_trades} closed"
    if name == "giveback":
        best_paise, best_ms = (best or (0, at_ms))[:2]
        first = (
            f"Today's P&L gave back {level}% of its best: best {rupees(best_paise, True)} at "
            f"{clock_hm(best_ms)}, now {rupees(pnl_paise, True)} at {clock_hms(at_ms)}."
        )
        second = f"From {counted}."
    else:
        reached = -level if name == "loss" else level
        first = (
            f"Today's P&L reached {rupees(reached, True)} ({LEVEL_WORDS[name]}) at "
            f"{clock_hms(at_ms)}."
        )
        second = f"Now {rupees(pnl_paise, True)} from {counted}."
    charges = (
        "From your fills, before charges."
        if charges_est_paise is None
        else f"From your fills, before charges (est. {rupees(charges_est_paise)})."
    )
    return _lines(
        HEADER,
        f"{day_label(day)}{SEP}Day's P&L",
        first,
        second,
        charges,
        DAY_APPROXIMATE if approximate else None,
    )


# ---- reports kept but never sent (v0.25.0: claims a stop left without their line) ------------
UNSENT_TITLE = "Reports not sent"
UNSENT_LEAD = (
    "Kept in the journal, but never sent to Telegram: the journal stopped as each was being "
    "handed over (a restart or a power cut), and nothing would have sent them later."
)
UNSENT_PAGE = "Read them on the Reports page."
UNSENT_LEVELS = "A day's P&L message is not kept on the Reports page."
#: The reason each such report carries on the Reports page ("Not sent: ...").
UNSENT_REASON = (
    "the journal stopped as it was being handed to Telegram (a restart or a power cut), so it "
    "never went; it was found at the journal's next start"
)
_REPORT_TITLES = {"brief": "Morning brief", "eod": "Day report", "weekly": "Week in review",
                  "monthly": "Monthly statement", "fy": "Tax pack"}  # fmt: skip
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December")  # fmt: skip


def report_label(kind: str, period_key: str) -> str:
    """A kept report or message as the owner names it: "Day report, Mon 14 Dec", "Week in
    review, the week of Mon 7 Dec", "Your loss level, Mon 14 Dec". A key in a form not known
    here is said as it is."""
    key = str(period_key)
    try:
        if kind == "day_level":
            day, name, _level = key.split("-", 2)
            return f"{LEVEL_WORDS.get(name, 'your give-back level').capitalize()}, {day_label(int(day))}"
        title = _REPORT_TITLES.get(kind, "Report")
        if kind in ("eod", "brief") and len(key) == 8 and key.isdecimal():
            return f"{title}, {day_label(int(key))}"
        if kind == "weekly" and "W" in key:
            year, week = key.split("W")
            monday = date.fromisocalendar(int(year), int(week), 1)
            return f"{title}, the week of {day_label(money.to_day(monday))}"
        if kind == "monthly" and len(key) == 6 and key.isdecimal():
            return f"{title}, {_MONTH_NAMES[int(key[4:]) - 1]} {key[:4]}"
        if kind == "fy" and len(key) == 6 and key.startswith("FY"):
            return f"{title}, FY 20{key[2:4]}-{key[4:]}"
        return f"{title}, {key}"
    except (ValueError, IndexError):
        return f"{_REPORT_TITLES.get(kind, 'Report')}, {key}"


def unsent(day: int, items: Sequence[tuple[str, str]]) -> str:
    """The one message telling the owner which reports (and day's P&L messages) were kept but
    never sent, ``items`` as ``(kind, period_key)``: found at the journal's start, told once."""
    levels = any(kind == "day_level" for kind, _key in items)
    reports = any(kind != "day_level" for kind, _key in items)
    return _lines(
        HEADER,
        f"{day_label(day)}{SEP}{UNSENT_TITLE}",
        UNSENT_LEAD,
        *(report_label(kind, key) for kind, key in items),
        UNSENT_PAGE if reports else None,
        UNSENT_LEVELS if levels else None,
    )


def day_path_line(
    best: Sequence[int] | None, worst: Sequence[int] | None, under_water_min: int
) -> str | None:
    """The day report's line from the day's record (N12.5), or None when nothing was recorded."""
    if best is None or worst is None:
        return None
    under = (
        "never below zero" if not under_water_min
        else f"{plural(under_water_min, 'minute')} below zero"
    )  # fmt: skip
    return (
        f"Day's path: best {rupees(best[0], True)} at {clock_hm(best[1])}{SEP}worst "
        f"{rupees(worst[0], True)} at {clock_hm(worst[1])}{SEP}{under}"
    )


#: The TRINETRA readings the brief names (J3), with what it calls each.
TRINETRA_MODULES = (("regime", "regime"), ("gap_bias", "gap bias"))


def _trinetra_part(name: str, reading: Mapping[str, Any] | None) -> str:
    if not reading:
        return f"{name} not published"
    if reading.get("lapsed"):
        return f"{name} lapsed"
    if reading.get("quality") == "no_data":
        return f"{name}: no data"
    detail = [BIAS_WORDS.get(reading.get("bias"), "neutral")]
    if reading.get("confidence"):
        detail.append(f"confidence {reading['confidence']}")
    if reading.get("quality") == "degraded":
        detail.append("on incomplete data")
    return f"{name} {reading.get('label') or ''} ({', '.join(detail)})"


def trinetra_lines(trinetra: Mapping[str, Any] | None) -> list[str]:
    """The brief's TRINETRA lines (J3, P8 3.7.7): none while the view is switched off (None); one
    per index when its readings are fresh ("TRINETRA NIFTY: regime ..., gap bias ..."), the
    confidence a ready string; else the view's own sentence (``sentence``)."""
    if not trinetra:
        return []
    readings = trinetra.get("readings")
    if not isinstance(readings, Mapping):
        return [str(trinetra["sentence"])] if trinetra.get("sentence") else []
    return [
        f"TRINETRA {instrument}: "
        + ", ".join(
            _trinetra_part(name, (readings.get(instrument) or {}).get(module))
            for module, name in TRINETRA_MODULES
        )
        for instrument in INSTRUMENTS
    ]


def brief(
    day: int,
    kind: str = "normal",
    hours: str | None = None,
    fno_close: str | None = None,
    window: str | None = None,
    session_name: str = "Special session",
    holiday_reason: str | None = None,
    next_session_day: int | None = None,
    next_session_open: str | None = None,
    expiry_label: str | None = None,
    holiday_ahead_day: int | None = None,
    funds_available_paise: int | None = None,
    funds_used_paise: int | None = None,
    overnight: Sequence[Mapping[str, Any]] = (),
    yesterday: Mapping[str, Any] | None = None,
    kill_switch: bool | None = False,
    autologin: str | None = None,
    trinetra: Mapping[str, Any] | None = None,
) -> str:
    """The morning brief (M15.1). ``kind`` is ``normal``, ``muhurat`` (any special session, named
    by ``session_name``) or ``holiday``. ``trinetra``: TRINETRA's lines after the market's
    (``trinetra_lines``; J3), on a trading day only."""
    if kind not in ("normal", "muhurat", "holiday"):
        raise ValueError(f"unknown brief kind: {kind!r}")
    head = [HEADER, f"{day_label(day)}{SEP}Morning brief"]
    if kind == "holiday":
        why = f": {holiday_reason}" if holiday_reason else ""
        nxt = None
        if next_session_day:
            at = f" {next_session_open}" if next_session_open else ""
            nxt = f"Next session {day_label(next_session_day)}{at}"
        return _lines(
            *head,
            f"Market closed today{why}",
            nxt,
            f"Overnight: {_positions(overnight)}",
            f"{_kill_switch(kill_switch)}" + (f"{SEP}Auto login: {autologin}" if autologin else ""),
        )
    if kind == "muhurat":
        market = f"{session_name} {window}"
    else:
        market = f"Market open {hours}" + (f" (F&O to {fno_close})" if fno_close else "")
    extras = []
    if expiry_label:
        text = f"{expiry_label} expiry today"
        if holiday_ahead_day:
            text += f" ({day_label(holiday_ahead_day)} is a holiday)"
        extras.append(text)
    elif holiday_ahead_day:
        extras.append(f"{day_label(holiday_ahead_day)} is a holiday")
    if funds_available_paise is None:
        funds = "Funds not available right now"
    else:
        funds = f"Funds available {rupees(funds_available_paise)}"
        if funds_used_paise is not None:
            funds += f"{SEP}used {rupees(funds_used_paise)}"
    if yesterday is None:
        y = None
    elif not yesterday.get("trades"):
        y = "Yesterday: no trades"
    else:
        y = (
            f"Yesterday: net {rupees(yesterday['net_paise'], True)}"
            f"{SEP}{plural(yesterday['trades'], 'trade')}"
        )
    tail = _kill_switch(kill_switch) + (f"{SEP}Auto login: {autologin}" if autologin else "")
    return _lines(
        *head,
        SEP.join([market, *extras]),
        *trinetra_lines(trinetra),
        funds,
        f"Overnight: {_positions(overnight)}",
        y,
        tail,
    )


def _win_rate_words(m: Mapping[str, Any]) -> str:
    if m["win_rate"] is None:
        return "Win rate: no trades"
    return f"Win rate {m['win_rate']}%"


def _pf_words(m: Mapping[str, Any]) -> str:
    if m["profit_factor"] is not None:
        return f"Profit factor {m['profit_factor']}"
    if m["profit_factor_state"] == "no_losing_trades":
        return "Profit factor: no losing trades"
    return "Profit factor: no trades"


def period_report(
    title: str,
    label: str,
    period_word: str,
    trading_days: int,
    metrics: Mapping[str, Any],
    best_day: Sequence[int] | None = None,
    worst_day: Sequence[int] | None = None,
    by_strategy: Sequence[Mapping[str, Any]] = (),
    benchmark: Mapping[str, Any] | None = None,
    beta: Mapping[str, Any] | None = None,
    drawdown: Mapping[str, Any] | None = None,
    footer: Sequence[str] = (),
    left_out: Mapping[str, int] | None = None,
    at_expiry: Mapping[str, Any] | None = None,
) -> str:
    """The shared body of the week, month and financial-year reports. ``left_out`` the counts
    the figures leave out (``unmatched``, ``expired``): one line when there are any;
    ``at_expiry`` the contracts held to expiry among the trades (``at_expiry_line``)."""
    head = [HEADER, f"{title}{SEP}{label}"]
    aside = left_out_line(int((left_out or {}).get("unmatched") or 0),
                          int((left_out or {}).get("expired") or 0),
                          unclosed=int((left_out or {}).get("unclosed") or 0))  # fmt: skip
    if not trading_days:
        return _lines(*head, f"No trading day this {period_word}.", aside, *footer)
    m = metrics
    net = f"Net {rupees(m['net_paise'], True)} (after est. charges {rupees(m['charges_paise'])})"
    count = f"Trading days {trading_days}{SEP}"
    if m["trips"]:
        count += f"trades {m['trips']}{SEP}won {m['wins']}, lost {m['losses']}"
        count += f", {m['flats']} flat" if m["flats"] else ""
    else:
        count += "no trades"
    extremes = None
    if best_day and worst_day:
        extremes = (
            f"Best day {day_label(best_day[0])} {rupees(best_day[1], True)}{SEP}"
            f"worst day {day_label(worst_day[0])} {rupees(worst_day[1], True)}"
        )
    strategies = SEP.join(
        f"{s['name']} {rupees(s['net_paise'], True)} ({s['trades']})" for s in by_strategy
    )
    bench = None
    if benchmark:
        idx = benchmark.get("index_pct")
        mine = benchmark.get("account_pct")
        parts = []
        if mine is not None:
            parts.append(f"you {signed_pct(mine)}")
        if idx is not None:
            parts.append(f"index {signed_pct(idx)}")
        if mine is None:
            parts.append("set your trading capital under Reports to see yours")
        bench = f"Against NIFTY 50: {SEP.join(parts)}" if parts else None
    beta_line = None
    if beta:
        if beta.get("beta") is not None:
            beta_line = f"Beta {beta['beta']} over {beta['days']} days"
        elif beta.get("note"):
            beta_line = f"Beta: {beta['note']}"
    dd = None
    if drawdown and drawdown.get("max_drawdown_paise"):
        dd = f"Deepest drawdown {rupees(drawdown['max_drawdown_paise'], True)}"
        if drawdown.get("max_drawdown_pct") is not None:
            dd += f" ({signed_pct(drawdown['max_drawdown_pct'])})"
    return _lines(
        *head,
        net,
        count,
        f"{_win_rate_words(m)}{SEP}{_pf_words(m)}" if m["trips"] else None,
        extremes,
        f"By strategy: {strategies}" if strategies else None,
        at_expiry_line(at_expiry),
        bench,
        beta_line,
        dd,
        aside,
        *footer,
    )


def weekly(
    start_day: int, end_day: int, trading_days: int, metrics: Mapping[str, Any], **extra: Any
) -> str:
    """The week in review (M15.3), Monday to Sunday."""
    label = f"{day_label(start_day)} - {day_label_year(end_day)}"
    return period_report("Week in review", label, "week", trading_days, metrics, **extra)


def monthly(label: str, trading_days: int, metrics: Mapping[str, Any], **extra: Any) -> str:
    """The monthly statement (M15.4); ``label`` is e.g. ``October 2026``."""
    footer = (OPEN_FULL_REPORT,)
    return period_report("Monthly statement", label, "month", trading_days, metrics, footer=footer, **extra)  # fmt: skip


def fy(label: str, trading_days: int, metrics: Mapping[str, Any],
       paper: Sequence[str] = (), **extra: Any) -> str:  # fmt: skip
    """The tax pack (M15.5); ``label`` is e.g. ``FY 2025-26``. ``paper`` is the tax working
    paper's own lines (``taxpack.pack_lines``), or the sentence saying why there is none."""
    footer = (*paper, FY_NOTE, OPEN_FULL_REPORT)
    return period_report("Tax pack", label, "year", trading_days, metrics, footer=footer, **extra)


# ---- the family line (Y16, Y24) --------------------------------------------------------------
def family_line(trades: int, won: int, lost: int, categories: Mapping[str, bool]) -> str | None:
    """ "Trades today: 6 · won 3 · lost 2", only as the member's categories allow.

    Orders hidden: no line at all (a won and lost count would give the count away). Orders
    shown, P&L hidden: the count alone. Orders and P&L shown: won and lost too (none of them when
    there were no trades). A category that is missing is hidden. P&L counts as shown only while
    quantities are shown too. Never a word with money in it.
    """
    orders = categories.get("orders") is True
    pnl = categories.get("pnl") is True and categories.get("qty") is True
    if not orders:
        return None
    line = f"Trades today: {int(trades)}"
    if pnl and trades:
        line += f"{SEP}won {int(won)}{SEP}lost {int(lost)}"
    return line


def family_day(
    day: int, trades: int, won: int, lost: int, categories: Mapping[str, bool]
) -> dict[str, Any]:
    """The answer of the counts-only ``family_day`` op: ``{day, line}`` and nothing else."""
    return {"day": int(day), "line": family_line(trades, won, lost, categories)}
