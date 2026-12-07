# core.scontrol_config

**Layer:** core · **Added in schema version:** 1.0

## 1. Purpose

One row per setting of the controller's configuration at capture time, in long form:
(`section`, `key`) → the printed value, plus typed columns for the keys downstream reads often.
Downstream uses it for the priority weights that sprio has no other source for (upstream C10
§7), the scheduler and backfill parameters, whether limits are enforced, and to diff
consecutive files for configuration changes.

## 2. Sources

- **Source:** `scontrol-config`, text format in the config layout (`../../AGENTS.md` §4.5;
  `../implementation-plan.md` §6.4, "config"): one object, not the node layout. `scontrol show
  config`, under `SLURM_TIME_FORMAT=%s`.
- **Body parts:** the `Configuration data as of <epoch>` line; `Key = Value` settings, split at
  the first `=`, in the section opened by the last line ending in `:` (the first section is
  `main`); status lines at the end (`Slurmctld(primary) at <host> is UP`).
  *(example: 235 settings in 2 sections, `main` 216 and `Cgroup Support Configuration` 19;
  1 status line.)*
- **Upstream:** `../../../scripts/snapshot-plans/C10-scontrol-show-config.md`. Its §4 gives the
  line rules and §5 the value forms.
- **Child tables:** none.

## 3. Grain and keys

- **One row per:** setting, plus one per status line, plus one for the `as of` line. Every key
  of the body is a row; there is no per-key mapping.
- **Key within a file:** (`section`, `key`). *(example: 235 distinct pairs in 235 settings; the
  `status` section adds `as_of` and `Slurmctld(primary)`: 237 rows.)*
- **Key across the store:** (`file_id`, `section`, `key`).

## 4. Relationships

- **Parent and children:** none. The one object's `object_no` is always 1.
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `sprio_priority` | `cluster`, nearest `captured_at`; the `PriorityWeight*` rows of `main` | 1:n: the weights behind every sprio factor (C10 §7) |
  | `meta.source_file` | `file_id` | 1:1; the `ClusterName` and `SLURM_VERSION` rows repeat the file's `# cluster:` and `# slurm:` (§10) |
  | the previous file of the same cluster | `cluster`, `section`, `key` | 1:1: the configuration diff |

  `core.latest_scontrol_config` (`views.md`) gives each cluster's newest file.

## 5. Columns

**Owned by the code since milestone M3c (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/scontrol_config.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-19 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Notes the declarations carry that are easy to miss:

- `TYPED_KEYS` maps a key to the typed column it fills; each typed column carries its one parser;
- a typed key that prints one of `CONFIG_NULL_WORDS` (`(null)`, `none`, `NONE`, `N/A`, empty) has
  NULL typed columns and keeps the word in `value_printed`;
- the rows are built directly from the config reader's lines, not through the row builder, because
  each row comes from one line rather than from one object with many keys;
- `section` and `key` are `derived` columns in the catalog: the long form has no per-key source field.

## 6. Paired columns

None. `value_printed` is the long form's value, not a paired column of a typed one: it is filled
for every row. A typed value that Slurm prints as `UNLIMITED` or `INFINITE` (`MaxMemPerNode`,
`SuspendTime` *(example)*) has no `_unlimited` column here; such keys stay untyped, with the word
in `value_printed`, until §12 decides on a `value_unlimited` column.

## 7. Raw-only fields

None. Every key of the body, in every section, is a row of the long form, so all 235 inventory
keys *(example)* are accounted for by the rule, not by a map; the `as of` line and each status
line are rows too.

## 8. Issues

| Code | When |
|---|---|
| `duplicate_key` | a key repeats within one section; the last value wins here, `raw.text_kv` keeps both. Two status lines with the same first word count as this (§12) |
| `unparsed_value` | a `TYPED_KEYS` value doesn't match its parser, e.g. a duration key printing a new form. The typed columns are NULL; `value_printed` keeps it |
| `provenance_mismatch` | the `ClusterName` row's `value_printed` ≠ the file's cluster, or `SLURM_VERSION` ≠ the version in `# slurm:` |
| `empty_collection` | severity error: no setting lines with `# exit:` 0 |

`stray_line` cannot occur: every line is a setting, a heading, the `as of` line, blank, or a
status line (`../implementation-plan.md` §6.4). `unmapped_field` and `missing_field` don't apply:
every key is a row, and no key is required. The starting `TYPED_KEYS` are all in `main`; a key
of the same name in another section (`DisableRootJobs` could appear in a plugin block) is typed
the same way, so `TYPED_KEYS` is keyed by `key` alone (§12).

## 9. Example

A synthetic body of twelve settings in two sections, the `as of` line and one status line, in
the layout of upstream C10 §4: keys padded to 23 characters, a longer key followed by one space,
a blank line before the status line. Rows that the typed columns don't concern list
`value_printed` only.

```json
{
  "input": {
    "source": "scontrol-config",
    "format": "text",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "lines": [
      "Configuration data as of 1799999900",
      "AccountingStorageEnforce = associations,limits,qos",
      "BOOT_TIME               = 1799900000",
      "ClusterName             = demo",
      "DefMemPerCPU            = 4000",
      "MinJobAge               = 300 sec",
      "PriorityDecayHalfLife   = 7-00:00:00",
      "PriorityFavorSmall      = no",
      "PriorityFlags           = ",
      "PriorityType            = priority/multifactor",
      "PriorityWeightAge       = 1000",
      "PriorityWeightTRES      = (null)",
      "SLURM_VERSION           = 26.05.4",
      "Cgroup Support Configuration:",
      "ConstrainCores          = yes",
      "SystemdTimeout          = 1000 ms",
      "",
      "Slurmctld(primary) at n001 is UP"
    ]
  },
  "expect": {
    "core.scontrol_config": [
      {"object_no": 1, "line_no": 1, "section": "status", "key": "as_of", "value_printed": "1799999900", "value_at": "2027-01-15T07:58:20Z", "value_int": null},
      {"line_no": 2, "section": "main", "key": "AccountingStorageEnforce", "value_printed": "associations,limits,qos", "value_int": null, "value_s": null, "value_bool": null},
      {"line_no": 3, "section": "main", "key": "BOOT_TIME", "value_printed": "1799900000", "value_at": "2027-01-14T04:13:20Z"},
      {"line_no": 4, "section": "main", "key": "ClusterName", "value_printed": "demo"},
      {"line_no": 5, "section": "main", "key": "DefMemPerCPU", "value_printed": "4000", "value_bytes": 4194304000},
      {"line_no": 6, "section": "main", "key": "MinJobAge", "value_printed": "300 sec", "value_s": 300},
      {"line_no": 7, "section": "main", "key": "PriorityDecayHalfLife", "value_printed": "7-00:00:00", "value_s": 604800},
      {"line_no": 8, "section": "main", "key": "PriorityFavorSmall", "value_printed": "no", "value_bool": false},
      {"line_no": 9, "section": "main", "key": "PriorityFlags", "value_printed": null},
      {"line_no": 10, "section": "main", "key": "PriorityType", "value_printed": "priority/multifactor"},
      {"line_no": 11, "section": "main", "key": "PriorityWeightAge", "value_printed": "1000", "value_int": 1000},
      {"line_no": 12, "section": "main", "key": "PriorityWeightTRES", "value_printed": "(null)", "value_int": null},
      {"line_no": 13, "section": "main", "key": "SLURM_VERSION", "value_printed": "26.05.4"},
      {"line_no": 15, "section": "Cgroup Support Configuration", "key": "ConstrainCores", "value_printed": "yes", "value_bool": null},
      {"line_no": 16, "section": "Cgroup Support Configuration", "key": "SystemdTimeout", "value_printed": "1000 ms", "value_s": null},
      {"line_no": 18, "section": "status", "key": "Slurmctld(primary)", "value_printed": "at n001 is UP"}
    ]
  }
}
```

`ConstrainCores` and `SystemdTimeout` have NULL typed columns because they are not in the
starting `TYPED_KEYS`; the heading and the blank line give no rows. The runnable cases are in
`tests/reference_data/scontrol-config/` (D-018); this block is for the reader. The cases there
also cover: a value containing `=` (`SchedulerParameters`), a `(null)` typed key, a body with no
plugin section, and a `DOWN` status line.

## 10. Invariants

- (`section`, `key`) is unique per file.
- Exactly one row has `section = 'status'` and `key = 'as_of'`, and its `value_at` is within
  the file's capture: `value_at` ≤ `captured_at`, and within a few minutes of it *(example: the
  test records the gap)*.
- The `ClusterName` row's `value_printed` = `cluster`, and the `SLURM_VERSION` row's
  `value_printed` = the version in the file's `# slurm:` line, where `# cluster:` is not empty
  (`../implementation-plan.md` §8.5).
- For every row, at most one of `value_int`, `value_s`, `value_bool`, `value_bytes` and
  `value_at` is not NULL, and all are NULL for a key outside `TYPED_KEYS`.
- A typed column is NULL whenever `value_printed` is NULL or a sentinel word.
- Every row of `raw.text_kv` for the file has a row here with the same `line_no`, `section` and
  `key`: the long form is complete.
- **Counts on the example:**
  - rows: 237: `main` 216, `Cgroup Support Configuration` 19, `status` 2;
  - `value_printed` NULL: 1 (`PriorityFlags`); `value_printed` = `(null)`: 78 in `main`, 3 in
    the cgroup section;
  - `value_int` set: the 6 integer `PriorityWeight*` keys (`PriorityWeightTRES` is `(null)`,
    so NULL);
  - `value_s` set: the 2 `D-HH:MM:SS` priority keys and `MinJobAge`;
  - `value_bool` set: 1 (`PriorityFavorSmall`);
  - `value_at` set: 2 (`as_of`, `BOOT_TIME`).

  These counts follow the starting `TYPED_KEYS` of `../implementation-plan.md` §7.8 and move
  with it.

## 11. Checked on

Slurm 26.05.4 *(example)*. Text output has no data_parser version.

## 12. TO VERIFY

- **The printed forms behind `TYPED_KEYS`.** The key list has one home,
  `../implementation-plan.md` §7.8; `TYPED_KEYS` names the parser for each key there, by the
  value's printed form. What the example printed, by form, and what the consistency pass must
  confirm before a form's parser is fixed:

  | Form *(example)* | Seen on | Typed column | To confirm |
  |---|---|---|---|
  | integer | 6 `PriorityWeight*` keys, `FairShareDampeningFactor`, and 30-odd others | `value_int` | none |
  | `D-HH:MM:SS`, `HH:MM:SS` | `PriorityDecayHalfLife`, `PriorityMaxAge`; `PriorityCalcPeriod`, `PreemptExemptTime` | `value_s` | that `0` or `NONE` can be printed (`PriorityUsageResetPeriod` prints `NONE`) |
  | `N sec` | `MinJobAge` and 17 other keys | `value_s` | which of the `sec` keys §7.8 adds |
  | `N min`, `N usec`, `N ms`, `N percent` | `OverTimeLimit`, `EpilogMsgTime`, `SystemdTimeout`, `VSizeFactor` | `value_s` for `min` (× 60); none yet for the others | whether sub-second units need a `DOUBLE` column, or stay untyped |
  | `yes`/`no` | `PriorityFavorSmall`, `TrackWCKey`, `UsePam`; `ConstrainCores` | `value_bool` | that no key prints `YES`/`NO` or `Yes`/`No`; `config_boolean`'s word sets take all three spellings regardless |
  | bare integer in MiB | `DefMemPerCPU` | `value_bytes` | MiB, as `slurm.conf` documents it. No cross-check on the example: the cluster default is 1000 and the four partitions that set their own print 4000, a different setting (M3c) |
  | epoch | `BOOT_TIME`; the `as of` line | `value_at` | none |
  | `UNLIMITED`, `INFINITE` | `MaxMemPerNode`, `SuspendTime` | none | whether to add `value_unlimited` (`BOOLEAN`, D-007) and type them |
  | a word or a list | `PriorityType`, `PriorityFlags` (empty), `SchedulerParameters`, `AccountingStorageEnforce`, `PrivateData`, `ClusterName`, `SLURM_VERSION`, `PriorityWeightTRES` (`(null)`, otherwise `CPU=1000,Mem=…`) | none; `value_printed` holds it | that `PriorityWeightTRES`'s list form needs no child (§14 "none") |

- **`TYPED_KEYS` keyed by `key` alone.** The starting keys are all in `main`. If a plugin
  section reuses a key with a different form, the dictionary must be keyed by
  (`section`, `key`); check the cgroup and any MPI block on a real cluster.
- **Status lines.** The example has one, `Slurmctld(primary) at <host> is UP`. A cluster with a
  backup controller prints a second line; the reference case
  `equals_in_value_duplicate_key_and_backup_controller` assumes `Slurmctld(backup)`, which is
  still to confirm on such a cluster, or two backups would collide in `key`. Decide then whether `is UP`/
  `is DOWN` should fill `value_bool` (a `TYPED_KEYS` entry for those keys) so that downstream
  need not parse the line.
- **The `Configuration data as of` epoch is the time of the call: settled in M3c (2026-11-19).**
  On the example it equals `captured_at` to the second, so it is not the configuration load
  time. The integration test allows a minute between the two. Nothing in the body gives the
  load time.
- **Headings.** C10 §4 verified none on Docker and expected plugin blocks on the real cluster;
  the example has one (`Cgroup Support Configuration:`). Confirm no heading ends in `:` and also
  contains `=`, which the setting rule would catch first.

## 13. Changes

- **1.0:** first version.
- **1.5:** the module exists; the table is created by migration `0006_core_accounts_and_config`
  (M3c, 2026-11-19).

## 14. Children

none
