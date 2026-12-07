"""The test-data builder obeys the file contract it exists to reproduce."""

from __future__ import annotations

import gzip
import json
import tarfile
from pathlib import Path

from tests.make_snapshot import (
    FIELD_SEPARATOR,
    RECORD_TERMINATOR,
    json_body,
    make_bundle,
    make_snapshot,
    records_body,
    snapshot_name,
    text_body,
)


def header_and_body(snapshot: bytes) -> tuple[list[str], bytes]:
    data = gzip.decompress(snapshot)
    head, _, rest = data.partition(b"# exit:")
    exit_line, _, body = rest.partition(b"\n")
    return (head + b"# exit:" + exit_line).decode().splitlines(), body


def test_header_lines_come_in_the_contract_order_and_end_with_exit():
    lines, _ = header_and_body(
        make_snapshot("sprio", "records", b"", extra_header=[("names", "%A=AGE %a=AGE")])
    )
    keys = [line.split(":")[0] for line in lines if not line.startswith("#   ")]
    assert keys == [
        "# captured",
        "# host",
        "# cluster",
        "# slurm",
        "# command",
        "# format",
        "# names",
        "# exit",
    ]
    assert lines[-1] == "# exit: 0"
    assert any(line.startswith("#   ") for line in lines), "the command is a continuation line"


def test_empty_cluster_and_warning_and_exit_status_are_written():
    lines, _ = header_and_body(
        make_snapshot("squeue", "records", b"", cluster=None, warning="cut short", exit_status=3)
    )
    assert "# cluster: " in lines
    assert "# warning: cut short" in lines
    assert lines[-1] == "# exit: 3"


def test_records_body_uses_the_separators_and_fills_missing_fields_with_empty_strings():
    body = records_body(
        ["JobArrayId", "State", "Comment"],
        [{"JobArrayId": "1001", "State": "RUNNING"}, ["1002_3", "PENDING", "two\nlines"]],
    )
    records = body.split(RECORD_TERMINATOR)
    assert records[-1] == b"", "every record, the header row included, ends with the terminator"
    assert records[0].split(FIELD_SEPARATOR) == [b"JobArrayId", b"State", b"Comment"]
    assert records[1].split(FIELD_SEPARATOR) == [b"1001", b"RUNNING", b""]
    assert records[2].split(FIELD_SEPARATOR) == [b"1002_3", b"PENDING", b"two\nlines"]


def test_records_body_rejects_unknown_fields_and_wrong_counts():
    import pytest

    with pytest.raises(ValueError, match="not in the header row"):
        records_body(["A"], [{"B": "1"}])
    with pytest.raises(ValueError, match="2 values for 1 fields"):
        records_body(["A"], [["1", "2"]])


def test_text_body_keeps_lines_exactly_including_trailing_spaces():
    assert text_body(["NodeName=n001 Arch=x86_64 ", "   OS=Linux a b"]) == (
        b"NodeName=n001 Arch=x86_64 \n   OS=Linux a b\n"
    )


def test_json_body_is_one_compact_document_with_the_collection_and_its_metadata():
    body = json_body("qos", [{"id": 2, "name": "high"}], document={"last_update": 1800000000})
    assert body.count(b"\n") == 1 and body.endswith(b"\n")
    document = json.loads(body)
    assert document["qos"] == [{"id": 2, "name": "high"}]
    assert document["meta"]["plugin"]["data_parser"] == "data_parser/v0.0.45"
    assert document["meta"]["slurm"]["cluster"] == "demo"
    assert document["errors"] == [] and document["warnings"] == []
    assert document["last_update"] == 1800000000


def test_body_follows_the_header_byte_for_byte():
    body = records_body(["A"], [["# not a header line"]])
    _, got = header_and_body(make_snapshot("squeue", "records", body))
    assert got == body


def test_raw_header_is_written_exactly_as_given():
    data = gzip.decompress(make_snapshot("squeue", "records", b"x", raw_header="# captured: y\n"))
    assert data == b"# captured: y\nx"


def test_snapshot_name_derives_the_stamp_from_captured():
    assert snapshot_name("scontrol-node", "2026-11-14T03:47:12Z") == (
        "scontrol-node-20261114T034712Z.txt.gz"
    )


def test_make_bundle_writes_a_directory_or_a_tarball(tmp_path: Path):
    files = {snapshot_name("squeue"): make_snapshot("squeue", "records", b"")}
    directory = make_bundle(tmp_path / "bundle", files)
    assert sorted(p.name for p in directory.iterdir()) == list(files)
    tarball = make_bundle(tmp_path / "bundle2", files, as_tgz=True)
    with tarfile.open(tarball) as tar:
        assert tar.getnames() == [f"bundle2/{name}" for name in files]
