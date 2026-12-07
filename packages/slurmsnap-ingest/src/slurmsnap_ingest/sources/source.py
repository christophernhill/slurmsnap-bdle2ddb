"""The ``Source`` record and the ``FileContext``. Each source module declares one ``Source``.

A ``Source`` says what the tool knows about one Slurm command: its name, its body format, the
free-text keys of a text source, and, from milestone M3, its ``core`` tables and the function
that fills them. A ``FileContext`` is what that function receives about the file it reads.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from slurmsnap_ingest.columns import Table
from slurmsnap_ingest.header import Header
from slurmsnap_ingest.issues import Issue


@dataclass
class FileContext:
    """What a source module knows about the file it turns into ``core`` rows.

    Attributes:
        file_id: the file's id in ``meta.source_file``.
        captured_at: the file's capture time, UTC.
        cluster: the cluster after the fallback rule, or None.
        header: the parsed header.
        body: the body bytes, for the few rules that look at the body as a whole.
        issues: the issues the module raises. It appends to this list.
    """

    file_id: int
    captured_at: datetime
    cluster: str | None
    header: Header
    body: bytes
    issues: list[Issue] = field(default_factory=list)


#: A row for one table: the table's name and the column values.
TableRow = tuple[str, dict[str, Any]]

#: The function that turns a file's body into ``core`` rows. The body is the reader's output for
#: the source's format: a ``RecordsBody``, a list of ``TextObject``, a ``ConfigBody`` or a
#: ``JsonDoc``.
RowsFunction = Callable[[FileContext, Any], Iterator[TableRow]]


@dataclass(frozen=True)
class Source:
    """What the tool knows about one source.

    Attributes:
        name: the source name as it appears in file names, for example ``scontrol-node``.
        format: the body format the source writes: ``records``, ``text`` or ``json``.
        free_text_keys: for a text source, the keys whose value is the rest of the line
            (AGENTS.md §4.4). Upstream hardcodes this list. So does the source module, once.
        tables: the source's ``core`` tables, parents first. Empty until the source has a
            module with declarations.
        rows: the function that fills the tables, or None while the source has no declarations.
        tested_data_parsers: for a JSON source, the ``data_parser`` versions the declarations
            were checked on.
    """

    name: str
    format: str
    free_text_keys: frozenset[str] = frozenset()
    tables: tuple[Table, ...] = ()
    rows: RowsFunction | None = None
    tested_data_parsers: frozenset[str] = frozenset()

    def multiline_fields(self) -> frozenset[str] | None:
        """List the source fields whose values may hold a newline, for the records reader.

        The set comes from the ``Column`` declarations. There is no separate list (D-015).

        Returns:
            The field names, or None while the source has no declarations, which skips the
            newline check.
        """
        if not self.tables:
            return None
        return frozenset(
            column.source
            for table in self.tables
            for column in table.columns
            if column.multiline and column.source
        )
