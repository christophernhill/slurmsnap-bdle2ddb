# core.scontrol_node

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per node the controller knew at capture time: its hardware, its state and flags, why it
is drained or down, what it has configured and allocated, and which partitions and reservation
it belongs to. Downstream uses it to explain `ReqNodeNotAvail` and `Resources` pending reasons,
to measure free capacity per node and partition, and to group unavailable nodes by their reason.

## 2. Sources

- **Source:** `scontrol-node`, text format, one object per node (`../../AGENTS.md` §4.4).
  `scontrol --all show node`, under `SLURM_TIME_FORMAT=%s`, so every time is epoch seconds.
- **Keys:** the 39 keys of the inventory *(example)*, plus four the contract allows and the
  example never prints: `Comment` and `Extra` (free-text keys), `GresUsed` and `GresDrain`. The
  free-text keys, `OS`, `Reason`, `Comment` and `Extra`, are a constant in the source module
  (`../implementation-plan.md` §6.4).
- **Upstream:** `../../../scripts/snapshot-plans/C03-scontrol-show-node.md`. Its §5 lists the
  value forms that are words, not numbers.
- **Child tables filled from the same object:**
  - `core.scontrol_node_partition` (Partitions);
  - `core.scontrol_node_feature` (AvailableFeatures, ActiveFeatures);
  - `core.scontrol_node_tres` (CfgTRES, AllocTRES);
  - `core.scontrol_node_gres` (Gres, GresUsed, GresDrain).

## 3. Grain and keys

- **One row per:** body object: one node.
- **Key within a file:** `node_name`, from `NodeName`. *(example: 1,317 distinct values in
  1,317 objects.)*
- **Key across the store:** (`file_id`, `node_name`).

## 4. Relationships

- **Children:** `scontrol_node_partition`, `scontrol_node_feature`, `scontrol_node_tres` and
  `scontrol_node_gres`, on (`file_id`, `node_name`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `scontrol_partition` | `cluster`, `scontrol_node_partition.partition` = `partition` | n:n through the child *(example: every node lists 2 to 6 partitions)* |
  | `scontrol_reservation` | `cluster`, `reservation` | n:1 *(example: 23 nodes name one)*; the reverse direction goes through `scontrol_reservation_node` |
  | `squeue_job_node`, `sacct_job_node`, `sacct_step_node`, `scontrol_job_node`, `scontrol_job_allocation` | `cluster`, `node_name` | 1:n: the jobs on the node |
  | `scontrol_node_tres` of the same row | `file_id`, `node_name` | `cfg` against `alloc`, per TRES: the node's free capacity |

  Join on `file_id` pairs of the same bundle, or on `captured_at` windows (`../../AGENTS.md`
  §3.1). `core.latest_scontrol_node` (`views.md`) gives each cluster's newest file.

## 5. Columns

**Owned by the code since milestone M3b (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/scontrol_node.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- the feature and GRES children use the `TEXT` profile, not `NAME`, because `AvailableFeatures`,
  `ActiveFeatures` and `Gres` print `(null)` *(example: 1, 1 and 1,020 nodes)*;
- `current_watts` and `average_watts` carry the unit `watts` in the catalog;
- every column read from a key is nullable (D-029). The design's "Null? no" marks meant "Slurm
  always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `suspend_time_unlimited` (`BOOLEAN`) | `suspend_time_s` |
| `state_printed` | `state`, `state_flags` |
| `reason_printed` | `reason`, `reason_user`, `reason_at` |
| `partition_printed` | `partition`, and `scontrol_node_partition` |
| `available_features_printed`, `active_features_printed` | `scontrol_node_feature`, by `kind` |
| `cfg_tres_printed`, `alloc_tres_printed` | `scontrol_node_tres`, by `kind` |
| `gres_printed`, `gres_used_printed`, `gres_drain_printed` | `scontrol_node_gres`, by `kind` |

## 7. Raw-only fields

None. All 39 inventory keys map to the columns above or to a child table, and the 4 keys the
contract allows that the example never prints (`Comment`, `Extra`, `GresUsed`, `GresDrain`) are
mapped too: 43 keys, 43 mapped.

## 8. Issues

| Code | When |
|---|---|
| `stray_line` | a token without `=`, or an unindented line that isn't an object start, continues the previous value (text reader). *(example: none)* |
| `duplicate_key` | a key repeats in one object; the last value wins here, `raw.text_kv` keeps both |
| `unmapped_field` | a node has a key this table doesn't know (a newer Slurm, or `scontrol -d` detail). It stays in `raw.text_kv` |
| `missing_field` | a key that is not *optional* (§5) is absent from a node; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its column's parser: an unknown sentinel, an unbalanced bracket in a hostlist, a `Gres` item that isn't `name[:sub]:count`. The column is NULL; `raw.text_kv` keeps the value |
| `unknown_tres_type` | a `CfgTRES`, `AllocTRES` or `Gres` item whose type is outside the shape's unit rule; the row is written with `unit = 'unknown'` |
| `key_conflict` | `node_name` repeats within one file. The later object goes to `raw` only |
| `empty_collection` | severity error: zero objects with `# exit:` 0. A cluster always has nodes |

## 9. Example

One synthetic GPU node, `n001`, in the layout of upstream C03 §4: in two partitions, partly
allocated, drained with a reason. Two lines end in a space, as Slurm prints them; the text
reader strips it. The `_feature` rows for `kind='active'` repeat the `available` ones and are
left out to keep the block short.

```json
{
  "input": {
    "source": "scontrol-node",
    "format": "text",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "lines": [
      "NodeName=n001 Arch=x86_64 CoresPerSocket=16 ",
      "   CPUAlloc=8 CPUEfctv=32 CPUTot=32 CPULoad=7.85",
      "   AvailableFeatures=cpu,avx2",
      "   ActiveFeatures=cpu,avx2",
      "   Gres=gpu:4(S:0-1)",
      "   NodeAddr=n001 NodeHostName=n001 Version=26.05.4",
      "   OS=Linux 5.14.0 #1 SMP ",
      "   RealMemory=256000 AllocMem=65536 FreeMem=180000 Sockets=2 Boards=1",
      "   State=MIXED+DRAIN ThreadsPerCore=1 TmpDisk=0 Weight=1 Owner=N/A MCS_label=N/A",
      "   Partitions=cpu,gpu",
      "   BootTime=1799900000 SlurmdStartTime=1799900600 LastBusyTime=1799999000 ResumeAfterTime=None",
      "   SuspendTime=INFINITE",
      "   CfgTRES=cpu=32,mem=256000M,billing=32,gres/gpu=4",
      "   AllocTRES=cpu=8,mem=64G,gres/gpu=1",
      "   CurrentWatts=0 AveWatts=0",
      "   Reason=PSU swap [alice@1799990000]"
    ]
  },
  "expect": {
    "core.scontrol_node": [
      {"object_no": 1, "cluster": "demo", "node_name": "n001", "node_addr": "n001",
       "node_hostname": "n001", "arch": "x86_64", "os": "Linux 5.14.0 #1 SMP",
       "version": "26.05.4", "owner": null, "mcs_label": null,
       "board_count": 1, "socket_count": 2, "cores_per_socket": 16, "threads_per_core": 1,
       "cpu_count": 32, "cpu_effective_count": 32, "cpu_alloc_count": 8, "cpu_load": 7.85,
       "real_memory_bytes": 268435456000, "alloc_memory_bytes": 68719476736,
       "free_memory_bytes": 188743680000, "tmp_disk_bytes": 0, "weight": 1,
       "current_watts": 0, "average_watts": 0, "restricted_cores_per_gpu_printed": null,
       "state": "MIXED", "state_flags": ["DRAIN"], "state_printed": "MIXED+DRAIN",
       "next_state": null, "reason": "PSU swap", "reason_user": "alice",
       "reason_at": "2027-01-15T05:13:20Z", "reason_printed": "PSU swap [alice@1799990000]",
       "reservation": null, "comment": null, "extra": null,
       "boot_at": "2027-01-14T04:13:20Z", "slurmd_start_at": "2027-01-14T04:23:20Z",
       "last_busy_at": "2027-01-15T07:43:20Z", "resume_after_at": null,
       "suspend_time_s": null, "suspend_time_unlimited": true,
       "partition": null, "partition_printed": "cpu,gpu",
       "available_features_printed": "cpu,avx2", "active_features_printed": "cpu,avx2",
       "cfg_tres_printed": "cpu=32,mem=256000M,billing=32,gres/gpu=4",
       "alloc_tres_printed": "cpu=8,mem=64G,gres/gpu=1", "gres_printed": "gpu:4(S:0-1)",
       "gres_used_printed": null, "gres_drain_printed": null}
    ],
    "core.scontrol_node_partition": [
      {"node_name": "n001", "ord": 0, "partition": "cpu"},
      {"node_name": "n001", "ord": 1, "partition": "gpu"}
    ],
    "core.scontrol_node_feature": [
      {"node_name": "n001", "kind": "available", "ord": 0, "feature": "cpu", "negated": false},
      {"node_name": "n001", "kind": "available", "ord": 1, "feature": "avx2", "negated": false}
    ],
    "core.scontrol_node_tres": [
      {"node_name": "n001", "kind": "cfg", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 32, "unit": "count", "printed": "cpu=32"},
      {"node_name": "n001", "kind": "cfg", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 268435456000, "unit": "bytes", "printed": "mem=256000M"},
      {"node_name": "n001", "kind": "cfg", "ord": 2, "tres_type": "billing", "tres_name": null, "value": 32, "unit": "count", "printed": "billing=32"},
      {"node_name": "n001", "kind": "cfg", "ord": 3, "tres_type": "gres", "tres_name": "gpu", "value": 4, "unit": "count", "printed": "gres/gpu=4"},
      {"node_name": "n001", "kind": "alloc", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 8, "unit": "count", "printed": "cpu=8"},
      {"node_name": "n001", "kind": "alloc", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 68719476736, "unit": "bytes", "printed": "mem=64G"},
      {"node_name": "n001", "kind": "alloc", "ord": 2, "tres_type": "gres", "tres_name": "gpu", "value": 1, "unit": "count", "printed": "gres/gpu=1"}
    ],
    "core.scontrol_node_gres": [
      {"node_name": "n001", "kind": "cfg", "ord": 0, "tres_type": "gres", "tres_name": "gpu", "value": 4, "unit": "count", "printed": "gpu:4(S:0-1)"}
    ]
  }
}
```

The runnable cases are in `tests/reference_data/scontrol-node/` (D-018); this block is for the
reader. The cases there also cover: an idle node with an empty `AllocTRES` and `Gres=(null)`;
a node that has never registered (`Arch`, `OS`, `Version` absent; `FreeMem=N/A`;
`State=UNKNOWN+NOT_RESPONDING`); a node with `NextState`, `ReservationName`, `Comment` and
`Extra`; and a `Reason` whose text contains `=` and a comma.

## 10. Invariants

- `node_name` is unique per file.
- `cpu_alloc_count` ≤ `cpu_effective_count` ≤ `cpu_count`.
- `alloc_memory_bytes` ≤ `real_memory_bytes`.
- The `scontrol_node_tres` row with `kind='cfg'` and `tres_type='mem'` has `value` =
  `real_memory_bytes`. This is the cross-check of the bare-MiB unit (§12); the test requires
  100 % *(example: measured in the consistency pass)*.
- The `kind='cfg'`, `tres_type='cpu'` row has `value` = `cpu_effective_count` or `cpu_count`;
  §12 says which, and the test then requires it.
- `state_printed` = `state` and the `state_flags` joined by `+`.
- `reason_printed` is NULL exactly when `reason` is NULL.
- `partition` is NULL exactly when `partition_printed` contains a comma or is NULL.
- Every `scontrol_node_partition.partition` exists in the same bundle's `scontrol_partition`,
  and every `reservation` that is not NULL exists in its `scontrol_reservation` *(example:
  measured in the consistency pass)*.
- The shape invariants of the four children hold (`shapes/`).
- **Counts on the example:**
  - rows: 1,317;
  - `state`: `IDLE` 408, `MIXED` 500, `ALLOCATED` 321, `UNKNOWN` 83, `DOWN` 5 (the base words
    of the evidence file's "split on +" list);
  - `state_flags` elements: `PLANNED` 111, `NOT_RESPONDING` 88, `RESERVED` 23, `DRAIN` 17,
    `COMPLETING` 5, `REBOOT_REQUESTED` 5;
  - `state_printed` distinct: 19;
  - `reason` set: 19; `reservation` set: 23; `next_state` set: 5;
    `restricted_cores_per_gpu_printed` set: 112;
  - `arch`, `os`, `version` set: 1,232; `free_memory_bytes` set: 1,232;
  - `boot_at` set: 1,230; `slurmd_start_at` set: 1,232; `last_busy_at` set: 1,234;
  - `resume_after_at` NULL and `suspend_time_unlimited` true: 1,317;
  - `partition` NULL: 1,317; `alloc_tres_printed` NULL: 496; `gres_printed` set: 297;
  - `scontrol_node_tres`: `cfg` 4,497 rows on 1,317 nodes (≤ 5 items each), `alloc` 2,106
    rows on 821 nodes (≤ 4); `scontrol_node_feature`: 2,687 rows per kind on 1,316 nodes (≤ 3
    items); `scontrol_node_gres`: 298 `cfg` rows on 297 nodes; `scontrol_node_partition`:
    4,880 rows on 1,317 nodes (2 to 6 each), the same total as `scontrol_partition_node`.
    Measured in M3b (2026-11-19); `tests/integration/test_example_bundle.py` asserts them.

## 11. Checked on

Slurm 26.05.4 *(example)*. Text output has no data_parser version.

## 12. TO VERIFY

- **Bare memory keys are MiB: settled in M3b (2026-11-19).** The `cfg` `mem` item equals
  `real_memory_bytes` on all 1,317 example nodes, and the integration test requires it. If it
  fails for nodes with `MemSpecLimit` on another cluster, record the difference.
- **`TmpDisk` unit.** `slurm.conf` gives it in megabytes; no cross-check exists in the bundle
  *(example: `0` on every node)*. Confirm on a node with a configured `TmpDisk`, against
  `slurm.conf`.
- **`SuspendTime` as a bare number.** Every example value is `INFINITE`. `slurm.conf` documents
  the per-node `SuspendTime` in seconds; confirm on a cluster that sets it.
- **`CfgTRES` `cpu` is `CPUEfctv` or `CPUTot`.** Still open: `CPUEfctv` equals `CPUTot` on
  every example node, so the example cannot tell. The integration test requires equality with
  `cpu_effective_count`, which holds either way until a node with specialized cores is seen.
- **`Gres`, `GresUsed`, `GresDrain` forms.** `tres_spec()` reads all 298 `Gres` items of the
  example *(M3b: 12 distinct names from `gpu` to `gpu:3g.135gb`; 205 items keep a `(S:…)` part
  in `printed`)*. `GresUsed` adds `(IDX:0-1)` under `scontrol -d` and is unseen; the reference
  case `reboot_requested_with_optional_keys` covers the form from Slurm's documentation.
  Upstream C03 §3 has `-d` as TO VERIFY; if it is adopted, the `used` kind fills.
- **State flags outside the example.** The Docker test cluster prints `State=IDLE+DYNAMIC_NORM`
  (2026-11-19). `state()` splits any `+` list, so a new flag word needs no change.
- **`RestrictedCoresPerGPU` form.** Comma lists on 101 nodes and a single token on 11; the
  element shape is unknown. When known, add parsed columns or a child (a minor change).
- **Watts `0`.** `CurrentWatts` and `AveWatts` are `0` on every example node, which means no
  energy plugin reports, not zero power. Decide whether `0` should be NULL (`not set`) once a
  cluster with an energy plugin is seen.
- **Keys printed only with `-d` or in other releases** (`CPUSpecList`, `MemSpecLimit`, `Port`,
  `Comment`, `Extra`). They arrive as `unmapped_field` until mapped; re-run the profile on a
  bundle that has them.

## 13. Changes

- **1.0:** first version.
- **1.4:** the module exists; the tables are created by migration `0005_core_cluster` (M3b, 2026-11-19).

## 14. Children

All four children use a shape (`shapes/`). Since M3b the `kind` → field map lives in
`sources/scontrol_node.py` (D-023; the rows came from README §9). The row totals were measured
in M3b (2026-11-19); §10 gives the list counts.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.scontrol_node_partition` | partition list | `Partitions` | none | 4,880 |
| `core.scontrol_node_feature` | name list, value column `feature` | `available` AvailableFeatures, `active` ActiveFeatures (`name_list(NAME)`) | `negated` is always false: features have no negation; no `ALL` word, so no `is_<kind>_all` columns | 2,687 per kind |
| `core.scontrol_node_tres` | TRES | `cfg` CfgTRES, `alloc` AllocTRES (`tres_list`) | none | `cfg` 4,497, `alloc` 2,106 |
| `core.scontrol_node_gres` | TRES | `cfg` Gres, `used` GresUsed, `drain` GresDrain (`tres_spec`): only those present | `printed` keeps the socket or index part, `gpu:4(S:0-1)`; `tres_type` is always `gres` | `cfg` 298; `used` and `drain` 0 |
