"""Integers, decimals, booleans and exit codes, with every example of the plan's parser table."""

from __future__ import annotations

import pytest

from slurmsnap_common.values import (
    LIMIT,
    NO_VAL,
    NUMBER,
    ExitCode,
    ValueOrUnlimited,
    boolean,
    exit_code,
    integer,
    real,
)


@pytest.mark.parametrize(
    ("value", "placeholders", "expected"),
    [
        ("42", (), ValueOrUnlimited(42, False)),
        ("-5", (), ValueOrUnlimited(-5, False)),
        ("4294967294", NO_VAL, ValueOrUnlimited(None, False)),
        ("4294967294", (), ValueOrUnlimited(4294967294, False)),
        ("*", (), ValueOrUnlimited(None, False)),
        ("N/A", (), ValueOrUnlimited(None, False)),
        ("", (), ValueOrUnlimited(None, False)),
    ],
)
def test_integer_examples(value, placeholders, expected):
    assert integer(value, NUMBER, placeholders) == expected


def test_integer_under_limit_reads_unlimited_and_rejects_decimals():
    assert integer("UNLIMITED", LIMIT) == ValueOrUnlimited(None, True)
    assert integer("INFINITE", LIMIT) == ValueOrUnlimited(None, True)
    with pytest.raises(ValueError, match="not an integer"):
        integer("1.5", NUMBER)
    with pytest.raises(ValueError):
        integer("UNLIMITED", NUMBER)


def test_real_examples_and_the_inf_departure():
    assert real("0.0500000", NUMBER) == ValueOrUnlimited(0.05, False)
    assert real("2.3e-10", NUMBER) == ValueOrUnlimited(2.3e-10, False)
    assert real("-1.5", NUMBER) == ValueOrUnlimited(-1.5, False)
    assert real("inf", NUMBER.with_unlimited("inf")) == ValueOrUnlimited(None, True)
    with pytest.raises(ValueError):
        real("inf", NUMBER)


@pytest.mark.parametrize(
    ("value", "true", "false", "expected"),
    [
        ("1", {"1"}, {"0"}, True),
        ("0", {"1"}, {"0"}, False),
        ("Yes", {"Yes"}, {"No"}, True),
        ("", {"Yes"}, {"No"}, None),
    ],
)
def test_boolean_examples(value, true, false, expected):
    assert boolean(value, true, false) is expected


def test_boolean_rejects_words_outside_both_sets():
    with pytest.raises(ValueError, match="maybe"):
        boolean("maybe", {"1"}, {"0"})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0:0", ExitCode(0, 0)), ("0:15", ExitCode(0, 15)), ("1:0", ExitCode(1, 0)), ("", None)],
)
def test_exit_code_examples_and_the_duration_look_alike(value, expected):
    assert exit_code(value) == expected


def test_exit_code_rejects_other_shapes():
    with pytest.raises(ValueError):
        exit_code("1-00:00:00")
