# raw: the nine `raw` tables

> Since migration 0008 (schema 1.7, 2026-11-20) every column of these tables carries its
> meaning as a DuckDB comment, read back by `docs/STORE_CONTENTS.md` Appendix C. The column
> tables below are the design; the comments are what a client reads.

**Layer:** raw · **Added in schema version:** 1.0

`raw` holds every value of every body exactly as Slurm printed it, as `VARCHAR`; only the
position columns are `BIGINT`, and only the JSON items and the JSON document are `JSON`
(README §2). It exists for two reasons (AGENTS.md §5.5):

- **the round trip:** `raw` and `meta` together rebuild every body, so nothing the input said is
  lost, however `core` chooses to type it (`../implementation-plan.md` §12.4 is the test);
- **rebuilding `core`:** after a major schema change, `store/rebuild.py` turns `raw` rows back
  into reader output and runs the source modules again (`../implementation-plan.md` §8.6). D-005
  keeps every JSON item for this; its cost is measured in milestone 1 (`../implementation-plan.md`
  §13).

**Who writes it.** The writer, in step 4 of `../implementation-plan.md` §2.3: after the header
and before the source module, inside the file's one transaction. So a file whose format is one
of the three gets `raw` rows even when it has no source module (`unknown_source`), and a file
whose transaction rolls back (`failed`) has none. A file with an unknown `# format:` gets
nothing here (`unsupported_format`).

**What `raw` is not.** Downstream reads `core` and `meta`, never `raw` (AGENTS.md §3.2). The
column set of the records tables follows the input: a field that first appears in a later file
adds a column, NULL means the field wasn't in that file's header row, and `''` means Slurm
printed nothing (`../implementation-plan.md` §8.4). Nothing in `raw` is parsed, trimmed, typed
or deduplicated: the same job in two overlapping sacct files is two rows.

**Provenance.** Every `raw` row has `file_id` and a position column, and nothing else of
README §6: no `captured_at`, no `cluster`. A query that needs them joins `meta.source_file` on
`file_id`. The position column (`record_no`, `line_no` + `ord`, `item_no`) is the same number
the `core` row carries, so a `core` value traces back to its printed form.

**The tables,** in the order of README §15:

| Table | Format | One row per |
|---|---|---|
| `raw.squeue`, `raw.sprio`, `raw.sshare`, `raw.sacct` | records | body record; one table per records source |
| `raw.text_line` | text | body line |
| `raw.text_kv` | text | key/value pair |
| `raw.json_doc` | json | file: the document without its items |
| `raw.json_item` | json | collection item |
| `raw.unsplittable_record` | records | stretch of a body that can't be split into whole records |

**How this file is laid out.** The four records tables share one layout. It is written once,
under "Records tables", with the fourteen sections of README §14; each table's own `##` section
then carries only the sections that differ from it (§2, §3, §5, §10 and §12), and says so. That
is this file's one refinement of README §1, made so that the layout has one home. The other five
tables have all fourteen sections each.

---

## Records tables: `raw.squeue`, `raw.sprio`, `raw.sshare`, `raw.sacct`

### 1. Purpose

One row per body record of a records file, every field as printed. The table is the lossless
twin of that source's `core` tables, and the input to rebuilding them.

### 2. Sources

Every source whose `# format:` is `records`. Today: `squeue`, `sprio`, `sshare` and `sacct`
(AGENTS.md §4.1). A records source that has no source module yet still gets a table here
(AGENTS.md §3.1). The table is named `raw.<source>`, with `-` in the source name written as `_`
(README §3); none of today's records sources has one.

The body layout is AGENTS.md §4.3: a header row of field names, fields separated by `\t\x1f`,
records ended by `\x1e\n`, values that may hold raw newlines. The reader is
`../implementation-plan.md` §6.3.

### 3. Grain and keys

- **One row per:** body record, after the reader's re-split. The header row is not a record.
- **Key within a file:** `record_no`.
- **Key across the store:** (`file_id`, `record_no`).
- `record_no` and `raw.unsplittable_record.record_no` are **one sequence per file**: a stretch
  that could not be split takes its numbers in that sequence, and the next record continues
  after it. So the body's records, in order, are the union of both tables ordered by
  `record_no`.

### 4. Relationships

- `file_id` → `meta.source_file` (`meta.md`). The header row's field names, with their 1-based
  positions, are `meta.source_field` rows of that file (`field_kind` for a records field;
  `meta.md`).
- Each `core` row of the same source carries the same `record_no` (README §6), so
  `core.squeue_job` ⇄ `raw.squeue` is a 1:1 join on (`file_id`, `record_no`). A record that
  produced no `core` row (a `key_conflict` loser, `../implementation-plan.md` §11) is still here.
- `raw.unsplittable_record` holds the records that are not here (§3).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `record_no` | `BIGINT` | no | position | 1-based record number in the body, counted after re-splitting (`../implementation-plan.md` §6.3) |
| one per field | `VARCHAR` | yes | the field's value, exactly as printed | NULL: the field is not in this file's header row. `''`: Slurm printed nothing. Anything else: the bytes between the separators, untouched, newlines included |

**Column names.** A field's column is named exactly as the header row spells it, quoted:
`"JobArrayId"`, `"cpus-per-task"`, `"CPUsPerTask"`, `"tres-alloc"`, `"%i"`. The names are never
regularized, because squeue's `cpus-per-task` and `CPUsPerTask` would collide under snake_case
(AGENTS.md §4.3); `core` names come from each source module's map, never from a rule.

**One exception, forced by DuckDB (D-024).** DuckDB compares identifiers case-insensitively,
even when they are quoted, so one table cannot hold both `"%A"` and `"%a"` *(checked on DuckDB:
`Column with name "%a" already exists`)*. sprio's header row is made of such pairs, and no other
records source has two fields equal case-insensitively *(example: none in squeue's 119, sshare's
15 or sacct's 123 fields)*. The rule, a function of the field name alone, is stated in
`../implementation-plan.md` §8.4 and lives in `store/writer.py`: `%` plus one letter gets
`_upper` or `_lower` by the letter's case (`"%A_upper"`, `"%a_lower"`, `"%i_lower"`); every
other field name is the column name, unchanged. `meta.source_field` keeps the exact field name.

**Column evolution** (`../implementation-plan.md` §8.4). The table is created from the first
file's header row, in header order. A field that first appears in a later file is added as a
`VARCHAR` column at the end, in that file's transaction. Columns are never dropped or renamed.
So the table's physical column order is not any one file's header order; a file's own order is
in `meta.source_field`. A field present in an earlier file and absent from a later one is NULL
in the later file's rows.

**Encoding.** The decompressed bytes are decoded as UTF-8 into `VARCHAR`. Whether any body
holds bytes that aren't valid UTF-8 is not measured; §12.

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable: every field is here, always.

### 8. Issues

The reader raises these while splitting (`../implementation-plan.md` §6.3 and §11); the rows
here are what remains after it acted.

| Code | What the row here holds |
|---|---|
| `record_resplit` | the record as the separator count split it, which differs from the terminator split. `record_no` counts the re-split records |
| `malformed_record` | nothing here: the stretch is a `raw.unsplittable_record` row |
| `suspect_record` | the values exactly as split; nothing is moved between records (AGENTS.md §4.3) |

A body line that starts with `#` is a record's content, not a header line, and lands here like
any other *(example: 3 such lines in sacct)*.

### 9. Example

A squeue file with three fields and two records; the second record's `Comment` holds a raw
newline, and the first record's is empty. The runnable cases for the readers are in
`tests/reference_data/`, and the body-reader traps in `tests/bodies/` (`../implementation-plan.md`
§12.2).

```json
{
  "input": {
    "source": "squeue",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [
      {"JobArrayId": "1001", "JobId": "1001", "Comment": ""},
      {"JobArrayId": "1002_3", "JobId": "1002", "Comment": "first line\nsecond line"}
    ]
  },
  "expect": {
    "raw.squeue": [
      {"record_no": 1, "JobArrayId": "1001", "JobId": "1001", "Comment": ""},
      {"record_no": 2, "JobArrayId": "1002_3", "JobId": "1002", "Comment": "first line\nsecond line"}
    ]
  }
}
```

### 10. Invariants

- (`file_id`, `record_no`) is unique, and `record_no` runs from 1 with no gaps once
  `raw.unsplittable_record` rows of the same file are counted in (§3).
- **The round trip** (`../implementation-plan.md` §12.4): for every file, the header row (the
  `meta.source_field` names of the file in position order, joined with `\t\x1f`, ended with
  `\x1e\n`) followed by every record in `record_no` order, each record's non-NULL values joined
  with `\t\x1f` and ended with `\x1e\n`, with `raw.unsplittable_record` rows spliced in by
  `record_no`, reproduces the body bytes exactly. The row count equals `meta.source_file`'s
  record count.
- Exact for re-split files too: the reader keeps a stray `\x1e` inside the value it ends up in
  (`../implementation-plan.md` §6.3), so a `record_resplit` record rejoins to the original bytes.
  The synthetic pre-fix case (AGENTS.md §9) checks it.
- No value is NULL in a column whose field is in the file's header row; every value is NULL in a
  column whose field is not.
- **Counts on the example:** the four tables below.

### 11. Checked on

Slurm 26.05.4 *(example)*; the records layout of `../../../scripts/AGENTS.md` §4.

### 12. TO VERIFY

- **Encoding.** Decide what the reader does with bytes that are not valid UTF-8 (the round trip
  can't hold through `VARCHAR` for them). The M1 round-trip test on the example tells whether the
  case exists at all.
- **A field named like a position column.** A header field equal to `file_id` or `record_no`
  case-insensitively would collide with the position columns. None exists in any source
  *(example)*; the writer should raise rather than rename silently.

### 13. Changes

- **1.0:** first version.

### 14. Children

None.

---

## raw.squeue

The records layout above, with these differences.

### 2. Sources

`squeue`, records. The header row has 119 fields *(example)*, mixing naming conventions
(`admin_comment`, `cpus-per-task`, `CPUsPerTask`, `tres-alloc`), none equal to another
case-insensitively, so every column is named exactly as the field (§5 of the layout).

### 3. Grain and keys

As the layout. *(example: 15,798 records.)* The `core` key, `job_ref`, is derived from
`"JobArrayId"` (`core.squeue_job.md` §3), not a `raw` concern.

### 5. Columns

As the layout: `file_id`, `record_no`, then 119 `VARCHAR` columns *(example)*. The fields that
may hold a raw newline are the ones `core.squeue_job.md` §5 marks *multiline*; `raw` keeps them
as printed either way.

### 10. Invariants

Counts on the example: 15,798 rows, 119 field columns, 0 `record_resplit`, 0
`malformed_record`, 0 `suspect_record` issues (`../evidence/field-profiles.md`, "Bundle").

### 12. TO VERIFY

None beyond the layout's.

---

## raw.sprio

The records layout above, with these differences.

### 2. Sources

`sprio`, records. The header row holds format specifiers, not names: `%i`, `%A`, `%a`, `%r`, …
(AGENTS.md §4.3). 25 fields *(example)*. The `# names:` header line gives each specifier's title
(`%A=AGE %a=AGE …`); the titles are not unique (`%P`, `%p` and `%r` are all `PARTITION`), so
they are kept on `meta.source_field` as `title` and never used as column names. The `# blanked:`
line lists the specifiers upstream blanked after a crash; `raw` keeps what was printed, and the
NULL with `blanked_field` happens in `core` (`../implementation-plan.md` §7.2).

### 3. Grain and keys

As the layout. *(example: 4,364 records; one row per eligible pending job per partition, 437
jobs with more than one row, AGENTS.md §4.3.)*

### 5. Columns

`file_id`, `record_no`, then one column per specifier, named by the layout's `%`-letter rule:
`"%i_lower"`, `"%A_upper"`, `"%a_lower"`, `"%r_lower"`, … *(example: 25 columns; all ten
factor pairs collide case-insensitively and are the reason the rule exists.)*

A short case, for the names only:

```json
{
  "input": {
    "source": "sprio",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo",
               "names": "%i=JOBID %A=AGE %a=AGE %r=PARTITION"},
    "records": [{"%i": "1001", "%A": "1200", "%a": "0.012000", "%r": "cpu"}]
  },
  "expect": {
    "raw.sprio": [
      {"record_no": 1, "%i_lower": "1001", "%A_upper": "1200", "%a_lower": "0.012000",
       "%r_lower": "cpu"}
    ]
  }
}
```

### 10. Invariants

- Counts on the example: 4,364 rows, 25 field columns, 0 wrong field counts.
- Every `# names:` specifier has a column, and every column other than the position columns
  has a `meta.source_field` row whose `name` is the specifier.

### 12. TO VERIFY

The layout's sprio item. Also: whether `# blanked:` fields are printed as `''` or as a word;
the first blanked file seen settles it (none in the example).

---

## raw.sshare

The records layout above, with these differences.

### 2. Sources

`sshare`, records. 15 fields *(example)*. Two quirks of the printed form matter here because
`raw` keeps them (AGENTS.md §4.3):
- `"Account"` carries the fair-share tree's indentation as leading spaces, one per level
  *(example: 11,716 of 11,717 values have a leading space)*. `raw` never strips it; `core`
  derives `depth` and the stripped name (`../implementation-plan.md` §7.3).
- `# translated:` records that upstream turned sshare's `|` separator into `\t\x1f`. A literal
  `|` inside a value would have been translated too and would show as a wrong field count,
  handled by the reader (`record_resplit` or `malformed_record`). None in the example.

### 3. Grain and keys

As the layout. *(example: 11,717 records.)* The `core` keys (`row_no`, `assoc_id`) are
`core.sshare_share.md`'s concern; `row_no` equals `record_no`.

### 5. Columns

As the layout: `file_id`, `record_no`, then 15 `VARCHAR` columns *(example)*, named exactly as
the fields.

### 10. Invariants

Counts on the example: 11,717 rows, 15 field columns, 0 wrong field counts.

### 12. TO VERIFY

None beyond the layout's.

---

## raw.sacct

The records layout above, with these differences.

### 2. Sources

`sacct`, records. 123 fields *(example)*. sacct has no record-terminator option, so upstream
adds `\x1e\n` itself, and this is the source whose files exercise the reader's re-split and
newline checks (AGENTS.md §4.3 and §9):
- values hold raw newlines *(example: 1,244 `"SubmitLine"` values, 8 of their lines blank)*,
  and 3 body lines start with `#`; all of it is ordinary content here;
- files written before the upstream fix of 2026-11-13 have late terminators; the reader
  re-splits them and `record_no` counts the result. The example was written after the fix;
- the last field, `"WorkDir"`, can hide a newline that counting can't see; the reader records
  `suspect_record` and `raw` keeps the values as split.

The `# window:` line is kept on `meta.source_file`; successive files overlap, so the same
`"JobID"` appears in several files' rows here. `raw` never deduplicates;
`core.sacct_job_dedup` does (`views.md`).

### 3. Grain and keys

As the layout. *(example: 40,317 records: jobs, array tasks and steps in one table, told apart
by the shape of `"JobID"`.)* Splitting them is `core.sacct_job.md`'s and `core.sacct_step.md`'s
concern.

### 5. Columns

As the layout: `file_id`, `record_no`, then 123 `VARCHAR` columns *(example)*, named exactly as
the fields. Both `core.sacct_job` and `core.sacct_step` rows carry the `record_no` of their row
here.

### 10. Invariants

- Counts on the example: 40,317 rows, 123 field columns, every record with 123 fields, 0
  `record_resplit`, 0 `malformed_record`, 0 `suspect_record` issues.
- On the synthetic pre-fix case (`../implementation-plan.md` §12.2): every row has 123 fields
  after the re-split, and one `record_resplit` issue per record whose bytes changed.

### 12. TO VERIFY

The layout's round-trip item for re-split records is sacct's; nothing else.

---

## raw.text_line

**Layer:** raw · **Added in schema version:** 1.0

### 1. Purpose

One row per line of a text body, the line exactly as written. This is the lossless copy of the
four text sources; `raw.text_kv` is the queryable one.

### 2. Sources

Every source whose `# format:` is `text`: `scontrol-node`, `scontrol-partition`,
`scontrol-reservation` and `scontrol-config` (AGENTS.md §4.4 and §4.5). All of a text body's
lines are here: object lines, continuation lines, blank separator lines, the config `as of` and
status lines, section headings, and the single `No reservations in the system` line of an
empty reservation file. Upstream layout: `../../../scripts/snapshot-plans/README.md`, "File
layout" and "Text parse rule".

### 3. Grain and keys

- **One row per:** body line, split on `\n`.
- **Key within a file:** `line_no`, 1-based from the first body line (the header block is not
  counted; it is `meta.header_line`).
- **Key across the store:** (`file_id`, `line_no`).

### 4. Relationships

- `file_id` → `meta.source_file`.
- `raw.text_kv` rows point back here on (`file_id`, `line_no`): every pair came from exactly one
  line; a line has zero or more pairs.
- `core` text rows carry `object_no`, not `line_no`; to reach a `core` row's lines, go through
  `raw.text_kv` (`object_no` → `line_no`).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `line_no` | `BIGINT` | no | position | 1-based line number in the body |
| `line` | `VARCHAR` | no | the line | the line without its `\n`, otherwise untouched: trailing spaces kept (AGENTS.md §4.4), empty for a blank line |

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable.

### 8. Issues

None are raised for this table. The text reader's issues (`stray_line`, `duplicate_key`) are
about how lines were turned into pairs; the lines themselves are here regardless.

### 9. Example

Shared with `raw.text_kv` §9: one reservation file. The empty case is a file whose body is the
one line `No reservations in the system`: one row here, `line_no` 1, and no `raw.text_kv` row.

### 10. Invariants

- (`file_id`, `line_no`) is unique; `line_no` runs from 1 with no gaps.
- **The round trip** (`../implementation-plan.md` §12.4): the `line` values of a file in
  `line_no` order, joined with `\n` and ended with `\n`, reproduce the body bytes exactly.
- An empty reservation file has exactly one row and no `raw.text_kv` rows, and
  `meta.source_file` records 0 objects.
- Row counts on the example are measured in M1 (the evidence file gives body bytes, not lines).

### 11. Checked on

Slurm 26.05.4 *(example)*.

### 12. TO VERIFY

- **The final newline.** The round-trip rule assumes every text body ends with `\n`. If a body
  can end without one, the rule needs a way to say so; the M1 round-trip test on the example and
  a synthetic cut-short body settle it.
- **Encoding:** as the records layout's item.

### 13. Changes

- **1.0:** first version.

### 14. Children

None.

---

## raw.text_kv

**Layer:** raw · **Added in schema version:** 1.0

### 1. Purpose

One row per key/value pair the text reader found, with the object and line it belongs to. It is
what `store/rebuild.py` turns back into `TextObject`s (`../implementation-plan.md` §8.6), and
the place to look up how any text key was printed before `core` typed it.

### 2. Sources

The four text sources of `raw.text_line` §2. Two readers fill it:
- **node, partition, reservation:** `read_text` (`../implementation-plan.md` §6.4): the
  upstream "Text parse rule". Free-text keys (one constant per source module) take the rest of
  their line; every other token splits at its first `=`. Each pair is a row.
- **config:** `read_config` (`../implementation-plan.md` §6.4; AGENTS.md §4.5): every
  `Key = Value` line is a row with its `section`.

### 3. Grain and keys

- **One row per:** pair, in the order the reader found it on its line.
- **Key within a file:** (`line_no`, `ord`): the line, and the pair's 0-based position on it. A
  free-text key's pair is `ord` 0 and the only pair on its line.
- **Key across the store:** (`file_id`, `line_no`, `ord`).
- **Not a key:** (`object_no`, `key`). A key can repeat within one object (`duplicate_key`), and
  both rows are kept; `core` takes the last.

### 4. Relationships

- `file_id` → `meta.source_file`; (`file_id`, `line_no`) → `raw.text_line`.
- `core` rows of the same source carry `object_no`, so `core.scontrol_node` ⇄ `raw.text_kv` is
  1:n on (`file_id`, `object_no`). For config, `core.scontrol_config` is keyed (`section`,
  `key`), and its rows join here on (`file_id`, `section`, `key`), n:1 only when a key repeats.
- The distinct (`file_id`, `key`) pairs of a file, and for config (`file_id`, `section`, `key`),
  are that file's `meta.source_field` rows of the text kind (`meta.md`).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `line_no` | `BIGINT` | no | position | the `raw.text_line` the pair was read from |
| `ord` | `BIGINT` | no | position | the pair's 0-based position on its line |
| `object_no` | `BIGINT` | no | `TextObject.object_no` | 1-based object number in the body; always 1 for config |
| `object_kind` | `VARCHAR` | no | `TextObject.kind` | the object's start key: `NodeName`, `PartitionName`, `ReservationName`; `config` for a config file |
| `object_name` | `VARCHAR` | yes | `TextObject.name` | the start key's value; NULL for config, which has no object name |
| `section` | `VARCHAR` | yes | `ConfigBody.settings` | config only: `main` for the settings before any heading, else the heading line without its trailing `:` (AGENTS.md §4.5). NULL for node, partition and reservation |
| `key` | `VARCHAR` | no | `TextPair.key`, or the setting's key | as printed: `AllocNode:Sid`, `CPUs/Task`, `PriorityWeightAge` |
| `value` | `VARCHAR` | no | `TextPair.value`, or the setting's value | as printed, after the reader's one change: trailing spaces are stripped (`../implementation-plan.md` §6.4). A stray token or line is already appended to it (`stray_line`). `''` when the key had nothing after its `=` |

**How config fits.** A config file is one object (AGENTS.md §4.5), so its pairs have
`object_no` 1, `object_kind` `config`, `object_name` NULL and `section` set. The other three
sources leave `section` NULL. The `Configuration data as of <epoch>` line, the section headings
and the status lines are not pairs; they are `raw.text_line` rows only. `core.scontrol_config`
makes rows from the `as of` line and the status lines (D-012; `core.scontrol_config.md`), so
`store/rebuild.py` rebuilds the config body from the settings here plus the `raw.text_line`
rows that are not pairs (`../implementation-plan.md` §8.6).

**The empty reservation file.** `No reservations in the system` is one `raw.text_line` row and
no row here; zero objects, no issue (`../implementation-plan.md` §6.4).

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable.

### 8. Issues

| Code | What the row here holds |
|---|---|
| `stray_line` | the previous pair's `value` with the stray token or line appended; the stray line has no row of its own, and `raw.text_line` has it exactly *(example: none in any text file)* |
| `duplicate_key` | both rows, each with its own `line_no` and `ord` |

### 9. Example

A reservation file with one object over two lines, whose `Comment` is a free-text key, as the
reader splits it into `raw.text_line` and `raw.text_kv` rows. The runnable cases are in
`tests/reference_data/scontrol-reservation/`, and the reader traps in `tests/bodies/`.

```json
{
  "input": {
    "source": "scontrol-reservation",
    "format": "text",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "lines": [
      "ReservationName=maint StartTime=1800000000 EndTime=1800086400 Nodes=n[001-004] ",
      "   Comment=rack move, second row",
      ""
    ]
  },
  "expect": {
    "raw.text_line": [
      {"line_no": 1, "line": "ReservationName=maint StartTime=1800000000 EndTime=1800086400 Nodes=n[001-004] "},
      {"line_no": 2, "line": "   Comment=rack move, second row"},
      {"line_no": 3, "line": ""}
    ],
    "raw.text_kv": [
      {"line_no": 1, "ord": 0, "object_no": 1, "object_kind": "ReservationName", "object_name": "maint", "section": null, "key": "ReservationName", "value": "maint"},
      {"line_no": 1, "ord": 1, "object_no": 1, "object_kind": "ReservationName", "object_name": "maint", "section": null, "key": "StartTime", "value": "1800000000"},
      {"line_no": 1, "ord": 2, "object_no": 1, "object_kind": "ReservationName", "object_name": "maint", "section": null, "key": "EndTime", "value": "1800086400"},
      {"line_no": 1, "ord": 3, "object_no": 1, "object_kind": "ReservationName", "object_name": "maint", "section": null, "key": "Nodes", "value": "n[001-004]"},
      {"line_no": 2, "ord": 0, "object_no": 1, "object_kind": "ReservationName", "object_name": "maint", "section": null, "key": "Comment", "value": "rack move, second row"}
    ]
  }
}
```

A config line `PriorityWeightAge         = 1000` under no heading gives one row: `object_no` 1,
`object_kind` `config`, `object_name` NULL, `section` `main`, `key` `PriorityWeightAge`,
`value` `1000`.

### 10. Invariants

- (`file_id`, `line_no`, `ord`) is unique; within a line, `ord` runs from 0 with no gaps.
- Every row's (`file_id`, `line_no`) exists in `raw.text_line`.
- Within a file, `object_no` is non-decreasing in `line_no`, and every object's first pair has
  `key` = `object_kind` and `value` = `object_name`; for config, every row has `object_no` 1,
  `object_kind` `config` and a non-NULL `section`.
- `section` is NULL exactly when the source is not `scontrol-config`.
- **Rebuild:** grouping a file's rows by `object_no` gives `TextObject`s equal to the reader's
  output on the same body, pairs in (`line_no`, `ord`) order; for config, together with the
  `raw.text_line` rows that have no row here, a `ConfigBody` equal to `read_config`'s.
- **Counts on the example** (`../evidence/field-profiles.md`): objects 1,317 (node), 157
  (partition), 21 (reservation), 1 (config); distinct keys 39, 36, 20 and 235 (config, in 2
  sections: `main` 216 and `Cgroup Support Configuration` 19); 0 stray lines; 1 config status
  line, which is a `raw.text_line` row only. Pair counts are measured in M1.

### 11. Checked on

Slurm 26.05.4 *(example)*; the "Text parse rule" of `../../../scripts/snapshot-plans/README.md`.

### 12. TO VERIFY

- **`object_kind` for config.** `config` is this file's choice; `TextObject.kind` is otherwise a
  start key. Confirm the word when `bodies/text.py` is written; its home is then that module.
- **Section names as printed.** `main` is the reader's word for the unnamed first section
  (`../implementation-plan.md` §6.4); the headings are kept as printed without the `:`. Confirm
  that no heading has trailing spaces or other decoration in the example.
- **Trailing-space stripping** is the one change `value` undergoes. Confirm against the round
  trip that nothing else is altered (no `=` splitting inside a free-text value, no quoting).

### 13. Changes

- **1.0:** first version.

### 14. Children

None.

---

## raw.json_doc

**Layer:** raw · **Added in schema version:** 1.0

### 1. Purpose

One row per JSON file: the document without its items. With `raw.json_item` it reproduces the
whole document, and it is where Slurm's own `errors` and `warnings` can be read.

### 2. Sources

Every source whose `# format:` is `json`: `scontrol-job` (collection `jobs`), `sacctmgr-assoc`
(`associations`) and `sacctmgr-qos` (`qos`) (AGENTS.md §4.6). The reader is
`../implementation-plan.md` §6.5: the header block is stripped and the rest parsed as one
document; the collection is the one top-level list other than `errors` and `warnings`.

### 3. Grain and keys

- **One row per:** file.
- **Key within a file:** none needed; **key across the store:** `file_id`.

### 4. Relationships

- `file_id` → `meta.source_file`, which also carries the data_parser version taken from this
  document's `meta.plugin.data_parser` (`meta.md`).
- `raw.json_item` has this file's items, 1:n on `file_id`.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `collection` | `VARCHAR` | no | `JsonDoc.collection` | the name of the top-level key that held the items and was removed: `jobs`, `associations` or `qos` |
| `document` | `JSON` | no | `JsonDoc.document` | the parsed top-level object with the collection key removed; every other top-level key kept with its value |

**What `document` keeps.** Everything at the top level except the collection: `meta` (with
`plugin.data_parser`, `slurm.release`, `slurm.cluster`, `client`, …), `errors`, `warnings`, and
for `scontrol-job` the scalars `last_backfill` and `last_update` *(example: those are the
top-level keys of all three sources; `errors` and `warnings` are empty in each)*. Any key a
future Slurm adds at the top level is kept too, because the rule is "remove the collection",
not "keep this list". The collection key is absent from `document`, not present and empty; its
name is the `collection` column.

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable.

### 8. Issues

| Code | What the row here holds |
|---|---|
| `json_errors` | the non-empty `errors` or `warnings`, inside `document` |
| `unsupported_format` | nothing: a body with no collection, or more than one, gets no `raw` rows (`../implementation-plan.md` §6.5) |

### 9. Example

Shared with `raw.json_item` §9.

### 10. Invariants

- `file_id` is unique.
- `document` has no key named `collection`'s value.
- **The round trip** (`../implementation-plan.md` §12.4): `document` with the key `collection`
  added, holding the `raw.json_item.item` values of the file in `item_no` order, equals the
  original parsed body as JSON (structural equality; key order is not part of it).
- `collection` is `jobs` for `scontrol-job`, `associations` for `sacctmgr-assoc`, `qos` for
  `sacctmgr-qos` *(example)*.
- Counts on the example: 3 rows, one per JSON file.

### 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*.

### 12. TO VERIFY

- **Reading `document` in SQL.** DuckDB's JSON functions (`->>`, `json_extract`) are what
  downstream would use to read `errors` or `warnings`; confirm in M1 that the `json` extension
  is available offline in the pinned DuckDB, as the time-zone type's ICU extension was not
  (D-016).
- **Whether the test-data builder takes a document.** README §14.3 gives `"items"` for JSON
  cases; a case that checks `document` needs the builder to take the other top-level keys too.

### 13. Changes

- **1.0:** first version.

### 14. Children

None.

---

## raw.json_item

**Layer:** raw · **Added in schema version:** 1.0

### 1. Purpose

One row per item of a JSON collection, the item whole. It is the input to rebuilding every
JSON source's `core` tables (D-005, `../implementation-plan.md` §8.6), and the place to read a
JSON path that `core` doesn't map.

### 2. Sources

The three JSON sources of `raw.json_doc` §2. One row per element of the collection list, in
list order.

### 3. Grain and keys

- **One row per:** collection item.
- **Key within a file:** `item_no`, 1-based position in the collection list.
- **Key across the store:** (`file_id`, `item_no`).

### 4. Relationships

- `file_id` → `meta.source_file` and `raw.json_doc`.
- `core` rows of the same source carry `item_no` (README §6), so `core.scontrol_job` ⇄
  `raw.json_item` is 1:1 on (`file_id`, `item_no`), and a `core` child table's rows reach their
  item through their parent's `item_no`.
- The leaf paths of a file's items are its `meta.source_field` rows of the JSON kind
  (`meta.md`).

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `item_no` | `BIGINT` | no | position | 1-based position in the collection list |
| `collection` | `VARCHAR` | no | `JsonDoc.collection` | the collection's name, as `raw.json_doc.collection`; repeated here so a query on items needs no join (AGENTS.md §5.5) |
| `item` | `JSON` | no | one element of `JsonDoc.items` | the item, whole: every path, including the ones `core` maps, and every `{set, infinite, number}` wrapper as Slurm wrote it |

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable: every path of every item is here. The `unmapped_field` issue
(`../implementation-plan.md` §11) says which paths no `core` table reads.

### 8. Issues

None are raised for this table.

### 9. Example

A QOS file with one item and an otherwise empty document, as it lands in `raw.json_doc` and
`raw.json_item`. The `document` is given in the input so that the expectation can show it (§12
of `raw.json_doc`). The runnable cases are in `tests/reference_data/sacctmgr-qos/`.

```json
{
  "input": {
    "source": "sacctmgr-qos",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "document": {"meta": {"plugin": {"data_parser": "data_parser/v0.0.45"},
                          "slurm": {"release": "26.05.4", "cluster": "demo"}},
                 "errors": [], "warnings": []},
    "items": [
      {"id": 7, "name": "normal", "priority": {"set": true, "infinite": false, "number": 10}}
    ]
  },
  "expect": {
    "raw.json_doc": [
      {"collection": "qos",
       "document": {"meta": {"plugin": {"data_parser": "data_parser/v0.0.45"},
                             "slurm": {"release": "26.05.4", "cluster": "demo"}},
                    "errors": [], "warnings": []}}
    ],
    "raw.json_item": [
      {"item_no": 1, "collection": "qos",
       "item": {"id": 7, "name": "normal", "priority": {"set": true, "infinite": false, "number": 10}}}
    ]
  }
}
```

### 10. Invariants

- (`file_id`, `item_no`) is unique; `item_no` runs from 1 with no gaps, and the row count of a
  file equals `meta.source_file`'s item count.
- `collection` equals `raw.json_doc.collection` of the same file.
- The round trip of `raw.json_doc` §10 holds.
- **Counts on the example** (`../evidence/field-profiles.md`, "Bundle"): 11,048 `jobs`, 11,717
  `associations`, 157 `qos`.
- **Size** *(example)*: the decompressed JSON bodies are 82.6 MB (`scontrol-job`), 11.4 MB
  (`sacctmgr-assoc`) and 0.2 MB (`sacctmgr-qos`) per bundle. This table dominates the store's
  growth; M1 measures it before D-005 is relied on (`../implementation-plan.md` §8.8 and §13).

### 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*.

### 12. TO VERIFY

- **Store growth** at a 5-minute cadence, measured in M1 (`../implementation-plan.md` §13). The
  options if the budget is exceeded are listed in §8.8 there, and none is decided here.
- **Loading path.** If `json.loads` of the job body exceeds the memory budget, the items may be
  loaded with DuckDB's own JSON reader (`../implementation-plan.md` §13). The columns here don't
  change either way.

### 13. Changes

- **1.0:** first version.

### 14. Children

None.

---

## raw.unsplittable_record

**Layer:** raw · **Added in schema version:** 1.0

### 1. Purpose

One row per stretch of a records body that the reader could not split into whole records, kept
as text so that nothing is dropped, padded or truncated (AGENTS.md §4.3). It is the error
evidence a user needs to take upstream, and the missing piece of the round trip.

### 2. Sources

Every records source (the records layout, §2). Filled from `RecordsBody.unsplittable`
(`../implementation-plan.md` §3), which the reader produces in step 4 of §6.3 there: a stretch
whose separator count never reaches the header row's, which happens for a cut-short last
record, and would happen for a count above it. *(example: none in any file; the body-reader
traps of `../implementation-plan.md` §12.2 are the only cases.)*

### 3. Grain and keys

- **One row per:** unsplittable stretch.
- **Key within a file:** `record_no`, the first record number the stretch takes in the file's
  sequence (the records layout, §3).
- **Key across the store:** (`file_id`, `record_no`).

### 4. Relationships

- `file_id` → `meta.source_file`.
- Shares the `record_no` sequence of `raw.<source>` for the same file: no `record_no` appears in
  both tables, and together they number every record of the body.
- Each row has one `malformed_record` issue in `meta.parse_issue`, with `position` =
  `record_no`.
- No `core` row comes from a stretch.

### 5. Columns

| Column | Type | Null? | Filled from | Meaning |
|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | the snapshot file (→ `meta.source_file`) |
| `record_no` | `BIGINT` | no | position | the first record number the stretch takes in the file's sequence |
| `record_no_last` | `BIGINT` | no | position | the last record number it takes: `record_no` + the number of `\x1e\n`-terminated records the stretch covers − 1. Equal to `record_no` for a single cut-short record |
| `text` | `VARCHAR` | no | the stretch's bytes | exactly as the body holds them, separators and any terminators included, decoded as the records layout's §5 says |

### 6. Paired columns

None.

### 7. Raw-only fields

Not applicable.

### 8. Issues

| Code | When |
|---|---|
| `malformed_record` | one per row, severity error; the file's `ingest_status` becomes `partial` (`../implementation-plan.md` §8.4) |

### 9. Example

A squeue body whose last record is cut short: it has two fields where the header row has three,
and no terminator. Written in the records form of README §14.3, the builder cannot cut a record,
so this case is a body-reader trap in `tests/bodies/` instead; here is what it expects.

```json
{
  "input": {
    "source": "squeue",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "body": "JobArrayId\t\u001fJobId\t\u001fState\u001e\n1001\t\u001f1001\t\u001fRUNNING\u001e\n1002\t\u001f1002"
  },
  "expect": {
    "raw.squeue": [
      {"record_no": 1, "JobArrayId": "1001", "JobId": "1001", "State": "RUNNING"}
    ],
    "raw.unsplittable_record": [
      {"record_no": 2, "record_no_last": 2, "text": "1002\t\u001f1002"}
    ]
  }
}
```

### 10. Invariants

- (`file_id`, `record_no`) is unique; `record_no_last` ≥ `record_no`; no `record_no` of this
  table appears in the file's `raw.<source>` rows, and the two tables together cover
  1 … `max(record_no_last)` with no gaps.
- `text` never has the header row's number of separators arranged as whole records; otherwise it
  would have been split.
- The round trip of the records layout (§10) splices `text` in at `record_no`, unchanged.
- One `malformed_record` issue per row.
- Counts on the example: 0 rows. The file's `ingest_status` is `partial` whenever this table has
  a row for it.

### 11. Checked on

Slurm 26.05.4 *(example)*; synthetic cases only.

### 12. TO VERIFY

- **`record_no_last`.** `RecordsBody.unsplittable` is `(record_no, bytes)`
  (`../implementation-plan.md` §3). Keeping the range here needs the reader to also report how
  many terminator-split records the stretch covered, or the writer to count the terminators in
  `text`. The consistency pass settles which, and amends §3 if the tuple grows.
- **`text` holds the original bytes,** terminators included, so that the round trip stays exact.
  Confirm the reader keeps the original slice of the body for a leftover stretch.

### 13. Changes

- **1.0:** first version.

### 14. Children

None.
