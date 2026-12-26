"""The route that takes the owner's file of a NIFTY list (M9.2 D4): the bridge reads it itself, so
only symbols go on to the service, and a file that is too large or something else stops there."""

from __future__ import annotations

import io
import json

import pytest
from test_screener_bridge import (  # noqa: F401  (fixtures among them)
    JSON,
    PREFIX,
    as_owner,
    bridge,
    calls,
    error_of,
    service,
)  # fmt: skip
from test_screener_list_file import file_of

from sudarshan.screener import contract, listfile

CHECK = f"{PREFIX}/lists/check"


def post(client, data, headers, list_id="NIFTY100", **kwargs):
    sent = {**JSON, "Content-Type": "application/octet-stream", **headers}
    return client.post(f"{CHECK}?list={list_id}", data=data, headers=sent, **kwargs)


def test_only_the_symbols_of_the_file_reach_the_service(bridge, service, calls):  # noqa: F811
    data = file_of(100, 'Secret Name,x,"=cmd()",EQ,y')
    response = post(bridge, data, as_owner(bridge))
    assert response.status_code == 200
    ((op, args),) = calls.calls
    assert op == "list_check" and args == {
        "list": "NIFTY100", "symbols": [f"SHARE{n:03d}" for n in range(100)],
        "bad_lines": [102], "bad": 1, "repeated": 0,
    }  # fmt: skip
    assert not any(word in json.dumps(args) for word in ("Secret", "cmd", "Invented", "INE00"))


def test_the_kind_the_phone_names_the_file_does_not_matter(bridge, service, calls):  # noqa: F811
    headers = as_owner(bridge)
    for kind in ("text/csv", "application/vnd.ms-excel", "application/json", ""):
        assert post(bridge, file_of(100), {**headers, "Content-Type": kind}).status_code == 200, (
            kind
        )
    assert len(calls.calls) == 4


@pytest.mark.parametrize("data,words", [
    (b"x" * (listfile.MAX_BYTES + 1), listfile.TOO_BIG), (b"", listfile.EMPTY),
    (b"PK\x03\x04zip", listfile.WORKBOOK), (b"<html></html>", listfile.WEB_PAGE),
    (b"\xff\xfe\x00", listfile.NOT_TEXT), (b"a,b\n" * 9, listfile.NO_COLUMN),
])  # fmt: skip
def test_a_file_that_cannot_be_used_stops_at_the_bridge(bridge, service, calls, data, words):  # noqa: F811
    response = post(bridge, data, as_owner(bridge))
    assert response.status_code == 400 and calls.calls == []
    assert error_of(response) == {"code": "bad_request", "message": words}


def test_a_length_that_is_not_told_or_not_true_takes_no_more_than_200_kb(bridge, service, calls):  # noqa: F811
    headers = as_owner(bridge)
    stream = io.BytesIO(b"x" * (listfile.MAX_BYTES * 3))
    answer = post(bridge, None, headers, input_stream=stream,
                  environ_overrides={"wsgi.input_terminated": True})  # fmt: skip
    assert answer.status_code == 400 and calls.calls == []
    assert error_of(answer)["message"] == listfile.TOO_BIG
    assert stream.tell() <= listfile.MAX_BYTES + 64 * 1024


def test_the_file_needs_the_csrf_token_and_the_list_a_name(bridge, service, calls):  # noqa: F811
    headers = as_owner(bridge)
    assert post(bridge, file_of(100), {}).status_code == 400
    for wrong in ("", "NIFTY50", "../x", "NIFTY500"):
        assert post(bridge, file_of(100), headers, wrong).status_code == 400
    assert calls.calls == []


def test_the_answer_kept_goes_through_the_ordinary_route(bridge, service, calls):  # noqa: F811
    body = {"list": "NIFTY500", "symbols": [f"S{n}" for n in range(504)], "as_of": "2026-12-20"}
    assert bridge.post(f"{PREFIX}/lists", json=body, headers=as_owner(bridge)).status_code == 200
    assert calls.calls == [("list_keep", body)]
    assert len(json.dumps(body)) < contract.API_MAX_BYTES // 4
