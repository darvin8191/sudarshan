"""SUDARSHAN's own tools for the assistant, and the gate every tool's answer leaves by (M17.3).

A tool is a function named in ``policy.TOOLS`` that returns an ``answer.reading``. ``tool`` marks
it, ``register`` puts it on the MCP server (``mcp/mcpserver.py``, one marked line, on the remote
server only) with OpenAlgo's own decorator, so it carries the read-only hint an AI app shows and
the envelope that says its text is data, not instructions.

Each tool runs through ``_answered``: a ``NotNow`` (a service switched off, a trade that is not
there, a word it could not read) is an answer with one sentence; anything unforeseen is logged
with its cause and said as "could not be read", never as an error text. What it returns is fitted
to a chat (``answer.text``) and every secret, address and family member's name is taken out
(``scrub.clean``).

``guarded`` is the same net under OpenAlgo's own read tools (``utils/mcp_tool_registry.py``): their
answers are rewritten without spare spaces, long tables are cut with "and N more", and the same
secrets are taken out.
"""

from __future__ import annotations

import functools
import inspect
import json
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from utils.logging import get_logger

from . import answer, fmt, scrub
from .answer import NotNow

logger = get_logger(__name__)

COULD_NOT = "SUDARSHAN could not read that just now. Try again in a minute."
#: OpenAlgo's own tables (candles, a chain) may be longer than an answer of SUDARSHAN's.
OPENALGO_MAX_CHARS = 24_000
#: OpenAlgo's tables whose newest rows are last: those are the ones kept.
NEWEST_LAST = frozenset({"get_historical_data"})
ASK_FOR_LESS = "Ask for a shorter period or fewer names to see them."


class _Made(NamedTuple):
    title: str
    run: Callable[..., str]


_MADE: dict[str, _Made] = {}


def now_ms() -> int:
    return int(time.time() * 1000)


def _answered(fn: Callable[..., dict]) -> Callable[..., str]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> str:
        inspect.signature(fn).bind(*args, **kwargs)  # a wrong argument name is the caller's: said
        try:
            said = answer.text(fn(*args, **kwargs))
        except NotNow as exc:
            said = answer.text(answer.not_now(exc.words, now_ms=now_ms()))
        except Exception:
            logger.exception(f"The assistant's {fn.__name__} could not answer")
            said = answer.text(answer.not_now(COULD_NOT, now_ms=now_ms()))
        return scrub.clean(said, names=scrub.member_names())

    # FastMCP reads the signature to describe the tool: the text leaves here, not the dict
    run.__signature__ = inspect.signature(fn, eval_str=True).replace(return_annotation=str)
    run.__annotations__ = {
        **{name: word.annotation for name, word in run.__signature__.parameters.items()},
        "return": str,
    }
    return run


def tool(title: str) -> Callable[[Callable[..., dict]], Callable[..., str]]:
    """Mark a function as one of SUDARSHAN's tools. ``title`` is what an AI app shows for it."""

    def mark(fn: Callable[..., dict]) -> Callable[..., str]:
        run = _answered(fn)
        _MADE[fn.__name__] = _Made(title, run)
        return run

    return mark


def made() -> dict[str, _Made]:
    """Every tool of SUDARSHAN's, by name."""
    from . import journal  # noqa: F401 -- importing a module is what marks its tools

    return dict(_MADE)


def register(openalgo_tool: Callable[..., Any]) -> dict[str, Callable[..., str]]:
    """Register each tool with OpenAlgo's decorator; name -> function, for the MCP module to hold
    (OpenAlgo's transport finds a tool's function there)."""
    return {
        name: openalgo_tool("account", title=one.title, risk="external_text", open_world=False)(
            one.run
        )
        for name, one in made().items()
    }


# -- OpenAlgo's own read tools ---------------------------------------------------------------------


def _tables(value: Any, path: tuple = ()) -> list[tuple[int, tuple]]:
    """Every list in an answer with how long it is written out, and the way to it."""
    found = []
    if isinstance(value, list):
        found.append((len(json.dumps(value, default=str)), path))
    if isinstance(value, dict):
        for name, inner in value.items():
            found += _tables(inner, (*path, name))
    return found


def compact(name: str, text: str, limit: int = OPENALGO_MAX_CHARS) -> str:
    """An OpenAlgo answer without spare spaces, its longest table cut to fit with the count left
    out beside it. Text that is not JSON is returned as it is, cut at the limit."""
    try:
        said = json.loads(text)
    except (TypeError, ValueError):
        return text[:limit] if isinstance(text, str) else json.dumps(text, default=str)
    whole = json.dumps(said, ensure_ascii=False, separators=(",", ":"))
    for _ in range(4):  # a few tables at most (calls and puts)
        if len(whole) <= limit:
            break
        tables = sorted(_tables(said), key=lambda table: table[0], reverse=True)
        if not tables or tables[0][0] < 200:
            break
        size, path = tables[0]
        holder = said
        for step in path[:-1]:
            holder = holder[step]
        rows = holder[path[-1]] if path else said
        room = max(0, size - (len(whole) - limit) - 200)
        keep = min(len(rows) - 1, len(rows) * room // size)
        left = answer.more(len(rows) - keep, False, ASK_FOR_LESS)
        if name in NEWEST_LAST:
            cut, left = rows[len(rows) - keep :], f"{left} These are the newest."
        else:
            cut = rows[:keep]
        if not path:
            said = {"data": cut, "more": left}
        else:
            holder[path[-1]] = cut
            if isinstance(holder, dict):
                holder[f"{path[-1]}_more"] = left
        whole = json.dumps(said, ensure_ascii=False, separators=(",", ":"))
    return whole


def guarded(name: str, fn: Callable[..., str]) -> Callable[..., str]:
    """``fn`` with its answer compacted and cleaned on the way out. SUDARSHAN's own tools have
    done both already; the net is the same for every one."""

    def run(**arguments: Any) -> str:
        return scrub.clean(compact(name, fn(**arguments)))

    return run


# -- reading what an AI app sends ------------------------------------------------------------------


def one_of(value: object, allowed: dict[str, Any], what: str) -> Any:
    """One of a few words, whatever its case; else a sentence naming them."""
    word = str(value if value is not None else "").strip().lower()
    if word in allowed:
        return allowed[word]
    raise NotNow(f"{what} is one of: {', '.join(allowed)}.")


def number(value: object, what: str, *, low: int = 1, high: int = 2**53 - 1) -> int:
    """A whole number, sent as one or as its digits (``482``, ``"482"``, ``"#482"``)."""
    text = str(value if value is not None else "").strip().lstrip("#")
    if isinstance(value, bool) or not text.isdecimal() or not low <= int(text) <= high:
        top = f" to {fmt.quantity(high)}" if high < 2**53 - 1 else " up"
        raise NotNow(f"{what} is a whole number from {fmt.quantity(low)}{top}.")
    return int(text)
