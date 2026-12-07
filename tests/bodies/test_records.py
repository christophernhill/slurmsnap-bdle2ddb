"""The records reader honours the separators, re-splits, keeps leftovers and flags newlines."""

from __future__ import annotations

import pytest

from slurmsnap_ingest.bodies.records import RecordsError, read_records

SEP = b"\t\x1f"
END = b"\x1e\n"


def body(*rows: list[bytes]) -> bytes:
    return b"".join(SEP.join(row) + END for row in rows)


def test_a_correct_body_splits_on_the_terminator_and_keeps_newlines_inside_values():
    result = read_records(body([b"A", b"B"], [b"1", b"x\n\ny"], [b"3", b"4"]), None)
    assert result.header == ("A", "B")
    assert [r.fields for r in result.records] == [("1", "x\n\ny"), ("3", "4")]
    assert [r.record_no for r in result.records] == [1, 2]
    assert result.issues == [] and result.unsplittable == []


def test_a_body_line_starting_with_hash_is_a_value_not_a_header_line():
    result = read_records(body([b"A"], [b"# not a header"]), None)
    assert result.records[0].fields == ("# not a header",)


def test_a_late_terminator_is_re_split_by_the_separators():
    # The pre-fix sacct shape: the first record's terminator is missing and the next record
    # starts on a new physical line, so the terminator count is off by one.
    late = SEP.join([b"A", b"B", b"C"]) + END
    late += SEP.join([b"1", b"x\n", b"3"]) + b"\n" + SEP.join([b"4", b"5", b"6"]) + END
    result = read_records(late, None)
    assert [r.fields for r in result.records] == [("1", "x\n", "3"), ("4", "5", "6")]
    assert [(i.code, i.position) for i in result.issues] == [
        ("record_resplit", 1),
        ("record_resplit", 2),
    ]


def test_a_stray_terminator_byte_inside_a_value_stays_in_the_value():
    stray = SEP.join([b"A", b"B"]) + END + b"1\x1e\n" + SEP + b"2" + END
    result = read_records(stray, None)
    assert [r.fields for r in result.records] == [("1\x1e\n", "2")]


def test_a_cut_short_last_record_is_kept_whole_as_unsplittable():
    result = read_records(body([b"A", b"B"], [b"1", b"2"]) + b"3", None)
    assert [r.fields for r in result.records] == [("1", "2")]
    assert [(s.record_no, s.record_no_last, s.text) for s in result.unsplittable] == [
        (2, 2, "3\x1e\n")
    ]
    assert [(i.code, i.position) for i in result.issues] == [("malformed_record", 2)]


def test_a_newline_in_a_field_that_may_not_hold_one_is_suspect_but_kept():
    result = read_records(
        body([b"Account", b"WorkDir"], [b"acct\nspill", b"/w"]), frozenset({"WorkDir"})
    )
    assert result.records[0].fields == ("acct\nspill", "/w")
    assert [(i.code, i.field, i.position) for i in result.issues] == [
        ("suspect_record", "Account", 1)
    ]
    assert read_records(body([b"A", b"B"], [b"1", b"x\ny"]), frozenset({"B"})).issues == []


def test_a_body_without_a_terminated_header_row_is_not_a_records_body():
    with pytest.raises(RecordsError, match="header row"):
        read_records(b"A\t\x1fB", None)


def test_bytes_that_are_not_utf8_are_an_error_not_a_silent_replacement():
    with pytest.raises(RecordsError, match="UTF-8"):
        read_records(body([b"A"], [b"\xff\xfe"]), None)
