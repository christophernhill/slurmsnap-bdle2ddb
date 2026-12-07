"""Hostlists expand in order with their padding; name lists keep ALL and negation apart."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from slurmsnap_common.values import NAME, TEXT, Name, NameList, hostlist, name_list


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("n[001-003,7],m4", ["n001", "n002", "n003", "n7", "m4"]),
        ("a[1-2]-x", ["a1-x", "a2-x"]),
        ("", []),
        ("n[001-002]", ["n001", "n002"]),
        ("n[1004,2003-2004],n3001-c1", ["n1004", "n2003", "n2004", "n3001-c1"]),
        ("r[1-2]n[3-4]", ["r1n3", "r1n4", "r2n3", "r2n4"]),
    ],
)
def test_hostlist_examples(value, expected):
    assert hostlist(value) == expected


@pytest.mark.parametrize("value", ["n[1-3", "n1]", "n[a-b]", "n[5-2]"])
def test_malformed_hostlists_raise(value):
    with pytest.raises(ValueError):
        hostlist(value)


@given(
    st.from_regex(r"[a-z]{1,4}", fullmatch=True),
    st.integers(min_value=0, max_value=500),
    st.integers(min_value=0, max_value=30),
    st.integers(min_value=1, max_value=4),
)
def test_a_padded_range_expands_to_consecutive_padded_names(prefix, first, length, width):
    first_text = str(first).zfill(width)
    last_text = str(first + length).zfill(len(first_text))
    expected = [
        f"{prefix}{str(n).zfill(len(first_text))}" for n in range(first, first + length + 1)
    ]
    assert hostlist(f"{prefix}[{first_text}-{last_text}]") == expected


def test_name_list_examples():
    assert name_list("ALL", NAME) == NameList([], True)
    assert name_list("alice,-bob", NAME, negation="-") == NameList(
        [Name("alice", False), Name("bob", True)], False
    )
    assert name_list("alice,-bob", NAME) == NameList(
        [Name("alice", False), Name("-bob", False)], False
    ), "without a negation mark, a leading dash is part of the name"
    assert name_list("(null)", TEXT) == NameList([], None)
    assert name_list("normal,high", NAME, all_word=None) == NameList(
        [Name("normal", False), Name("high", False)], None
    ), "a source without an ALL word has no is_all"
