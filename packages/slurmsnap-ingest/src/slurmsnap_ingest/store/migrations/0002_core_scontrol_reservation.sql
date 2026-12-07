-- version: 1.1
-- note: core.scontrol_reservation and its node, TRES and access children (M3-zero)
--
-- Generated from the Table declarations by `python -m slurmsnap_ingest.store.ddl`.
-- Do not edit: change the declarations and generate the next migration instead.

CREATE TABLE core.scontrol_reservation (
    "file_id" BIGINT NOT NULL,
    "captured_at" TIMESTAMP NOT NULL,
    "cluster" VARCHAR,
    "object_no" BIGINT NOT NULL,
    "reservation" VARCHAR NOT NULL,
    "start_at" TIMESTAMP NOT NULL,
    "end_at" TIMESTAMP NOT NULL,
    "duration_s" BIGINT,
    "duration_unlimited" BOOLEAN,
    "state" VARCHAR NOT NULL,
    "nodes_printed" VARCHAR,
    "node_count" BIGINT NOT NULL,
    "core_count" BIGINT NOT NULL,
    "tres_printed" VARCHAR,
    "features" VARCHAR,
    "partition" VARCHAR,
    "allowed_partitions_printed" VARCHAR,
    "licenses_printed" VARCHAR,
    "burst_buffer" VARCHAR,
    "flags" VARCHAR[],
    "max_start_delay_printed" VARCHAR,
    "users_printed" VARCHAR,
    "accounts_printed" VARCHAR,
    "groups_printed" VARCHAR,
    "qos_printed" VARCHAR,
    "comment" VARCHAR,
    PRIMARY KEY ("file_id", "reservation")
);
INSERT INTO meta.table_catalog VALUES ('core.scontrol_reservation', FALSE, 'scontrol-reservation', 'one per reservation', ['reservation'], 'object_no', NULL, NULL, 'One row per reservation the controller knew at capture time: when it holds, which nodes and TRES it holds, who may use it, and whether it is active.', '0002_core_scontrol_reservation');
INSERT INTO meta.column_catalog VALUES
    ('core.scontrol_reservation', 'file_id', 1, 'BIGINT', FALSE, 'provenance', NULL, NULL, NULL, 'The snapshot file (meta.source_file).', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'captured_at', 2, 'TIMESTAMP', FALSE, 'provenance', NULL, 'UTC', NULL, 'The file''s capture time, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'cluster', 3, 'VARCHAR', TRUE, 'provenance', NULL, NULL, 'not set', 'The file''s cluster, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'object_no', 4, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '1-based object number in the body. It traces back to raw.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'reservation', 5, 'VARCHAR', FALSE, 'text_key', 'ReservationName', NULL, NULL, 'The reservation''s name; the key.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'start_at', 6, 'TIMESTAMP', FALSE, 'text_key', 'StartTime', 'UTC', NULL, 'When the reservation starts.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'end_at', 7, 'TIMESTAMP', FALSE, 'text_key', 'EndTime', 'UTC', NULL, 'When the reservation ends.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'duration_s', 8, 'BIGINT', TRUE, 'text_key', 'Duration', 'seconds', 'unlimited', 'The reservation''s length.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'duration_unlimited', 9, 'BOOLEAN', TRUE, 'derived', NULL, NULL, NULL, 'True when Duration printed UNLIMITED.', FALSE, FALSE, 'duration_s', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'state', 10, 'VARCHAR', FALSE, 'text_key', 'State', NULL, NULL, 'ACTIVE or INACTIVE, as printed.', FALSE, FALSE, NULL, ['ACTIVE', 'INACTIVE'], '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'nodes_printed', 11, 'VARCHAR', TRUE, 'text_key', 'Nodes', NULL, 'not set', 'The hostlist as printed; expanded in the node child.', FALSE, FALSE, 'core.scontrol_reservation_node', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'node_count', 12, 'BIGINT', FALSE, 'text_key', 'NodeCnt', 'count', NULL, 'The number of nodes.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'core_count', 13, 'BIGINT', FALSE, 'text_key', 'CoreCnt', 'count', NULL, 'The number of cores.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'tres_printed', 14, 'VARCHAR', TRUE, 'text_key', 'TRES', NULL, 'not set', 'The TRES list as printed; items in the TRES child.', FALSE, FALSE, 'core.scontrol_reservation_tres', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'features', 15, 'VARCHAR', TRUE, 'text_key', 'Features', NULL, 'not set', 'A constraint expression, kept whole.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'partition', 16, 'VARCHAR', TRUE, 'text_key', 'PartitionName', NULL, 'not set', 'The one partition the reservation is tied to.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'allowed_partitions_printed', 17, 'VARCHAR', TRUE, 'text_key', 'AllowedPartitions', NULL, 'not set', 'Kept whole; its form is to verify.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'licenses_printed', 18, 'VARCHAR', TRUE, 'text_key', 'Licenses', NULL, 'not set', 'name:count,... kept whole.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'burst_buffer', 19, 'VARCHAR', TRUE, 'text_key', 'BurstBuffer', NULL, 'not set', 'The burst buffer spec, as printed.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'flags', 20, 'VARCHAR[]', TRUE, 'text_key', 'Flags', NULL, 'not set', 'The flag words, in printed order.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'max_start_delay_printed', 21, 'VARCHAR', TRUE, 'text_key', 'MaxStartDelay', NULL, 'not set', 'Kept as printed until its form is known.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'users_printed', 22, 'VARCHAR', TRUE, 'text_key', 'Users', NULL, 'not set', 'The user list as printed; names in the access child.', FALSE, FALSE, 'core.scontrol_reservation_access', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'accounts_printed', 23, 'VARCHAR', TRUE, 'text_key', 'Accounts', NULL, 'not set', 'The account list as printed; names in the access child.', FALSE, FALSE, 'core.scontrol_reservation_access', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'groups_printed', 24, 'VARCHAR', TRUE, 'text_key', 'Groups', NULL, 'not set', 'The group list as printed; names in the access child.', FALSE, FALSE, 'core.scontrol_reservation_access', NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'qos_printed', 25, 'VARCHAR', TRUE, 'text_key', 'QOS', NULL, 'not set', 'Kept whole; probably a list, its form is to verify.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation', 'comment', 26, 'VARCHAR', TRUE, 'text_key', 'Comment', NULL, 'not set or not in this file', 'The free-text comment.', FALSE, TRUE, NULL, NULL, '0002_core_scontrol_reservation');

CREATE TABLE core.scontrol_reservation_node (
    "file_id" BIGINT NOT NULL,
    "captured_at" TIMESTAMP NOT NULL,
    "cluster" VARCHAR,
    "object_no" BIGINT NOT NULL,
    "reservation" VARCHAR NOT NULL,
    "ord" BIGINT NOT NULL,
    "node_name" VARCHAR NOT NULL,
    PRIMARY KEY ("file_id", "reservation", "ord")
);
INSERT INTO meta.table_catalog VALUES ('core.scontrol_reservation_node', FALSE, 'scontrol-reservation', 'one per node', ['reservation', 'ord'], 'object_no', 'core.scontrol_reservation', 'node_list', 'One row per node of a core.scontrol_reservation row''s hostlist.', '0002_core_scontrol_reservation');
INSERT INTO meta.column_catalog VALUES
    ('core.scontrol_reservation_node', 'file_id', 1, 'BIGINT', FALSE, 'provenance', NULL, NULL, NULL, 'The snapshot file (meta.source_file).', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'captured_at', 2, 'TIMESTAMP', FALSE, 'provenance', NULL, 'UTC', NULL, 'The file''s capture time, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'cluster', 3, 'VARCHAR', TRUE, 'provenance', NULL, NULL, 'not set', 'The file''s cluster, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'object_no', 4, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '1-based object number in the body. It traces back to raw.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'reservation', 5, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'The parent''s key: The reservation''s name; the key.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'ord', 6, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '0-based position in the printed list.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_node', 'node_name', 7, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'One node name, expanded from the hostlist.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation');

CREATE TABLE core.scontrol_reservation_tres (
    "file_id" BIGINT NOT NULL,
    "captured_at" TIMESTAMP NOT NULL,
    "cluster" VARCHAR,
    "object_no" BIGINT NOT NULL,
    "reservation" VARCHAR NOT NULL,
    "ord" BIGINT NOT NULL,
    "tres_type" VARCHAR NOT NULL,
    "tres_name" VARCHAR,
    "tres_id" BIGINT,
    "value" DOUBLE,
    "unit" VARCHAR NOT NULL,
    "printed" VARCHAR NOT NULL,
    PRIMARY KEY ("file_id", "reservation", "ord")
);
INSERT INTO meta.table_catalog VALUES ('core.scontrol_reservation_tres', FALSE, 'scontrol-reservation', 'one per TRES item', ['reservation', 'ord'], 'object_no', 'core.scontrol_reservation', 'tres', 'One row per TRES item of a core.scontrol_reservation row (D-008).', '0002_core_scontrol_reservation');
INSERT INTO meta.column_catalog VALUES
    ('core.scontrol_reservation_tres', 'file_id', 1, 'BIGINT', FALSE, 'provenance', NULL, NULL, NULL, 'The snapshot file (meta.source_file).', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'captured_at', 2, 'TIMESTAMP', FALSE, 'provenance', NULL, 'UTC', NULL, 'The file''s capture time, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'cluster', 3, 'VARCHAR', TRUE, 'provenance', NULL, NULL, 'not set', 'The file''s cluster, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'object_no', 4, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '1-based object number in the body. It traces back to raw.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'reservation', 5, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'The parent''s key: The reservation''s name; the key.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'ord', 6, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '0-based position in the printed list.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'tres_type', 7, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'cpu, mem, node, billing, energy, gres, ... in lower case.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'tres_name', 8, 'VARCHAR', TRUE, 'derived', NULL, NULL, 'not set', 'The part after the slash: gpu, gpu:a100, disk.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'tres_id', 9, 'BIGINT', TRUE, 'derived', NULL, NULL, 'not applicable', 'Slurm''s TRES id. JSON items only.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'value', 10, 'DOUBLE', TRUE, 'derived', NULL, 'row', 'not set', 'The amount, converted to unit.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'unit', 11, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'count, bytes, seconds, joules, tres_minutes, weight or unknown.', FALSE, FALSE, NULL, ['count', 'bytes', 'seconds', 'joules', 'tres_minutes', 'weight', 'unknown'], '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_tres', 'printed', 12, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'The item as printed, or type[/name]=count for a JSON item.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation');

CREATE TABLE core.scontrol_reservation_access (
    "file_id" BIGINT NOT NULL,
    "captured_at" TIMESTAMP NOT NULL,
    "cluster" VARCHAR,
    "object_no" BIGINT NOT NULL,
    "reservation" VARCHAR NOT NULL,
    "kind" VARCHAR NOT NULL,
    "ord" BIGINT NOT NULL,
    "name" VARCHAR NOT NULL,
    "negated" BOOLEAN NOT NULL,
    PRIMARY KEY ("file_id", "reservation", "kind", "ord")
);
INSERT INTO meta.table_catalog VALUES ('core.scontrol_reservation_access', FALSE, 'scontrol-reservation', 'one per name per kind', ['reservation', 'kind', 'ord'], 'object_no', 'core.scontrol_reservation', 'name_list', 'One row per name in a core.scontrol_reservation row''s list.', '0002_core_scontrol_reservation');
INSERT INTO meta.column_catalog VALUES
    ('core.scontrol_reservation_access', 'file_id', 1, 'BIGINT', FALSE, 'provenance', NULL, NULL, NULL, 'The snapshot file (meta.source_file).', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'captured_at', 2, 'TIMESTAMP', FALSE, 'provenance', NULL, 'UTC', NULL, 'The file''s capture time, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'cluster', 3, 'VARCHAR', TRUE, 'provenance', NULL, NULL, 'not set', 'The file''s cluster, copied from meta.source_file.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'object_no', 4, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '1-based object number in the body. It traces back to raw.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'reservation', 5, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'The parent''s key: The reservation''s name; the key.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'kind', 6, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'Which source field the row came from: user: Users, account: Accounts, group: Groups.', FALSE, FALSE, NULL, ['user', 'account', 'group'], '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'ord', 7, 'BIGINT', FALSE, 'position', NULL, NULL, NULL, '0-based position in the printed list.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'name', 8, 'VARCHAR', FALSE, 'derived', NULL, NULL, NULL, 'The name, without its negation mark.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation'),
    ('core.scontrol_reservation_access', 'negated', 9, 'BOOLEAN', FALSE, 'derived', NULL, NULL, NULL, 'True for a -name entry.', FALSE, FALSE, NULL, NULL, '0002_core_scontrol_reservation');
