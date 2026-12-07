# Decisions

Each entry records what was decided, why, and what it changes. Entries are never edited after
they are confirmed. To change one, add a new entry that supersedes it, and mark the old one
`superseded by D-…`.

**Status:**
- `decided`: settled with the user. D-010 to D-018, D-020 to D-023 and D-024 to D-027 were
  confirmed on 2026-11-14; D-028 was stated by the user the same day.
- `proposed`: written during Stage 1 or when its review was applied; the user confirms or changes it.
- `superseded by D-…`: replaced by a later entry. Kept for the record.

| ID | Date | Decision | Status |
|---|---|---|---|
| D-001 | 2026-11-13 | Names: `slurmsnap-common`, `slurmsnap-ingest`, CLI `slurmsnap-ingest` | decided |
| D-002 | 2026-11-13 | One DuckDB file accumulates every bundle | superseded by D-028 |
| D-003 | 2026-11-13 | Memory is stored in bytes | decided |
| D-004 | 2026-11-13 | The shared library is a uv workspace member in this repository | decided |
| D-005 | 2026-11-13 | `raw.json_item` keeps every JSON item | decided |
| D-006 | 2026-11-13 | The sacct key is `JobID`, not `JobIDRaw` | decided |
| D-007 | 2026-11-13 | One companion suffix, `_unlimited`; printed forms use `_printed` | decided |
| D-008 | 2026-11-13 | TRES child tables: one per parent, one shared shape, a unit on every row | decided |
| D-009 | 2026-11-13 | Scalar limits are columns on the parent; only TRES limits go in long form | decided |
| D-010 | 2026-11-14 | TRES-minutes are kept as TRES-minutes, not converted | decided |
| D-011 | 2026-11-14 | Sentinel words are mapped per column, never globally | superseded by D-015 |
| D-012 | 2026-11-14 | Table-list changes from the evidence | decided |
| D-013 | 2026-11-14 | Steps: `step_id` for numbered steps, `step_name` on every step row | decided |
| D-014 | 2026-11-14 | Views live in schema `core` | decided |
| D-015 | 2026-11-14 | Value profiles replace per-column sentinel lists | decided |
| D-016 | 2026-11-14 | Times are `TIMESTAMP`, always UTC, not `TIMESTAMPTZ` | decided |
| D-017 | 2026-11-14 | The schema has one owner per phase: the table file, then the source module | decided |
| D-018 | 2026-11-14 | Reference test data lives in `tests/reference_data/`, never in markdown | decided |
| D-019 | 2026-11-14 | Shared child-table shapes are specified once; child-table files are stubs | superseded by D-023 |
| D-020 | 2026-11-14 | A collapsed array record has `job_ref` = its `job_id` | decided |
| D-021 | 2026-11-14 | Vocabulary: source module, paired column, `unsplittable_record`, `Column`/`Table`, test data | decided |
| D-022 | 2026-11-14 | `docs/engineering-standards.md` is binding on every change | decided |
| D-023 | 2026-11-14 | One table file per parent table, with its children inside; `meta`, `raw` and the views one file each | decided |
| D-024 | 2026-11-14 | `raw` column names for case-colliding fields: `%A` → `"%A_upper"`, `%a` → `"%a_lower"` | decided |
| D-025 | 2026-11-14 | The sacct dedup key includes `submit_at`, as the guard against job-id wrap | decided |
| D-026 | 2026-11-14 | Conventions settled in the Stage-2 consistency pass | decided |
| D-027 | 2026-11-14 | Development dependencies and the build backend | decided |
| D-028 | 2026-11-14 | One store per snapshot bundle; nothing is merged across bundles | decided |
| D-029 | 2026-11-14 | `NOT NULL` only on provenance, position, key and shape columns | decided |
| D-030 | 2026-11-20 | The handover document `docs/STORE_CONTENTS.md` is part of the downstream contract | proposed |

## D-001: Package and command names

- **Decision:** the shared library is `slurmsnap-common` (import `slurmsnap_common`). The tools
  are `slurmsnap-ingest` (import `slurmsnap_ingest`). The command-line tool is `slurmsnap-ingest`.
- **Why:** these were AGENTS.md §10's working names, and the user adopted them as they were.
- **Changes:** AGENTS.md and README.md no longer call them working names.

## D-002: One accumulating store (superseded by D-028)

- **Decision:** one DuckDB file holds every bundle ever ingested. The unit of ingest is the
  file: it is identified by the SHA-256 of its bytes, written in one transaction, and
  ingesting it again does nothing.
- **Why:**
  - downstream queries across time without having to `ATTACH` many files;
  - provenance is per file anyway (AGENTS.md §3.1).
- **Changes:**
  - a major schema change needs a rebuild path: `core` is rebuilt from `raw` and `meta`
    (`plans/implementation-plan.md` §8);
  - the store's growth per bundle must be measured (milestone 1).

## D-003: Memory in bytes

- **Decision:** every memory amount is a `BIGINT` with the suffix `_bytes`, converted with
  1024-based units (Slurm's `M` is MiB).
- **Why:** bytes are lossless for every form Slurm prints: bare MiB, suffixed values, sacct's
  `--noconvert` values. They are also unambiguous.
- **Changes:** accumulated quantities are not memory amounts; see D-010.

## D-004: The shared library lives here

- **Decision:** `packages/slurmsnap-common/` is a uv workspace member next to
  `packages/slurmsnap-ingest/`. It never imports the ingest package. It can move to its own
  repository later without code changes.
- **Why:** AGENTS.md §3.3. It is too early for a second repository.

## D-005: Keep every JSON item

- **Decision:** `raw.json_item` stores every item of every JSON collection as DuckDB `JSON`,
  including the paths that `core` maps.
- **Why:** the raw round trip (AGENTS.md §5.5), and rebuilding `core` after a major schema
  change (D-002), both need the whole item.
- **Changes:** the store's growth is dominated by `scontrol-job` (82.6 MB uncompressed per
  bundle in the example). Milestone 1 measures it.

## D-006: The sacct key is `JobID`

- **Decision:** a sacct row is keyed by its printed `JobID`: job rows `N` or `N_k`, step rows
  `N.batch`, `N_k.extern`, `N.0`, … This holds within a file, and for deduplication across
  files together with `cluster`.
- **Why** *(measured on the example, `plans/evidence/field-profiles.md`)*:
  - `JobID` is unique: 40,317 distinct values in 40,317 rows.
  - `JobIDRaw` is not: 36,518 distinct values, 115 of them repeated. sacct prints every
    pending array task as `N_k`, and all the tasks of one array share its `JobIDRaw`.
  - A task's `JobIDRaw` changes when the task is split off; its `JobID` does not.
- **Changes:**
  - AGENTS.md §5.4 and §5.6 said `JobIDRaw`; they are corrected.
  - Upstream's `snapshot-plans/README.md` ("Cadence") says "`JobIDRaw` (plus the step id)".
    That has been reported to the user, and not edited here.
  - Job-id wrap in a store that keeps growing is settled in `plans/tables/core.sacct_job.md`.

## D-007: Companion suffixes

- **Decision:** a value that Slurm can print as unlimited (`UNLIMITED`, `INFINITE`, or a JSON
  wrapper with `infinite: true`) gets a `BOOLEAN` companion column `<column>_unlimited`, and
  the value itself is NULL. A kept printed form is `<column>_printed`.
- **Why:** AGENTS.md used both `_infinite` (§4.6) and `_unlimited` (§4.7, §5.3). One name per
  concept.
- **Changes:** AGENTS.md §4.6 now says `_unlimited`.

## D-008: TRES child tables

- **Decision:** every parent that carries TRES values gets its own `<parent>_tres` (or
  `<parent>_tres_limit`) table, with the shared shape in `plans/tables/README.md` §8. The value
  is a `DOUBLE`, and every row has a `unit`.
- **Why:**
  - one generic TRES table would need a polymorphic or sparse key, which breaks typed joins;
  - the unit varies by TRES type and context (bytes, counts, seconds, TRES-minutes), so a
    single per-column unit can't describe it.

## D-009: Limits

- **Decision:** scalar limits (jobs, submits, wall clock, grace time, factors) are typed columns
  on `sacctmgr_assoc` and `sacctmgr_qos`. Only TRES limits go to `…_tres_limit`. Each of those
  rows carries the exact `json_path` it came from, and Slurm's limit name (`GrpTRES`,
  `MaxTRESPerUser`, …).
- **Why:**
  - one-to-one data is flattened (AGENTS.md §4.6);
  - upstream C12 and C13 still mark the JSON-path-to-limit-name mapping TO VERIFY. The path is
    the fact; the name is the mapping.

## D-010: TRES-minutes stay TRES-minutes

- **Decision:** values that accumulate a TRES over time (sshare `GrpTRESMins`, `GrpTRESRaw`
  and `TRESRunMins`; the `minutes` limits) are stored as printed, with
  `unit = 'tres_minutes'`. For `mem` that means MiB-minutes. They are not converted to
  byte-seconds.
- **Why:** they are not memory amounts (D-003). Converting would change Slurm's numbers into
  much larger ones without making them easier to compare with what Slurm prints or enforces.

## D-011: Sentinel words per column (superseded by D-015)

- **Decision:** each column declares which sentinel words mean NULL (and which mean
  unlimited). No word is mapped to NULL globally.
- **Why:** *(example)* a QOS is named `unlimited`. A global sentinel map would turn its name
  into NULL.

## D-012: Table-list changes from the evidence

Against the approved plan's inventory:
- **Added `core.sacct_job_partition`:** 643 sacct `Partition` values are comma lists.
- **Added `core.squeue_job_dependency` and `core.scontrol_job_dependency`:**
  - `Dependency` holds parseable items, e.g. `afterok:N(unfulfilled)` and
    `aftercorr:N_*(unfulfilled)`, joined by commas;
  - AGENTS.md §1 says downstream never splits fields.
- **Dropped `core.sprio_priority_tres`:** sprio `%t` and `%T` are empty in every one of the
  4,364 rows.
- **`sshare_share.assoc_id` comes from sshare `ID`:** all 11,717 IDs match a sacctmgr
  association, with the same account and user.
- **The config "as of" epoch** becomes a `core.scontrol_config` row (`section='status'`,
  `key='as_of'`), not a column on `meta.source_file`. That keeps `meta` source-agnostic.

## D-013: Step identity

- **Decision:** a step row has `step_name` = the text after the `.` in its `JobID` (`batch`,
  `extern`, `interactive`, `0`, `1`, …). It also has `step_id BIGINT`, which is set only when
  that text is a number. Slurm's internal step-id values (such as the magic numbers for batch
  and extern steps) are never stored.
- **Why:** AGENTS.md §5.3 says NULL, not magic numbers.

## D-014: Views in `core`

- **Decision:** the views (`latest_<table>`, `sacct_job_dedup`, `sacct_step_dedup`) live in
  schema `core`, next to the tables they read.
- **Why:** downstream reads `core`, and a view is part of the same contract.

## D-015: Value profiles

- **Decision:** the words that mean NULL or unlimited are declared once, as a small number of
  **named value profiles** in `slurmsnap_common/values/sentinels.py`. Every column names its
  profile. A column whose words differ from its profile says so explicitly, in its own
  declaration, and that is rare enough to be informative. The starting profiles, to be settled
  against the evidence file in milestone 2:

  | Profile | NULL words | Unlimited words | Used by |
  |---|---|---|---|
  | `NAME` | the empty string only | — | names that are keys or joins: `account`, `qos`, `user_name`, `partition`, `node_name` |
  | `TEXT` | `(null)`, `N/A`, `n/a`, `NA`, `None`, `NONE`, `NotSet`, empty | — | optional text and optional names: comments, commands, paths, reasons |
  | `NUMBER` | `N/A`, `*` (any), empty | — | counts and ids |
  | `TIME` | `N/A`, `None`, `NONE`, `Unknown`, empty | — | epoch columns |
  | `DURATION` | `INVALID`, `N/A`, `None`, `NONE`, empty | `UNLIMITED`, `INFINITE` | durations |
  | `SIZE` | `N/A`, empty | `UNLIMITED`, `INFINITE` | memory and disk amounts |

- **Why:**
  - D-011's one fact, that a QOS is named `unlimited` *(example)*, says that **name columns**
    must treat no word as a sentinel. It does not follow that each of some 600 columns should
    carry its own copy of a small set. `core.squeue_job.md` had `text(null={"(null)"})` 23
    times, and the day squeue prints `(null)` somewhere new, 40 declarations would change.
  - Seven lists in one file can be read, tested and changed. Six hundred cannot.
  - The `NAME` profile keeps D-011's intent: no word is a sentinel in a name column.
- **Changes:**
  - supersedes D-011;
  - the parser signatures in `plans/implementation-plan.md` §5 take a `profile`, not `null=`;
  - `plans/tables/README.md` §7 and §11, and `core.squeue_job.md`, cite profiles;
  - the set of fields that may hold a newline is **derived** from the `Column` declarations
    (`multiline=True`), a flag separate from the profile because a `NAME` such as `job_name`
    can span lines too. The hand-written `never_newline` list is gone.

## D-016: Times are `TIMESTAMP`, always UTC

- **Decision:** every point in time in `core` and `meta` is a DuckDB `TIMESTAMP`, holding UTC,
  with the `_at` suffix. `meta.column_catalog` says "UTC" in the unit column of every such
  column, and `docs/schema.md` says it once at the top. `TIMESTAMPTZ` is not used.
- **Why:**
  - every time in the input is epoch seconds, which are UTC already. There is nothing to
    convert;
  - `TIMESTAMPTZ` in DuckDB brings in the ICU extension, a `SET TimeZone` on every
    connection, and a milestone-0 check that ICU loads offline: three moving parts to represent
    "UTC". With `TIMESTAMP` there is nothing to load, set or check;
  - the only thing lost is that a SQL client cannot tell from the type alone that the values
    are UTC. The suffix, the catalog and the schema document say so.
- **Trade-off, stated plainly:** a downstream client that forgets the convention reads the
  values as local time. If a concrete downstream need for a self-describing type appears
  before the first store is relied on, this entry is superseded, and the cost is one type name
  in the DDL generator.
- **Changes:** `AGENTS.md` §4.7 and §5.3, `plans/tables/README.md` §2, §3 and §6, both example
  tables, and `plans/implementation-plan.md` §8.5 say `TIMESTAMP`. Milestone 0 drops the ICU
  check.

## D-017: One owner for the schema, per phase

- **Decision:** a table's column list has exactly one owner at a time.
  - **While planning:** the table's file in `plans/tables/`.
  - **From the milestone that writes its source module:** the module's `Table` declarations,
    and the `docs/schema.md` generated from them. At that moment the column table in the
    markdown file is **replaced** by a pointer to `docs/schema.md`. The rest of the file
    (purpose, grain, keys, relationships, quirks, TO VERIFY) stays.
  - No test compares the markdown with the code. The one staleness check is on the generated
    document: regenerating `docs/schema.md` and `docs/issues.md` must produce no diff.
- **Why:** the previous plan transcribed the markdown into code and then kept the two in step
  with a test, for the whole build. A test that compares two hand-maintained copies only says
  "you forgot the other file". Having one file is the fix.
- **Changes:** `plans/implementation-plan.md` §4.3 and §12.6 (the "TableSpecs vs table files"
  check is dropped); `plans/README.md`, "How plans/ relates to docs/".

## D-018: Reference test data lives in `tests/reference_data/`

- **Decision:** the input → expected-rows cases that test the source modules are files:
  `tests/reference_data/<source>/<case>.json`, one case each, in the `{"input": …,
  "expect": …}` form. The test suite reads that directory and nothing else. A table file's §9
  shows one case inline, for the reader, and links to the directory. Markdown is never parsed
  by a test.
- **Why:** a failing test must point at a data file in `tests/`, not at a JSON object inside a
  27 KB document. Editing a test must not mean editing documentation, and a stray backtick in a
  document must not break the suite.
- **Changes:** `plans/implementation-plan.md` §12.3; `plans/tables/README.md` §14.3; the
  helper `tests/fixtures.py` is named `tests/make_snapshot.py`, for what it does.

## D-019: Shapes once, stubs for the rest (superseded by D-023)

- **Decision:** the child-table layouts that many parents share are specified once each, in
  `plans/tables/shapes/`: the TRES table, the node list, the name list, the partition list and
  the dependency list. Each child table that uses a shape has a **stub** file: its parent, its
  source fields and `kind` values, anything that differs from the shape, and its count on the
  example bundle. Ten to twenty lines. In code, each shape is one function in `columns.py`
  that builds the `Table` from a parent and a `kind` → source map, and the stub and the call
  site say the same thing.
- **Why:** 43 `core` tables, of which about 26 are children with one of five shapes. Twenty
  copies of one column table will drift; someone fixing the TRES unit rule would fix fourteen
  files and miss six. One shape file and one function cannot drift from themselves.
- **The alternative, which needs the user's yes:** one file per *parent* table, with its
  children as a table inside it. That cuts the file count from 65 to about 25 and removes the
  stubs. It changes the instruction "one file per table", so it is offered here and not taken.
- **Changes:** `plans/tables/README.md` §1, §8, §14 and §15; `plans/README.md`, Stage 2.

## D-020: A collapsed array record's `job_ref` is its `job_id`

- **Decision:** in `core.scontrol_job`, a pending array whose tasks have not been split off is
  one record. Its `job_ref` is `N`, equal to its `job_id`; `array_job_id` is `N`;
  `array_task_id` is NULL; the task expression goes to `array_task_range` and
  `array_task_throttle`. `job_ref` is **never** `N_[range]`.
- **Why:**
  - `N_[1-100]` becomes `N_[2-100]` as soon as task 1 starts, so the same logical record would
    change its key between captures, and a join from squeue's `N_7` to it never matched
    anyway;
  - with `job_ref = job_id`, the invariant "`job_ref` = `job_id` when `array_task_id` is
    NULL" holds in every job table, and the record's key is stable across captures.
- **The join rule, which downstream will look for:** to find the array record of a pending
  task, join on `array_job_id`, not on `job_ref`. `core.scontrol_job.md` and
  `plans/tables/README.md` §5 say so.
- **Changes:** `plans/tables/README.md` §4 and §5; `plans/implementation-plan.md` §7.9.

## D-021: Vocabulary

- **Decision:** the words in `docs/engineering-standards.md` §3.3 are the project's words, in
  documents and in code. In particular: **source module** (not adapter), **paired column**
  (not companion), **`raw.unsplittable_record`** (not quarantine), **`Column`**, **`Table`**
  and **`RawOnly`** (not `FieldSpec`/`TableSpec`), **test data** and **reference data**
  (not fixture), **the document without its items** (not envelope), **safe to run twice** (not
  idempotent), **shared columns** (not canonical).
- **Why:** the first implementer copies the documents' words into class names. Invented or
  borrowed vocabulary makes the code need a glossary. Ordinary words don't.
- **Changes:** every document in `plans/`, `AGENTS.md` and `README.md`; `raw.quarantine`
  becomes `raw.unsplittable_record` in the index.

## D-022: The engineering standards are binding

- **Decision:** `docs/engineering-standards.md` applies to every change in this project, by
  anyone, from this date on. It is not a checklist for the Stage-1 review. A change that
  breaks a standard is not finished. The standards change only by a decision entry.
- **Why:** the Stage-1 review found that nearly every structural problem in the plans was a
  case of the same fact stated in several places, or a mechanism more elaborate than its
  problem. Those are habits, not one-off mistakes, and habits need a standing rule.
- **Changes:** `AGENTS.md` §7 and `plans/README.md` point to the standards; `plans/README.md`
  gives them to every Stage-2 worker.

## D-023: One file per parent table

- **Decision:** `plans/tables/` has one file per **parent** `core` table, and each file ends with
  a §14 "Children" that documents that parent's child tables: a table of the children that use
  a shape (shape, `kind` → source field, departures, counts), and a subsection with a full column
  table for each child whose columns are its own. The `meta` tables share one file (`meta.md`),
  the `raw` tables one (`raw.md`), the views one (`views.md`). The shape files in
  `plans/tables/shapes/` stay the one home of each shape. The result is 12 `core` files, 3
  schema files, 5 shape files and the README: 21 files in place of 65.
- **Why:** the user chose this alternative over D-019's stubs on 2026-11-14. A reader opening a
  parent sees its children on the same page, there are no ten-line files to keep in step with
  their parents, and the `meta` and `raw` tables, which share one grain pattern per schema, are
  described where their siblings are.
- **Changes:**
  - supersedes D-019. The shape functions in `columns.py` and the shape files are unchanged;
  - `core.sacctmgr_qos_tres_limit.md`, the Stage-1 example of a shape child, becomes §14 of
    `core.sacctmgr_qos.md`, whose parent sections are written in Stage 2;
  - the `kind` table in `plans/tables/README.md` §9 is the Stage-2 input; each row moves into
    its parent's §14 as that file is written, and the section becomes a pointer;
  - `plans/tables/README.md` §1, §14 and §15; `plans/README.md`, Stage 2 groups.

## D-024: `raw` column names for fields that differ only in case

- **Decision:** a `raw` column is named exactly as its field, except that a field named `%` plus
  one letter gets `_upper` or `_lower` appended by the letter's case: sprio's `%A` → `"%A_upper"`,
  `%a` → `"%a_lower"`, `%i` → `"%i_lower"`. Every other field name is unchanged. The rule lives in
  `store/writer.py` and depends on the name alone; `meta.source_field` keeps the exact name.
- **Why:** DuckDB compares identifiers case-insensitively even when quoted. The Stage-2 worker
  verified that `CREATE TABLE t ("%A" VARCHAR, "%a" VARCHAR)` fails with "Column with name "%a"
  already exists". sprio's ten factor pairs all collide; no other source has a case-insensitive
  collision in the example. A rule that depended on the other fields present would rename
  differently as fields came and went; a rule on the name alone cannot.
- **Changes:** `AGENTS.md` §5.5 no longer shows `"%A"` as a column name; `plans/tables/raw.md`
  and `plans/implementation-plan.md` §8.4 state the rule.

## D-025: The sacct dedup key includes `submit_at`

- **Decision:** `core.sacct_job_dedup` is one row per (`cluster`, `job_ref`, `submit_at`) and
  `core.sacct_step_dedup` one per (`cluster`, `job_ref`, `step_name`, `submit_at`), from the
  newest usable file.
- **Why:** job ids wrap. In a store that keeps every bundle (D-002), two different jobs can
  share a `JobID` years apart, and a key of (`cluster`, `job_ref`) alone would merge them.
  `Submit` is printed on every sacct row, is fixed at submission, and *(example)* (`JobID`,
  `Submit`) is unique. The alternatives were weaker: `DBIndex` is shared by unsplit array tasks
  and changes when a task splits off; whether `SLUID` is unique per task is not shown by the
  evidence. Settled in `core.sacct_job.md` §12.
- **Open:** whether `Submit` survives a requeue. If it changes, the same job appears twice; a
  Docker test settles it and needs the user's approval first.
- **Changes:** `AGENTS.md` §5.6, `plans/implementation-plan.md` §9, `plans/tables/README.md`
  §15, `plans/tables/views.md`.

## D-026: Conventions settled in the Stage-2 consistency pass

The seven Stage-2 groups raised conventions that the frozen README did not cover, or covered
in two incompatible ways. Settled together, each recorded in its one home:

| Convention | Settled as | Home |
|---|---|---|
| empty JSON lists | stored as `[]`; NULL means the path was absent | `plans/tables/README.md` §7 |
| columns Slurm prints only when set | `optional=True` on the `Column`: NULL is `not set`, no `missing_field` | `implementation-plan.md` §4.1; README §7 |
| counts that can be `UNLIMITED` | profile `LIMIT`; every numeric parser returns the unlimited flag | `implementation-plan.md` §5.1–§5.2 |
| `Unknown`, `NOT_SET` as text sentinels | added to `TEXT` | `implementation-plan.md` §5.1 |
| a blanked sprio specifier | NULL phrase `blanked`; a blanked key gives the file no `core` rows | README §7; plan §7.2 |
| `infinite: true` on a column without `_unlimited` | an `unparsed_value` issue, never a silent NULL | README §7 |
| energy and power | suffixes `_joules`, `_watts` | README §3 |
| priority factor spellings | `fair_share`, `job_size`; `assoc` as in `assoc_id`; `priority` for `%Y` | plan §7.2 |
| the sshare key | `record_no`, the position column; `row_no` is gone | README §15; AGENTS.md §5.4 |
| `(none)` as a text sentinel | added to `TEXT` at the user's request on 2026-11-14, though the example never prints it | `values/sentinels.py` |
| the node reason | `Reason(text, code, detail, user, at, printed)` | plan §5.2 |
| TRES list contexts | `alloc` (default), `usage`, `minutes`, `text`, `billing_weight` | plan §5.2 |
| the config long form | `value_printed`, `line_no` as position, `value_at` among the typed columns | plan §7.8 |
| ingest statuses | `ok`, `partial`, `unsupported`, `failed`; a failed file is retried | plan §8.4 |
| new issue codes | `ingest_failed`, `tree_gap`, `paired_list_mismatch` | plan §11 |
| rebuild and issues | source-module issues are deleted and re-raised under the rebuild's run | plan §8.6 |
| the re-split and the round trip | a stray `\x1e` stays inside the value | plan §6.3 |
| same name, same type | `value_printed` (config), `preempt_mode VARCHAR[]`, `exit_code_status` (scontrol-job) | the table files |
| name lists without `ALL` | no `is_<kind>_all` columns; the §14 row says so | `shapes/name_list_table.md` |

- **Why:** each is a case of the same fact needing one answer across files written in
  parallel. Settling them in one entry keeps the decision log readable; each convention's text
  lives in the home named, not here.

## D-027: Development dependencies and the build backend

- **Decision:** the runtime depends on `duckdb` and `pyarrow` only (AGENTS.md §6.2). The
  development group adds `pytest`, `hypothesis` (property tests, implementation-plan.md §12.1),
  `ruff` and `pyright`. Both packages are built with `hatchling`. The exception classes in
  `slurmsnap_common.store` are `StoreLockedError` and `StoreVersionMismatchError`, as the naming
  rule for exceptions wants, not the shorter names the plan first used.
- **Why:** AGENTS.md §6.2 asks for a reason in this file for any dependency beyond the two
  runtime ones. These four are the project's checks and nothing ships with them; `hatchling` is
  the plain build backend that needs no configuration beyond the package directory.
- **Changes:** the root `pyproject.toml` holds the tool settings once; `plans/implementation-plan.md`
  §3 uses the exception names above.

## D-028: One store per snapshot bundle

- **Decision:** a DuckDB store holds **one** snapshot bundle. `slurmsnap-ingest ingest --store
  PATH BUNDLE` takes one bundle; running it again on the same bundle and store writes nothing
  (every file is already there by its SHA-256); pointing it at a store that holds a different
  bundle is a usage error. Nothing is merged, deduplicated or compared across bundles by this
  project. A user who wants to compare two snapshots opens two stores (DuckDB `ATTACH`); that is
  downstream's work, not the ingest tool's.
- **Why:** the user's words on 2026-11-14: these are snapshots at discrete intervals, each
  bundle is its own entity, to be explored on its own or compared with another; Slurm already
  keeps the long-running databases, and appending bundles into one store makes no sense for
  that purpose. D-002 had recorded the opposite on 2026-11-13, and the plan, the M1 writer and
  the reasoning behind D-025 followed it; this entry stops that direction.
- **What it changes:**
  - D-002 is superseded. The unit of ingest is still the file, still identified by its SHA-256
    and written in its own transaction (that part of D-002 stands).
  - D-005 (keep every JSON item) stands, and its growth worry disappears: a store is one
    bundle, 45 MB on the example, and nothing accumulates (implementation-plan.md §13).
  - D-025 (the sacct dedup key includes `submit_at`) stands as confirmed, but its motivation,
    job-id wrap across years of bundles, cannot arise in a one-bundle store. The key is
    harmless there: within one bundle a (`cluster`, `job_ref`) pair has one `submit_at`. The
    dedup views still have a job when a bundle holds sacct files from overlapping windows.
  - `meta.bundle` has one row per store and `meta.bundle_file` links are 1:1 in practice; the
    tables stay as designed, because `meta` is the same for every store and `describe` reads
    them.
  - The `latest_<table>` views keep their meaning within one bundle: a directory ingested as a
    bundle can hold several captures of one source.
  - `AGENTS.md` §4.1, §5.1, §5.6 and §10, `README.md`, `plans/implementation-plan.md` §1, §8,
    §9, §10, §13 and §15, `plans/tables/meta.md`, `views.md` and `core.sacct_job.md` say so.

## D-029: NOT NULL only on provenance, position, key and shape columns

- **Decision:** in the `core` DDL, a column read from a source field is never `NOT NULL`
  unless it is part of the table's key. `NOT NULL` stays on the provenance columns (`file_id`,
  `captured_at`, the position column), the key columns, and the columns a shape function fills
  from a list item (`kind`, `ord`, `printed`, the name or the TRES type). `Table` raises
  `ValueError` on any other `nullable=False`. A column that Slurm always prints is nullable
  with `null_means` = `not in this file`.
- **Why:** the first run of the M3a writer tests failed every file: a synthetic squeue file with
  four fields hit `NOT NULL constraint failed: squeue_job.job_id`, because the design had marked
  "Null? no" on every field Slurm prints on every row (157 columns across squeue, scontrol-job,
  sacct and reservation). That reading of "Null?" contradicts the contract: a known field that
  is missing gives a NULL column and a `missing_field` issue (AGENTS.md §3.1), and an
  unparsed value gives NULL and an `unparsed_value` issue. Both must leave the file loaded.
  With the constraint, one absent field or one odd value would fail the whole file, which is
  the opposite of "never repair input, record it and go on".
- **What it changes:** the three M3a modules and the reservation module declare those 157
  columns nullable, with `null_means="not in this file"`; the `sacct` and `scontrol_job` column
  helpers lose their `nullable` parameter except where a key uses it; a row whose key is NULL
  stays in `raw` with a `missing_key` issue instead of failing the file; `plans/tables/README.md`
  §7 and §14 state the rule; `AGENTS.md` §5.3 says it in one sentence. "Slurm always prints
  this" remains true and is now what `not in this file` alone says in the catalog.
- **Status:** made on 2026-11-14 while finishing M3a, before the user saw M3a; confirmed by the
  user on 2026-11-19.

## D-030: The handover document is part of the downstream contract

- **Decision:** `docs/STORE_CONTENTS.md` travels with every store that leaves this project. It is
  assembled by `store/store_contents_doc.py` from hand-written parts in `docs/store_contents/`
  and from the code: the `Table` declarations, the views, the issue codes, the worked queries of
  `store/recipes.py`, the convention constants of `columns.py`, the column comments of a migrated
  store, and the committed `describe --json` output of the example store. A test fails when the
  assembled file is stale; the recipes run against the example store in the integration tests.
  With it: migration 0008 comments every `meta` and `raw` column (schema 1.7), so the document's
  appendix and any SQL client read the meanings from the store; and the NULL phrases, the shared
  columns and the column suffixes move from `plans/tables/README.md` into `columns.py`, where
  every declaration is checked against them.
- **Why:** the downstream project has the store and one document, not this repository. Every
  fact the document states must therefore have a home that the generator reads, or be the home
  itself. Three conventions downstream needs had no code home; one of them was already wrong in
  one place (a NULL phrase written with a comma, copied into the catalog by migration 0004).
- **What it changes:** `SCHEMA_VERSION` 1.7; `columns.py` gains `NULL_PHRASES`, `SHARED_COLUMNS`
  and `SUFFIX_TYPES` and rejects a declaration that breaks them; `plans/tables/README.md` §3, §4
  and §7 point at `columns.py`; `describe` reports the clusters and Slurm versions; README.md has a
  "Handing the store to downstream" section.
- **Status:** made on 2026-11-20 while building the document; to confirm.
