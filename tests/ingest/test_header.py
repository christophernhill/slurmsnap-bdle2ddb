"""The header reader follows AGENTS.md §4.2: keys in order, the command verbatim, exit last."""

from __future__ import annotations

import gzip

import pytest

from slurmsnap_ingest.header import HeaderError, parse_header, stamp_of
from tests.make_snapshot import make_snapshot


def header_of(**kwargs: object) -> bytes:
    return gzip.decompress(make_snapshot("sprio", "records", b"BODY", **kwargs))  # type: ignore[arg-type]


def test_every_common_key_is_read_and_the_body_offset_points_at_the_body():
    data = header_of(
        command="SLURM_TIME_FORMAT=%s \\\nsprio -h", extra_header=[("names", "%A=AGE")]
    )
    header, issues = parse_header(data)
    assert issues == []
    assert header.host == "login-demo" and header.cluster == "demo"
    assert header.slurm == "slurm 26.05.4" and header.format == "records"
    assert header.command == "SLURM_TIME_FORMAT=%s \\\nsprio -h"
    assert header.exit_status == 0 and header.extra == {"names": "%A=AGE"}
    assert data[header.body_offset :] == b"BODY"
    assert stamp_of(header.captured) == "20270115T080000Z"
    assert [line.key for line in header.lines][4:9] == ["command", None, None, "format", "names"]
    assert header.lines[-1].key == "exit"
    assert all(line.text.startswith("#") for line in header.lines)


def test_an_empty_cluster_is_none_and_nonzero_exit_and_warning_are_issues():
    header, issues = parse_header(header_of(cluster=None, exit_status=3, warning="cut short"))
    assert header.cluster is None and header.exit_status == 3
    assert header.extra["warning"] == "cut short"
    assert sorted(i.code for i in issues) == ["header_warning", "nonzero_exit"]


def test_an_unknown_key_is_kept_and_reported():
    header, issues = parse_header(header_of(extra_header=[("flavour", "vanilla")]))
    assert header.extra == {"flavour": "vanilla"}
    assert [(i.code, i.field) for i in issues] == [("unknown_header_key", "flavour")]


def test_a_header_without_exit_ends_at_the_first_non_hash_line_and_is_malformed():
    raw = "# captured: 2027-01-15T08:00:00Z\n# host: h\n# slurm: s\n# format: records\n"
    header, issues = parse_header(raw.encode() + b"body line\n")
    assert header.exit_status is None
    assert [i.code for i in issues] == ["malformed_header"]
    assert len(header.lines) == 4


def test_a_header_without_captured_or_format_cannot_be_ingested():
    with pytest.raises(HeaderError, match="captured"):
        parse_header(b"# host: h\n# exit: 0\n")
    with pytest.raises(HeaderError, match="ISO 8601"):
        parse_header(b"# captured: yesterday\n# host: h\n# slurm: s\n# format: text\n# exit: 0\n")
