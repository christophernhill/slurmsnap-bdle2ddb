"""The text reader implements the text parse rule and the config layout."""

from __future__ import annotations

from slurmsnap_ingest.bodies.text import read_config, read_text

NODE_KEYS = frozenset({"OS", "Reason", "Comment", "Extra"})


def test_objects_start_unindented_and_continue_indented_with_free_text_keys_whole():
    objects, issues = read_text(
        "NodeName=n001 Arch=x86_64 CoresPerSocket=16 \n"
        "   OS=Linux 5.14 x86_64\n"
        "   Reason=Not responding [slurm@1800000000]\n"
        "\n"
        "NodeName=n002 Arch=x86_64\n",
        NODE_KEYS,
    )
    assert issues == []
    assert [(o.object_no, o.kind, o.name) for o in objects] == [
        (1, "NodeName", "n001"),
        (2, "NodeName", "n002"),
    ]
    assert [(p.line_no, p.ord, p.key, p.value) for p in objects[0].pairs] == [
        (1, 0, "NodeName", "n001"),
        (1, 1, "Arch", "x86_64"),
        (1, 2, "CoresPerSocket", "16"),
        (2, 0, "OS", "Linux 5.14 x86_64"),
        (3, 0, "Reason", "Not responding [slurm@1800000000]"),
    ]


def test_keys_may_contain_colons_and_slashes():
    objects, _ = read_text("PartitionName=cpu AllocNode:Sid=login:12 CPUs/Task=2\n", frozenset())
    assert [(p.key, p.value) for p in objects[0].pairs][1:] == [
        ("AllocNode:Sid", "login:12"),
        ("CPUs/Task", "2"),
    ]


def test_a_stray_token_and_a_stray_line_continue_the_previous_value_and_are_reported():
    objects, issues = read_text(
        "ReservationName=maint Users=alice Comment=bob\n   Flags=MAINT lost token\nmore\n",
        frozenset({"Comment"}),
    )
    values = {p.key: p.value for p in objects[0].pairs}
    assert values["Flags"] == "MAINT lost token\nmore"
    assert [i.code for i in issues] == ["stray_line", "stray_line", "stray_line"]


def test_a_repeated_key_in_one_object_is_kept_twice_and_reported():
    objects, issues = read_text("NodeName=n001 CPUAlloc=0\n   CPUAlloc=1\n", NODE_KEYS)
    assert [p.value for p in objects[0].pairs if p.key == "CPUAlloc"] == ["0", "1"]
    assert [(i.code, i.field, i.position) for i in issues] == [("duplicate_key", "CPUAlloc", 1)]


def test_no_reservations_in_the_system_means_zero_objects_and_no_issue():
    assert read_text("No reservations in the system\n", frozenset({"Comment"})) == ([], [])


def test_config_has_sections_settings_an_as_of_line_and_status_lines():
    config, issues = read_config(
        "Configuration data as of 1800000000\n"
        "AccountingStorageHost = db01\n"
        "MessageTimeout         = 10 sec\n"
        "SchedulerParameters    = a=1,b=2\n"
        "\n"
        "Cgroup Support Configuration:\n"
        "ConstrainCores          = yes\n"
        "\n"
        "Slurmctld(primary) at ctl is UP\n"
    )
    assert issues == []
    assert config.as_of == 1800000000
    assert config.settings == (
        ("main", 2, "AccountingStorageHost", "db01"),
        ("main", 3, "MessageTimeout", "10 sec"),
        ("main", 4, "SchedulerParameters", "a=1,b=2"),
        ("Cgroup Support Configuration", 7, "ConstrainCores", "yes"),
    )
    assert config.status == ((9, "Slurmctld(primary) at ctl is UP"),)
