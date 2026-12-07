"""slurmsnap-common: the part of the project that other tools may import.

It has two parts and nothing else (AGENTS.md §3.3, D-001):

- ``slurmsnap_common.values`` turns Slurm's printed values into typed values. It uses the
  standard library only. It does no I/O and does not import DuckDB.
- ``slurmsnap_common.store`` is the store contract as code. It holds the schema version and the
  schema names. ``open_store()`` opens a store read-only and checks its major version.

This package never imports ``slurmsnap_ingest``.
"""
