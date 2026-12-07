-- version: 1.6
-- note: the latest_ view of every core table and the two sacct dedup views (M4)
--
-- Generated from the Table declarations by `python -m slurmsnap_ingest.store.ddl`.
-- Do not edit: change the declarations and generate the next migration instead.

CREATE VIEW core.latest_squeue_job AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_squeue_job', TRUE, 'squeue', 'one per job or array task, from each cluster''s newest usable file', ['job_ref', 'cluster'], NULL, 'core.squeue_job', NULL, 'The rows of core.squeue_job that belong to each cluster''s newest usable file of source squeue: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_squeue_job_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_squeue_job_partition', TRUE, 'squeue', 'one per listed partition, from each cluster''s newest usable file', ['job_ref', 'ord', 'cluster'], NULL, 'core.squeue_job_partition', NULL, 'The rows of core.squeue_job_partition that belong to each cluster''s newest usable file of source squeue: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_squeue_job_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_squeue_job_node', TRUE, 'squeue', 'one per node per kind, from each cluster''s newest usable file', ['job_ref', 'kind', 'ord', 'cluster'], NULL, 'core.squeue_job_node', NULL, 'The rows of core.squeue_job_node that belong to each cluster''s newest usable file of source squeue: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_squeue_job_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_squeue_job_tres', TRUE, 'squeue', 'one per TRES item per kind, from each cluster''s newest usable file', ['job_ref', 'kind', 'ord', 'cluster'], NULL, 'core.squeue_job_tres', NULL, 'The rows of core.squeue_job_tres that belong to each cluster''s newest usable file of source squeue: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_squeue_job_dependency AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'squeue'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.squeue_job_dependency AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_squeue_job_dependency', TRUE, 'squeue', 'one per dependency item, from each cluster''s newest usable file', ['job_ref', 'ord', 'cluster'], NULL, 'core.squeue_job_dependency', NULL, 'The rows of core.squeue_job_dependency that belong to each cluster''s newest usable file of source squeue: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sprio_priority AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sprio'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sprio_priority AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sprio_priority', TRUE, 'sprio', 'one per eligible pending job per partition, from each cluster''s newest usable file', ['job_id', 'partition', 'cluster'], NULL, 'core.sprio_priority', NULL, 'The rows of core.sprio_priority that belong to each cluster''s newest usable file of source sprio: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sshare_share AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sshare'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sshare_share AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sshare_share', TRUE, 'sshare', 'one per tree row, from each cluster''s newest usable file', ['record_no', 'cluster'], NULL, 'core.sshare_share', NULL, 'The rows of core.sshare_share that belong to each cluster''s newest usable file of source sshare: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sshare_share_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sshare'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sshare_share_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sshare_share_tres', TRUE, 'sshare', 'one per TRES item per kind, from each cluster''s newest usable file', ['record_no', 'kind', 'ord', 'cluster'], NULL, 'core.sshare_share_tres', NULL, 'The rows of core.sshare_share_tres that belong to each cluster''s newest usable file of source sshare: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_job AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_job AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_job', TRUE, 'sacct', 'one per job or array-task row, from each cluster''s newest usable file', ['job_ref', 'cluster'], NULL, 'core.sacct_job', NULL, 'The rows of core.sacct_job that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_job_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_job_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_job_partition', TRUE, 'sacct', 'one per listed partition, from each cluster''s newest usable file', ['job_ref', 'ord', 'cluster'], NULL, 'core.sacct_job_partition', NULL, 'The rows of core.sacct_job_partition that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_job_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_job_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_job_node', TRUE, 'sacct', 'one per node per kind, from each cluster''s newest usable file', ['job_ref', 'kind', 'ord', 'cluster'], NULL, 'core.sacct_job_node', NULL, 'The rows of core.sacct_job_node that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_job_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_job_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_job_tres', TRUE, 'sacct', 'one per TRES item per kind, from each cluster''s newest usable file', ['job_ref', 'kind', 'ord', 'cluster'], NULL, 'core.sacct_job_tres', NULL, 'The rows of core.sacct_job_tres that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_step AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_step AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_step', TRUE, 'sacct', 'one per step row, from each cluster''s newest usable file', ['job_ref', 'step_name', 'cluster'], NULL, 'core.sacct_step', NULL, 'The rows of core.sacct_step that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_step_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_step_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_step_node', TRUE, 'sacct', 'one per node, from each cluster''s newest usable file', ['job_ref', 'step_name', 'ord', 'cluster'], NULL, 'core.sacct_step_node', NULL, 'The rows of core.sacct_step_node that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_step_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_step_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_step_tres', TRUE, 'sacct', 'one per TRES item, from each cluster''s newest usable file', ['job_ref', 'step_name', 'ord', 'cluster'], NULL, 'core.sacct_step_tres', NULL, 'The rows of core.sacct_step_tres that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacct_step_tres_usage AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacct'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacct_step_tres_usage AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacct_step_tres_usage', TRUE, 'sacct', 'one per TRES per direction and statistic, from each cluster''s newest usable file', ['job_ref', 'step_name', 'direction', 'stat', 'ord', 'cluster'], NULL, 'core.sacct_step_tres_usage', NULL, 'The rows of core.sacct_step_tres_usage that belong to each cluster''s newest usable file of source sacct: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-node'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_node', TRUE, 'scontrol-node', 'one per node, from each cluster''s newest usable file', ['node_name', 'cluster'], NULL, 'core.scontrol_node', NULL, 'The rows of core.scontrol_node that belong to each cluster''s newest usable file of source scontrol-node: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_node_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-node'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_node_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_node_partition', TRUE, 'scontrol-node', 'one per listed partition, from each cluster''s newest usable file', ['node_name', 'ord', 'cluster'], NULL, 'core.scontrol_node_partition', NULL, 'The rows of core.scontrol_node_partition that belong to each cluster''s newest usable file of source scontrol-node: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_node_feature AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-node'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_node_feature AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_node_feature', TRUE, 'scontrol-node', 'one per name per kind, from each cluster''s newest usable file', ['node_name', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_node_feature', NULL, 'The rows of core.scontrol_node_feature that belong to each cluster''s newest usable file of source scontrol-node: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_node_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-node'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_node_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_node_tres', TRUE, 'scontrol-node', 'one per TRES item per kind, from each cluster''s newest usable file', ['node_name', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_node_tres', NULL, 'The rows of core.scontrol_node_tres that belong to each cluster''s newest usable file of source scontrol-node: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_node_gres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-node'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_node_gres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_node_gres', TRUE, 'scontrol-node', 'one per TRES item per kind, from each cluster''s newest usable file', ['node_name', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_node_gres', NULL, 'The rows of core.scontrol_node_gres that belong to each cluster''s newest usable file of source scontrol-node: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-partition'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_partition', TRUE, 'scontrol-partition', 'one per partition, from each cluster''s newest usable file', ['partition', 'cluster'], NULL, 'core.scontrol_partition', NULL, 'The rows of core.scontrol_partition that belong to each cluster''s newest usable file of source scontrol-partition: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_partition_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-partition'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_partition_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_partition_node', TRUE, 'scontrol-partition', 'one per node, from each cluster''s newest usable file', ['partition', 'ord', 'cluster'], NULL, 'core.scontrol_partition_node', NULL, 'The rows of core.scontrol_partition_node that belong to each cluster''s newest usable file of source scontrol-partition: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_partition_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-partition'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_partition_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_partition_tres', TRUE, 'scontrol-partition', 'one per TRES item per kind, from each cluster''s newest usable file', ['partition', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_partition_tres', NULL, 'The rows of core.scontrol_partition_tres that belong to each cluster''s newest usable file of source scontrol-partition: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_partition_access AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-partition'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_partition_access AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_partition_access', TRUE, 'scontrol-partition', 'one per name per kind, from each cluster''s newest usable file', ['partition', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_partition_access', NULL, 'The rows of core.scontrol_partition_access that belong to each cluster''s newest usable file of source scontrol-partition: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_reservation AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-reservation'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_reservation AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_reservation', TRUE, 'scontrol-reservation', 'one per reservation, from each cluster''s newest usable file', ['reservation', 'cluster'], NULL, 'core.scontrol_reservation', NULL, 'The rows of core.scontrol_reservation that belong to each cluster''s newest usable file of source scontrol-reservation: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_reservation_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-reservation'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_reservation_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_reservation_node', TRUE, 'scontrol-reservation', 'one per node, from each cluster''s newest usable file', ['reservation', 'ord', 'cluster'], NULL, 'core.scontrol_reservation_node', NULL, 'The rows of core.scontrol_reservation_node that belong to each cluster''s newest usable file of source scontrol-reservation: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_reservation_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-reservation'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_reservation_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_reservation_tres', TRUE, 'scontrol-reservation', 'one per TRES item, from each cluster''s newest usable file', ['reservation', 'ord', 'cluster'], NULL, 'core.scontrol_reservation_tres', NULL, 'The rows of core.scontrol_reservation_tres that belong to each cluster''s newest usable file of source scontrol-reservation: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_reservation_access AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-reservation'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_reservation_access AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_reservation_access', TRUE, 'scontrol-reservation', 'one per name per kind, from each cluster''s newest usable file', ['reservation', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_reservation_access', NULL, 'The rows of core.scontrol_reservation_access that belong to each cluster''s newest usable file of source scontrol-reservation: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_config AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-config'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_config AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_config', TRUE, 'scontrol-config', 'one per setting or status line, from each cluster''s newest usable file', ['section', 'key', 'cluster'], NULL, 'core.scontrol_config', NULL, 'The rows of core.scontrol_config that belong to each cluster''s newest usable file of source scontrol-config: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job', TRUE, 'scontrol-job', 'one per job record (pending tasks collapsed), from each cluster''s newest usable file', ['job_id', 'cluster'], NULL, 'core.scontrol_job', NULL, 'The rows of core.scontrol_job that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_partition', TRUE, 'scontrol-job', 'one per listed partition, from each cluster''s newest usable file', ['job_id', 'ord', 'cluster'], NULL, 'core.scontrol_job_partition', NULL, 'The rows of core.scontrol_job_partition that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_node AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_node AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_node', TRUE, 'scontrol-job', 'one per node per kind, from each cluster''s newest usable file', ['job_id', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_job_node', NULL, 'The rows of core.scontrol_job_node that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_tres AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_tres AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_tres', TRUE, 'scontrol-job', 'one per TRES item per kind, from each cluster''s newest usable file', ['job_id', 'kind', 'ord', 'cluster'], NULL, 'core.scontrol_job_tres', NULL, 'The rows of core.scontrol_job_tres that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_dependency AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_dependency AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_dependency', TRUE, 'scontrol-job', 'one per dependency item, from each cluster''s newest usable file', ['job_id', 'ord', 'cluster'], NULL, 'core.scontrol_job_dependency', NULL, 'The rows of core.scontrol_job_dependency that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_priority_by_partition AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_priority_by_partition AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_priority_by_partition', TRUE, 'scontrol-job', 'one per (job, partition) priority, from each cluster''s newest usable file', ['job_id', 'partition', 'cluster'], NULL, 'core.scontrol_job_priority_by_partition', NULL, 'The rows of core.scontrol_job_priority_by_partition that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_scontrol_job_allocation AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'scontrol-job'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.scontrol_job_allocation AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_scontrol_job_allocation', TRUE, 'scontrol-job', 'one per allocated node, from each cluster''s newest usable file', ['job_id', 'node_name', 'cluster'], NULL, 'core.scontrol_job_allocation', NULL, 'The rows of core.scontrol_job_allocation that belong to each cluster''s newest usable file of source scontrol-job: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_assoc AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-assoc'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_assoc AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_assoc', TRUE, 'sacctmgr-assoc', 'one per association, from each cluster''s newest usable file', ['assoc_id', 'cluster'], NULL, 'core.sacctmgr_assoc', NULL, 'The rows of core.sacctmgr_assoc that belong to each cluster''s newest usable file of source sacctmgr-assoc: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_assoc_qos AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-assoc'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_assoc_qos AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_assoc_qos', TRUE, 'sacctmgr-assoc', 'one per name, from each cluster''s newest usable file', ['assoc_id', 'ord', 'cluster'], NULL, 'core.sacctmgr_assoc_qos', NULL, 'The rows of core.sacctmgr_assoc_qos that belong to each cluster''s newest usable file of source sacctmgr-assoc: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_assoc_tres_limit AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-assoc'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_assoc_tres_limit AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_assoc_tres_limit', TRUE, 'sacctmgr-assoc', 'one per TRES item, from each cluster''s newest usable file', ['assoc_id', 'limit_name', 'ord', 'cluster'], NULL, 'core.sacctmgr_assoc_tres_limit', NULL, 'The rows of core.sacctmgr_assoc_tres_limit that belong to each cluster''s newest usable file of source sacctmgr-assoc: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_qos AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-qos'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_qos AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_qos', TRUE, 'sacctmgr-qos', 'one per QOS, from each cluster''s newest usable file', ['qos_id', 'cluster'], NULL, 'core.sacctmgr_qos', NULL, 'The rows of core.sacctmgr_qos that belong to each cluster''s newest usable file of source sacctmgr-qos: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_qos_preempt AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-qos'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_qos_preempt AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_qos_preempt', TRUE, 'sacctmgr-qos', 'one per name, from each cluster''s newest usable file', ['qos_id', 'ord', 'cluster'], NULL, 'core.sacctmgr_qos_preempt', NULL, 'The rows of core.sacctmgr_qos_preempt that belong to each cluster''s newest usable file of source sacctmgr-qos: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.latest_sacctmgr_qos_tres_limit AS
WITH chosen AS (
    SELECT file_id
    FROM (
        SELECT file_id,
               row_number() OVER (PARTITION BY cluster
                                  ORDER BY captured_at DESC, file_id DESC) AS newest
        FROM meta.source_file
        WHERE source = 'sacctmgr-qos'
          AND ingest_status IN ('ok', 'partial') AND exit_status = 0
    )
    WHERE newest = 1
)
SELECT t.*
FROM core.sacctmgr_qos_tres_limit AS t
JOIN chosen USING (file_id);
INSERT INTO meta.table_catalog VALUES ('core.latest_sacctmgr_qos_tres_limit', TRUE, 'sacctmgr-qos', 'one per TRES item, from each cluster''s newest usable file', ['qos_id', 'limit_name', 'ord', 'cluster'], NULL, 'core.sacctmgr_qos_tres_limit', NULL, 'The rows of core.sacctmgr_qos_tres_limit that belong to each cluster''s newest usable file of source sacctmgr-qos: ingest_status ok or partial, exit_status 0, the greatest captured_at, then the greatest file_id. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.sacct_job_dedup AS
WITH ranked AS (
    SELECT t.*,
           row_number() OVER (PARTITION BY t.cluster, t.job_ref, t.submit_at
                              ORDER BY t.captured_at DESC, t.file_id DESC) AS newest
    FROM core.sacct_job AS t
    JOIN meta.source_file AS f USING (file_id)
    WHERE f.ingest_status IN ('ok', 'partial') AND f.exit_status = 0
)
SELECT * EXCLUDE (newest)
FROM ranked
WHERE newest = 1;
INSERT INTO meta.table_catalog VALUES ('core.sacct_job_dedup', TRUE, 'sacct', 'one per job across overlapping sacct windows', ['cluster', 'job_ref', 'submit_at'], NULL, 'core.sacct_job', NULL, 'For each (cluster, job_ref, submit_at), the core.sacct_job row from the newest usable file that holds it (D-025). sacct windows overlap, so a job appears in several files; this view takes the newest row. Every column of the table, unchanged.', '0007_views');

CREATE VIEW core.sacct_step_dedup AS
WITH ranked AS (
    SELECT t.*,
           row_number() OVER (PARTITION BY t.cluster, t.job_ref, t.step_name, t.submit_at
                              ORDER BY t.captured_at DESC, t.file_id DESC) AS newest
    FROM core.sacct_step AS t
    JOIN meta.source_file AS f USING (file_id)
    WHERE f.ingest_status IN ('ok', 'partial') AND f.exit_status = 0
)
SELECT * EXCLUDE (newest)
FROM ranked
WHERE newest = 1;
INSERT INTO meta.table_catalog VALUES ('core.sacct_step_dedup', TRUE, 'sacct', 'one per step across overlapping sacct windows', ['cluster', 'job_ref', 'step_name', 'submit_at'], NULL, 'core.sacct_step', NULL, 'For each (cluster, job_ref, step_name, submit_at), the core.sacct_step row from the newest usable file that holds it (D-025). sacct windows overlap, so a step appears in several files; this view takes the newest row. Every column of the table, unchanged.', '0007_views');
