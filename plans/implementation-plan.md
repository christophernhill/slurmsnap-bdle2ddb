# Implementation plan: from snapshot bundles to the DuckDB store

This is the plan for writing the Python code that:
- reads snapshot bundles;
- regularizes every value (types, units, sentinels, lists, ids);
- writes the DuckDB store that downstream tools read.

The **what** of the store, table by table, is in [`tables/`](tables/README.md). This document
is the **how**: the architecture, interfaces, parsers, readers, source modules, store
mechanics, CLI, tests, milestones and risks. Its status is in [`README.md`](README.md), the one
place that carries one.

**Read first:**
- [`../docs/engineering-standards.md`](../docs/engineering-standards.md): how every line of
  this plan, and of the code written from it, is held to account. Binding (D-022);
- `../AGENTS.md`: the rules, which this plan doesn't repeat;
- [`tables/README.md`](tables/README.md): the frozen conventions;
- [`evidence/field-profiles.md`](evidence/field-profiles.md): what the input actually holds.

**How this plan is written.** It states requirements and interfaces, and it names the one
module that will own each fact (`engineering-standards.md` §1.1). Where a number or a mechanism
can only be settled by running code, it says so and names the milestone that settles it,
rather than guessing a figure that would then be implemented as written.

## Contents

1. [Purpose, inputs and decisions](#1-purpose-inputs-and-decisions)
2. [Architecture](#2-architecture)
3. [Key interfaces](#3-key-interfaces)
4. [Declarations: Column, Table, shapes](#4-declarations-column-table-shapes)
5. [Value parsers and profiles](#5-value-parsers-and-profiles)
6. [Body readers](#6-body-readers)
7. [Source modules](#7-source-modules)
8. [The store](#8-the-store)
9. [Views](#9-views)
10. [Command-line tool](#10-command-line-tool)
11. [Issue codes](#11-issue-codes)
12. [Testing](#12-testing)
13. [Sizing](#13-sizing)
14. [Milestones](#14-milestones)
15. [Risks and TO VERIFY](#15-risks-and-to-verify)

## 1. Purpose, inputs and decisions

**Input contract.** The snapshot file contract, as summarized in `../AGENTS.md` §4. Its
authoritative text is upstream, in `../../scripts/AGENTS.md` §4 and
`../../scripts/snapshot-plans/README.md` ("File layout", "Text parse rule"). The code depends on
that contract only, never on the scripts (`../AGENTS.md` §3.1).

**Output contract.** The store: the `meta`, `raw` and `core` schemas, plus the views in `core`,
as specified in `tables/`. Downstream depends on the store only (`../AGENTS.md` §3.2).

**Decisions** are in `../docs/decisions.md`, which is their one home. D-001 to D-028 are
decided (D-002, D-011 and D-019 superseded). This plan says which decision it relies on
wherever that matters. The one that shapes the store most: a store holds **one** snapshot
bundle, and nothing is merged across bundles (D-028).

## 2. Architecture

### 2.1 Layout

```
pyproject.toml                         uv workspace root: ruff, pyright and pytest settings; dev group
packages/
  slurmsnap-common/                    shared with downstream (D-004); never imports slurmsnap_ingest
    pyproject.toml
    src/slurmsnap_common/
      values/                          stdlib only, no I/O (§5)
        sentinels.py                   the value profiles and the placeholder numbers: one home (D-015)
        text.py  numbers.py  times.py  sizes.py  tres.py  hostlist.py  names.py  jobref.py
        states.py  reasons.py  dependency.py  jsonvals.py  config.py
      store.py                         SCHEMA_VERSION, schema/table/view names, open_store() (§8.9)
  slurmsnap-ingest/
    pyproject.toml
    src/slurmsnap_ingest/
      bundle.py                        find snapshot files in a directory, tarball or single file (§6.1)
      header.py                        the header block (§6.2)
      bodies/records.py                records reader: split, check, re-split, newline check (§6.3)
      bodies/text.py                   scontrol text reader, and the config variant (§6.4)
      bodies/jsondoc.py                JSON reader: the document and its items (§6.5)
      columns.py                       Column, Table, RawOnly, the shared columns, the shape
                                       functions (§4)
      sources/__init__.py              the Source record and SOURCES, a plain dictionary by name
      sources/squeue.py  sprio.py  sshare.py  sacct.py
      sources/scontrol_node.py  scontrol_partition.py  scontrol_reservation.py
      sources/scontrol_config.py  scontrol_job.py  sacctmgr_assoc.py  sacctmgr_qos.py
      sources/sacctmgr_limits.py       the JSON path → limit name dictionary, shared by assoc and qos
      sources/build.py                 builds core rows from the declarations: parse, pair, children,
                                       unmapped and missing fields, key conflicts
      store/migrations/NNNN_*.sql      checked-in DDL (§8.2)
      store/migrate.py                 applies the migrations, records them in meta.schema_version
      store/ddl.py                     DDL and catalog rows from the Table declarations; the
                                       --new-migration and --schema-doc developer commands
      store/schema_doc.py              renders docs/schema.md from the declarations
      store/writer.py                  transactions, bulk loading, raw column evolution (§8)
      store/rebuild.py                 raw rows → reader output, for rebuilding core (§8.6)
      store/views.py                   view definitions (§9)
      issues.py                        the issue codes (§11)
      cli.py                           check | ingest | describe | rebuild (§10)
tests/
  values/  bodies/  sources/  store/  integration/
  make_snapshot.py                     make_snapshot(), make_bundle(): the one way tests build input (§12.2)
  reference_data/<source>/<case>.json  input → expected rows, one case per file (§12.3, D-018)
  reference_data/README.md             the synthetic vocabulary
tools/
  profile_bundle.py                    measures a bundle; writes plans/evidence/field-profiles.md
  check_plans.py                       the §12.6 checks on plans/tables/; deleted at M4
  check_docstrings.py                  every function's docstring has its sections (standards §5); runs as a test
docs/                                  engineering-standards.md, decisions.md; schema.md and issues.md, generated (§4.3)
plans/                                 this plan, the evidence, the table files
```

### 2.2 Dependency direction

```
bundle ──► header ──► body reader ──► source module ──► writer ──► DuckDB
                                         │
                                         └──► slurmsnap_common.values (pure parsers)
```

- **Body readers** know the three formats only. They never see a source name or a field name.
- **Source modules** know Slurm's fields and print forms. They never touch DuckDB. Each takes
  **exactly one input type**, its body reader's output, and yields `(table, row)` pairs and
  issues.
- **The writer and `slurmsnap_common.store`** are the only modules that import `duckdb`.
- **Rebuilding `core` from `raw`** (§8.6) does not give the source modules a second input. Three
  small functions in `store/rebuild.py` turn `raw` rows back into reader output: `raw.<source>`
  rows → `Record`s, `raw.text_kv` → `TextObject`s, `raw.json_item` → a `JsonDoc`. Nothing else
  changes.

### 2.3 What happens to one file

1. `bundle.py` yields a `SnapshotFile`: the name, source, stamp, SHA-256 and decompressed
   bytes.
2. The writer opens a transaction.
   - If the SHA-256 is already in `meta.source_file`, it links the file to this bundle, records
     `duplicate_file`, and stops.
3. `header.py` parses the header block. The writer inserts `meta.source_file`, with status
   `ingesting`, and `meta.header_line`.
4. The body reader chosen by `# format:` produces records, objects or items, plus issues.
   - The writer inserts the `raw` rows and `meta.source_field`.
5. The source module for the source, if there is one, turns the reader's output into `core`
   rows, plus issues.
6. The writer inserts the `core` rows in bulk and `meta.parse_issue`, sets the file's status
   (`ok`, `partial`, `unsupported` or `failed`), and commits.
7. **On an exception:** roll back, then record the file as `failed` with its issue, in a small
   second transaction. A failure is visible in the store; it is never silent.

## 3. Key interfaces

Typed signatures. They are fixed by this plan; the implementation may add fields, but not
change the meaning of these. Names follow `engineering-standards.md` §3.

```python
# slurmsnap_ingest/bundle.py
@dataclass(frozen=True)
class SnapshotFile:
    origin: str               # directory path, "archive.tgz!member", or a file path
    name: str                 # base name: "scontrol-node-20261114T034712Z.txt.gz"
    source: str               # "scontrol-node"
    stamp: str                # "20261114T034712Z"
    sha256: str               # of the compressed file's bytes
    compressed: bytes         # as stored; decompress() runs inside the file's transaction, so a
                              # corrupt file fails alone and is recorded as such


def find_files(path: Path) -> Iterator[SnapshotFile | Issue]: ...


# slurmsnap_ingest/header.py
@dataclass(frozen=True)
class HeaderLine:
    line_no: int  # 1-based line in the decompressed file
    key: str | None  # None for "#   …" command continuation lines
    value: str
    text: str  # the line exactly


@dataclass(frozen=True)
class Header:
    lines: tuple[HeaderLine, ...]
    captured: datetime  # UTC
    host: str
    cluster: str | None  # None when "# cluster:" is empty
    slurm: str
    command: str  # verbatim, continuation lines joined with "\n"
    format: str  # "records" | "text" | "json" | anything else
    exit_status: int | None
    extra: dict[str, str]  # the source-specific keys, in order (times, window, names, …)
    body_offset: int  # byte offset of the body in SnapshotFile.data


def parse_header(data: bytes) -> tuple[Header, list[Issue]]: ...


# slurmsnap_ingest/issues.py
@dataclass(frozen=True)
class Issue:
    code: str  # §11
    severity: Literal["info", "warning", "error"]
    detail: str
    field: str | None = None  # field name, text key or JSON path
    position: int | None = None  # record_no, object_no, item_no or line_no
    action: str = ""  # what the code did: "re-split", "kept whole in raw", "set NULL", …


# slurmsnap_ingest/bodies/*.py
@dataclass(frozen=True)
class Record:
    record_no: int  # 1-based, after re-splitting
    fields: tuple[str, ...]


@dataclass(frozen=True)
class UnsplittableStretch:
    record_no: int            # the first record number the stretch takes
    record_no_last: int       # the last one: the stretch covers that many terminated records
    text: str                 # the bytes, separators and terminators included


@dataclass
class RecordsBody:
    header: tuple[str, ...]
    records: list[Record]     # one file's body fits in memory (§13), so a list, not an iterator
    unsplittable: list[UnsplittableStretch]
    issues: list[Issue]


@dataclass(frozen=True)
class TextPair:
    line_no: int
    ord: int  # position of the pair on its line
    key: str
    value: str


@dataclass(frozen=True)
class TextObject:
    object_no: int
    kind: str  # "NodeName" | "PartitionName" | "ReservationName"
    name: str
    pairs: tuple[TextPair, ...]


@dataclass(frozen=True)
class ConfigBody:
    as_of: int | None  # "Configuration data as of <epoch>"
    settings: tuple[tuple[str, int, str, str], ...]  # (section, line_no, key, value)
    status: tuple[tuple[int, str], ...]  # (line_no, text)


@dataclass
class JsonDoc:
    document: dict            # everything except the collection
    collection: str | None    # "jobs" | "associations" | "qos"; None when there was not exactly one
    items: list[dict]
    data_parser: str | None   # document["meta"]["plugin"]["data_parser"]
    leaf_paths: list[str]     # every path of the items, as tools/profile_bundle.py counts them


def read_records(body: bytes, multiline_fields: frozenset[int]) -> RecordsBody: ...
def read_text(
    body: str, free_text_keys: frozenset[str]
) -> tuple[list[TextObject], list[Issue]]: ...
def read_config(body: str) -> tuple[ConfigBody, list[Issue]]: ...
def read_json(body: bytes) -> tuple[JsonDoc, list[Issue]]: ...


# slurmsnap_ingest/sources/__init__.py
@dataclass(frozen=True)
class FileContext:
    file_id: int
    captured_at: datetime
    cluster: str | None
    header: Header
    issues: list[Issue]  # source modules append to it


Body = RecordsBody | list[TextObject] | ConfigBody | JsonDoc


@dataclass(frozen=True)
class Source:
    name: str  # "squeue"
    format: str  # "records" | "text" | "json"
    tables: tuple[Table, ...]  # §4
    rows: Callable[[FileContext, Body], Iterator[tuple[str, dict[str, object]]]]
    free_text_keys: frozenset[str] = (
        frozenset()
    )  # text sources: the keys whose value is the rest of the line
    tested_data_parsers: frozenset[str] = (
        frozenset()
    )  # json sources: the versions this module was checked on

    def multiline_fields(self, header_row: tuple[str, ...]) -> frozenset[int]:
        """Positions of the fields whose Column is declared multiline=True. Derived, never listed."""


SOURCES: dict[
    str, Source
]  # one entry per sources/<source>.py; filled by plain assignment, no decorators


# slurmsnap_ingest/store/writer.py
@dataclass
class RowBlock:
    table: str  # "core.squeue_job"
    columns: dict[str, list]  # column -> values, in Table column order

    def to_arrow(self) -> "pyarrow.Table": ...


# slurmsnap_common/store.py
SCHEMA_VERSION: tuple[int, int]  # (major, minor)


class StoreLockedError(Exception): ...


class StoreVersionMismatchError(Exception): ...


def open_store(
    path: str | Path, *, read_only: bool = True, wait_seconds: float = DEFAULT_WAIT_SECONDS
) -> "duckdb.DuckDBPyConnection": ...
```

## 4. Declarations: Column, Table, shapes

### 4.1 One declaration per column

A source module is mostly declarations: plain dataclasses, one per column and one per table,
with real function references for the parsers. There is no mini-language of verbs to learn.
Three nouns cover every case.

```python
@dataclass(frozen=True)
class Column:
    name: str  # "submit_at"
    type: str  # tables/README §2 vocabulary: "BIGINT", "TIMESTAMP", …
    source: str | None  # header field, text key or JSON path ("a.b[].c"); None when derived
    parse: Parser | None  # a function from slurmsnap_common.values, or None to copy the text
    profile: ValueProfile  # which words mean NULL / unlimited (§5.1)
    unit: str | None  # "seconds", "bytes", "count", "UTC", "row", None
    null_means: str  # tables/README §7 phrases
    description: str  # becomes the catalog description and the schema doc
    nullable: bool = True  # False only for provenance, position, key and shape columns (D-029)
    take: str | None = None  # for parsers that return a record: which field, e.g. "detail"
    derive: Callable[[dict], object] | None = None  # computed from the parsed row; a named function
    paired: tuple[str, ...] = ()  # the "_unlimited" / "_printed" columns this source also fills
    multiline: bool = False  # the printed value may hold a raw newline (comments, commands, paths)
    optional: bool = (
        False  # Slurm prints the field only when set: NULL is "not set", no missing_field
    )
    placeholders: frozenset[int] = frozenset()  # NO_VAL-style numbers, named in sentinels.py


@dataclass(frozen=True)
class RawOnly:
    source: str  # "SCT"
    reason: str  # "derivable" | "duplicate" | "provenance" | "not meaningful"
    check: Callable[[dict, str], bool] | None = None  # the invariant; a named function


@dataclass(frozen=True)
class Table:
    name: str  # "core.squeue_job"
    source: str
    grain: str  # "one row per job or array task"
    key: tuple[str, ...]  # within a file
    position_column: str  # "record_no" | "object_no" | "item_no"
    columns: tuple[Column, ...]
    parent: "Table | None" = None
    raw_only: tuple[RawOnly, ...] = ()
```

Examples, as they will look in `sources/squeue.py`:

```python
Column("submit_at", "TIMESTAMP", source="SubmitTime", parse=epoch, profile=TIME,
       unit="UTC", null_means="not set", description="When the job was submitted.")
Column("reason", "VARCHAR", source="Reason", parse=reason, take="code", profile=TEXT,
       unit=None, null_means="not set", description="The pending reason code, e.g. Priority.")
Column("reason_detail", "VARCHAR", source="Reason", parse=reason, take="detail", profile=TEXT, ...)
Column("comment", "VARCHAR", source="Comment", parse=text, profile=TEXT, multiline=True, ...)
Column("array_job_id", "BIGINT", source="ArrayJobId", parse=integer, profile=NUMBER,
       derive=array_job_id_or_null, ...)   # NULL for a plain job; the function's docstring says why
RawOnly("SCT", reason="derivable", check=sct_matches_sockets_cores_threads)
```

### 4.2 The cases, and how each is declared

| Case | Example | Declared as |
|---|---|---|
| one field → one column | `SubmitTime` → `submit_at` | one `Column` |
| one field → several columns | `Reason` → `reason`, `reason_detail`, `reason_printed` | one `Column` per output, each naming the same `source` and the field it takes (`take=`). The parser runs once per row; the module caches the result |
| several fields → one child row | sacct's 16 `TRESUsage*` fields → one usage row per TRES | a short, named function in `sources/sacct.py`, with a docstring. It is the only case of its kind and does not get a generic combinator |
| one field → child rows | `tres-alloc` → `squeue_job_tres` rows with `kind='alloc'` | a shape function call (§4.4): `tres_table(parent, lists={"alloc": ("tres-alloc", tres_list), …})` |
| derived from other columns | `array_job_id` NULL for a plain job; `partition` from the list | `derive=` a named function; the rule is in its docstring and in the table file |
| across rows | sshare `parent_account` from the row order | a function in `sources/sshare.py`, named in the table file |
| JSON path | `limits.max.tres.per.user[]` | `source="limits.max.tres.per.user[]"`; dots for keys, `[]` for list items |
| raw-only | squeue `SCT` | `RawOnly("SCT", reason="derivable", check=…)`; the check becomes an invariant (§12.4) |

**JSON specifics:**
- **Wrappers** `{set, infinite, number}` are handled by `json_number`, never by hand.
- **Paths that moved between data_parser versions:** a `Column` may carry
  `aliases={"data_parser/v0.0.44": "a.old"}`. A module lists the versions it was checked on
  (`tested_data_parsers`). Any other version is read with the newest mapping and records
  `data_parser_unknown`.

### 4.3 What the declarations generate

From one set of `Table` declarations, and nothing else:
1. **DDL:** `CREATE TABLE` statements, columns in declaration order, provenance columns first.
   They are compared with the checked-in migrations (§8.2).
2. **The loader:** row dicts are checked against the columns, then collected into `RowBlock`s.
3. **`meta.column_catalog` and `meta.table_catalog`,** written by the migration that creates
   each table.
4. **`docs/schema.md`:** the schema reference, one section per table, with the `kind` values
   from each shape call site.
5. **`docs/issues.md`,** from `issues.py`.

**Ownership (D-017).** While a table has no source module, its markdown file in `tables/` owns
its column list. When the module is written, the module owns it, the markdown column table is
replaced by a pointer to `docs/schema.md`, and the rest of the markdown stays. No test compares
the two. The one staleness check: regenerating `docs/schema.md` and `docs/issues.md` produces
no diff (§12.5).

### 4.4 Shape functions

Five child-table shapes recur (`tables/shapes/`, D-023). Each is one function in `columns.py`
that builds a `Table` from a parent and the source fields:

```python
def tres_table(parent: Table, lists: dict[str | None, tuple[str, Parser]]) -> Table: ...
def node_list_table(parent: Table, lists: dict[str | None, str]) -> Table: ...
def name_list_table(
    parent: Table,
    value_column: str,
    lists: dict[str | None, str],
    profile: ValueProfile = TEXT,
    negation: str | None = None,
) -> Table: ...
def partition_list_table(parent: Table, source: str) -> Table: ...
def dependency_table(parent: Table, source: str) -> Table: ...
```

The `lists` dictionary at the call site is the one home of that table's `kind` values and their
source fields. A key of `None` means one list and no `kind` column. The shape file documents
the columns once; the call site and the parent file's §14 say what differs. The limit variant of the
TRES table (`limit_name`, `json_path`) is a flag on `tres_table`, used by the two sacctmgr
modules, which share `sources/sacctmgr_limits.py` for the path → name map.

## 5. Value parsers and profiles

`slurmsnap_common.values`: pure functions, standard library only, no I/O (`../AGENTS.md` §3.3).
The names are frozen in `tables/README.md` §11. Each parser's docstring carries its
input → output examples (the table in §5.2), so that the documentation and the test cases are
the same text.

### 5.1 Value profiles and placeholders (`sentinels.py`)

This file is the one home of every word and number that means "no value" (D-015,
`engineering-standards.md` §1.1).

```python
@dataclass(frozen=True)
class ValueProfile:
    name: str
    null_words: frozenset[str]
    unlimited_words: frozenset[str] = frozenset()

    def with_nulls(self, *words: str) -> "ValueProfile": ...  # a visible, rare departure
    def without_nulls(self, *words: str) -> "ValueProfile": ...
    def with_unlimited(self, *words: str) -> "ValueProfile": ...  # sshare LevelFS prints "inf"


NAME = ValueProfile("NAME", null_words=frozenset({""}))
TEXT = ValueProfile(
    "TEXT",
    null_words=frozenset(
        {
            "",
            "(null)",
            "N/A",
            "n/a",
            "NA",
            "None",
            "NONE",
            "NotSet",
            "NOT_SET",
            "Unknown",
            "UNKNOWN",
        }
    ),
)
NUMBER = ValueProfile("NUMBER", null_words=frozenset({"", "N/A", "*"}))
LIMIT = ValueProfile(
    "LIMIT", null_words=NUMBER.null_words, unlimited_words=frozenset({"UNLIMITED", "INFINITE"})
)  # counts that can be unlimited
TIME = ValueProfile("TIME", null_words=frozenset({"", "N/A", "None", "NONE", "Unknown"}))
DURATION = ValueProfile(
    "DURATION",
    null_words=frozenset({"", "INVALID", "N/A", "None", "NONE"}),
    unlimited_words=frozenset({"UNLIMITED", "INFINITE"}),
)
SIZE = ValueProfile(
    "SIZE", null_words=frozenset({"", "N/A"}), unlimited_words=frozenset({"UNLIMITED", "INFINITE"})
)

# Slurm's NO_VAL-style placeholders. Each has a name because each has a meaning.
NO_VAL = frozenset({4294967294, 65534, 18446744073709551614})  # "not set"
INFINITE_NUMBERS = frozenset({4294967295, 65535, 18446744073709551615})  # "unlimited"
THREAD_SPEC_NONE = frozenset({32766})  # TO VERIFY against the Slurm source (§15)

# scontrol-job prints a far-future end_time for a pending job with no estimate (upstream C07).
NO_ESTIMATE_AFTER = datetime(2100, 1, 1, tzinfo=timezone.utc)  # TO VERIFY the exact placeholder
```

The word lists above are the starting point. Milestone 2 settles them against the evidence
file, which lists every sentinel class seen per field, and records any change in the file's
docstring with its evidence. A column that needs a different set says so in its own
declaration (`profile=NUMBER.without_nulls("*")`); that is rare, and it is information.

**Common behaviour of every parser:**
- A word in the profile's `null_words` gives `None`; a word in `unlimited_words` gives
  (`None`, unlimited = `True`). Every numeric parser (`integer`, `real`, `minutes_s`,
  `duration_s`, `size_bytes`) returns the flag; a column whose profile has no unlimited words
  ignores it.
- A value that matches nothing raises `ValueError`. The source module catches it, sets the
  column NULL, and records `unparsed_value`. `raw` keeps the original.
- A parser never consults a global list. There is none.

### 5.2 The parsers

| Parser | Accepts | Returns | Examples (input → output) |
|---|---|---|---|
| `text(value, profile)` | any string | `str \| None` | `"abc"` → `"abc"`; `"(null)"` with `TEXT` → `None`; `""` → `None`; `"unlimited"` with `NAME` → `"unlimited"` |
| `integer(value, profile, placeholders=…)` | `-?\d+` | `(int \| None, unlimited: bool)` | `"42"` → 42; `"-5"` → -5; `"4294967294"` with `placeholders=NO_VAL` → `None`; `"*"` with `NUMBER` → `None`; `"1.5"` → `ValueError` |
| `real(value, profile)` | `-?\d+(\.\d+)?([eE][-+]?\d+)?` | `(float \| None, unlimited: bool)` | `"0.0500000"` → 0.05; `"2.3e-10"` → 2.3e-10; `"inf"` with `NUMBER + unlimited {"inf"}` → (`None`, `True`) |
| `boolean(value, true_words, false_words)` | the listed words exactly | `bool \| None` | `"1"` with `{"1"}`, `{"0"}` → `True`; `"Yes"` with `{"Yes"}`, `{"No"}` → `True`; `"maybe"` → `ValueError` |
| `epoch(value, profile, zero_is_null=False, no_estimate_after=None)` | epoch seconds | `datetime \| None` (UTC) | `"1800000000"` → 2027-01-15T08:00:00Z; `"N/A"` with `TIME` → `None`; `"0"` with `zero_is_null` → `None`; a value after `no_estimate_after` → `None` |
| `duration_s(value, profile)` | `M:SS`, `H:MM:SS`, `D-H:MM:SS`, each optionally `.fff` | `(int \| float \| None, unlimited: bool)` | `"0:00"` → 0; `"5:00"` → 300; `"13:56:27"` → 50187; `"3-00:00:00"` → 259200; `"1-03:52:54"` → 100374; `"00:01.234"` → 1.234; `"UNLIMITED"` → (`None`, `True`); `"INVALID"` → (`None`, `False`) |
| `minutes_s(value, profile)` | an integer, or digits | `(int \| None, unlimited: bool)` | `2880` → 172800; `"UNLIMITED"` with `DURATION` → (`None`, `True`) |
| `size_bytes(value, profile, bare)` | `\d+(\.\d+)?[KMGTPE]?` | `(int \| None, unlimited: bool)` | `"4G"` → 4294967296; `"500M"` → 524288000; `"64.50G"` → 69256347648; `"2T"` → 2199023255552; `"248000"` with `bare=MiB` → 260046848000; `"123456"` with `bare=B` → 123456 |
| `tres_list(value, context)` | `type[/name]=value[,…]` | `list[TresItem]` | `"cpu=2,mem=4G,node=1,billing=2,gres/gpu:l40s=1"` → 5 items, `mem` → 4294967296 `bytes`, `gres`/`gpu:l40s` → 1 `count`; `"fs/disk=0"` → `fs`/`disk`; `context="usage"`: `"cpu=00:01:02"` → 62 `seconds`, and a bare number under `--noconvert` is accepted too (TO VERIFY, `core.sacct_step.md`); `context="minutes"` → `tres_minutes`; `context="text"` → values kept as text (sacct `…Node`/`…Task`); `context="billing_weight"`: `"CPU=1.0,Mem=0.25G,GRES/gpu=4.0"` → types folded to lower case, `mem` normalized to per GiB, unit `weight`. The default context is `alloc` |
| `tres_spec(value, context)` | `type/name[:sub]:count[,…]`, node `Gres` `name:sub:count(S:…)` | `list[TresItem]` | `"gres/gpu:l40s:1"` → `gres`/`gpu:l40s` 1; `"gres/gpu:8"` → `gres`/`gpu` 8; `"gpu:l40s:4(S:0-1)"` → `gres`/`gpu:l40s` 4, printed kept |
| `json_tres(items, context)` | `[{type, name, id, count}]` | `list[TresItem]` | `{"type": "mem", "name": "", "id": 2, "count": 262144}` → `mem`, `tres_name` `None`, 274877906944 `bytes`, printed `mem=262144` |
| `hostlist(value)` | `prefix[ranges]suffix[,…]` | `list[str]` | `"n[001-003,7],m4"` → `n001`, `n002`, `n003`, `n7`, `m4`; `"a[1-2]-x"` → `a1-x`, `a2-x`; `""` → `[]`; an unbalanced `[` → `ValueError` |
| `name_list(value, profile, all_word="ALL", negation=None)` | `a,b,-c` | `(list[(name, negated)], is_all)` | `"ALL"` → (`[]`, `True`); `"alice,-bob"` with `negation="-"` → (`[(alice, False), (bob, True)]`, `False`) |
| `job_ref(value)` | `N`, `N_k`, `N_[spec]`, `N_*`, `N+M`, each with an optional `.step` | `JobRef` | `"1001"` → job_ref `1001`, job_id 1001; `"1002_3"` → array 1002, task 3; `"1002_[4-11%2]"` → job_ref `1002` (D-020), range `4-11`, throttle 2; `"1002_*"` → all tasks; `"1001.batch"` → step_name `batch`, step_id `None`; `"1001.0"` → step_name `0`, step_id 0; `"1003+1"` → het 1003, offset 1 |
| `array_spec(value)` | `a-b[:s]`, `a,b,c`, each with an optional `%t` | `(range, throttle)` | `"4-11%2"` → (`"4-11"`, 2); `"1,3,7"` → (`"1,3,7"`, `None`); `"0-99:3"` → (`"0-99:3"`, `None`) |
| `exit_code(value)` | `\d+:\d+` | `(code, signal)` | `"0:0"` → (0, 0); `"0:15"` → (0, 15); `"1:0"` → (1, 0). Docstring: a two-digit signal makes the value look like `M:SS`; this is never a duration |
| `state(value)` | `BASE[+FLAG…]`, `BASE by UID`; a JSON list | `State(base, flags, extras, printed)` | `"MIXED+DRAIN"` → `MIXED`, [`DRAIN`]; `"CANCELLED by 1001"` → `CANCELLED`, cancelled_by_uid 1001; `["PENDING", "REQUEUED"]` → `PENDING`, [`REQUEUED`] |
| `reason(value, profile, mode)` | job: `Code`, `Code, detail`, `Code text`; node: `text [user@epoch]` | `Reason(text, code, detail, user, at, printed)` | `"ReqNodeNotAvail, Reserved for maintenance"` → text as printed, code `ReqNodeNotAvail`, detail `Reserved for maintenance`; `"Not responding [slurm@1800000000]"` with `mode="node"` → text `Not responding`, code and detail `None`, user `slurm`, at 2027-01-15T08:00:00Z; `"Not responding"` with `mode="node"` → text only, no issue |
| `dependency(value)` | `type:target[+delay](state)`, joined by `,` (all) or `?` (any); `singleton` | `(list[DependencyItem], is_any)` | `"afterok:1001(unfulfilled)"` → 1 item; `"afterany:1001(unfulfilled),afterok:1002_*(unfulfilled)"` → 2 items, the second for all tasks; `"after:1001+10(unfulfilled)"` → delay 600 s; mixing `,` and `?` → `ValueError` |
| `json_number(wrapper, placeholders=…)` | `{set, infinite, number}` | `(value, unlimited)` | `{"set": true, "infinite": false, "number": 5}` → (5, `False`); `{"set": false, "infinite": true, "number": 0}` → (`None`, `True`), because `infinite` is checked before `set`; `{"set": false, "infinite": false, "number": 0}` → (`None`, `False`) |
| `json_value(value, placeholders=…)` | a JSON scalar | the value, or `None` | `""` → `None`; `32766` with `placeholders=THREAD_SPEC_NONE` → `None` |
| `config_seconds(value, profile)` | `N sec`, `N min`, a bare number of seconds, `[D-]HH:MM:SS`, `UNLIMITED`, `NONE` | `(int \| None, unlimited: bool)` | `"0 sec"` → 0; `"30 min"` → 1800; `"UNLIMITED"` → (`None`, `True`). The config module's `TYPED_KEYS` dictionary maps each typed key to this or to `config_boolean`; sub-second units stay untyped |
| `config_boolean(value)` | `yes`/`no` in any of Slurm's spellings | `bool \| None` | `"yes"` → `True`; `"NO"` → `False` |

`TresItem` = (`tres_type`, `tres_name`, `tres_id`, `value`, `unit`, `printed`, `raw_value`).

`DependencyItem` = (`dep_type`, `target_job_ref`, `target_job_id`, `target_array_task_id`,
`target_all_tasks`, `delay_s`, `dep_state`, `printed`).

## 6. Body readers

### 6.1 Finding files

- **Directory:** list the regular files. **Tarball:** stream its members with `tarfile`, never
  extract, take regular files only, never follow links (`../AGENTS.md` §4.1). **Single
  file:** use as is.
- **Names** must match the pattern in `../AGENTS.md` §4.1; `bundle.py` is its home in code.
  - `*.tmp` files: `tmp_file` (info);
  - anything else: `ignored_file` (info).
- **SHA-256** of the compressed bytes. Decompress in memory, one file at a time (§13).

### 6.2 The header block

The header is every line up to and including the first `# exit:` line (`../AGENTS.md` §4.2).
- **Missing `# exit:`:** if a line that doesn't start with `#` comes before any `# exit:`
  line, record `malformed_header` and end the header just before that line.
- **Keys:** parse `# key: value`. `#   …` lines continue `# command:`.
- **`captured`** is authoritative. Record `stamp_mismatch` if the file-name stamp disagrees.
- **Recorded on `meta.source_file`:** `exit` → `nonzero_exit` (warning) when it isn't 0;
  `warning` → `header_warning`.
- **Unknown keys** → `unknown_header_key` (info). They are kept in `meta.header_line`.

### 6.3 Records

**Input:** the body bytes, and the positions of the fields that **may** hold a newline. That
set is derived by the source module from its `Column` declarations: the columns declared
`multiline=True` (§4.1). Which words mean NULL and whether a value may span lines are two
different facts, so the flag is separate from the profile: `job_name` is a `NAME` that may
hold a newline. There is no hand-written list of multiline fields, and the reader does not
know the field names.

1. **Header row:** the bytes before the first `\x1e\n`, split on `\t\x1f`. `want` = the number
   of fields − 1.
2. **Fast path:** split the rest on `\x1e\n`. If every record has `want` separators, yield
   them, and go to step 5.
3. **Re-split:** from the first wrong record on:
   - walk the physical lines, treating `\x1e\n` as a line break but **keeping the `\x1e` byte
     in the value it ends up in**, so that `raw` still reproduces the body byte for byte;
   - add each line's separator count (a line without one adds 0) until the sum reaches `want`,
     then end the record there;
   - every record from the first wrong one on gets a `record_resplit` issue (warning): the
     file's terminators cannot be trusted from that point. This is `../AGENTS.md` §4.3;
     upstream's pre-2026-11-13 sacct files need it;
   - bytes that are not UTF-8 make the file fail (`ingest_failed`), rather than being replaced
     silently; no such file has been seen.
4. **Leftovers:** a stretch that never reaches `want` is kept whole in
   `raw.unsplittable_record` with a `malformed_record` issue (error). A count above `want` can't
   happen after a re-split, since a record ends as soon as it reaches `want`; if it does, the
   stretch is kept whole too.
5. **Newline check:** a record with a `\n` in a field that may not hold one gets
   `suspect_record` (warning), and its values are kept as they are. This is how a newline inside
   the last field shows itself (`../AGENTS.md` §9).

`record_no` counts the records after re-splitting, from 1.

### 6.4 Text

**node, partition, reservation:** the upstream "Text parse rule", as in `../AGENTS.md` §4.4.
- **Free-text keys** are a constant in each text source's module (`FREE_TEXT_KEYS`), passed to
  the reader. Today: node `OS`, `Reason`, `Comment`, `Extra`; reservation `Comment`; partition
  none. The module is their one home; this sentence is a pointer.
- **Trailing spaces** are stripped.
- **A token without `=`,** or an unindented line that isn't an object start, continues the
  previous value and records `stray_line` (warning). *(example: none in any text file)*
- **A key that repeats in one object** records `duplicate_key`, and the last value wins in
  `core`. `raw.text_kv` keeps both.
- **`No reservations in the system`** means zero objects, with no issue.

**config:**
- `Configuration data as of <epoch>` → `as_of`;
- `^(\S+)\s*=\s?(.*)$` → a setting in the current section (C10's rule; the value may contain
  `=` and spaces);
- a line ending in `:` with no `=` → a new section; the first is `main`;
- anything else (e.g. `Slurmctld(primary) at <host> is UP`) → a status line.

### 6.5 JSON

- **Parse** the body with `json.loads`. The collection is the one top-level list other than
  `errors` and `warnings`. If there are none or several, record `unsupported_format`.
- **`errors` or `warnings`** not empty → `json_errors` (warning). They are kept in
  `raw.json_doc`.
- **The data_parser version** comes from `meta.plugin.data_parser`.
- **Memory:** §13.

## 7. Source modules

One section per source: the tables it fills, its grain and key, and the logic that isn't a
plain declaration. The column-level detail is in each table file. Every module has the same
shape: a module docstring, its `Table` declarations, its shape calls, any named functions for
derived values or cross-row logic, and a `Source` record added to `SOURCES`.

### 7.1 squeue → `squeue_job` and children

- **Tables:** [core.squeue_job](tables/core.squeue_job.md) (done), plus `_partition`, `_node`,
  `_tres` and `_dependency`, all shapes (its §14).
- **Key:** `job_ref`, from `JobArrayId`.
- **Logic:**
  - job identity (tables/README §5): `array_job_id` is NULL for plain jobs;
  - the partition list; four node-list kinds;
  - two TRES syntaxes: `tres_list` for `tres-alloc` and `tres-per-task`, `tres_spec` for
    `tres-per-job`, `cpus-per-tres` and `mem-per-tres`;
  - dependency items;
  - raw-only checks: `Cluster`, `cpus-per-task`, `SCT`, `StateCompact`.

### 7.2 sprio → `sprio_priority`

- **Key:** (`job_id`, `partition`). `partition` comes from `%r`.
- **The specifier map** comes from the file's `# names:` line, case-sensitively:
  - factor pairs, normalized/weighted: `%a`/`%A` age, `%b`/`%B` assoc, `%f`/`%F` fairshare,
    `%j`/`%J` jobsize, `%p`/`%P` partition, `%q`/`%Q` qos, `%t`/`%T` tres, `%y`/`%Y`
    priority;
  - single letters: `%i` job id, `%r` partition, `%u` user, `%o` account, `%n` QOS name,
    `%N` nice, `%S` site, `%c` cluster, `%s` SLUID.
- **Column names** are `<factor>_normalized` and `<factor>_weighted`, with the factor spelt in
  full words: `age`, `assoc` (as `assoc_id`), `fair_share`, `job_size`, `partition`, `qos`,
  `tres`. `%Y`/`%y` are `priority` and `priority_normalized`, the names squeue uses for the same
  numbers. sshare's `FairShare` and `LevelFS` columns use the same spellings.
- **A specifier listed on `# blanked:`** is NULL in that file (`blanked`), with a `blanked_field`
  issue. If a key specifier (`%i`, `%r`) is blanked, the file gets no `core` rows: the issue is
  recorded, `raw.sprio` keeps the body, and `meta.source_file` is `partial`.
- **A specifier not in the map:** `unmapped_field`. Titles repeat (`PARTITION` three times), so
  the map is never keyed by title.

### 7.3 sshare → `sshare_share`, `sshare_share_tres`

- **Key:** `record_no`, the position column (§6 of `tables/README.md`). Also unique: `assoc_id` (from `ID`; 11,717 of 11,717
  match a sacctmgr association *(example)*, D-012).
- **Tree:** the leading spaces of `Account` give `depth`. The name is stripped. An empty `User`
  means an account row, otherwise a user leaf.
  - `parent_account` comes from a stack over the row order: the nearest earlier account row one
    level up. A named function, `parent_accounts(rows)`, with a docstring.
- **TRES strings:** `GrpTRESMins`, `GrpTRESRaw` and `TRESRunMins` → child rows,
  `unit='tres_minutes'` (D-010; `GrpTRESRaw`'s unit is TO VERIFY in `core.sshare_share.md` §14).
- **Floats** are printed to 6 decimals; store them as printed.

### 7.4 sacct → `sacct_job`, `sacct_step` and children

- **Rows:** `JobID` without a `.` → `sacct_job`; with one → `sacct_step`. Both come from
  `job_ref()`.
- **Keys:** `job_ref`; (`job_ref`, `step_name`) (D-006, D-013).
- **Children:**
  - job rows: the partition list (comma lists *(example: 643)*);
  - node lists: `NodeList` (`alloc`), `FailedNode` (`failed`);
  - TRES: `AllocTRES` (`alloc`), `ReqTRES` (`req`);
  - `sacct_step_tres_usage`: the 16 `TRESUsage*` fields paired per TRES, as (direction, stat)
    with the max/min node and task. One named function, `tres_usage_rows(record)`, in this
    module (§4.2).
- **States:** `CANCELLED by N` → `state` plus `cancelled_by_uid`.
- **Units:**
  - `--noconvert` bare sizes (`MaxRSS`, …) are settled in the table file with evidence (§15);
  - `Timelimit` is minutes in `TimelimitRaw`, and `CPUTime`/`Elapsed` are seconds in their
    `…RAW` fields *(example: equal in every row)*. So the `…Raw` fields are raw-only
    duplicates.
- **The window** (`# window:`) is kept on `meta.source_file`.

### 7.5 scontrol-node → `scontrol_node` and children

- **Key:** `node_name`.
- **Logic:**
  - `State` → base and `+` flags *(example: 11 distinct words)*;
  - `Reason` → `reason(mode="node")` (text, user, time);
  - `CfgTRES`/`AllocTRES` → `_tres`;
  - `AvailableFeatures`/`ActiveFeatures` → `_feature` (name list, value column `feature`);
  - `Partitions` → `_partition`;
  - `Gres` → `_gres` (`tres_spec`);
  - `RealMemory`, `AllocMem` and `FreeMem` are bare MiB → `_bytes`.
- **Keys that appear only on some nodes** (`NextState`, `ReservationName`, …) are NULL with
  `not in this file` only when the key is absent from every node. For a single node, NULL
  means `not set`.

### 7.6 scontrol-partition → `scontrol_partition` and children

- **Key:** `partition`.
- **Logic:**
  - `Nodes` → `_node`;
  - `TRES` and `TRESBillingWeights` → `_tres` (`billing_weight` uses `unit='weight'`);
  - the `Allow*`/`Deny*`/`AllocNodes` lists → `_access` (name list, value column `name`), with
    `ALL` → `is_…_all` on the parent;
  - durations `MaxTime=UNLIMITED`, `DefaultTime=NONE` → `duration_s` with the `DURATION`
    profile;
  - keys printed only when set (`DenyAccounts`, `TRESBillingWeights`, …) are NULL with
    `not set`.

### 7.7 scontrol-reservation → `scontrol_reservation` and children

The first `core` source to be written (M3-zero, §14): 20 keys, 21 objects *(example)*, and
every shape but the dependency list, in a file a person can read in full.

- **Key:** `reservation`.
- **Logic:**
  - `Users`/`Accounts`/`Groups` → `_access`, where a leading `-` gives `negated`;
  - `Flags` → `VARCHAR[]`;
  - `Nodes` → `_node`; `TRES` → `_tres`;
  - `StartTime`/`EndTime` are epochs; `Duration` → `duration_s`;
  - `State` (`ACTIVE`/`INACTIVE`) as printed.

### 7.8 scontrol-config → `scontrol_config`

- **Long form:** (`section`, `key`) → `value_printed` (text), with `line_no` as the position,
  because the one object's `object_no` cannot place a row.
- **Typed columns** `value_int`, `value_s`, `value_bool`, `value_bytes` and `value_at` are filled by
  `config_value(key, value)` from **one dictionary in this module**, `TYPED_KEYS`, mapping a key
  to its parser. It starts with the keys downstream needs: `PriorityWeight*`, `PriorityType`,
  `PriorityFlags`, `PriorityDecayHalfLife`, `PriorityMaxAge`, `SchedulerParameters`,
  `AccountingStorageEnforce`, `MinJobAge`, `PrivateData`, `ClusterName`, `SLURM_VERSION`.
  Adding a key is a one-line change there and nowhere else.
- **Status lines** become rows with `section='status'`.
- **The `as of` epoch** becomes a row with `section='status'`, `key='as_of'` (D-012); `meta`
  stays source-agnostic.

### 7.9 scontrol-job → `scontrol_job` and children

- **Key:** `job_id`. Pending tasks not yet split off are one collapsed record *(example: 264
  records)*. Its `job_ref` is `N`, equal to `job_id`, and `array_spec()` fills
  `array_task_range` and `array_task_throttle` (D-020). The table file states the join rule:
  find a pending task's array record by `array_job_id`, not by `job_ref`.
- **Logic:**
  - wrappers via `json_number`;
  - `time_limit` and `time_minimum` are minutes → `minutes_s` *(example: 4,786 jobs match
    squeue)*;
  - `memory_per_node`/`memory_per_cpu` are MiB → bytes *(example: 4,188 jobs match)*;
  - a pending job's `start_time` and `end_time` placeholders → NULL with `no estimate`
    (upstream C07: submit + 365 days, and year 2163);
  - `thread_spec` placeholder → `THREAD_SPEC_NONE`;
  - `priority_by_partition` → `_priority_by_partition` *(example: 1,644 jobs, at most 7
    entries)*;
  - `job_resources.nodes.allocation[]` → `_allocation`. The `sockets[].cores[]` detail stays in
    `raw.json_item` and is listed as raw-only;
  - TRES strings → `_tres`; hostlists → `_node`; `dependency` → `_dependency`;
  - `job_state` list → `state` and `state_flags`;
  - `flags`, `mail_type`, `profile`, `shared` → `VARCHAR[]`.

### 7.10 sacctmgr-assoc → `sacctmgr_assoc` and children

- **Key:** `assoc_id` (`id`).
- **Logic:**
  - the scalar limits under `max.jobs.*`, `max.per.*` and `min.*` → typed columns, with
    `_unlimited` paired columns (D-009; names per C12, TO VERIFY);
  - `qos[]` → `_qos` (name list, value column `qos`); `default.qos` → a column;
  - `max.tres.*` lists → `_tres_limit`, with `json_path` and `limit_name` from
    `sources/sacctmgr_limits.py`, the one dictionary both sacctmgr modules use;
  - `parent_account`, `lineage`, `is_default`, `shares_raw`, `priority`.
- **An empty `associations` list** → `empty_collection` (error; upstream C12).

### 7.11 sacctmgr-qos → `sacctmgr_qos` and children

- **Key:** `qos_id` (`id`).
- **Logic:**
  - the scalar limits under `limits` → typed columns with `_unlimited` paired columns;
  - `priority`, `usage_factor`, `usage_threshold`, `description`;
  - `flags` → `VARCHAR[]`;
  - `preempt.list` → `_preempt` (name list, value column `qos`); `preempt.mode` → `VARCHAR[]`;
    `preempt.exempt_time`;
  - TRES limits → `core.sacctmgr_qos_tres_limit` ([core.sacctmgr_qos.md](tables/core.sacctmgr_qos.md)
    §14.1, done), through `sacctmgr_limits.py`.
- **A QOS may be named `unlimited`** *(example)*. Name columns use the `NAME` profile, under
  which no word is a sentinel (D-015).

## 8. The store

### 8.1 Schemas and identifiers

- **Schemas:** `meta`, `raw` and `core`, created by migration `0001`.
- **Ids:** `file_id`, `bundle_id`, `run_id` and `issue_id` are `BIGINT`s from DuckDB sequences
  (`meta.seq_file_id`, …). Each is assigned when its row is inserted, and never reused.
- **A store holds one bundle** (D-028), identified by (`name`, `origin`): the directory or
  archive path. Ingesting the same bundle into its store again links nothing new and writes
  nothing; a different bundle is refused as a usage error.

### 8.2 DDL and migrations

- **DDL** lives in `store/migrations/NNNN_<slug>.sql`. The files are numbered, checked in, and
  never edited once released.
- **A new migration** is generated by a dev command (`uv run python -m slurmsnap_ingest.store.ddl
  --new-migration <slug>`). It compares the declarations' DDL with the database built from the
  existing migrations, and writes the difference.
- **The test** (§12.5) applies every migration to an empty database, introspects it with
  `duckdb_columns()`, and compares the result with the declarations.
- **Each migration** also inserts its `meta.column_catalog` and `meta.table_catalog` rows, and
  one `meta.schema_version` row.

### 8.3 Versions

- **`meta.schema_version`:** one row per applied migration (`major`, `minor`, `migration`,
  `applied_at`, `note`).
- **Opening for writing** applies any pending migrations of the same major version.
- **A store whose major version differs from the code's** is refused with
  `StoreVersionMismatchError` (exit 3). The way forward is the rebuild in §8.6.

### 8.4 Writing a file

- **One transaction per file** (§2.3). Its file status is `ok`, `partial` (it committed, but
  has error-severity issues, e.g. unsplittable records), `unsupported` (an unknown `# format:`:
  `meta` only, `../AGENTS.md` §3.1) or `failed` (rolled back, recorded with `ingest_failed`).
- **A failed file is retried** by the next ingest that sees it: its `file_id` is kept, its
  `meta.header_line`, `meta.source_field` and `meta.parse_issue` rows are replaced, and the body
  is written again. `sha256` stays unique, so nothing else can make the file unreachable.
- **Safe to run twice:** `meta.source_file.sha256` is unique. A file seen before is linked with
  `meta.bundle_file`, gets `duplicate_file`, and nothing else is written.
- **Bulk loading:** rows are collected per table, converted to one Arrow table and inserted
  with `INSERT … BY NAME SELECT … FROM <registered block>`. There is no row-at-a-time `INSERT`.
  M1 measured that one block per table per file is enough (§13), so `ROW_BLOCK_SIZE` in the
  writer is a limit that today's files never reach.
- **`raw` evolution:** `raw.<source>` is created from the first file's header row, in header
  order. A field that appears later is added as a new `VARCHAR` column inside the same
  transaction. Columns are never dropped or renamed.
- **`raw` column types:** every field `VARCHAR`, plus `file_id BIGINT` and
  `record_no`/`line_no`/`item_no BIGINT`; `raw.json_*` items as `JSON`.
- **`raw` column names** are the field names exactly, except that DuckDB compares identifiers
  case-insensitively even when quoted, so sprio's `%A` and `%a` cannot both be columns. The rule
  (D-024) is a function of the name alone: a `%` followed by one letter gets `_upper` or `_lower`
  by the letter's case (`"%A_upper"`, `"%a_lower"`, `"%i_lower"`); every other name is kept. The
  rule lives in `store/writer.py`; `meta.source_field` keeps the exact name.

### 8.5 Cluster and time

- **`cluster`,** for every row of a file, comes from the first that is set:
  1. `# cluster:`;
  2. the JSON `meta.slurm.cluster`;
  3. the first non-empty value of the source's own `Cluster` field (squeue, sacct, sshare);
  4. otherwise NULL, with `missing_cluster` (warning).
- **Time:** every point in time is a `TIMESTAMP` holding UTC (D-016). Epoch seconds become
  naive UTC datetimes; nothing is converted, no session setting is made, and no extension is
  loaded. The `_at` suffix, the catalog's unit column and the top of `docs/schema.md` say
  "UTC".

### 8.6 Rebuilding `core`

- **Command:** `slurmsnap-ingest rebuild --store …` (milestone 4). It drops and recreates
  `core` at the code's schema version.
- **How:** `store/rebuild.py` reads `raw` and `meta` and turns them back into reader output:
  `raw.<source>` rows → `Record`s; `raw.text_kv` → `TextObject`s; `raw.json_item` and
  `raw.json_doc` → a `JsonDoc`; `meta.header_line` → a `Header`; the config body from
  `raw.text_kv` plus the `raw.text_line` rows that are not pairs. The source modules then run
  exactly as they do on a fresh file. That is why they take one input type (§2.2), and why
  D-005 keeps every JSON item. The `meta.parse_issue` rows that source modules raised are
  deleted and written again under the rebuild's `run_id`; reader and writer issues stay.

### 8.7 Locking

DuckDB allows one read-write process, or many read-only ones.
- **`ingest`** opens read-write. If the lock is held, it exits 4 (`store locked`), with the
  holder's message.
- **`open_store(read_only=True)`** retries for `wait_seconds`, then raises `StoreLockedError`. The
  default is a named constant in `store.py`: 30 s, since M1 measured a whole-bundle ingest at
  well under that (§13).
- **Downstream should expect brief unavailability** during an ingest. Ingests are short (§13),
  and one runs per timer tick.

### 8.8 Size controls

Use DuckDB's default compression. A store is one bundle (D-028), 45 MB on the example (§13),
so there is nothing to control; the measurement is kept so that a much larger cluster's bundle
can be compared with it.

### 8.9 `open_store` (shared library)

`open_store(path, read_only=True, wait_seconds=DEFAULT_WAIT_SECONDS)`:
- opens the file;
- checks that `meta.schema_version`'s major version equals `SCHEMA_VERSION[0]`;
- returns the connection.

`slurmsnap_common.store` also exports the schema, table and view names as constants, for
downstream.

## 9. Views

Specified in `tables/views.md`. All live in `core` (D-014), and are generated from the table
catalog.
- **`core.latest_<table>`,** one per `core` table: the rows from the newest **usable** file of
  that table's source, per cluster.
  - *Usable* means `ingest_status IN ('ok', 'partial')` and `exit_status = 0`.
  - Newest means by `captured_at`, then `file_id`.
- **`core.sacct_job_dedup`** and **`core.sacct_step_dedup`:** one row per (`cluster`,
  `job_ref`, `submit_at`), or (`cluster`, `job_ref`, `step_name`, `submit_at`), across
  overlapping windows within one bundle, from the newest usable file (D-025, settled in
  `core.sacct_job.md` §12; within one bundle the `submit_at` part of the key is harmless, D-028).

## 10. Command-line tool

```
slurmsnap-ingest check   BUNDLE... [--json]
slurmsnap-ingest ingest  --store PATH [--bundle-name NAME] [--json] BUNDLE
slurmsnap-ingest describe --store PATH [--json]
slurmsnap-ingest rebuild --store PATH                          (milestone 4)
```

- **`BUNDLE`** is a directory, a `.tgz`/`.tar.gz`, or a `*.txt.gz` file. A path that does not
  exist is a usage error. `ingest` takes one bundle, the store's (D-028); a store that already
  holds a different bundle is a usage error. `check` takes several, each against its own store
  in memory.
- **`check`** reads and parses everything, as `ingest` would, against an in-memory store. It
  writes nothing, and reports per file: source, format, rows per table, and issues by code.
- **`ingest`** prints one line per file: `<status> <file> rows=<n> issues=<code>:<n>,…`. With
  `--json`, one JSON object per line.
- **`describe`** prints the schema version, bundles, files per source (first and last
  `captured_at`), issue totals by code, and row counts per table.

**Exit statuses:**

| Status | Meaning |
|---|---|
| 0 | done; warnings and info issues only |
| 1 | done, but at least one file is `failed` or `unsupported`, or has error-severity issues; or the run was aborted by an exception (`ingest_run.outcome = 'aborted'`) |
| 2 | a usage error |
| 3 | the store's schema version doesn't match the code's |
| 4 | the store is locked by another process |

## 11. Issue codes

One enumeration in `issues.py`, generated into `docs/issues.md`. Each issue lands in
`meta.parse_issue`, with `field` and `position` where they apply. This table is their home
until `issues.py` exists.

| Code | Severity | Raised by | When | Action |
|---|---|---|---|---|
| `ignored_file` | info | bundle | a file name doesn't match the pattern | skipped |
| `tmp_file` | info | bundle | a `*.tmp` file (a write in progress) | skipped |
| `duplicate_file` | info | writer | the file's SHA-256 is already in the store | linked to the bundle only |
| `ingest_failed` | error | writer | an exception while writing the file (§2.3 step 7) | rolled back; the file is `failed` and is retried next time |
| `stamp_mismatch` | warning | header | the file-name stamp ≠ `# captured:` | `# captured:` is used |
| `malformed_header` | error | header | a non-`#` line comes before any `# exit:` | header cut there |
| `unknown_header_key` | info | header | a header key not in the contract | kept in `meta.header_line` |
| `missing_cluster` | warning | writer | no cluster from any fallback (§8.5) | `cluster` NULL |
| `nonzero_exit` | warning | header | `# exit:` ≠ 0 | ingested; the views skip the file |
| `header_warning` | warning | header | a `# warning:` line | ingested |
| `unsupported_format` | error | reader | an unknown `# format:`, or a JSON body without exactly one collection | meta only |
| `unknown_source` | info | writer | no source module for the source | meta and raw only |
| `record_resplit` | warning | records | the terminators disagree with the separator count | record re-split (§6.3) |
| `malformed_record` | error | records | a stretch can't be split into whole records | kept whole in `raw.unsplittable_record` |
| `suspect_record` | warning | records | a newline in a field that may not hold one | values kept |
| `stray_line` | warning | text | a token or line that continues the previous value | appended to that value |
| `duplicate_key` | warning | text | a key repeats in one object | last value in `core`; both in `raw` |
| `json_errors` | warning | json | `errors` or `warnings` is not empty | kept in `raw.json_doc` |
| `data_parser_unknown` | info | source module | a data_parser version the module wasn't checked on | newest mapping used |
| `empty_collection` | warning | source module | no items where the source expects some: an idle cluster has no jobs, and an empty `associations` list is an upstream failure (C12); both are visible as this warning | no `core` rows |
| `unmapped_field` | info | source module | a field, key or JSON path no table maps and no raw-only line lists | kept in `raw` |
| `missing_field` | warning | source module | a mapped field, key or path is missing from the file or item | column NULL (`not in this file`) |
| `blanked_field` | warning | source module | sprio `# blanked:` lists the specifier | column NULL |
| `unparsed_value` | warning | source module | a value doesn't match its column's parser | column NULL; `raw` keeps it |
| `unknown_tres_type` | info | source module | a TRES type not covered by the unit rule | `unit='unknown'` |
| `duplicate_mismatch` | warning | source module | a duplicate field differs from its partner | the mapped field wins |
| `derivation_mismatch` | warning | source module | a derivable field disagrees with its derivation | kept in `raw` |
| `provenance_mismatch` | warning | source module | a source's `Cluster` field ≠ the file's cluster | the provenance `cluster` wins |
| `key_conflict` | error | source module | a table key repeats within one file | later row kept in `raw` only |
| `missing_key` | error | source module | a key column of a `core` row is NULL: its field is missing or did not parse | row kept in `raw` only |
| `tree_gap` | warning | source module | sshare: a row's depth grows by more than one, or an account row has no earlier account row one level up | `parent_account` NULL |
| `paired_list_mismatch` | warning | source module | sacct `TRESUsage*`: a `…Node`/`…Task` item has no value item for its TRES, or the reverse | the unmatched item is skipped |

## 12. Testing

No test needs Slurm, Docker or a network (`../AGENTS.md` §6.3). Test names say the behaviour
(`engineering-standards.md` §7).

### 12.1 Values

Every example in the §5.2 table, table-driven from the parsers' own docstrings, plus:
- **property tests** (hypothesis): generate bracket expressions with known expansions, and
  check `hostlist()`; generate durations and sizes and check that they round-trip through a
  test-only printer;
- **`size_bytes`** against every suffix and fraction form in the evidence file;
- **the profiles:** every word in every profile maps to NULL or unlimited through every parser
  that accepts that profile, and no other word does.

### 12.2 Body readers

`tests/make_snapshot.py`, the one way tests build input:
- `make_snapshot(source, format, header={...}, body=...) -> bytes` writes a gzipped file
  obeying the contract;
- `make_bundle(tmp_path, files, as_tgz=False)` makes a bundle of them.

Traps to cover (`../AGENTS.md` §6.3):
- a newline inside a value, and a blank line inside a value;
- a body as written before the sacct fix (a late terminator), and as written after it;
- a newline inside the last field (`suspect_record`);
- a body line starting with `#`, and a header without `# exit:`;
- an empty reservation file;
- a non-zero `# exit:`; a `# warning:` line;
- an unknown header key, field, source and format;
- a `.tmp` file; a cut-short last record;
- a tarball member that is a link, or has a `..` path.

### 12.3 Source modules: reference data

`tests/reference_data/<source>/<case>.json`, one case per file, in the `{"input": …,
"expect": …}` form of `tables/README.md` §14.3 (D-018). `tests/sources/test_reference_data.py`:
- reads every case file;
- builds the input with `make_snapshot` (fields left out of a record are `""`);
- runs the source module;
- compares each expected row's listed columns.

A failure names the case file and the column. The test suite never reads markdown. Each table
file's §9 shows one case inline, for the reader, and links to the directory.

### 12.4 Integration on the example bundle

Read from `$SLURMSNAP_EXAMPLE_BUNDLE` (default
`../example-output-bundles/sq-20261113-test002.tgz`); skipped if it is absent. Check:
- every table file's §10 invariants and counts, and every `RawOnly.check`;
- no `unmapped_field`, `unparsed_value`, `record_resplit`, `malformed_record` or
  `suspect_record` issues. The example was captured after the sacct fix;
- **the raw round trip:** for every records file, joining each `raw` row's values with
  `\t\x1f` and `\x1e\n` reproduces the body exactly. For text, `raw.text_line` reproduces the
  body. For JSON, `raw.json_doc` plus `raw.json_item` reproduces a document equal to the
  original;
- `ingest` run twice gives the same row counts, and a second `duplicate_file` per file.

### 12.5 Store and generated documents

- Migrations = the declarations' DDL (§8.2).
- Every `core` column has a `meta.column_catalog` row, and every table and view a
  `meta.table_catalog` row.
- `docs/schema.md` and `docs/issues.md` are current: regenerate and diff (D-017).
- A major-version mismatch is refused.
- A second writer gets exit 4.

### 12.6 Plan documents (while `plans/` owns the schema)

Ran with `python3 -I tools/check_plans.py` (add `--real-data BUNDLE` for check 4) until M4
deleted the checker, because the code owns the schema from then on. Each check
reads files only, and the tool is deleted when the last table's source module exists (D-017).
1. **Index ↔ files:** every row of `tables/README.md` §15 has a file, and every file has a row.
2. **Coverage:** every name in the evidence file's machine-readable inventory is either a
   column's source field or a raw-only line, exactly once per source family.
3. **Vocabulary:** one type per column name across the `core` files; the shared columns
   (`tables/README.md` §4) have their frozen types; every `kind` value appears in exactly one
   parent file's §14 (or, during Stage 2, in `tables/README.md` §9 instead); no word from
   `engineering-standards.md` §3.3's "Not" column.
4. **Real data:** run by hand, not in CI. Take the distinct values of the personal fields
   from the example bundle, in memory only, and grep `plans/`, `docs/` and `tests/` for them,
   reporting the place and the kind of value, never the value. The list is for review, not a
   failure: a real value in a document is permitted when it helps (`AGENTS.md` §7). A real
   value in `tests/` is a finding, because tests are synthetic.

Dropped from the earlier plan, on purpose: a test that the markdown tables have consistent
column counts (a markdown linter's job), and a test that the code's declarations match the
markdown column tables (two copies of one list; D-017 removes the second copy instead).

## 13. Sizing

*(example)* The bundle is 8.1 MB as a tarball and 175 MB decompressed. The largest body is
scontrol-job, at 82.6 MB; sacct is 45.8 MB.

| Budget | Target | Measured in M1 (2026-11-14, Apple Silicon laptop, DuckDB 2.0.0, pyarrow 26) |
|---|---|---|
| Peak memory | ≤ 2 GB RSS for the example bundle | **1.69 GB** (`/usr/bin/time -l`). Inside the budget, but close: `json.loads` of the 82.6 MB job body and the Arrow blocks dominate. The fallback below is the next step if a bigger cluster's bundle exceeds it |
| Ingest time | ≤ 60 s per example bundle on a laptop, well inside a 5-minute timer | **4.0 s** wall clock for the whole bundle; **0.25 s** to re-ingest it (11 duplicates, nothing written) |
| Store growth | recorded per bundle | **45.4 MB** after one bundle (175 MB decompressed), unchanged by the duplicate run. `raw.json_item` and `raw.sacct` are the largest tables. A store is one bundle (D-028), so this is the size of a store |

The same laptop, later, with the `core` tables: after M3a (24 `core` tables, 2026-11-16) the whole
bundle took **15.5 s** and the store was **146 MB**, with a peak of 1.69 GB; after M3b (33 tables,
2026-11-19) **22.1 s** and **152 MB**; after M3c (all 43 tables, 2026-11-19) **18.9 s** and
**181 MB**, of which `core.sshare_share_tres` (867,058 rows) is the largest new table. The time
varies with the machine's load; the size grows by the new tables alone.

**Risks:**
- **`json.loads` of the job body** makes millions of Python objects *(example: about 430,000
  core-status strings alone under `job_resources`)*. If memory exceeds the budget, load
  `raw.json_item` with DuckDB's own JSON reader from a temporary copy of the stripped body, and
  have the source module walk one item at a time.
- **Store size** is per bundle (D-028): 45 MB on the example, measured in M1. Nothing
  accumulates.

## 14. Milestones

In the order of `../AGENTS.md` §11. Every milestone ends with the checks green:
`ruff check`, `ruff format --check`, `pyright` and `pytest`, and with the standards' checklist
(`engineering-standards.md` §9) gone through for the change.

| Milestone | Delivers | Done when |
|---|---|---|
| **M0: scaffold** | the uv workspace, both packages, `tests/make_snapshot.py`, `tools/profile_bundle.py` moved in from the evidence file and tidied (its value classifier as a table of (name, pattern) pairs), CI-equivalent checks; `open_store` | `uv run pytest` passes; `tools/profile_bundle.py` regenerates the evidence file with no diff |
| **M1: meta and raw** (done 2026-11-14) | `bundle.py`, `header.py`, the three body readers, the writer, `store/migrate.py` and migration `0001`, `issues.py`, the `check` and `ingest` commands, the source registry | every trap test passes; the example bundle ingests with the §12.4 raw checks; the §13 budgets, the block size and the lock wait are measured and recorded |
| **M2: values** (done 2026-11-14) | `slurmsnap_common.values`, complete, with the profiles settled against the evidence file | every §5.2 example and every property test pass |
| **M3-zero: core, the first source** (done 2026-11-14) | `columns.py` (`Column`, `Table`, the shape functions), `sources/build.py`, `store/ddl.py` and `store/schema_doc.py`, proven on `scontrol_reservation` and its three children; migration `0002`, schema version 1.1 | its reference data, invariants and counts pass; `docs/schema.md` is generated for it and its table file's column table is replaced by the pointer (D-017) |
| **M3a: core, jobs** (done 2026-11-14) | squeue, scontrol-job and sacct, and their children: 20 tables, migrations 0003 (D-029) and 0004, schema 1.3; 23 reference cases; the example's counts asserted | as M3-zero |
| **M3b: core, cluster** (done 2026-11-19) | `scontrol_node` and `scontrol_partition` and their children: 9 tables, migration 0005, schema 1.4; 8 reference cases; the example's counts asserted | as M3-zero |
| **M3c: core, accounts and config** (done 2026-11-19) | `sprio_priority`, `sshare_share`, `sacctmgr_assoc`, `sacctmgr_qos`, `scontrol_config` and their children: 10 tables, migration 0006, schema 1.5; `sources/sacctmgr_limits.py`; 13 reference cases; the example's counts asserted | as M3-zero; no `unmapped_field` on the example |
| **M4: views and docs** (done 2026-11-20) | `store/views.py` (45 views, migration 0007, schema 1.6), `describe`, `rebuild` (`store/rebuild.py`), `docs/issues.md`, the views in `docs/schema.md`; `tools/check_plans.py` deleted | §12.5 passes; `docs/schema.md` owns the whole schema |

M3-zero exists so that the declarations, the shape functions, the writer and the catalog
generation meet for the first time on a source with 20 keys and 21 objects, not on squeue's
119 columns. The framework is debugged on something a person can read in full; the mapping
work starts after.

## 15. Risks and TO VERIFY

| Item | Risk | How it is settled |
|---|---|---|
| sacct `--noconvert` bare sizes (`MaxRSS`, `AveRSS`, `TRESUsage*` `mem`) | wrong unit, off by 1024× | in `core.sacct_step.md`: compare `MaxRSS` with `TRESUsageInMax` `mem` on the example; confirm with one known Docker job (submitting it needs the user's approval) |
| C12/C13 limit-name maps | wrong `limit_name` | compare with `sacctmgr -P show qos/assoc format=…` text, which the user runs (read-only) |
| `sshare.ID` = `assoc_id` | wrong join | settled *(example: 11,717 of 11,717)*; an invariant keeps checking it |
| job-id wrap (moot since D-028: a store holds one bundle) | dedup merges two different jobs | in `core.sacct_job.md`: (`JobID`, `Submit`) is unique *(example)*. Decide whether `submit_at` joins the dedup key; check that `Submit` survives a requeue (a Docker test; ask first) |
| empty `# cluster:` | rows without a cluster | the fallback chain (§8.5) |
| JSON memory; store growth | budgets exceeded | measured in M1 (§13) |
| `thread_spec` `32766` | placeholder misread | believed to be NO_VAL16 with the thread flag bit cleared. Confirm from the Slurm source before relying on it; until then, `THREAD_SPEC_NONE` maps it to NULL |
| squeue `MinMemory` per node or per CPU | wrong meaning | `core.squeue_job.md` TO VERIFY: compare with `scontrol_job.memory_per_node` / `memory_per_cpu` |
| heterogeneous jobs | `job_id` of a component | none in the example. Check `N+M` against `HetJobId`/`HetJobOffset` on a cluster that uses them |
| new Slurm releases | fields and paths change | `unmapped_field`/`missing_field` issues; re-run `tools/profile_bundle.py` on a new bundle, and the coverage check |
| `TIMESTAMP` read as local time downstream | times off by the client's zone | the suffix, the catalog and `docs/schema.md` say UTC; `open_store` is the recommended way in and its docstring says so. Supersede D-016 if a concrete need appears before the first store is relied on |
