# core.sshare_share

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per row of sshare's fair-share tree: an account at some depth, or a user association
under an account, with its configured shares, its decayed usage and the fair-share factor the
scheduler derived from them. Downstream uses it to explain why sprio's fair-share factor
differs between users, and joins it to `sacctmgr_assoc` by association id to put limits and
usage side by side.

## 2. Sources

- **Source:** `sshare`, records format. One body record per row.
- **Fields:** all 15 fields of the header row *(example)*. sshare runs with `--all`, so every
  account and user association is a row.
- **Header:** `# translated:` says that upstream turned sshare's `|` into the field separator
  (AGENTS.md §4.3). It is kept in `meta.header_line` like every header line; nothing here
  depends on it, because the body reader sees only the contract's separators.
- **Upstream:** `../../../scripts/snapshot-plans/sshare-fairshare.md`, in particular §4 "File
  layout" (the indentation is the tree) and §5 (Fair Tree against classic fair share, decay).
- **Child table filled from the same record:** `core.sshare_share_tres` (GrpTRESMins,
  GrpTRESRaw, TRESRunMins).

## 3. Grain and keys

- **One row per:** body record: one account row (empty `User`) or one user leaf (a `User`),
  in sshare's pre-order of the tree.
- **Key within a file:** `record_no`, the record's position in the body (D-026). It is the
  tree order, and the only thing that makes `parent_account` derivable, so the position column
  is the key.
- **Also unique:** `assoc_id`, from `ID` *(example: 11,717 distinct values in 11,717 rows;
  every one is a `sacctmgr_assoc.assoc_id` with the same account and user, D-012)*. And
  (`account`, `user_name`, `partition`) *(example: 11,717 of 11,717)*.
- **Key across the store:** (`file_id`, `record_no`).

## 4. Relationships

- **Child:** `sshare_share_tres`, on (`file_id`, `record_no`).
- **Within the file:** an account row's `parent_account` names the `account` of an earlier
  account row with `depth` one less. A user leaf's parent is the account row named by its own
  `account`.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sacctmgr_assoc` | `cluster`, `assoc_id` | 1:1 *(example: 11,717 of 11,717 found, and `account` and `user` match in every one)* |
  | `squeue_job`, `sacct_job` | `cluster`, `assoc_id` | 1:n: one association, many jobs. sprio has no association id, so it is reached through `squeue_job` |
  | `scontrol_config` | `cluster`; the row `PriorityFlags` | 1:1 per file. Whether `FairShare` comes from Fair Tree or classic fair share depends on it (upstream §5) |

  Join on (`file_id`) pairs of the same bundle, or on `captured_at` windows. Usage decays
  between captures, so two sshare files minutes apart differ (upstream §5).

## 5. Columns

**Owned by the code since milestone M3c (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sshare.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- `account` and `depth` both read `Account`: `stripped_name` drops the indentation and `depth_of`
  counts it;
- `parent_account` is filled by `parent_accounts` over the yielded rows, after the row builder;
- a repeated `assoc_id` raises `key_conflict` but the row stays, because the key is `record_no` (§12);
- every column read from a source field is nullable (D-029). The design's "Null? no" marks meant
  "Slurm always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `level_fair_share_unlimited` (`BOOLEAN`) | `level_fair_share` |
| `grp_tres_mins_printed`, `grp_tres_raw_printed`, `tres_run_mins_printed` | `sshare_share_tres`, by `kind` |

## 7. Raw-only fields

| Field | Reason | Evidence *(example)* |
|---|---|---|
| `Cluster` | provenance: repeats the file's `# cluster:` | one token in 11,717 of 11,717 rows; the invariant checks equality |

All 15 fields are accounted for: 14 map to the columns above or to `sshare_share_tres`
(`Account` feeds both `account` and `depth`), and `Cluster` is raw-only.

## 8. Issues

| Code | When |
|---|---|
| `unmapped_field` | the header row has a field this table doesn't know (a newer sshare) |
| `missing_field` | a field above is missing from the header row; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its parser, e.g. `RawShares` printing `parent` (§12). The column is NULL; `raw.sshare` keeps the value |
| `tree_gap` | a row's `depth` grows by more than one, or an account row has no earlier account row with `depth` one less: `parent_account` is NULL |
| `provenance_mismatch` | `Cluster` ≠ the file's cluster |
| `unknown_tres_type` | a TRES type in a TRES string that the unit rule doesn't cover |
| `key_conflict` | `assoc_id` repeats within one file (`record_no` can't) |

## 9. Example

Four synthetic records: the root account, one account under it, and two user leaves under that
account, one with no usage. The TRES strings are shortened to two items each; `GrpTRESMins` is
empty, as on the example bundle.

```json
{
  "input": {
    "source": "sshare",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [
      {"Account": "root", "Cluster": "demo", "EffectvUsage": "1.000000", "FairShare": "",
       "GrpTRESMins": "", "GrpTRESRaw": "cpu=20,mem=40960", "ID": "1", "LevelFS": "",
       "NormShares": "1.000000", "NormUsage": "1.000000", "Partition": "", "RawShares": "",
       "RawUsage": "1200", "TRESRunMins": "cpu=0,mem=0", "User": ""},
      {"Account": " acct_a", "Cluster": "demo", "EffectvUsage": "1.000000", "FairShare": "",
       "GrpTRESMins": "", "GrpTRESRaw": "cpu=20,mem=40960", "ID": "2", "LevelFS": "1.000000",
       "NormShares": "1.000000", "NormUsage": "1.000000", "Partition": "", "RawShares": "100",
       "RawUsage": "1200", "TRESRunMins": "cpu=0,mem=0", "User": ""},
      {"Account": "  acct_a", "Cluster": "demo", "EffectvUsage": "1.000000",
       "FairShare": "0.500000", "GrpTRESMins": "", "GrpTRESRaw": "cpu=20,mem=40960", "ID": "3",
       "LevelFS": "0.500000", "NormShares": "0.500000", "NormUsage": "1.000000",
       "Partition": "", "RawShares": "1", "RawUsage": "1200", "TRESRunMins": "cpu=0,mem=0",
       "User": "alice"},
      {"Account": "  acct_a", "Cluster": "demo", "EffectvUsage": "0.000000",
       "FairShare": "1.000000", "GrpTRESMins": "", "GrpTRESRaw": "cpu=0,mem=0", "ID": "4",
       "LevelFS": "inf", "NormShares": "0.500000", "NormUsage": "0.000000", "Partition": "",
       "RawShares": "1", "RawUsage": "0", "TRESRunMins": "cpu=0,mem=0", "User": "bob"}
    ]
  },
  "expect": {
    "core.sshare_share": [
      {"record_no": 1, "cluster": "demo", "assoc_id": 1, "account": "root",
       "depth": 0, "user_name": null, "parent_account": null, "partition": null,
       "shares_raw": null, "shares_normalized": 1.0, "usage_raw": 1200, "fair_share": null,
       "level_fair_share": null, "level_fair_share_unlimited": false,
       "grp_tres_mins_printed": null,
       "grp_tres_raw_printed": "cpu=20,mem=40960"},
      {"record_no": 2, "assoc_id": 2, "account": "acct_a", "depth": 1, "user_name": null,
       "parent_account": "root", "shares_raw": 100, "fair_share": null,
       "level_fair_share": 1.0, "level_fair_share_unlimited": false},
      {"record_no": 3, "assoc_id": 3, "account": "acct_a", "depth": 2, "user_name": "alice",
       "parent_account": null, "shares_raw": 1, "shares_normalized": 0.5,
       "usage_effective": 1.0, "fair_share": 0.5, "level_fair_share": 0.5,
       "level_fair_share_unlimited": false},
      {"record_no": 4, "assoc_id": 4, "account": "acct_a", "depth": 2, "user_name": "bob",
       "parent_account": null, "usage_raw": 0, "usage_normalized": 0.0, "fair_share": 1.0,
       "level_fair_share": null, "level_fair_share_unlimited": true}
    ],
    "core.sshare_share_tres": [
      {"record_no": 1, "kind": "grp_tres_raw", "ord": 0, "tres_type": "cpu", "tres_name": null, "tres_id": null, "value": 20, "unit": "tres_minutes", "printed": "cpu=20"},
      {"record_no": 1, "kind": "grp_tres_raw", "ord": 1, "tres_type": "mem", "tres_name": null, "tres_id": null, "value": 40960, "unit": "tres_minutes", "printed": "mem=40960"},
      {"record_no": 1, "kind": "tres_run_mins", "ord": 0, "tres_type": "cpu", "tres_name": null, "tres_id": null, "value": 0, "unit": "tres_minutes", "printed": "cpu=0"}
    ]
  }
}
```

The remaining `sshare_share_tres` rows are left out to keep the block short. The runnable
cases, including a row whose `depth` grows by more than one, are in
`tests/reference_data/sshare/` (D-018); this block is for the reader.

## 10. Invariants

- `record_no` is unique per file.
- `assoc_id` is unique per file, and (`account`, `user_name`, `partition`) is unique per file.
- `depth` = the number of leading spaces of the raw `Account`; `account` has none.
- The first row has `depth` 0, and `depth` grows by at most 1 from one row to the next.
- `parent_account` is NULL exactly when `depth` = 0 or `user_name` is set. Where set, it is
  the `account` of an earlier row with `user_name` NULL and `depth` one less.
- `user_name` is NULL exactly when `fair_share` is NULL *(example: 46 rows)*. This holds under
  Fair Tree; a classic fair-share site may fill `FairShare` on account rows, so the test
  asserts it on the example bundle only.
- `level_fair_share_unlimited` is true exactly when `level_fair_share` is NULL and the raw
  `LevelFS` is not empty.
- `0 ≤ shares_normalized ≤ 1`, `0 ≤ usage_normalized ≤ 1`, `0 ≤ usage_effective ≤ 1`,
  `0 ≤ fair_share ≤ 1`, `usage_raw ≥ 0`.
- Each `<kind>_printed` equals the child's `printed` items joined by `,`
  (`shapes/tres_table.md`, Invariants).
- `raw` check: `Cluster` = `cluster`.
- `assoc_id` is found in the same bundle's `sacctmgr_assoc`, with the same `account` and
  `user_name` *(example: 11,717 of 11,717)*.
- **Counts on the example:**
  - rows: 11,717;
  - `depth`: 0 in 1, 1 in 47, 2 in 11,669;
  - `user_name` NULL: 46; `fair_share` NULL: 46;
  - `partition` set: 608;
  - `level_fair_share` NULL: 6,823, of which `level_fair_share_unlimited`: 6,822;
  - `shares_raw` NULL: 1; `usage_normalized` NULL: 1;
  - `grp_tres_mins_printed` NULL: 11,717.

## 11. Checked on

Slurm 26.05.4, the sshare field list of the example *(15 fields)*; the same 15 on Slurm 26.05.5
(upstream §3, stage 1). sshare has no data_parser.

## 12. TO VERIFY

- **The `LevelFS` token is `inf`: settled in M3c (2026-11-19).** The module reads `inf` as
  unlimited and nothing else. On the example, 6,822 rows have `level_fair_share_unlimited`
  true and no `unparsed_value` fires, so every non-numeric token is `inf`.
- **`RawShares` = `parent`.** sshare prints the word `parent` for an association whose shares
  are inherited (`sacctmgr … fairshare=parent`). None in the example. If seen, it becomes NULL
  with `not set` through `integer(NUMBER + {"parent"})`, and a `shares_inherited` `BOOLEAN`
  is considered (a minor schema change).
- **`GrpTRESRaw`'s unit** is `tres_minutes` by D-010 and plan §7.3, but unverified: it should
  be the usage charged against `GrpTRESMins`, in TRES-minutes. Settle it on a Docker cluster
  by setting `GrpTRESMins=cpu=N` on a test account, running a short job, and comparing
  `GrpTRESRaw` with the job's CPU-minutes (changes the accounting configuration, so it needs
  the user's approval). See §14.
- **`FairShare` on account rows under classic fair share.** The example runs Fair Tree (46
  empty account rows). On a site with `PriorityFlags=NO_FAIR_TREE` the account rows may carry a
  value; the invariant above is therefore asserted on the example only.
- **A repeated `assoc_id`.** The design says the later row goes to `raw` only. The module raises
  `key_conflict` and keeps the row, because the table's key is `record_no` and the row is valid
  under it; dropping it would hide the oddity. None in the example (11,717 distinct ids).
- **Measured in M3c (2026-11-19):** every one of the 11,717 rows joins a `sacctmgr_assoc` row
  with the same `account`, `user_name` and `partition`; `parent_account` is set on 45 rows;
  the two TRES kinds give 433,529 rows each (37 items per record). The integration test
  requires these.

## 13. Changes

- **1.0:** first version.
- **1.5:** the module exists; the tables are created by migration `0006_core_accounts_and_config`
  (M3c, 2026-11-19).

## 14. Children

One child, of the TRES shape (`shapes/tres_table.md`). Since M3c the `kind` → field map lives
in `sources/sshare.py` (README §9). Every kind is a
TRES-minutes string, so every row has `unit = 'tres_minutes'` (D-010) and the shape's `minutes`
column of the unit rule applies to every TRES type.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.sshare_share_tres` | TRES | `grp_tres_mins` GrpTRESMins, `grp_tres_raw` GrpTRESRaw, `tres_run_mins` TRESRunMins (all `tres_list(context="minutes")`) | `unit` is `tres_minutes` for every row, including `mem` (MiB-minutes, D-010). `GrpTRESRaw`'s unit is TO VERIFY (§12). `tres_id` is always NULL (printed strings) | 867,058: `grp_tres_mins` 0; `grp_tres_raw` and `tres_run_mins` 433,529 each, 37 items in each of 11,717 rows (measured in M3c) |

The size of this child is the largest of any sshare table and grows with every 5-minute
capture; the store-growth measurement of milestone 1 (`../implementation-plan.md` §13) should
include it.
