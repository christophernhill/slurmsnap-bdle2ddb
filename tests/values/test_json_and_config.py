"""JSON wrappers and scalars, and the config value forms."""

from __future__ import annotations

import pytest

from slurmsnap_common.values import (
    DURATION,
    NO_VAL,
    THREAD_SPEC_NONE,
    ValueOrUnlimited,
    config_boolean,
    config_seconds,
    json_number,
    json_value,
)


def test_json_number_checks_infinite_before_set():
    assert json_number({"set": True, "infinite": False, "number": 5}) == ValueOrUnlimited(5, False)
    assert json_number({"set": False, "infinite": True, "number": 0}) == ValueOrUnlimited(
        None, True
    )
    assert json_number({"set": False, "infinite": False, "number": 0}) == ValueOrUnlimited(
        None, False
    )
    assert json_number(
        {"set": True, "infinite": False, "number": 65534}, NO_VAL
    ) == ValueOrUnlimited(None, False)
    with pytest.raises(ValueError):
        json_number({"set": True, "number": 5})
    with pytest.raises(ValueError):
        json_number({"set": True, "infinite": False, "number": "5"})


def test_json_value_turns_empty_null_and_placeholders_into_none():
    assert json_value("") is None and json_value(None) is None
    assert json_value(32766, THREAD_SPEC_NONE) is None
    assert json_value(32766) == 32766
    assert json_value(["RUNNING"]) == ["RUNNING"]
    assert json_value(True) is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0 sec", ValueOrUnlimited(0, False)),
        ("30 min", ValueOrUnlimited(1800, False)),
        ("7-00:00:00", ValueOrUnlimited(604800, False)),
        ("300", ValueOrUnlimited(300, False)),
        ("UNLIMITED", ValueOrUnlimited(None, True)),
        ("NONE", ValueOrUnlimited(None, False)),
    ],
)
def test_config_seconds_examples(value, expected):
    assert config_seconds(value, DURATION) == expected


def test_config_seconds_rejects_sub_second_units_for_now():
    with pytest.raises(ValueError):
        config_seconds("10 usec", DURATION)


@pytest.mark.parametrize(
    ("value", "expected"), [("yes", True), ("NO", False), ("1", True), ("", None)]
)
def test_config_boolean_accepts_every_spelling(value, expected):
    assert config_boolean(value) is expected
