"""The bundle reader finds files in directories, tarballs and alone, and skips the rest."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

from slurmsnap_ingest.bundle import SnapshotFile, bundle_name, find_files
from slurmsnap_ingest.issues import Issue
from tests.make_snapshot import make_bundle, make_snapshot, snapshot_name

FILES = {
    snapshot_name("squeue"): make_snapshot("squeue", "records", b""),
    snapshot_name("scontrol-node", "2027-01-15T08:00:05Z"): make_snapshot(
        "scontrol-node", "text", b"", captured="2027-01-15T08:00:05Z"
    ),
    "sacct-20270115T080000Z.txt.gz.tmp": b"",
    "README": b"not a snapshot",
}


def names_and_issues(found: list[SnapshotFile | Issue]) -> tuple[list[str], list[str]]:
    files = [f for f in found if isinstance(f, SnapshotFile)]
    issues = [f for f in found if isinstance(f, Issue)]
    return [f.name for f in files], sorted(i.code for i in issues)


def test_a_directory_yields_matching_files_in_name_order_and_reports_the_rest(tmp_path: Path):
    found = list(find_files(make_bundle(tmp_path / "demo", FILES)))
    assert names_and_issues(found) == (
        ["scontrol-node-20270115T080005Z.txt.gz", "squeue-20270115T080000Z.txt.gz"],
        ["ignored_file", "tmp_file"],
    )
    node = next(f for f in found if isinstance(f, SnapshotFile) and f.source == "scontrol-node")
    assert node.stamp == "20270115T080005Z" and len(node.sha256) == 64
    assert node.decompress().startswith(b"# captured: 2027-01-15T08:00:05Z\n")


def test_a_tarball_is_streamed_and_members_keep_the_archive_as_origin(tmp_path: Path):
    tarball = make_bundle(tmp_path / "demo", FILES, as_tgz=True)
    found = list(find_files(tarball))
    assert names_and_issues(found)[0] == [
        "scontrol-node-20270115T080005Z.txt.gz",
        "squeue-20270115T080000Z.txt.gz",
    ]
    assert all(
        f.origin.startswith(f"{tarball}!demo/") for f in found if isinstance(f, SnapshotFile)
    )


def test_links_and_directories_inside_a_tarball_are_never_followed(tmp_path: Path):
    tarball = tmp_path / "odd.tgz"
    with tarfile.open(tarball, "w:gz") as tar:
        link = tarfile.TarInfo("squeue-20270115T080000Z.txt.gz")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
        directory = tarfile.TarInfo("sprio-20270115T080000Z.txt.gz")
        directory.type = tarfile.DIRTYPE
        tar.addfile(directory)
        content = make_snapshot("sshare", "records", b"")
        regular = tarfile.TarInfo("../sshare-20270115T080000Z.txt.gz")
        regular.size = len(content)
        tar.addfile(regular, io.BytesIO(content))
    found = list(find_files(tarball))
    assert names_and_issues(found) == (["sshare-20270115T080000Z.txt.gz"], [])


def test_a_single_file_is_a_bundle_of_one(tmp_path: Path):
    path = tmp_path / snapshot_name("sprio")
    path.write_bytes(make_snapshot("sprio", "records", b""))
    found = list(find_files(path))
    assert names_and_issues(found) == ([path.name], [])
    assert bundle_name(path) == "sprio-20270115T080000Z"
    assert bundle_name(Path("/x/demo-20270115.tgz")) == "demo-20270115"
    assert bundle_name(Path("/x/demo.tar.gz")) == "demo"
