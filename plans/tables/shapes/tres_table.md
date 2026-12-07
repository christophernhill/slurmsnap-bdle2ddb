# Shape: TRES table

One row per TRES item (`cpu=2`, `mem=4G`, `gres/gpu:l40s=1`, or a JSON `{type, name, id,
count}`) of one parent row, from one source field. Decisions D-008 (one table per parent, a
unit on every row), D-003 (memory in bytes), D-010 (TRES-minutes stay TRES-minutes).

## Columns

After the leading columns (`README.md` here):

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `kind` | `VARCHAR` | no | which source field the item came from. The parent's §14 lists the values. The limit variant has `limit_name` here instead (below) |
| `ord` | `BIGINT` | no | 0-based position in the printed list or JSON list |
| `tres_type` | `VARCHAR` | no | `cpu`, `mem`, `node`, `billing`, `energy`, `vmem`, `pages`, `fs`, `gres`, `license`, `bb`, `ic` |
| `tres_name` | `VARCHAR` | yes | the part after `/`: `gpu`, `gpu:a100`, `disk`. NULL when there is none |
| `tres_id` | `BIGINT` | yes | Slurm's TRES id. JSON items only; NULL for printed strings |
| `value` | `DOUBLE` | yes | the amount, converted to `unit`. NULL when the printed value is not a number (sacct `…Node`/`…Task` text forms are kept in `printed`) |
| `unit` | `VARCHAR` | no | one of the unit words below |
| `printed` | `VARCHAR` | no | the item as printed (`mem=4G`), or `type[/name]=count` for a JSON item, count unconverted |

**Key within a file:** the parent's key + (`kind`, `ord`). Also unique: the parent's key +
(`kind`, `tres_type`, `tres_name`).

**The limit variant** (`…_tres_limit`, for the sacctmgr sources): `kind` is replaced by
`limit_name` (`VARCHAR`, Slurm's limit name: `GrpTRES`, `MaxTRESPerUser`, …), and a
`json_path` column (`VARCHAR`, the list the item came from) follows it. The path → limit-name
map has one home: `core.sacctmgr_qos.md` §14.1 until the code exists, then
`sources/sacctmgr_limits.py`.

## Units

The `unit` column holds one of:

| `unit` | Meaning |
|---|---|
| `count` | a number of things: CPUs, nodes, GPUs, licenses, pages, billing units |
| `bytes` | memory or disk, 1024-based (D-003) |
| `seconds` | time, e.g. the CPU time in sacct `TRESUsage*` `cpu` |
| `joules` | energy |
| `tres_minutes` | an accumulated TRES × minutes, as Slurm keeps it; for `mem`, MiB-minutes (D-010) |
| `weight` | a billing weight (partition `TRESBillingWeights`): per CPU, or per GiB for `mem` |
| `unknown` | not yet established; the parent's §14 has a TO VERIFY item |

**The unit rule.** A parent's §14 states the unit for each (`kind`, `tres_type`) a child can hold
only where it differs from these defaults, with evidence:

| `tres_type` | Printed strings (`mem=4G`, `cpu=2`) | JSON `{type, name, count}` | `minutes` kinds and limits |
|---|---|---|---|
| `mem`, `vmem` | `bytes`; a suffix converts, a bare number is MiB except in sacct usage (`size_bytes`) | `bytes`; the count is MiB (TO VERIFY in `core.sacctmgr_qos.md` §14.1) | `tres_minutes` |
| `cpu` | `count`; `seconds` in sacct `TRESUsage*` | `count` | `tres_minutes` |
| `node`, `billing`, `gres`, `license`, `pages`, `bb`, `ic` | `count` | `count` | `tres_minutes` |
| `energy` | `joules` | `joules` | `tres_minutes` |
| `fs` | `bytes` | `bytes` | `tres_minutes` |

A `tres_type` outside this table gets `unit = 'unknown'` and an `unknown_tres_type` issue.
*(example: 37 TRES types seen, 31 of them `gres/gpu…`; evidence file, "TRES types".)*

## Parsers

Three printed forms, three parsers (`../README.md` §11): `tres_list` for `type[/name]=value`
lists, `tres_spec` for request forms (`gres/gpu:l40s:1`, node `Gres`), `json_tres` for JSON
items. Each returns the same item record, so this one table shape fits all three.

## Example

A parent row whose `tres-alloc` is `cpu=2,mem=4G,node=1,billing=2,gres/gpu:l40s=1`:

| `kind` | `ord` | `tres_type` | `tres_name` | `tres_id` | `value` | `unit` | `printed` |
|---|---|---|---|---|---|---|---|
| `alloc` | 0 | `cpu` | NULL | NULL | 2 | `count` | `cpu=2` |
| `alloc` | 1 | `mem` | NULL | NULL | 4294967296 | `bytes` | `mem=4G` |
| `alloc` | 2 | `node` | NULL | NULL | 1 | `count` | `node=1` |
| `alloc` | 3 | `billing` | NULL | NULL | 2 | `count` | `billing=2` |
| `alloc` | 4 | `gres` | `gpu:l40s` | NULL | 1 | `count` | `gres/gpu:l40s=1` |

Runnable cases: `tests/reference_data/<source>/`.

## Invariants

- The key is unique per file; so is the parent's key + (`kind`, `tres_type`, `tres_name`).
- `value` ≥ 0 where not NULL.
- `unit = 'bytes'` exactly when `tres_type IN ('mem', 'vmem', 'fs')` and the kind is not a
  `minutes` kind.
- Within one JSON file, each (`tres_type`, `tres_name`) has one `tres_id`.
- The parent's `<kind>_printed` paired column equals the `printed` items joined by `,`, for
  printed-string kinds.

## In code

```python
squeue_job_tres = tres_table(
    parent=squeue_job,
    lists={
        "alloc": ("tres-alloc", tres_list),
        "per_task": ("tres-per-task", tres_list),
        "per_job": ("tres-per-job", tres_spec),
        "per_socket": ("tres-per-socket", tres_spec),
        "cpus_per_tres": ("cpus-per-tres", tres_spec),
        "mem_per_tres": ("mem-per-tres", tres_spec),
    },
)
```

`tres_table` builds the `Table`: the leading columns from the parent, the columns above, the
key, the grain text, the catalog descriptions. The `lists` dictionary is the one home of the
`kind` values and their source fields; the parent's §14 row says the same thing.

## In the parent file

A `…_tres` child is one row of its parent's §14: the `kind` → source field map, with the parser;
any unit that departs from the rule, with evidence; the counts on the example bundle; TO VERIFY
items. Nothing else.
