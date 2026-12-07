"""slurmsnap-ingest: reads snapshot bundles and writes the DuckDB store.

The parts, in the order that data flows through them (implementation-plan.md §2):

- ``bundle`` finds the snapshot files in a directory, a tarball or a single file.
- ``header`` reads the ``# key: value`` block at the top of a file.
- ``bodies`` reads the three body formats. It knows nothing about sources.
- ``columns`` holds the ``Column`` and ``Table`` declarations and the shape functions.
- ``sources`` has one module per source, with its declarations and its own logic.
- ``store`` holds the migrations, the generated DDL, the writer, and the rebuild from ``raw``.
- ``issues`` lists the issue codes.
- ``cli`` provides ``check``, ``ingest``, ``describe`` and ``rebuild``.

Only ``store`` and ``slurmsnap_common.store`` import DuckDB. Milestone M0 made the package
skeleton. The modules arrive with milestones M1 to M4.
"""
