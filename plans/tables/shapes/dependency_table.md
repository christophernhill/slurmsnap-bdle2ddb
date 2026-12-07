# Shape: dependency list

One row per item of a job's dependency expression: `afterok:1001(unfulfilled)`,
`aftercorr:1002_*(unfulfilled)`, `after:1001+10(unfulfilled)`, `singleton`. Items are joined
by `,` (all must be satisfied) or `?` (any one suffices); the joiner becomes
`is_dependency_any` on the parent, and the expression as printed is the parent's
`dependency_printed`. Added by D-012.

## Columns

After the leading columns (`README.md` here):

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `ord` | `BIGINT` | no | 0-based position in the expression |
| `dep_type` | `VARCHAR` | no | `after`, `afterany`, `afterburstbuffer`, `aftercorr`, `afternotok`, `afterok`, `singleton` |
| `target_job_ref` | `VARCHAR` | yes | the target as printed without state or delay: `1001`, `1002_3`, `1002_*`. NULL for `singleton` |
| `target_job_id` | `BIGINT` | yes | the target's numeric job id |
| `target_array_task_id` | `BIGINT` | yes | the target's task index, when one is given |
| `target_all_tasks` | `BOOLEAN` | no | true for `N_*`: every task of the array |
| `delay_s` | `BIGINT` | yes | the `+minutes` delay of `after`, in seconds |
| `dep_state` | `VARCHAR` | yes | the word in parentheses: `unfulfilled`, `fulfilled`, `failed`; NULL when none is printed |
| `printed` | `VARCHAR` | no | the item as printed |

**Key within a file:** the parent's key + `ord`.

## Rules

- The parser is `dependency()` (`../README.md` §11). Mixing `,` and `?` in one expression is an
  `unparsed_value` issue: no rows, the printed form kept.
- `(null)` and empty give no rows and leave `is_dependency_any` NULL.
- `target_job_ref` uses the job-identity rules of `../README.md` §5, through `job_ref()`.

## Example

A job whose `Dependency` is `afterok:1001(unfulfilled),after:1002+10(unfulfilled)`: parent
`is_dependency_any` false, and

| `ord` | `dep_type` | `target_job_ref` | `target_job_id` | `target_array_task_id` | `target_all_tasks` | `delay_s` | `dep_state` | `printed` |
|---|---|---|---|---|---|---|---|---|
| 0 | `afterok` | `1001` | 1001 | NULL | false | NULL | `unfulfilled` | `afterok:1001(unfulfilled)` |
| 1 | `after` | `1002` | 1002 | NULL | false | 600 | `unfulfilled` | `after:1002+10(unfulfilled)` |

## Invariants

- The key is unique per file.
- `target_job_ref` is NULL exactly when `dep_type = 'singleton'`.
- Joining the `printed` items with `,` or `?` (by `is_dependency_any`) reproduces the parent's
  `dependency_printed`.

## In code

```python
squeue_job_dependency = dependency_table(parent=squeue_job, source="Dependency")
scontrol_job_dependency = dependency_table(parent=scontrol_job, source="dependency")
```

## In the parent file

A dependency child is one row of its parent's §14: the source field or path; the count on the
example bundle. Nothing else.
