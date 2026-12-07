"""Epochs, durations, minutes and sizes: the plan's examples plus round-trip property tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from slurmsnap_common.values import (
    DURATION,
    NO_ESTIMATE_AFTER,
    SIZE,
    TIME,
    ValueOrUnlimited,
    duration_s,
    epoch,
    minutes_s,
    size_bytes,
)

T0 = datetime(2027, 1, 15, 8, 0, tzinfo=UTC)


def test_epoch_examples():
    assert epoch("1800000000", TIME) == T0
    assert epoch("N/A", TIME) is None
    assert epoch("Unknown", TIME) is None
    assert epoch("0", TIME, zero_is_null=True) is None
    assert epoch("0", TIME) == datetime(1970, 1, 1, tzinfo=UTC)
    far = str(int(datetime(2163, 1, 1, tzinfo=UTC).timestamp()))
    assert epoch(far, TIME, no_estimate_after=NO_ESTIMATE_AFTER) is None
    assert epoch("1800000000", TIME, no_estimate_after=NO_ESTIMATE_AFTER) == T0
    with pytest.raises(ValueError):
        epoch("yesterday", TIME)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0:00", ValueOrUnlimited(0, False)),
        ("5:00", ValueOrUnlimited(300, False)),
        ("13:56:27", ValueOrUnlimited(50187, False)),
        ("3-00:00:00", ValueOrUnlimited(259200, False)),
        ("1-03:52:54", ValueOrUnlimited(100374, False)),
        ("00:01.234", ValueOrUnlimited(1.234, False)),
        ("UNLIMITED", ValueOrUnlimited(None, True)),
        ("INFINITE", ValueOrUnlimited(None, True)),
        ("INVALID", ValueOrUnlimited(None, False)),
        ("NONE", ValueOrUnlimited(None, False)),
    ],
)
def test_duration_examples(value, expected):
    assert duration_s(value, DURATION) == expected


def test_duration_rejects_other_shapes_and_honours_a_column_departure():
    with pytest.raises(ValueError):
        duration_s("1:2:3:4", DURATION)
    assert duration_s("Partition_Limit", DURATION.with_nulls("Partition_Limit")).value is None


def test_minutes_examples():
    assert minutes_s(2880, DURATION) == ValueOrUnlimited(172800, False)
    assert minutes_s("5", DURATION) == ValueOrUnlimited(300, False)
    assert minutes_s("UNLIMITED", DURATION) == ValueOrUnlimited(None, True)


@pytest.mark.parametrize(
    ("value", "bare", "expected"),
    [
        ("4G", "MiB", 4294967296),
        ("500M", "MiB", 524288000),
        ("64.50G", "MiB", 69256347648),
        ("2T", "MiB", 2199023255552),
        ("248000", "MiB", 260046848000),
        ("123456", "B", 123456),
        ("1K", "B", 1024),
        ("1P", "B", 1024**5),
    ],
)
def test_size_examples(value, bare, expected):
    assert size_bytes(value, SIZE, bare) == ValueOrUnlimited(expected, False)


def test_size_sentinels_and_errors():
    assert size_bytes("UNLIMITED", SIZE, "MiB") == ValueOrUnlimited(None, True)
    assert size_bytes("N/A", SIZE, "MiB") == ValueOrUnlimited(None, False)
    with pytest.raises(ValueError):
        size_bytes("4 GB", SIZE, "MiB")


def print_duration(seconds: int, with_days: bool) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if with_days:
        return f"{days}-{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{days * 24 + hours}:{minutes:02d}:{secs:02d}"


@given(st.integers(min_value=0, max_value=400 * 86400), st.booleans())
def test_durations_round_trip_through_a_printer(seconds: int, with_days: bool):
    assert duration_s(print_duration(seconds, with_days), DURATION).value == seconds


@given(st.integers(min_value=0, max_value=10**6), st.sampled_from("KMGTPE"))
def test_sizes_round_trip_through_a_printer(number: int, suffix: str):
    expected = number * 1024 ** ("KMGTPE".index(suffix) + 1)
    assert size_bytes(f"{number}{suffix}", SIZE, "MiB").value == expected
