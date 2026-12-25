"""A checked screen in words (M17.3, A3): "RSI 14 on 15-min candles crosses above 60".

Every name comes from the screener's own catalog, so a screen reads here as its page shows it.
Pure. It takes the stored form (``sudarshan.screener.spec.check``); a part it does not know is
left as the screener names it, never guessed.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudarshan.screener import catalog as cat

_MATH = {"add": "plus", "sub": "minus", "mul": "times", "div": "divided by"}
_GROUPS = {"all": "all of", "any": "any of", "none": "none of"}
_STATES = {
    "nr7": "the narrowest of 7 candles", "none": "none", "doji": "a doji", "hammer": "a hammer",
    "inside_bar": "an inside bar", "shooting_star": "a shooting star",
}  # fmt: skip


def _state(name: object) -> str:
    text = str(name or "")
    return _STATES.get(text) or text.replace("buildup", "build-up").replace("_", " ")


def _candles(operand: Mapping[str, Any]) -> str:
    """``on 15-min candles, 2 candles ago``."""
    tf, at = operand.get("tf"), operand.get("at")
    text = f" on {cat.candles_of(tf)}" if tf in cat.TF_WORDS else ""
    if isinstance(at, Mapping) and at.get("ago"):
        text += f", {at['ago']} candle{'' if at['ago'] == 1 else 's'} ago"
    elif at == "first_today":
        text += ", today's first candle"
    elif at == "last_prev_day":
        text += ", yesterday's last candle"
    return text


def operand(value: Mapping[str, Any] | None) -> str:
    """What one side of a condition reads."""
    if not isinstance(value, Mapping):
        return ""
    if "num" in value:
        return str(value["num"])
    if "field" in value:
        spec = cat.FIELDS.get(value["field"])
        return (spec.words if spec else str(value["field"])) + _candles(value)
    if "ind" in value:
        spec = cat.IND.get(value["ind"])
        if spec is None:
            return str(value["ind"])
        settings = " ".join(str(v) for v in (value.get("p") or {}).values() if v != "close")
        out = value.get("out")
        line = f" ({str(out).replace('_', ' ')})" if out not in (None, spec.default_out) else ""
        return f"{spec.label} {settings}".strip() + line + _candles(value)
    if "oi" in value:
        what = "OI build-up" if value["oi"] == "buildup" else _plain(value["oi"], "OI change")
        return f"{what} {_window(value)}"
    if "opt" in value:
        return _option(value)
    if "event" in value:
        spec = cat.EVENTS.get(value["event"])
        kind = value.get("kind")
        return (spec.words if spec else _plain(value["event"])) + (
            f" ({kind})" if kind not in (None, "any") else ""
        )
    if "math" in value:
        first, second = (*(value.get("args") or ()), None, None)[:2]
        return f"({operand(first)} {_MATH.get(value['math'], '')} {operand(second)})"
    # a kind a later screener adds: its own words when its catalog has a table for it
    kind, name = next(iter(value.items()), ("", ""))
    spec = getattr(cat, str(kind).upper(), {})
    words = getattr(spec.get(name), "words", None) if isinstance(spec, Mapping) else None
    return words or _plain(name)


def _plain(name: object, words: str = "") -> str:
    """A catalog name with no table of words: ``oi_change_pct`` as ``OI change %``."""
    text = str(name or "")
    if words:
        return f"{words} %" if text.endswith("_pct") else words
    return text.replace("_pct", " %").replace("_", " ")


def _window(value: Mapping[str, Any]) -> str:
    """What an open interest change is measured over."""
    window = value.get("window") or {}
    kind, n = window.get("kind"), window.get("n")
    if kind == "candles":
        return f"over {n} candles{_candles(value)}"
    return {"open": "since the open", "minutes": f"over the last {n} minutes"}.get(
        str(kind), "over the day"
    )


def _option(value: Mapping[str, Any]) -> str:
    """``PCR of NIFTY``, ``ATM delta of BANKNIFTY, the put``."""
    spec, under = cat.OPT.get(value["opt"]), value.get("underlying")
    text = spec.words if spec else _plain(value["opt"])
    if under is not None:
        text += " of its own underlying" if under == "self" else f" of {under}"
    if value.get("side"):
        text += ", the call" if value["side"] == "CE" else ", the put"
    if value.get("strikes"):
        text += f" and {value['strikes']} strikes each side"
    if value.get("window"):
        text += f", {_window(value)}"
    return text + _candles(value)


def clause(value: Mapping[str, Any]) -> str:
    """One condition: ``Volume on 15-min candles is above Highest 20 volume``."""
    op, args = value.get("op"), value.get("args") or {}
    spec = cat.OPS.get(op) if isinstance(op, str) else None
    left, words = operand(value.get("left")), (spec.words.lower() if spec else str(op))
    if op == "between":
        said = f"{left} is between {args.get('low')} and {args.get('high')}"
    elif op == "within_pct":
        said = f"{left} is within {args.get('pct')}% of {operand(value.get('right'))}"
    elif op in ("rising", "falling"):
        said = f"{left} {words} {args.get('n')} candles"
    elif op == "is":
        said = f"{left} is {_state(args.get('name'))}"
    else:
        said = f"{left} {words} {operand(value.get('right'))}"
    return said if value.get("on", True) else f"{said} (switched off)"


def conditions(where: Mapping[str, Any] | None, depth: int = 0) -> str:
    """The whole of a screen's conditions as one sentence, groups in brackets."""
    if not isinstance(where, Mapping):
        return ""
    if "left" in where:
        return clause(where)
    if "not" in where:
        return f"not ({conditions(where['not'], depth + 1)})"
    for kind, words in _GROUPS.items():
        if kind in where:
            parts = [conditions(item, depth + 1) for item in where[kind]]
            if len(parts) == 1 and kind != "none":
                return parts[0]
            joined = "; ".join(parts)
            return f"{words}: {joined}" if depth == 0 else f"{words} ({joined})"
    return ""
