"""The profiles hold the words the evidence showed, and text() applies them."""

from __future__ import annotations

import pytest

from slurmsnap_common.values import (
    DURATION,
    LIMIT,
    NAME,
    NUMBER,
    PROFILES,
    SIZE,
    TEXT,
    TIME,
    text,
)


def test_a_name_profile_turns_only_the_empty_string_into_null():
    assert NAME.null_words == {""}
    assert text("unlimited", NAME) == "unlimited", "a QOS is named unlimited on the example"
    assert text("", NAME) is None


@pytest.mark.parametrize(
    "word",
    [
        "(null)",
        "(none)",
        "N/A",
        "n/a",
        "NA",
        "None",
        "NONE",
        "none",
        "NotSet",
        "NOT_SET",
        "Unknown",
        "UNKNOWN",
        "",
    ],
)
def test_text_words_seen_in_the_evidence_are_null(word: str):
    assert text(word, TEXT) is None


def test_text_keeps_anything_else_including_words_other_profiles_would_drop():
    assert text("UNLIMITED", TEXT) == "UNLIMITED"
    assert text("*", TEXT) == "*"
    assert text("two\nlines", TEXT) == "two\nlines"


def test_the_unlimited_words_are_only_on_the_profiles_that_can_be_unlimited():
    for profile in (LIMIT, DURATION, SIZE):
        assert profile.unlimited_words == {"UNLIMITED", "INFINITE"}
    for profile in (NAME, TEXT, NUMBER, TIME):
        assert profile.unlimited_words == frozenset()


def test_a_column_can_depart_from_its_profile_visibly():
    wider = TEXT.with_nulls("None assigned")
    assert wider.is_null("None assigned") and wider.is_null("(null)")
    assert wider.name == "TEXT + {'None assigned'}"
    narrower = NUMBER.without_nulls("*")
    assert not narrower.is_null("*") and narrower.is_null("N/A")
    inf = NUMBER.with_unlimited("inf")
    assert inf.is_unlimited("inf") and not NUMBER.is_unlimited("inf")


def test_every_profile_is_registered_under_its_own_name():
    assert set(PROFILES) == {"NAME", "TEXT", "NUMBER", "LIMIT", "TIME", "DURATION", "SIZE"}
    assert all(PROFILES[name].name == name for name in PROFILES)
