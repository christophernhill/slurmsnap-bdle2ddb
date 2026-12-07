"""The JSON reader finds the collection, keeps the rest of the document, and lists leaf paths."""

from __future__ import annotations

import pytest

from slurmsnap_ingest.bodies.jsondoc import JsonError, read_json
from tests.make_snapshot import json_body


def test_the_collection_is_the_one_top_level_list_besides_errors_and_warnings():
    doc, issues = read_json(json_body("qos", [{"id": 1}], document={"last_update": 5}))
    assert issues == []
    assert doc.collection == "qos" and doc.items == [{"id": 1}]
    assert set(doc.document) == {"meta", "errors", "warnings", "last_update"}
    assert doc.data_parser == "data_parser/v0.0.45"


def test_leaf_paths_follow_the_profiler_lists_are_paths_and_object_lists_are_recursed():
    item = {
        "job_id": 1,
        "time_limit": {"set": True, "infinite": False, "number": 5},
        "flags": [],
        "job_state": ["RUNNING"],
        "job_resources": {"nodes": {"allocation": [{"name": "n1", "sockets": []}]}},
        "empty": {},
    }
    doc, _ = read_json(json_body("jobs", [item]))
    assert doc.leaf_paths == [
        "job_id",
        "time_limit",
        "flags",
        "job_state",
        "job_resources.nodes.allocation",
        "job_resources.nodes.allocation[].name",
        "job_resources.nodes.allocation[].sockets",
        "empty",
    ]


def test_errors_and_warnings_are_reported_and_kept_in_the_document():
    doc, issues = read_json(json_body("qos", [], document={"warnings": [{"description": "x"}]}))
    assert [i.code for i in issues] == ["json_errors"]
    assert doc.document["warnings"] == [{"description": "x"}]


def test_a_document_without_exactly_one_collection_is_unsupported():
    doc, issues = read_json(b'{"meta": {}, "errors": [], "warnings": [], "a": [], "b": []}')
    assert doc.collection is None
    assert [i.code for i in issues] == ["unsupported_format"]


def test_a_body_that_is_not_a_json_object_raises():
    with pytest.raises(JsonError):
        read_json(b"not json")
    with pytest.raises(JsonError):
        read_json(b"[1, 2]")
