"""The store side of the ingest tool: migrations, the writer, and, from milestone M4, the rebuild.

Only this package and ``slurmsnap_common.store`` import DuckDB (implementation-plan.md §2.2).
The DDL lives in numbered files under ``migrations/``. ``migrate.py`` applies them and records
each one in ``meta.schema_version``. ``writer.py`` writes one snapshot file per transaction
(implementation-plan.md §8).
"""
