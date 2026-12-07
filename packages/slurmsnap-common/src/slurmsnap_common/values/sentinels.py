"""Words that mean "no value", and the profiles that group them.

Slurm prints a word when a field has no value. The word is not the same in every field. One
field prints ``(null)``. Another prints ``N/A``. A third prints nothing at all.

A profile is a named set of these words. Each column says which profile it uses. The parser
then knows which words to turn into NULL, and which words to turn into "unlimited".

One list for all columns would be wrong. On the example cluster, a QOS has the name
``unlimited``. If every column treated that word as "no value", the QOS would lose its name. So
name columns use the ``NAME`` profile. In that profile, only the empty string means "no value".

Sometimes one column needs a different set of words. The column says so in its own declaration,
with ``with_nulls()`` or ``with_unlimited()``. This is rare, and it tells the reader something.

The words come from data. Milestone M2 counted the words that the example bundle prints
(``plans/evidence/field-profiles.md``). Every word here was seen there, is named in AGENTS.md
§4.7, or was asked for by the user. No other word is here.

This module also names the numbers that Slurm prints to mean "not set", such as 4294967294.
Decision D-015 is the background.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

EMPTY = ""


@dataclass(frozen=True)
class ValueProfile:
    """The words that mean NULL or unlimited for one class of columns.

    Attributes:
        name: the profile's name, as the table files cite it.
        null_words: the printed words that mean "no value", the empty string included.
        unlimited_words: the printed words that mean "unlimited". Empty for most profiles.
    """

    name: str
    null_words: frozenset[str]
    unlimited_words: frozenset[str] = field(default_factory=frozenset)

    def is_null(self, value: str) -> bool:
        """Tell whether a printed value means "no value" under this profile.

        Args:
            value: the value as printed.

        Returns:
            True for a null word.
        """
        return value in self.null_words

    def is_unlimited(self, value: str) -> bool:
        """Tell whether a printed value means "unlimited" under this profile.

        Args:
            value: the value as printed.

        Returns:
            True for an unlimited word.
        """
        return value in self.unlimited_words

    def with_nulls(self, *words: str) -> ValueProfile:
        """Derive a profile with more null words, for a column that departs from its class.

        Args:
            *words: the words to add.

        Returns:
            A new profile named ``<name> + {words}``.
        """
        return ValueProfile(
            f"{self.name} + {set(words)!r}",
            self.null_words | frozenset(words),
            self.unlimited_words,
        )

    def without_nulls(self, *words: str) -> ValueProfile:
        """Derive a profile with fewer null words.

        Args:
            *words: the words to remove.

        Returns:
            A new profile named ``<name> - {words}``.
        """
        return ValueProfile(
            f"{self.name} - {set(words)!r}",
            self.null_words - frozenset(words),
            self.unlimited_words,
        )

    def with_unlimited(self, *words: str) -> ValueProfile:
        """Derive a profile with more unlimited words (sshare ``LevelFS`` prints ``inf``).

        Args:
            *words: the words to add.

        Returns:
            A new profile named ``<name> + unlimited {words}``.
        """
        return ValueProfile(
            f"{self.name} + unlimited {set(words)!r}",
            self.null_words,
            self.unlimited_words | frozenset(words),
        )


#: Names that are keys or joins: account, qos, partition, node_name, user_name. Only the empty
#: string is NULL, so that a QOS named ``unlimited`` keeps its name.
NAME = ValueProfile("NAME", frozenset({EMPTY}))

#: Optional text and optional names: comments, commands, paths, reasons, features.
TEXT = ValueProfile(
    "TEXT",
    frozenset(
        {
            EMPTY,
            "(null)",
            "(none)",
            "N/A",
            "n/a",
            "NA",
            "None",
            "NONE",
            "none",
            "NotSet",
            "NOT_SET",
            "Unknown",
            "UNKNOWN",
        }
    ),
)

#: Counts and ids. ``*`` is squeue's "any" (``Sockets``, ``Cores``, ``Threads``).
NUMBER = ValueProfile("NUMBER", frozenset({EMPTY, "N/A", "*"}))

#: Counts that Slurm can print as unlimited: partition ``MaxNodes``, node ``SuspendTime``.
LIMIT = ValueProfile("LIMIT", NUMBER.null_words, frozenset({"UNLIMITED", "INFINITE"}))

#: Points in time printed as epoch seconds. sacct prints ``Unknown`` for a running job's end.
TIME = ValueProfile("TIME", frozenset({EMPTY, "N/A", "None", "NONE", "Unknown"}))

#: Durations. squeue prints ``INVALID`` for ``TimeLeft`` of some jobs; partitions print
#: ``DefaultTime=NONE``.
DURATION = ValueProfile(
    "DURATION",
    frozenset({EMPTY, "INVALID", "N/A", "None", "NONE"}),
    frozenset({"UNLIMITED", "INFINITE"}),
)

#: Memory and disk amounts.
SIZE = ValueProfile("SIZE", frozenset({EMPTY, "N/A"}), frozenset({"UNLIMITED", "INFINITE"}))

#: Every profile, by name, for the catalog and the checks.
PROFILES: dict[str, ValueProfile] = {
    profile.name: profile for profile in (NAME, TEXT, NUMBER, LIMIT, TIME, DURATION, SIZE)
}

#: Slurm's NO_VAL-style placeholders: a number that means "not set" in a numeric field. Each has
#: a name because each has a meaning (AGENTS.md §4.6, §4.7). squeue ``NumTasks`` prints
#: 4294967294 *(example: 6 rows)*.
NO_VAL = frozenset({4294967294, 65534, 18446744073709551614})

#: The companions that mean "unlimited" in a numeric field.
INFINITE_NUMBERS = frozenset({4294967295, 65535, 18446744073709551615})

#: scontrol-job ``thread_spec`` prints 32766 on every job *(example)*: no thread spec. Believed to
#: be NO_VAL16 with the thread flag bit cleared; TO VERIFY against the Slurm source
#: (implementation-plan.md §15).
THREAD_SPEC_NONE = frozenset({32766})

#: scontrol-job prints a far-future ``end_time`` for a pending job with no estimate (upstream C07:
#: the year 2163). Any time after this is "no estimate". TO VERIFY the exact placeholder.
NO_ESTIMATE_AFTER = datetime(2100, 1, 1, tzinfo=UTC)

#: scontrol-job prints ``start_time`` = ``submit_time`` + one year for a pending job with no
#: estimate (upstream C07 §6). TO VERIFY that the offset is exact.
NO_ESTIMATE_START_OFFSET = timedelta(days=365)

#: scontrol-job prints ``het_job_id`` 0 for a job that is not part of a heterogeneous job.
HET_JOB_ID_NONE = 0
