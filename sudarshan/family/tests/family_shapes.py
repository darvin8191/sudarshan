"""Reads an answer against the contract, closed-world: every field a record names is there with its
type, and nothing else is. A field a publisher or the service adds by itself, or lets through from
the row it read, fails here by name; this is how the parts' tests hold "named fields only" on both
sides of the mask."""

from __future__ import annotations

from typing import Any

from sudarshan.family import contract as c


def problems(value: Any, typ: str, where: str = "answer") -> list[str]:
    """What of ``value`` is not the contract type ``typ``, each named by its path."""
    typ = typ.strip()
    if typ.endswith("|null"):
        return [] if value is None else problems(value, typ[:-5], where)
    if typ.endswith("[]"):
        if not isinstance(value, list):
            return [f"{where} is not a list"]
        return [
            p for n, item in enumerate(value) for p in problems(item, typ[:-2], f"{where}[{n}]")
        ]
    if typ in c.RECORDS:
        if not isinstance(value, dict):
            return [f"{where} is not a {typ}"]
        fields = {f.name: f for f in c.record(typ)}
        out = [f"{where}.{name} is not a field of {typ}" for name in value if name not in fields]
        for name, field in fields.items():
            if name in value:
                out += problems(value[name], field.type, f"{where}.{name}")
            elif not field.optional:
                out.append(f"{where}.{name} is missing")
        return out
    if typ in c.ENUMS:
        return [] if value in c.ENUMS[typ] else [f"{where} is not one of {typ}: {value!r}"]
    if typ == "json":
        return []
    ok = {
        "string": lambda v: isinstance(v, str),
        "bool": lambda v: isinstance(v, bool),
        "int": lambda v: type(v) is int,
        "number": lambda v: type(v) in (int, float),
    }[typ](value)
    return [] if ok else [f"{where} is not a {typ}: {value!r}"]


def assert_shape(value: Any, typ: str) -> None:
    found = problems(value, typ)
    assert not found, "\n".join(found)


def names_in(value: Any) -> set[str]:
    """Every field name in an answer, at any depth."""
    if isinstance(value, dict):
        return set(value).union(*(names_in(v) for v in value.values()))
    if isinstance(value, list | tuple):
        return set().union(*(names_in(v) for v in value))
    return set()
