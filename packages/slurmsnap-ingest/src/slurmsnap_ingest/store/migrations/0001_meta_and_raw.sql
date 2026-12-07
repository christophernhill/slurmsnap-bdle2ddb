-- version: 1.0
-- note: the meta schema, the fixed raw tables, and the id sequences
--
-- The first migration: the three schemas, every meta table (plans/tables/meta.md), the raw
-- tables whose columns are fixed (plans/tables/raw.md), and the sequences that number runs,
-- bundles, files and issues. The raw.<source> records tables are not here: the writer creates
-- each from the first file's header row and widens it as fields appear (implementation-plan.md
-- §8.4). Times are TIMESTAMP holding UTC (D-016). The runner inserts this migration's
-- meta.schema_version row from the two header lines above.

CREATE SCHEMA meta;
CREATE SCHEMA raw;
CREATE SCHEMA core;

CREATE SEQUENCE meta.seq_run_id;
CREATE SEQUENCE meta.seq_bundle_id;
CREATE SEQUENCE meta.seq_file_id;
CREATE SEQUENCE meta.seq_issue_id;

CREATE TABLE meta.schema_version (
    major      BIGINT    NOT NULL,
    minor      BIGINT    NOT NULL,
    migration  VARCHAR   NOT NULL UNIQUE,
    applied_at TIMESTAMP NOT NULL,
    note       VARCHAR,
    PRIMARY KEY (major, minor)
);
COMMENT ON TABLE meta.schema_version IS 'One row per migration applied to this store; the greatest (major, minor) is the store''s schema version.';

CREATE TABLE meta.ingest_run (
    run_id       BIGINT    NOT NULL PRIMARY KEY,
    started_at   TIMESTAMP NOT NULL,
    finished_at  TIMESTAMP,
    tool_version VARCHAR   NOT NULL,
    subcommand   VARCHAR   NOT NULL,
    arguments    VARCHAR   NOT NULL,
    outcome      VARCHAR   NOT NULL
);
COMMENT ON TABLE meta.ingest_run IS 'One row per run of the tool that opened the store for writing: when, which code, with what arguments, how it ended (running, ok, errors, aborted).';

CREATE TABLE meta.bundle (
    bundle_id         BIGINT  NOT NULL PRIMARY KEY,
    name              VARCHAR NOT NULL,
    origin            VARCHAR NOT NULL,
    first_captured_at TIMESTAMP,
    last_captured_at  TIMESTAMP,
    status            VARCHAR NOT NULL,
    UNIQUE (name, origin)
);
COMMENT ON TABLE meta.bundle IS 'One row per bundle read: a named group of snapshot files from one directory, archive or file; status ingesting, ok or partial.';

CREATE TABLE meta.bundle_file (
    bundle_id BIGINT NOT NULL,
    file_id   BIGINT NOT NULL,
    run_id    BIGINT NOT NULL,
    PRIMARY KEY (bundle_id, file_id)
);
COMMENT ON TABLE meta.bundle_file IS 'The link between a bundle and a file; a file first written by one bundle is only linked by later ones.';

CREATE TABLE meta.source_file (
    file_id            BIGINT    NOT NULL PRIMARY KEY,
    run_id             BIGINT    NOT NULL,
    file_name          VARCHAR   NOT NULL,
    origin             VARCHAR   NOT NULL,
    source             VARCHAR   NOT NULL,
    stamp              VARCHAR   NOT NULL,
    captured_at        TIMESTAMP,
    host               VARCHAR,
    cluster            VARCHAR,
    slurm_version      VARCHAR,
    command            VARCHAR,
    format             VARCHAR,
    data_parser        VARCHAR,
    exit_status        BIGINT,
    warning            VARCHAR,
    sha256             VARCHAR   NOT NULL UNIQUE,
    compressed_bytes   BIGINT    NOT NULL,
    decompressed_bytes BIGINT    NOT NULL,
    item_count         BIGINT,
    ingest_status      VARCHAR   NOT NULL
);
COMMENT ON TABLE meta.source_file IS 'One row per snapshot file read, identified by the SHA-256 of its compressed bytes; the join target of every core and raw row''s file_id.';
COMMENT ON COLUMN meta.source_file.cluster IS 'The cluster after the fallback rule (implementation-plan.md §8.5); the printed # cluster: line is in header_line.';
COMMENT ON COLUMN meta.source_file.item_count IS 'Records, objects (1 for config) or items the body reader produced; NULL when no body was read.';
COMMENT ON COLUMN meta.source_file.ingest_status IS 'ok, partial (error issues), unsupported (unknown # format:) or failed (rolled back, ingest_failed). The header columns are NULL only on a failed file whose header could not be read.';

CREATE TABLE meta.header_line (
    file_id BIGINT  NOT NULL,
    line_no BIGINT  NOT NULL,
    key     VARCHAR,
    value   VARCHAR NOT NULL,
    text    VARCHAR NOT NULL,
    PRIMARY KEY (file_id, line_no)
);
COMMENT ON TABLE meta.header_line IS 'Every header line of a file, exactly and in order; key is NULL for the continuation lines of # command:.';

CREATE TABLE meta.source_field (
    file_id    BIGINT  NOT NULL,
    field_kind VARCHAR NOT NULL,
    name       VARCHAR NOT NULL,
    position   BIGINT  NOT NULL,
    title      VARCHAR,
    PRIMARY KEY (file_id, field_kind, name)
);
COMMENT ON TABLE meta.source_field IS 'The fields (records header row), text keys or JSON leaf paths each file had, with their positions; title is sprio''s # names: title.';

CREATE TABLE meta.parse_issue (
    issue_id  BIGINT  NOT NULL PRIMARY KEY,
    run_id    BIGINT  NOT NULL,
    bundle_id BIGINT,
    file_id   BIGINT,
    position  BIGINT,
    field     VARCHAR,
    severity  VARCHAR NOT NULL,
    code      VARCHAR NOT NULL,
    detail    VARCHAR NOT NULL,
    action    VARCHAR NOT NULL
);
COMMENT ON TABLE meta.parse_issue IS 'Everything odd the tool met, one row each, with the code of slurmsnap_ingest.issues; file_id is NULL for ignored_file and tmp_file.';

CREATE TABLE meta.column_catalog (
    table_name   VARCHAR NOT NULL,
    column_name  VARCHAR NOT NULL,
    column_no    BIGINT  NOT NULL,
    data_type    VARCHAR NOT NULL,
    is_nullable  BOOLEAN NOT NULL,
    source_kind  VARCHAR NOT NULL,
    source_field VARCHAR,
    unit         VARCHAR,
    null_means   VARCHAR,
    description  VARCHAR NOT NULL,
    is_multiline BOOLEAN NOT NULL,
    is_optional  BOOLEAN NOT NULL,
    paired_with  VARCHAR,
    enum_values  VARCHAR[],
    migration    VARCHAR NOT NULL,
    PRIMARY KEY (table_name, column_name),
    UNIQUE (table_name, column_no)
);
COMMENT ON TABLE meta.column_catalog IS 'One row per core column, generated from the Column declarations: source field, unit, what NULL means, description, the migration that added it.';

CREATE TABLE meta.table_catalog (
    table_name      VARCHAR   NOT NULL PRIMARY KEY,
    is_view         BOOLEAN   NOT NULL,
    source          VARCHAR,
    grain           VARCHAR   NOT NULL,
    key_columns     VARCHAR[] NOT NULL,
    position_column VARCHAR,
    parent_table    VARCHAR,
    shape           VARCHAR,
    description     VARCHAR   NOT NULL,
    migration       VARCHAR   NOT NULL
);
COMMENT ON TABLE meta.table_catalog IS 'One row per core table or view: grain, key, parent, source, shape, and the migration that created it.';

CREATE TABLE raw.text_line (
    file_id BIGINT  NOT NULL,
    line_no BIGINT  NOT NULL,
    line    VARCHAR NOT NULL,
    PRIMARY KEY (file_id, line_no)
);
COMMENT ON TABLE raw.text_line IS 'Every line of a text body exactly, without its newline; the lossless form of the scontrol text sources.';

CREATE TABLE raw.text_kv (
    file_id     BIGINT  NOT NULL,
    line_no     BIGINT  NOT NULL,
    ord         BIGINT  NOT NULL,
    object_no   BIGINT  NOT NULL,
    object_kind VARCHAR NOT NULL,
    object_name VARCHAR,
    section     VARCHAR,
    key         VARCHAR NOT NULL,
    value       VARCHAR NOT NULL,
    PRIMARY KEY (file_id, line_no, ord)
);
COMMENT ON TABLE raw.text_kv IS 'The Key=Value pairs of a text body by the text parse rule; object_kind is config and section is set for the config source.';

CREATE TABLE raw.json_doc (
    file_id    BIGINT  NOT NULL PRIMARY KEY,
    collection VARCHAR NOT NULL,
    document   JSON    NOT NULL
);
COMMENT ON TABLE raw.json_doc IS 'A json body''s top-level object with the collection removed: meta, errors, warnings and the scalars.';

CREATE TABLE raw.json_item (
    file_id    BIGINT  NOT NULL,
    item_no    BIGINT  NOT NULL,
    collection VARCHAR NOT NULL,
    item       JSON    NOT NULL,
    PRIMARY KEY (file_id, item_no)
);
COMMENT ON TABLE raw.json_item IS 'Every item of a json body''s collection, whole (D-005).';

CREATE TABLE raw.unsplittable_record (
    file_id        BIGINT  NOT NULL,
    record_no      BIGINT  NOT NULL,
    record_no_last BIGINT  NOT NULL,
    text           VARCHAR NOT NULL,
    PRIMARY KEY (file_id, record_no)
);
COMMENT ON TABLE raw.unsplittable_record IS 'A stretch of a records body that could not be split into whole records, kept exactly; it takes record numbers record_no to record_no_last.';
