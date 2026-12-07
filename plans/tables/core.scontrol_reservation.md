# core.scontrol_reservation

**Layer:** core · **Added in schema version:** 1.0

This is the first `core` source to be implemented (milestone M3-zero,
`../implementation-plan.md` §14): 20 keys, 21 objects *(example)*, and three of the five shapes,
in a file a person can read in full. The declarations, the shape functions, the writer and the
catalog generation meet here for the first time, so this file is written to leave nothing open
that M3-zero needs.

## 1. Purpose

One row per reservation the controller knew at capture time: when it holds, which nodes and
TRES it holds, who may use it, and whether it is active. Downstream uses it to explain the
`Reservation`, `ReqNodeNotAvail, Reserved for maintenance` and `ResvDeleted` pending reasons,
to see which nodes an active `MAINT` reservation takes out of service, and to join a job's
`reservation` to the reservation's access lists.

## 2. Sources

- **Source:** `scontrol-reservation`, text format, one object per reservation
  (`../../AGENTS.md` §4.4). `scontrol --all show reservation`, under `SLURM_TIME_FORMAT=%s`, so
  `StartTime` and `EndTime` are epoch seconds.
- **Keys:** the 20 keys of the inventory *(example)*, plus `Comment`, the one free-text key,
  which upstream names but the example never prints. The free-text keys are a constant in the
  source module (`../implementation-plan.md` §6.4).
- **Upstream:** `../../../scripts/snapshot-plans/C08-scontrol-show-reservation.md`. Text was
  chosen there over JSON because text has `State`, which the JSON form lacks.
- **The empty case:** a body of the single line `No reservations in the system` means zero
  objects (C08 §4; `../implementation-plan.md` §6.4). It is a valid file: no rows here, and no
  issue (§8).
- **Child tables filled from the same object:**
  - `core.scontrol_reservation_node` (Nodes);
  - `core.scontrol_reservation_tres` (TRES);
  - `core.scontrol_reservation_access` (Users, Accounts, Groups).

## 3. Grain and keys

- **One row per:** body object: one reservation.
- **Key within a file:** `reservation`, from `ReservationName`. *(example: 21 distinct values in
  21 objects.)*
- **Key across the store:** (`file_id`, `reservation`).

## 4. Relationships

- **Children:** `scontrol_reservation_node`, `scontrol_reservation_tres` and
  `scontrol_reservation_access`, on (`file_id`, `reservation`).
- **Joins downstream will make:**

  | To | On | Cardinality |
  |---|---|---|
  | `scontrol_node` | `cluster`, `scontrol_reservation_node.node_name` = `node_name` | n:n through the child; a node reports its own reservation in `scontrol_node.reservation` *(example: 23 nodes)* |
  | `scontrol_partition` | `cluster`, `partition` | n:1, when the reservation names a partition *(example: 19 of 21)* |
  | `squeue_job`, `sacct_job`, `scontrol_job` | `cluster`, `reservation` = the job table's `reservation` | 1:n: the jobs that run in, or wait for, the reservation |
  | `sacctmgr_assoc` | `cluster`, `scontrol_reservation_access.name` = `user_name` (kind `user`) or `account` (kind `account`) | n:n through the child |

  Join on `file_id` pairs of the same bundle, or on `captured_at` windows; the files of one
  bundle are captured seconds apart (`../../AGENTS.md` §3.1). `core.latest_scontrol_reservation`
  (`views.md`) gives each cluster's newest file.

## 5. Columns

**Owned by the code since milestone M3-zero (D-017):** the `Table` declarations in
`packages/slurmsnap-ingest/src/slurmsnap_ingest/sources/scontrol_reservation.py`, rendered in
[`docs/schema.md`](../../docs/schema.md). The column table that stood here was transcribed into
those declarations on 2026-11-14 and then removed, so that the schema has one home. What stays
in this file is the reasoning: purpose, grain, keys, relationships, issues, invariants and the
open questions.

Two notes the declarations carry that are easy to miss: `comment` is the one *optional* column
(README §7), and `partition` uses the `TEXT` profile, not `NAME`, because Slurm prints `(null)`
when a reservation is tied to no partition.

## 6. Paired columns

| Paired column | Belongs to |
|---|---|
| `duration_unlimited` (`BOOLEAN`) | `duration_s` |
| `nodes_printed` | `scontrol_reservation_node` |
| `tres_printed` | `scontrol_reservation_tres` |
| `users_printed`, `accounts_printed`, `groups_printed` | `scontrol_reservation_access`, by `kind` |

There are no `is_<kind>_all` columns: the reservation lists have no `ALL` word
(`shapes/name_list_table.md`, "Rules"; §14).

## 7. Raw-only fields

None. All 20 inventory keys map to the columns above or to a child table, and `Comment`, the
one key the contract allows that the example never prints, is mapped too: 21 keys, 21 mapped.

## 8. Issues

| Code | When |
|---|---|
| `stray_line` | a token without `=`, or an unindented line that isn't an object start, continues the previous value (text reader). *(example: none)* |
| `duplicate_key` | a key repeats in one object; the last value wins here, `raw.text_kv` keeps both |
| `unmapped_field` | an object has a key this table doesn't know (a newer Slurm). It stays in `raw.text_kv` |
| `missing_field` | a key that is not *optional* (§5) is absent from an object; its column is NULL, `not in this file` |
| `unparsed_value` | a value doesn't match its column's parser, e.g. an unknown sentinel word, or an unbalanced bracket in `Nodes`. The column is NULL; `raw.text_kv` keeps the value |
| `unknown_tres_type` | a `TRES` item whose type is outside the shape's unit rule; the row is written with `unit = 'unknown'` |
| `key_conflict` | `reservation` repeats within one file. The later object goes to `raw` only |
| `empty_collection` | severity warning: zero objects and the body is not the line `No reservations in the system`, and `# exit:` is 0. A body of exactly that line raises nothing: it is the normal empty case |

`No reservations in the system` is matched by the source module, not by the text reader, which
knows no source (`../implementation-plan.md` §2.2).

## 9. Example

One synthetic reservation, `maint`, in the layout of upstream C08 §4: a two-hour maintenance
reservation on three nodes, tied to the `cpu` partition, open to one account and to every user
but `bob`. The lines are the body exactly, including the three-space indents.

```json
{
  "input": {
    "source": "scontrol-reservation",
    "format": "text",
    "header": {"captured": "2027-01-15T08:00:00Z", "cluster": "demo"},
    "lines": [
      "ReservationName=maint StartTime=1800000000 EndTime=1800007200 Duration=02:00:00",
      "   Nodes=n[001-002],n004 NodeCnt=3 CoreCnt=48 Features=(null) PartitionName=cpu Flags=MAINT,SPEC_NODES",
      "   TRES=cpu=48",
      "   Users=alice,-bob Groups=(null) Accounts=acct_a Licenses=(null) State=ACTIVE BurstBuffer=(null)",
      "   MaxStartDelay=(null)"
    ]
  },
  "expect": {
    "core.scontrol_reservation": [
      {"object_no": 1, "cluster": "demo", "reservation": "maint",
       "start_at": "2027-01-15T08:00:00Z", "end_at": "2027-01-15T10:00:00Z",
       "duration_s": 7200, "duration_unlimited": false, "state": "ACTIVE",
       "nodes_printed": "n[001-002],n004", "node_count": 3, "core_count": 48,
       "tres_printed": "cpu=48", "features": null, "partition": "cpu",
       "allowed_partitions_printed": null, "licenses_printed": null, "burst_buffer": null,
       "flags": ["MAINT", "SPEC_NODES"], "max_start_delay_printed": null,
       "users_printed": "alice,-bob", "accounts_printed": "acct_a", "groups_printed": null,
       "qos_printed": null, "comment": null}
    ],
    "core.scontrol_reservation_node": [
      {"reservation": "maint", "ord": 0, "node_name": "n001"},
      {"reservation": "maint", "ord": 1, "node_name": "n002"},
      {"reservation": "maint", "ord": 2, "node_name": "n004"}
    ],
    "core.scontrol_reservation_tres": [
      {"reservation": "maint", "ord": 0, "tres_type": "cpu", "tres_name": null, "value": 48, "unit": "count", "printed": "cpu=48"}
    ],
    "core.scontrol_reservation_access": [
      {"reservation": "maint", "kind": "user", "ord": 0, "name": "alice", "negated": false},
      {"reservation": "maint", "kind": "user", "ord": 1, "name": "bob", "negated": true},
      {"reservation": "maint", "kind": "account", "ord": 0, "name": "acct_a", "negated": false}
    ]
  }
}
```

The runnable cases are in `tests/reference_data/scontrol-reservation/` (D-018); this block is
for the reader. The cases there also cover: the empty file (`No reservations in the system`:
no rows, no issue); an inactive reservation with `AllowedPartitions`, `QOS` and `Comment` set;
a `Nodes` value with a trailing space; and a `Flags` element carrying a value.

## 10. Invariants

- `reservation` is unique per file.
- `end_at` − `start_at` = `duration_s` seconds, where `duration_s` is not NULL. Slurm prints
  `Duration` from the two times, so this must hold on every object; the test records the
  fraction and requires 100 % *(example: measured in the consistency pass)*.
- `start_at` < `end_at`.
- `state` is `ACTIVE` or `INACTIVE`.
- The number of `scontrol_reservation_node` rows for a reservation equals `node_count`. The
  test records the fraction; it requires 100 % unless §12 finds a flag that breaks it.
- `scontrol_reservation_access` has rows for a (`reservation`, `kind`) exactly when the
  matching `_printed` column is not NULL; `negated` is true exactly for the names printed with
  a leading `-`.
- The shape invariants of `shapes/tres_table.md`, `shapes/node_list_table.md` and
  `shapes/name_list_table.md` hold.
- Every `partition` that is not NULL exists in the same bundle's `scontrol_partition`
  *(example: measured in the consistency pass)*.
- **Counts on the example:**
  - rows: 21;
  - `state`: `ACTIVE` 12, `INACTIVE` 9;
  - `flags` elements: `IGNORE_JOBS` 21, `SPEC_NODES` 21, `STATIC` 19, `MAINT` 1, `ALL_NODES` 1;
  - `partition` NULL: 2;
  - `users_printed` set: 1; `groups_printed` set: 1; `accounts_printed` set: 19;
  - `features`, `licenses_printed`, `allowed_partitions_printed`, `qos_printed`,
    `burst_buffer`, `max_start_delay_printed` and `comment`: NULL on all 21;
  - `duration_unlimited`: false on all 21;
  - `scontrol_reservation_tres`: 21 rows, all `cpu`;
  - `scontrol_reservation_access`: 27 rows: `user` 7, `group` 1, `account` 19;
  - `scontrol_reservation_node`: measured in the consistency pass (the hostlists are not
    expanded in the evidence file).

## 11. Checked on

Slurm 26.05.4 *(example)*. Text output has no data_parser version.

## 12. TO VERIFY

- **`Comment` placement.** Upstream C08 §4 expects it alone on its line but hasn't seen one. If
  Slurm ever printed other keys after it on the same line, the free-text rule would swallow them
  into `comment`, and `missing_field` would fire for those keys: that is the signal to look for.
  Settle by creating a reservation with a comment on the Docker test cluster, which mutates it
  and needs the user's approval (`../../../scripts/AGENTS.md` §7), or by finding one on a real
  cluster.
- **No `ALL` word.** The shape treats the reservation lists as having none
  (`shapes/name_list_table.md`, "Rules"): they print `(null)` when unrestricted, and a
  reservation must name at least one user, account or group *(example: no object prints
  `ALL`)*. Confirm against the Slurm source for `scontrol show reservation`; if `ALL` can
  appear, add the three `is_<kind>_all` columns (a minor change).
- **`MaxStartDelay` form.** Seconds as a bare integer, or `[D-]HH:MM:SS`? Never set in the
  example. When a value is seen, add `max_start_delay_s` with the matching parser (a minor
  change); `max_start_delay_printed` stays.
- **`QOS` form.** Likely a comma list with `-` negation, like `Users`. If so, add `kind='qos'`
  to `scontrol_reservation_access` (a minor change), with `qos_printed` as its paired column.
- **`AllowedPartitions` form.** Likely a comma list of partition names. If a site uses it, add a
  `scontrol_reservation_partition` child of the partition-list shape (a minor change).
- **`Licenses` form.** `name:count,…`, as in squeue. Settled together with
  `core.squeue_job.md` §12 (a license child table).
- **`Duration=UNLIMITED`.** Can Slurm print it? Every example value is a duration. If it never
  can, `duration_unlimited` is always false and may be dropped before 1.0 is frozen.
- **`Nodes` and `ALL_NODES`.** Does a reservation with the `ALL_NODES` flag print the full
  hostlist, and does its `NodeCnt` match the expansion? The `node_count` invariant above
  records the answer *(example: 1 reservation has the flag)*.
- **`Flags` elements with `=`.** `PURGE_COMP=00:05:00` is one flag with a value. Confirm that
  `name_list(TEXT)` keeps it as one element and that the text reader's token split does not
  cut it (the rule splits on spaces, then at the first `=` of each token, so `Flags=` keeps the
  rest of the token).

## 13. Changes

- **1.0:** first version.

## 14. Children

All three children use a shape (`shapes/`). Since M3-zero the `kind` → field map lives in the
shape calls of `sources/scontrol_reservation.py` (D-023); the table below is the reader's copy
and the departures. The row counts are from the evidence file where it gives them; the node
rows were measured in M3-zero.

| Child | Shape | `kind` → source field (parser) | Departs from the shape | Rows *(example)* |
|---|---|---|---|---|
| `core.scontrol_reservation_node` | node list | `Nodes`: one list, no `kind` (`hostlist()`) | none | equal to the sum of `node_count` (the invariant held on all 21) |
| `core.scontrol_reservation_tres` | TRES | `TRES`: one list, no `kind` (`tres_list`) | none; the unit rule's printed-string column applies | 21 |
| `core.scontrol_reservation_access` | name list, value column `name` | `user` Users, `account` Accounts, `group` Groups (`name_list(NAME, all_word=None, negation="-")`) | the lists have no `ALL` word, so the parent has no `is_<kind>_all` columns (the shape's rule for such sources; §12); `negated` is true for a `-name` entry *(example: none negated; 27 names)* | 27 |
