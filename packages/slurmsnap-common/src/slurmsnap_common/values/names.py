"""Parsers for comma-separated lists: name lists and word lists.

In a name list, the word ``ALL`` means "everyone" and gives no names. A leading ``-`` negates an
entry in a reservation's access list. A word list is simpler: flags, kept as words.
"""

from __future__ import annotations

from typing import NamedTuple

from slurmsnap_common.values.sentinels import ValueProfile


class Name(NamedTuple):
    """One entry of a name list.

    Attributes:
        name: the name without its negation mark.
        negated: True for a ``-name`` entry (reservation access lists).
    """

    name: str
    negated: bool


class NameList(NamedTuple):
    """A parsed name list.

    Attributes:
        names: the entries, in order. Empty for ``ALL`` and for an unset list.
        is_all: True when the printed value was the ``all`` word. None when the list was unset
            or the source has no ``all`` word.
    """

    names: list[Name]
    is_all: bool | None


def name_list(
    value: str, profile: ValueProfile, all_word: str | None = "ALL", negation: str | None = None
) -> NameList:
    """Parse a comma-separated list of names.

    Args:
        value: the list as printed.
        profile: which words mean NULL (``NAME`` for key names, ``TEXT`` for optional ones).
        all_word: the word that means "everyone", or None when the source has none (reservations,
            the JSON QOS lists).
        negation: the prefix that negates an entry (``-``), or None when the source has none.

    Returns:
        The names and the ``is_all`` flag.

    Examples:
        ``name_list("ALL", NAME)`` → no names, ``is_all`` True
        ``name_list("alice,-bob", NAME, negation="-")`` → alice, then bob negated, ``is_all`` False
        ``name_list("(null)", TEXT)`` → no names, ``is_all`` None: the list was unset
        ``name_list("normal,high", NAME, all_word=None)`` → two names, ``is_all`` None: this source
            has no ALL word
    """
    if profile.is_null(value):
        return NameList([], None)
    if all_word is not None and value == all_word:
        return NameList([], True)
    names: list[Name] = []
    for entry in value.split(","):
        if negation and entry.startswith(negation):
            names.append(Name(entry[len(negation) :], True))
        else:
            names.append(Name(entry, False))
    return NameList(names, False if all_word is not None else None)


def word_list(value: str, profile: ValueProfile) -> list[str] | None:
    """Parse a comma-separated list of words into a ``VARCHAR[]`` value.

    This is for flag lists, where no word means "everyone" and no entry is negated. An entry may
    carry a value, like ``PURGE_COMP=00:05:00``; it stays one element.

    Args:
        value: the list as printed.
        profile: which words mean NULL (``TEXT``).

    Returns:
        The words, in order. None for a null word.

    Examples:
        ``word_list("MAINT,SPEC_NODES", TEXT)`` → ``["MAINT", "SPEC_NODES"]``
        ``word_list("MAINT,PURGE_COMP=00:05:00", TEXT)`` → ``["MAINT", "PURGE_COMP=00:05:00"]``
        ``word_list("(null)", TEXT)`` → None
    """
    if profile.is_null(value):
        return None
    return value.split(",")
