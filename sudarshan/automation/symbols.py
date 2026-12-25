"""From a strategy to the contract its alert trades, and the size (M5.19, M12.10). Pure.

Every input is an argument: what the master lists (``known``), an underlying's future expiries,
which underlyings are an index's, the dated session closes, the time. A chart's name is read by
``chart.py``. Built on what the watchlists already hold and test: the expiry pick
(``watchlists/dynamic.py``: an expiry is open until its contract's stop by the day's regime) and
the stop itself (``watchlists/expiry.py``).

**An expiry is read from the master's list, never worked out from a weekday**, so a holiday shift,
a changed expiry day or a new lot size needs no code here.

The chart an alert comes from and the contract traded are separate on purpose: a strategy on the
index or on ``NIFTY1!`` may trade a future, or buy an option: a call for a long target, a put for
a short one, the strike counted from the underlying's last price in the master's own strike list.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

from sudarshan.watchlists import dynamic
from sudarshan.watchlists.tvimport import INDEX_ALIASES

from . import chart as charts
from . import model as m

Known = Callable[[str, str], bool]

_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_OA_DERIVATIVE = re.compile(r"([A-Z0-9&-]+?)(\d{2})([A-Z]{3})(\d{2})(?:FUT|\d+(?:\.\d+)?(?:CE|PE))")
_COMMODITY = ("MCX", "NCDEX", "NCO")
_INDIA = timedelta(hours=5, minutes=30)
CARRY = ("NRML", "CNC")
_OFFSET = re.compile(r"ATM|(ITM|OTM)(10|[1-9])")
Strikes = Callable[[str], Sequence[float]]


@dataclass(frozen=True)
class Contract:
    """What an order is sent for."""

    exchange: str
    symbol: str
    expiry: str | None = None  # ISO date; None for a share
    stop_ms: int | None = None  # when it stops trading on its expiry day
    expires_today: bool = False
    underlying: str | None = None  # the freeze row's name, for a derivative


@dataclass(frozen=True)
class Unmapped:
    """No contract: ``reason`` is one of words.not_mapped's, or ``too_close`` with ``stop_ms``.
    ``what`` names the contract, or the chart where the sentence is about the chart's name."""

    reason: str
    what: str = ""
    stop_ms: int | None = None


def india_date(now_ms: int) -> str:
    """The date in India at an instant, as YYYY-MM-DD."""
    return (datetime.fromtimestamp(now_ms / 1000, UTC) + _INDIA).date().isoformat()


def expiry_code(iso: str) -> str:
    """``2026-11-24`` as OpenAlgo writes it in a symbol: ``24NOV26``."""
    day = date.fromisoformat(iso)
    return f"{day.day:02d}{_MONTHS[day.month - 1]}{day.year % 100:02d}"


def future_symbol(underlying: str, iso: str) -> str:
    return f"{underlying}{expiry_code(iso)}FUT"


def expiry_of(symbol: str) -> tuple[str, str] | None:
    """(underlying, ISO expiry) of an OpenAlgo future or option symbol; ``None`` for a share."""
    found = _OA_DERIVATIVE.fullmatch(symbol or "")
    if not found or found.group(3) not in _MONTHS:
        return None
    base, day, month, year = found.groups()
    try:
        iso = date(2000 + int(year), _MONTHS.index(month) + 1, int(day)).isoformat()
    except ValueError:
        return None
    return base, iso


def chart_matches(strategy_chart: str | None, alert: m.Alert) -> bool:
    """Whether the alert came from the chart the strategy names, in either spelling of it (a
    delayed-data ending is already taken off the alert's exchange). A strategy that names no chart
    takes any."""
    if not strategy_chart:
        return True
    return alert.ticker is not None and charts.same(
        strategy_chart, f"{alert.exchange}:{alert.ticker}"
    )


def held_expired(
    symbol: str | None,
    exchange: str | None,
    now_ms: int,
    indices: Collection[str],
    closes: dict[str, int] | None = None,
) -> bool:
    """Whether a held contract has stopped trading for good. A share never has."""
    found = expiry_of(symbol or "")
    if found is None:
        return False
    underlying, iso = found
    stop = dynamic.close_ms(iso, closes, index=underlying in indices, exchange=exchange or "NFO")
    return stop <= now_ms


def day_ended(product: str, held_since_ms: int | None, today: str) -> bool:
    """Whether a held note is of an intraday (MIS) position entered on an earlier India date.

    Such a position is gone: an intraday position is squared off before its session's close,
    with no alert. A carried product (NRML, CNC) keeps its note until its exit or its expiry.
    ``today`` is the date in India, YYYY-MM-DD; a note with no time is kept.
    """
    if product != "MIS" or not held_since_ms:
        return False
    return india_date(held_since_ms) < today


def _pick(
    strategy: m.Strategy,
    exchange: str,
    underlying: str,
    rule: str,
    now_ms: int,
    expiries: Sequence[str],
    indices: Collection[str],
    closes: dict[str, int] | None,
    entering: bool,
) -> tuple[str, int] | None:
    """The expiry a rule means now, from the listed ones, and when its contracts stop."""
    index = underlying in indices
    today, at = india_date(now_ms), now_ms
    if entering and strategy.roll_on_expiry_day and today in expiries:
        # A position that carries is never opened in a contract that ends this afternoon: from the
        # start of expiry day the rule reads as it will after today's stop (this month's and next
        # month's both move on, and so do the nearest and the next).
        at = max(at, dynamic.close_ms(today, closes, index=index, exchange=exchange))
    iso = dynamic.pick_expiries(list(expiries), at, closes, index=index, exchange=exchange).get(
        rule
    )
    if iso is None:
        return None
    return iso, dynamic.close_ms(iso, closes, index=index, exchange=exchange)


def _future(
    strategy: m.Strategy,
    exchange: str,
    underlying: str,
    rule: str,
    now_ms: int,
    known: Known,
    expiries: Sequence[str],
    indices: Collection[str],
    closes: dict[str, int] | None,
    entering: bool,
) -> Contract | Unmapped:
    picked = _pick(
        strategy, exchange, underlying, rule, now_ms, expiries, indices, closes, entering
    )
    if picked is None:
        return Unmapped("no_expiry", underlying)
    iso, stop = picked
    symbol = future_symbol(underlying, iso)
    if not known(exchange, symbol):
        return Unmapped("not_listed", symbol)
    if entering and stop - now_ms < strategy.no_entry_before_stop_min * 60_000:
        return Unmapped("too_close", symbol, stop)
    return Contract(exchange, symbol, iso, stop, iso == india_date(now_ms), underlying)


def _dated(
    strategy: m.Strategy,
    named: charts.Chart,
    underlying: str,
    now_ms: int,
    known: Known,
    expiries: Sequence[str],
    indices: Collection[str],
    closes: dict[str, int] | None,
    entering: bool,
) -> Contract | Unmapped:
    """The one month's future a dated chart names. It never moves to another month: past its stop,
    or before the list has it, nothing is traded and the sentence says so."""
    today, shown = india_date(now_ms), f"{named.exchange}:{named.ticker}"
    if not expiries:
        return Unmapped("no_expiry", underlying)
    listed = [iso for iso in expiries if iso[:7] == named.month]
    if not listed:
        # The list drops a contract the day after its last one, and has this month's until then.
        return Unmapped("expired" if named.month <= today[:7] else "not_yet", shown)
    iso = max(listed)
    stop = dynamic.close_ms(iso, closes, index=underlying in indices, exchange=named.fo)
    if stop <= now_ms:
        return Unmapped("expired", shown)
    symbol = future_symbol(underlying, iso)
    if not known(named.fo, symbol):
        return Unmapped("not_listed", symbol)
    if entering and strategy.roll_on_expiry_day and iso == today:
        # As _pick reads a rule: a position that carries is never opened in a contract that ends
        # this afternoon. A rule moves on to the next month; this chart cannot.
        return Unmapped("last_day", shown)
    if entering and stop - now_ms < strategy.no_entry_before_stop_min * 60_000:
        return Unmapped("too_close", symbol, stop)
    return Contract(named.fo, symbol, iso, stop, iso == today, underlying)


def option_side(symbol: str | None) -> str | None:
    """``CE`` or ``PE`` for an option's symbol, ``None`` for anything else."""
    tail = (symbol or "")[-2:]
    return tail if tail in ("CE", "PE") and expiry_of(symbol or "") else None


def wanted_side(target: int) -> str:
    """What an option strategy buys for a target: a call to be long, a put to be short. It never
    sells an option to open."""
    return "CE" if target > 0 else "PE"


def strike_steps(offset: str | None, side: str) -> int | None:
    """An offset as steps along the sorted strike list: ITM is a lower strike for a call and a
    higher one for a put, OTM the other way."""
    found = _OFFSET.fullmatch((offset or "ATM").upper())
    if not found:
        return None
    if not found.group(1):
        return 0
    steps = int(found.group(2))
    lower = (found.group(1) == "ITM") == (side == "CE")
    return -steps if lower else steps


def _bought(
    strategy: m.Strategy,
    target: int,
    now_ms: int,
    known: Known,
    expiries: Sequence[str],
    strikes_of: Strikes | None,
    price: float | None,
    indices: Collection[str],
    closes: dict[str, int] | None,
    entering: bool,
) -> Contract | Unmapped:
    exchange, underlying = strategy.exchange, strategy.underlying
    if target == 0:
        return Unmapped("nothing_held", underlying)
    rule = strategy.expiry_rule or "nearest"
    picked = _pick(
        strategy, exchange, underlying, rule, now_ms, expiries, indices, closes, entering
    )
    if picked is None:
        return Unmapped("no_option_expiry", underlying)
    iso, stop = picked
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not price > 0:
        return Unmapped("no_price", underlying)
    strikes = sorted(set(strikes_of(iso))) if strikes_of else []
    side = wanted_side(target)
    steps = strike_steps(strategy.strike_offset, side)
    atm = dynamic.atm_strike(price, strikes)
    strike = None if atm is None or steps is None else dynamic.offset_strike(strikes, atm, steps)
    if strike is None:
        return Unmapped("no_strike", f"{underlying} {expiry_code(iso)}")
    written = str(int(strike)) if strike == int(strike) else str(strike)
    symbol = f"{underlying}{expiry_code(iso)}{written}{side}"
    if not known(exchange, symbol):
        return Unmapped("not_listed", symbol)
    if entering and stop - now_ms < strategy.no_entry_before_stop_min * 60_000:
        return Unmapped("too_close", symbol, stop)
    return Contract(exchange, symbol, iso, stop, iso == india_date(now_ms), underlying)


def _cash(named: charts.Chart, known: Known) -> Contract | Unmapped:
    if named.ticker in INDEX_ALIASES:
        return Unmapped("index", INDEX_ALIASES[named.ticker])
    for name in named.names:
        if known(named.exchange, name):
            return Contract(named.exchange, name)
    return Unmapped("unknown", f"{named.exchange}:{named.ticker}")


def _option(
    strategy: m.Strategy,
    named: charts.Chart,
    now_ms: int,
    known: Known,
    indices: Collection[str],
    closes: dict[str, int] | None,
    entering: bool,
) -> Contract | Unmapped:
    """The one option an option's own chart names."""
    if not named.names:
        return Unmapped("unread", f"{named.exchange}:{named.ticker}")
    if named.expiry is None:
        return Unmapped("unknown", f"{named.exchange}:{named.ticker}")
    terms = f"{expiry_code(named.expiry)}{named.strike}{named.side}"
    underlying = next((n for n in named.names if known(named.fo, f"{n}{terms}")), None)
    if underlying is None:
        return Unmapped("not_listed", f"{named.name}{terms}")
    symbol = f"{underlying}{terms}"
    stop = dynamic.close_ms(named.expiry, closes, index=underlying in indices, exchange=named.fo)
    if entering and stop - now_ms < strategy.no_entry_before_stop_min * 60_000:
        return Unmapped("too_close", symbol, stop)
    today = named.expiry == india_date(now_ms)
    return Contract(named.fo, symbol, named.expiry, stop, today, underlying)


def resolve(
    strategy: m.Strategy,
    now_ms: int,
    *,
    known: Known,
    underlying: str | None = None,
    expiries: Sequence[str] = (),
    indices: Collection[str] = (),
    closes: dict[str, int] | None = None,
    entering: bool = True,
    target: int = 1,
    strikes_of: Strikes | None = None,
    price: float | None = None,
) -> Contract | Unmapped:
    """The contract the strategy trades now.

    ``expiries`` are the ISO expiry dates the master lists for the strategy's underlying's
    futures (its options, for an option strategy) on the exchange it trades on, and
    ``underlying`` the name it lists that future's under (``listed_future`` finds both).
    ``entering`` is False for an exit, which is never refused for being close to the stop and never
    rolled forward. An option strategy also needs the ``target`` (which side to buy), the strikes
    the master lists for an expiry (``strikes_of``) and the underlying's last ``price``.
    """
    if strategy.exchange in _COMMODITY:
        return Unmapped("commodity")
    if strategy.kind == m.OPTION:
        return _bought(
            strategy, target, now_ms, known, expiries, strikes_of, price, indices, closes,
            entering,
        )  # fmt: skip
    if strategy.kind == m.FUTURE:
        return _future(
            strategy, strategy.exchange, strategy.underlying, strategy.expiry_rule or "month",
            now_ms, known, expiries, indices, closes, entering,
        )  # fmt: skip
    if strategy.kind != m.SAME or not strategy.chart or ":" not in strategy.chart:
        return Unmapped("no_chart")
    if strategy.chart.upper().split(":", 1)[0] in _COMMODITY:
        return Unmapped("commodity")
    named = charts.read(strategy.chart)
    if named is None:
        return Unmapped("unknown", strategy.chart)
    if named.is_future:
        if not named.names:
            return Unmapped("unread", strategy.chart)
        root = underlying or named.name
        if named.form == charts.DATED:
            return _dated(strategy, named, root, now_ms, known, expiries, indices, closes, entering)
        return _future(
            strategy, named.fo, root, named.rule, now_ms, known, expiries, indices, closes,
            entering,
        )  # fmt: skip
    if named.form == charts.OPTION and not known(named.exchange, named.ticker):
        return _option(strategy, named, now_ms, known, indices, closes, entering)
    return _cash(named, known)


def future_names(strategy: m.Strategy) -> tuple[str, ...]:
    """What the master may call the underlying whose future the strategy trades, likeliest first;
    empty when it trades no future. TradingView writes ``M_M1!`` for the future of ``M&M``."""
    if strategy.kind == m.FUTURE:
        return (strategy.underlying,)
    named = charts.read(strategy.chart) if strategy.kind == m.SAME else None
    return named.names if named is not None and named.is_future else ()


def listed_future(
    strategy: m.Strategy, expiries_of: Callable[[str], Sequence[str]]
) -> tuple[str | None, Sequence[str]]:
    """The underlying as the master lists it and its future expiries, from ``expiries_of``, which
    reads one name's; ``(None, [])`` for a strategy that trades no future."""
    names = future_names(strategy)
    for name in names:
        expiries = expiries_of(name)
        if expiries:
            return name, expiries
    return (names[0] if names else None), []


@dataclass(frozen=True)
class NotSized:
    reason: str  # lot, freeze, no_size, not_whole or cap
    figure: int = 0


def quantity(strategy: m.Strategy, lot_size: int | None, freeze_qty: int = 0) -> int | NotSized:
    """The strategy's fixed size in units: lots times the contract's lot size read from the
    master when the order is built, or shares. Above the exchange's freeze quantity nothing is
    sent; the intake never splits an order."""
    if strategy.lots:
        if not isinstance(lot_size, int) or isinstance(lot_size, bool) or lot_size <= 0:
            return NotSized("lot")
        units = strategy.lots * lot_size
    else:
        units = int(strategy.quantity or 0)
        if units <= 0:
            return NotSized("lot")
    if freeze_qty and units > freeze_qty:
        return NotSized("freeze", int(freeze_qty))
    return units


def scaled_quantity(
    strategy: m.Strategy, size: float | None, lot_size: int | None, freeze_qty: int = 0
) -> int | NotSized:
    """A scaled strategy's size in units: TradingView's position size times the strategy's
    multiplier. It must come to a whole number of lots (of shares, for a share: ``lot_size`` 1)
    and never above the strategy's cap; anything else is not sized and nothing is sent. A size is
    never rounded: a rounded size is a position the chart does not have."""
    if not isinstance(lot_size, int) or isinstance(lot_size, bool) or lot_size <= 0:
        return NotSized("lot")
    if isinstance(size, bool) or not isinstance(size, (int, float)) or not 0 < size < 1e12:
        return NotSized("no_size")
    if not strategy.multiplier or not strategy.max_lots:
        return NotSized("no_size")
    units = Fraction(str(size)) * Fraction(str(strategy.multiplier))
    if units.denominator != 1 or units <= 0 or int(units) % lot_size:
        return NotSized("not_whole", lot_size)
    units = int(units)
    if units // lot_size > strategy.max_lots:
        return NotSized("cap", strategy.max_lots * lot_size)
    if freeze_qty and units > freeze_qty:
        return NotSized("freeze", int(freeze_qty))
    return units
