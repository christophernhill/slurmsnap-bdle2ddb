-- version: 1.2
-- note: core.scontrol_reservation: five source columns become nullable (D-029)
--
-- Written by hand. Migration 0002 was generated when the design marked every field that Slurm
-- always prints as NOT NULL. D-029 limits NOT NULL to provenance, position, key and shape
-- columns, because a source field can be absent from a file and the file must still load.
-- The catalog rows change with the columns.

ALTER TABLE core.scontrol_reservation ALTER COLUMN "start_at" DROP NOT NULL;
ALTER TABLE core.scontrol_reservation ALTER COLUMN "end_at" DROP NOT NULL;
ALTER TABLE core.scontrol_reservation ALTER COLUMN "state" DROP NOT NULL;
ALTER TABLE core.scontrol_reservation ALTER COLUMN "node_count" DROP NOT NULL;
ALTER TABLE core.scontrol_reservation ALTER COLUMN "core_count" DROP NOT NULL;

UPDATE meta.column_catalog
SET is_nullable = TRUE, null_means = 'not in this file'
WHERE table_name = 'core.scontrol_reservation'
  AND column_name IN ('start_at', 'end_at', 'state', 'node_count', 'core_count');
