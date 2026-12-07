"""The example bundle ingests with the counts the evidence measured and a lossless raw layer.

These tests read the real bundle named by ``$SLURMSNAP_EXAMPLE_BUNDLE`` and are skipped when it
is absent. They assert invariants, never values (AGENTS.md §6.3, §7).
"""

from __future__ import annotations

import gzip
import json
import os
import tarfile
from pathlib import Path

import duckdb
import pytest

from slurmsnap_ingest.store.ddl import declared_tables
from slurmsnap_ingest.store.describe import describe_store
from slurmsnap_ingest.store.migrate import apply_migrations
from slurmsnap_ingest.store.rebuild import rebuild_body, rebuild_core
from slurmsnap_ingest.store.recipes import RECIPES
from slurmsnap_ingest.store.store_contents_doc import EXAMPLE_STORE_JSON_NAME, PARTS_DIR_NAME
from slurmsnap_ingest.store.views import declared_views
from slurmsnap_ingest.store.writer import Writer

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_STORE_JSON = ROOT / "docs" / PARTS_DIR_NAME / EXAMPLE_STORE_JSON_NAME

#: Rows each recipe of the handover document returns on the example store (measured 2026-11-20).
RECIPE_ROW_COUNTS = {
    "queue_now": 10,
    "pending_by_partition_and_reason": 188,
    "one_job_in_three_sources": 3,
    "array_tasks_and_collapsed_record": 360,
    "priority_factors_per_partition": 1_004,
    "priority_weights": 7,
    "node_resources": 1_317,
    "nodes_per_partition_both_ways": 157,
    "drained_nodes": 17,
    "user_association_shares_and_limits": 5,
    "steps_with_measured_memory": 20,
    "reservations_and_their_nodes": 21,
    "files_and_their_issues": 11,
    "catalog_at_run_time": 39,
}
DEFAULT_BUNDLE = ROOT.parent / "example-output-bundles" / "sq-20261113-test002.tgz"

#: Fields or keys or paths, and records or objects or items, per source: AGENTS.md §6.3, measured
#: by tools/profile_bundle.py.
EXPECTED = {
    "squeue": (119, 15_798),
    "sprio": (25, 4_364),
    "sshare": (15, 11_717),
    "sacct": (123, 40_317),
    "scontrol-node": (39, 1_317),
    "scontrol-partition": (36, 157),
    "scontrol-reservation": (20, 21),
    "scontrol-config": (235, 1),
    "scontrol-job": (167, 11_048),
    "sacctmgr-assoc": (35, 11_717),
    "sacctmgr-qos": (51, 157),
}


@pytest.fixture(scope="module")
def bundle() -> Path:
    path = Path(os.environ.get("SLURMSNAP_EXAMPLE_BUNDLE", DEFAULT_BUNDLE))
    if not path.exists():
        pytest.skip(f"no example bundle at {path}")
    return path


@pytest.fixture(scope="module")
def store(bundle: Path, tmp_path_factory: pytest.TempPathFactory) -> duckdb.DuckDBPyConnection:
    path = tmp_path_factory.mktemp("store") / "example.duckdb"
    connection = duckdb.connect(str(path))
    apply_migrations(connection)
    writer = Writer(connection, tool_version="test", subcommand="ingest", arguments=[str(bundle)])
    writer.start_run()
    report = writer.ingest_bundle(bundle)
    assert writer.finish_run() == "ok", [(f.name, f.status, dict(f.issues)) for f in report.files]
    return connection


def test_every_file_is_ok_with_the_measured_field_and_item_counts(store):
    rows = store.execute(
        "SELECT f.source, f.ingest_status, f.item_count, f.exit_status, "
        "       (SELECT count(*) FROM meta.source_field s WHERE s.file_id = f.file_id) "
        "FROM meta.source_file f ORDER BY source"
    ).fetchall()
    assert len(rows) == 11
    for source, status, items, exit_status, fields in rows:
        assert (status, exit_status) == ("ok", 0), source
        assert (fields, items) == EXPECTED[source], source


def test_no_issue_that_the_bundle_captured_after_the_sacct_fix_should_not_have(store):
    codes = {
        row[0] for row in store.execute("SELECT DISTINCT code FROM meta.parse_issue").fetchall()
    }
    assert not codes & {
        "record_resplit",
        "malformed_record",
        "suspect_record",
        "unsupported_format",
        "unknown_source",
        "ingest_failed",
        "missing_cluster",
        "stray_line",
    }, codes


def test_the_bundle_window_and_the_json_data_parsers_are_recorded(store):
    (first, last, status) = store.execute(
        "SELECT first_captured_at, last_captured_at, status FROM meta.bundle"
    ).fetchall()[0]
    assert str(first) == "2026-11-14 03:46:58" and str(last) == "2026-11-14 03:47:17"
    assert status == "ok"
    parsers = store.execute(
        "SELECT format, data_parser FROM meta.source_file GROUP BY ALL ORDER BY 1"
    ).fetchall()
    assert parsers == [("json", "data_parser/v0.0.45"), ("records", None), ("text", None)]


def bodies(bundle: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with tarfile.open(bundle, "r:gz") as tar:
        for member in tar.getmembers():
            if member.isfile() and member.name.endswith(".txt.gz"):
                stream = tar.extractfile(member)
                assert stream is not None
                data = gzip.decompress(stream.read())
                _, _, rest = data.partition(b"# exit:")
                out[member.name.rsplit("/", 1)[-1]] = rest.split(b"\n", 1)[1]
    return out


def test_raw_and_meta_reproduce_every_body(store, bundle: Path):
    original = bodies(bundle)
    files = store.execute("SELECT file_id, file_name, format FROM meta.source_file").fetchall()
    for file_id, name, body_format in files:
        rebuilt = rebuild_body(store, file_id)
        if body_format == "json":
            # the items are written again compactly; the document is the same
            assert json.loads(rebuilt) == json.loads(original[name]), name
        else:
            assert rebuilt == original[name], name


def test_the_committed_example_store_description_matches_a_fresh_ingest(store):
    # docs/store_contents/example_store.json is written by `describe --json`; the handover
    # document is assembled from it, so it must say what a fresh ingest says
    committed = json.loads(EXAMPLE_STORE_JSON.read_text(encoding="utf-8"))
    fresh = describe_store(store)
    for key in ("slurm_versions", "files", "rows", "issues"):
        assert committed[key] == fresh[key], key
    # the committed file names the cluster `demo`, not by its real name (README.md, "Handing
    # the store to downstream"), so only the number of clusters can be compared
    assert len(committed["clusters"]) == len(fresh["clusters"])
    (bundle_committed,), (bundle_fresh,) = committed["bundles"], fresh["bundles"]
    for key in ("name", "status", "first_captured_at", "last_captured_at", "files"):
        assert bundle_committed[key] == bundle_fresh[key], key


@pytest.mark.parametrize("recipe", RECIPES, ids=[r.name for r in RECIPES])
def test_every_recipe_returns_the_measured_rows_on_the_example_store(store, recipe):
    rows = store.execute(recipe.sql).fetchall()
    assert len(rows) == RECIPE_ROW_COUNTS[recipe.name], recipe.name


def test_ingesting_again_adds_only_duplicate_links(store, bundle: Path):
    before = store.execute("SELECT count(*) FROM raw.sacct").fetchall()
    writer = Writer(store, tool_version="test", subcommand="ingest", arguments=[str(bundle)])
    writer.start_run()
    report = writer.ingest_bundle(bundle)
    assert writer.finish_run() == "ok"
    assert [f.status for f in report.files] == ["duplicate"] * 11
    assert store.execute("SELECT count(*) FROM raw.sacct").fetchall() == before
    assert store.execute(
        "SELECT count(*) FROM meta.parse_issue WHERE code = 'duplicate_file'"
    ).fetchall() == [(11,)]


def test_the_reservation_table_matches_its_design_counts(store):
    assert store.execute("SELECT count(*) FROM core.scontrol_reservation").fetchall() == [(21,)]
    states = dict(
        store.execute("SELECT state, count(*) FROM core.scontrol_reservation GROUP BY 1").fetchall()
    )
    assert states == {"ACTIVE": 12, "INACTIVE": 9}
    flags = dict(
        store.execute(
            "SELECT flag, count(*) FROM "
            "(SELECT unnest(flags) AS flag FROM core.scontrol_reservation) GROUP BY 1"
        ).fetchall()
    )
    assert flags == {"IGNORE_JOBS": 21, "SPEC_NODES": 21, "STATIC": 19, "MAINT": 1, "ALL_NODES": 1}
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_reservation WHERE partition IS NULL"
    ).fetchall() == [(2,)]
    access = dict(
        store.execute(
            "SELECT kind, count(*) FROM core.scontrol_reservation_access GROUP BY 1"
        ).fetchall()
    )
    assert access == {"user": 7, "group": 1, "account": 19}
    assert store.execute(
        "SELECT count(*), count(DISTINCT tres_type) FROM core.scontrol_reservation_tres"
    ).fetchall() == [(21, 1)]
    # the design's invariants: duration equals the window, node_count equals the expansion
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_reservation "
        "WHERE epoch(end_at) - epoch(start_at) != duration_s"
    ).fetchall() == [(0,)]
    mismatched = store.execute(
        "SELECT count(*) FROM core.scontrol_reservation r WHERE node_count != "
        "(SELECT count(*) FROM core.scontrol_reservation_node n WHERE n.file_id = r.file_id "
        " AND n.reservation = r.reservation)"
    ).fetchall()
    assert mismatched == [(0,)]
    assert store.execute(
        "SELECT count(*) FROM meta.parse_issue WHERE code IN ('unmapped_field', 'unparsed_value', "
        "'missing_field', 'key_conflict')"
    ).fetchall() == [(0,)]


def test_the_squeue_table_matches_its_design_counts(store):
    assert store.execute("SELECT count(*) FROM core.squeue_job").fetchall() == [(15_798,)]
    assert store.execute(
        "SELECT count(DISTINCT job_ref), count(DISTINCT job_id) FROM core.squeue_job"
    ).fetchall() == [(15_798, 11_048)]
    states = dict(
        store.execute("SELECT state, count(*) FROM core.squeue_job GROUP BY 1").fetchall()
    )
    assert states == {
        "PENDING": 10_660,
        "RUNNING": 4_877,
        "COMPLETED": 151,
        "COMPLETING": 33,
        "RESV_DEL_HOLD": 31,
        "FAILED": 23,
        "CANCELLED": 15,
        "TIMEOUT": 5,
        "OUT_OF_MEMORY": 2,
        "PREEMPTED": 1,
    }
    nulls = store.execute(
        "SELECT count(*) FILTER (WHERE partition IS NULL), "
        "count(*) FILTER (WHERE task_count IS NULL), "
        "count(*) FILTER (WHERE time_left_s IS NULL), "
        "count(*) FILTER (WHERE array_task_id IS NOT NULL) FROM core.squeue_job"
    ).fetchall()
    assert nulls == [(1_413, 6, 24, 11_012)]
    # BatchFlag is a counter: 0 without a script, 1 for a batch job, more after requeues
    flags = dict(
        store.execute("SELECT batch_flag, count(*) FROM core.squeue_job GROUP BY 1").fetchall()
    )
    assert flags == {0: 106, 1: 15_624, 2: 43, 3: 14, 4: 4, 5: 7}
    assert store.execute("SELECT count(*) FROM core.squeue_job WHERE NOT is_batch").fetchall() == [
        (106,)
    ]
    assert store.execute(
        "SELECT count(*) FROM core.squeue_job WHERE array_task_id IS NULL AND het_job_id IS NULL "
        "AND job_ref != CAST(job_id AS VARCHAR)"
    ).fetchall() == [(0,)]


def test_the_scontrol_job_table_matches_its_design_counts(store):
    assert store.execute(
        "SELECT count(*), count(DISTINCT job_id) FROM core.scontrol_job"
    ).fetchall() == [(11_048, 11_048)]
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_job WHERE array_task_range IS NOT NULL"
    ).fetchall() == [(264,)]
    assert store.execute(
        "SELECT count(DISTINCT job_id) FROM core.scontrol_job_priority_by_partition"
    ).fetchall() == [(1_644,)]
    # D-020: a collapsed record's job_ref is its job_id
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_job WHERE array_task_range IS NOT NULL "
        "AND job_ref != CAST(job_id AS VARCHAR)"
    ).fetchall() == [(0,)]
    assert store.execute(
        "SELECT count(*) FROM meta.parse_issue WHERE code = 'data_parser_unknown'"
    ).fetchall() == [(0,)]


def test_the_sacct_tables_match_their_design_counts(store):
    assert store.execute("SELECT count(*) FROM core.sacct_job").fetchall() == [(15_420,)]
    assert store.execute("SELECT count(*) FROM core.sacct_step").fetchall() == [(24_897,)]
    assert store.execute("SELECT count(DISTINCT job_ref) FROM core.sacct_job").fetchall() == [
        (15_420,)
    ]
    assert store.execute(
        "SELECT count(DISTINCT (job_ref, step_name)) FROM core.sacct_step"
    ).fetchall() == [(24_897,)]
    assert store.execute(
        "SELECT count(DISTINCT job_ref) FROM core.sacct_job_partition "
        "WHERE (job_ref, ord) IN (SELECT job_ref, 1 FROM core.sacct_job_partition)"
    ).fetchall() == [(643,)], "643 job rows list several partitions"


def test_no_core_mapping_issue_fires_on_the_example(store):
    codes = dict(
        store.execute(
            "SELECT code, count(*) FROM meta.parse_issue WHERE code IN "
            "('unmapped_field', 'missing_field', 'unparsed_value', 'key_conflict', "
            "'duplicate_mismatch', 'derivation_mismatch', 'provenance_mismatch', "
            "'paired_list_mismatch') GROUP BY 1"
        ).fetchall()
    )
    assert codes == {}, codes


def test_the_scontrol_node_tables_match_their_design_counts(store):
    assert store.execute("SELECT count(*) FROM core.scontrol_node").fetchall() == [(1_317,)]
    states = dict(
        store.execute("SELECT state, count(*) FROM core.scontrol_node GROUP BY 1").fetchall()
    )
    assert states == {"MIXED": 500, "IDLE": 408, "ALLOCATED": 321, "UNKNOWN": 83, "DOWN": 5}
    flags = dict(
        store.execute(
            "SELECT flag, count(*) FROM "
            "(SELECT unnest(state_flags) AS flag FROM core.scontrol_node) GROUP BY 1"
        ).fetchall()
    )
    assert flags == {
        "PLANNED": 111,
        "NOT_RESPONDING": 88,
        "RESERVED": 23,
        "DRAIN": 17,
        "COMPLETING": 5,
        "REBOOT_REQUESTED": 5,
    }
    assert store.execute(
        "SELECT count(DISTINCT state_printed), count(reason), count(reason_user), "
        "count(reservation), count(next_state), count(arch), count(free_memory_bytes), "
        "count(boot_at), count(partition), count(alloc_tres_printed), count(gres_printed) "
        "FROM core.scontrol_node"
    ).fetchall() == [(19, 19, 19, 23, 5, 1_232, 1_232, 1_230, 0, 821, 297)]
    # the design's invariants (core.scontrol_node.md §10)
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_node WHERE state_printed != "
        "array_to_string(list_prepend(state, state_flags), '+') "
        "OR NOT (cpu_alloc_count <= cpu_effective_count AND cpu_effective_count <= cpu_count) "
        "OR alloc_memory_bytes > real_memory_bytes "
        "OR (reason IS NULL) != (reason_printed IS NULL) "
        "OR NOT suspend_time_unlimited"
    ).fetchall() == [(0,)]
    # the bare-MiB cross-check: the cfg mem item equals RealMemory on every node, and the cfg
    # cpu item equals CPUEfctv (which equals CPUTot on every example node, §12)
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_node n JOIN core.scontrol_node_tres t "
        "ON t.file_id = n.file_id AND t.node_name = n.node_name AND t.kind = 'cfg' "
        "WHERE (t.tres_type = 'mem' AND t.value != n.real_memory_bytes) "
        "OR (t.tres_type = 'cpu' AND t.value != n.cpu_effective_count)"
    ).fetchall() == [(0,)]
    children = {
        table: dict(
            store.execute(
                f"SELECT kind, count(*) FROM core.scontrol_node_{table} GROUP BY 1"
            ).fetchall()
        )
        for table in ("tres", "gres", "feature")
    }
    assert children == {
        "tres": {"cfg": 4_497, "alloc": 2_106},
        "gres": {"cfg": 298},
        "feature": {"available": 2_687, "active": 2_687},
    }
    # every node lists 2 to 6 partitions, and the two membership children agree
    assert store.execute(
        "SELECT min(c), max(c), count(*) FROM "
        "(SELECT count(*) AS c FROM core.scontrol_node_partition GROUP BY node_name)"
    ).fetchall() == [(2, 6, 1_317)]
    assert store.execute(
        "SELECT (SELECT count(*) FROM core.scontrol_node_partition) = "
        "(SELECT count(*) FROM core.scontrol_partition_node)"
    ).fetchall() == [(True,)]
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_node_partition np WHERE NOT EXISTS "
        "(SELECT 1 FROM core.scontrol_partition p WHERE p.partition = np.partition)"
    ).fetchall() == [(0,)]


def test_the_scontrol_partition_tables_match_their_design_counts(store):
    assert store.execute("SELECT count(*) FROM core.scontrol_partition").fetchall() == [(157,)]
    assert store.execute(
        "SELECT count(*) FILTER (WHERE state = 'UP'), count(*) FILTER (WHERE is_default), "
        "count(*) FILTER (WHERE is_hidden), count(qos), "
        "count(*) FILTER (WHERE max_time_unlimited), count(default_time_s), "
        "count(over_time_limit_s), count(max_nodes), "
        "count(*) FILTER (WHERE def_mem_per_node_unlimited), count(def_mem_per_cpu_bytes), "
        "count(*) FILTER (WHERE is_allow_account_all), count(*) FILTER (WHERE is_allow_group_all), "
        "count(*) FILTER (WHERE is_allow_qos_all), count(*) FILTER (WHERE is_alloc_node_all), "
        "count(node_sets_printed), count(tres_billing_weights_printed) "
        "FROM core.scontrol_partition"
    ).fetchall() == [(157, 1, 3, 103, 2, 18, 0, 3, 153, 4, 157, 6, 5, 157, 1, 0)]
    preempt = dict(
        store.execute(
            "SELECT mode, count(*) FROM "
            "(SELECT unnest(preempt_mode) AS mode FROM core.scontrol_partition) GROUP BY 1"
        ).fetchall()
    )
    assert preempt == {"OFF": 148, "REQUEUE": 9}
    # the design's invariants (core.scontrol_partition.md §10)
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_partition p "
        "WHERE (max_nodes IS NOT NULL AND min_nodes > max_nodes) "
        "OR (default_time_s IS NOT NULL AND default_time_s > max_time_s) "
        "OR (def_mem_per_node_bytes IS NOT NULL AND def_mem_per_cpu_bytes IS NOT NULL) "
        "OR (is_allow_group_all) != (allow_groups_printed = 'ALL') "
        "OR node_count != (SELECT count(*) FROM core.scontrol_partition_node n "
        "   WHERE n.file_id = p.file_id AND n.partition = p.partition)"
    ).fetchall() == [(0,)]
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_partition p JOIN core.scontrol_partition_tres t "
        "ON t.file_id = p.file_id AND t.partition = p.partition AND t.kind = 'tres' "
        "WHERE (t.tres_type = 'cpu' AND t.value != p.cpu_count) "
        "OR (t.tres_type = 'node' AND t.value != p.node_count)"
    ).fetchall() == [(0,)]
    access = dict(
        store.execute(
            "SELECT kind, count(*) FROM core.scontrol_partition_access GROUP BY 1"
        ).fetchall()
    )
    assert access == {"allow_group": 303, "allow_qos": 330}
    assert store.execute(
        "SELECT count(*), count(DISTINCT partition) FROM core.scontrol_partition_tres"
    ).fetchall() == [(833, 157)]
    assert store.execute("SELECT count(*) FROM core.scontrol_partition_node").fetchall() == [
        (4_880,)
    ]
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_partition_node pn WHERE NOT EXISTS "
        "(SELECT 1 FROM core.scontrol_node n WHERE n.node_name = pn.node_name)"
    ).fetchall() == [(0,)]


def test_the_sprio_table_matches_its_design_counts(store):
    assert store.execute(
        "SELECT count(*), count(DISTINCT job_id), count(tres_weighted_printed), "
        "count(tres_normalized_printed), count(*) FILTER (WHERE nice < 0) FROM core.sprio_priority"
    ).fetchall() == [(4_364, 3_797, 0, 0, 0)]
    assert store.execute(
        "SELECT count(*) FROM (SELECT job_id FROM core.sprio_priority GROUP BY 1 HAVING "
        "count(*) > 1)"
    ).fetchall() == [(437,)]
    # every normalized factor is a fraction (core.sprio_priority.md §10)
    assert store.execute(
        "SELECT count(*) FROM core.sprio_priority WHERE NOT ("
        "age_normalized BETWEEN 0 AND 1 AND assoc_normalized BETWEEN 0 AND 1 AND "
        "fair_share_normalized BETWEEN 0 AND 1 AND job_size_normalized BETWEEN 0 AND 1 AND "
        "partition_normalized BETWEEN 0 AND 1 AND qos_normalized BETWEEN 0 AND 1 AND "
        "priority_normalized BETWEEN 0 AND 1)"
    ).fetchall() == [(0,)]
    # the per-partition priority of scontrol-job is the same quantity as %Y (§12)
    assert store.execute(
        "SELECT count(*), count(*) FILTER (WHERE b.priority = p.priority) "
        "FROM core.sprio_priority p JOIN core.scontrol_job_priority_by_partition b "
        "ON b.job_id = p.job_id AND b.partition = p.partition"
    ).fetchall() == [(1_004, 1_004)]
    # the soft check: the two files were captured 11 seconds apart
    (found,) = store.execute(
        "SELECT count(*) FROM core.sprio_priority p WHERE EXISTS "
        "(SELECT 1 FROM core.squeue_job j WHERE j.job_id = p.job_id)"
    ).fetchone() or (0,)
    assert found >= 4_300, found
    assert store.execute(
        "SELECT count(*) FROM core.sprio_priority p WHERE NOT EXISTS (SELECT 1 FROM "
        "core.sacctmgr_assoc a WHERE a.account = p.account AND a.user_name = p.user_name)"
    ).fetchall() == [(0,)]


def test_the_sshare_tables_match_their_design_counts(store):
    assert store.execute(
        "SELECT count(*), count(DISTINCT assoc_id) FROM core.sshare_share"
    ).fetchall() == [(11_717, 11_717)]
    depths = dict(
        store.execute("SELECT depth, count(*) FROM core.sshare_share GROUP BY 1").fetchall()
    )
    assert depths == {0: 1, 1: 47, 2: 11_669}
    assert store.execute(
        "SELECT count(*) FILTER (WHERE user_name IS NULL), count(*) FILTER (WHERE "
        "fair_share IS NULL), "
        "count(partition), count(parent_account), "
        "count(*) FILTER (WHERE level_fair_share IS NULL), "
        "count(*) FILTER (WHERE level_fair_share_unlimited), "
        "count(*) FILTER (WHERE shares_raw IS NULL), count(*) FILTER (WHERE "
        "usage_normalized IS NULL), "
        "count(grp_tres_mins_printed) FROM core.sshare_share"
    ).fetchall() == [(46, 46, 608, 45, 6_823, 6_822, 1, 1, 0)]
    # the design's invariants (core.sshare_share.md §10)
    assert store.execute(
        "SELECT count(*) FROM core.sshare_share WHERE "
        "(parent_account IS NULL) != (depth = 0 OR user_name IS NOT NULL) "
        "OR (user_name IS NULL) != (fair_share IS NULL) "
        "OR NOT (shares_normalized BETWEEN 0 AND 1) OR NOT (coalesce(usage_normalized, "
        "0) BETWEEN 0 AND 1) "
        "OR NOT (usage_effective BETWEEN 0 AND 1) OR NOT (coalesce(fair_share, 0) BETWEEN 0 AND 1) "
        "OR usage_raw < 0"
    ).fetchall() == [(0,)]
    kinds = dict(
        store.execute("SELECT kind, count(*) FROM core.sshare_share_tres GROUP BY 1").fetchall()
    )
    assert kinds == {"grp_tres_raw": 433_529, "tres_run_mins": 433_529}
    # every sshare row is a sacctmgr association with the same account, user and partition
    assert store.execute(
        "SELECT count(*) FROM core.sshare_share s JOIN core.sacctmgr_assoc a ON "
        "a.assoc_id = s.assoc_id "
        "WHERE a.account = s.account AND a.user_name IS NOT DISTINCT FROM s.user_name "
        "AND a.partition IS NOT DISTINCT FROM s.partition"
    ).fetchall() == [(11_717,)]


def test_the_scontrol_config_table_matches_its_design_counts(store):
    sections = dict(
        store.execute("SELECT section, count(*) FROM core.scontrol_config GROUP BY 1").fetchall()
    )
    assert sections == {"main": 216, "Cgroup Support Configuration": 19, "status": 2}
    assert store.execute(
        "SELECT count(*) FILTER (WHERE value_printed IS NULL), "
        "count(*) FILTER (WHERE value_printed = '(null)'), count(value_int), count(value_s), "
        "count(value_bool), count(value_bytes), count(value_at) FROM core.scontrol_config"
    ).fetchall() == [(1, 81, 6, 3, 1, 1, 2)]
    # at most one typed column per row, and the as_of time is the capture time (§12)
    assert store.execute(
        "SELECT count(*) FROM core.scontrol_config WHERE "
        "(value_int IS NOT NULL)::INT + (value_s IS NOT NULL)::INT + (value_bool IS NOT NULL)::INT "
        "+ (value_bytes IS NOT NULL)::INT + (value_at IS NOT NULL)::INT > 1"
    ).fetchall() == [(0,)]
    assert store.execute(
        "SELECT abs(epoch(captured_at) - epoch(value_at)) <= 60 FROM core.scontrol_config "
        "WHERE section = 'status' AND key = 'as_of'"
    ).fetchall() == [(True,)]
    # the long form is complete: every raw pair of the file is a row
    assert store.execute(
        "SELECT (SELECT count(*) FROM raw.text_kv k JOIN meta.source_file f USING (file_id) "
        "WHERE f.source = 'scontrol-config') = "
        "(SELECT count(*) FROM core.scontrol_config WHERE section != 'status')"
    ).fetchall() == [(True,)]


def test_the_sacctmgr_assoc_tables_match_their_design_counts(store):
    assert store.execute(
        "SELECT count(*), count(*) FILTER (WHERE user_name IS NULL), count(parent_account), "
        "count(partition), count(default_qos), count(*) FILTER (WHERE priority_unlimited), "
        "count(grp_jobs), count(grp_submit_jobs), count(max_submit_jobs), "
        "count(grp_jobs_accrue) + count(grp_wall_s) + count(max_jobs) + count(max_jobs_accrue) "
        "+ count(max_wall_s) + count(min_priority_threshold), "
        "count(*) FILTER (WHERE flags = []), count(comment), "
        "count(*) FILTER (WHERE parent_account IS NULL AND user_name IS NULL) "
        "FROM core.sacctmgr_assoc"
    ).fetchall() == [(11_717, 46, 45, 608, 4, 11_717, 7, 11_032, 3, 0, 11_717, 0, 1)]
    assert store.execute(
        "SELECT (SELECT count(*) FROM core.sacctmgr_assoc_qos), "
        "(SELECT max(c) FROM (SELECT assoc_id, count(*) AS c FROM core.sacctmgr_assoc_qos "
        "GROUP BY 1))"
    ).fetchall() == [(15_903, 9)]
    assert store.execute(
        "SELECT limit_name, json_path, count(*) FROM core.sacctmgr_assoc_tres_limit GROUP BY 1, 2"
    ).fetchall() == [("GrpTRES", "max.tres.total", 2)]
    # the cross-source joins (core.sacctmgr_assoc.md §10)
    assert store.execute(
        "SELECT count(*) FROM core.sacctmgr_assoc_qos aq WHERE NOT EXISTS "
        "(SELECT 1 FROM core.sacctmgr_qos q WHERE q.qos = aq.qos)"
    ).fetchall() == [(0,)]
    assert store.execute(
        "SELECT count(*) FROM core.squeue_job j WHERE NOT EXISTS "
        "(SELECT 1 FROM core.sacctmgr_assoc a WHERE a.assoc_id = j.assoc_id)"
    ).fetchall() == [(0,)]


def test_the_sacctmgr_qos_tables_match_their_design_counts(store):
    assert store.execute(
        "SELECT count(*), count(DISTINCT qos), count(*) FILTER (WHERE flags = []), "
        "count(*) FILTER (WHERE preempt_mode = ['DISABLED']), count(priority), "
        "count(usage_factor), "
        "count(*) FILTER (WHERE usage_threshold_unlimited), count(*) FILTER (WHERE "
        "limit_factor_unlimited), "
        "count(preempt_exempt_time_s), count(max_jobs_per_user), count(max_submit_jobs_per_user), "
        "count(max_wall_s), count(max_jobs_accrue_per_user), "
        "count(grp_jobs) + count(grp_jobs_accrue) + count(grp_submit_jobs) + count(grp_wall_s) "
        "+ count(max_jobs_per_account) + count(max_submit_jobs_per_account) "
        "+ count(max_jobs_accrue_per_account) + count(min_priority_threshold) "
        "FROM core.sacctmgr_qos"
    ).fetchall() == [(157, 157, 111, 157, 157, 157, 157, 157, 1, 3, 50, 47, 1, 0)]
    assert store.execute(
        "SELECT count(*) FROM core.sacctmgr_qos_preempt p WHERE NOT EXISTS "
        "(SELECT 1 FROM core.sacctmgr_qos q WHERE q.qos = p.qos)"
    ).fetchall() == [(0,)]
    assert store.execute("SELECT count(*) FROM core.sacctmgr_qos_preempt").fetchall() == [(1,)]
    limits = dict(
        store.execute(
            "SELECT limit_name, count(*) FROM core.sacctmgr_qos_tres_limit GROUP BY 1"
        ).fetchall()
    )
    assert limits == {
        "MaxTRESPerUser": 136,
        "GrpTRES": 21,
        "MaxTRESPerJob": 10,
        "MaxTRESPerNode": 3,
    }
    # one TRES id per (type, name) within the file (§14.1)
    assert store.execute(
        "SELECT count(*) FROM (SELECT tres_type, tres_name FROM core.sacctmgr_qos_tres_limit "
        "GROUP BY 1, 2 HAVING count(DISTINCT tres_id) != 1)"
    ).fetchall() == [(0,)]
    assert store.execute(
        "SELECT count(*) FROM core.squeue_job j WHERE qos IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM core.sacctmgr_qos q WHERE q.qos = j.qos)"
    ).fetchall() == [(0,)]


def test_every_view_equals_its_table_on_a_bundle_with_one_file_per_source(store):
    # one usable file per source, so latest_ and dedup show every row (views.md §10)
    for view in declared_views(declared_tables()):
        assert store.execute(
            f"SELECT (SELECT count(*) FROM {view.name}) = (SELECT count(*) FROM {view.base.name})"
        ).fetchall() == [(True,)], view.name


def test_describe_reports_eleven_usable_files_and_only_the_duplicate_links(store):
    info = describe_store(store)
    assert info["schema_version"].startswith("1.")
    assert [b["files"] for b in info["bundles"]] == [11]
    assert sum(entry["files"] for entry in info["files"]) == 11
    # the only issues are the duplicate_file links of the second ingest above
    assert info["issues"] == {"duplicate_file": 11}
    assert info["rows"]["core.scontrol_node"] == 1_317


def test_rebuild_writes_the_same_core_rows_again(store):
    # last: it drops and recreates core in the module's store
    before = {
        name: store.execute(f"SELECT count(*) FROM core.{name}").fetchall()[0][0]
        for (name,) in store.execute(
            "SELECT table_name FROM duckdb_tables() WHERE schema_name = 'core'"
        ).fetchall()
    }
    writer = Writer(store, tool_version="test", subcommand="rebuild", arguments=[])
    writer.start_run()
    reports = rebuild_core(writer)
    assert writer.finish_run() == "ok"
    assert [r.status for r in reports] == ["ok"] * 11
    after = {
        name: store.execute(f"SELECT count(*) FROM core.{name}").fetchall()[0][0] for name in before
    }
    assert after == before
    # the rebuild raised no source-module issue; the duplicate links of the second ingest stay
    assert store.execute("SELECT code, count(*) FROM meta.parse_issue GROUP BY 1").fetchall() == [
        ("duplicate_file", 11)
    ]
