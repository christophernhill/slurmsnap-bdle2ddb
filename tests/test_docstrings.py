"""Every function in the packages and tools has a docstring in the one form the standards set."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_function_docstring_has_the_sections_its_signature_and_body_call_for():
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "tools" / "check_docstrings.py")],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, "\n" + result.stdout + result.stderr
