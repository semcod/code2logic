"""Tests for the public data-flow graph (DFG) model — schema code2logic.dfg/v1."""

import ast

import pytest

from code2logic.data_flow import (
    SCHEMA,
    DataFlowEdge,
    DataFlowGraph,
    DataFlowNode,
    FunctionDataFlow,
    build_data_flow,
    data_flow_for_function,
)

CHAIN = """
def chain(x, y):
    total = x + y
    doubled = total * 2
    return doubled
"""


def test_schema_constant_is_versioned() -> None:
    assert SCHEMA == "code2logic.dfg/v1"


def test_parameters_are_nodes_and_values_flow() -> None:
    graph = build_data_flow(CHAIN)
    fn = graph.function("chain")
    kinds = {node.name: node.kind for node in fn.nodes}
    assert kinds["x"] == "parameter"
    assert kinds["y"] == "parameter"
    assert kinds["total"] == "local"
    assert kinds["doubled"] == "local"

    total_id = next(node.id for node in fn.nodes if node.name == "total")
    doubled_id = next(node.id for node in fn.nodes if node.name == "doubled")
    producers = fn.producers(doubled_id)
    assert total_id in producers
    assert doubled_id in fn.consumers(total_id)


def test_return_node_collects_returned_value() -> None:
    fn = build_data_flow(CHAIN).function("chain")
    assert len(fn.returns) == 1
    return_node = fn.node(fn.returns[0])
    assert return_node.kind == "return"
    doubled_id = next(node.id for node in fn.nodes if node.name == "doubled")
    assert doubled_id in fn.producers(fn.returns[0])


def test_tracked_parameters_expose_stable_ids() -> None:
    fn = build_data_flow(CHAIN).function("chain")
    assert len(fn.parameters) == 2
    assert all(fn.node(pid).kind == "parameter" for pid in fn.parameters)


def test_call_node_binds_arguments_with_labels() -> None:
    source = """
def caller(a, b):
    result = compute(a, key=b)
    return result
"""
    fn = build_data_flow(source).function("caller")
    call = next(node for node in fn.nodes if node.kind == "call")
    assert call.name == "compute"
    labels = {edge.label for edge in fn.edges if edge.target == call.id}
    assert {"arg0", "kw:key"} <= labels


def test_attribute_reads_keep_base_dependency() -> None:
    source = """
def reader(item):
    value = item.name
    return value
"""
    fn = build_data_flow(source).function("reader")
    attribute = next(node for node in fn.nodes if node.kind == "attribute")
    assert attribute.name == "item.name"
    base_edges = [edge for edge in fn.edges if edge.target == attribute.id]
    assert [edge.label for edge in base_edges] == ["base"]


def test_predicates_capture_test_dependencies() -> None:
    source = """
def decide(flag, left, right):
    if flag:
        return left
    while right:
        right = right - 1
    return right
"""
    fn = build_data_flow(source).function("decide")
    predicates = [node for node in fn.nodes if node.kind == "predicate"]
    assert len(predicates) == 2
    for predicate in predicates:
        assert any(edge.target == predicate.id and edge.kind == "use" for edge in fn.edges)


def test_for_loop_and_aug_assign_labels() -> None:
    source = """
def accumulate(numbers):
    total = 0
    for number in numbers:
        total += number
    return total
"""
    fn = build_data_flow(source).function("accumulate")
    labels = {edge.label for edge in fn.edges}
    assert "iterate" in labels
    assert "aug:Add" in labels


def test_methods_get_qualified_symbols() -> None:
    source = """
class Service:
    def handle(self, payload):
        return payload

    async def stream(self, queue):
        return queue
"""
    graph = build_data_flow(source)
    assert "Service.handle" in graph.symbols()
    assert "Service.stream" in graph.symbols()


def test_graph_is_deterministic() -> None:
    first = build_data_flow(CHAIN)
    second = build_data_flow(CHAIN)
    assert first.to_dict() == second.to_dict()
    assert first.digest == second.digest
    assert first.function("chain").digest == second.function("chain").digest


def test_source_digest_tracks_source_change() -> None:
    first = build_data_flow(CHAIN)
    second = build_data_flow(CHAIN + "\ndef extra():\n    return 1\n")
    assert first.source_digest != second.source_digest
    assert first.digest != second.digest


def test_json_roundtrip_preserves_digest() -> None:
    graph = build_data_flow(CHAIN)
    restored = DataFlowGraph.from_json(graph.to_json())
    assert restored.to_dict() == graph.to_dict()
    assert restored.digest == graph.digest
    restored.validate()


def test_empty_source_yields_empty_graph() -> None:
    graph = build_data_flow("")
    assert len(graph) == 0
    assert graph.symbols() == ()
    graph.validate()


def test_data_flow_for_function_uses_explicit_symbol() -> None:
    tree = ast.parse("def inner(value):\n    return value\n")
    node = tree.body[0]
    fn = data_flow_for_function(node, symbol="pkg.module.inner")
    assert fn.symbol == "pkg.module.inner"
    assert fn.parameters



def test_validate_rejects_dangling_edge() -> None:
    node = DataFlowNode(id="f::local:a:0", kind="local", name="a", scope="f")
    fn = FunctionDataFlow(
        symbol="f",
        parameters=(),
        returns=(),
        nodes=(node,),
        edges=(DataFlowEdge(source="f::local:missing:0", target=node.id, kind="def"),),
    )
    with pytest.raises(ValueError, match="is not a node"):
        fn.validate()


def test_unknown_node_kind_is_rejected() -> None:
    with pytest.raises(ValueError, match="node kind"):
        DataFlowNode(id="f::x", kind="mystery", name="x", scope="f")


def test_unknown_edge_kind_and_schema_are_rejected() -> None:
    with pytest.raises(ValueError, match="edge kind"):
        DataFlowEdge(source="a", target="b", kind="teleport")
    with pytest.raises(ValueError, match="schema"):
        DataFlowGraph(functions=(), schema="code2logic.dfg/v0")


def test_from_dict_requires_supported_schema() -> None:
    with pytest.raises(ValueError, match="schema"):
        DataFlowGraph.from_dict({"schema": "legacy/v1", "functions": []})
