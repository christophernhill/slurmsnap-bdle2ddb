"""Reader for scontrol's multi-line text layout, and for the config layout.

The text parse rule (AGENTS.md §4.4, upstream ``snapshot-plans/README.md``) has five parts:

1. A blank line separates objects. Each object starts with an unindented ``<Kind>Name=<name>``
   line.
2. A continuation line is indented by three spaces.
3. When a line's first key is a free-text key, the rest of the line is its value.
4. Every other line is split on runs of spaces into ``Key=Value`` tokens. A token splits at its
   first ``=``.
5. A token without ``=``, or an unindented line that is not an object start, continues the
   previous value. The reader reports it as ``stray_line``.

The reader knows no source. It takes the object-start key from the first key of the first line.
The caller passes the free-text keys, which the source module owns.

The config layout (AGENTS.md §4.5) is different. It has one object. Its lines are
``Key = Value``. A line that ends in ``:`` starts a section. The first line is
``Configuration data as of <epoch>``. Status lines come at the end. ``read_config`` reads it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from slurmsnap_ingest.issues import Issue

CONTINUATION_INDENT = "   "

#: The config layout's setting line: a key, ``=`` with optional padding, and the value, which
#: may itself contain ``=`` and spaces (upstream C10).
CONFIG_SETTING = re.compile(r"^(\S+)\s*=\s?(.*)$")
CONFIG_AS_OF = re.compile(r"^Configuration data as of (\d+)")
CONFIG_MAIN_SECTION = "main"


@dataclass(frozen=True)
class TextPair:
    """One ``Key=Value`` pair of a text object.

    Attributes:
        line_no: 1-based line number in the body the pair was read from.
        ord: the pair's 0-based position on its line.
        key: the key exactly as printed, e.g. ``AllocNode:Sid``.
        value: the value, with trailing spaces stripped. Stray text appended with a space.
    """

    line_no: int
    ord: int
    key: str
    value: str


@dataclass
class TextObject:
    """One object of a text body: a node, a partition or a reservation.

    Attributes:
        object_no: 1-based object number in the body.
        kind: the start key, e.g. ``NodeName``.
        name: the start key's value, e.g. the node's name.
        pairs: every pair of the object, in order, duplicates included.
    """

    object_no: int
    kind: str
    name: str
    pairs: list[TextPair] = field(default_factory=list)


@dataclass(frozen=True)
class ConfigBody:
    """A config body, read.

    Attributes:
        as_of: the epoch of the ``Configuration data as of`` line. None when absent.
        settings: ``(section, line_no, key, value)`` for every setting, in order. The section
            is ``main`` before any heading, else the heading without its trailing ``:``.
        status: ``(line_no, text)`` for every status line.
    """

    as_of: int | None
    settings: tuple[tuple[str, int, str, str], ...]
    status: tuple[tuple[int, str], ...]


def read_text(body: str, free_text_keys: frozenset[str]) -> tuple[list[TextObject], list[Issue]]:
    """Read a text body of objects.

    Args:
        body: the body, decoded.
        free_text_keys: the keys whose value is the rest of the line, from the source module.

    Returns:
        The objects in order, and the ``stray_line`` and ``duplicate_key`` issues met. A body
        whose only non-blank line holds no ``=`` (``No reservations in the system``) gives no
        objects and no issue.
    """
    lines = body.split("\n")
    nonblank = [line for line in lines if line.strip()]
    if len(nonblank) <= 1 and not any("=" in line for line in nonblank):
        return [], []
    start_key = nonblank[0].split("=", 1)[0]
    objects: list[TextObject] = []
    issues: list[Issue] = []
    current: TextObject | None = None
    for line_no, raw in enumerate(lines, 1):
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith(start_key + "="):
            current = TextObject(
                len(objects) + 1, start_key, line.split("=", 1)[1].split(" ", 1)[0]
            )
            objects.append(current)
            _read_pairs(current, line, line_no, free_text_keys, issues)
        elif line.startswith(CONTINUATION_INDENT) and current is not None:
            _read_pairs(current, line[len(CONTINUATION_INDENT) :], line_no, free_text_keys, issues)
        else:
            _continue_previous(current, line, line_no, issues)
    return objects, issues


def _read_pairs(
    current: TextObject,
    line: str,
    line_no: int,
    free_text_keys: frozenset[str],
    issues: list[Issue],
) -> None:
    """Split one object line into pairs and append them to the object.

    Args:
        current: the object being read.
        line: the line, with its indentation removed and trailing spaces stripped.
        line_no: its 1-based line number in the body.
        free_text_keys: the keys whose value is the rest of the line.
        issues: where ``stray_line`` and ``duplicate_key`` issues are appended.
    """
    first_key = line.split("=", 1)[0]
    if first_key in free_text_keys and "=" in line:
        _add_pair(current, TextPair(line_no, 0, first_key, line.split("=", 1)[1]), issues)
        return
    ord_ = 0
    for token in line.split():
        if "=" in token:
            key, value = token.split("=", 1)
            _add_pair(current, TextPair(line_no, ord_, key, value), issues)
            ord_ += 1
        elif current.pairs:
            last = current.pairs[-1]
            current.pairs[-1] = TextPair(last.line_no, last.ord, last.key, f"{last.value} {token}")
            issues.append(
                Issue(
                    "stray_line",
                    f"token {token!r} on line {line_no} has no '='; appended to {last.key!r}",
                    field=last.key,
                    position=current.object_no,
                )
            )


def _add_pair(current: TextObject, pair: TextPair, issues: list[Issue]) -> None:
    """Append a pair, reporting a key that repeats within the object.

    Args:
        current: the object being read.
        pair: the pair.
        issues: where a ``duplicate_key`` issue is appended.
    """
    if any(existing.key == pair.key for existing in current.pairs):
        issues.append(
            Issue(
                "duplicate_key",
                f"key {pair.key!r} repeats in object {current.object_no}",
                field=pair.key,
                position=current.object_no,
            )
        )
    current.pairs.append(pair)


def _continue_previous(
    current: TextObject | None, line: str, line_no: int, issues: list[Issue]
) -> None:
    """Treat an unindented line that is not an object start as a continuation of the last value.

    Args:
        current: the object being read, if any.
        line: the line.
        line_no: its 1-based line number.
        issues: where the ``stray_line`` issue is appended.
    """
    if current is None or not current.pairs:
        issues.append(Issue("stray_line", f"line {line_no} belongs to no object", position=line_no))
        return
    last = current.pairs[-1]
    current.pairs[-1] = TextPair(last.line_no, last.ord, last.key, f"{last.value}\n{line}")
    issues.append(
        Issue(
            "stray_line",
            f"line {line_no} is neither indented nor an object start; appended to {last.key!r}",
            field=last.key,
            position=current.object_no,
        )
    )


def read_config(body: str) -> tuple[ConfigBody, list[Issue]]:
    """Read a config body.

    Args:
        body: the body, decoded.

    Returns:
        The settings by section, the status lines and the ``as of`` epoch. No issue code
        applies to this layout, so the issue list is always empty.
    """
    as_of: int | None = None
    settings: list[tuple[str, int, str, str]] = []
    status: list[tuple[int, str]] = []
    section = CONFIG_MAIN_SECTION
    for line_no, raw in enumerate(body.split("\n"), 1):
        line = raw.rstrip()
        if not line:
            continue
        as_of_match = CONFIG_AS_OF.match(line)
        if as_of_match:
            as_of = int(as_of_match.group(1))
            continue
        setting = CONFIG_SETTING.match(line)
        if setting:
            settings.append((section, line_no, setting.group(1), setting.group(2)))
        elif line.endswith(":"):
            section = line[:-1]
        else:
            status.append((line_no, line))
    return ConfigBody(as_of, tuple(settings), tuple(status)), []
