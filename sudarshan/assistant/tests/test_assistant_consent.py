"""The consent page (M17.9, S3b): what it says, who may open it, and what the sign-in it gives can
reach, on the real app (``locks_probe.consent_on_the_real_app``)."""

from __future__ import annotations

import ast
import html
import re
from pathlib import Path

import pytest

from sudarshan.assistant import consent, policy
from sudarshan.assistant.tests import locks_probe

REPO = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.timeout(300)


def _openalgos_page() -> str:
    source = (REPO / "blueprints" / "mcp_oauth.py").read_text(encoding="utf-8")
    for node in ast.parse(source).body:
        if (
            isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", None) == "_CONSENT_TEMPLATE"
            and isinstance(node.value, ast.Constant)
        ):
            return node.value.value
    raise AssertionError("OpenAlgo's consent page moved: compare the two forms again")


def _form(page: str) -> dict:
    form = page[page.index("<form") : page.index("</form>")]
    return {
        "action": re.search(r'method="POST" action="([^"]+)"', form)[1],
        "hidden": sorted(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', form)),
        "typed": sorted(re.findall(r'<input type="text"[^>]*?name="(\w+)"', form, re.S)),
        "choices": sorted(re.findall(r'name="decision" value="(\w+)"', form)),
    }


def test_the_form_under_the_words_is_openalgos_own():
    """A field OpenAlgo's page gains is a field its route needs: the two are compared whole."""
    ours, theirs = _form(consent.TEMPLATE), _form(_openalgos_page())
    assert ours == theirs
    assert theirs["choices"] == ["approve", "deny"] and len(theirs["hidden"]) == 7


def test_the_page_keeps_to_the_products_look():
    page = consent.TEMPLATE
    assert "सुदर्शन SUDARSHAN" in page and "color-scheme: only light" in page
    assert "min-height: 52px" in page, "a touch target of at least 48 dp"
    assert "<script" not in page and "http" not in page.split("</style>")[1]
    assert "dark" not in page.lower()


@pytest.mark.parametrize(
    ("address", "said"),
    [
        ("https://claude.ai/api/mcp/auth_callback", "claude.ai"),
        ("http://localhost:3334/cb", "a program on the device you are using"),
        ("http://127.0.0.1/cb", "a program on the device you are using"),
        ("", "an address it did not name"),
        ("https://[broken", "an address it did not name"),
    ],
)
def test_where_the_sign_in_goes_is_said_by_its_host(address, said):
    assert consent.goes_to(address) == said


def test_the_owner_reads_what_the_app_will_see_and_what_it_never_can(starts):
    seen = starts["locked"]["consent"]["owner"]
    assert seen["status"] == 200
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", seen["body"])))
    for words in (*policy.AREAS.values(), *consent.CANNOT, consent.ENDS, "claude.example.invalid"):
        assert words in text, words
    assert "Claude <b>bold</b>" in text, "the app's own name is text, never markup"
    assert "Send alerts" not in text and "read:account" not in text
    assert "form-action 'self' https://claude.example.invalid" in seen["csp"]


def test_nobody_but_the_owner_gets_the_page(starts):
    seen = starts["locked"]["consent"]
    assert seen["other"]["status"] == 403 and consent.OWNER_ONLY in seen["other"]["body"]
    assert "<form" not in seen["other"]["body"]
    for caller in ("nobody", "family"):
        assert seen[caller]["status"] == 302 and "/auth/login" in seen[caller]["to"], caller


def test_the_write_scope_is_refused_wherever_it_is_asked_for(starts):
    seen = starts["locked"]["consent"]
    assert seen["offered"] == ["read:market", "read:account"]
    assert seen["write"]["status"] == 302 and "error=invalid_scope" in seen["write"]["to"]
    assert seen["write"]["to"].startswith(locks_probe.GOES_TO)
    assert seen["registers"] == {
        "read:market": [201, None],
        "write:orders": [400, "invalid_scope"],
    }


def test_the_sign_in_it_gives_lists_and_runs_only_the_list(starts):
    seen = starts["locked"]["consent"]
    assert seen["allowed"] == [302, locks_probe.GOES_TO, True]
    assert seen["granted"] == [200, "read:market read:account"]
    assert sorted(seen["listed"]) == sorted(tool.name for tool in policy.TOOLS)
    for name, hints in seen["listed"].items():
        assert hints["readOnlyHint"] is True and hints["destructiveHint"] is False, name
    for name, error in seen["refused"].items():
        assert error == {"code": -32601, "message": f"Unknown tool: {name}"}, name


def test_the_connector_introduces_itself_as_sudarshan(starts):
    hello = starts["locked"]["consent"]["hello"]
    assert hello["serverInfo"]["name"] == "SUDARSHAN"
    assert hello["instructions"] == policy.INSTRUCTIONS
    assert hello["capabilities"] == {"tools": {"listChanged": False}} and hello["protocolVersion"]
