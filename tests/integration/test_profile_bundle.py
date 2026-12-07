"""tools/profile_bundle.py regenerates the evidence file from the example bundle, byte for byte."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "plans" / "evidence" / "field-profiles.md"
DEFAULT_BUNDLE = ROOT.parent / "example-output-bundles" / "sq-20261113-test002.tgz"


def example_bundle() -> Path:
    path = Path(os.environ.get("SLURMSNAP_EXAMPLE_BUNDLE", DEFAULT_BUNDLE))
    if not path.exists():
        pytest.skip(f"no example bundle at {path}")
    return path


def test_the_profiler_regenerates_the_evidence_file_without_a_diff():
    bundle = example_bundle()
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "tools" / "profile_bundle.py"), str(bundle)],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.stdout == EVIDENCE.read_text(encoding="utf-8")
