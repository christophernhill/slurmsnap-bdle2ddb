# Shape: node list

One row per node name of one parent row, expanded from a hostlist (`n[001-003],m4`). Zero
padding is kept: `n[001-002]` → `n001`, `n002`. The parent keeps the hostlist as printed in a
`<kind>_nodes_printed` paired column (or `nodes_printed` when there is one list).

## Columns

After the leading columns (`README.md` here):

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `kind` | `VARCHAR` | no | which source field the list came from; present only when the parent has several node lists. The parent's §14 lists the values |
| `ord` | `BIGINT` | no | 0-based position in the expanded list |
| `node_name` | `VARCHAR` | no | one node name (shared column, `../README.md` §4) |

**Key within a file:** the parent's key + (`kind`, `ord`), or + `ord` without `kind`. Also
unique: the parent's key + (`kind`, `node_name`).

## Rules

- The parser is `hostlist()` (`../README.md` §11). An unbalanced bracket is an `unparsed_value`
  issue: no rows, the printed form kept on the parent.
- An empty or sentinel value gives no rows.
- Order is the hostlist's own expansion order, not sorted.

## Example

A parent whose `NodeList` is `n[001-002],n004`:

| `kind` | `ord` | `node_name` |
|---|---|---|
| `alloc` | 0 | `n001` |
| `alloc` | 1 | `n002` |
| `alloc` | 2 | `n004` |

## Invariants

- The key is unique per file.
- Re-compressing the `node_name`s of one (parent, `kind`) gives a hostlist that expands to the
  same names (the property test on `hostlist()`).
- A `node_name` that exists in the same bundle's `core.scontrol_node` is the common case; the
  test records the fraction, it does not require 100 %, because jobs can reference nodes that
  were removed.

## In code

```python
squeue_job_node = node_list_table(
    parent=squeue_job,
    lists={"alloc": "NodeList", "req": "ReqNodes", "exc": "ExcNodes", "sched": "SchedNodes"},
)
scontrol_reservation_node = node_list_table(parent=scontrol_reservation, lists={None: "Nodes"})
```

A single list with the key `None` builds the table without a `kind` column.

## In the parent file

A `…_node` child is one row of its parent's §14: the `kind` → source field map (or the one
source field); the count on the example bundle. Nothing else.
