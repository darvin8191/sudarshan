"""The index and the option chains a screen's lines read (M9.7, M9.10, M9.11): which ones the
screener follows for them, and the figures a run reads from their frames.

A line names outside data in its operands, and ``Plan.uses`` says which kinds a plan reads:
``index`` (relative strength names NIFTY 50 or NIFTY BANK), ``options`` (PCR, max pain, ATM IV,
IV change, the straddle, IV rank and percentile name NIFTY, BANKNIFTY or the row's own
underlying) and ``vix`` (India VIX rank and percentile). ``needs`` turns them into universe specs
the runtime follows beside the screens' own, so they share the key limit, the claim and the
option window's placing:

- ``{"kind": "bench", "underlying": <index symbol>}``: one index key (``NIFTY``, ``BANKNIFTY``,
  ``INDIAVIX``), read from the master's NSE_INDEX rows;
- ``{"kind": "options", "underlying": "NIFTY"}``: the nearest expiry's window of strikes around
  the money, as an option strikes screen follows it, and its index beside it;
- ``{"kind": "monthly", "underlying": "NIFTY"}``: the monthly expiry's ATM strike and one each
  side (six keys), for IV rank and percentile: the stored days they are ranked against are that
  expiry's ATM IV (the day's record, R3), so the live figure is read on the same legs and not
  on the nearest expiry's window. A screen whose only option lines are ranks follows these six
  keys and its index, not the window;
- ``{"kind": "fno_stocks"}`` and ``{"kind": "fno_futures"}``: the shares, or the nearest futures, of
  every F&O stock, which a breadth line counts (M9.9). A screen on that universe adds nothing;
- ``{"kind": "roll", "id": <the screen's own universe>}``: this month's and next month's future of
  every row, which a rollover line compares (rollover.py). They are followed the whole month and
  counted when the screen is saved, so the limit still holds in the week they are read.

The figures are built from each key's latest frame: a frame older than ``STALE_MS`` at the run is
left out, so a strike that stopped ticking never stands in for a current one; nothing left is
"no option price yet", never a guess. ``IvMarks`` keeps each followed underlying's ATM IV at
every minute close of the day, so a change over one candle compares with the close before.

The Greeks (M9.10) come with the same frames, worked out by Upstox: ``greeks_of`` reads them with
one sign convention (a call's delta at or above 0, a put's at or below it) and ``row_greeks``
gives an option strike its own, for a screen whose rows are strikes.

Pure: frames, listings, clocks and stored days come in as arguments.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any

from sudarshan.alerts.market.grain import paise
from sudarshan.regimes import underlying_of as derivative_underlying

from . import catalog as cat
from . import options
from .rollover import ROLL
from .types import MINUTE_TFS, NO_DATA, Math, Plan, Series, Why

BENCH = "bench"
OPTIONS = "options"
#: The monthly expiry's ATM strike and one each side, which IV rank and percentile lines read.
MONTHLY = "monthly"
#: Every kind of universe ``needs`` can ask for: what the replay check reads back beside the
#: screens' own.
LINE_KINDS = frozenset({BENCH, OPTIONS, MONTHLY, "fno_stocks", "fno_futures", ROLL})
#: The option figures ranked against the stored days (the monthly expiry's ATM IV at 15:25).
RANKED = frozenset({"iv_rank", "iv_pct"})
#: Relative strength's index setting -> the index's symbol among the master's NSE_INDEX rows.
RS_INDEX = {"NIFTY50": "NIFTY", "NIFTYBANK": "BANKNIFTY"}
VIX = "INDIAVIX"
#: A frame older than this at the run is left out of a chain (and of India VIX's value).
STALE_MS = 120_000
#: The most ATM IV marks one underlying keeps in a day (a session has 390 minutes).
IV_MARKS_MAX = 400
#: Universes whose rows may have NIFTY or BANKNIFTY as their own underlying ("self").
_SELF_KINDS = frozenset({"index_futures", "indices", "watchlist"})


def operands(plan: Plan) -> Iterator[Any]:
    """Every operand the plan's lines and its rank read, the arguments of arithmetic too."""
    todo = [op for line in plan.clauses for op in (line.left, line.right) if op is not None]
    if plan.rank is not None:
        todo.append(plan.rank)
    while todo:
        found = todo.pop()
        if isinstance(found, Math):
            todo += [found.a, found.b]
        else:
            yield found


def selves(universe: Mapping[str, Any]) -> tuple[str, ...]:
    """The option underlyings a universe's rows may be ("the row's own underlying")."""
    kind = universe.get("kind")
    if kind == OPTIONS:
        return (universe["underlying"],) if universe.get("underlying") in cat.UNDERLYINGS else ()
    return cat.UNDERLYINGS if kind in _SELF_KINDS else ()


def bench_spec(symbol: str) -> dict[str, str]:
    return {"kind": BENCH, "underlying": symbol}


def needs(plan: Plan, universe: Mapping[str, Any]) -> list[dict[str, str]]:
    """The universe specs a plan's lines need followed besides its own universe, in a fixed
    order (indices first: an option window is placed on its index's price)."""
    if not plan.uses & {"index", "options", "vix", "breadth", "rollover"}:
        return []
    indices: set[str] = set()
    chains: set[str] = set()
    months: set[str] = set()
    market: set[str] = set()
    for found in operands(plan):
        if found.kind == "ind" and found.name == "rs":
            symbol = RS_INDEX.get(dict(found.params).get("index", ""))
            if symbol is not None:
                indices.add(symbol)
        elif found.kind == "breadth":
            market.add(cat.BREADTH[found.what].universe)
        elif found.kind == "opt" and not cat.OPT[found.what].row:  # a row's own needs no chain
            into = months if found.what in RANKED else chains
            if found.what in ("vix_rank", "vix_pct"):
                indices.add(VIX)
            elif found.underlying == "self":
                into.update(selves(universe))
            elif found.underlying in cat.UNDERLYINGS:
                into.add(found.underlying)
    indices |= chains | months
    return (
        [bench_spec(s) for s in sorted(indices)]
        + [{"kind": OPTIONS, "underlying": u} for u in sorted(chains)]
        + [{"kind": MONTHLY, "underlying": u} for u in sorted(months)]
        + [{"kind": kind} for kind in sorted(market)]
        + ([{"kind": ROLL, "id": uni_key(universe)}] if "rollover" in plan.uses else [])
    )


def uni_key(kind_spec: Mapping[str, Any]) -> str:
    """A universe's name in the store and in the runtime (``options:NIFTY``, ``bench:INDIAVIX``)."""
    kind = kind_spec["kind"]
    extra = kind_spec.get("id") or kind_spec.get("underlying") or kind_spec.get("list_id")
    return f"{kind}:{extra}" if extra is not None else kind


def with_needs(rows: Iterable[tuple[Mapping[str, Any], Plan | None]]) -> list[Mapping[str, Any]]:
    """Each screen's universe and then what its lines need, a name once (the first spec kept)."""
    out: dict[str, Mapping[str, Any]] = {}
    for universe, plan in rows:
        out.setdefault(uni_key(universe), universe)
        for extra in needs(plan, universe) if plan is not None else ():
            out.setdefault(uni_key(extra), extra)
    return list(out.values())


def side_of(symbol: str) -> str:
    """ "CE" for a call's symbol, "PE" for a put's, "" for anything else."""
    return symbol[-2:] if symbol[-2:] in cat.SIDES and symbol[-3:-2].isdigit() else ""


def underlying_of(symbol: str, segment: str) -> str:
    """The name a row's option chain is kept under: an index's own symbol, a derivative's
    underlying, a share's symbol (whose chain is not followed)."""
    if segment.endswith("_INDEX"):
        return symbol
    return derivative_underlying(symbol) or symbol


# ---- figures from the frames ----------------------------------------------------------------
def fresh(frame: Mapping[str, Any] | None, at: int, closed_at: int | None = None) -> bool:
    """Whether a frame may be read at ``at``: heard within ``STALE_MS`` before it. A read after
    the instrument's session closed (``closed_at``: a check after the close at 16:05, a last
    candle held past the F&O close) takes the figures as they stood at the close: a frame heard
    within ``STALE_MS`` before the close, or after it (a closing value). Without this every
    option line of an after-close screen read "no option price yet", every day."""
    heard = (frame or {}).get("ts_recv")
    if not heard:
        return False
    if closed_at is not None and at > closed_at:
        return closed_at - STALE_MS <= int(heard) <= at
    return 0 <= at - int(heard) <= STALE_MS


def _figure(raw: Mapping[str, Any], name: str) -> float | None:
    value = raw.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def greeks_of(frame: Mapping[str, Any] | None, side: str) -> options.Greeks | None:
    """The Greeks a frame carries for a call ("CE") or a put ("PE"), or None when there are none.

    The sign convention is held here, whatever the feed sends: a call's delta is at or above 0
    and a put's at or below it. Theta and vega come in rupees a share and are kept in paise, as
    every price is. A number not sent is 0 on the wire, so four zeros count as figures only beside
    an implied volatility (a far strike on its last afternoon); without one, Upstox has not worked
    them out."""
    raw = (frame or {}).get("greeks")
    if side not in cat.SIDES or not isinstance(raw, Mapping):
        return None
    delta, gamma, theta, vega = (_figure(raw, name) for name in cat.GREEKS)
    if not any((delta, gamma, theta, vega)) and not (_figure(frame, "iv") or 0) > 0:
        return None
    if delta is not None:
        delta = abs(delta) if side == "CE" else -abs(delta)
    return options.Greeks(
        delta,
        gamma,
        None if theta is None else theta * 100,
        None if vega is None else vega * 100,
    )


def row_greeks(
    symbol: str, frame: Mapping[str, Any] | None, at: int, closed_at: int | None = None
) -> dict[str, float | Why]:
    """An option strike's own Greeks at a run (``Subject.row``), each a figure or why there is
    none: a frame that is not fresh (``fresh``) is not read."""
    found = greeks_of(frame, side_of(symbol)) if fresh(frame, at, closed_at) else None
    missing = Why(NO_DATA, ("greeks",))
    return {
        name: missing if found is None or getattr(found, name) is None else getattr(found, name)
        for name in cat.GREEKS
    }


def chain_of(
    underlying: str,
    window: Iterable[Any],
    frames: Mapping[str, Mapping[str, Any]],
    spot: int | None,
    at: int,
    closed_at: int | None = None,
) -> options.Chain | Why:
    """The followed strikes of one underlying: each call's and put's last price, OI and IV from
    its key's latest frame (``window`` holds listings with ``key``, ``kind`` CE or PE and
    ``strike`` in paise). A frame older than ``STALE_MS`` at ``at`` is left out; after the F&O
    close (``closed_at``) the frames are read as they stood at the close (``fresh``)."""
    rows: dict[int, dict[str, Any]] = {}
    for listing in window:
        if listing.kind not in ("CE", "PE") or listing.strike is None:
            continue
        frame = frames.get(listing.key)
        if not fresh(frame, at, closed_at):
            continue
        side = "ce" if listing.kind == "CE" else "pe"
        row = rows.setdefault(listing.strike, {})
        oi, iv, ltp = frame.get("oi"), frame.get("iv"), paise(frame.get("ltp"))
        row[f"{side}_oi"] = int(oi) if oi else None  # 0 is "not sent" on the feed
        row[f"{side}_iv"] = float(iv) if iv and math.isfinite(iv) and iv > 0 else None
        row[f"{side}_ltp"] = ltp if ltp and ltp > 0 else None
        row[f"{side}_greeks"] = greeks_of(frame, listing.kind)
    if not rows:
        return Why(NO_DATA, ("option price",))
    strikes = tuple(options.Strike(k, **v) for k, v in sorted(rows.items()))
    return options.Chain(underlying, spot, strikes)


def near_change(
    windows: Mapping[str, Iterable[Any]],
    spots: Callable[[str], int | None],
    moments: Callable[[str, tuple], Any],
) -> Callable[[str, Any], Any]:
    """``options.View.near`` for one run: how far one side's open interest moved over a stretch of
    today on the ATM strike and some strikes each side (M9.9). ``moments(key, window)`` is a key's
    (then, now) or why it is not known. The ATM is placed among every strike of the window, so a
    strike whose figure is missing is never stepped over; each answer is worked out once a run."""
    kept: dict[tuple, Any] = {}

    def read(name: str, opt: Any) -> Any:
        asked = (name, opt.what, opt.side, opt.strikes, opt.window)
        if asked not in kept:
            kept[asked] = work(name, opt)
        return kept[asked]

    def work(name: str, opt: Any) -> Any:
        keys = {
            row.strike: row.key
            for row in windows.get(name, ())
            if row.kind == opt.side and row.strike is not None
        }
        strikes = options.near_money(sorted(keys), spots(name), opt.strikes)
        if isinstance(strikes, Why):
            return strikes
        return options.summed_change(
            [oi_pair(moments(keys[strike], opt.window)) for strike in strikes], opt.what
        )

    return read


def oi_pair(found: Any) -> tuple[int, int] | Why:
    """The open interest of a (then, now) pair of moments, or why it is not known."""
    if isinstance(found, Why):
        return found
    then, now = found
    return Why(NO_DATA, ("oi",)) if min(then.oi, now.oi) < 0 else (then.oi, now.oi)


class IvMarks:
    """Each followed underlying's ATM IV at every minute close, today only."""

    def __init__(self) -> None:
        self._marks: dict[str, dict[int, float]] = {}
        self._minute = 0

    def due(self, now: int) -> int | None:
        """The minute close to mark now, once a minute (None: already marked)."""
        close = now - now % 60_000
        if close <= self._minute:
            return None
        self._minute = close
        return close

    def mark(self, underlying: str, at: int, iv: float) -> None:
        kept = self._marks.setdefault(underlying, {})
        kept[at] = iv
        while len(kept) > IV_MARKS_MAX:
            kept.pop(min(kept))

    def at(self, underlying: str, close: int) -> float | None:
        return self._marks.get(underlying, {}).get(close)

    def clear(self) -> None:
        self._marks, self._minute = {}, 0


def spot_of(index_keys: Mapping[str, str], frames: Mapping[str, Mapping[str, Any]], name: str):
    frame = frames.get(index_keys.get(name, ""))
    return paise(frame.get("ltp")) if frame else None


def mark_minute(
    marks: IvMarks,
    now: int,
    windows: Mapping[str, Sequence[Any]],
    index_keys: Mapping[str, str],
    frames: Mapping[str, Mapping[str, Any]],
) -> None:
    """At the first moment after a minute close: each followed underlying's ATM IV then."""
    close = marks.due(now)
    if close is None:
        return
    for name, window in windows.items():
        chain = chain_of(name, window, frames, spot_of(index_keys, frames, name), now)
        iv = options.atm_iv(chain) if isinstance(chain, options.Chain) else chain
        if not isinstance(iv, Why):
            marks.mark(name, close, iv)


def view(
    windows: Mapping[str, Sequence[Any]],
    index_keys: Mapping[str, str],
    frames: Mapping[str, Mapping[str, Any]],
    *,
    at: int,
    boundary: int,
    marks: IvMarks,
    iv_history: Mapping[str, Sequence[float]] | None = None,
    iv_before: Mapping[str, float] | None = None,
    vix_history: Sequence[float] = (),
    monthlies: Mapping[str, Sequence[Any]] | None = None,
    fo_close: int | None = None,
    index_close: int | None = None,
    moments: Callable[[str, tuple], Any] | None = None,
) -> options.View:
    """What a run reads about options: each followed chain now, its ATM IV at the close of the
    candle before (minute candles from the marks, the day's from ``iv_before``), the stored days,
    each underlying's followed monthly legs (``monthlies``, for the ranks) and India VIX's value
    when it is fresh. ``fo_close`` and ``index_close`` are the ends of the day's F&O and index
    sessions: a run made after them reads the chains and India VIX as they stood at the close.
    ``moments`` reads what a key stood at the two ends of a stretch of today (``near_change``)."""
    chains: dict[str, options.Chain | Why] = {}
    ago: dict[tuple, float] = {}
    for name, window in windows.items():
        spot = spot_of(index_keys, frames, name)
        chains[name] = chain_of(name, window, frames, spot, at, fo_close)
        for tf in MINUTE_TFS:
            found = marks.at(name, boundary - tf * 60_000)
            if found is not None:
                ago[(name, tf)] = found
        if iv_before and iv_before.get(name) is not None:
            ago[(name, "D")] = iv_before[name]
    vix_frame = frames.get(index_keys.get(VIX, ""))
    vix_now = None
    if fresh(vix_frame, at, index_close) and vix_frame.get("ltp"):
        vix_now = float(vix_frame["ltp"])
    monthly = {
        name: chain_of(name, legs, frames, spot_of(index_keys, frames, name), at, fo_close)
        for name, legs in (monthlies or {}).items()
    }
    near = None
    if moments is not None:
        near = near_change(windows, lambda name: spot_of(index_keys, frames, name), moments)
    return options.View(
        chains, dict(iv_history or {}), ago, vix_now, tuple(vix_history), monthly=monthly, near=near
    )


def closes_of(sessions: Mapping[str, Any]) -> dict[str, int | None]:
    """The ends of the day's F&O and index sessions, for a run made after them (chains.view)."""
    fo, index = sessions.get("NSE_FO"), sessions.get("NSE_INDEX")
    return {
        "fo_close": fo.end if fo is not None else None,
        "index_close": index.end if index is not None else None,
    }


def bench(
    index_keys: Mapping[str, str], read: Callable[[str, Any], Series | None]
) -> Callable[[str, Any], Series | None]:
    """``Context.bench``: relative strength's index setting to that index's candles."""

    def candles(name: str, tf) -> Series | None:
        key = index_keys.get(RS_INDEX.get(name, ""))
        return read(key, tf) if key is not None else None

    return candles


__all__ = [
    "BENCH",
    "IvMarks",
    "MONTHLY",
    "RANKED",
    "RS_INDEX",
    "STALE_MS",
    "VIX",
    "bench",
    "chain_of",
    "closes_of",
    "greeks_of",
    "mark_minute",
    "needs",
    "operands",
    "row_greeks",
    "selves",
    "side_of",
    "underlying_of",
    "uni_key",
    "view",
    "with_needs",
]
