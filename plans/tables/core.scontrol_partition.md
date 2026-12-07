# core.scontrol_partition

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per partition the controller knew at capture time: its limits, defaults, priority
settings, state, and which nodes, accounts, groups and QOS it admits. Downstream uses it to
explain `PartitionTimeLimit`, `PartitionNodeLimit`, `AccountNotAllowed`, `QOSNotAllowed`,
`PartitionDown` and `PartitionInactive` pending reasons, and to read the partition factor and
tier that sprio reports.

## 2. Sources

- **Source:** `scontrol-partition`, text format, one object per partition (`../../AGENTS.md`
  §4.4). `scontrol --all show partition`, so hidden partitions are included *(example: 3)*.
  `SLURM_TIME_FORMAT` has no effect here: the only times are durations.
- **Keys:** the 36 keys of the inventory *(example)*, plus five the contract allows and the
  example never prints: `TRESBillingWeights`, `DenyAccounts`, `DenyQos` and `Alternate`
  (upstream C04 §4, "Optional lines"), and `MaxMemPerCPU`, by symmetry with `DefMemPerCPU`
  (§12). There are no free-text keys (C04 §4).
- **Upstream:** `../../../scripts/snapshot-plans/C04-scontrol-show-partition.md`. Its §5 lists
  the value forms that are words, not numbers.
- **Child tables filled from the same object:**
  - `core.scontrol_partition_node` (Nodes);
  - `core.scontrol_partition_tres` (TRES, TRESBillingWeights);
  - `core.scontrol_partition_access` (AllowAccounts, AllowGroups, AllowQos, DenyAccounts,
    DenyQos, AllocNodes).

## 3. Grain and keys

- **One row per:** body object: one partition.
- **Key within a file:** `partition`, from `PartitionName`. *(example: 157 distinct values in
  157 objects.)* Partition names are case-sensitive (C04 §5).
- **Key across the store:** (`file_id`, `partition`).

## 4. Relationships

- **Children:** `scontrol_partition_node`, `scontrol_partition_tres` and
  `scontrol_partition_access`, on (`file_id`, `partition`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `scontrol_node` | `cluster`, `scontrol_partition_node.node_name` = `node_name` | n:n through the child; the reverse goes through `scontrol_node_partition` |
  | `sprio_priority` | `cluster`, `partition` | 1:n: the partition factor of each pending job in it |
  | `squeue_job_partition`, `sacct_job_partition`, `scontrol_job_partition` | `cluster`, `partition` | 1:n: the jobs that list the partition |
  | `sacctmgr_qos` | `cluster`, `qos` = `sacctmgr_qos.qos` | n:1: the partition QOS *(example: set on 103 of 157)* |
  | `sacctmgr_qos`, `sacctmgr_assoc` | `cluster`, `scontrol_partition_access.name` = `qos` (kinds `allow_qos`, `deny_qos`) or `account` (kinds `allow_account`, `deny_account`) | n:n through the child |
  | `scontrol_reservation` | `cluster`, `partition` = `scontrol_reservation.partition` | 1:n |

  Join on `file_id` pairs of the same bundle, or on `captured_at` windows (`../../AGENTS.md`
  §3.1). `core.latest_scontrol_partition` (`views.md`) gives each cluster's newest file.

## 5. Columns

**Owned by the code since milestone M3b (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/scontrol_partition.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- `nodes_printed`, `tres_printed` and their children use the `TEXT` profile: a partition with
  no nodes prints `Nodes=(null)` and `TRES=(null)` (§12);
- the four `AllowAccounts`/`DenyAccounts` and `AllowQos`/`DenyQos` columns, with their
  `is_<kind>_all` partners, are *optional*, because Slurm prints one of each pair (§12);
- `preempt_mode` and `select_type_parameters` use `word_list`, the parser for a `VARCHAR[]`
  of flag words, where the design wrote `name_list`;
- every column read from a key is nullable (D-029). The design's "Null? no" marks meant "Slurm
  always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `max_time_unlimited`, `default_time_unlimited`, `over_time_limit_unlimited` (`BOOLEAN`) | `max_time_s`, `default_time_s`, `over_time_limit_s` |
| `max_nodes_unlimited`, `max_cpus_per_node_unlimited`, `max_cpus_per_socket_unlimited` (`BOOLEAN`) | `max_nodes`, `max_cpus_per_node`, `max_cpus_per_socket` |
| `def_mem_per_node_unlimited`, `def_mem_per_cpu_unlimited`, `max_mem_per_node_unlimited`, `max_mem_per_cpu_unlimited` (`BOOLEAN`) | the four `_bytes` columns of the same names |
| `nodes_printed` | `scontrol_partition_node` |
| `tres_printed`, `tres_billing_weights_printed` | `scontrol_partition_tres`, by `kind` |
| `allow_accounts_printed`, `allow_groups_printed`, `allow_qos_printed`, `deny_accounts_printed`, `deny_qos_printed`, `alloc_nodes_printed` | `scontrol_partition_access`, by `kind`, together with the `is_<kind>_all` columns |

## 7. Raw-only fields

None. All 36 inventory keys map to the columns above or to a child table, and the 5 keys the
contract allows that the example never prints (`TRESBillingWeights`, `DenyAccounts`, `DenyQos`,
`Alternate`, `MaxMemPerCPU`) are mapped too: 41 keys, 41 mapped.

## 8. Issues

| Code | When |
|---|---|
| `stray_line` | a token without `=`, or an unindented line that isn't an object start, continues the previous value (text reader). *(example: none)* |
| `duplicate_key` | a key repeats in one object; the last value wins here, `raw.text_kv` keeps both |
| `unmapped_field` | a partition has a key this table doesn't know (a newer Slurm, e.g. `CpuBind`). It stays in `raw.text_kv` |
| `missing_field` | a key that is not *optional* (§5) is absent from a partition; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its column's parser: an unknown word in a boolean column, an unbalanced bracket in `Nodes`, a TRES item that isn't `type=value`. The column is NULL; `raw.text_kv` keeps the value |
| `unknown_tres_type` | a `TRES` or `TRESBillingWeights` item whose type is outside the shape's unit rule; the row is written with `unit = 'unknown'` |
| `key_conflict` | `partition` repeats within one file. The later object goes to `raw` only |
| `empty_collection` | severity error: zero objects with `# exit:` 0. A cluster always has a partition |

## 9. Example

One synthetic partition, `gpu`, in the layout of upstream C04 §4: two nodes, open to every group
but to two accounts and two QOS, with billing weights. The `Mem` weight `0.25G` is 0.25 per GiB,
which is already the shape's unit for `mem` weights, so its `value` is 0.25.

```json
{
  "input": {
    "source": "scontrol-partition",
    "format": "text",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "lines": [
      "PartitionName=gpu",
      "   AllowGroups=ALL AllowAccounts=acct_a,acct_b AllowQos=normal,high",
      "   AllocNodes=ALL Default=NO QoS=high",
      "   DefaultTime=NONE DisableRootJobs=NO Exclusive=NO GraceTime=0 Hidden=NO",
      "   MaxNodes=UNLIMITED MaxTime=2-00:00:00 MinNodes=0 LLN=NO MaxCPUsPerNode=UNLIMITED MaxCPUsPerSocket=UNLIMITED",
      "   Nodes=n[003-004]",
      "   PriorityJobFactor=10 PriorityTier=1 RootOnly=NO ReqResv=NO OverSubscribe=NO",
      "   OverTimeLimit=NONE PreemptMode=OFF",
      "   State=UP TotalCPUs=64 TotalNodes=2 SelectTypeParameters=NONE",
      "   JobDefaults=(null)",
      "   DefMemPerCPU=8000 MaxMemPerNode=UNLIMITED",
      "   TRES=cpu=64,mem=512000M,node=2,billing=64,gres/gpu=8",
      "   TRESBillingWeights=CPU=1.0,Mem=0.25G,GRES/gpu=4.0"
    ]
  },
  "expect": {
    "core.scontrol_partition": [
      {"object_no": 1, "cluster": "demo", "partition": "gpu", "state": "UP",
       "is_default": false, "is_hidden": false, "alternate": null, "qos": "high",
       "allow_accounts_printed": "acct_a,acct_b", "is_allow_account_all": false,
       "allow_groups_printed": "ALL", "is_allow_group_all": true,
       "allow_qos_printed": "normal,high", "is_allow_qos_all": false,
       "deny_accounts_printed": null, "is_deny_account_all": null,
       "alloc_nodes_printed": "ALL", "is_alloc_node_all": true,
       "is_root_only": false, "is_root_jobs_disabled": false, "is_reservation_required": false,
       "max_time_s": 172800, "max_time_unlimited": false,
       "default_time_s": null, "default_time_unlimited": false,
       "over_time_limit_s": null, "over_time_limit_unlimited": false, "grace_time_s": 0,
       "min_nodes": 0, "max_nodes": null, "max_nodes_unlimited": true,
       "max_cpus_per_node": null, "max_cpus_per_node_unlimited": true,
       "def_mem_per_node_bytes": null, "def_mem_per_node_unlimited": null,
       "def_mem_per_cpu_bytes": 8388608000, "def_mem_per_cpu_unlimited": false,
       "max_mem_per_node_bytes": null, "max_mem_per_node_unlimited": true,
       "job_defaults_printed": null, "priority_job_factor": 10, "priority_tier": 1,
       "preempt_mode": ["OFF"], "oversubscribe": "NO", "is_exclusive": false,
       "is_least_loaded_nodes": false, "select_type_parameters": null,
       "node_count": 2, "cpu_count": 64, "nodes_printed": "n[003-004]", "node_sets_printed": null,
       "tres_printed": "cpu=64,mem=512000M,node=2,billing=64,gres/gpu=8",
       "tres_billing_weights_printed": "CPU=1.0,Mem=0.25G,GRES/gpu=4.0"}
    ],
    "core.scontrol_partition_node": [
      {"partition": "gpu", "ord": 0, "node_name": "n003"},
      {"partition": "gpu", "ord": 1, "node_name": "n004"}
    ],
    "core.scontrol_partition_tres": [
      {"partition": "gpu", "kind": "tres", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 64, "unit": "count", "printed": "cpu=64"},
      {"partition": "gpu", "kind": "tres", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 536870912000, "unit": "bytes", "printed": "mem=512000M"},
      {"partition": "gpu", "kind": "tres", "ord": 2, "tres_type": "node", "tres_name": null, "value": 2, "unit": "count", "printed": "node=2"},
      {"partition": "gpu", "kind": "tres", "ord": 3, "tres_type": "billing", "tres_name": null, "value": 64, "unit": "count", "printed": "billing=64"},
      {"partition": "gpu", "kind": "tres", "ord": 4, "tres_type": "gres", "tres_name": "gpu", "value": 8, "unit": "count", "printed": "gres/gpu=8"},
      {"partition": "gpu", "kind": "billing_weight", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 1.0, "unit": "weight", "printed": "CPU=1.0"},
      {"partition": "gpu", "kind": "billing_weight", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 0.25, "unit": "weight", "printed": "Mem=0.25G"},
      {"partition": "gpu", "kind": "billing_weight", "ord": 2, "tres_type": "gres", "tres_name": "gpu", "value": 4.0, "unit": "weight", "printed": "GRES/gpu=4.0"}
    ],
    "core.scontrol_partition_access": [
      {"partition": "gpu", "kind": "allow_account", "ord": 0, "name": "acct_a", "negated": false},
      {"partition": "gpu", "kind": "allow_account", "ord": 1, "name": "acct_b", "negated": false},
      {"partition": "gpu", "kind": "allow_qos", "ord": 0, "name": "normal", "negated": false},
      {"partition": "gpu", "kind": "allow_qos", "ord": 1, "name": "high", "negated": false}
    ]
  }
}
```

The runnable cases are in `tests/reference_data/scontrol-partition/` (D-018); this block is for
the reader. The cases there also cover: the default partition with `DefMemPerNode`, `MaxTime`
and `DefaultTime` as durations, a comma-list `Nodes` and a single-name `AllowGroups`; a hidden
partition with `DenyAccounts`, `DenyQos`, `Alternate` and `Nodes=(null)`; and a `Mem` billing
weight in MiB (`Mem=256M`, which is 0.25 per GiB).

## 10. Invariants

- `partition` is unique per file.
- Exactly one of `DefMemPerNode` and `DefMemPerCPU` is printed per object, and so at most one of
  `def_mem_per_node_bytes` and `def_mem_per_cpu_bytes` (with its `_unlimited`) is not NULL; the
  same for the `MaxMemPer*` pair *(example: 153 + 4 = 157; 157 + 0)*.
- At most one of `allow_accounts_printed` and `deny_accounts_printed` is not NULL, and the same
  for the QOS pair: Slurm prints one or the other.
- `is_<kind>_all` is true exactly when the `_printed` column is `ALL`, and NULL exactly when it
  is NULL (`shapes/name_list_table.md`).
- The `scontrol_partition_tres` rows with `kind='tres'` and `tres_type` `cpu` and `node` have
  `value` = `cpu_count` and `node_count`. Same concept by definition (README §12); the counts
  stay as columns because every query wants them without a join, and the test requires 100 %
  *(example: measured in the consistency pass)*.
- The number of `scontrol_partition_node` rows for a partition equals `node_count`. The test
  records the fraction *(example: measured in the consistency pass)*.
- `min_nodes` ≤ `max_nodes` where `max_nodes` is not NULL.
- `default_time_s` ≤ `max_time_s` where both are not NULL.
- `state` is one of `UP`, `DOWN`, `DRAIN`, `INACTIVE`.
- Every `scontrol_partition_node.node_name` exists in the same bundle's `scontrol_node`
  *(example: measured in the consistency pass)*.
- The shape invariants of the three children hold (`shapes/`).
- **Counts on the example:**
  - rows: 157;
  - `state`: `UP` 157; `preempt_mode` elements: `OFF` 148, `REQUEUE` 9, one per row;
    `oversubscribe`: `NO` 157;
  - `is_default` true: 1; `is_hidden` true: 3; every other boolean false on 157;
  - `qos` set: 103;
  - `max_time_unlimited` true: 2; `default_time_s` set: 18; `over_time_limit_s` NULL: 157;
  - `max_nodes` set: 3; `max_cpus_per_node_unlimited` and `max_cpus_per_socket_unlimited`
    true: 157;
  - `def_mem_per_node_unlimited` true: 153; `def_mem_per_cpu_bytes` set: 4;
    `max_mem_per_node_unlimited` true: 157;
  - `is_allow_account_all` true: 157; `is_alloc_node_all` true: 157; `is_allow_group_all` true:
    6; `is_allow_qos_all` true: 5;
  - `select_type_parameters`, `job_defaults_printed`: NULL on 157; `node_sets_printed` set: 1;
    `alternate`, `deny_accounts_printed`, `deny_qos_printed`, `tres_billing_weights_printed`,
    `max_mem_per_cpu_bytes`: NULL on 157;
  - `scontrol_partition_tres`: 833 `tres` rows on 157 partitions (up to 14 items each), no
    `billing_weight` rows; `scontrol_partition_access`: 303 `allow_group` rows on 151
    partitions, 330 `allow_qos` rows on 152, no `allow_account`, `deny_*` or `alloc_node` rows;
    `scontrol_partition_node`: 4,880 rows on 157 partitions, the same total as
    `scontrol_node_partition`. Measured in M3b (2026-11-19);
    `tests/integration/test_example_bundle.py` asserts them.

## 11. Checked on

Slurm 26.05.4 *(example)*. Text output has no data_parser version.

## 12. TO VERIFY

- **Bare memory keys are MiB: settled in M3b (2026-11-19).** The 4 partitions that print
  `DefMemPerCPU` print `4000`, stored as 4,194,304,000 bytes. In one of them all 11 squeue
  jobs have that `min_memory_bytes`; in another 3 of 17 do and the other 14 differ,
  which is what jobs with their own memory request look like. `MaxMemPerCPU`, `DefMemPerNode`
  and `MaxMemPerNode` are assumed to print the same way, as `slurm.conf` documents them.
- **`TRESBillingWeights` on a real cluster.** Not in the example. `tres_list(context=
  "billing_weight")` is specified from Slurm's documented form (`../implementation-plan.md`
  §5.2); confirm on a cluster that sets weights that the printed case and the `Mem` suffix match
  it, and that a weight without a suffix (`Mem=0.25`) is per MiB, as `slurm.conf` documents.
- **`OverTimeLimit` form.** `NONE`, or minutes as an integer, or `UNLIMITED`; `slurm.conf`
  documents minutes. Every example value is `NONE`. Confirm on a cluster that sets it.
- **`Exclusive` words.** Only `NO` is seen. If a release prints `USER` or `TOPO` here, change the
  column to a `VARCHAR` enum before 1.0 is frozen.
- **`MaxMemPerCPU` and `Alternate`.** Not in the example. `MaxMemPerCPU` is assumed by symmetry
  with `DefMemPerCPU` (Slurm prints one of each pair); `Alternate` from C04 §4. Confirm the key
  names on a cluster that sets them.
- **`AllowGroups` upper-case words: settled in M3b.** The 6 single upper-case words are all
  `ALL`: `is_allow_group_all` is true on exactly 6 partitions, and 303 `allow_group` rows come
  from the other 151.
- **Allow and Deny pairs are optional.** Slurm prints `AllowAccounts` or `DenyAccounts`, and
  `AllowQos` or `DenyQos`, never both (C04 §4). The module marks all four lists optional, so a
  partition with a Deny list raises no `missing_field`. The example prints only Allow lists;
  the reference case `hidden_with_deny_lists_and_no_nodes` covers the Deny form. Confirm on a
  cluster that uses Deny lists.
- **`Nodes=(null)`: settled on the Docker test cluster (2026-11-19).** Its `gpu` partition
  prints `Nodes=(null)`, `TRES=(null)`, `TotalCPUs=0` and `TotalNodes=0`. The module gives NULL
  `nodes_printed` and `tres_printed`, no child rows and `node_count` 0. The design had
  `tres_printed` as never NULL; it is NULL on such a partition.
- **`JobDefaults` and `NodeSets` forms.** `key=value` pairs and a comma list. When a site uses
  them, add parsed columns or a child (a minor change).
- **`QoS=N/A`** means no partition QOS (C04 §5); `TEXT` maps it to NULL. Confirm that a
  partition QOS named `N/A` cannot exist, or switch to `NAME` with an explicit sentinel.

## 13. Changes

- **1.0:** first version.
- **1.4:** the module exists; the tables are created by migration `0005_core_cluster` (M3b, 2026-11-19).

## 14. Children

All three children use a shape (`shapes/`). Since M3b the `kind` → field map lives in
`sources/scontrol_partition.py` (D-023; the rows came from README §9). The row totals were
measured in M3b (2026-11-19); §10 gives the list counts.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.scontrol_partition_node` | node list | `Nodes`: one list, no `kind` (`hostlist()`) | none | 4,880 |
| `core.scontrol_partition_tres` | TRES | `tres` TRES (`tres_list`), `billing_weight` TRESBillingWeights (`tres_list(context="billing_weight")`) | `billing_weight` rows have `unit='weight'` for every `tres_type`, per the shape's unit table; `printed` keeps Slurm's mixed case (`CPU=1.0`) | `tres` 833; `billing_weight` 0 |
| `core.scontrol_partition_access` | name list, value column `name` | `allow_account` AllowAccounts, `allow_group` AllowGroups, `allow_qos` AllowQos, `deny_account` DenyAccounts, `deny_qos` DenyQos, `alloc_node` AllocNodes (`name_list(NAME)`, default `all_word`) | `negated` is always false: partition lists have no negation. `ALL` sets the parent's `is_<kind>_all` *(example: `ALL` on every `AllowAccounts` and `AllocNodes`)* | `allow_group` 303, `allow_qos` 330 |
