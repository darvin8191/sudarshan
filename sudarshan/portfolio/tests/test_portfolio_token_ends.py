"""When the Analytics Token ends, as the token itself says it (E96, v0.31.2).

Upstox makes the token valid for a year and the server said nothing before the day it was
refused. ``probe.ends_of`` reads the one number out of the token file; ``/health`` publishes it
beside the token check, and nothing else of the token. Every token here is made up."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from sudarshan.portfolio import config, probe
from sudarshan.portfolio.service import Service

#: 17 Aug 2027 at 10:00 in India (04:30 UTC), and 16 Aug 2028 at 10:00 there.
ENDS, LATER = 1_818_477_000, 1_850_013_000


def part(value: Any) -> str:
    """One part of a made-up token: the JSON of ``value``, as such a token writes it."""
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def token(claims: Any) -> str:
    return ".".join([part({"typ": "JWT", "alg": "HS256"}), part(claims), "made-up-signature"])


def kept(tmp_path: Path, text: str, name: str = "token") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_the_last_instant_is_the_one_the_token_carries(tmp_path: Path) -> None:
    claims = {"sub": "ABC123", "iat": ENDS - 365 * 86_400, "iss": "made-up", "exp": ENDS}
    assert probe.ends_of(kept(tmp_path, token(claims) + "\n")) == ENDS
    # as a file an editor saved: a byte-order mark before it, spaces and a line after it
    assert probe.ends_of(kept(tmp_path, "\ufeff  " + token(claims) + "  \r\n", "marked")) == ENDS
    # a time with a fraction is that second
    assert probe.ends_of(kept(tmp_path, token({"exp": ENDS + 0.75}), "fraction")) == ENDS


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("empty", ""),
        ("plain", "synthetic-token-0123456789abcdef"),
        ("two_parts", f"{part({})}.{part({'exp': ENDS})}"),
        ("four_parts", f"{token({'exp': ENDS})}.more"),
        ("not_base64", f"{part({})}.!!!!.signature"),
        ("not_json", f"{part({})}.{part(b'not json at all')}.signature"),
        ("not_text", f"{part({})}.{part(bytes([0xFF, 0xFE, 0x00]))}.signature"),
        ("a_list", token([ENDS])),
        ("a_number", token(ENDS)),
        ("no_exp", token({"sub": "ABC123", "iat": ENDS})),
        ("exp_as_text", token({"exp": str(ENDS)})),
        ("exp_true", token({"exp": True})),
        ("exp_none", token({"exp": None})),
        ("exp_zero", token({"exp": 0})),
        ("exp_before_2020", token({"exp": 1_577_836_799})),
        ("exp_in_milliseconds", token({"exp": ENDS * 1000})),
        ("exp_not_finite", f"{part({})}.{part(b'{"exp": Infinity}')}.signature"),
        ("exp_not_a_number", f"{part({})}.{part(b'{"exp": NaN}')}.signature"),
        ("nested_deep", f"{part({})}.{part(b'[' * 5000)}.signature"),
        ("too_long", token({"exp": ENDS, "pad": "x" * 9000})),
    ],
)
def test_a_file_that_carries_no_such_time_says_none_and_never_raises(
    tmp_path: Path, name: str, text: str
) -> None:
    assert probe.ends_of(kept(tmp_path, text, name)) is None


def test_no_file_and_a_folder_say_none(tmp_path: Path) -> None:
    assert probe.ends_of(tmp_path / "missing") is None
    assert probe.ends_of(tmp_path) is None


def test_the_edges_of_the_years_it_believes(tmp_path: Path) -> None:
    assert probe.ends_of(kept(tmp_path, token({"exp": 1_577_836_800}), "first")) == 1_577_836_800
    assert probe.ends_of(kept(tmp_path, token({"exp": 4_102_444_800}), "last")) == 4_102_444_800
    assert probe.ends_of(kept(tmp_path, token({"exp": 4_102_444_801}), "after")) is None


def test_health_says_when_the_token_ends_and_nothing_else_of_it(tmp_path: Path) -> None:
    text = token({"sub": "ABC123", "exp": ENDS})
    path = kept(tmp_path, text + "\n")
    settings = config.Settings(enabled=False, state_dir=tmp_path, token_file=path)
    service = Service(settings, None, jobs={})
    said = service.health()
    assert said["portfolio_state"]["analytics_token"] == {"state": "unknown", "at": None}
    assert said["portfolio_state"]["analytics_token_ends"] == ENDS
    whole = json.dumps(said)
    assert text not in whole and "ABC123" not in whole
    for piece in text.split("."):
        assert piece not in whole


def test_the_day_is_the_files_as_it_is_now(tmp_path: Path) -> None:
    """A token put in place of the old one shows its own day at once, judged or not."""
    path = kept(tmp_path, token({"exp": ENDS}))
    settings = config.Settings(enabled=False, state_dir=tmp_path, token_file=path)
    service = Service(settings, None, jobs={})
    said = lambda: service.health()["portfolio_state"]["analytics_token_ends"]  # noqa: E731
    assert said() == ENDS
    path.write_text(token({"exp": LATER, "pad": "a new one"}), encoding="utf-8")
    assert said() == LATER
    path.write_text("synthetic-token-0123456789abcdef", encoding="utf-8")
    assert said() is None
    path.unlink()
    assert said() is None
