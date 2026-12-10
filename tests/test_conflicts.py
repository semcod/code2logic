"""Tests for resource-conflict analysis — schema code2logic.conflicts/v1 (DAG-024)."""

import pytest

from code2logic.conflicts import (
    SCHEMA,
    ConflictReport,
    ResourceAccess,
    ResourceConflict,
    analyze_resource_conflicts,
)

SOURCE = '''
import os
import socket

COUNTER = 0


def read_token():
    return os.getenv("TOKEN")


def write_token():
    os.environ["TOKEN"] = "x"


def bump():
    global COUNTER
    COUNTER += 1


def peek():
    return COUNTER


def read_shared():
    with open("/tmp/shared.json") as handle:
        return handle.read()


def write_shared():
    with open("/tmp/shared.json", "w") as handle:
        handle.write("x")


def bind_socket():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 8080))


def connect_socket():
    sock = socket.socket()
    sock.connect(("127.0.0.1", 8080))


def change_dir():
    os.chdir("/var/tmp")


def gpu_work():
    return torch.device("cuda")


def unrelated():
    with open("/tmp/other.json") as handle:
        return handle.read()
'''


def test_schema_is_versioned() -> None:
    assert SCHEMA == "code2logic.conflicts/v1"


def test_env_read_and_write_conflict_is_blocking() -> None:
    report = analyze_resource_conflicts(SOURCE)
    conflict = next(c for c in report if c.resource == "env:TOKEN")
    assert conflict.severity == "blocking"
    assert conflict.symbols == ("read_token", "write_token")
    assert conflict.modes == ("read", "write")


def test_global_write_conflicts_with_read() -> None:
    report = analyze_resource_conflicts(SOURCE)
    conflict = next(c for c in report if c.resource == "global:COUNTER")
    assert conflict.is_blocking
    assert "bump" in conflict.symbols and "peek" in conflict.symbols


def test_file_conflict_uses_literal_path_and_mode() -> None:
    report = analyze_resource_conflicts(SOURCE)
    conflict = next(c for c in report if c.resource == "file:/tmp/shared.json")
    assert conflict.kind == "file"
    assert conflict.severity == "blocking"
    assert set(conflict.symbols) == {"read_shared", "write_shared"}


def test_port_bind_conflicts_with_connect() -> None:
    report = analyze_resource_conflicts(SOURCE)
    conflict = next(c for c in report if c.resource == "port:8080")
    assert conflict.modes == ("read", "write")
    assert set(conflict.symbols) == {"bind_socket", "connect_socket"}


def test_single_writer_resources_are_not_conflicts() -> None:
    report = analyze_resource_conflicts(SOURCE)
    resources = report.resources()
    assert "cwd:/var/tmp" in resources
    assert "device:gpu" in resources
    assert not any(c.resource == "cwd:/var/tmp" for c in report)
    assert not any(c.resource == "device:gpu" for c in report)


def test_only_read_accesses_yield_shared_read() -> None:
    source = '''
def first():
    return os.getenv("TOKEN")


def second():
    return os.getenv("TOKEN")
'''
    report = analyze_resource_conflicts(source)
    conflict = next(c for c in report if c.resource == "env:TOKEN")
    assert conflict.severity == "shared-read"
    assert report.blocking() == ()


def test_can_run_in_parallel_reflects_blocking_conflicts() -> None:
    report = analyze_resource_conflicts(SOURCE)
    assert report.can_run_in_parallel("read_shared", "unrelated") is True
    assert report.can_run_in_parallel("read_shared", "write_shared") is False
    assert report.can_run_in_parallel("read_token", "write_token") is False
    assert report.can_run_in_parallel("change_dir", "gpu_work") is True


def test_accesses_and_conflicts_are_queryable_per_symbol() -> None:
    report = analyze_resource_conflicts(SOURCE)
    assert any(a.resource == "env:TOKEN" for a in report.accesses_for("read_token"))
    assert any(c.resource == "env:TOKEN" for c in report.conflicts_for("write_token"))
    assert report.conflicts_for("unrelated") == ()


def test_evidence_records_the_triggering_expression() -> None:
    report = analyze_resource_conflicts(SOURCE)
    access = next(a for a in report.accesses_for("write_token") if a.resource == "env:TOKEN")
    assert access.evidence == "os.environ[...]"
    assert access.kind == "env"
    assert access.line > 0


def test_report_is_deterministic_and_roundtrips() -> None:
    first = analyze_resource_conflicts(SOURCE)
    second = analyze_resource_conflicts(SOURCE)
    assert first.to_dict() == second.to_dict()
    assert first.digest == second.digest
    restored = ConflictReport.from_json(first.to_json())
    assert restored.to_dict() == first.to_dict()
    assert restored.digest == first.digest
    restored.validate()


def test_source_digest_tracks_source_changes() -> None:
    first = analyze_resource_conflicts(SOURCE)
    second = analyze_resource_conflicts(SOURCE + "\ndef extra():\n    return 1\n")
    assert first.source_digest != second.source_digest
    assert first.digest != second.digest


def test_empty_source_has_no_accesses_and_no_conflicts() -> None:
    report = analyze_resource_conflicts("")
    assert report.accesses == ()
    assert report.conflicts == ()
    assert report.resources() == ()
    report.validate()


def test_invalid_kind_mode_and_severity_are_rejected() -> None:
    with pytest.raises(ValueError, match="resource kind"):
        ResourceAccess(resource="disk:x", kind="disk", mode="read", symbol="f")
    with pytest.raises(ValueError, match="access mode"):
        ResourceAccess(resource="env:X", kind="env", mode="append", symbol="f")
    with pytest.raises(ValueError, match="severity"):
        ResourceConflict(
            resource="env:X", kind="env", symbols=("a", "b"), modes=("read", "write"), severity="maybe"
        )
    with pytest.raises(ValueError, match="at least two symbols"):
        ResourceConflict(resource="env:X", kind="env", symbols=("a",), modes=("read",), severity="shared-read")


def test_unsupported_schema_is_rejected() -> None:
    with pytest.raises(ValueError, match="schema"):
        ConflictReport(accesses=(), conflicts=(), schema="code2logic.conflicts/v0")
    with pytest.raises(ValueError, match="schema"):
        ConflictReport.from_dict({"schema": "legacy/v1", "accesses": [], "conflicts": []})


def test_conflict_for_unknown_resource_is_rejected() -> None:
    conflict = ResourceConflict(
        resource="env:MISSING", kind="env", symbols=("a", "b"), modes=("read",), severity="shared-read"
    )
    with pytest.raises(ValueError, match="unknown resource"):
        ConflictReport(accesses=(), conflicts=(conflict,)).validate()

