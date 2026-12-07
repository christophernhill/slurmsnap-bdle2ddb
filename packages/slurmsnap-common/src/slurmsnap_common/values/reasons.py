"""Parsers for reasons: why a job waits, or why a node is drained.

A job reason is a code with optional detail. Examples: ``Priority``, and ``ReqNodeNotAvail,
Reserved for maintenance``. A node reason is free text with an optional ``[user@epoch]`` tail.
Example: ``Not responding [slurm@1800000000]``. Both parsers keep the printed form.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal, NamedTuple

from slurmsnap_common.values.sentinels import ValueProfile

NODE_TAIL = re.compile(r"\s*\[([^@\]]+)@(\d+)\]$")
#: A job reason: the code, then detail after a comma or a space, if any.
JOB_REASON = re.compile(r"([^,\s]+)(?:,\s*|\s+)?(.*)", re.S)


class Reason(NamedTuple):
    """A parsed reason.

    Attributes:
        text: the reason without a node reason's ``[user@epoch]`` tail.
        code: a job reason's code: the first word, up to a comma or space. None for nodes.
        detail: a job reason's detail after the code, or None.
        user: who set a node reason, from the tail, or None.
        at: when a node reason was set, from the tail, or None.
        printed: the value as printed.
    """

    text: str
    code: str | None
    detail: str | None
    user: str | None
    at: datetime | None
    printed: str


def reason(value: str, profile: ValueProfile, mode: Literal["job", "node"]) -> Reason | None:
    """Parse a printed reason.

    Args:
        value: the reason as printed.
        profile: which words mean NULL (``TEXT``: squeue prints ``None`` for no reason).
        mode: ``job`` for squeue and sacct reasons, ``node`` for scontrol node reasons.

    Returns:
        The reason, or None for a null word.

    Examples:
        ``reason("ReqNodeNotAvail, Reserved for maintenance", TEXT, "job")`` → code
            ``ReqNodeNotAvail``, detail ``Reserved for maintenance``
        ``reason("Priority", TEXT, "job")`` → code ``Priority``, no detail
        ``reason("Not responding [slurm@1800000000]", TEXT, "node")`` → text ``Not responding``,
            user ``slurm``, at 2027-01-15T08:00:00Z
        ``reason("Not responding", TEXT, "node")`` → text only, no user, no time, no issue
        ``reason("None", TEXT, "job")`` → None
    """
    if profile.is_null(value):
        return None
    if mode == "node":
        match = NODE_TAIL.search(value)
        if match:
            at = datetime.fromtimestamp(int(match.group(2)), tz=UTC)
            return Reason(value[: match.start()], None, None, match.group(1), at, value)
        return Reason(value, None, None, None, None, value)
    match = JOB_REASON.fullmatch(value)
    code = match.group(1) if match else value
    detail = match.group(2) if match else None
    return Reason(value, code, detail or None, None, None, value)
