# core.sprio_priority

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per eligible pending job per partition, holding the job's priority and each factor
that the multifactor plugin added to it, as sprio printed them at capture time: every factor
both normalized (a fraction) and weighted (the integer contribution). Downstream uses it to
rank the jobs that compete for a partition and to show where a job's priority comes from,
joining to `squeue_job` for the rest of the job and to `scontrol_config` for the
`PriorityWeight*` settings, which sprio does not print (§2).

A job with no row is pending but not eligible (held, waiting on a dependency, a begin time, a
reservation or an array throttle), or not pending at all. The reason is in `squeue_job.reason`
(upstream doc §5).

## 2. Sources

- **Source:** `sprio`, records format. One body record per row.
- **Fields:** the 25 format specifiers of the header row *(example)*. The header row holds the
  specifiers themselves (`%A`, `%a`, …), not titles, because sprio's titles repeat: `AGE`
  twice, `PARTITION` three times. The `# names:` line pairs each specifier with its title
  (`%A=AGE %a=AGE …`); the title goes to `meta.source_field.title` and is never used to map a
  column (`../implementation-plan.md` §7.2). Specifiers are matched **case-sensitively**
  (AGENTS.md §4.3):
  - for a priority factor, the **uppercase** letter is the weighted value and the
    **lowercase** letter the normalized one: `%A` → `age_weighted`, `%a` → `age_normalized`;
  - the other letters are plain values: the job id, the partition name, the user, account and
    QOS names, nice, site, cluster and SLUID.
- **`# blanked:`** lists the specifiers upstream emptied after sprio crashed on them. Their
  columns are NULL in that file, with a `blanked_field` issue (§8).
- **No weights.** sprio is run without `--weights`, because `%c` crashes it (upstream doc §3).
  The weights are the `PriorityWeight*` keys of `core.scontrol_config`
  (`../implementation-plan.md` §7.8).
- **Upstream:** `../../../scripts/snapshot-plans/C14-C16-sprio.md`.
- **Child tables:** none (§14).

## 3. Grain and keys

- **One row per:** body record: one eligible pending job in one of its partitions.
- **Key within a file:** (`job_id`, `partition`), from `%i` and `%r`. *(example: 4,364 distinct
  pairs in 4,364 rows.)*
- **Not a key:** `job_id` *(example: 3,797 distinct values; 437 jobs have more than one row,
  one per listed partition)*. Nor `sluid`, which is one per job record, like `job_id`.
- **Key across the store:** (`file_id`, `job_id`, `partition`).

## 4. Relationships

- **Children:** none.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `squeue_job` | `cluster`, `job_id` | n:1 for a plain job or a split-off array task; n:m for an array whose pending tasks still share the master `JobId` in squeue (README §5). sprio has no array task index, so `job_ref` can't be used. *(example: 4,362 of 4,364 `%i` values found in squeue `JobId`; the two files were captured 11 seconds apart)* |
  | `scontrol_job` | `cluster`, `job_id` | n:1: one job record per id, pending tasks collapsed |
  | `scontrol_job_priority_by_partition` | `cluster`, `job_id`, `partition` | 1:1 where both have the pair (TO VERIFY, §12) |
  | `scontrol_partition` | `cluster`, `partition` | n:1 |
  | `sacctmgr_assoc` | `cluster`, `account`, `user_name` | n:1 when the site has no per-partition associations; otherwise `sacctmgr_assoc.partition` must be matched to `partition` too, with NULL as the default. sprio prints no association id; the exact route is through `squeue_job.assoc_id` |
  | `sshare_share` | `cluster`, `account`, `user_name` | n:1, for the fair-share context of `fair_share_*` |
  | `sacctmgr_qos` | `cluster`, `qos` = `sacctmgr_qos.qos` | n:1 |
  | `scontrol_config` | `cluster`, and the `PriorityWeight*` keys | by `captured_at` window, not by key: the weights that produced `*_weighted` from `*_normalized` |

  Join on (`file_id`) pairs of the same bundle, or on `captured_at` windows. The files of one
  bundle are captured seconds apart (AGENTS.md §3.1).

## 5. Columns

**Owned by the code since milestone M3c (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/sprio.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- each column's source is a specifier (`%A`), matched case-sensitively; the title from `# names:`
  is in the description only;
- a specifier on `# blanked:` gives one `blanked_field` issue per file and NULL in every row. When a
  key specifier (`%i`, `%r`) is blanked the file gets no `core` rows. Its `meta.source_file` status
  stays `ok`, because `blanked_field` is a warning; the design's `partial` is not applied (§12);
- every column read from a source field is nullable (D-029). The design's "Null? no" marks meant
  "Slurm always prints this", which the catalog now says with `not in this file` alone.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `tres_weighted_printed`, `tres_normalized_printed` | no parsed partner yet. D-012 dropped the `sprio_priority_tres` child because `%T` and `%t` were empty in every row of the example, so their shape could not be measured. Slurm's sprio documents them as the TRES *factors*, plural: one value per TRES type, which is why the plan had a child table for them and why a single `BIGINT` or `DOUBLE` column would be wrong. They are kept as printed, not raw-only, because a site that sets `PriorityWeightTRES` prints values that downstream needs, and downstream never parses `raw` (AGENTS.md §1). When a bundle shows the printed form, a `sprio_priority_tres` child (TRES shape) is added as a minor change, and these two become its paired columns without renaming (§12) |

## 7. Raw-only fields

| Field | Reason | Evidence *(example)* |
|---|---|---|
| `%c` (CLUSTER) | provenance: names the cluster, which `cluster` already carries from `# cluster:`. sprio prints `(null)` for it on an unfederated cluster, which `TEXT` maps to NULL, so a column would be NULL in every row | `(null)` in 4,364 of 4,364 rows; the upstream doc saw the same on 26.05.5 (§6). The check is: NULL under `TEXT`, or equal to `cluster` |

All 25 specifiers are accounted for: 24 map to the columns above, and this 1 is raw-only.

## 8. Issues

| Code | When |
|---|---|
| `unmapped_field` | the header row has a specifier this table doesn't know (a newer sprio letter). It stays in `raw.sprio` |
| `missing_field` | a specifier above is missing from the header row (e.g. `%s` on a release before SLUID); its column is NULL, `not in this file` |
| `blanked_field` | the `# blanked:` line lists a specifier above; its column is NULL in every row of the file, `blanked` (§5). If it lists a key specifier, `%i` or `%r`, the file gets no `core.sprio_priority` rows: the issue is recorded, `raw.sprio` keeps the body, and `meta.source_file` is `partial` (`../implementation-plan.md` §7.2) |
| `unparsed_value` | a value doesn't match its parser, e.g. a word in a factor column. The column is NULL; `raw.sprio` keeps the value |
| `provenance_mismatch` | `%c` is neither `(null)` nor the file's cluster |
| `key_conflict` | (`job_id`, `partition`) repeats within one file. The later row goes to raw only |

`empty_collection` is **not** raised: a body that is the header row alone means no eligible
pending job at capture time (upstream doc §5), and gives zero rows.

## 9. Example

Three synthetic records: a job in one partition, and a job with a nice value listed in two
partitions, which gives it two rows that differ only in the partition factor and the resulting
priority.

```json
{
  "input": {
    "source": "sprio",
    "format": "records",
    "header": {
      "captured": "2027-01-15T08:00:00Z",
      "cluster": "demo",
      "names": "%A=AGE %a=AGE %B=ASSOC %b=ASSOC %c=CLUSTER %F=FAIRSHARE %f=FAIRSHARE %i=JOBID %J=JOBSIZE %j=JOBSIZE %N=NICE %n=QOSNAME %o=ACCOUNT %P=PARTITION %p=PARTITION %Q=QOS %q=QOS %r=PARTITION %S=SITE %s=SLUID %T=TRES %t=TRES %u=USER %Y=PRIORITY %y=PRIORITY"
    },
    "records": [
      {"%A": "16", "%a": "0.0160000", "%B": "0", "%b": "0.0000000", "%c": "(null)",
       "%F": "2500", "%f": "0.2500000", "%i": "1001", "%J": "10", "%j": "0.0010000",
       "%N": "0", "%n": "normal", "%o": "acct_a", "%P": "1000", "%p": "1.0000000",
       "%Q": "0", "%q": "0.0000000", "%r": "cpu", "%S": "0", "%s": "s1001", "%T": "",
       "%t": "", "%u": "alice", "%Y": "3526", "%y": "0.0000008"},
      {"%A": "8", "%a": "0.0080000", "%B": "0", "%b": "0.0000000", "%c": "(null)",
       "%F": "500", "%f": "0.0500000", "%i": "1002", "%J": "10", "%j": "0.0010000",
       "%N": "50", "%n": "high", "%o": "acct_b", "%P": "1000", "%p": "1.0000000",
       "%Q": "2000", "%q": "1.0000000", "%r": "cpu", "%S": "0", "%s": "s1002", "%T": "",
       "%t": "", "%u": "bob", "%Y": "3468", "%y": "0.0000008"},
      {"%A": "8", "%a": "0.0080000", "%B": "0", "%b": "0.0000000", "%c": "(null)",
       "%F": "500", "%f": "0.0500000", "%i": "1002", "%J": "10", "%j": "0.0010000",
       "%N": "50", "%n": "high", "%o": "acct_b", "%P": "500", "%p": "0.5000000",
       "%Q": "2000", "%q": "1.0000000", "%r": "gpu", "%S": "0", "%s": "s1002", "%T": "",
       "%t": "", "%u": "bob", "%Y": "2968", "%y": "0.0000007"}
    ]
  },
  "expect": {
    "core.sprio_priority": [
      {"record_no": 1, "cluster": "demo", "job_id": 1001, "partition": "cpu", "sluid": "s1001",
       "user_name": "alice", "account": "acct_a", "qos": "normal", "priority": 3526,
       "priority_normalized": 0.0000008, "nice": 0, "age_weighted": 16,
       "age_normalized": 0.016, "fair_share_weighted": 2500, "fair_share_normalized": 0.25,
       "job_size_weighted": 10, "partition_weighted": 1000, "partition_normalized": 1.0,
       "qos_weighted": 0, "qos_normalized": 0.0, "site_weighted": 0,
       "tres_weighted_printed": null, "tres_normalized_printed": null},
      {"record_no": 2, "job_id": 1002, "partition": "cpu", "user_name": "bob", "qos": "high",
       "priority": 3468, "nice": 50, "partition_weighted": 1000, "partition_normalized": 1.0,
       "qos_weighted": 2000, "qos_normalized": 1.0},
      {"record_no": 3, "job_id": 1002, "partition": "gpu", "user_name": "bob", "qos": "high",
       "priority": 2968, "nice": 50, "partition_weighted": 500, "partition_normalized": 0.5,
       "qos_weighted": 2000, "qos_normalized": 1.0}
    ]
  }
}
```

The runnable cases, including a file with a `# blanked:` line, a header row without `%s`, and a
body that is the header row alone, are in `tests/reference_data/sprio/` (D-018); this block is
for the reader.

## 10. Invariants

- (`job_id`, `partition`) is unique per file.
- Every `*_weighted` column and `priority` is an integer; every `*_normalized` column and
  `priority_normalized` lies in [0, 1] (the range is TO VERIFY on the example, §12).
- `tres_weighted_printed` is NULL exactly when `tres_normalized_printed` is NULL.
- `raw` checks:
  - `%c` is `(null)`, or equals `cluster`.
- `job_id` is found in the same bundle's `squeue_job.job_id` for all but the jobs that
  appeared between the two captures *(example: 4,362 of 4,364)*. A soft check: the files are
  captured at different times, so the tests report the count and don't require equality.
- **Counts on the example:**
  - rows: 4,364; specifiers: 25;
  - distinct `job_id`: 3,797; `job_id`s with more than one row: 437;
  - `tres_weighted_printed` and `tres_normalized_printed` NULL: 4,364;
  - `%c` is `(null)`: 4,364;
  - no `blanked_field`, `unmapped_field`, `missing_field` or `unparsed_value` issue.

## 11. Checked on

Slurm 26.05.4, the 25 specifiers of the example. The upstream doc lists the same 25 letters
from `sprio --helpformat` on 26.05.5 (§3). sprio has no data_parser.

## 12. TO VERIFY

- **`%T` and `%t` when `PriorityWeightTRES` is set.** No bundle has shown a value. Slurm's
  sprio documents them as per-TRES factors, so the expected form is a list such as
  `cpu=…,mem=…`. When a bundle shows it, measure the form, add a `sprio_priority_tres` child
  of the TRES shape with `kind` `weighted` (`%T`) and `normalized` (`%t`), and make the two
  `_printed` columns its paired columns. Until then they are kept whole (§6).
- **The example's header has no `# blanked:` line: settled in M3c (2026-11-19).** Its header
  keys are `captured`, `host`, `cluster`, `slurm`, `command`, `format`, `times`, `separators`,
  `records`, `names` and `exit`, and no `blanked_field` fires. `%T` and `%t` are empty because
  sprio printed them so (D-012).
- **Ranges: measured in M3c.** Every normalized value of the example lies in [0, 1], and no
  `%N` is negative (18 distinct nice values). The integration test requires the range. A
  negative nice is handled: the reference case `release_without_sluid` prints `-10`.
- **`%S`:** `0` on every example row, so the site weight cannot be checked there. If a
  normalized form appears in a later release, `site_weighted` keeps its name and a
  `site_normalized` column is added.
- **`scontrol_job_priority_by_partition`: settled in M3c (2026-11-19).** On the example, the
  two tables share 1,004 (`job_id`, `partition`) pairs, and the priority is equal in all 1,004.
  So the 1:1 join in §4 holds, and the integration test requires it.
- **Long names print in full: settled in M3c.** Every (`account`, `user_name`) pair of the
  4,364 example rows is found in the same bundle's `sacctmgr_assoc`, so no name is truncated.
  The integration test requires it.
- **A blanked key and the file status.** The design says the file is `partial` when `%i` or
  `%r` is blanked. The module records `blanked_field` (a warning) and yields no rows; the status
  stays `ok`, because one issue code has one severity. Decide whether a blanked key deserves an
  error-severity code of its own.

## 13. Changes

- **1.5:** the module exists; the table is created by migration `0006_core_accounts_and_config`
  (M3c, 2026-11-19).
- **1.0:** first version. The `sprio_priority_tres` child of the earlier plan was dropped
  before 1.0 (D-012); §6 and §12 say how it comes back.

## 14. Children

none. The only candidate, `sprio_priority_tres` for `%T` and `%t`, was dropped by D-012 and is
pending the evidence in §12.
