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

import contextvars
import functools
import inspect
import json
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime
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
TOO_LONG = "That answer is too long for a chat. Ask for a shorter period or fewer names."


class _Made(NamedTuple):
    title: str
    run: Callable[..., str]


_MADE: dict[str, _Made] = {}


def now_ms() -> int:
    return int(time.time() * 1000)


def today() -> date:
    """Today in India."""
    return datetime.fromtimestamp(now_ms() / 1000, fmt.IST).date()


#: Whether the members' names were all known when the tool now running was called. Set by the
#: tool's own wrapper for the length of its call (a greenlet and a thread each have their own).
_names_whole: contextvars.ContextVar[bool] = contextvars.ContextVar("names_whole", default=False)


def names_whole() -> bool:
    """Whether every book of members' names had answered when this tool was called. While one
    has not, a name the owner chose for something may be a member's that nothing here can take
    out, so a tool says such a thing without its name. False outside a tool: a doubt hides."""
    return _names_whole.get()


def _answered(fn: Callable[..., dict]) -> Callable[..., str]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> str:
        inspect.signature(fn).bind(*args, **kwargs)  # a wrong argument name is the caller's: said
        names = scrub.member_names()
        told = _names_whole.set(names.whole)
        try:
            said = fn(*args, **kwargs)
            text = answer.text(said if names.whole else answer.without_own_words(said))
        except NotNow as exc:
            text = answer.text(answer.not_now(exc.words, now_ms=now_ms()))
        except Exception:
            logger.exception(f"The assistant's {fn.__name__} could not answer")
            text = answer.text(answer.not_now(COULD_NOT, now_ms=now_ms()))
        finally:
            _names_whole.reset(told)
        return scrub.clean(text, names=names.known)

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
    # importing an area's module is what marks its tools
    from . import (  # noqa: F401
        alerts,
        drafts,
        journal,
        portfolio,
        risk,
        screener,
        server,
        trinetra,
    )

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


def _written(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _tables(value: Any, path: tuple = ()) -> list[tuple[int, tuple]]:
    """Every list in an answer with how long it is written out, and the way to it."""
    if isinstance(value, list):
        return [(len(_written(value)), path)]
    if isinstance(value, dict):
        return [found for name, inner in value.items() for found in _tables(inner, (*path, name))]
    return []


def compact(name: str, text: str, limit: int = OPENALGO_MAX_CHARS) -> str:
    """An OpenAlgo answer without spare spaces, its longest table cut to fit with the count left
    out beside it. Text that is not JSON is returned as it is, cut at the limit."""
    try:
        said = json.loads(text)
    except (TypeError, ValueError):
        return text[:limit] if isinstance(text, str) else _written(text)
    whole = _written(said)
    if len(whole) > limit and isinstance(said, list):
        said = {"data": said}
    came: dict[tuple, int] = {}  # each table's rows as they came
    for _ in range(8):  # a few tables at most (calls and puts), each cut once or twice
        if len(whole) <= limit:
            return whole
        size, path = max(_tables(said), default=(0, ()))
        if size < 200:
            break
        holder = said
        for step in path[:-1]:
            holder = holder[step]
        rows = holder[path[-1]]
        total = came.setdefault(path, len(rows))
        room = max(0, size - (len(whole) - limit) - 200)
        keep = min(len(rows) - 1, len(rows) * room // size)
        left = answer.more(total - keep, False, ASK_FOR_LESS)
        newest = name in NEWEST_LAST
        holder[path[-1]] = rows[len(rows) - keep :] if newest else rows[:keep]
        holder[f"{path[-1]}_more"] = f"{left} These are the newest." if newest else left
        whole = _written(said)
    return whole if len(whole) <= limit else _written({"available": False, "words": TOO_LONG})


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


def pick(name: object, among: Iterable[Any], names: Callable[[Any], Iterable[str | None]]) -> Any:
    """The one thing of ``among`` the AI app named, by its name or a part of it; None when none
    or several fit."""
    word = " ".join(str(name or "").split()).casefold()
    if not word:
        return None
    called = [(one, [" ".join(n.split()).casefold() for n in names(one) if n]) for one in among]
    for fits in (lambda said: word in said, lambda said: any(word in n for n in said)):
        hits = [one for one, said in called if fits(said)]
        if len(hits) == 1:
            return hits[0]
    return None


def number(value: object, what: str, *, low: int = 1, high: int = 2**53 - 1) -> int:
    """A whole number, sent as one or as its digits (``482``, ``"482"``, ``"#482"``)."""
    text = str(value if value is not None else "").strip().lstrip("#")
    if isinstance(value, bool) or not text.isdecimal() or not low <= int(text) <= high:
        top = f" to {fmt.quantity(high)}" if high < 2**53 - 1 else " up"
        raise NotNow(f"{what} is a whole number from {fmt.quantity(low)}{top}.")
    return int(text)
