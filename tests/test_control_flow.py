"""Tests for control-flow extraction — schema code2logic.control_flow/v1 (PIPE-007)."""

import pytest

from code2logic.control_flow import (
    SCHEMA,
    Condition,
    ControlFlowReport,
    Loop,
    SymbolControlFlow,
    extract_control_flow,
)

SOURCE = '''
def branchy(flag):
    if flag:
        return 1
    elif not flag:
        return 2
    else:
        return 3


def loop_for(values):
    total = 0
    for value in values:
        if value < 0:
            continue
        total += value
        if total > 10:
            break
    else:
        total = -1
    return total


def loop_while(items):
    while items:
        items.pop()
    return items


def nested(matrix):
    count = 0
    for row in matrix:
        for cell in row:
            count += cell
    return count


def asserts(value):
    assert value > 0, "positive"
    return value


def ternary(value):
    return 1 if value else 0


def comprehension(values):
    return [v * 2 for v in values if v]


def handles(path):
    try:
        with open(path) as handle:
            return handle.read()
    except OSError:
        return ""


class Worker:
    def run(self, flag):
        if flag:
            return "yes"
        return "no"
'''


def test_schema_is_versioned() -> None:
    assert SCHEMA == "code2logic.control_flow/v1"


def test_if_and_elif_are_extracted_with_branch_counts() -> None:
    report = extract_control_flow(SOURCE)
    conditions = report.symbol("branchy").conditions
    assert [item.kind for item in conditions] == ["if", "elif"]
    assert conditions[0].expression == "flag"
    assert conditions[0].branch_count == 2
    assert conditions[1].expression == "not flag"
    assert conditions[1].branch_count == 2


def test_for_loop_captures_target_iterable_and_flags() -> None:
    loop = next(item for item in extract_control_flow(SOURCE).symbol("loop_for").loops)
    assert loop.kind == "for"
    assert loop.target == "value"
    assert loop.iterable == "values"
    assert loop.has_continue is True
    assert loop.has_break is True
    assert loop.has_else is True


def test_while_loop_is_extracted() -> None:
    loop = next(item for item in extract_control_flow(SOURCE).symbol("loop_while").loops)
    assert loop.kind == "while"
    assert loop.iterable == "items"
    assert loop.has_else is False


def test_nested_loops_report_depth() -> None:
    symbol = extract_control_flow(SOURCE).symbol("nested")
    assert [item.depth for item in symbol.loops] == [1, 2]
    assert symbol.max_loop_depth == 2


def test_assert_ternary_comprehension_and_except_are_conditions_or_loops() -> None:
    report = extract_control_flow(SOURCE)
    assert report.symbol("asserts").conditions[0].kind == "assert"
    assert report.symbol("asserts").conditions[0].expression == "value > 0"
    ternary = report.symbol("ternary").conditions[0]
    assert ternary.kind == "ternary"
    assert ternary.branch_count == 2
    loop = report.symbol("comprehension").loops[0]
    assert loop.kind == "comprehension"
    assert loop.iterable == "values"
    handler = report.symbol("handles").conditions[0]
    assert handler.kind == "except"
    assert handler.expression == "OSError"


def test_methods_use_qualified_symbols() -> None:
    report = extract_control_flow(SOURCE)
    assert "Worker.run" in report.names()
    assert report.symbol("Worker.run").conditions[0].kind == "if"


def test_complexity_estimate_counts_decisions_and_loops() -> None:
    report = extract_control_flow(SOURCE)
    branchy = report.symbol("branchy")
    assert len(branchy.conditions) == 2 and not branchy.loops
    assert branchy.cyclomatic_complexity == 3
    loop_for = report.symbol("loop_for")
    assert loop_for.cyclomatic_complexity == 1 + len(loop_for.conditions) + len(loop_for.loops)
    assert loop_for.cyclomatic_complexity == 4


def test_report_helpers_partition_symbols() -> None:
    report = extract_control_flow(SOURCE)
    assert "loop_for" in report.with_loops()
    assert "branchy" in report.branching()
    assert "ternary" in report.branching()
    assert "handles" in report.branching()


def test_report_is_deterministic_and_roundtrips() -> None:
    first = extract_control_flow(SOURCE)
    second = extract_control_flow(SOURCE)
    assert first.to_dict() == second.to_dict()
    assert first.digest == second.digest
    restored = ControlFlowReport.from_json(first.to_json())
    assert restored.to_dict() == first.to_dict()
    assert restored.digest == first.digest
    restored.validate()


def test_source_digest_tracks_source_changes() -> None:
    first = extract_control_flow(SOURCE)
    second = extract_control_flow(SOURCE + "\ndef extra():\n    return 1\n")
    assert first.source_digest != second.source_digest
    assert first.digest != second.digest


def test_empty_source_yields_empty_report() -> None:
    report = extract_control_flow("")
    assert len(report) == 0
    assert report.names() == ()
    report.validate()


def test_invalid_kinds_and_schema_are_rejected() -> None:
    with pytest.raises(ValueError, match="condition kind"):
        Condition(symbol="f", kind="switch", expression="x")
    with pytest.raises(ValueError, match="branch_count"):
        Condition(symbol="f", kind="if", expression="x", branch_count=0)
    with pytest.raises(ValueError, match="loop kind"):
        Loop(symbol="f", kind="foreach", target="x", iterable="xs")
    with pytest.raises(ValueError, match="loop depth"):
        Loop(symbol="f", kind="for", target="x", iterable="xs", depth=0)
    with pytest.raises(ValueError, match="schema"):
        ControlFlowReport(symbols=(), schema="code2logic.control_flow/v0")
    with pytest.raises(ValueError, match="schema"):
        ControlFlowReport.from_dict({"schema": "legacy/v1", "symbols": []})


def test_mismatched_symbol_and_duplicates_are_rejected() -> None:
    foreign = Condition(symbol="other", kind="if", expression="x")
    with pytest.raises(ValueError, match="belongs to"):
        SymbolControlFlow(symbol="f", conditions=(foreign,)).validate()
    symbol = SymbolControlFlow(symbol="f")
    with pytest.raises(ValueError, match="duplicate symbol"):
        ControlFlowReport(symbols=(symbol, symbol)).validate()


def test_from_dict_restores_evidence() -> None:
    payload = extract_control_flow(SOURCE).symbol("loop_for").to_dict()
    restored = SymbolControlFlow.from_dict(payload)
    assert restored.max_loop_depth == 1
    assert restored.loops[0].has_break is True
    assert restored.conditions[0].kind == "if"

