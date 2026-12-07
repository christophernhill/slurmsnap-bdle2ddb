"""Reader for a json body: one document that holds a collection of items.

At the top level (AGENTS.md §4.6) the document has the collection (``jobs``, ``associations``
or ``qos``), ``meta`` with ``plugin.data_parser``, ``errors`` and ``warnings``. For jobs it also
has ``last_backfill`` and ``last_update``.

The reader keeps the document without its collection. It keeps the items whole. It also lists
the paths that the items hold, in the ``a.b[].c`` notation of implementation-plan.md §4.2.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from slurmsnap_ingest.issues import Issue

#: Top-level lists that are never the collection.
NON_COLLECTION_LISTS = ("errors", "warnings")
WRAPPER_KEYS = frozenset({"set", "infinite", "number"})


class JsonError(Exception):
    """The body is not a JSON document."""


@dataclass
class JsonDoc:
    """A json body, read.

    Attributes:
        document: the top-level object with the collection key removed.
        collection: the collection's key, or None when there was not exactly one.
        items: the collection's items, whole.
        data_parser: ``meta.plugin.data_parser``, or None when the document lacks it.
        leaf_paths: every path of the items in order of first appearance, as the profiler
            counts them: a wrapper, a scalar, an empty object and every list are paths, and a
            list of objects is also recursed into with ``[]`` appended.
    """

    document: dict[str, Any]
    collection: str | None
    items: list[Any] = field(default_factory=list)
    data_parser: str | None = None
    leaf_paths: list[str] = field(default_factory=list)


def read_json(body: bytes) -> tuple[JsonDoc, list[Issue]]:
    """Read a json body.

    Args:
        body: the bytes after the header block.

    Returns:
        The document and the issues met: ``unsupported_format`` when the top level has no or
        several candidate collections, ``json_errors`` when ``errors`` or ``warnings`` is not
        empty.

    Raises:
        JsonError: the body is not a JSON object.
    """
    try:
        document = json.loads(body)
    except ValueError as err:
        raise JsonError(f"the body is not JSON: {err}") from err
    if not isinstance(document, dict):
        raise JsonError("the body is JSON, but not an object at the top level")
    issues: list[Issue] = []
    candidates = [
        key
        for key, value in document.items()
        if isinstance(value, list) and key not in NON_COLLECTION_LISTS
    ]
    if len(candidates) != 1:
        issues.append(
            Issue(
                "unsupported_format",
                f"the document has {len(candidates)} top-level lists besides errors and "
                f"warnings ({', '.join(candidates) or 'none'}); one collection was expected",
            )
        )
        return JsonDoc(document, None, [], _data_parser(document)), issues
    collection = candidates[0]
    items = document.pop(collection)
    for key in NON_COLLECTION_LISTS:
        if document.get(key):
            issues.append(
                Issue(
                    "json_errors", f"the document's {key!r} list has {len(document[key])} entries"
                )
            )
    doc = JsonDoc(document, collection, items, _data_parser(document))
    seen: dict[str, None] = {}
    for item in items:
        _leaf_paths(item, "", seen)
    doc.leaf_paths = list(seen)
    return doc, issues


def is_wrapper(value: Any) -> bool:
    """Tell whether a JSON value is a ``{set, infinite, number}`` wrapper.

    Args:
        value: a parsed JSON value.

    Returns:
        True for an object with exactly those three keys.
    """
    return isinstance(value, dict) and set(value) == WRAPPER_KEYS


def _data_parser(document: dict[str, Any]) -> str | None:
    """Read ``meta.plugin.data_parser``.

    Args:
        document: the top-level object.

    Returns:
        The version string, or None when any key on the way is missing.
    """
    plugin = (
        document.get("meta", {}).get("plugin", {}) if isinstance(document.get("meta"), dict) else {}
    )
    value = plugin.get("data_parser") if isinstance(plugin, dict) else None
    return value if isinstance(value, str) else None


def _leaf_paths(value: Any, path: str, seen: dict[str, None]) -> None:
    """Collect the paths under a value, in order of first appearance.

    The rule is the profiler's rule, so the counts match the evidence file. A wrapper, a scalar,
    an empty object and every list are paths. A list of objects is also walked, with ``[]`` added to
    its path, so the paths of its items follow it.

    Args:
        value: the parsed JSON value.
        path: its path. Empty at the top of an item.
        seen: the paths collected so far, as an ordered set.
    """
    if isinstance(value, dict) and not is_wrapper(value) and value:
        for key, child in value.items():
            _leaf_paths(child, f"{path}.{key}" if path else key, seen)
        return
    seen.setdefault(path, None)
    if isinstance(value, list) and value and all(isinstance(element, dict) for element in value):
        for element in value:
            _leaf_paths(element, path + "[]", seen)
