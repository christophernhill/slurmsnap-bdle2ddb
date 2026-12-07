"""The body readers. There is one per body format, and none knows about sources.

``records`` reads the header row and the records of squeue, sprio, sshare and sacct files.
``text`` reads scontrol's multi-line ``Key=Value`` layout, and the config layout.
``jsondoc`` reads one JSON document.

Each reader returns plain records with positions, plus the issues it met. It leaves every
value exactly as printed (AGENTS.md §4.3 to §4.6, implementation-plan.md §6).
"""
