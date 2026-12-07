# Shape: partition list

One row per partition in a parent's comma-separated partition list. A pending job may list
several partitions *(example: 1,413 squeue rows, 643 sacct rows, 987 scontrol-job records)*;
a node belongs to several. The parent keeps `partition` (the one name when exactly one is
listed, NULL otherwise) and `partition_printed` (the list as printed), `../README.md` §5.

## Columns

After the leading columns (`README.md` here):

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `ord` | `BIGINT` | no | 0-based position in the printed list |
| `partition` | `VARCHAR` | no | one partition name (shared column, `../README.md` §4) |

**Key within a file:** the parent's key + `ord`. Also unique: the parent's key + `partition`.

## Rules

- Split on `,`. No sentinel is a partition name (`NAME` profile, D-015).
- One listed partition still gives one row, so the child is complete and downstream can always
  join through it.

## Example

A job whose `Partition` is `cpu,gpu`: parent `partition` NULL, `partition_printed` `cpu,gpu`,
and

| `ord` | `partition` |
|---|---|
| 0 | `cpu` |
| 1 | `gpu` |

## Invariants

- The key is unique per file.
- The parent's `partition` is NULL exactly when the child has more than one row for it.
- Every `partition` exists in the same bundle's `core.scontrol_partition` *(example: to be
  measured in Stage 2)*.

## In code

```python
squeue_job_partition = partition_list_table(parent=squeue_job, source="Partition")
```

## In the parent file

A partition-list child is one row of its parent's §14: the source field; the count on the
example bundle. Nothing else.
