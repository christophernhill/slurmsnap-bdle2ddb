# core.sacctmgr_assoc

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per association of this cluster's accounting tree: an account under its parent, or a
user under an account, optionally for one partition, with its configured shares, priority,
default QOS and scalar limits (D-009). Downstream uses it to explain `AssocGrp…` and
`AssocMax…` pending reasons, to walk the tree for inherited limits, and as the target of every
`assoc_id` join from the job tables and from sshare.

## 2. Sources

- **Source:** `sacctmgr-assoc`, json format. The collection is `associations`; one item per
  row. The query is scoped to the file's cluster (upstream C12 §3), so an empty collection is
  an error, not an empty tree (§8).
- **Paths:** all 35 leaf paths of the inventory *(example)*: 21 on this table, `qos[]` in
  `sacctmgr_assoc_qos`, the 7 TRES-limit lists and their item fields in
  `sacctmgr_assoc_tres_limit`, and 2 raw-only (§7).
- **The document without its items** (`meta`, `errors`, `warnings`) goes to `raw.json_doc`;
  `meta.plugin.data_parser` is recorded on `meta.source_file` (AGENTS.md §4.6).
- **Upstream:** `../../../scripts/snapshot-plans/C12-sacctmgr-assoc.md`: the fields (§4), the
  limit names it expects for each path (§4, marked TO VERIFY there) and the pitfalls (§5).
- **Child tables filled from the same item:**
  - `core.sacctmgr_assoc_qos` (`qos[]`);
  - `core.sacctmgr_assoc_tres_limit` (the lists under `max.tres`).

## 3. Grain and keys

- **One row per:** item of `associations`: one association.
- **Key within a file:** `assoc_id`, from `id` *(example: 11,717 distinct values in 11,717
  items)*.
- **Also unique:** (`account`, `user_name`, `partition`) *(example: 11,717 of 11,717)*.
- **Key across the store:** (`file_id`, `assoc_id`).

## 4. Relationships

- **Children:** `sacctmgr_assoc_qos` and `sacctmgr_assoc_tres_limit`, on (`file_id`,
  `assoc_id`).
- **Within the file:** an account association's `parent_account` names the `account` of
  another account association (one with `user_name` NULL); the root has none. A user
  association's parent is the account association named by its own `account` and, when set,
  `partition`. `lineage` spells the same path as text.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sshare_share` | `cluster`, `assoc_id` | 1:1 *(example: 11,717 of 11,717 sshare rows found, with the same account and user)* |
  | `squeue_job`, `sacct_job` | `cluster`, `assoc_id` | 1:n *(example: 15,798 of 15,798 squeue rows find their association)* |
  | `scontrol_job` | `cluster`, `assoc_id` = `scontrol_job.assoc_id` | 1:n, if `core.scontrol_job.md` maps `association_id` |
  | `sacctmgr_qos` | `cluster`, `default_qos` = `sacctmgr_qos.qos`; or through `sacctmgr_assoc_qos.qos` | n:1; n:n through the child |

  QOS are global to slurmdbd and associations are per cluster (upstream C12 §2), so the
  `cluster` column of `sacctmgr_qos` is provenance only; join on the name.

## 5. Columns

**Owned by the code since milestone M3c (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sacctmgr_assoc.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- the TRES-limit child takes its `limit_name` and `json_path` from `sources/sacctmgr_limits.py`, the
  one home of the path map;
- the `qos` list is a JSON list of strings: no `ALL` word, no negation, no `is_qos_all`;
- every column read from a source field is nullable (D-029). The design's "Null? no" marks meant
  "Slurm always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `priority_unlimited` (`BOOLEAN`) | `priority` |
| `grp_jobs_unlimited`, `grp_jobs_accrue_unlimited`, `grp_submit_jobs_unlimited`, `grp_wall_unlimited`, `max_jobs_unlimited`, `max_jobs_accrue_unlimited`, `max_submit_jobs_unlimited`, `max_wall_unlimited`, `min_priority_threshold_unlimited` (all `BOOLEAN`) | the limit column of the same name |

No `_printed` column: every JSON value is parsed without loss.

## 7. Raw-only fields

| Path | Reason | Evidence *(example)* |
|---|---|---|
| `cluster` | provenance: the query is scoped to the file's cluster (upstream C12 §3), so it repeats `# cluster:` | one token in 11,717 of 11,717 items; the invariant checks equality |
| `accounting` | not meaningful here: per-period usage records that `sacctmgr show assoc` returns only with a usage option upstream doesn't pass; the usage this project needs comes from sshare | an empty list in 11,717 of 11,717 items |

All 35 paths are accounted for: 21 map to the columns above, 1 (`qos`) to
`sacctmgr_assoc_qos`, 11 (the 7 `max.tres` lists and the 4 item fields of `max.tres.total[]`)
to `sacctmgr_assoc_tres_limit`, and these 2 are raw-only. If a capture ever fills
`accounting`, its items stay in `raw.json_item` and the coverage check reports the new item
paths as `unmapped_field`.

## 8. Issues

| Code | When |
|---|---|
| `empty_collection` | `associations` is empty: the cluster name upstream passed matched nothing (upstream C12 §3). Severity error; the file is ingested into `meta` and `raw` only |
| `data_parser_unknown` | `meta.plugin.data_parser` isn't one the module was checked on (§11); the newest mapping is used |
| `json_errors` | the document's `errors` or `warnings` is not empty |
| `unmapped_field` | an item has a path this table, its children and §7 don't know (a newer data_parser) |
| `missing_field` | a path above is missing from an item; its column is NULL, `not in this file` |
| `unparsed_value` | a value has the wrong JSON type, e.g. a string where a wrapper is expected. The column is NULL; `raw.json_item` keeps the item |
| `provenance_mismatch` | the item's `cluster` ≠ the file's cluster |
| `unknown_tres_type` | a TRES-limit item's `type` isn't in the unit rule |
| `key_conflict` | `assoc_id` repeats within one file. The later item goes to raw only |

## 9. Example

Two synthetic items: the account association `acct_a` under the root, and the user association
`alice` under it, with a submit limit, two allowed QOS and one TRES limit. Wrappers are written
in full; the TRES lists other than `max.tres.total` are left empty.

```json
{
  "input": {
    "source": "sacctmgr-assoc",
    "format": "json",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "items": [
      {"id": 2, "account": "acct_a", "user": "", "partition": "", "cluster": "demo",
       "parent_account": "root", "lineage": "/root/acct_a/", "is_default": false,
       "shares_raw": 100, "priority": {"set": false, "infinite": true, "number": 0},
       "qos": ["normal"], "default": {"qos": ""}, "comment": "", "flags": [],
       "accounting": [],
       "max": {
         "jobs": {"per": {"count": {"set": false, "infinite": true, "number": 0},
                          "accruing": {"set": false, "infinite": true, "number": 0},
                          "submitted": {"set": false, "infinite": true, "number": 0},
                          "wall_clock": {"set": false, "infinite": true, "number": 0}},
                  "active": {"set": true, "infinite": false, "number": 50},
                  "accruing": {"set": false, "infinite": true, "number": 0},
                  "total": {"set": false, "infinite": true, "number": 0}},
         "tres": {"total": [{"type": "cpu", "name": "", "id": 1, "count": 256},
                            {"type": "mem", "name": "", "id": 2, "count": 1048576}],
                  "group": {"minutes": [], "active": []},
                  "minutes": {"total": [], "per": {"job": []}},
                  "per": {"job": [], "node": []}},
         "per": {"account": {"wall_clock": {"set": false, "infinite": true, "number": 0}}}},
       "min": {"priority_threshold": {"set": false, "infinite": true, "number": 0}}},
      {"id": 3, "account": "acct_a", "user": "alice", "partition": "", "cluster": "demo",
       "parent_account": "", "lineage": "/root/acct_a/0-alice/", "is_default": true,
       "shares_raw": 1, "priority": {"set": false, "infinite": true, "number": 0},
       "qos": ["normal", "high"], "default": {"qos": "normal"}, "comment": "", "flags": [],
       "accounting": [],
       "max": {
         "jobs": {"per": {"count": {"set": false, "infinite": true, "number": 0},
                          "accruing": {"set": false, "infinite": true, "number": 0},
                          "submitted": {"set": false, "infinite": true, "number": 0},
                          "wall_clock": {"set": true, "infinite": false, "number": 2880}},
                  "active": {"set": false, "infinite": true, "number": 0},
                  "accruing": {"set": false, "infinite": true, "number": 0},
                  "total": {"set": true, "infinite": false, "number": 1000}},
         "tres": {"total": [], "group": {"minutes": [], "active": []},
                  "minutes": {"total": [], "per": {"job": []}},
                  "per": {"job": [], "node": []}},
         "per": {"account": {"wall_clock": {"set": false, "infinite": true, "number": 0}}}},
       "min": {"priority_threshold": {"set": false, "infinite": true, "number": 0}}}
    ]
  },
  "expect": {
    "core.sacctmgr_assoc": [
      {"item_no": 1, "cluster": "demo", "assoc_id": 2, "account": "acct_a", "user_name": null,
       "partition": null, "parent_account": "root", "is_default": false, "shares_raw": 100,
       "priority": null, "priority_unlimited": true, "default_qos": null, "flags": [],
       "grp_jobs": 50, "grp_jobs_unlimited": false, "grp_submit_jobs": null,
       "grp_submit_jobs_unlimited": true, "max_wall_s": null, "max_wall_unlimited": true},
      {"item_no": 2, "assoc_id": 3, "account": "acct_a", "user_name": "alice",
       "parent_account": null, "lineage": "/root/acct_a/0-alice/", "is_default": true,
       "shares_raw": 1, "default_qos": "normal", "grp_jobs": null, "grp_jobs_unlimited": true,
       "grp_submit_jobs": 1000, "grp_submit_jobs_unlimited": false, "max_wall_s": 172800,
       "max_wall_unlimited": false, "min_priority_threshold": null,
       "min_priority_threshold_unlimited": true}
    ],
    "core.sacctmgr_assoc_qos": [
      {"assoc_id": 2, "ord": 0, "qos": "normal", "negated": false},
      {"assoc_id": 3, "ord": 0, "qos": "normal", "negated": false},
      {"assoc_id": 3, "ord": 1, "qos": "high", "negated": false}
    ],
    "core.sacctmgr_assoc_tres_limit": [
      {"item_no": 1, "assoc_id": 2, "limit_name": "GrpTRES", "json_path": "max.tres.total", "ord": 0, "tres_type": "cpu", "tres_name": null, "tres_id": 1, "value": 256, "unit": "count", "printed": "cpu=256"},
      {"item_no": 1, "assoc_id": 2, "limit_name": "GrpTRES", "json_path": "max.tres.total", "ord": 1, "tres_type": "mem", "tres_name": null, "tres_id": 2, "value": 1099511627776, "unit": "bytes", "printed": "mem=1048576"}
    ]
  }
}
```

The runnable cases, including an empty `associations` collection and an item with a TRES-minutes
limit, are in `tests/reference_data/sacctmgr-assoc/` (D-018); this block is for the reader.

## 10. Invariants

- `assoc_id` is unique per file, and so is (`account`, `user_name`, `partition`).
- Exactly one item per file has `parent_account` NULL and `user_name` NULL: the root.
- Where `parent_account` is set, `user_name` is NULL, and an item of the same file has that
  `account` with `user_name` NULL.
- Every `default_qos` is in the same item's `sacctmgr_assoc_qos` rows, when that list is not
  empty.
- Each `<limit>_unlimited` is true exactly when its limit column is NULL and the wrapper had
  `infinite: true`; both are NULL only when the path is `not in this file`.
- `shares_raw ≥ 0`; every limit column ≥ 0 where set.
- `raw` check: the item's `cluster` = `cluster`.
- Cross-source, on the same bundle: every `sshare_share.assoc_id` is here with the same
  `account` and `user_name` *(example: 11,717 of 11,717)*; every `squeue_job.assoc_id` is here
  *(example: 15,798 of 15,798)*.
- **Counts on the example:**
  - rows: 11,717;
  - `user_name` NULL: 46; `parent_account` set: 45; `partition` set: 608;
  - `default_qos` set: 4;
  - `priority` NULL and `priority_unlimited`: 11,717;
  - `grp_jobs` set: 7; `grp_submit_jobs` set: 11,032; `max_submit_jobs` set: 3; every other
    limit column NULL and unlimited in every row;
  - `flags` = `[]`: 11,717; `comment` NULL: 11,717.

## 11. Checked on

Slurm 26.05.4, `data_parser/v0.0.45` *(example)*. The module lists this version as checked
(`tested_data_parsers`, `../implementation-plan.md` §4.2); any other records `data_parser_unknown`.

## 12. TO VERIFY

- **The scalar limit names (C12 §4).** Upstream marks the path → name pairing TO VERIFY, and
  the evidence hints that the `Grp`/`Max` halves may be swapped: `max.jobs.total`, which C12
  calls `GrpSubmitJobs` (an account-wide limit), is set on 11,032 of 11,717 associations, which
  is the shape of a per-user `MaxSubmitJobs`. Settle it the way `core.sacctmgr_qos.md` §14.1
  item 12 describes for the TRES names, with
  `sacctmgr -P show assoc cluster=<name> format=ID,GrpJobs,GrpJobsAccrue,GrpSubmit,GrpWall,MaxJobs,MaxJobsAccrue,MaxSubmit,MaxWall,MinPrioThreshold`,
  which the user runs (read-only), and compare it with this table on the same cluster. A column
  whose name turns out wrong is renamed before schema version 1.0 ships; no store exists yet,
  so that is not a major change.
- **The TRES-limit names for the assoc paths.** The same comparison with
  `format=ID,GrpTRES,GrpTRESMins,GrpTRESRunMins,MaxTRES,MaxTRESPerNode,MaxTRESMins,MaxTRESRunMins`
  settles the assoc rows of the path map in `core.sacctmgr_qos.md` §14.1, including the path
  `max.tres.minutes.total`, which C12 §4 doesn't list.
- **Wall-clock unit.** `max.jobs.per.wall_clock` and `max.per.account.wall_clock` are
  `infinite` in every example item, so the minutes assumption rests on the job JSON's
  `time_limit` alone. The comparison above shows sacctmgr's `D-HH:MM:SS` next to the number.
- **`infinite` on `priority` and `min.priority_threshold`.** Both are `infinite` in every
  item; for these two, Slurm's `INFINITE` means "none set" rather than a limit that is
  unlimited. The store records what the wrapper says (D-007), and the catalog description says
  how to read it; if the comparison shows sacctmgr printing an empty value for them, the "NULL
  means" cell changes to `not set` and the paired column is dropped before 1.0.
- **`lineage` format.** Kept whole. Before anything downstream parses it, check Slurm's
  spelling of user and partition segments on the captured release.
- **`accounting`.** Confirm that no upstream option fills it; if one is added, it needs a
  child table and a decision.
- **Measured in M3c (2026-11-19):** the §10 counts hold on the example. The QOS child has
  15,903 rows (up to 9 per association), and every one names a `sacctmgr_qos` row of the same
  bundle. All 15,798 squeue rows find their association. The integration test requires these.

## 13. Changes

- **1.0:** first version.
- **1.5:** the module exists; the tables are created by migration `0006_core_accounts_and_config`
  (M3c, 2026-11-19).

## 14. Children

Both children use a shape (`shapes/`). Since M3c the source-field maps live in
`sources/sacctmgr_assoc.py` and `sources/sacctmgr_limits.py` (README §9).

| Child | Shape | Source → `kind` / `limit_name` | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.sacctmgr_assoc_qos` | name list, value column `qos` | `qos[]`: one list, no `kind` | `negated` is always false and there is no `ALL` word, so the parent has no `is_qos_all`: the JSON list is explicit. Names are taken as Slurm wrote them, no parsing beyond the list | 15,903: one row per listed QOS of 11,717 items, up to 9 per item (measured in M3c) |
| `core.sacctmgr_assoc_tres_limit` | TRES, limit variant | `max.tres.total[]`, `max.tres.group.minutes[]`, `max.tres.group.active[]`, `max.tres.minutes.total[]`, `max.tres.minutes.per.job[]`, `max.tres.per.job[]`, `max.tres.per.node[]` (`json_tres(context=limit)`); `limit_name` from the path map in `core.sacctmgr_qos.md` §14.1, assoc rows, which this file never repeats | none | 2: both from `max.tres.total` of one association. The other 6 lists are empty in every item |

The `qos` values of `sacctmgr_assoc_qos` should each exist in the same bundle's
`core.sacctmgr_qos` (`shapes/name_list_table.md`, Invariants); the count is measured in the
consistency pass.
