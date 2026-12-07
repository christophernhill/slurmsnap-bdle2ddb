"""The SQL recipes of the handover document: worked queries that show the store's keys and views.

Each recipe is one query against the store, with the question it answers and one or two
sentences on what it shows about the schema. The recipes are mechanical: joins, views, units and
the catalog. They draw no conclusion about a cluster; that is downstream's work (AGENTS.md §2).

``store/store_contents_doc.py`` renders them into ``docs/STORE_CONTENTS.md``. Two tests keep them
true: every recipe runs on an empty migrated store (so every name exists), and every recipe
returns rows on the example store. A recipe takes no parameter. Where it needs one entity, a
``WITH`` clause picks one deterministically, and ``shows`` says how to replace it.

This module states no fact about the example bundle (AGENTS.md §3.1). The expected row counts
live in the integration test.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Recipe:
    """One worked query.

    Attributes:
        name: a short slug, for the test ids.
        title: the heading in the document.
        question: the question the query answers, one sentence.
        sql: the query. It runs as it is on any store at this schema version.
        shows: what the query shows about the schema, one or two sentences.
    """

    name: str
    title: str
    question: str
    sql: str
    shows: str


RECIPES: tuple[Recipe, ...] = (
    Recipe(
        "queue_now",
        "The queue now",
        "How many jobs are in each state in the newest squeue snapshot?",
        """\
SELECT state, count(*) AS jobs
FROM core.latest_squeue_job
GROUP BY state
ORDER BY jobs DESC""",
        "`core.latest_squeue_job` holds the rows of each cluster's newest usable squeue file, so "
        "no file has to be chosen by hand. `state` is the base word; squeue prints no flags.",
    ),
    Recipe(
        "pending_by_partition_and_reason",
        "Pending jobs by partition and reason",
        "How many jobs wait in each partition, and for which reason?",
        """\
SELECT p.partition, j.reason, count(*) AS jobs
FROM core.latest_squeue_job AS j
JOIN core.latest_squeue_job_partition AS p USING (file_id, job_ref)
WHERE j.state = 'PENDING'
GROUP BY p.partition, j.reason
ORDER BY jobs DESC, p.partition, j.reason""",
        "A pending job may list several partitions. Then `j.partition` is NULL and the child table "
        "`squeue_job_partition` has one row per listed partition, so the join counts the job once "
        "per partition. The join on `file_id` and `job_ref` is the child's key.",
    ),
    Recipe(
        "one_job_in_three_sources",
        "One job in three sources",
        "What do squeue, scontrol and sacct each say about the same running job?",
        """\
WITH one_job AS (
    SELECT job_ref
    FROM core.latest_squeue_job
    WHERE state = 'RUNNING' AND array_task_id IS NULL
    ORDER BY job_id
    LIMIT 1
)
SELECT 'squeue' AS source, q.file_id, q.captured_at, q.job_ref, q.state, q.partition
FROM core.latest_squeue_job AS q JOIN one_job USING (job_ref)
UNION ALL
SELECT 'scontrol-job', c.file_id, c.captured_at, c.job_ref, c.state, c.partition
FROM core.latest_scontrol_job AS c JOIN one_job USING (job_ref)
UNION ALL
SELECT 'sacct', s.file_id, s.captured_at, s.job_ref, s.state, s.partition
FROM core.sacct_job_dedup AS s JOIN one_job USING (job_ref)
ORDER BY captured_at""",
        "`job_ref` is the same printed identity in the three sources, so it is the join key for a "
        "job or an expanded array task. Each row carries its own file's `captured_at`: the three "
        "files were captured seconds apart, and the states can differ. Replace the `one_job` "
        "clause with your own `job_ref`.",
    ),
    Recipe(
        "array_tasks_and_collapsed_record",
        "An array: its pending tasks and its collapsed record",
        "How do the pending tasks of one array appear in squeue and in scontrol-job?",
        """\
WITH biggest AS (
    SELECT array_job_id
    FROM core.latest_squeue_job
    WHERE state = 'PENDING' AND array_task_id IS NOT NULL
    GROUP BY array_job_id
    ORDER BY count(*) DESC, array_job_id
    LIMIT 1
)
SELECT 'squeue task' AS row_kind, q.job_ref, q.array_task_id,
       NULL AS array_task_range, NULL AS array_task_throttle, q.state
FROM core.latest_squeue_job AS q JOIN biggest USING (array_job_id)
UNION ALL
SELECT 'scontrol-job record', c.job_ref, c.array_task_id,
       c.array_task_range, c.array_task_throttle, c.state
FROM core.latest_scontrol_job AS c JOIN biggest ON c.job_id = biggest.array_job_id
ORDER BY row_kind, array_task_id""",
        "squeue prints one row per pending task, `N_k`. scontrol-job keeps the tasks that have not "
        "started in one record whose `job_ref` is the array's id `N`, with the task expression in "
        "`array_task_range` and `array_task_throttle`. To find that record from a task row, join "
        "the task's `array_job_id` to `scontrol_job.job_id`, not `job_ref` to `job_ref`.",
    ),
    Recipe(
        "priority_factors_per_partition",
        "A job's priority factors, per partition",
        "Where does each pending job's priority come from, in each partition it listed?",
        """\
SELECT s.job_id, s.partition,
       s.priority AS sprio_priority, b.priority AS scontrol_priority,
       s.age_weighted, s.fair_share_weighted, s.job_size_weighted,
       s.partition_weighted, s.qos_weighted, s.assoc_weighted, s.site_weighted, s.nice
FROM core.latest_sprio_priority AS s
JOIN core.latest_scontrol_job_priority_by_partition AS b USING (job_id, partition)
ORDER BY s.priority DESC, s.job_id, s.partition""",
        "sprio has one row per eligible pending job per partition, keyed on (`job_id`, "
        "`partition`); it has no array task index, so it joins on `job_id`. The `_weighted` "
        "columns are the integers added up into `priority`; the `_normalized` columns are the "
        "same factors as fractions. scontrol-job's per-partition priority is the same number.",
    ),
    Recipe(
        "priority_weights",
        "The priority weights",
        "Which weights did the scheduler apply to the priority factors?",
        """\
SELECT key, value_printed, value_int
FROM core.latest_scontrol_config
WHERE section = 'main' AND key LIKE 'PriorityWeight%'
ORDER BY key""",
        "`core.scontrol_config` is in long form: one row per setting, keyed on (`section`, "
        "`key`), with the value as printed in `value_printed` and, for a few keys, one typed "
        "column filled. `PriorityWeightTRES` prints `(null)` when unset, so its `value_int` is "
        "NULL while `value_printed` keeps the word.",
    ),
    Recipe(
        "node_resources",
        "A node's configured and allocated resources",
        "How many CPUs, how much memory and how many GPUs does each node have, and how much of "
        "that is allocated?",
        """\
SELECT n.node_name, n.state, n.state_flags,
       n.cpu_count, n.cpu_alloc_count, n.real_memory_bytes, n.alloc_memory_bytes,
       cfg.value AS gpus_configured, alloc.value AS gpus_allocated
FROM core.latest_scontrol_node AS n
LEFT JOIN core.latest_scontrol_node_tres AS cfg
  ON cfg.file_id = n.file_id AND cfg.node_name = n.node_name
 AND cfg.kind = 'cfg' AND cfg.tres_type = 'gres' AND cfg.tres_name = 'gpu'
LEFT JOIN core.latest_scontrol_node_tres AS alloc
  ON alloc.file_id = n.file_id AND alloc.node_name = n.node_name
 AND alloc.kind = 'alloc' AND alloc.tres_type = 'gres' AND alloc.tres_name = 'gpu'
ORDER BY n.node_name""",
        "CPU and memory totals are columns on the node row; memory is in bytes. The TRES child "
        "`scontrol_node_tres` has one row per TRES item with `kind` `cfg` (configured) or `alloc` "
        "(allocated), a `tres_type`, a `tres_name` (`gpu`, or a model such as `gpu:a100`), a "
        "`value` and its `unit`. A node without GPUs has no `gres` rows, hence the LEFT JOINs.",
    ),
    Recipe(
        "nodes_per_partition_both_ways",
        "Nodes per partition, both ways",
        "Do the partitions' node lists and the nodes' partition lists agree?",
        """\
WITH from_partitions AS (
    SELECT partition, count(*) AS nodes_listed_by_partition
    FROM core.latest_scontrol_partition_node
    GROUP BY partition
), from_nodes AS (
    SELECT partition, count(*) AS nodes_naming_partition
    FROM core.latest_scontrol_node_partition
    GROUP BY partition
)
SELECT coalesce(p.partition, n.partition) AS partition,
       p.nodes_listed_by_partition, n.nodes_naming_partition
FROM from_partitions AS p
FULL JOIN from_nodes AS n USING (partition)
ORDER BY partition""",
        "Membership is stored from both sides: a partition's `Nodes` hostlist is expanded into "
        "`scontrol_partition_node`, one row per node, and a node's `Partitions` list into "
        "`scontrol_node_partition`, one row per partition. The two files were captured one second "
        "apart, so the counts should agree.",
    ),
    Recipe(
        "drained_nodes",
        "Drained nodes and their reasons",
        "Which nodes are drained, by whom, since when, and why?",
        """\
SELECT node_name, state, state_flags, reason, reason_user, reason_at, reason_printed
FROM core.latest_scontrol_node
WHERE list_contains(state_flags, 'DRAIN')
ORDER BY reason_at, node_name""",
        "A node state such as `MIXED+DRAIN` is split into the base word `state` and the list "
        "`state_flags`; `state_printed` keeps the whole. The `Reason` text is split into "
        "`reason`, `reason_user` and `reason_at`, and `reason_printed` keeps it as printed.",
    ),
    Recipe(
        "user_association_shares_and_limits",
        "A user's association, shares and limits",
        "Which association does a user run under, what are its shares and fair-share values, and "
        "which QOS with which limits may it use?",
        """\
WITH one_user AS (
    SELECT user_name
    FROM core.latest_squeue_job
    WHERE user_name IS NOT NULL
    GROUP BY user_name
    ORDER BY count(*) DESC, user_name
    LIMIT 1
)
SELECT a.account, a.user_name, a.partition, a.assoc_id, a.shares_raw, a.default_qos,
       a.max_submit_jobs, a.max_submit_jobs_unlimited,
       a.grp_submit_jobs, a.grp_submit_jobs_unlimited,
       s.fair_share, s.usage_effective, s.level_fair_share, s.level_fair_share_unlimited,
       q.qos AS allowed_qos, l.max_wall_s, l.max_wall_unlimited,
       l.max_jobs_per_user, l.max_jobs_per_user_unlimited
FROM core.latest_sacctmgr_assoc AS a
JOIN one_user USING (user_name)
LEFT JOIN core.latest_sshare_share AS s
  ON s.cluster = a.cluster AND s.assoc_id = a.assoc_id
LEFT JOIN core.latest_sacctmgr_assoc_qos AS q
  ON q.file_id = a.file_id AND q.assoc_id = a.assoc_id
LEFT JOIN core.latest_sacctmgr_qos AS l ON l.qos = q.qos
ORDER BY a.account, a.partition, q.ord""",
        "`assoc_id` joins an association to its sshare row. A limit is a number with a paired "
        "`_unlimited` column: NULL with `_unlimited` true means no limit, never a large number. "
        "The allowed QOS are a child table, one row per QOS in `ord` order, and each name joins "
        "`sacctmgr_qos` on `qos`. QOS are not per cluster, so that join needs no `cluster`.",
    ),
    Recipe(
        "steps_with_measured_memory",
        "Steps with their measured memory",
        "Which steps used the most memory, and where was the maximum measured?",
        """\
SELECT s.job_ref, s.step_name, s.state, s.elapsed_s,
       s.max_rss_bytes, s.max_rss_node, s.max_rss_task,
       u.value AS mem_from_tres_usage, u.unit, u.node_name AS usage_node, u.task_id AS usage_task
FROM core.sacct_step_dedup AS s
LEFT JOIN core.sacct_step_tres_usage AS u
  ON u.file_id = s.file_id AND u.job_ref = s.job_ref AND u.step_name = s.step_name
 AND u.direction = 'in' AND u.stat = 'max' AND u.tres_type = 'mem'
WHERE s.max_rss_bytes IS NOT NULL
ORDER BY s.max_rss_bytes DESC, s.job_ref, s.step_name
LIMIT 20""",
        "Usage lives on step rows, never on job rows. `core.sacct_step_dedup` keeps one row per "
        "step across overlapping sacct windows, keyed on (`cluster`, `job_ref`, `step_name`, "
        "`submit_at`). The `TRESUsage*` lists are the child `sacct_step_tres_usage`, one row per "
        "(`direction`, `stat`, TRES); its `mem` value equals `max_rss_bytes`.",
    ),
    Recipe(
        "reservations_and_their_nodes",
        "Reservations and their nodes",
        "Which reservations exist, when do they hold, and how many nodes do they take?",
        """\
SELECT r.reservation, r.state, r.start_at, r.end_at, r.duration_s, r.duration_unlimited,
       r.flags, r.node_count, count(n.node_name) AS nodes_in_child,
       r.partition, r.users_printed, r.accounts_printed
FROM core.latest_scontrol_reservation AS r
LEFT JOIN core.latest_scontrol_reservation_node AS n USING (file_id, reservation)
GROUP BY ALL
ORDER BY r.start_at, r.reservation""",
        "Times are `TIMESTAMP` columns in UTC and durations are seconds. `flags` is a `VARCHAR[]` "
        "of Slurm's flag words. The node list is expanded into a child table, so `node_count` "
        "and the child's row count agree. The access lists are kept as printed and also split "
        "into `scontrol_reservation_access`, with `negated` for a leading minus.",
    ),
    Recipe(
        "files_and_their_issues",
        "The files and their issues",
        "Which files does the store hold, are they usable, and what did the ingest flag?",
        """\
SELECT f.file_id, f.source, f.captured_at, f.cluster, f.ingest_status, f.exit_status,
       f.warning, f.item_count,
       count(i.issue_id) AS issues,
       list_sort(list(DISTINCT i.code) FILTER (WHERE i.code IS NOT NULL)) AS issue_codes
FROM meta.source_file AS f
LEFT JOIN meta.parse_issue AS i USING (file_id)
GROUP BY ALL
ORDER BY f.captured_at, f.file_id""",
        "`meta.source_file` is the file list and the trust record. A file is usable, and shown "
        "by the views, when `ingest_status` is `ok` or `partial` and `exit_status` is 0. "
        "`meta.parse_issue` holds every oddity the ingest met, with a code, a severity and what "
        "the tool did; an `error` makes the file `partial`.",
    ),
    Recipe(
        "catalog_at_run_time",
        "Reading the catalog at run time",
        "Which columns of a table carry a unit, and what does NULL mean in each?",
        """\
SELECT column_name, data_type, unit, null_means, paired_with, source_field, description
FROM meta.column_catalog
WHERE table_name = 'core.squeue_job' AND unit IS NOT NULL
ORDER BY column_no""",
        "`meta.column_catalog` describes every `core` column: its type, its unit, what NULL means, "
        "the column it is paired with, and the Slurm field it was read from. A tool can read it "
        "instead of hard-coding the schema. `meta.table_catalog` does the same for tables and "
        "views: grain, key, parent, shape.",
    ),
)
