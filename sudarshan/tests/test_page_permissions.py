"""What SUDARSHAN's pages ask a browser for is not shut by the header that comes with them (E92).

Upstream's Permissions-Policy shuts the screen lock and the share sheet for the whole site, over every
setting of the phone. So the phone chart's "Keep screen on" always said that the phone would not, and
Share on a family invite did nothing. The page tests run without this header and could not see it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import csp

PAGES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "sudarshan"
#: What a page writes to ask for each thing the header names.
ASKS = {
    "camera": r"getUserMedia\(|mediaDevices",
    "microphone": r"getUserMedia\(|mediaDevices",
    "geolocation": r"navigator\.geolocation",
    "payment": r"\bPaymentRequest\b",
    "usb": r"navigator\.usb\b",
    "screen-wake-lock": r"\bwakeLock\b",
    "web-share": r"navigator\.share\b",
}


@pytest.fixture
def sent(monkeypatch) -> dict[str, str]:
    """The header as the app sends it when the owner has set none of his own, voice off."""
    monkeypatch.delenv("PERMISSIONS_POLICY", raising=False)
    monkeypatch.setattr(csp, "_voice_surface_enabled", lambda: False)
    policy = csp.get_security_headers()["Permissions-Policy"]
    return dict(part.strip().split("=", 1) for part in policy.split(","))


def test_the_pages_may_ask_for_what_they_use_and_for_nothing_else(sent):
    assert set(sent) == set(ASKS), "name the new part here, with what a page writes to ask for it"
    pages = [
        path.read_text(encoding="utf-8")
        for path in PAGES.rglob("*.ts*")
        if ".test." not in path.name
    ]
    assert len(pages) > 300
    used = {name for name, asks in ASKS.items() if any(re.search(asks, page) for page in pages)}
    assert used == {"screen-wake-lock", "web-share"}
    assert sent == {name: "(self)" if name in used else "()" for name in ASKS}


def test_a_policy_of_his_own_is_sent_as_it_is(monkeypatch):
    monkeypatch.setenv("PERMISSIONS_POLICY", "camera=()")
    assert csp.get_security_headers()["Permissions-Policy"] == "camera=()"
