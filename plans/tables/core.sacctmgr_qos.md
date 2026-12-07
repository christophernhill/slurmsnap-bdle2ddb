# core.sacctmgr_qos

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per QOS known to slurmdbd, with its priority, usage factor, flags, preemption settings
and scalar limits as typed columns (D-009). Downstream uses it to explain the QOS priority
factor, the `QOSGrp…`, `QOSMax…PerUser` and `QOSMaxJobsPerUserLimit` pending reasons, and
preemption, and joins it to every job table on the QOS name.

## 2. Sources

- **Source:** `sacctmgr-qos`, json format. The collection is `qos`; one item per row. The query
  has no cluster filter, because QOS are global to slurmdbd (upstream C13 §3).
- **Paths:** all 51 leaf paths of the inventory *(example)*: 23 on this table, `preempt.list[]`
  in `sacctmgr_qos_preempt`, and the 27 that §14.1 covers (the 11 TRES-limit lists and their
  item fields) in `sacctmgr_qos_tres_limit`. None is raw-only (§7).
- **The document without its items** (`meta`, `errors`, `warnings`) goes to `raw.json_doc`;
  `meta.plugin.data_parser` is recorded on `meta.source_file` (AGENTS.md §4.6).
- **Upstream:** `../../../scripts/snapshot-plans/C13-sacctmgr-qos.md`: the fields (§4), the
  limit names it expects for each path (§4, marked TO VERIFY there) and the pitfalls (§5).
- **Child tables filled from the same item:**
  - `core.sacctmgr_qos_preempt` (`preempt.list[]`);
  - `core.sacctmgr_qos_tres_limit` (the lists under `limits`; §14.1).

## 3. Grain and keys

- **One row per:** item of `qos`: one QOS.
- **Key within a file:** `qos_id`, from `id` *(example: 157 distinct values in 157 items)*.
- **Also unique:** `qos`, from `name` *(example: 157 of 157)*. It is the join key from the job
  tables, which print the name, not the id.
- **Key across the store:** (`file_id`, `qos_id`).

## 4. Relationships

- **Children:** `sacctmgr_qos_preempt` and `sacctmgr_qos_tres_limit`, on (`file_id`,
  `qos_id`).
- **Within the file:** a `sacctmgr_qos_preempt.qos` names another row's `qos`.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `squeue_job`, `sacct_job`, `scontrol_job` | `cluster`, `qos` = the job's `qos` | 1:n: one QOS, many jobs. The share of jobs that find their QOS is measured in the consistency pass |
  | `sacctmgr_assoc` | `qos` = `sacctmgr_assoc.default_qos`; or `qos` = `sacctmgr_assoc_qos.qos` | 1:n; n:n through the child |
  | `scontrol_partition` | `qos` = the partition's QOS, and the `allow_qos` / `deny_qos` rows of `scontrol_partition_access` | 1:n |

  `cluster` is provenance here, copied from the file (README §6): the same QOS table serves
  every cluster of one slurmdbd, so a join on `cluster` only pairs files of the same bundle.

## 5. Columns

**Owned by the code since milestone M3c (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sacctmgr_qos.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- the TRES-limit child takes its `limit_name` and `json_path` from `sources/sacctmgr_limits.py`, the
  one home of the path map (§14.1);
- `preempt.list` is a JSON list of strings: no `ALL` word, no negation, no `is_preempt_all`;
- a TRES `value` is stored as a float. The example's largest `mem` limit, 99,999 TiB in bytes,
  is an integer that a `DOUBLE` cannot hold exactly, and pyarrow refuses such an integer in a
  double column (M3c);
- every column read from a source field is nullable (D-029). The design's "Null? no" marks meant
  "Slurm always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `priority_unlimited`, `usage_factor_unlimited`, `usage_threshold_unlimited`, `limit_factor_unlimited`, `preempt_exempt_time_unlimited` (all `BOOLEAN`) | the column of the same name |
| `grp_jobs_unlimited`, `grp_jobs_accrue_unlimited`, `grp_submit_jobs_unlimited`, `grp_wall_unlimited`, `max_jobs_per_user_unlimited`, `max_jobs_per_account_unlimited`, `max_submit_jobs_per_user_unlimited`, `max_submit_jobs_per_account_unlimited`, `max_jobs_accrue_per_user_unlimited`, `max_jobs_accrue_per_account_unlimited`, `max_wall_unlimited`, `min_priority_threshold_unlimited` (all `BOOLEAN`) | the limit column of the same name |

No `_printed` column: every JSON value is parsed without loss.

## 7. Raw-only fields

None. All 51 paths are accounted for: 23 map to the columns above, 1 (`preempt.list`) to
`sacctmgr_qos_preempt`, and 27 to `sacctmgr_qos_tres_limit` (§14.1, item 7: the 11 lists and
the 16 item fields of the 4 lists that had items).

## 8. Issues

| Code | When |
|---|---|
| `empty_collection` | `qos` is empty. Severity warning: every slurmdbd has at least the `normal` QOS, so an empty list means the query failed silently, but nothing upstream scopes it (unlike assoc) |
| `data_parser_unknown` | `meta.plugin.data_parser` isn't one the module was checked on (§11); the newest mapping is used |
| `json_errors` | the document's `errors` or `warnings` is not empty |
| `unmapped_field` | an item has a path this table, its children and §7 don't know (a newer data_parser) |
| `missing_field` | a path above is missing from an item; its column is NULL, `not in this file` |
| `unparsed_value` | a value has the wrong JSON type, e.g. a string where a wrapper is expected. The column is NULL; `raw.json_item` keeps the item |
| `unknown_tres_type` | a TRES-limit item's `type` isn't in the unit rule (§14.1) |
| `key_conflict` | `qos_id` repeats within one file. The later item goes to raw only |

## 9. Example

One synthetic QOS `high` with a priority, one flag, a per-user job limit, a wall-clock limit,
and a preempt list naming `normal`. Wrappers are written in full; the TRES lists under `limits`
are left out, because §14.1's example covers them.

```json
{
  "input": {
    "source": "sacctmgr-qos",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"id": 2, "name": "high", "description": "high priority", "flags": ["DENY_LIMIT"],
       "priority": {"set": true, "infinite": false, "number": 1000},
       "usage_factor": {"set": true, "infinite": false, "number": 2.0},
       "usage_threshold": {"set": false, "infinite": true, "number": 0},
       "preempt": {"list": ["normal"], "mode": ["REQUEUE"],
                   "exempt_time": {"set": true, "infinite": false, "number": 600}},
       "limits": {
         "factor": {"set": false, "infinite": true, "number": 0},
         "grace_time": 0,
         "max": {
           "active_jobs": {"accruing": {"set": false, "infinite": true, "number": 0},
                           "count": {"set": false, "infinite": true, "number": 0}},
           "jobs": {"count": {"set": false, "infinite": true, "number": 0},
                    "active_jobs": {"per": {"account": {"set": false, "infinite": true, "number": 0},
                                            "user": {"set": true, "infinite": false, "number": 8}}},
                    "per": {"account": {"set": false, "infinite": true, "number": 0},
                            "user": {"set": true, "infinite": false, "number": 100}}},
           "wall_clock": {"per": {"qos": {"set": false, "infinite": true, "number": 0},
                                  "job": {"set": true, "infinite": false, "number": 1440}}},
           "accruing": {"per": {"account": {"set": false, "infinite": true, "number": 0},
                                "user": {"set": false, "infinite": true, "number": 0}}}
         },
         "min": {"priority_threshold": {"set": false, "infinite": true, "number": 0}}
       }}
    ]
  },
  "expect": {
    "core.sacctmgr_qos": [
      {"item_no": 1, "cluster": "demo", "qos_id": 2, "qos": "high",
       "description": "high priority", "flags": ["DENY_LIMIT"], "priority": 1000,
       "priority_unlimited": false, "usage_factor": 2.0, "usage_threshold": null,
       "usage_threshold_unlimited": true, "limit_factor": null, "limit_factor_unlimited": true,
       "grace_time_s": 0, "preempt_mode": ["REQUEUE"], "preempt_exempt_time_s": 600,
       "preempt_exempt_time_unlimited": false, "grp_jobs": null, "grp_jobs_unlimited": true,
       "max_jobs_per_user": 8, "max_jobs_per_user_unlimited": false,
       "max_submit_jobs_per_user": 100, "max_wall_s": 86400, "max_wall_unlimited": false,
       "grp_wall_s": null, "grp_wall_unlimited": true, "min_priority_threshold": null,
       "min_priority_threshold_unlimited": true}
    ],
    "core.sacctmgr_qos_preempt": [
      {"item_no": 1, "qos_id": 2, "ord": 0, "qos": "normal", "negated": false}
    ]
  }
}
```

The runnable cases, including a QOS named `unlimited` and an item with every list empty, are in
`tests/reference_data/sacctmgr-qos/` (D-018); this block is for the reader.

## 10. Invariants

- `qos_id` is unique per file, and so is `qos`.
- Each `<column>_unlimited` is true exactly when its column is NULL and the wrapper had
  `infinite: true`; both are NULL only when the path is `not in this file`.
- `priority ≥ 0`, `usage_factor ≥ 0`, `grace_time_s ≥ 0`; every limit column ≥ 0 where set.
- Every `flags` word and every `preempt_mode` word is upper case.
- Every `sacctmgr_qos_preempt.qos` names a `qos` of the same file.
- **Counts on the example:**
  - rows: 157;
  - `flags` = `[]`: 111; `preempt_mode` = `[DISABLED]`: 157;
  - `priority` set: 157; `usage_factor` set: 157; `usage_threshold` unlimited: 157;
    `limit_factor` unlimited: 157; `preempt_exempt_time_s` set: 1;
  - `max_jobs_per_user` set: 3; `max_submit_jobs_per_user` set: 50; `max_wall_s` set: 47;
    `max_jobs_accrue_per_user` set: 1; every other limit column unlimited in every row.

## 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*. The module lists this version as checked
(`tested_data_parsers`, `../implementation-plan.md` §4.2); any other records `data_parser_unknown`.

## 12. TO VERIFY

- **The scalar limit names (C13 §4).** Upstream marks the path → name pairing TO VERIFY.
  Settle it the way §14.1 item 12 describes for the TRES names, with
  `sacctmgr -P show qos format=Name,GrpJobs,GrpJobsAccrue,GrpSubmit,GrpWall,MaxJobsPU,MaxJobsPA,MaxSubmitPU,MaxSubmitPA,MaxJobsAccruePU,MaxJobsAccruePA,MaxWall,MinPrioThreshold,LimitFactor,GraceTime,PreemptExemptTime`,
  which the user runs (read-only), against this table. A column whose name turns out wrong is
  renamed before schema version 1.0 ships; no store exists yet, so that is not a major change.
- **Wall-clock, grace-time and exempt-time units.** `max_wall_s` has 47 set values to compare
  with sacctmgr's `D-HH:MM:SS` in the same output; `grace_time` and `preempt.exempt_time` are
  compared the same way (one exempt time is set in the example).
- **`infinite` on `priority`, `usage_threshold`, `limits.factor` and `min.priority_threshold`.**
  For these, Slurm's `INFINITE` means "none set" rather than a limit that is unlimited. The
  store records what the wrapper says (D-007); if the comparison shows sacctmgr printing an
  empty value for them, the "NULL means" cell changes to `not set` and the paired column is
  dropped before 1.0.
- **Flag and mode spellings.** C13 §5 marks them TO VERIFY. The four flag words and the one
  mode word seen *(example)* are recorded in the evidence's "Enum values"; the store keeps
  whatever Slurm prints, so a new word needs no change here.
- **`empty_collection` severity.** The code has one severity per issue code, and
  `empty_collection` is a warning for every source (`issues.py`); the design's error for assoc
  is not applied. Confirm that `sacctmgr --json show qos` on a reachable slurmdbd never returns
  an empty list.
- **Measured in M3c (2026-11-19):** the §10 counts hold on the example. `grace_time` prints `0`
  or `180`, and the one `preempt.exempt_time` is `3600`: both read as seconds. Every squeue
  row's `qos` names a row here. The integration test requires the counts.

## 13. Changes

- **1.0:** first version.
- **1.5:** the module exists; the tables are created by migration `0006_core_accounts_and_config`
  (M3c, 2026-11-19).

## 14. Children

Both children use a shape (`shapes/`). Since M3c the source-field maps live in
`sources/sacctmgr_qos.py` and `sources/sacctmgr_limits.py` (README §9).

| Child | Shape | Source → `kind` / `limit_name` | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.sacctmgr_qos_preempt` | name list, value column `qos` | `preempt.list[]`: one list, no `kind` | `negated` is always false and there is no `ALL` word, so the parent has no `is_preempt_all`: the JSON list is explicit. Each value names a `qos` of the same file | 1: one QOS lists one other |
| `core.sacctmgr_qos_tres_limit` | TRES, limit variant | the 11 lists under `limits`; `limit_name` from the path map in §14.1 | none | 170 |

### 14.1 core.sacctmgr_qos_tres_limit

#### 1. Purpose

One row per TRES limit item of one QOS: "at most 64 CPUs per user in QOS `high`". Downstream
uses it to explain `QOSMax…PerUser`, `QOSGrp…` and `QOSMinTRES` pending reasons, and to
compare a user's or job's TRES with the QOS's limits. Scalar QOS limits (jobs, submits, wall
clock, grace time) are columns on `core.sacctmgr_qos` instead (D-009).

#### 2. Sources

- **Source:** `sacctmgr-qos`, json format. The collection is `qos`.
- **Paths:** the 11 TRES-limit lists under `limits`, and their item fields `[].type`,
  `[].name`, `[].id` and `[].count` (§5). Each item is `{type, name, id, count}`.
- **Upstream:** `../../../scripts/snapshot-plans/C13-sacctmgr-qos.md`. It maps the JSON paths to
  sacctmgr's limit names; that mapping is still marked TO VERIFY there.

#### 3. Grain and keys

- **One row per:** item of a TRES-limit list of one QOS. An empty list gives no rows: that QOS
  sets no limit of that kind.
- **Key within a file:** (`qos_id`, `limit_name`, `ord`). Also unique: (`qos_id`,
  `limit_name`, `tres_type`, `tres_name`). *(example: both unique, 170 of 170 rows.)*
- **Key across the store:** (`file_id`, `qos_id`, `limit_name`, `ord`).

#### 4. Relationships

- **Parent:** `core.sacctmgr_qos`, on (`file_id`, `qos_id`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sacctmgr_qos` | `file_id`, `qos_id` | n:1 |
  | `squeue_job_tres`, `scontrol_job_tres`, `sacct_job_tres` | `cluster`, `tres_type`, `tres_name`; and the job's `qos` = the parent's `qos` | n:n: a job's request against the QOS's limit, per TRES |
  | `sacctmgr_assoc_tres_limit` | `limit_name`, `tres_type`, `tres_name` | the same `limit_name` vocabulary, so association and QOS limits can be compared |

#### 5. Columns

| Column | Type | Null? | Source field | Parser | Unit | NULL means | Notes |
|---|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | — | |
| `captured_at` | `TIMESTAMP` | no | provenance | — | UTC | — | |
| `cluster` | `VARCHAR` | yes | provenance | — | — | not set | |
| `item_no` | `BIGINT` | no | position | — | — | — | the parent QOS's 1-based position in `qos` |
| `qos_id` | `BIGINT` | no | `id` (of the parent item) | `json_value()` | — | — | parent key |
| `limit_name` | `VARCHAR` | no | derived from `json_path` | the map below | — | — | Slurm's name for the limit |
| `json_path` | `VARCHAR` | no | the list's path | — | — | — | e.g. `limits.max.tres.per.user` |
| `ord` | `BIGINT` | no | position | — | — | — | 0-based position in that list |
| `tres_type` | `VARCHAR` | no | `…[].type` | `json_tres(context=limit)` | — | — | `cpu`, `mem`, `node`, `billing`, `gres`, … |
| `tres_name` | `VARCHAR` | yes | `…[].name` | `json_tres(context=limit)` | — | not set | `""` → NULL; e.g. `gpu`, `gpu:h200` |
| `tres_id` | `BIGINT` | no | `…[].id` | `json_tres(context=limit)` | — | — | Slurm's TRES id |
| `value` | `DOUBLE` | no | `…[].count` | `json_tres(context=limit)` | row | — | converted to `unit`, by the rule below |
| `unit` | `VARCHAR` | no | derived | the shape's unit rule (`shapes/tres_table.md`, "Units") | — | — | `tres_minutes` for the paths marked so below |
| `printed` | `VARCHAR` | no | derived | `json_tres(context=limit)` | — | — | `type[/name]=count`, with the JSON count unconverted: `mem=262144` |

**The path map** (C13; TO VERIFY upstream). `limit_name` uses sacctmgr's long names. **Since
M3c the map's one home is `sources/sacctmgr_limits.py`**: `QOS_LIMIT_PATHS` for the 11 lists
under `limits`, and `ASSOC_LIMIT_PATHS` for the 7 assoc lists under `max`, each path with its
limit name and whether its values are TRES-minutes. The two tables that stood here were
transcribed into those dictionaries on 2026-11-19 and then removed, so that the map has one
home. `core.sacctmgr_assoc.md` §14 points here and never repeats it. The assoc path
`max.tres.minutes.total` has no name in C12 §4; `MaxTRESRunMins` is the project's reading of the
data_parser and the least certain row.

**Units** follow the shape's rule (`shapes/tres_table.md`, "Units", the JSON column). The
paths marked TRES-minutes above take the `minutes` column of that rule (`tres_minutes`,
unconverted; for `mem`, MiB-minutes, D-010). The rest are amounts: for `mem` the JSON count
is MiB and the row is `bytes` (TO VERIFY, item 12 below).

#### 6. Paired columns

None. `printed` is part of the TRES shape (`shapes/tres_table.md`), not a paired column. A TRES limit
can't be "unlimited" here: an unlimited TRES is simply not in the list.

#### 7. Raw-only fields

None. All 27 inventory paths this table covers are mapped:
- the 11 list paths in the map;
- `[].type`, `[].name`, `[].id` and `[].count` under the 4 lists that had items in the example
  (`total`, `per.job`, `per.node`, `per.user`).

The other 7 lists were empty in every QOS *(example)*. Their item paths are mapped the same way
whenever they appear.

#### 8. Issues

| Code | When |
|---|---|
| `unmapped_field` | a TRES-limit list under `limits` that isn't in the path map (a newer data_parser). Its items stay in `raw.json_item`, and no rows are written |
| `missing_field` | a mapped path is missing from an item, which is not the same as an empty list |
| `unparsed_value` | an item lacks `type` or `count`, or `count` isn't an integer. The item is skipped |
| `unknown_tres_type` | `type` isn't in the shape's unit rule. The row is written with `unit = 'unknown'` |
| `key_conflict` | (`qos_id`, `limit_name`, `tres_type`, `tres_name`) repeats within one file |

#### 9. Example

One case for the reader; the runnable cases are in `tests/reference_data/sacctmgr-qos/`
(D-018). A synthetic QOS `high` with three per-user limits and one per-job TRES-minutes limit. The
paths that don't concern this table are left out of the item.

```json
{
  "input": {
    "source": "sacctmgr-qos",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"id": 2, "name": "high",
       "limits": {
         "max": {
           "tres": {
             "total": [],
             "minutes": {"total": [], "per": {"qos": [], "job": [
               {"type": "cpu", "name": "", "id": 1, "count": 100000}],
               "account": [], "user": []}},
             "per": {"account": [], "job": [], "node": [], "user": [
               {"type": "cpu", "name": "", "id": 1, "count": 64},
               {"type": "mem", "name": "", "id": 2, "count": 262144},
               {"type": "gres", "name": "gpu", "id": 1001, "count": 4}]}
           }
         },
         "min": {"tres": {"per": {"job": []}}}
       }}
    ]
  },
  "expect": {
    "core.sacctmgr_qos_tres_limit": [
      {"item_no": 1, "qos_id": 2, "limit_name": "MaxTRESMinsPerJob", "json_path": "limits.max.tres.minutes.per.job", "ord": 0, "tres_type": "cpu", "tres_name": null, "tres_id": 1, "value": 100000, "unit": "tres_minutes", "printed": "cpu=100000"},
      {"item_no": 1, "qos_id": 2, "limit_name": "MaxTRESPerUser", "json_path": "limits.max.tres.per.user", "ord": 0, "tres_type": "cpu", "tres_name": null, "tres_id": 1, "value": 64, "unit": "count", "printed": "cpu=64"},
      {"item_no": 1, "qos_id": 2, "limit_name": "MaxTRESPerUser", "json_path": "limits.max.tres.per.user", "ord": 1, "tres_type": "mem", "tres_name": null, "tres_id": 2, "value": 274877906944, "unit": "bytes", "printed": "mem=262144"},
      {"item_no": 1, "qos_id": 2, "limit_name": "MaxTRESPerUser", "json_path": "limits.max.tres.per.user", "ord": 2, "tres_type": "gres", "tres_name": "gpu", "tres_id": 1001, "value": 4, "unit": "count", "printed": "gres/gpu=4"}
    ]
  }
}
```

#### 10. Invariants

- (`qos_id`, `limit_name`, `ord`) is unique per file, and so is (`qos_id`, `limit_name`,
  `tres_type`, `tres_name`).
- `json_path` and `limit_name` map one-to-one, exactly as in the path map.
- Within one file, each (`tres_type`, `tres_name`) has one `tres_id` *(example: 9 TRES, each
  with one id: cpu 1, mem 2, node 4, billing 5, gres/gpu 1001, …)*.
- `value` ≥ 0.
- Every `qos_id` exists in the same file's `core.sacctmgr_qos`.
- **Counts on the example:** 170 rows. `MaxTRESPerUser` 136, `GrpTRES` 21, `MaxTRESPerJob` 10,
  `MaxTRESPerNode` 3. No rows for the other 7 limit names.

#### 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*.

#### 12. TO VERIFY

- **The path map.** Upstream C13 marks it TO VERIFY.
  - Settle it by comparing this table with sacctmgr's own text for the same QOS:
    `sacctmgr -P show qos format=Name,GrpTRES,GrpTRESMins,GrpTRESRunMins,MaxTRES,MaxTRESPerNode,MaxTRESPU,MaxTRESPA,MaxTRESMins,MaxTRESRunMinsPU,MaxTRESRunMinsPA,MinTRES`.
  - The user runs it on a real cluster; it is read-only. Or run it in the Docker test cluster
    after creating test limits, which needs the user's approval (`../../../scripts/AGENTS.md`
    §7).
- **The `mem` count unit (MiB).**
  - The evidence supports it: the largest `mem` limit *(example)* is exactly 99,999 × 2²⁰,
    which is what "99999T" looks like when stored in MiB.
  - Confirm it with the same comparison.
- **`count` placeholders.** Can `count` be a placeholder (`-1`, or a NO_VAL64-style number) in
  other releases? None in the example (all counts ≥ 1). If one is seen, add
  `json_tres(placeholders=…)` and a `not set` row rule.

#### 13. Changes

- **1.0:** first version.
