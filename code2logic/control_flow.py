"""Public control-flow extraction for Code2Logic.

Schema: ``code2logic.control_flow/v1``.

Conditions and loops are the parts of a symbol that decide *whether* and *how
often* work happens. Downstream pipeline tooling needs them as data (wave
scheduling, side-effect gating, composition contracts), not as raw AST nodes, so
this module extracts a small, stable, JSON-serializable model:

``Condition``
    ``if`` / ``elif`` / ``while`` test, ``assert``, ternary (``IfExp``),
    ``except`` handler and ``match`` guard, with the expression text and branch
    count.
``Loop``
    ``for`` / ``while`` / comprehension, with target, iterable, nesting depth and
    ``break`` / ``continue`` / ``else`` evidence.
``SymbolControlFlow``
    Per-symbol conditions, loops, estimated cyclomatic complexity and maximum
    loop depth.
``ControlFlowReport``
    Whole-module report with deterministic ordering, digests and validation.

The complexity value is an explicit *estimate* (1 + conditions + loops); it is
not a replacement for a measured cyclomatic-complexity tool.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterator, List, Mapping, Optional, Sequence, Tuple

SCHEMA = "code2logic.control_flow/v1"

CONDITION_KINDS = ("if", "elif", "while", "assert", "ternary", "except", "match_guard")
LOOP_KINDS = ("for", "while", "comprehension")


def canonical_digest(payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 digest of a JSON-compatible payload."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Condition:
    """One decision point inside a symbol."""

    symbol: str
    kind: str
    expression: str
    line: int = 0
    branch_count: int = 1
    negated: bool = False

    def __post_init__(self) -> None:
        if self.kind not in CONDITION_KINDS:
            raise ValueError(f"unsupported condition kind: {self.kind!r}")
        if self.branch_count < 1:
            raise ValueError("branch_count must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "kind": self.kind,
            "expression": self.expression,
            "line": self.line,
            "branch_count": self.branch_count,
            "negated": self.negated,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Condition":
        return cls(
            symbol=str(data["symbol"]),
            kind=str(data["kind"]),
            expression=str(data["expression"]),
            line=int(data.get("line", 0)),
            branch_count=int(data.get("branch_count", 1)),
            negated=bool(data.get("negated", False)),
        )


@dataclass(frozen=True)
class Loop:
    """One iteration construct inside a symbol."""

    symbol: str
    kind: str
    target: str
    iterable: str
    line: int = 0
    depth: int = 1
    has_break: bool = False
    has_continue: bool = False
    has_else: bool = False

    def __post_init__(self) -> None:
        if self.kind not in LOOP_KINDS:
            raise ValueError(f"unsupported loop kind: {self.kind!r}")
        if self.depth < 1:
            raise ValueError("loop depth must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "kind": self.kind,
            "target": self.target,
            "iterable": self.iterable,
            "line": self.line,
            "depth": self.depth,
            "has_break": self.has_break,
            "has_continue": self.has_continue,
            "has_else": self.has_else,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Loop":
        return cls(
            symbol=str(data["symbol"]),
            kind=str(data["kind"]),
            target=str(data["target"]),
            iterable=str(data["iterable"]),
            line=int(data.get("line", 0)),
            depth=int(data.get("depth", 1)),
            has_break=bool(data.get("has_break", False)),
            has_continue=bool(data.get("has_continue", False)),
            has_else=bool(data.get("has_else", False)),
        )


@dataclass(frozen=True)
class SymbolControlFlow:
    """Extracted conditions and loops of one function or method."""

    symbol: str
    conditions: Tuple[Condition, ...] = ()
    loops: Tuple[Loop, ...] = ()
    line: int = 0

    @property
    def cyclomatic_complexity(self) -> int:
        """Estimated complexity: one path plus one per decision and loop."""

        return 1 + len(self.conditions) + len(self.loops)

    @property
    def max_loop_depth(self) -> int:
        return max((loop.depth for loop in self.loops), default=0)

    def validate(self) -> None:
        for item in (*self.conditions, *self.loops):
            if item.symbol != self.symbol:
                raise ValueError(f"{self.symbol}: item belongs to {item.symbol!r}")

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "line": self.line,
            "cyclomatic_complexity": self.cyclomatic_complexity,
            "max_loop_depth": self.max_loop_depth,
            "conditions": [item.to_dict() for item in self.conditions],
            "loops": [item.to_dict() for item in self.loops],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SymbolControlFlow":
        result = cls(
            symbol=str(data["symbol"]),
            line=int(data.get("line", 0)),
            conditions=tuple(Condition.from_dict(item) for item in data.get("conditions", ())),
            loops=tuple(Loop.from_dict(item) for item in data.get("loops", ())),
        )
        result.validate()
        return result


@dataclass(frozen=True)
class ControlFlowReport:
    """Module-level control-flow report."""

    symbols: Tuple[SymbolControlFlow, ...]
    schema: str = SCHEMA
    source_digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise ValueError(f"unsupported control-flow schema: {self.schema!r}")

    def __iter__(self) -> Iterator[SymbolControlFlow]:
        return iter(self.symbols)

    def __len__(self) -> int:
        return len(self.symbols)

    def names(self) -> Tuple[str, ...]:
        return tuple(symbol.symbol for symbol in self.symbols)

    def symbol(self, name: str) -> SymbolControlFlow:
        for candidate in self.symbols:
            if candidate.symbol == name:
                return candidate
        raise KeyError(name)

    def with_loops(self) -> Tuple[str, ...]:
        return tuple(symbol.symbol for symbol in self.symbols if symbol.loops)

    def branching(self) -> Tuple[str, ...]:
        return tuple(symbol.symbol for symbol in self.symbols if symbol.conditions)

    def validate(self) -> None:
        seen = set()
        for symbol in self.symbols:
            if symbol.symbol in seen:
                raise ValueError(f"duplicate symbol in report: {symbol.symbol!r}")
            seen.add(symbol.symbol)
            symbol.validate()

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "source_digest": self.source_digest,
            "symbols": [symbol.to_dict() for symbol in self.symbols],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ControlFlowReport":
        report = cls(
            schema=str(data.get("schema", "")),
            source_digest=str(data.get("source_digest", "")),
            symbols=tuple(SymbolControlFlow.from_dict(item) for item in data.get("symbols", ())),
        )
        report.validate()
        return report

    def to_json(self, *, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, payload: str) -> "ControlFlowReport":
        return cls.from_dict(json.loads(payload))



def _text(node: Optional[ast.AST], limit: int = 160) -> str:
    if node is None:
        return ""
    try:
        rendered = ast.unparse(node)
    except Exception:  # pragma: no cover - defensive for exotic nodes
        return ""
    return " ".join(rendered.split())[:limit]


def _loop_flags(body: Sequence[ast.stmt]) -> Tuple[bool, bool]:
    """Detect ``break``/``continue`` owned by this loop (nested loops excluded)."""

    has_break = False
    has_continue = False

    def visit(node: ast.AST) -> None:
        nonlocal has_break, has_continue
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.For, ast.AsyncFor, ast.While, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(child, ast.Break):
                has_break = True
            elif isinstance(child, ast.Continue):
                has_continue = True
            visit(child)

    for stmt in body:
        if isinstance(stmt, ast.Break):
            has_break = True
        elif isinstance(stmt, ast.Continue):
            has_continue = True
        else:
            visit(stmt)
    return has_break, has_continue


class _Collector:
    def __init__(self, symbol: str, line: int) -> None:
        self.symbol = symbol
        self.line = line
        self.conditions: List[Condition] = []
        self.loops: List[Loop] = []

    def _condition(self, kind: str, expression: str, line: int, branches: int = 1, negated: bool = False) -> None:
        self.conditions.append(
            Condition(
                symbol=self.symbol,
                kind=kind,
                expression=expression,
                line=line,
                branch_count=branches,
                negated=negated,
            )
        )

    def _loop(self, kind: str, target: str, iterable: str, line: int, depth: int,
              body: Sequence[ast.stmt] = (), has_else: bool = False) -> None:
        has_break, has_continue = _loop_flags(body)
        self.loops.append(
            Loop(
                symbol=self.symbol,
                kind=kind,
                target=target,
                iterable=iterable,
                line=line,
                depth=depth,
                has_break=has_break,
                has_continue=has_continue,
                has_else=has_else,
            )
        )

    def _expressions(self, node: ast.AST, depth: int) -> None:
        for child in ast.walk(node):
            if isinstance(child, ast.IfExp):
                self._condition("ternary", _text(child.test), getattr(child, "lineno", 0), 2)
            elif isinstance(child, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                if child.generators:
                    generator = child.generators[0]
                    self._loop(
                        "comprehension",
                        _text(generator.target),
                        _text(generator.iter),
                        getattr(child, "lineno", 0),
                        depth + 1,
                    )
                    for nested in child.generators[1:]:
                        self._loop(
                            "comprehension",
                            _text(nested.target),
                            _text(nested.iter),
                            getattr(child, "lineno", 0),
                            depth + 2,
                        )

    def walk(self, statements: Sequence[ast.stmt], depth: int = 0, kind: Optional[str] = None) -> None:
        for stmt in statements:
            line = getattr(stmt, "lineno", 0)
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(stmt, ast.If):
                orelse = stmt.orelse
                branches = 1 + (1 if orelse else 0)
                self._condition(kind or "if", _text(stmt.test), line, branches)
                self.walk(stmt.body, depth)
                if len(orelse) == 1 and isinstance(orelse[0], ast.If):
                    self.walk([orelse[0]], depth, kind="elif")
                else:
                    self.walk(orelse, depth)
            elif isinstance(stmt, ast.While):
                self._condition("while", _text(stmt.test), line, 1 + (1 if stmt.orelse else 0))
                self._loop("while", "", _text(stmt.test), line, depth + 1, stmt.body, bool(stmt.orelse))
                self.walk(stmt.body, depth + 1)
                self.walk(stmt.orelse, depth)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                self._loop(
                    "for", _text(stmt.target), _text(stmt.iter), line, depth + 1, stmt.body, bool(stmt.orelse)
                )
                self.walk(stmt.body, depth + 1)
                self.walk(stmt.orelse, depth)
            elif isinstance(stmt, ast.Assert):
                self._condition("assert", _text(stmt.test), line)
            elif isinstance(stmt, (ast.Try, getattr(ast, "TryStar", ast.Try))):
                self.walk(stmt.body, depth)
                for handler in stmt.handlers:
                    self._condition("except", _text(handler.type), getattr(handler, "lineno", line))
                    self.walk(handler.body, depth)
                self.walk(stmt.orelse, depth)
                self.walk(stmt.finalbody, depth)
            elif hasattr(ast, "Match") and isinstance(stmt, ast.Match):
                for case in stmt.cases:
                    if case.guard is not None:
                        self._condition("match_guard", _text(case.guard), getattr(case, "lineno", line))
                    self.walk(case.body, depth)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return, ast.Expr, ast.With, ast.AsyncWith)):
                self._expressions(stmt, depth)
                if isinstance(stmt, (ast.With, ast.AsyncWith)):
                    self.walk(stmt.body, depth)



def _symbols(body: Sequence[ast.stmt], prefix: str = "") -> Iterator[Tuple[ast.AST, str]]:
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            yield from _symbols(stmt.body, prefix=f"{prefix}{stmt.name}.")
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield stmt, f"{prefix}{stmt.name}"


def extract_control_flow(source: str, filename: str = "<memory>") -> ControlFlowReport:
    """Return the conditions/loops report of every symbol declared in ``source``."""

    tree = ast.parse(source, filename=filename)
    symbols: List[SymbolControlFlow] = []
    for node, symbol in _symbols(tree.body):
        collector = _Collector(symbol, getattr(node, "lineno", 0))
        collector.walk(node.body)
        item = SymbolControlFlow(
            symbol=symbol,
            line=collector.line,
            conditions=tuple(collector.conditions),
            loops=tuple(collector.loops),
        )
        item.validate()
        symbols.append(item)
    report = ControlFlowReport(
        symbols=tuple(symbols),
        source_digest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )
    report.validate()
    return report

