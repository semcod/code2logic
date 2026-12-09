"""Public data-flow graph (DFG) model for Code2Logic.

Schema: ``code2logic.dfg/v1``.

The module exposes a stable, versioned and JSON-serializable contract that
downstream pipeline tools build on (typed argument bindings in Code2Graph,
DockURI pipeline DAG contracts, TwinPilot differential checks). It is derived
from the Python AST only, so it has no optional third-party dependencies.

Entities
--------
``DataFlowGraph``
    Ordered collection of ``FunctionDataFlow`` symbols, one per function or
    method (methods use the ``Class.method`` qualified symbol).
``FunctionDataFlow``
    Symbol-local nodes (named values) and directed edges (data dependencies).
``DataFlowNode``
    A named value: parameter, local, global, attribute, call result, constant,
    predicate or return slot.
``DataFlowEdge``
    A directional dependency: ``def`` (value produced), ``use``/``argument``
    (value consumed), ``call`` (callee link), ``return`` (value returned).

Invariants
----------
* Node ids are deterministic for identical sources: ``<symbol>::<kind>:<name>:<n>``.
* Every edge endpoint resolves to a node of the same function, except the
  single constant sentinel node ``<symbol>::const``.
* ``to_dict()``/``from_dict()`` round-trips without loss and preserves the
  ``digest`` of every symbol and of the whole graph.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Sequence

SCHEMA = "code2logic.dfg/v1"

NODE_KINDS = (
    "parameter",
    "local",
    "global",
    "attribute",
    "call",
    "constant",
    "predicate",
    "return",
)

EDGE_KINDS = ("def", "use", "argument", "call", "return")


def canonical_digest(payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 digest of a JSON-compatible payload."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DataFlowNode:
    """A named value inside one function scope."""

    id: str
    kind: str
    name: str
    scope: str
    line: int = 0
    value_shape: str = ""

    def __post_init__(self) -> None:
        if self.kind not in NODE_KINDS:
            raise ValueError(f"unsupported DFG node kind: {self.kind!r}")
        if not self.id:
            raise ValueError("DFG node id must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "scope": self.scope,
            "line": self.line,
            "value_shape": self.value_shape,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DataFlowNode":
        return cls(
            id=str(data["id"]),
            kind=str(data["kind"]),
            name=str(data["name"]),
            scope=str(data["scope"]),
            line=int(data.get("line", 0)),
            value_shape=str(data.get("value_shape", "")),
        )


@dataclass(frozen=True)
class DataFlowEdge:
    """A directed data dependency between two nodes of one function scope."""

    source: str
    target: str
    kind: str
    label: str = ""
    line: int = 0

    def __post_init__(self) -> None:
        if self.kind not in EDGE_KINDS:
            raise ValueError(f"unsupported DFG edge kind: {self.kind!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "kind": self.kind,
            "label": self.label,
            "line": self.line,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DataFlowEdge":
        return cls(
            source=str(data["source"]),
            target=str(data["target"]),
            kind=str(data["kind"]),
            label=str(data.get("label", "")),
            line=int(data.get("line", 0)),
        )



@dataclass(frozen=True)
class FunctionDataFlow:
    """Symbol-local data-flow graph for one function or method."""

    symbol: str
    parameters: tuple[str, ...]
    returns: tuple[str, ...]
    nodes: tuple[DataFlowNode, ...]
    edges: tuple[DataFlowEdge, ...]
    line: int = 0

    @property
    def node_ids(self) -> frozenset[str]:
        return frozenset(node.id for node in self.nodes)

    def node(self, node_id: str) -> DataFlowNode:
        for candidate in self.nodes:
            if candidate.id == node_id:
                return candidate
        raise KeyError(node_id)

    def producers(self, node_id: str) -> tuple[str, ...]:
        """Return sources that define ``node_id`` (direct data producers)."""

        return tuple(
            edge.source
            for edge in self.edges
            if edge.target == node_id and edge.kind in ("def", "return", "call", "argument")
        )

    def consumers(self, node_id: str) -> tuple[str, ...]:
        return tuple(edge.target for edge in self.edges if edge.source == node_id)

    def validate(self) -> None:
        ids = self.node_ids
        for edge in self.edges:
            if edge.source not in ids:
                raise ValueError(f"{self.symbol}: edge source {edge.source!r} is not a node")
            if edge.target not in ids:
                raise ValueError(f"{self.symbol}: edge target {edge.target!r} is not a node")

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "line": self.line,
            "parameters": list(self.parameters),
            "returns": list(self.returns),
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "FunctionDataFlow":
        result = cls(
            symbol=str(data["symbol"]),
            line=int(data.get("line", 0)),
            parameters=tuple(str(p) for p in data.get("parameters", ())),
            returns=tuple(str(r) for r in data.get("returns", ())),
            nodes=tuple(DataFlowNode.from_dict(n) for n in data.get("nodes", ())),
            edges=tuple(DataFlowEdge.from_dict(e) for e in data.get("edges", ())),
        )
        result.validate()
        return result

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())


@dataclass(frozen=True)
class DataFlowGraph:
    """Public, serializable data-flow graph of a whole module."""

    functions: tuple[FunctionDataFlow, ...]
    schema: str = SCHEMA
    source_digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise ValueError(f"unsupported DFG schema: {self.schema!r}")

    def __iter__(self) -> Iterator[FunctionDataFlow]:
        return iter(self.functions)

    def __len__(self) -> int:
        return len(self.functions)

    def symbols(self) -> tuple[str, ...]:
        return tuple(function.symbol for function in self.functions)

    def function(self, symbol: str) -> FunctionDataFlow:
        for candidate in self.functions:
            if candidate.symbol == symbol:
                return candidate
        raise KeyError(symbol)

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def validate(self) -> None:
        for function in self.functions:
            function.validate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "source_digest": self.source_digest,
            "functions": [function.to_dict() for function in self.functions],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DataFlowGraph":
        graph = cls(
            schema=str(data.get("schema", "")),
            source_digest=str(data.get("source_digest", "")),
            functions=tuple(FunctionDataFlow.from_dict(f) for f in data.get("functions", ())),
        )
        graph.validate()
        return graph

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, payload: str) -> "DataFlowGraph":
        return cls.from_dict(json.loads(payload))


class _FunctionBuilder:
    """Accumulate deterministic nodes and edges for one function scope."""

    def __init__(self, symbol: str, line: int) -> None:
        self.symbol = symbol
        self.line = line
        self.nodes: list[DataFlowNode] = []
        self.edges: list[DataFlowEdge] = []
        self.parameters: list[str] = []
        self.returns: list[str] = []
        self._ordinals: dict[tuple[str, str], int] = {}
        self._known: dict[str, str] = {}
        self._const_id = self._create("constant", "$const", line)

    # -- primitives -----------------------------------------------------
    def _create(self, kind: str, name: str, line: int, value_shape: str = "") -> str:
        key = (kind, name)
        ordinal = self._ordinals.get(key, 0)
        self._ordinals[key] = ordinal + 1
        node_id = f"{self.symbol}::{kind}:{name}:{ordinal}"
        self.nodes.append(
            DataFlowNode(
                id=node_id,
                kind=kind,
                name=name,
                scope=self.symbol,
                line=line,
                value_shape=value_shape,
            )
        )
        return node_id

    def _declare(self, name: str, kind: str, line: int, value_shape: str = "") -> str:
        existing = self._known.get(name)
        if existing is not None:
            return existing
        node_id = self._create(kind, name, line, value_shape)
        self._known[name] = node_id
        return node_id

    def _resolve(self, name: str, line: int) -> str:
        return self._known.get(name) or self._declare(name, "global", line)

    def _link(self, source: str, target: str, kind: str, label: str = "", line: int = 0) -> None:
        if source == target:
            return
        edge = DataFlowEdge(source=source, target=target, kind=kind, label=label, line=line)
        if edge not in self.edges:
            self.edges.append(edge)

    # -- expression resolution ------------------------------------------
    def sources(self, expr: ast.AST | None, line: int) -> tuple[str, ...]:
        """Return node ids of values read by ``expr``."""

        if expr is None:
            return ()
        if isinstance(expr, ast.Name):
            return (self._resolve(expr.id, line),)
        if isinstance(expr, ast.Constant):
            return (self._const_id,)
        if isinstance(expr, ast.Attribute):
            base = self.sources(expr.value, line)
            rendered = ast.unparse(expr)
            target = self._declare(rendered, "attribute", line, rendered)
            for source in base:
                self._link(source, target, "use", "base", line)
            return (target,)
        if isinstance(expr, ast.Call):
            callee = ast.unparse(expr.func)
            call_id = self._create("call", callee, line, ast.unparse(expr)[:120])
            for position, argument in enumerate(expr.args):
                for source in self.sources(argument, line):
                    self._link(source, call_id, "argument", f"arg{position}", line)
            for keyword in expr.keywords:
                label = f"kw:{keyword.arg}" if keyword.arg else "kw:**"
                for source in self.sources(keyword.value, line):
                    self._link(source, call_id, "argument", label, line)
            return (call_id,)
        collected: list[str] = []
        for child in ast.iter_child_nodes(expr):
            if isinstance(child, (ast.expr, ast.comprehension)):
                for source in self.sources(child, line):
                    if source not in collected:
                        collected.append(source)
        return tuple(collected)

    # -- statement walking ----------------------------------------------
    def _bind_target(self, target: ast.AST, sources: Sequence[str], label: str, line: int) -> None:
        if isinstance(target, ast.Name):
            node_id = self._declare(target.id, "local", line)
            for source in sources:
                self._link(source, node_id, "def", label, line)
            return
        for node_id in self.sources(target, line):
            for source in sources:
                self._link(source, node_id, "def", label or "mutate", line)

    def walk(self, statements: Sequence[ast.stmt]) -> None:
        for stmt in statements:
            line = getattr(stmt, "lineno", 0)
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue  # collected as separate symbols
            if isinstance(stmt, ast.Assign):
                sources = self.sources(stmt.value, line)
                for target in stmt.targets:
                    self._bind_target(target, sources, "", line)
            elif isinstance(stmt, ast.AnnAssign):
                sources = self.sources(stmt.value, line) if stmt.value is not None else ()
                self._bind_target(stmt.target, sources, "", line)
            elif isinstance(stmt, ast.AugAssign):
                current = self.sources(stmt.target, line)
                sources = tuple(dict.fromkeys(current + self.sources(stmt.value, line)))
                self._bind_target(stmt.target, sources, f"aug:{type(stmt.op).__name__}", line)
            elif isinstance(stmt, ast.Return):
                node_id = self._create("return", "return", line)
                for source in self.sources(stmt.value, line):
                    self._link(source, node_id, "return", "", line)
                self.returns.append(node_id)
            elif isinstance(stmt, (ast.If, ast.While)):
                predicate = self._create(
                    "predicate",
                    f"{type(stmt.test).__name__}@{line}",
                    line,
                    ast.unparse(stmt.test)[:120],
                )
                for source in self.sources(stmt.test, line):
                    self._link(source, predicate, "use", "test", line)
                self.walk(stmt.body)
                self.walk(stmt.orelse)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                sources = self.sources(stmt.iter, line)
                self._bind_target(stmt.target, sources, "iterate", line)
                self.walk(stmt.body)
                self.walk(stmt.orelse)
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    sources = self.sources(item.context_expr, line)
                    if item.optional_vars is not None:
                        self._bind_target(item.optional_vars, sources, "context", line)
                self.walk(stmt.body)
            elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                self.walk(stmt.body)
                for handler in stmt.handlers:
                    if handler.name:
                        node_id = self._declare(handler.name, "local", getattr(handler, "lineno", line))
                        self._link(self._const_id, node_id, "def", "exception", line)
                    self.walk(handler.body)
                self.walk(stmt.orelse)
                self.walk(stmt.finalbody)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                self.sources(stmt.value, line)

    def finish(self) -> FunctionDataFlow:
        return FunctionDataFlow(
            symbol=self.symbol,
            line=self.line,
            parameters=tuple(self.parameters),
            returns=tuple(self.returns),
            nodes=tuple(self.nodes),
            edges=tuple(self.edges),
        )


def _parameter_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    args = node.args
    names = [a.arg for a in getattr(args, "posonlyargs", [])]
    names += [a.arg for a in args.args]
    if args.vararg:
        names.append(args.vararg.arg)
    names += [a.arg for a in args.kwonlyargs]
    if args.kwarg:
        names.append(args.kwarg.arg)
    return names


def data_flow_for_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    symbol: str | None = None,
) -> FunctionDataFlow:
    """Build the symbol-local DFG of a single ``def``/``async def`` node."""

    resolved = symbol or node.name
    line = getattr(node, "lineno", 0)
    builder = _FunctionBuilder(resolved, line)
    for name in _parameter_names(node):
        builder.parameters.append(builder._declare(name, "parameter", line))
    builder.walk(node.body)
    return builder.finish()


def _collect_symbols(
    body: Sequence[ast.stmt], prefix: str = ""
) -> Iterator[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]]:
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            yield from _collect_symbols(stmt.body, prefix=f"{prefix}{stmt.name}.")
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield stmt, f"{prefix}{stmt.name}"


def build_data_flow(source: str, filename: str = "<memory>") -> DataFlowGraph:
    """Parse ``source`` and return its public data-flow graph.

    ``filename`` is used for parse errors only; it never affects ids.
    """

    tree = ast.parse(source, filename=filename)
    functions = tuple(
        data_flow_for_function(node, symbol) for node, symbol in _collect_symbols(tree.body)
    )
    return DataFlowGraph(
        functions=functions,
        source_digest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )

