# Progress and learning report, 2026-11-16

This report is a handover for the next person or agent who reviews this project or continues it.
It says what exists, how we built it, what went wrong, what we learned, and what comes next. It
is a snapshot of one date. The live status line is in [README.md](README.md), section "Status".
When the two disagree, that line is correct.

Read `AGENTS.md` and `docs/engineering-standards.md` first. Then read this report. Then change
things.

The examples in this report come from the example bundle `sq-20261113-test002`. The user
approved their use on 2026-11-16. The purpose of the system is the analysis of the real
state of a cluster, with its real ids, so documents keep the ids that help the reader.
Tests stay synthetic. `AGENTS.md` §7 states the rule.

## 1. What the project does

The project converts one Slurm snapshot bundle into one DuckDB store. A bundle is a directory or
a tarball of gzipped text files. Each file is the output of one Slurm command at one moment.

The store has three schemas:

- `meta` holds the provenance: which file, when, which cluster, which issues, and a catalog of
  every `core` column.
- `raw` holds every value exactly as Slurm printed it. From `raw` and `meta` you can rebuild
  every body of every file.
- `core` holds typed tables with shared keys. Downstream tools read `core` and never parse
  Slurm text.

One example makes the idea concrete. squeue prints this for job `28714102_2`:

| Field | Printed value |
|---|---|
| `JobArrayId` | `28714102_2` |
| `TimeLimit` | `3-00:00:00` |
| `MinMemory` | `16G` |
| `NumTasks` | `0` |
| `Sockets` | `*` |

The same job in `core.squeue_job`:

| Column | Value |
|---|---|
| `job_ref` | `28714102_2` |
| `job_id` | 28714102 |
| `array_job_id` | 28714102 |
| `array_task_id` | 2 |
| `time_limit_s` | 259200 |
| `min_memory_bytes` | 17179869184 |
| `sockets_per_node` | NULL (the catalog says: `*` means "any") |

The project knows how Slurm prints a value. It does not know what the value means for
scheduling. That boundary is in `AGENTS.md` §2.

## 2. Where things are

| You want | Go to |
|---|---|
| the rules of the directory | `AGENTS.md` |
| how work is done (binding) | `docs/engineering-standards.md` |
| every decision, D-001 to D-029 | `docs/decisions.md` |
| the live status line and the open items | `plans/README.md` |
| the implementation plan: milestones (§14), issue codes (§11), risks (§15) | `plans/implementation-plan.md` |
| the table conventions and the table index (§15) | `plans/tables/README.md` |
| one table's design, children inside, open questions in §12 | `plans/tables/core.<table>.md` |
| the measured evidence from the example bundle | `plans/evidence/field-profiles.md` |
| the generated schema document | `docs/schema.md` |
| the parsers and the store contract | `packages/slurmsnap-common/src/slurmsnap_common/` |
| the ingest tool | `packages/slurmsnap-ingest/src/slurmsnap_ingest/` |
| the tests and the synthetic test data | `tests/`, `tests/reference_data/<source>/` |
| the checkers | `tools/check_plans.py`, `tools/check_docstrings.py`, `tools/profile_bundle.py` |

These commands do every check. All of them pass on 2026-11-16:

```
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest
python3 -I tools/check_docstrings.py
python3 -I tools/check_plans.py
```

`uv run pytest` runs 227 tests. The integration tests read the example bundle from
`$SLURMSNAP_EXAMPLE_BUNDLE`. The default path is `../example-output-bundles/sq-20261113-test002.tgz`.
The tests skip when the bundle is absent. The full suite takes some minutes, because it ingests
the example bundle once per test module. The other tests run in seconds.

## 3. How we organized the work

We designed first and coded after. The user examines the result after each stage.

| Stage | What | Date |
|---|---|---|
| Stage 1 | the conventions, two full table designs, and a review (`plans/PLANS_REVIEW_2026-11-14.md`) | 2026-11-13 and 14 |
| Stage 2 | the design of every table and view, one file per parent table (D-023), written by seven parallel workers, then one consistency pass | 2026-11-14 |
| M0 | the workspace, `make_snapshot.py`, `profile_bundle.py`, `open_store` | 2026-11-14 |
| M1 | the bundle, header and body readers, the writer, migration 0001, the issue codes, `check` and `ingest` | 2026-11-14 |
| docstring audit | one docstring form, enforced by `tools/check_docstrings.py` | 2026-11-14 |
| M2 | `slurmsnap_common.values`: the value profiles and 20 parsers, all tested | 2026-11-14 |
| plain English | every module and function text rewritten under standards §5.1 | 2026-11-14 |
| M3-zero | `columns.py`, `sources/build.py`, `store/ddl.py`, `store/schema_doc.py`, proven on `scontrol_reservation`, migration 0002 | 2026-11-14 |
| M3a | the `squeue`, `scontrol_job` and `sacct` modules, 20 tables, migrations 0003 and 0004, schema 1.3 | 2026-11-14 |

The user gave these working rules. They are binding.

- Stop after each milestone. Give a summary of the work, the assumptions and the questions.
- Write every response, docstring and document in plain English (ASD-STE100): short sentences,
  active voice, one term for one thing, no jargon, no metaphor. Standards §5.1 has an example.
- No jargon words. Standards §3.3 is the one list of the words to avoid and the words to use.
- One home for each fact (standards §1.1). Do not repeat a fact in two places.
- One store holds one bundle (D-028). Nothing is merged across bundles. The user rejected an
  earlier design that collected bundles over time. Do not go in that direction.
- Bundles from other clusters are sensitive. Use the synthetic vocabulary in tests: cluster
  `demo`, nodes `n001` to `n004`, partitions `cpu` and `gpu`, users `alice` (uid 1001) and `bob`
  (uid 1002), group `staff` (gid 100), accounts `acct_a` and `acct_b`, QOS `normal` and `high`,
  reservation `maint`, job ids 1000 to 1999, times near epoch 1800000000.

## 4. The input, with examples

### 4.1 A bundle and its files

The example bundle holds eleven files. Each file name is `<source>-<UTC stamp>.txt.gz`:

```
sacct-20261114T034717Z.txt.gz          sacctmgr-assoc-20261114T034714Z.txt.gz
sacctmgr-qos-20261114T034716Z.txt.gz   scontrol-config-20261114T034713Z.txt.gz
scontrol-job-20261114T034659Z.txt.gz   scontrol-node-20261114T034712Z.txt.gz
scontrol-partition-20261114T034713Z.txt.gz
scontrol-reservation-20261114T034713Z.txt.gz
sprio-20261114T034709Z.txt.gz          squeue-20261114T034658Z.txt.gz
sshare-20261114T034709Z.txt.gz
```

The captures are 19 seconds apart, from 03:46:58 to 03:47:17 UTC. Each `core` row carries the
`captured_at` of its own file, because the unit of ingest is the file.

### 4.2 The header block

Every file starts with `# key: value` lines. The block ends with the `# exit:` line. The sacct
header is short enough to show in full (the command line is cut):

```
# captured: 2026-11-14T03:47:17Z
# host: login001
# cluster: demo
# slurm: slurm 26.05.4
# command:
#   SLURM_TIME_FORMAT=%s sacct --allusers --array --local --noconvert --noheader --parsable2 \
#     --delimiter=$'\t\x1f' --starttime=now-1hours --endtime=now --format=Account,AdminComment,...
# format: records
# times: epoch seconds (SLURM_TIME_FORMAT=%s)
# separators: TAB+0x1f between fields, 0x1e then newline after each record
# window: now-1hours .. now
# exit: 0
```

The header goes into `meta.source_file` (one row per file) and `meta.header_line` (one row per
line, in order). The command text is kept as it is. Nothing parses it.

### 4.3 Records: squeue, sprio, sshare, sacct

A records body has a header row of field names, then one record per line. Fields are separated
by TAB and 0x1f. A record ends with 0x1e and a newline. The separators matter, because a value
can hold a newline. In the example, 1,244 sacct `SubmitLine` values hold a newline, and 8 of
their lines are blank.

The field names are Slurm's own. squeue has `admin_comment`, `cpus-per-task`, `CPUsPerTask` and
`tres-alloc` in one header row. A mechanical snake_case rule would make `cpus-per-task` and
`CPUsPerTask` the same column. So `core` names come from an explicit map in each source module.

sprio's header row holds format specifiers, not names. The `# names:` line gives the title of
each specifier:

```
%A=AGE %a=AGE %B=ASSOC %b=ASSOC %c=CLUSTER %F=FAIRSHARE %f=FAIRSHARE %i=JOBID ... %r=PARTITION ...
```

Upper case is the weighted value and lower case the normalized value. `%P`, `%p` and `%r` all
have the title `PARTITION`. So the map is keyed by specifier, never by title. DuckDB compares
identifiers without case, so the `raw.sprio` columns are `"%A_upper"` and `"%a_lower"` (D-024).

sshare shows the tree as leading spaces in `Account`. The first four rows of the example:

| `Account` as printed | `User` | `ID` | `LevelFS` |
|---|---|---|---|
| `root` | | 1 | |
| ` root` | `root` | 2 | `215634.882640` |
| ` root` | `slurm` | 28036 | `inf` |
| ` admyang` | | 33092 | `inf` |

`core.sshare_share` will keep `depth` (0, 1, 1, 1) and the stripped name, and will derive
`parent_account` from the row order. `inf` is an "unlimited" word for this one column.

sacct prints one row per job, array task and step. The `JobID` shapes in the example:

| Shape | Example |
|---|---|
| `N` | `28680572` |
| `N.batch` | `28680572.batch` |
| `N.extern` | `28680572.extern` |
| `N_N` | `28680702_121` |
| `N_N.batch` | `28680702_121.batch` |
| `N.N` | `28680838.0` |
| `N.interactive` | `28687235.interactive` |
| `N_N.N` | `28702296_14.0` |

The `job_ref()` parser splits each into `job_id`, `array_job_id`, `array_task_id`, `step_name`
and `step_id`. Job rows go to `core.sacct_job` with key `job_ref`. Step rows go to
`core.sacct_step` with key (`job_ref`, `step_name`) (D-006).

### 4.4 Text: scontrol node, partition, reservation

A text body holds one object per blank-line-separated block. A node in the layout of the example
(the layout is real; the names and the values are synthetic):

```
NodeName=n001 Arch=x86_64 CoresPerSocket=16 
   CPUAlloc=4 CPUEfctv=64 CPUTot=64 CPULoad=1.50
   AvailableFeatures=n001,linux
   Gres=(null)
   OS=Linux 5.14.0-1.el9.x86_64 #1 SMP Fri Jan 1 00:00:00 UTC 2027 
   RealMemory=256000 AllocMem=65536 FreeMem=120000 Sockets=2 Boards=1
   State=MIXED ThreadsPerCore=2 TmpDisk=0 Weight=1 Owner=N/A MCS_label=N/A
   Partitions=cpu,gpu 
   BootTime=1799900000 SlurmdStartTime=1799900600
   LastBusyTime=1799990000 ResumeAfterTime=None SuspendTime=INFINITE
   CfgTRES=cpu=64,mem=256000M,billing=64
   AllocTRES=cpu=4,mem=64G
```

Points to see in this one object:

- The first line ends in a space. Lines are stripped.
- `OS=` is a free-text key. The rest of the line is its value, spaces included. The free-text
  keys are a constant in the node module: `OS`, `Reason`, `Comment`, `Extra`.
- `RealMemory=256000` is MiB without a suffix. `AllocTRES` prints `mem=64G` with a suffix. The
  `size_bytes()` parser takes a `bare` unit per column.
- `SuspendTime=INFINITE` becomes NULL plus `suspend_time_unlimited = true`.
- `(null)`, `N/A` and `None` are sentinel words. They become NULL.

A node state with flags, and a reason with a user and a time:

```
State=IDLE+COMPLETING+DRAIN+REBOOT_REQUESTED
Reason=stuck CG jobs, needs reboot (2026-11-13 17:46:45) [root@1794610006]
```

`state()` gives the base state `IDLE` and the flags `[COMPLETING, DRAIN, REBOOT_REQUESTED]`.
`reason()` gives the text, the user `root` and the time 1794610006 as a UTC timestamp. The
printed form is kept next to the parsed one.

A partition shows hostlists and the unlimited words:

```
Nodes=n[001-002],n[1001-1005,1007-1009,1011-1015,1017,1021-1027,...]
MaxNodes=UNLIMITED MaxTime=12:00:00 MinNodes=1 DefaultTime=NONE
TRES=cpu=85972,mem=603205197M,node=1317,billing=85972,gres/gpu=1522,gres/gpu:a100=295,...
```

`hostlist` expands `n[001-002]` to `n001` and `n002`. The zero padding stays. Each name
becomes one row of a node child table.

### 4.5 JSON: scontrol job, sacctmgr assoc, sacctmgr qos

A JSON body is one document. For jobs it has `jobs`, `meta`, `errors`, `warnings`,
`last_backfill` and `last_update`. `meta.plugin.data_parser` is `data_parser/v0.0.45` in the
example. The layout changes between versions, so each module records the versions it was tested
on and reports an unknown one.

Most numbers come in a wrapper. Job 28680215 shows all three cases:

```json
"time_limit":     {"set": true,  "infinite": false, "number": 2880}
"memory_per_node": {"set": true,  "infinite": false, "number": 32768}
"memory_per_cpu":  {"set": false, "infinite": false, "number": 0}
"thread_spec": 32766
```

- `time_limit` is minutes. `core` stores 172800 seconds.
- `memory_per_node` is MiB. `core` stores 34359738368 bytes. squeue prints the same job's
  `MinMemory` as `32G`, and `core.squeue_job.min_memory_bytes` holds the same number.
- `memory_per_cpu` has `set: false`. `core` stores NULL. The placeholder 0 is never stored.
- `thread_spec` is 32766 on every job. It is a NO_VAL-style placeholder and becomes NULL.

A collapsed array record shows how scontrol differs from squeue:

```json
"job_id": 28707002, "array_task_string": "0-29%2", "array_max_tasks": {"number": 2}
```

squeue prints 30 rows for this array, `28707002_0` to `28707002_29`. scontrol prints one record.
`core.scontrol_job` keeps `array_task_range = '0-29'` and `array_max_tasks = 2`. Its `job_ref`
is `28707002`, the job id (D-020).

### 4.6 The value shapes, with the parser for each

| Kind | Printed example | `core` value | Parser |
|---|---|---|---|
| sentinel | `(null)`, `N/A`, `None`, empty | NULL | the profile's null words |
| unlimited | `UNLIMITED`, `INFINITE`, `inf` | NULL and `<column>_unlimited = true` | the profile's unlimited words |
| wildcard | `Sockets=*` | NULL, "any" | `NUMBER` profile |
| time | `1794610006` | `2026-11-13 17:26:46` UTC | `epoch()` |
| duration | `3-00:00:00`, `6:00:00`, `17-02:22:51` | 259200, 21600, 1477371 seconds | `duration_s()` |
| fractional duration | sacct `UserCPU` | 2543.326 seconds, `DOUBLE` | `duration_s()` |
| memory | `16G`, `40000M`, bare `248000` (MiB) | bytes | `size_bytes()` |
| TRES | `cpu=4,mem=32G,node=1,billing=4,gres/gpu=1,gres/gpu:l40s=1` | six child rows | `tres_list()` |
| hostlist | `n[1002,1006-1007,2009-2011]` | six node rows | `hostlist` |
| job id | `28702296_14.0` | 28702296, 14, step `0` | `job_ref()` |
| state | `CANCELLED by 165532` | `CANCELLED`, `cancelled_by_uid` 165532 | `state()` |
| dependency | `afterany:28893584(unfulfilled)` | `afterany`, 28893584, `unfulfilled` | `dependency()` |
| placeholder | squeue `NumTasks=4294967294` (6 rows) | NULL | `NO_VAL` |

Each parser has one home in `slurmsnap_common.values`, and its quirks are in its docstring.

## 5. The store, with examples

### 5.1 `meta`

`meta.source_file` after the example ingest, four of its columns:

| `file_id` | `source` | `captured_at` | `item_count` |
|---|---|---|---|
| 1 | `sacct` | 2026-11-14 03:47:17 | 40,317 |
| 5 | `scontrol-job` | 2026-11-14 03:46:59 | 11,048 |
| 6 | `scontrol-node` | 2026-11-14 03:47:12 | 1,317 |
| 10 | `squeue` | 2026-11-14 03:46:58 | 15,798 |

`meta.schema_version` holds one row per migration:

| Version | Migration | Note |
|---|---|---|
| 1.0 | `0001_meta_and_raw` | the meta schema, the fixed raw tables, and the id sequences |
| 1.1 | `0002_core_scontrol_reservation` | core.scontrol_reservation and its children (M3-zero) |
| 1.2 | `0003_reservation_nullable` | five source columns become nullable (D-029) |
| 1.3 | `0004_core_jobs` | the four job parents with their children (M3a) |

`meta.parse_issue` holds zero rows for the example bundle. Every field is mapped or listed as
raw-only, every value parses, and every record has the right field count.

`meta.column_catalog` describes every `core` column. The row for `batch_flag`:

| Column | Value |
|---|---|
| `table_name` | `core.squeue_job` |
| `column_name` | `batch_flag` |
| `data_type` | `BIGINT` |
| `is_nullable` | true |
| `source_kind` | `field` |
| `source_field` | `BatchFlag` |
| `null_means` | `not in this file` |
| `description` | Slurm's batch flag as printed: 0 for a job without a script, 1 for a batch job, and more for a batch job that was requeued ... |

### 5.2 `raw`

`raw.squeue` has one `VARCHAR` column per header field, with the exact name. `raw.text_kv` holds
each key and value of a text object with its line number:

| `object_name` | `line_no` | `key` | `value` |
|---|---|---|---|
| `n001` | 7 | `OS` | `Linux 5.14.0-1.el9.x86_64 #1 SMP Fri Jan 1 00:00:00 UTC 2027` |
| `n001` | 8 | `RealMemory` | `256000` |
| `n001` | 9 | `State` | `MIXED` |
| `n001` | 12 | `SuspendTime` | `INFINITE` |

`raw.json_item` holds each JSON item as `JSON`. A test rebuilds every body from `raw` and `meta`
and compares it byte for byte with the file.

### 5.3 `core`

The store has 24 `core` tables at this time. A job and its children in `core`:

`core.squeue_job_tres` for job `28701115_11`, from `tres-alloc` and `tres-per-task`:

| `kind` | `ord` | `tres_type` | `tres_name` | `value` | `unit` | `printed` |
|---|---|---|---|---|---|---|
| `alloc` | 0 | `cpu` | | 4 | count | `cpu=4` |
| `alloc` | 1 | `mem` | | 34359738368 | bytes | `mem=32G` |
| `alloc` | 2 | `node` | | 1 | count | `node=1` |
| `alloc` | 3 | `billing` | | 4 | count | `billing=4` |
| `alloc` | 4 | `gres` | `gpu` | 1 | count | `gres/gpu=1` |
| `alloc` | 5 | `gres` | `gpu:l40s` | 1 | count | `gres/gpu:l40s=1` |
| `per_task` | 0 | `cpu` | | 4 | count | `cpu=4` |

`core.squeue_job_node` for job `28844637`. `NodeList` was `n[1002,1006-1007,2009-2011]` and
`ExcNodes` was `n1001`:

| `kind` | `ord` | `node_name` |
|---|---|---|
| `alloc` | 0 | `n1002` |
| `alloc` | 1 | `n1006` |
| `alloc` | 2 | `n1007` |
| `alloc` | 3 | `n2009` |
| `alloc` | 4 | `n2010` |
| `alloc` | 5 | `n2011` |
| `exc` | 0 | `n1001` |

A job that lists two partitions, `cpu,gpu`, has `partition` NULL on its
parent row and two rows in `core.squeue_job_partition`. 1,413 squeue rows are like this. A join
on `partition` is then never wrong.

`core.squeue_job_dependency` for job `29020368`:

| `dep_type` | `target_job_id` | `dep_state` | `printed` |
|---|---|---|---|
| `afterany` | 28893584 | `unfulfilled` | `afterany:28893584(unfulfilled)` |

A sacct step with its usage, job `28681010`, step `batch`:

| Column | Value |
|---|---|
| `elapsed_s` | 185392 (printed `2-03:29:52`) |
| `total_cpu_s` | 1477371.0 (printed `17-02:22:51`) |
| `max_rss_bytes` | 1733836800 (printed bare under `--noconvert`) |

Its `core.sacct_step_tres_usage` rows for `TRESUsageInMax`:

| `direction` | `stat` | `tres_type` | `value` | `unit` |
|---|---|---|---|---|
| `in` | `max` | `cpu` | 1477173 | seconds |
| `in` | `max` | `energy` | 0 | joules |
| `in` | `max` | `fs` | 4717543523953 | bytes |
| `in` | `max` | `mem` | 1733836800 | bytes |
| `in` | `max` | `pages` | 7056 | count |
| `in` | `max` | `vmem` | 1700368384 | bytes |

The `mem` usage value equals `MaxRSS`. That agreement settled the unit of the bare sacct sizes
as bytes.

A reservation, from one text object:

| Column | Value |
|---|---|
| `reservation` | `rres_gfaure_2026-02-26_nac4n51e` |
| `start_at`, `end_at` | 2026-03-02 15:00, 2027-03-02 15:00 |
| `duration_s` | 31536000 (printed `365-00:00:00`) |
| `flags` | `[IGNORE_JOBS, SPEC_NODES, STATIC]` |
| `node_count`, `core_count` | 1, 120 |

An invariant test makes sure that `end_at - start_at` equals `duration_s` on every reservation,
and that `node_count` equals the number of rows in the node child.

### 5.4 Measurements on the example bundle

| What | Value |
|---|---|
| ingest of the whole bundle, `meta`, `raw` and 24 `core` tables | 15.5 s |
| ingest of `meta` and `raw` alone (M1) | 4 s |
| peak memory | 1.69 GB (the scontrol-job JSON of 82.6 MB dominates) |
| store size with the job tables | 146 MB |
| store size with `meta` and `raw` alone | 45 MB |
| `core.squeue_job` rows, distinct `job_id` | 15,798, 11,048 |
| `core.scontrol_job` rows, collapsed arrays | 11,048, 264 |
| `core.sacct_job`, `core.sacct_step` rows | 15,420, 24,897 |

Plan §13 records the M1 numbers. The 15.5 s and 146 MB are not in it yet.

## 6. The code, module by module

### 6.1 `slurmsnap-common`

- `store.py`: `SCHEMA_VERSION = (1, 3)`, the schema names, `open_store(path)`. The function opens
  the store read-only, waits on a lock, and refuses a different major version.
- `values/sentinels.py`: the value profiles (D-015). A profile is a named set of words that mean
  NULL or unlimited. `NAME` has only the empty string, because a QOS in the example is named
  `unlimited`. `TEXT` has 13 words, from `(null)` to `UNKNOWN`. A column that needs more words
  says so in its declaration: `TEXT.with_nulls("None assigned")`.
- `values/`: the parsers of §4.6 above, plus `exit_code`, `minutes_s`, `tres_spec`,
  `json_tres`, `name_list`, `word_list`, `array_spec`, `json_number`, `json_value`,
  `json_word_list`, `config_seconds`, `config_boolean`. Each has its examples as tests.

### 6.2 `slurmsnap-ingest`

- `bundle.py` finds files in a directory, a tarball or a single file. It streams a tarball and
  never extracts it.
- `header.py` reads the `#` block up to the first `# exit:` line.
- `bodies/records.py`, `text.py`, `jsondoc.py` read the three formats. They know nothing about
  sources. `records.py` compares each record's field count with the header row, re-splits by
  separator count when necessary, keeps a stretch it cannot split in `raw.unsplittable_record`,
  and flags a newline in a field that cannot hold one.
- `columns.py` holds `Column`, `RawOnly`, `ListSource` and `Table`. The shape functions
  `tres_table`, `node_list_table`, `name_list_table`, `partition_list_table` and
  `dependency_table` are the one home of the child shapes and their `kind` values. `Table`
  refuses a `NOT NULL` column that reads a source field, unless the column is a key (D-029).
- `sources/build.py` turns objects into rows. `rows_from_mappings` builds a parent row and its
  children from each object, reports unknown and missing fields, does the raw-only checks, and
  drops a row whose key is NULL or repeated, with a `missing_key` or `key_conflict` issue.
  `parse_value` runs the parser, an optional second parser, `take`, and strips tzinfo (D-016).
- `sources/<source>.py`: one module per source. Modules with tables: `scontrol_reservation` (4
  tables), `squeue` (5), `scontrol_job` (7), `sacct` (8, two parents). Stubs with no tables:
  `sprio`, `sshare`, `scontrol_node`, `scontrol_partition`, `scontrol_config`, `sacctmgr_assoc`,
  `sacctmgr_qos`.
- `store/migrate.py` applies the numbered SQL migrations. `store/ddl.py` generates the
  `CREATE TABLE` statements and the catalog rows from the declarations, and writes the next
  migration for tables that do not exist. When a table exists with different columns, it stops
  and asks for a hand-written `ALTER` migration. The same module writes `docs/schema.md`.
- `store/writer.py` writes one file per transaction, in bulk through pyarrow. It identifies a
  file by its SHA-256, records a failed file with `ingest_failed`, retries the same bytes, and
  refuses a second bundle in one store.
- `issues.py` is the one enumeration of issue codes. Each has a severity, a stage, a condition
  and an action. Plan §11 is the same table in prose.
- `cli.py` has `check` (some bundles, in memory, writes nothing) and `ingest` (one bundle into
  one store). Exit codes: 0 ok, 1 errors, 2 usage, 3 version mismatch, 4 locked.

### 6.3 Tests

- `tests/values/`: table-driven tests for each parser and profile.
- `tests/bodies/`: the trap cases of `AGENTS.md` §6.3 on synthetic files from
  `tests/make_snapshot.py`.
- `tests/ingest/`: bundle, header, writer, CLI and columns. The writer and CLI mechanics tests
  use a source name that no module maps, `demo`. They do not depend on a source module.
- `tests/sources/test_build.py` tests the row builder. `tests/sources/test_reference_data.py`
  runs each case file in `tests/reference_data/<source>/*.json` (D-018). A case has a synthetic
  file, the expected `core` rows (partial rows permitted) and the expected issues. There are 26
  case files.
- `tests/store/test_ddl.py` makes sure that the migrations create exactly the declared columns,
  that the last migration sets the code's version, that each column has a catalog row, and that
  `docs/schema.md` is current.
- `tests/integration/test_example_bundle.py` asserts counts and invariants on the example
  bundle, never values.

## 7. What we learned

Each lesson is now in a standard, a decision or a checker. The list says where.

1. **The plans must agree with each other before code.** Seven parallel workers wrote Stage 2.
   The consistency pass found different words for one thing, repeated facts and column names
   that differed between files. `tools/check_plans.py` does the checks. Run it after an edit
   under `plans/tables/`.
2. **Docstrings must have one form and an audit.** Early modules had docstrings of every style.
   Standards §5 gives one form: summary, Args, Returns or Yields, Raises, Examples.
   `tools/check_docstrings.py` enforces it from the test suite.
3. **Plain English is a standard.** We rewrote dense module text for an intelligent reader who
   does not know the code. Standards §5.1 shows the before and after. Write every response to
   the user the same way.
4. **Do not invent features.** The first store design collected bundles over time. The user said
   that snapshots are separate entities. D-028 reversed the design. Compare each proposal with
   the user's stated purpose before you offer it.
5. **A hand-off edit must wait for its readers.** D-017 says that the column table of a design
   file is replaced by a pointer when the module exists. I made that edit while two workers were
   still reading the tables. We recovered the tables from the Stage-2 transcripts and compared
   the two modules with them. Do not run a hand-off edit while someone reads the thing you hand
   off.
6. **Prove the framework on the smallest source.** M3-zero took `scontrol_reservation`, with 20
   keys and 21 objects, through declarations, builder, DDL, catalog and schema document. Several
   framework faults came out there and in M3a: child leading columns that collided with parent
   columns, a silent NULL for an infinite value with no `_unlimited` partner, a wrong severity
   for `empty_collection`, and `dependency()` without a profile.
7. **"Slurm always prints this" is not a database constraint.** The design marked such columns
   "Null? no", and the generated `NOT NULL` failed a whole file when one field was absent. The
   contract (`AGENTS.md` §3.1) says that a missing field gives NULL and an issue. D-029 limits
   `NOT NULL` to provenance, position, key and shape columns. `Table` enforces it. A row with a
   NULL key stays in `raw` with a `missing_key` issue.
8. **Real data corrects the design.** squeue's `BatchFlag` is a counter, not a boolean. The
   example prints 0 on 106 rows, 1 on 15,624 rows, and 2 to 5 on 68 rows. Every row above 1 has
   `Requeue=1`. The module keeps `batch_flag` as printed and derives `is_batch`. In the same way,
   DuckDB 2.0 keeps result sets open, so each statement in the writer goes through a helper that
   drains the result. And an aware UTC datetime through pyarrow landed as local time in a
   `TIMESTAMP` column, so `parse_value` and the writer strip the tzinfo (D-016).
9. **Names come from a map, not a rule.** squeue has `cpus-per-task` and `CPUsPerTask` side by
   side. `core` names come from an explicit map per source. `raw` keeps the exact names, with
   D-024 for names that differ only by case.
10. **Parallel workers need a fixed framework first and a comparison after.** Three agents wrote
    the M3a modules from the design files at the same time. The coordinator fixed framework gaps
    as the agents reported them. Each agent reported what the design did not cover. Those notes
    are in each design file's §12, marked "raised in M3a". The coordinator compared each module
    with its design before the migration was generated.
11. **Issues, never silence.** Each odd thing becomes a `meta.parse_issue` row with a code from
    `issues.py`. For a new case, add a code, document it in plan §11 and test it. Do not log and
    forget. Do not repair input.

## 8. Decisions made without the user, not yet confirmed

- **D-029** (2026-11-14): `NOT NULL` only on provenance, position, key and shape columns, and the
  `missing_key` issue. The reasoning is in `docs/decisions.md`.
- **The `BatchFlag` change**: `batch_flag` as printed plus a derived `is_batch`. It is recorded in
  `core.squeue_job.md` §12. The schema has not been released, so this is a minor change.

Ask the user to accept or reject the two at the next review.

## 9. Open items

### 9.1 Open questions on the job tables

Each design file has a section "12. TO VERIFY". It holds the questions that the design could
not answer from the example bundle alone, and the questions that the module authors raised
while they wrote the code. The lists below restate them as questions. Each question says what
we know and how to settle it. A question that needs a Slurm cluster or the user says so.

**`core.squeue_job` (design file `core.squeue_job.md` §12)**

| Question | What we know | How to settle it |
|---|---|---|
| Is `MinMemory` a per-node or a per-CPU amount? | squeue prints one number in the two cases. The job JSON keeps `memory_per_node` and `memory_per_cpu` apart. | Compare `MinMemory` with the two JSON columns for the same jobs on the example. |
| What unit does `mem-per-tres` print? | The module stores the count as `count`. The design says the values are MiB per TRES. | Compare with `scontrol_job.memory_per_tres` for the same jobs. |
| Does `MaxCPUs=0` or `MaxNodes=0` mean "not set"? | The JSON wrappers `max_cpus` and `max_nodes` say `set: false` when there is no limit. | Compare the squeue 0 values with the wrappers for the same jobs. Settle `core.scontrol_job` at the same time. |
| Can `TimeLimit` print a word such as `Partition_Limit`? | The example has none. sacct does print one word in 16 rows (see below). | When a word is seen, map it to NULL with the phrase `not set`. |
| What form do licenses take? | The example cluster uses no licenses. The design expects `name:count`. | On a cluster that uses licenses, read the printed form. Then decide on a `squeue_job_license` child table. |
| Does `BatchFlag` count the requeues? | The example prints 0 on 106 rows, 1 on 15,624 rows, and 2 to 5 on 68 rows. Each row above 1 has `Requeue=1`. The module stores the number and derives `is_batch` as `batch_flag > 0`. | Read the Slurm source: where `batch_flag` increases on a requeue. |
| Are `AllocNodes` and `AllocSID` the submitting host and session id? | The module reads them that way, not as a hostlist. The example shows one host name and one number per job. | Read the squeue source for the two format options. |

**`core.scontrol_job` (design file `core.scontrol_job.md` §12)**

| Question | What we know | How to settle it |
|---|---|---|
| What are the placeholders of `thread_spec` and `core_spec`? | `thread_spec` is 32766 on every job. We believe this is `NO_VAL16` with the thread flag bit cleared. The module treats `core_spec` with `NO_VAL`. | Read `slurm.h` (`NO_VAL16`, `CORE_SPEC_THREAD`) and the data_parser job code. Then name the placeholders in `sentinels.py`. |
| Are the other memory fields MiB too? | `memory_per_node` is MiB: 4,188 plain jobs agree with squeue `MinMemory`. `memory_per_cpu`, `minimum_tmp_disk_per_node`, `memory_per_tres` and the allocation's `memory.allocated` are not yet compared. | Compare each with its squeue partner on the example. Sum `memory.allocated` over a job's nodes and compare with the `mem` item of `tres_alloc_str`. |
| Is the start-time placeholder exactly `submit_time` + 365 days? | Upstream says so (C07 §6). The module derives `start_at` as NULL only when the difference is exactly 365 days. One second of drift stores a false start time. | Measure `start_time - submit_time` on the 4,698 pending records with an out-of-range start. One spike at 365 days settles it. |
| Where does the far-future `end_time` placeholder sit? | Upstream says the year 2163. The module treats every time after 2100-01-01 as "no estimate". | Look at the out-of-range `end_time` values on the example: every placeholder after the cutoff, and no running job's end near it. |
| How do heterogeneous jobs print? | The example has none. The module expects `het_job_id` 0 for a plain job and `N+M` in squeue. | Needs a cluster that runs heterogeneous jobs. |
| Is `array_job_id` 0 or the job's own id on a plain job? | The column is NULL in the two cases. The answer decides if the derive rule can be a plain zero test. | Read the raw items of the 4,786 plain jobs. |
| Does `array_max_tasks=0` mean "no throttle"? | The 264 collapsed records print `array_task_string` such as `0-29%2`, where `%2` is the throttle. | Compare `array_max_tasks` with the `%N` part on those records. |
| Is `state_description` the same as squeue's reason? | The design kept Slurm's name. If it always equals `squeue_job.reason_detail`, it must carry that shared name. A rename is a major change. | Compare the two for the same jobs on the example. Settle before version 2.0. |
| Does `gres_detail[i]` describe the i-th node of the allocation? | The design assumes so but kept the list as it is. | Compare the list length and order with `scontrol_job_allocation` on jobs with GPUs. If they agree, move the detail onto the allocation child (minor change). |
| Are `delay_boot` and `maximum_switch_wait_time` seconds? | squeue prints `DelayBoot` and `Wait4Switch` as durations. | Compare the JSON numbers with the squeue durations for the same jobs. |
| What do `cpu_frequency_*`, `memory_update_delay` and `memory_update_margin` mean, and in what unit? | All are unset or constant in the example. The module keeps them as printed. | Read the openapi description of data_parser v0.0.45. |
| What constant does `step_id.step_id` hold on a job record? | A job record is not a step. The field is raw-only. | Record the constant, so that a change in a later release shows up. |

**`core.sacct_job` (design file `core.sacct_job.md` §12)**

| Question | What we know | How to settle it |
|---|---|---|
| Does `Submit` survive a requeue? | The dedup views key on (`cluster`, `job_ref`, `submit_at`) (D-025). If a requeue changes `Submit`, a requeued job appears once per run. | A Docker test: requeue a job and capture before and after. Needs the user's approval. |
| What is the one `Timelimit` word in 16 rows? | It is a mixed-case word, not a number and not a sentinel, the same in `TimelimitRaw`. Slurm prints `Partition_Limit` for a job without a limit of its own. | Count the `Timelimit` values among job rows that match no duration. Then decide if the word joins the `DURATION` profile or stays a departure of this column. |
| Why does `PlannedCPU` differ from `PlannedCPURAW` in 385 rows? | The two print the same quantity, one as a duration and one as an integer. The module keeps the integer. | Compare the 385 pairs. If the duration form is capped for large values, the integer is right. If the integer is wrong, swap them. |
| Is `ReqMem` per node or per CPU? | sacct prints one number since Slurm 21.08. | Compare with `scontrol_job.memory_per_node` and `memory_per_cpu` for the same jobs, as for squeue `MinMemory`. |
| Are the 38 job-only and 47 step-only fields classed correctly? | The classes come from the empty counts in the evidence. `TRESUsageInAve` and `TRESUsageInTot` are set in 13,978 rows, where the `Max` and `Min` forms are set in at most 10,048. | Make sure that every job-only field is empty on every step row, and the reverse. If a `TRESUsage*` value sits on a job row, `sacct_step_tres_usage` gets a job-side twin. |
| What words does `Exclusive` print? | 38 rows print an upper-case word other than `NO`. | List the distinct words on the example and record them in the catalog description. |

**`core.sacct_step` (design file `core.sacct_step.md` §12)**

| Question | What we know | How to settle it |
|---|---|---|
| Are the bare sizes under `--noconvert` bytes? | The module stores them as bytes. On the example, `max_rss_bytes` equals the `mem` item of `TRESUsageInMax` on step `28681010.batch` (1733836800). A wrong unit would be off by 1024 times. | Make sure that the equality holds on every row where the two are set, for `MaxRSS`, `AveRSS`, `MaxVMSize`, `MaxDiskRead` and `MaxDiskWrite`. One Docker step with a known allocation settles the absolute scale. Needs the user's approval. |
| What form does the `cpu` item of `TRESUsage*` take? | `tres_list(context="usage")` reads `cpu=00:01:02` as seconds and accepts a bare number as seconds. The example prints the duration form on `28681010.batch`. | Compare (`in`, `min`, `cpu`) with `min_cpu_s` and (`in`, `ave`, `cpu`) with `ave_cpu_s`. A constant factor would show a wrong unit. |
| What units do `gres/gpumem` and `gres/gpuutil` have? | The shape rule makes every `gres` a count. One is a memory size and the other a percentage. The module gives them `unit = 'unknown'`. | Compare a GPU step's `gpumem` with the device memory and `gpuutil` with 100. Then add two rows to the unit rule (minor change). |
| What are the units and encoding of the CPU frequency fields? | `ReqCPUFreq*` print bare integers. `AveCPUFreq` prints bare integers in some rows and `K`-suffixed values in others. `ReqCPUFreqGov` prints a number where sacct normally prints a word. The module keeps them as `_printed`. | One Docker step submitted with `--cpu-freq=<min>-<max>:<governor>`. Needs the user's approval. |

**Settled in M3a, kept in §12 as a record, not as a question**

- The sacct dedup key is (`cluster`, `job_ref`, `submit_at`) (D-025). It is confirmed, except
  for the requeue question above.
- `missing_field` for the 16 `TRESUsage*` fields comes once per file, not once per record. No
  column maps the fields, so the framework cannot see them per record. The module raises it.
- `paired_list_mismatch`: a `max` or `min` value row whose `...Node` or `...Task` partner is
  missing is kept, with the partner NULL. An item in a `...Node` or `...Task` list with no value
  item is skipped. The issue is raised in the two cases.
- The sacct column set was rebuilt once after the hand-off mistake (lesson 5). The differences
  that the module keeps on purpose are in its docstrings.
- The per-core detail of the allocation (`job_resources.nodes.allocation[].sockets[]...`) stays
  raw-only until a downstream tool asks for it.

Plan §15 lists the risks that need a Slurm cluster or the user.

### 9.2 Housekeeping

- Record 15.5 s and 146 MB in plan §13.
- Shorten `AGENTS.md` to scope, coupling and working rules plus pointers, when the plan is
  stable (`plans/README.md`, "Still to do").
- `AGENTS.md` names `docs/issues.md` as generated. The file does not exist yet (M4).
- `tools/check_plans.py` prints two coverage notes for keys that the example does not print.
  For nodes: `Comment`, `Extra`, `GresDrain`, `GresUsed`. For partitions: `Alternate`,
  `DenyAccounts`, `DenyQos`, `MaxMemPerCPU`, `TRESBillingWeights`. They are notes, not findings.
  They matter in M3b, because the columns for these keys will be NULL on the example.

## 10. What comes next

Plan §14 has the done-criteria. The order:

1. **M3b: node and partition.** Write `sources/scontrol_node.py` and
   `sources/scontrol_partition.py` from `plans/tables/core.scontrol_node.md` and
   `core.scontrol_partition.md` (7 tables). The two sources are text. The free-text keys of a
   node are one constant in the node module. Node states and reasons use `state()` and
   `reason()`. The example gives 1,317 nodes, 19 with `Reason`, and 157 partitions. The node
   states in the example are `IDLE` (387), `MIXED` (379), `ALLOCATED` (320), `MIXED+PLANNED`
   (105), `UNKNOWN+NOT_RESPONDING` (83) and some more with flags.
2. **M3c: sprio, sshare, assoc, qos, config.** sprio keys its map by specifier (§4.3). sshare
   derives `depth` and `parent_account` from the row order. assoc and qos share the limit-name
   map of `core.sacctmgr_qos.md` §14.1, which becomes `sources/sacctmgr_limits.py`. config keys
   each value by (`section`, `key`). The example config has one main section, one named section
   `Cgroup Support Configuration:`, and one status line. M3c is done when no `unmapped_field`
   fires on the example.
3. **M4: views, `describe`, `rebuild`, `docs/issues.md`, the full `docs/schema.md`.** The views
   are `latest_<table>` per source and the sacct dedup views (D-025, in one bundle). Then delete
   `tools/check_plans.py`, because the code owns the schema.

The recipe for one source module. It worked three times in M3a.

1. Read the design file in full, with its §12 and §14, and the source's upstream document in
   `../scripts/snapshot-plans/`. Read nothing else.
2. Declare the `Table`s with the shared helpers in `columns.py`. Local column helpers are good
   when they remove repetition. Give `nullable=False` to key columns only.
3. Write reference cases in `tests/reference_data/<source>/`. Use a few synthetic rows that
   cover each unit form, the sentinels and each child shape. Run
   `uv run pytest tests/sources/test_reference_data.py -k <source>`.
4. Compare the field inventory of the example (`plans/evidence/field-profiles.md`) with the
   declarations. Each field is mapped, or it is raw-only with a reason.
5. Increase `SCHEMA_VERSION`. Run the generator for the migration and the schema document. Run
   the full suite with the integration tests. Add the example's counts for the new tables to
   `tests/integration/test_example_bundle.py`.
6. Replace the design file's §5 with the D-017 pointer. Record what the design did not cover in
   its §12. Update the plan's §14 row and the status line in `plans/README.md`.
7. Stop. Report to the user in plain English: what you added, what you assumed, what is open.

## 11. Things that cause trouble

- `cd` in a shell command persists only when the command ends in the working directory. Use
  absolute paths in compound commands.
- `ruff format` reformats Python blocks in Markdown files. `plans/` and `docs/` are excluded in
  `pyproject.toml`.
- A module `migrations.py` next to a package `migrations/` hides the package. The runner is
  `store/migrate.py`, and the package has an `__init__.py` for `importlib.resources`.
- DuckDB compares identifiers without case, quoted or not (D-024).
- DuckDB makes a primary-key column `NOT NULL` on its own. Declare a key column with
  `nullable=False`, or the generator's comparison with the live table fails.
- The reference runner orders rows by `rowid`, not by key. Expected rows follow the input order.
- Do not run Python on a file that came out of a bundle. Do not extract a tarball. Bundles from
  other clusters hold user names, uids, paths, job names, comments and command lines.
