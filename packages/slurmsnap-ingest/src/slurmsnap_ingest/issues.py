"""The issue codes: everything odd that the tool can meet in the input.

Each code has a severity and an action. This module is the one home of the codes
(engineering-standards.md §1.1). ``docs/issues.md`` is generated from it. Every row of
``meta.parse_issue`` carries one of these codes.

Nothing odd is logged and forgotten (engineering-standards.md §4). When a stage meets something
it does not expect, it builds an ``Issue`` and hands it to the writer.

The table below is implementation-plan.md §11, written once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Severity = Literal["info", "warning", "error"]


@dataclass(frozen=True)
class IssueCode:
    """One code of the enumeration: what it means and what the tool does about it.

    Attributes:
        code: the snake_case name stored in ``meta.parse_issue.code``.
        severity: ``info``, ``warning`` or ``error``. An ``error`` makes the file ``partial``.
        raised_by: the stage that raises it: ``bundle``, ``header``, ``reader``, ``writer`` or
            ``source module``.
        when: the condition, in one sentence.
        action: what the tool does, in a few words. The default ``Issue.action``.
    """

    code: str
    severity: Severity
    raised_by: str
    when: str
    action: str


def _codes(*codes: IssueCode) -> dict[str, IssueCode]:
    """Index issue codes by their name.

    Args:
        *codes: the codes, in the order they are documented.

    Returns:
        Code name → ``IssueCode``.

    Raises:
        ValueError: a code name repeats.
    """
    by_name = {code.code: code for code in codes}
    if len(by_name) != len(codes):
        raise ValueError("an issue code is declared twice")
    return by_name


ISSUE_CODES: dict[str, IssueCode] = _codes(
    IssueCode("ignored_file", "info", "bundle", "a file name doesn't match the pattern", "skipped"),
    IssueCode("tmp_file", "info", "bundle", "a *.tmp file (a write in progress)", "skipped"),
    IssueCode(
        "duplicate_file",
        "info",
        "writer",
        "the file's SHA-256 is already in the store",
        "linked to the bundle only",
    ),
    IssueCode(
        "ingest_failed",
        "error",
        "writer",
        "an exception while writing the file",
        "rolled back; the file is failed and is retried next time",
    ),
    IssueCode(
        "stamp_mismatch",
        "warning",
        "header",
        "the file-name stamp differs from # captured:",
        "# captured: is used",
    ),
    IssueCode(
        "malformed_header",
        "error",
        "header",
        "a line that doesn't start with # comes before any # exit: line",
        "header cut there",
    ),
    IssueCode(
        "unknown_header_key",
        "info",
        "header",
        "a header key not in the contract",
        "kept in meta.header_line",
    ),
    IssueCode(
        "missing_cluster", "warning", "writer", "no cluster from any fallback", "cluster NULL"
    ),
    IssueCode(
        "nonzero_exit",
        "warning",
        "header",
        "# exit: is not 0",
        "ingested; the views skip the file",
    ),
    IssueCode("header_warning", "warning", "header", "a # warning: line", "ingested"),
    IssueCode(
        "unsupported_format",
        "error",
        "reader",
        "an unknown # format:, or a JSON body without exactly one collection",
        "meta only",
    ),
    IssueCode(
        "unknown_source", "info", "writer", "no source module for the source", "meta and raw only"
    ),
    IssueCode(
        "record_resplit",
        "warning",
        "records",
        "the terminators disagree with the separator count",
        "record re-split",
    ),
    IssueCode(
        "malformed_record",
        "error",
        "records",
        "a stretch can't be split into whole records",
        "kept whole in raw.unsplittable_record",
    ),
    IssueCode(
        "suspect_record",
        "warning",
        "records",
        "a newline in a field that may not hold one",
        "values kept",
    ),
    IssueCode(
        "stray_line",
        "warning",
        "text",
        "a token or line that continues the previous value",
        "appended to that value",
    ),
    IssueCode(
        "duplicate_key",
        "warning",
        "text",
        "a key repeats in one object",
        "last value in core; both in raw",
    ),
    IssueCode(
        "json_errors", "warning", "json", "errors or warnings is not empty", "kept in raw.json_doc"
    ),
    IssueCode(
        "data_parser_unknown",
        "info",
        "source module",
        "a data_parser version the module wasn't checked on",
        "newest mapping used",
    ),
    IssueCode(
        "empty_collection",
        "warning",
        "source module",
        "no items where the source expects some: an idle cluster, or an upstream failure",
        "no core rows",
    ),
    IssueCode(
        "unmapped_field",
        "info",
        "source module",
        "a field, key or JSON path no table maps and no raw-only line lists",
        "kept in raw",
    ),
    IssueCode(
        "missing_field",
        "warning",
        "source module",
        "a mapped field, key or path is missing from the file or item",
        "column NULL (not in this file)",
    ),
    IssueCode(
        "blanked_field",
        "warning",
        "source module",
        "sprio # blanked: lists the specifier",
        "column NULL",
    ),
    IssueCode(
        "unparsed_value",
        "warning",
        "source module",
        "a value doesn't match its column's parser",
        "column NULL; raw keeps it",
    ),
    IssueCode(
        "unknown_tres_type",
        "info",
        "source module",
        "a TRES type not covered by the unit rule",
        "unit = 'unknown'",
    ),
    IssueCode(
        "duplicate_mismatch",
        "warning",
        "source module",
        "a duplicate field differs from its partner",
        "the mapped field wins",
    ),
    IssueCode(
        "derivation_mismatch",
        "warning",
        "source module",
        "a derivable field disagrees with its derivation",
        "kept in raw",
    ),
    IssueCode(
        "provenance_mismatch",
        "warning",
        "source module",
        "a source's Cluster field differs from the file's cluster",
        "the provenance cluster wins",
    ),
    IssueCode(
        "key_conflict",
        "error",
        "source module",
        "a table key repeats within one file",
        "later row kept in raw only",
    ),
    IssueCode(
        "missing_key",
        "error",
        "source module",
        "a key column of a core row is NULL: its field is missing or did not parse",
        "row kept in raw only",
    ),
    IssueCode(
        "tree_gap",
        "warning",
        "source module",
        "sshare: a row's depth grows by more than one, or an account row has no parent row",
        "parent_account NULL",
    ),
    IssueCode(
        "paired_list_mismatch",
        "warning",
        "source module",
        "sacct TRESUsage*: a Node/Task item has no value item for its TRES, or the reverse",
        "the unmatched item is skipped",
    ),
)


@dataclass(frozen=True)
class Issue:
    """One recorded oddity: a code, where it was seen, and what was done.

    Attributes:
        code: a key of ``ISSUE_CODES``.
        detail: what was seen, with the evidence (a count, a name, a value's shape). It may
            quote input, so it can hold real data. It never quotes a whole record.
        field: the field name, text key or JSON path concerned, when one is.
        position: the record, object, item or line number concerned, when one is.
        action: what the tool did. The code's declared action when left empty.
    """

    code: str
    detail: str
    field: str | None = None
    position: int | None = None
    action: str = ""

    def __post_init__(self) -> None:
        """Check the code and fill the default action.

        Raises:
            ValueError: the code is not one of ``ISSUE_CODES``.
        """
        if self.code not in ISSUE_CODES:
            raise ValueError(f"unknown issue code {self.code!r}")
        if not self.action:
            object.__setattr__(self, "action", ISSUE_CODES[self.code].action)

    @property
    def severity(self) -> Severity:
        """The severity the code declares.

        Returns:
            ``info``, ``warning`` or ``error``.
        """
        return ISSUE_CODES[self.code].severity
