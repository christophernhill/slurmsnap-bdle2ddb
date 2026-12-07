# plans/tables/shapes/: the shared child-table shapes

Five child-table layouts recur across the `core` tables. Each is specified **once**, here, and
built in code by **one function** in `slurmsnap_ingest/columns.py`. Every child table that uses
a shape is **one row in its parent's §14 "Children" table** (`../README.md` §14), which says
only what differs: the source fields, the `kind` values, any departure, the count on the
example bundle. Decision D-023.

| Shape | File | Function in `columns.py` | Child tables that use it |
|---|---|---|---|
| TRES table | [tres_table.md](tres_table.md) | `tres_table(parent, lists)` | `squeue_job_tres`, `scontrol_job_tres`, `sacct_job_tres`, `sacct_step_tres`, `sshare_share_tres`, `scontrol_node_tres`, `scontrol_node_gres`, `scontrol_partition_tres`, `scontrol_reservation_tres`; the limit variant: `sacctmgr_assoc_tres_limit`, `sacctmgr_qos_tres_limit` |
| node list | [node_list_table.md](node_list_table.md) | `node_list_table(parent, lists)` | `squeue_job_node`, `scontrol_job_node`, `sacct_job_node`, `sacct_step_node`, `scontrol_partition_node`, `scontrol_reservation_node` |
| name list | [name_list_table.md](name_list_table.md) | `name_list_table(parent, value_column, lists)` | `scontrol_node_feature`, `scontrol_partition_access`, `scontrol_reservation_access`, `sacctmgr_assoc_qos`, `sacctmgr_qos_preempt` |
| partition list | [partition_list_table.md](partition_list_table.md) | `partition_list_table(parent, source)` | `squeue_job_partition`, `scontrol_job_partition`, `sacct_job_partition`, `scontrol_node_partition` |
| dependency list | [dependency_table.md](dependency_table.md) | `dependency_table(parent, source)` | `squeue_job_dependency`, `scontrol_job_dependency` |

Not shapes, because each occurs once and has its own columns: `sacct_step_tres_usage` (TRES
items by direction and statistic), `scontrol_job_allocation` (per-node allocation detail),
`scontrol_job_priority_by_partition`. Each has a full subsection, with its own column table,
in its parent's §14.

**Every shape starts with the same leading columns,** in this order (`../README.md` §6):
`file_id`, `captured_at`, `cluster`, the parent's position column (`record_no`, `object_no` or
`item_no`), then the parent's key columns. The shape files below list only what comes after.

**How a shape changes.** Edit the shape file and the function, once. A parent's §14 row never
restates a shape column. If a child table needs a column the shape lacks, either every table of
that shape gets it (edit the shape), or the table is not of that shape and gets a full
subsection of its own in the parent file.
