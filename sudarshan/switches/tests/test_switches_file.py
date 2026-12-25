"""D25: the text of a settings file: one line changed, every other byte kept, and the way back exact.

The files are read by two readers with their own rules: systemd (``EnvironmentFile=``, for the ring's
services) and python-dotenv (OpenAlgo's ``.env``). What is written here is read back with both.
"""

from __future__ import annotations

import io

import pytest
from dotenv import dotenv_values

from sudarshan.switches.root import helper
from sudarshan.switches.root.helper import Unusable, put_lines, read_setting, setting_line

KEY = "SUDARSHAN_MARKET_ALERTS"


def changed(data: bytes, to: str = "on") -> tuple[bytes, list[bytes]]:
    return put_lines(data, KEY, [setting_line(data, KEY, to)])


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b"", b"SUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"SUDARSHAN_MARKET_ALERTS='off'\n", b"SUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"SUDARSHAN_MARKET_ALERTS=off", b"SUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"A=1\nSUDARSHAN_MARKET_ALERTS=\"off\"\nB=2\n", b"A=1\nSUDARSHAN_MARKET_ALERTS='on'\nB=2\n"),
        (b"A=1", b"A=1\nSUDARSHAN_MARKET_ALERTS='on'\n"),  # the last line had no line end
        (b"# SUDARSHAN_MARKET_ALERTS=on\n", b"# SUDARSHAN_MARKET_ALERTS=on\nSUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"XSUDARSHAN_MARKET_ALERTS=off\n", b"XSUDARSHAN_MARKET_ALERTS=off\nSUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE=5\n",
         b"SUDARSHAN_MARKET_ALERTS_MAX_ACTIVE=5\nSUDARSHAN_MARKET_ALERTS='on'\n"),
        (b"  export  SUDARSHAN_MARKET_ALERTS = off  # mine\nB=2\n", b"SUDARSHAN_MARKET_ALERTS='on'\nB=2\n"),
        (b"SUDARSHAN_MARKET_ALERTS=off\nA=1\nSUDARSHAN_MARKET_ALERTS=on\n",
         b"SUDARSHAN_MARKET_ALERTS='on'\nA=1\n"),  # set twice: once from now on
        (b"A=1\r\nSUDARSHAN_MARKET_ALERTS=off\r\nB=2\r\n", b"A=1\r\nSUDARSHAN_MARKET_ALERTS='on'\r\nB=2\r\n"),
        (b"A=1\r\nB=2", b"A=1\r\nB=2\r\nSUDARSHAN_MARKET_ALERTS='on'\r\n"),
        (b"A=\xff\xfe raw\n", b"A=\xff\xfe raw\nSUDARSHAN_MARKET_ALERTS='on'\n"),
    ],
)  # fmt: skip
def test_only_the_one_line_changes(before, after):
    new, taken = changed(before)
    assert new == after
    assert read_setting(new, KEY) == "on"
    back, ours = put_lines(new, KEY, taken)  # the way back
    assert read_setting(back, KEY) == read_setting(before, KEY)
    assert ours == [setting_line(before, KEY, "on")]
    others = [
        line for line in before.splitlines() if line and line not in b"".join(taken).splitlines()
    ]
    for text in (new, back):
        assert [line for line in text.splitlines() if line in others] == others


@pytest.mark.parametrize(
    "before",
    [
        b"A=1\nSUDARSHAN_MARKET_ALERTS='off'  # mine\nB=2\n",
        b"A=1\nB=2\n",
        b"\n\n# notes\nSUDARSHAN_MARKET_ALERTS=on\n",
        b"A=1\r\nexport SUDARSHAN_MARKET_ALERTS=on\r\n",
    ],
)
def test_the_way_back_is_byte_for_byte(before):
    new, taken = changed(before, "off")
    assert new != before
    assert put_lines(new, KEY, taken)[0] == before


@pytest.mark.parametrize(
    ("said", "means"),
    [
        (b"", "off"), (b"''", "off"), (b"off", "off"), (b"on", "on"), (b"'on'", "on"), (b'"on"', "on"),
        (b"ON", "on"), (b" true ", "on"), (b"1", "on"), (b"yes", "on"), (b"No", "off"), (b"0", "off"),
        (b"on # why", "on"), (b"'on' # why", "on"), (b"on#why", None), (b"sandbox", None),
        (b"maybe", None), (b"\xff", None),
    ],
)  # fmt: skip
def test_a_value_is_read_as_the_services_read_it(said, means):
    assert read_setting(b"A=1\nSUDARSHAN_MARKET_ALERTS=" + said + b"\n", KEY) == means


def test_a_missing_setting_is_off_and_the_last_line_counts():
    assert (
        read_setting(b"", KEY) == read_setting(b"A=1\n#SUDARSHAN_MARKET_ALERTS=on\n", KEY) == "off"
    )
    twice = b"SUDARSHAN_MARKET_ALERTS=on\nSUDARSHAN_MARKET_ALERTS=off\n"
    assert read_setting(twice, KEY) == "off"
    assert dotenv_values(stream=io.StringIO(twice.decode()))[KEY] == "off"


@pytest.mark.parametrize(
    "data",
    [
        b"SECRET='first line\nSUDARSHAN_MARKET_ALERTS=off\nlast line'\n",  # a line of a value
        b'SECRET="first line\nlast line"\n',
        b"NOTE=carried on \\\nSUDARSHAN_MARKET_ALERTS=off\n",  # systemd joins these two lines
        b"A=1\0\n",
        b"A=1\n" * (helper.MAX_SETTINGS // 4 + 1),
    ],
)
def test_a_file_that_cannot_be_changed_a_line_at_a_time_is_left_alone(data):
    with pytest.raises(Unusable):
        changed(data)
    with pytest.raises(Unusable):
        read_setting(data, KEY)


@pytest.mark.parametrize("switch", helper.SWITCHES.values(), ids=helper.SWITCHES)
@pytest.mark.parametrize("to", ["on", "off"])
def test_what_is_written_is_what_both_readers_read(switch, to):
    data = put_lines(b"A='1'\n", switch.key, [setting_line(b"", switch.key, to)])[0]
    assert dotenv_values(stream=io.StringIO(data.decode()))[switch.key] == to
    # systemd takes KEY='word' as word: no quote, space, # or backslash for it to read otherwise
    assert data.splitlines()[-1] == f"{switch.key}='{to}'".encode()


@pytest.mark.parametrize("to", ["", "On", "sandbox", "on\nX=1", "on'", None])
def test_nothing_but_on_and_off_is_ever_written(to):
    with pytest.raises(ValueError):
        setting_line(b"", KEY, to)
