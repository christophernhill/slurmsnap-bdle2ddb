"""The TRES-limit lists of sacctmgr's JSON: path → Slurm's limit name, for QOS and associations.

This is the one home of the path map (engineering-standards.md §1.1; the design is
plans/tables/core.sacctmgr_qos.md §14.1). Both sacctmgr modules build their ``_tres_limit``
child from it, so the two tables share one ``limit_name`` vocabulary and can be compared by name.

A limit list holds amounts (``GrpTRES``: at most 64 CPUs) or TRES-minutes (``GrpTRESMins``:
at most 100,000 CPU-minutes). The amounts take the shape's unit rule, where a ``mem`` count is
MiB and the row is bytes. The TRES-minutes stay TRES-minutes (D-010).
"""

from __future__ import annotations

from slurmsnap_common.values import json_tres
from slurmsnap_ingest.columns import ListSource

#: QOS: JSON path under ``limits`` → (limit name, whether the values are TRES-minutes).
QOS_LIMIT_PATHS: dict[str, tuple[str, bool]] = {
    "limits.max.tres.total": ("GrpTRES", False),
    "limits.max.tres.minutes.total": ("GrpTRESMins", True),
    "limits.max.tres.minutes.per.qos": ("GrpTRESRunMins", True),
    "limits.max.tres.per.job": ("MaxTRESPerJob", False),
    "limits.max.tres.per.node": ("MaxTRESPerNode", False),
    "limits.max.tres.per.user": ("MaxTRESPerUser", False),
    "limits.max.tres.per.account": ("MaxTRESPerAccount", False),
    "limits.max.tres.minutes.per.job": ("MaxTRESMinsPerJob", True),
    "limits.max.tres.minutes.per.user": ("MaxTRESRunMinsPerUser", True),
    "limits.max.tres.minutes.per.account": ("MaxTRESRunMinsPerAccount", True),
    "limits.min.tres.per.job": ("MinTRESPerJob", False),
}

#: Associations: JSON path under ``max`` → (limit name, whether the values are TRES-minutes).
#: ``max.tres.minutes.total`` has no name in upstream C12 §4; ``MaxTRESRunMins`` is the project's
#: reading of the data_parser and the least certain row (design §14.1).
ASSOC_LIMIT_PATHS: dict[str, tuple[str, bool]] = {
    "max.tres.total": ("GrpTRES", False),
    "max.tres.group.minutes": ("GrpTRESMins", True),
    "max.tres.group.active": ("GrpTRESRunMins", True),
    "max.tres.per.job": ("MaxTRESPerJob", False),
    "max.tres.per.node": ("MaxTRESPerNode", False),
    "max.tres.minutes.per.job": ("MaxTRESMinsPerJob", True),
    "max.tres.minutes.total": ("MaxTRESRunMins", True),
}


def limit_lists(paths: dict[str, tuple[str, bool]]) -> dict[str | None, ListSource]:
    """Turn a path map into the ``lists`` of a limit-variant TRES child.

    Args:
        paths: ``QOS_LIMIT_PATHS`` or ``ASSOC_LIMIT_PATHS``.

    Returns:
        ``limit_name`` → the list source, with ``json_tres`` in the ``minutes`` context for
        TRES-minutes and the ``alloc`` context for amounts.
    """
    return {
        limit_name: ListSource(path, json_tres, {"context": "minutes" if tres_minutes else "alloc"})
        for path, (limit_name, tres_minutes) in paths.items()
    }
