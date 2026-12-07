"""The sources. There is one module per Slurm command, and ``SOURCES`` lists them by name.

A source module knows Slurm's fields and printed forms for one source. It knows nothing about
DuckDB (implementation-plan.md §2.2). Each module builds one ``Source`` record. This package
collects the records into ``SOURCES``, a plain dictionary. There is no decorator and no
import-time magic (engineering-standards.md §4).

Milestone M1 registers each source with what the body readers need: its format, and the
free-text keys of the text sources. The ``core`` declarations arrive with milestone M3.
"""

from __future__ import annotations

from slurmsnap_ingest.sources import (
    sacct,
    sacctmgr_assoc,
    sacctmgr_qos,
    scontrol_config,
    scontrol_job,
    scontrol_node,
    scontrol_partition,
    scontrol_reservation,
    sprio,
    squeue,
    sshare,
)
from slurmsnap_ingest.sources.source import Source

#: The three body formats of the contract (AGENTS.md §4.1).
FORMATS = ("records", "text", "json")

SOURCES: dict[str, Source] = {
    source.name: source
    for source in (
        squeue.SOURCE,
        sprio.SOURCE,
        sshare.SOURCE,
        sacct.SOURCE,
        scontrol_node.SOURCE,
        scontrol_partition.SOURCE,
        scontrol_reservation.SOURCE,
        scontrol_config.SOURCE,
        scontrol_job.SOURCE,
        sacctmgr_assoc.SOURCE,
        sacctmgr_qos.SOURCE,
    )
}
