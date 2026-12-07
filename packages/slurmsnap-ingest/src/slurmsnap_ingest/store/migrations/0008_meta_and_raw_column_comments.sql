-- version: 1.7
-- note: a comment on every meta and raw column, so a client can read the meanings from the store
--
-- Written by hand. Migration 0001 commented the tables and three columns. The handover document
-- (docs/STORE_CONTENTS.md) reads these comments from duckdb_columns(), so every column of the
-- fixed meta and raw tables has one. The raw records tables (raw.squeue, raw.sprio, raw.sshare,
-- raw.sacct) are created by the writer from each file's header row and are described in prose.
-- The two UPDATEs correct a NULL phrase that migration 0004 copied with a stray comma.

COMMENT ON COLUMN meta.schema_version.major IS 'The major schema version after this migration. A different major means a different contract.';
COMMENT ON COLUMN meta.schema_version.minor IS 'The minor schema version after this migration. A minor change adds tables or columns.';
COMMENT ON COLUMN meta.schema_version.migration IS 'The migration file''s base name without .sql, for example 0001_meta_and_raw.';
COMMENT ON COLUMN meta.schema_version.applied_at IS 'When the migration was applied to this store, UTC.';
COMMENT ON COLUMN meta.schema_version.note IS 'One line on what the migration did. NULL when the migration says nothing.';

COMMENT ON COLUMN meta.ingest_run.run_id IS 'The run''s id; the key. Every file, issue and bundle link records the run that wrote it.';
COMMENT ON COLUMN meta.ingest_run.started_at IS 'When the store was opened for writing, UTC.';
COMMENT ON COLUMN meta.ingest_run.finished_at IS 'When the run ended, UTC. NULL while it runs, and left NULL when the process died.';
COMMENT ON COLUMN meta.ingest_run.tool_version IS 'The version of the slurmsnap-ingest package that ran.';
COMMENT ON COLUMN meta.ingest_run.subcommand IS 'The command that ran: ingest, check or rebuild.';
COMMENT ON COLUMN meta.ingest_run.arguments IS 'The command-line arguments after the subcommand, shell-quoted and joined by one space, so that the line can be pasted.';
COMMENT ON COLUMN meta.ingest_run.outcome IS 'running while the run is on; then ok, errors (a failed or unsupported file, or an error-severity issue) or aborted (an exception stopped the run). A row left at running means the process died.';

COMMENT ON COLUMN meta.bundle.bundle_id IS 'The bundle''s id; the key.';
COMMENT ON COLUMN meta.bundle.name IS 'The bundle''s name: the directory''s or archive''s base name without .tgz or .tar.gz, or the one file''s name without .txt.gz, unless --bundle-name gave another.';
COMMENT ON COLUMN meta.bundle.origin IS 'The directory, archive or file path as given on the command line.';
COMMENT ON COLUMN meta.bundle.first_captured_at IS 'The earliest captured_at of the bundle''s files, UTC. NULL while no file is linked.';
COMMENT ON COLUMN meta.bundle.last_captured_at IS 'The latest captured_at of the bundle''s files, UTC. NULL while no file is linked.';
COMMENT ON COLUMN meta.bundle.status IS 'ingesting while a run reads the bundle; then ok, or partial when one of its files is failed. Recomputed at the end of every run that touches the bundle.';

COMMENT ON COLUMN meta.bundle_file.bundle_id IS 'The bundle.';
COMMENT ON COLUMN meta.bundle_file.file_id IS 'The file. A file read again in a later run is linked once per bundle, not written again.';
COMMENT ON COLUMN meta.bundle_file.run_id IS 'The run that made the link.';

COMMENT ON COLUMN meta.source_file.file_id IS 'The file''s id; the key. Every core and raw row carries it.';
COMMENT ON COLUMN meta.source_file.run_id IS 'The run that wrote the row.';
COMMENT ON COLUMN meta.source_file.file_name IS 'The file''s base name, <source>-<stamp>.txt.gz.';
COMMENT ON COLUMN meta.source_file.origin IS 'Where the bytes were read: a directory path, <archive>!<member>, or a file path.';
COMMENT ON COLUMN meta.source_file.source IS 'The Slurm command the file holds, from the file name: squeue, sprio, sshare, sacct, scontrol-node, scontrol-partition, scontrol-reservation, scontrol-config, scontrol-job, sacctmgr-assoc or sacctmgr-qos.';
COMMENT ON COLUMN meta.source_file.stamp IS 'The time stamp in the file name, YYYYMMDDTHHMMSSZ. captured_at is authoritative; a difference is a stamp_mismatch issue.';
COMMENT ON COLUMN meta.source_file.captured_at IS 'When the command ran, UTC, from the file''s # captured: line. Every core row copies it. NULL only on a failed file whose header could not be read.';
COMMENT ON COLUMN meta.source_file.host IS 'The host the snapshot script ran on, from # host:.';
COMMENT ON COLUMN meta.source_file.slurm_version IS 'The Slurm version as printed in # slurm:, for example slurm 26.05.4.';
COMMENT ON COLUMN meta.source_file.command IS 'The command line that produced the body, verbatim, continuation lines joined by newlines. Never parsed or run.';
COMMENT ON COLUMN meta.source_file.format IS 'The body format from # format:: records, text or json. Another word makes the file unsupported.';
COMMENT ON COLUMN meta.source_file.data_parser IS 'For a JSON file, the document''s meta.plugin.data_parser, for example data_parser/v0.0.45. The JSON layout changes between versions. NULL otherwise.';
COMMENT ON COLUMN meta.source_file.exit_status IS 'The Slurm command''s exit status from # exit:. Non-zero gives a nonzero_exit issue and the views skip the file. NULL when the header had no # exit: line.';
COMMENT ON COLUMN meta.source_file.warning IS 'The # warning: line''s text when the snapshot script printed one, else NULL. The file is still used; the reader decides what to trust.';
COMMENT ON COLUMN meta.source_file.sha256 IS 'The SHA-256 of the compressed file, 64 lower-case hex characters; the file''s identity. The same bytes are never ingested twice.';
COMMENT ON COLUMN meta.source_file.compressed_bytes IS 'The file''s size as stored, in bytes.';
COMMENT ON COLUMN meta.source_file.decompressed_bytes IS 'The size of header and body together, in bytes.';

COMMENT ON COLUMN meta.header_line.file_id IS 'The file.';
COMMENT ON COLUMN meta.header_line.line_no IS 'The 1-based line number in the decompressed file. The header starts at line 1.';
COMMENT ON COLUMN meta.header_line.key IS 'The key of a # key: value line. NULL for a continuation line of # command:.';
COMMENT ON COLUMN meta.header_line.value IS 'The text after # key: . Empty for # command: and for an empty # cluster:. For a continuation line, the shell text without the # and the three spaces before it.';
COMMENT ON COLUMN meta.header_line.text IS 'The line exactly as written, without its newline.';

COMMENT ON COLUMN meta.source_field.file_id IS 'The file.';
COMMENT ON COLUMN meta.source_field.field_kind IS 'field for a name in a records file''s header row, text_key for a key of a text object or config setting, json_path for a leaf path of a JSON item.';
COMMENT ON COLUMN meta.source_field.name IS 'The field name, key or path exactly as Slurm printed it, for example cpus-per-task, %A, AllocNode:Sid or limits.max.tres.per.user[].';
COMMENT ON COLUMN meta.source_field.position IS '1-based: the field''s place in the header row, or the order of first appearance in the body for keys and paths.';
COMMENT ON COLUMN meta.source_field.title IS 'For sprio, the title of the format specifier from the # names: line, for example AGE for %A. NULL for every other source.';

COMMENT ON COLUMN meta.parse_issue.issue_id IS 'The issue''s id; the key.';
COMMENT ON COLUMN meta.parse_issue.run_id IS 'The run that raised the issue.';
COMMENT ON COLUMN meta.parse_issue.bundle_id IS 'The bundle being read. NULL when none was, as in a rebuild.';
COMMENT ON COLUMN meta.parse_issue.file_id IS 'The file concerned. NULL for ignored_file and tmp_file, whose file name is in detail.';
COMMENT ON COLUMN meta.parse_issue.position IS 'The line number for a bundle or header issue; otherwise the record, object or item number, as in raw. NULL for a whole-file issue.';
COMMENT ON COLUMN meta.parse_issue.field IS 'The field name, text key or JSON path concerned, when one is.';
COMMENT ON COLUMN meta.parse_issue.severity IS 'info, warning or error. An error makes the file partial.';
COMMENT ON COLUMN meta.parse_issue.code IS 'The issue code, one of the fixed set the tool documents.';
COMMENT ON COLUMN meta.parse_issue.detail IS 'What was seen, with the evidence: a count, a name, the shape of the offending value. It may quote input.';
COMMENT ON COLUMN meta.parse_issue.action IS 'What the tool did about it: set NULL, kept whole in raw, re-split, no core rows, and so on.';

COMMENT ON COLUMN meta.column_catalog.table_name IS 'The core table, schema-qualified: core.squeue_job.';
COMMENT ON COLUMN meta.column_catalog.column_name IS 'The column.';
COMMENT ON COLUMN meta.column_catalog.column_no IS 'The column''s 1-based position in the table. The provenance columns come first.';
COMMENT ON COLUMN meta.column_catalog.data_type IS 'The column''s type, as duckdb_columns() names it: BIGINT, DOUBLE, BOOLEAN, TIMESTAMP, VARCHAR or VARCHAR[].';
COMMENT ON COLUMN meta.column_catalog.is_nullable IS 'Whether the column may be NULL. Only provenance, position, key and shape columns are NOT NULL.';
COMMENT ON COLUMN meta.column_catalog.source_kind IS 'Where the value comes from: field (a records header name), text_key, json_path, provenance (copied from the file), position, or derived (computed from other columns or a list item).';
COMMENT ON COLUMN meta.column_catalog.source_field IS 'The header field, text key or JSON path the column reads, exactly as Slurm prints it. NULL for a provenance, position or derived column.';
COMMENT ON COLUMN meta.column_catalog.unit IS 'What the number counts: seconds, bytes, count, UTC for a time, watts, joules, fraction, factor, or row when each row carries its own unit column. NULL for names and words.';
COMMENT ON COLUMN meta.column_catalog.null_means IS 'What NULL means in this column: one or more fixed phrases joined with or, such as not set, unlimited, not applicable, unknown, no estimate, not in this file, placeholder, any, blanked.';
COMMENT ON COLUMN meta.column_catalog.description IS 'What the column holds, in one or two sentences.';
COMMENT ON COLUMN meta.column_catalog.is_multiline IS 'Whether the value may hold a raw newline, so a client must not assume one line.';
COMMENT ON COLUMN meta.column_catalog.is_optional IS 'Whether Slurm prints the source field only when it applies, so its absence is not a missing_field issue.';
COMMENT ON COLUMN meta.column_catalog.paired_with IS 'For an _unlimited or _printed column, the column or child table it belongs to. NULL otherwise.';
COMMENT ON COLUMN meta.column_catalog.enum_values IS 'The fixed set of values the column takes, for kind, direction, stat, limit_name and the like. NULL when the values are open.';
COMMENT ON COLUMN meta.column_catalog.migration IS 'The migration that added the column, and so its schema version.';

COMMENT ON COLUMN meta.table_catalog.table_name IS 'The core table or view, schema-qualified: core.squeue_job, core.latest_squeue_job.';
COMMENT ON COLUMN meta.table_catalog.is_view IS 'True for a view: latest_<table> or a dedup view. A view has the columns of its base table.';
COMMENT ON COLUMN meta.table_catalog.source IS 'The source whose files fill the table: squeue, scontrol-node, and so on. For a view, its base table''s source.';
COMMENT ON COLUMN meta.table_catalog.grain IS 'What one row is, in a few words.';
COMMENT ON COLUMN meta.table_catalog.key_columns IS 'The columns that are unique within one file, in order. With file_id they form the primary key. For a view, the columns unique in the view.';
COMMENT ON COLUMN meta.table_catalog.position_column IS 'The column that places a row in its file''s body: record_no, object_no or item_no. It traces back to raw. NULL for a view.';
COMMENT ON COLUMN meta.table_catalog.parent_table IS 'For a child table, its parent; for a view, its base table. NULL for a parent table.';
COMMENT ON COLUMN meta.table_catalog.shape IS 'For a child table built from a shared shape: tres, node_list, name_list, partition_list or dependency. NULL for a table whose columns are its own.';
COMMENT ON COLUMN meta.table_catalog.description IS 'What the table holds, in one or two sentences.';
COMMENT ON COLUMN meta.table_catalog.migration IS 'The migration that created the table or view.';

COMMENT ON COLUMN raw.text_line.file_id IS 'The file.';
COMMENT ON COLUMN raw.text_line.line_no IS 'The 1-based line number in the body.';
COMMENT ON COLUMN raw.text_line.line IS 'The line without its newline, otherwise untouched: trailing spaces kept, empty for a blank line.';

COMMENT ON COLUMN raw.text_kv.file_id IS 'The file.';
COMMENT ON COLUMN raw.text_kv.line_no IS 'The raw.text_line the pair was read from.';
COMMENT ON COLUMN raw.text_kv.ord IS 'The pair''s 0-based position on its line.';
COMMENT ON COLUMN raw.text_kv.object_no IS 'The 1-based object number in the body. Always 1 for a config file.';
COMMENT ON COLUMN raw.text_kv.object_kind IS 'The object''s start key: NodeName, PartitionName or ReservationName; config for a config file.';
COMMENT ON COLUMN raw.text_kv.object_name IS 'The start key''s value: the node, partition or reservation name. NULL for config.';
COMMENT ON COLUMN raw.text_kv.section IS 'For config only: main for the settings before any heading, else the heading line without its trailing colon. NULL for the other text sources.';
COMMENT ON COLUMN raw.text_kv.key IS 'The key as printed: AllocNode:Sid, CPUs/Task, PriorityWeightAge.';
COMMENT ON COLUMN raw.text_kv.value IS 'The value as printed, with trailing spaces stripped. Empty when the key had nothing after its =.';

COMMENT ON COLUMN raw.json_doc.file_id IS 'The file.';
COMMENT ON COLUMN raw.json_doc.collection IS 'The top-level key that held the items and was removed from document: jobs, associations or qos.';
COMMENT ON COLUMN raw.json_doc.document IS 'The top-level JSON object without the collection: meta, errors, warnings and any other key, as Slurm wrote them.';

COMMENT ON COLUMN raw.json_item.file_id IS 'The file.';
COMMENT ON COLUMN raw.json_item.item_no IS 'The 1-based position in the collection list.';
COMMENT ON COLUMN raw.json_item.collection IS 'The collection''s name, as raw.json_doc.collection; repeated so that a query on items needs no join.';
COMMENT ON COLUMN raw.json_item.item IS 'The item, whole, every path and every {set, infinite, number} wrapper as Slurm wrote it.';

COMMENT ON COLUMN raw.unsplittable_record.file_id IS 'The file.';
COMMENT ON COLUMN raw.unsplittable_record.record_no IS 'The first record number the stretch takes in the file''s sequence.';
COMMENT ON COLUMN raw.unsplittable_record.record_no_last IS 'The last record number the stretch takes. Equal to record_no for one cut-short record.';
COMMENT ON COLUMN raw.unsplittable_record.text IS 'The stretch exactly as the body holds it, separators and terminators included.';

-- Migration 0004 wrote this phrase with a comma; the phrase table in columns.py has no such phrase.
UPDATE meta.column_catalog
SET null_means = 'not set or unlimited'
WHERE column_name = 'time_limit_s'
  AND table_name IN ('core.sacct_job', 'core.sacct_step');
