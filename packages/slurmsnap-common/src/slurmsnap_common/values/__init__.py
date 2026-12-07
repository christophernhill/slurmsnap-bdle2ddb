"""Parsers for the values that Slurm prints (implementation-plan.md §5).

Each function takes one printed value and returns a typed value. When the value matches nothing
the function knows, it raises ``ValueError``. The value profiles in ``sentinels`` decide which
words mean "no value" and which mean "unlimited" (D-015).

Numeric parsers return a ``ValueOrUnlimited``. It holds the value, or None, and a flag that
fills the paired ``_unlimited`` column (D-007).

This package uses the standard library only and does no I/O (AGENTS.md §3.3). Downstream tools
may import it. One use: expand a hostlist that a user typed into a filter.
"""

from __future__ import annotations

from slurmsnap_common.values.config import config_boolean, config_seconds
from slurmsnap_common.values.dependency import Dependencies, DependencyItem, dependency
from slurmsnap_common.values.hostlist import hostlist
from slurmsnap_common.values.jobref import ArraySpec, JobRef, array_spec, job_ref
from slurmsnap_common.values.jsonvals import json_number, json_value, json_word_list
from slurmsnap_common.values.names import Name, NameList, name_list, word_list
from slurmsnap_common.values.numbers import (
    ExitCode,
    ValueOrUnlimited,
    boolean,
    exit_code,
    integer,
    real,
)
from slurmsnap_common.values.reasons import Reason, reason
from slurmsnap_common.values.sentinels import (
    DURATION,
    HET_JOB_ID_NONE,
    INFINITE_NUMBERS,
    LIMIT,
    NAME,
    NO_ESTIMATE_AFTER,
    NO_ESTIMATE_START_OFFSET,
    NO_VAL,
    NUMBER,
    PROFILES,
    SIZE,
    TEXT,
    THREAD_SPEC_NONE,
    TIME,
    ValueProfile,
)
from slurmsnap_common.values.sizes import size_bytes
from slurmsnap_common.values.states import State, state
from slurmsnap_common.values.text import text
from slurmsnap_common.values.times import duration_s, epoch, minutes_s
from slurmsnap_common.values.tres import TresItem, json_tres, tres_list, tres_spec

__all__ = [
    "DURATION",
    "HET_JOB_ID_NONE",
    "INFINITE_NUMBERS",
    "LIMIT",
    "NAME",
    "NO_ESTIMATE_AFTER",
    "NO_ESTIMATE_START_OFFSET",
    "NO_VAL",
    "NUMBER",
    "PROFILES",
    "SIZE",
    "TEXT",
    "THREAD_SPEC_NONE",
    "TIME",
    "ArraySpec",
    "Dependencies",
    "DependencyItem",
    "ExitCode",
    "JobRef",
    "Name",
    "NameList",
    "Reason",
    "State",
    "TresItem",
    "ValueOrUnlimited",
    "ValueProfile",
    "array_spec",
    "boolean",
    "config_boolean",
    "config_seconds",
    "dependency",
    "duration_s",
    "epoch",
    "exit_code",
    "hostlist",
    "integer",
    "job_ref",
    "json_number",
    "json_tres",
    "json_value",
    "json_word_list",
    "minutes_s",
    "name_list",
    "real",
    "reason",
    "size_bytes",
    "state",
    "text",
    "tres_list",
    "tres_spec",
    "word_list",
]
