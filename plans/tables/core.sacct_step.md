# core.sacct_step

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per step row that sacct reported: the batch, extern, interactive and numbered steps of
the jobs in the file's window, with their timing and the resource usage that slurmdbd gathered
for them (peak and average memory, CPU time, disk, pages, energy, per node and per task).
Downstream reads it for per-step usage and as the input of efficiency numbers, which it
computes itself; this table only types the values. The job rows of the same file are in
`core.sacct_job`.

## 2. Sources

- **Source:** `sacct`, records format. One body record per row **whose `JobID` has a `.`**
  (plan §7.4): `N.batch`, `N_k.extern`, `N.interactive`, `N.0`, … The split is made by
  `job_ref()` in `sources/sacct.py`; the job rows go to `core.sacct_job`.
- **Fields:** the fields that have a value on step rows (§5): the shared ones, which have the
  same column in `core.sacct_job.md` §5, and the 47 step-only ones (§7). `# window:` is kept on
  `meta.source_file` (plan §7.4). The flags sacct runs with, the body traps and the upstream
  doc are as in `core.sacct_job.md` §2.
- **Child tables filled from the same record:**
  - `core.sacct_step_node` (NodeList);
  - `core.sacct_step_tres` (AllocTRES);
  - `core.sacct_step_tres_usage` (the 16 `TRESUsage*` fields), §14.1.

  `ReqTRES` and `FailedNode` are job attributes, empty on every step row *(example)*, so the
  `req` and `failed` lists exist only on the job-side children (`core.sacct_job.md` §14).

## 3. Grain and keys

- **One row per:** body record whose `JobID` has a step suffix.
- **Key within a file:** (`job_ref`, `step_name`), both from `JobID` (D-006, D-013).
  *(example: `JobID` is unique, 40,317 of 40,317 records.)* `step_id` is set only for numbered
  steps *(example: 7,194 rows print `N.M` or `N_k.M` with a numeric `M`; 17,703 print a word)*.
- **Not a key:** `job_id` with `step_name`: a pending array's tasks share one `JobIDRaw`, and so
  would their steps.
- **Key across the store:** (`file_id`, `job_ref`, `step_name`).
- **Key across overlapping windows** (`core.sacct_step_dedup`): (`cluster`, `job_ref`,
  `step_name`, `submit_at`), D-025; the wrap guard is settled in `core.sacct_job.md` §12.

## 4. Relationships

- **Parent job row:** `core.sacct_job`, on (`file_id`, `job_ref`); n:1. The step's user, group,
  QOS, partition and request come from there. The test records the fraction of steps whose job
  row is in the same file; the window selects jobs, so it is expected to be 100 %.
- **Children:** `sacct_step_node`, `sacct_step_tres` and `sacct_step_tres_usage`, on
  (`file_id`, `job_ref`, `step_name`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sacct_job` | `file_id`, `job_ref` | n:1 |
  | `squeue_job`, `scontrol_job` | through `sacct_job` (`core.sacct_job.md` §4) | steps have no row in either |
  | `sacctmgr_assoc` | `cluster`, `assoc_id` | n:1 |
  | `scontrol_node` | `cluster`, `node_name` of `sacct_step_node`, or `max_rss_node` and the other `…_node` columns | n:1 |

- **Views:** `core.latest_sacct_step` and `core.sacct_step_dedup` (`views.md`, plan §9).

## 5. Columns

**Owned by the code since milestone M3a (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sacct.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-14 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions. Where the declarations depart from the Stage-2 column table, the module's
docstrings say why.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `time_limit_unlimited` (`BOOLEAN`) | `time_limit_s` |
| `nodes_printed` | `sacct_step_node` |
| `tres_alloc_printed` | `sacct_step_tres` |

`req_cpu_freq_printed`, `req_cpu_freq_min_printed`, `req_cpu_freq_max_printed`,
`req_cpu_freq_gov_printed` and `ave_cpu_freq_printed` have no parsed partner until §12 settles
their unit.

## 7. Raw-only fields

None here. The family's 7 raw-only fields (`Cluster`, `NCPUS`, `CPUTimeRAW`, `ElapsedRaw`,
`TimelimitRaw`, `ConsumedEnergy`, `PlannedCPU`) are listed once, in `core.sacct_job.md` §7, with
the rule for the `…Raw` twins; the same `duplicate_mismatch` checks run on step rows.

**Fields mapped only in `core.sacct_job.md`** (empty on every step row *(example: 24,897
rows)*; 38 fields): `AdminComment`, `BlockID`, `Comment`, `Constraints`, `DerivedExitCode`,
`Exclusive`, `Extra`, `FailedNode`, `Flags`, `GID`, `Group`, `Licenses`, `McsLabel`,
`OverSubscribe`, `Partition`, `Planned`, `PlannedCPURAW`, `Priority`, `QOS`, `QOSRAW`, `QOSREQ`,
`Reason`, `ReqMem`, `ReqReservation`, `ReqTRES`, `Reservation`, `ReservationId`, `Restarts`,
`SegmentSize`, `StdErr`, `StdIn`, `StdOut`, `SystemComment`, `UID`, `User`, `WCKey`, `WCKeyID`,
`WorkDir`.

**Coverage.** This table maps the 31 shared fields (listed in `core.sacct_job.md` §7) and the
47 step-only fields: `NTasks`, `Layout`, `ReqCPUFreq`, `ReqCPUFreqMin`, `ReqCPUFreqMax`,
`ReqCPUFreqGov`, `AveCPU`, `AveCPUFreq`, `AveDiskRead`, `AveDiskWrite`, `AvePages`, `AveRSS`,
`AveVMSize`, `MaxDiskRead`, `MaxDiskReadNode`, `MaxDiskReadTask`, `MaxDiskWrite`,
`MaxDiskWriteNode`, `MaxDiskWriteTask`, `MaxPages`, `MaxPagesNode`, `MaxPagesTask`, `MaxRSS`,
`MaxRSSNode`, `MaxRSSTask`, `MaxVMSize`, `MaxVMSizeNode`, `MaxVMSizeTask`, `MinCPU`,
`MinCPUNode`, `MinCPUTask`, and the 16 `TRESUsage*` fields (§14.1). 31 + 38 + 47 + 7 = 123,
the whole header row *(example)*.

## 8. Issues

| Code | When |
|---|---|
| `record_resplit`, `malformed_record`, `suspect_record` | raised by the records reader (plan §6.3); `core.sacct_job.md` §2 |
| `unmapped_field` | the header row has a field that neither sacct table nor `core.sacct_job.md` §7 knows |
| `missing_field` | a field above is missing from the header row; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its parser; the column is NULL and `raw.sacct` keeps it |
| `paired_list_mismatch` | in §14.1, a `…Node` or `…Task` item whose TRES has no item in the value list, or the reverse; the unmatched item is skipped |
| `duplicate_mismatch` | a `…Raw` twin differs from its column's field (`core.sacct_job.md` §7) |
| `provenance_mismatch` | `Cluster` ≠ the file's cluster |
| `unknown_tres_type` | a TRES type that the unit rule (`shapes/tres_table.md`) and §14.1 don't cover |
| `key_conflict` | (`job_ref`, `step_name`) repeats within one file. The later row goes to raw only |

## 9. Example

Three synthetic records: a job row (which goes to `core.sacct_job`, not here), its extern step
with no usage gathered yet, and its numbered step 0 with two tasks on one node and a full set
of usage fields. The `cpu` item is left out of the usage lists because its printed form is TO
VERIFY (§12); the disk values are chosen so that the `N.NNM` columns and the `fs/disk` items
agree.

```json
{
  "input": {
    "source": "sacct",
    "format": "records",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "records": [
      {"JobID": "1001", "JobIDRaw": "1001", "JobName": "run_a", "User": "alice", "UID": "1001",
       "Account": "acct_a", "AssocID": "11", "State": "COMPLETED", "Submit": "1799990000",
       "Eligible": "1799990000", "Start": "1800000060", "End": "1800003660",
       "Elapsed": "01:00:00", "ElapsedRaw": "3600", "AllocCPUS": "2", "NCPUS": "2",
       "NNodes": "1", "NodeList": "n001", "DBIndex": "501", "SLUID": "sluid-1001",
       "OriginalSLUID": "sluid-1001", "Cluster": "demo"},
      {"JobID": "1001.extern", "JobIDRaw": "1001.extern", "JobName": "extern",
       "Account": "acct_a", "AssocID": "11", "State": "RUNNING", "NTasks": "1",
       "Layout": "Unknown", "ReqCPUFreq": "Unknown", "ReqCPUFreqMin": "Unknown",
       "ReqCPUFreqMax": "Unknown", "ReqCPUFreqGov": "Unknown", "Submit": "1800000060",
       "Eligible": "1800000060", "Start": "1800000060", "End": "Unknown",
       "Elapsed": "01:00:00", "ElapsedRaw": "3600", "CPUTime": "02:00:00",
       "CPUTimeRAW": "7200", "TotalCPU": "00:00:00", "UserCPU": "00:00:00",
       "SystemCPU": "00:00:00", "Suspended": "00:00:00", "ExitCode": "0:0",
       "AllocCPUS": "2", "NCPUS": "2", "ReqCPUS": "2", "AllocNodes": "1", "NNodes": "1",
       "ReqNodes": "1", "NodeList": "n001", "AllocTRES": "cpu=2,mem=4G,node=1",
       "DBIndex": "501", "SLUID": "sluid-1001", "OriginalSLUID": "sluid-1001",
       "Cluster": "demo"},
      {"JobID": "1001.0", "JobIDRaw": "1001.0", "JobName": "solver", "Account": "acct_a",
       "AssocID": "11", "State": "COMPLETED", "NTasks": "2", "Layout": "Block",
       "ReqCPUFreq": "Unknown", "ReqCPUFreqMin": "Unknown", "ReqCPUFreqMax": "Unknown",
       "ReqCPUFreqGov": "Unknown", "Submit": "1800000070", "Eligible": "1800000070",
       "Start": "1800000070", "End": "1800003600", "Elapsed": "00:58:50", "ElapsedRaw": "3530",
       "CPUTime": "01:57:40", "CPUTimeRAW": "7060", "TotalCPU": "59:30.123",
       "UserCPU": "50:00.100", "SystemCPU": "09:30.023", "Suspended": "00:00:00",
       "ExitCode": "0:0", "AllocCPUS": "2", "NCPUS": "2", "ReqCPUS": "2", "AllocNodes": "1",
       "NNodes": "1", "ReqNodes": "1", "NodeList": "n001", "AllocTRES": "cpu=2,mem=4G,node=1",
       "SubmitLine": "srun -n 2 ./solver", "AveCPU": "00:29:45", "MinCPU": "00:29:30",
       "MinCPUNode": "n001", "MinCPUTask": "1", "AveCPUFreq": "2400000",
       "AveRSS": "805306368", "MaxRSS": "1073741824", "MaxRSSNode": "n001", "MaxRSSTask": "0",
       "AveVMSize": "1610612736", "MaxVMSize": "2147483648", "MaxVMSizeNode": "n001",
       "MaxVMSizeTask": "0", "AvePages": "0", "MaxPages": "0", "MaxPagesNode": "n001",
       "MaxPagesTask": "0", "AveDiskRead": "1.00M", "MaxDiskRead": "1.50M",
       "MaxDiskReadNode": "n001", "MaxDiskReadTask": "1", "AveDiskWrite": "0.50M",
       "MaxDiskWrite": "0.75M", "MaxDiskWriteNode": "n001", "MaxDiskWriteTask": "0",
       "ConsumedEnergy": "0", "ConsumedEnergyRaw": "0",
       "TRESUsageInAve": "energy=0,fs/disk=1048576,mem=805306368,pages=0,vmem=1610612736",
       "TRESUsageInMax": "energy=0,fs/disk=1572864,mem=1073741824,pages=0,vmem=2147483648",
       "TRESUsageInMaxNode": "energy=n001,fs/disk=n001,mem=n001,pages=n001,vmem=n001",
       "TRESUsageInMaxTask": "fs/disk=1,mem=0,pages=0,vmem=0",
       "TRESUsageInMin": "energy=0,fs/disk=524288,mem=536870912,pages=0,vmem=1073741824",
       "TRESUsageInMinNode": "energy=n001,fs/disk=n001,mem=n001,pages=n001,vmem=n001",
       "TRESUsageInMinTask": "fs/disk=0,mem=1,pages=0,vmem=1",
       "TRESUsageInTot": "energy=0,fs/disk=2097152,mem=1610612736,pages=0,vmem=3221225472",
       "TRESUsageOutAve": "energy=0,fs/disk=524288",
       "TRESUsageOutMax": "energy=0,fs/disk=786432",
       "TRESUsageOutMaxNode": "energy=n001,fs/disk=n001",
       "TRESUsageOutMaxTask": "fs/disk=0",
       "TRESUsageOutMin": "energy=0,fs/disk=262144",
       "TRESUsageOutMinNode": "energy=n001,fs/disk=n001",
       "TRESUsageOutMinTask": "fs/disk=1",
       "TRESUsageOutTot": "energy=0,fs/disk=1048576",
       "DBIndex": "501", "SLUID": "sluid-1001", "OriginalSLUID": "sluid-1001",
       "Cluster": "demo"}
    ]
  },
  "expect": {
    "core.sacct_step": [
      {"record_no": 2, "cluster": "demo", "job_ref": "1001", "step_name": "extern",
       "step_id": null, "job_id": 1001, "array_job_id": null, "state": "RUNNING",
       "task_count": 1, "layout": null, "start_at": "2027-01-15T08:01:00Z", "end_at": null,
       "elapsed_s": 3600, "cpu_time_s": 7200, "total_cpu_s": 0, "max_rss_bytes": null,
       "ave_cpu_s": null, "req_cpu_freq_printed": null,
       "tres_alloc_printed": "cpu=2,mem=4G,node=1", "nodes_printed": "n001"},
      {"record_no": 3, "job_ref": "1001", "step_name": "0", "step_id": 0, "job_id": 1001,
       "state": "COMPLETED", "task_count": 2, "layout": "Block",
       "submit_at": "2027-01-15T08:01:10Z", "end_at": "2027-01-15T09:00:00Z",
       "elapsed_s": 3530, "total_cpu_s": 3570.123, "user_cpu_s": 3000.1,
       "system_cpu_s": 570.023, "ave_cpu_s": 1785, "min_cpu_s": 1770, "min_cpu_node": "n001",
       "min_cpu_task": 1, "ave_cpu_freq_printed": "2400000", "ave_rss_bytes": 805306368,
       "max_rss_bytes": 1073741824, "max_rss_node": "n001", "max_rss_task": 0,
       "ave_vmem_bytes": 1610612736, "max_vmem_bytes": 2147483648, "max_pages": 0,
       "ave_disk_read_bytes": 1048576, "max_disk_read_bytes": 1572864,
       "max_disk_read_task": 1, "ave_disk_write_bytes": 524288,
       "max_disk_write_bytes": 786432, "max_disk_write_task": 0, "consumed_energy_joules": 0,
       "submit_line": "srun -n 2 ./solver"}
    ],
    "core.sacct_step_node": [
      {"job_ref": "1001", "step_name": "extern", "ord": 0, "node_name": "n001"},
      {"job_ref": "1001", "step_name": "0", "ord": 0, "node_name": "n001"}
    ],
    "core.sacct_step_tres": [
      {"job_ref": "1001", "step_name": "0", "ord": 1, "tres_type": "mem", "tres_name": null, "value": 4294967296, "unit": "bytes", "printed": "mem=4G"}
    ],
    "core.sacct_step_tres_usage": [
      {"job_ref": "1001", "step_name": "0", "direction": "in", "stat": "max", "ord": 0, "tres_type": "energy", "tres_name": null, "value": 0, "unit": "joules", "printed": "energy=0", "node_name": "n001", "task_id": null},
      {"job_ref": "1001", "step_name": "0", "direction": "in", "stat": "max", "ord": 1, "tres_type": "fs", "tres_name": "disk", "value": 1572864, "unit": "bytes", "printed": "fs/disk=1572864", "node_name": "n001", "task_id": 1},
      {"job_ref": "1001", "step_name": "0", "direction": "in", "stat": "max", "ord": 2, "tres_type": "mem", "tres_name": null, "value": 1073741824, "unit": "bytes", "printed": "mem=1073741824", "node_name": "n001", "task_id": 0},
      {"job_ref": "1001", "step_name": "0", "direction": "in", "stat": "max", "ord": 3, "tres_type": "pages", "tres_name": null, "value": 0, "unit": "count", "printed": "pages=0", "node_name": "n001", "task_id": 0},
      {"job_ref": "1001", "step_name": "0", "direction": "in", "stat": "max", "ord": 4, "tres_type": "vmem", "tres_name": null, "value": 2147483648, "unit": "bytes", "printed": "vmem=2147483648", "node_name": "n001", "task_id": 0},
      {"job_ref": "1001", "step_name": "0", "direction": "out", "stat": "tot", "ord": 0, "tres_type": "energy", "tres_name": null, "value": 0, "unit": "joules", "printed": "energy=0", "node_name": null, "task_id": null},
      {"job_ref": "1001", "step_name": "0", "direction": "out", "stat": "tot", "ord": 1, "tres_type": "fs", "tres_name": "disk", "value": 1048576, "unit": "bytes", "printed": "fs/disk=1048576", "node_name": null, "task_id": null}
    ]
  }
}
```

Record 1 produces a `core.sacct_job` row and nothing here. Step 0 has 28 usage rows (5 TRES ×
4 statistics in, 2 × 4 out); the other 21, and the other TRES rows, are left out to keep the
block short. The runnable cases are in `tests/reference_data/sacct/` (D-018); this block is for
the reader.

## 10. Invariants

- (`job_ref`, `step_name`) is unique per file; every `job_ref` here has a job row in the same
  file (the test records the fraction).
- `step_id` is NULL exactly when `step_name` is not a number *(example: 7,194 numbered, 17,703
  named)*.
- `job_ref` = `job_id` as text when `array_task_id` and `het_job_id` are NULL.
- `task_count` is set on every row *(example: 24,897 of 24,897)*.
- `cpu_time_s` = `elapsed_s × alloc_cpu_count` *(measured in the consistency pass)*.
- Each usage column equals its list item in `sacct_step_tres_usage`, where both are set:
  `max_rss_bytes` = (`in`, `max`, `mem`).`value`, `max_rss_node` = its `node_name`,
  `max_rss_task` = its `task_id`; the same for `vmem`, `pages`, `fs/disk` in and out, and for
  `ave_*` against `ave`, `min_cpu_*` against (`in`, `min`, `cpu`). The disk columns match to
  the two decimals sacct prints. *These checks are the unit confirmation of §12.*
- `consumed_energy_joules` = (`in`, `tot`, `energy`).`value` where both are set.
- `raw` checks: as `core.sacct_job.md` §10, on step rows.
- Every field that §7 lists as mapped only in `core.sacct_job.md` is empty in every step row
  *(measured in the consistency pass)*.
- **Counts on the example** (the split is inferred from `NTasks` and `User`,
  `core.sacct_job.md` §7, and confirmed in the consistency pass):
  - rows: 24,897; `step_id` set: 7,194;
  - `layout`: NULL (`Unknown`) 17,747, a word 7,150;
  - `max_rss_bytes` set: 9,970; `ave_cpu_s` set: 9,970; `max_rss_node` set: 9,970;
  - `req_cpu_freq_printed` set: 17,747;
  - `ave_cpu_freq_printed` set: 24,897;
  - usage rows: measured in the consistency pass; the value lists are set in 13,978 rows
    (`ave`, `tot`), 10,048 rows (`max`, `min` and their `…Node`), and 9,970 rows (`…Task`).

## 11. Checked on

Slurm 26.05.4, the sacct field list of the example *(123 fields)*; upstream verified the same
123 on 26.05.5 (C11 §3). sacct has no data_parser.

## 12. TO VERIFY

- **`--noconvert` bare sizes (plan §15).** Settled above as bytes from the value classes; confirm
  on the example, without reading any value out of the bundle: `max_rss_bytes` =
  `sacct_step_tres_usage.value` for (`in`, `max`, `mem`) in every row where both are set, and
  the same for `ave_rss_bytes`/(`in`, `ave`, `mem`), `max_vmem_bytes`/(`in`, `max`, `vmem`),
  `max_disk_read_bytes`/(`in`, `max`, `fs/disk`) and `max_disk_write_bytes`/(`out`, `max`,
  `fs/disk`), the last two to the printed decimals. An equality under a wrong unit would be
  off by 1024× and can't pass by chance. One known Docker job (a step that allocates a known
  number of MiB) confirms the absolute scale; submitting it needs the user's approval.
- **The `cpu` item of the `TRESUsage*` lists** (this file owns the item that plan §5.2 points
  to). `tres_list(context="usage")` reads `cpu=00:01:02` as seconds and accepts a bare number
  under `--noconvert` as seconds too. Which form sacct prints here, the evidence can't show
  (`tres-list` class). Confirm on the example by comparing (`in`, `min`, `cpu`) with
  `min_cpu_s` and (`in`, `ave`, `cpu`) with `ave_cpu_s`; a bare number that is not seconds
  (e.g. centiseconds) would show there as a constant factor.
- **`gres/gpumem` and `gres/gpuutil`** (README §10). Both are `gres` types, which the shape's
  rule makes `count`, but one is a memory size and the other a utilisation. They get
  `unit = 'unknown'` (§14.1) until a step on a GPU node with a known allocation is compared:
  `gpumem` against the device's memory (bytes or MiB), `gpuutil` against 100 (a percentage).
  Then the unit rule gains two rows, a minor change.
- **The CPU frequency fields.** `ReqCPUFreq`, `ReqCPUFreqMin`, `ReqCPUFreqMax` print bare
  integers and `AveCPUFreq` prints bare integers in some rows and `K`-suffixed values in others
  of the same file; `ReqCPUFreqGov` prints a number where sacct normally prints a governor
  word. Settle the units and the governor's encoding on one Docker step submitted with
  `--cpu-freq=<min>-<max>:<governor>` (needs the user's approval), then type the five columns
  and add the frequency unit word to README §10. Until then they are `_printed`.
- **Job rows with usage.** `core.sacct_job.md` §12: whether any `TRESUsage*` value sits on a
  job row. If so, `sacct_step_tres_usage` gets a job-side twin, built by the same
  `tres_usage_rows()`.
- **Step-only fields.** Confirm on the example that the 47 step-only fields of §7 are empty in
  every row whose `JobID` has no `.`, and that the 38 job-only fields are empty in every row
  whose `JobID` has one. `Timelimit` *(example: set in 27 more rows than there are job rows)*
  and `SubmitLine` are the two shared fields the evidence already shows on steps.


**Seen on the Docker test cluster, Slurm 26.05.5, 2026-11-19** (the user approved the runs):

- **The CPU frequency fields.** A step run with `--cpu-freq=1000000-2000000:Performance`
  printed `ReqCPUFreqMin=1G`, `ReqCPUFreqMax=2G` and `ReqCPUFreqGov=Performance`. A step run
  with `--cpu-freq=High` printed `Unknown`, `High` and `UserSpace`. The batch step printed `0`
  for all three, and the job row printed `Unknown`. `AveCPUFreq` printed `0` on every step,
  because the cluster has no job accounting gather plugin. The output was the same with and
  without `--noconvert`, so the suffix is Slurm's own: the request is in kHz, and `1G` stands
  for 1,000,000 kHz. So `ReqCPUFreqMin` and `ReqCPUFreqMax` hold a frequency with a decimal
  suffix or one of the words `Unknown`, `Low`, `Medium`, `High`, `Highm1`; `ReqCPUFreqGov` holds
  a governor word. The columns stay `_printed` until a frequency parser exists (a minor change).
- **The bare sizes cannot be settled there.** `JobAcctGatherType` is `(null)` on that cluster,
  so `MaxRSS` and the other usage sizes are empty on every step. The equality with the
  `TRESUsageInMax` `mem` item on the example remains the evidence.

## 13. Changes

- **1.0:** first version.

## 14. Children

Two children use a shape; the third has its own columns (§14.1). Each shape child has **one
list** and therefore no `kind` column (`shapes/README.md`: a single list is declared with the
key `None`): `ReqTRES` and `FailedNode` are job attributes, empty on every step row
*(example)*, so the `req` and `failed` lists of README §9 live on the job-side children only
(`core.sacct_job.md` §14). The index rows for these two tables in README §15 still list `kind`
in the key and need it removed. The field and parser are the job side's `alloc` ones, so the
two node lists and the two TRES lists read the same.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.sacct_step_node` | node list | one list, no `kind`: NodeList (`hostlist()`) | `None assigned` in NodeList gives no rows, like a sentinel (`core.sacct_job.md` §5) | Stage 2 |
| `core.sacct_step_tres` | TRES | one list, no `kind`: AllocTRES (`tres_list(context="alloc")`) | none | Stage 2; `AllocTRES` is set in 33,782 rows across the file |

### 14.1 core.sacct_step_tres_usage

#### 1. Purpose

One row per TRES item, per direction and statistic, of one step's gathered usage: "step `1001.0`
read at most 1.5 MiB from disk, on `n001`, in task 1". It holds the 16 `TRESUsage*` fields of a
step row as one table instead of 16 strings, so that downstream can take a step's peak memory,
CPU seconds or GPU utilisation by name, and can see on which node and task the extreme occurred.
The usage columns of `core.sacct_step` §5 are the common items of this table, typed one per
column.

#### 2. Sources

- **Source:** `sacct`, records format, step rows only. The 16 fields are
  `TRESUsage<Direction><Statistic>[Node|Task]`, with `Direction` in `In`, `Out` and `Statistic`
  in `Ave`, `Max`, `Min`, `Tot`: 2 × 4 value lists, plus a `…Node` and a `…Task` list for each
  `Max` and `Min` (4 + 4). Each value is a TRES list (`type[/name]=value,…`).
- **Pairing:** one named function, `tres_usage_rows(record)`, in `sources/sacct.py` (plan §4.2,
  §7.4). For each (`direction`, `stat`) it reads the value list with
  `tres_list(context="usage")` and, for `max` and `min`, the `…Node` and `…Task` lists with
  `tres_list(context="text")`, and matches them to the value items **by (`tres_type`,
  `tres_name`), not by position**: the `…Task` lists have no `energy` item *(example: `energy`
  appears in every `In` value list and `…Node` list, and in no `…Task` list)*. An item on one
  side with no partner is a `paired_list_mismatch` (§8), except `energy` in a `…Task` list.
- **Upstream:** `../../../scripts/snapshot-plans/C11-sacct-array-tasks.md` §7 (the step rows
  carry the usage).

#### 3. Grain and keys

- **One row per:** item of one value list of one step row. An empty list gives no rows.
- **Key within a file:** (`job_ref`, `step_name`, `direction`, `stat`, `ord`). Also unique:
  (`job_ref`, `step_name`, `direction`, `stat`, `tres_type`, `tres_name`).
- **Key across the store:** `file_id` + the key above.

#### 4. Relationships

- **Parent:** `core.sacct_step`, on (`file_id`, `job_ref`, `step_name`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sacct_step` | `file_id`, `job_ref`, `step_name` | n:1; the typed usage columns there are this table's (`in`, `max`/`ave`/`min`, …) items |
  | `sacct_step_tres`, `sacct_job_tres` | the parent key, `tres_type`, `tres_name` (`kind='alloc'` on the job side) | usage against allocation, per TRES; the two tables share the TRES vocabulary |
  | `scontrol_node` | `cluster`, `node_name` | n:1, for `max` and `min` rows |

#### 5. Columns

| Column | Type | Null? | Source field | Parser | Unit | NULL means | Notes |
|---|---|---|---|---|---|---|---|
| `file_id` | `BIGINT` | no | provenance | — | — | — | |
| `captured_at` | `TIMESTAMP` | no | provenance | — | UTC | — | |
| `cluster` | `VARCHAR` | yes | provenance | — | — | not set | |
| `record_no` | `BIGINT` | no | position | — | — | — | the step row's record number |
| `job_ref` | `VARCHAR` | no | `JobID` | `job_ref()`: the reference | — | — | parent key |
| `step_name` | `VARCHAR` | no | `JobID` | `job_ref()`: the step name | — | — | parent key |
| `direction` | `VARCHAR` | no | derived | the field's name: `In` → `in`, `Out` → `out` | — | — | |
| `stat` | `VARCHAR` | no | derived | the field's name: `ave`, `max`, `min`, `tot` | — | — | the values README §9 froze |
| `ord` | `BIGINT` | no | position | — | — | — | 0-based position in the value list |
| `tres_type` | `VARCHAR` | no | `TRESUsage<Dir><Stat>` | `tres_list(context="usage")` | — | — | `cpu`, `mem`, `vmem`, `pages`, `fs`, `energy`, `gres` *(example: those 7, with `gres/gpumem` and `gres/gpuutil`)* |
| `tres_name` | `VARCHAR` | yes | `TRESUsage<Dir><Stat>` | `tres_list(context="usage")` | — | not set | `disk`, `gpumem`, `gpuutil`; NULL for the plain types |
| `value` | `DOUBLE` | no | `TRESUsage<Dir><Stat>` | `tres_list(context="usage")` | row | — | converted to `unit` |
| `unit` | `VARCHAR` | no | derived | the unit rule (`shapes/tres_table.md`, "Units") with the departures below | — | — | |
| `printed` | `VARCHAR` | no | `TRESUsage<Dir><Stat>` | `tres_list(context="usage")` | — | — | the item as printed, e.g. `mem=1073741824` |
| `node_name` | `VARCHAR` | yes | `TRESUsage<Dir><Stat>Node` | `tres_list(context="text")`, matched by TRES | — | not applicable, or not set | the node of the extreme, for `max` and `min`; `not applicable` for `ave` and `tot` |
| `task_id` | `BIGINT` | yes | `TRESUsage<Dir><Stat>Task` | `tres_list(context="text")`, matched by TRES, then `integer(NUMBER)` | — | not applicable, or not set | the task (rank) of the extreme, for `max` and `min`; `not applicable` for `ave`, `tot` and for `energy`, which has no task |

**Units.** The unit rule of `shapes/tres_table.md` ("Units") applies, with the sacct-usage
specifics that rule leaves to this file:
- `mem`, `vmem` and `fs/disk` are bare numbers under `--noconvert` and are **bytes** (the
  evidence and the comparison are in the parent's §5 and §12). Inside `tres_list` that is
  `size_bytes(SIZE, bare=B)`;
- `cpu` is `seconds` (the shape says so; its printed form is TO VERIFY in the parent's §12);
- `energy` is `joules`, `pages` is `count`;
- `gres/gpumem` and `gres/gpuutil` are `unknown` until the parent's §12 settles them. No
  `unknown_tres_type` issue is raised for them: the departure is declared here. Any other type
  gets `unknown` and the issue.

#### 6. Paired columns

None. `printed` is this table's own column, as in the TRES shape.

#### 7. Raw-only fields

None. The 16 `TRESUsage*` fields are all mapped above: the 8 value lists to `tres_type`,
`tres_name`, `value`, `unit` and `printed`; the 4 `…Node` lists to `node_name`; the 4 `…Task`
lists to `task_id`.

#### 8. Issues

| Code | When |
|---|---|
| `missing_field` | one of the 16 fields is missing from the header row. The rows it feeds are written with that column NULL (`node_name` or `task_id`), or not at all for a value list |
| `unparsed_value` | an item of a value list isn't `type[/name]=value`, or its value doesn't parse; that item is skipped and `raw.sacct` keeps the field |
| `paired_list_mismatch` | an item of a `…Node`/`…Task` list has no item with the same TRES in its value list, or a `max`/`min` value item has no `…Node` partner (a `…Task` partner is not required for `energy`); the unmatched item is skipped |
| `unknown_tres_type` | a type that the unit rule and the departures above don't cover; the row is written with `unit = 'unknown'` |
| `key_conflict` | (`job_ref`, `step_name`, `direction`, `stat`, `tres_type`, `tres_name`) repeats within one step row: the same TRES twice in one list |

#### 9. Example

The example of §9 above shows this table: its `core.sacct_step_tres_usage` rows are the
(`in`, `max`) and (`out`, `tot`) items of step `1001.0`, with the node and task of each `max`
item and NULL for the `tot` items. The runnable cases, with all 28 rows of that step, are in
`tests/reference_data/sacct/` (D-018).

#### 10. Invariants

- Both keys of §3 are unique per file.
- `node_name` and `task_id` are NULL for `stat IN ('ave', 'tot')`.
- `task_id` is NULL for `tres_type = 'energy'`.
- `unit = 'bytes'` exactly when `tres_type IN ('mem', 'vmem', 'fs')`; `unit = 'seconds'` exactly
  when `tres_type = 'cpu'`; `unit = 'joules'` exactly when `tres_type = 'energy'`.
- `value` ≥ 0.
- For each (`direction`, `stat`) with a `…Node` list, every TRES in that list has a value row,
  and the same for `…Task`, apart from `energy`.
- The parent's typed usage columns equal the matching rows (`core.sacct_step` §10).
- **Counts on the example:** rows measured in the consistency pass. The lists are set in
  13,978 step rows for `ave` and `tot`, 10,048 for `max`, `min` and their `…Node`, 9,970 for
  `…Task`; `in` lists hold up to 8 items, `out` lists up to 2 (`energy`, `fs/disk`).

#### 11. Checked on

Slurm 26.05.4 *(example)*; sacct has no data_parser.

#### 12. TO VERIFY

The parent's §12: the bare-size units, the `cpu` item's printed form, the GPU usage types, and
whether any job row carries usage lists.

#### 13. Changes

- **1.0:** first version.
