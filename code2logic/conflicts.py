"""Public resource-conflict analysis for Code2Logic.

Schema: ``code2logic.conflicts/v1``.

A DAG wave may only run two steps in parallel when they do not touch the same
shared resource with a write. This module makes that decision explicit instead of
relying on runtime luck: every access is recorded with its resource key, access
mode and evidence, and every resource touched by more than one symbol becomes a
``ResourceConflict`` with a severity.

Severities
----------
``blocking``
    At least one access is a write — the steps must be serialised.
``shared-read``
    Only reads/executes — parallel execution is allowed.

Resource keys are stable strings: ``global:<name>``, ``env:<KEY>``,
``file:<path>``, ``port:<n>``, ``device:gpu``, ``cwd:<path>``.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

SCHEMA = "code2logic.conflicts/v1"

RESOURCE_KINDS = ("global", "env", "file", "port", "device", "cwd")
ACCESS_MODES = ("read", "write", "execute")
SEVERITIES = ("blocking", "shared-read")


def canonical_digest(payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 digest of a JSON-compatible payload."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ResourceAccess:
    """One symbol's access to one shared resource."""

    resource: str
    kind: str
    mode: str
    symbol: str
    line: int = 0
    evidence: str = ""
    schema: str = SCHEMA

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise ValueError(f"unsupported conflicts schema: {self.schema!r}")
        if self.kind not in RESOURCE_KINDS:
            raise ValueError(f"unsupported resource kind: {self.kind!r}")
        if self.mode not in ACCESS_MODES:
            raise ValueError(f"unsupported access mode: {self.mode!r}")
        if not self.resource:
            raise ValueError("resource key must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "resource": self.resource,
            "kind": self.kind,
            "mode": self.mode,
            "symbol": self.symbol,
            "line": self.line,
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ResourceAccess":
        return cls(
            schema=str(data.get("schema", SCHEMA)),
            resource=str(data["resource"]),
            kind=str(data["kind"]),
            mode=str(data["mode"]),
            symbol=str(data["symbol"]),
            line=int(data.get("line", 0)),
            evidence=str(data.get("evidence", "")),
        )


@dataclass(frozen=True)
class ResourceConflict:
    """Two or more symbols touching the same resource."""

    resource: str
    kind: str
    symbols: Tuple[str, ...]
    modes: Tuple[str, ...]
    severity: str

    def __post_init__(self) -> None:
        if self.kind not in RESOURCE_KINDS:
            raise ValueError(f"unsupported resource kind: {self.kind!r}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"unsupported conflict severity: {self.severity!r}")
        if len(self.symbols) < 2:
            raise ValueError("a conflict needs at least two symbols")

    @property
    def is_blocking(self) -> bool:
        return self.severity == "blocking"

    def to_dict(self) -> dict[str, Any]:
        return {
            "resource": self.resource,
            "kind": self.kind,
            "symbols": list(self.symbols),
            "modes": list(self.modes),
            "severity": self.severity,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ResourceConflict":
        return cls(
            resource=str(data["resource"]),
            kind=str(data["kind"]),
            symbols=tuple(str(item) for item in data["symbols"]),
            modes=tuple(str(item) for item in data["modes"]),
            severity=str(data["severity"]),
        )


@dataclass(frozen=True)
class ConflictReport:
    """Module-level resource accesses and the conflicts they imply."""

    accesses: Tuple[ResourceAccess, ...]
    conflicts: Tuple[ResourceConflict, ...]
    schema: str = SCHEMA
    source_digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise ValueError(f"unsupported conflicts schema: {self.schema!r}")

    def __iter__(self) -> Iterator[ResourceConflict]:
        return iter(self.conflicts)

    def __len__(self) -> int:
        return len(self.conflicts)

    def resources(self) -> Tuple[str, ...]:
        return tuple(sorted({access.resource for access in self.accesses}))

    def accesses_for(self, symbol: str) -> Tuple[ResourceAccess, ...]:
        return tuple(access for access in self.accesses if access.symbol == symbol)

    def conflicts_for(self, symbol: str) -> Tuple[ResourceConflict, ...]:
        return tuple(conflict for conflict in self.conflicts if symbol in conflict.symbols)

    def blocking(self) -> Tuple[ResourceConflict, ...]:
        return tuple(conflict for conflict in self.conflicts if conflict.is_blocking)

    def can_run_in_parallel(self, left: str, right: str) -> bool:
        """True when no blocking conflict is shared by ``left`` and ``right``."""

        for conflict in self.blocking():
            if left in conflict.symbols and right in conflict.symbols:
                return False
        return True

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def validate(self) -> None:
        known = {(access.resource, access.kind) for access in self.accesses}
        for conflict in self.conflicts:
            if (conflict.resource, conflict.kind) not in known:
                raise ValueError(f"conflict for unknown resource: {conflict.resource!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "source_digest": self.source_digest,
            "accesses": [access.to_dict() for access in self.accesses],
            "conflicts": [conflict.to_dict() for conflict in self.conflicts],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ConflictReport":
        report = cls(
            schema=str(data.get("schema", "")),
            source_digest=str(data.get("source_digest", "")),
            accesses=tuple(ResourceAccess.from_dict(item) for item in data.get("accesses", ())),
            conflicts=tuple(ResourceConflict.from_dict(item) for item in data.get("conflicts", ())),
        )
        report.validate()
        return report

    def to_json(self, *, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, payload: str) -> "ConflictReport":
        return cls.from_dict(json.loads(payload))


def _literal_text(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literal_port(node: Optional[ast.AST]) -> Optional[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return int(node.value)
    return None


def _dotted(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive
        return ""


def _module_names(tree: ast.Module) -> Set[str]:
    names: Set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            names.add(stmt.target.id)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                names.add(alias.asname or alias.name.split(".")[0])
    return names


def _parameters(node: ast.AST) -> Set[str]:
    args = getattr(node, "args", None)
    if args is None:
        return set()
    names = {a.arg for a in list(getattr(args, "posonlyargs", [])) + list(args.args)}
    names |= {a.arg for a in args.kwonlyargs}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


def _iter_nodes(body: Sequence[ast.stmt]) -> Iterator[ast.AST]:
    def walk(node: ast.AST) -> Iterator[ast.AST]:
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            yield from walk(child)

    for stmt in body:
        yield from walk(stmt)



class _Collector:
    """Collect resource accesses of one symbol."""

    def __init__(self, symbol: str, module_names: Set[str]) -> None:
        self.symbol = symbol
        self.module_names = module_names
        self.accesses: List[ResourceAccess] = []
        self.params: Set[str] = set()
        self.globals: Set[str] = set()

    def add(self, kind: str, key: str, mode: str, line: int, evidence: str) -> None:
        access = ResourceAccess(
            resource="%s:%s" % (kind, key),
            kind=kind,
            mode=mode,
            symbol=self.symbol,
            line=line,
            evidence=evidence,
        )
        if access not in self.accesses:
            self.accesses.append(access)

    @staticmethod
    def _env_subscript(node: ast.Subscript) -> Optional[str]:
        value = node.value
        if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name):
            if value.value.id == "os" and value.attr == "environ":
                return _literal_text(node.slice) or "<dynamic>"
        return None

    @staticmethod
    def _tuple_port(call: ast.Call) -> Optional[int]:
        if call.args and isinstance(call.args[0], ast.Tuple) and len(call.args[0].elts) > 1:
            return _literal_port(call.args[0].elts[1])
        return None

    def _call(self, call: ast.Call, line: int) -> None:
        dotted = _dotted(call.func)
        short = dotted.rsplit(".", 1)[-1]
        first = _literal_text(call.args[0]) if call.args else None
        receiver = _literal_text(call.func.value) if isinstance(call.func, ast.Attribute) else None
        if dotted in ("os.getenv", "os.environ.get", "getenv"):
            self.add("env", first or "<dynamic>", "read", line, dotted)
        elif short == "open":
            mode_text = ""
            if len(call.args) > 1:
                mode_text = _literal_text(call.args[1]) or ""
            for keyword in call.keywords:
                if keyword.arg == "mode":
                    mode_text = _literal_text(keyword.value) or mode_text
            mode = "write" if any(flag in mode_text for flag in ("w", "a", "x", "+")) else "read"
            self.add("file", first or "<dynamic>", mode, line, dotted)
        elif short in ("Path", "PurePath"):
            self.add("file", first or "<dynamic>", "read", line, dotted)
        elif short in ("read_text", "read_bytes"):
            self.add("file", receiver or "<dynamic>", "read", line, dotted)
        elif short in ("write_text", "write_bytes"):
            self.add("file", receiver or "<dynamic>", "write", line, dotted)
        elif dotted == "os.chdir":
            self.add("cwd", first or "<dynamic>", "write", line, dotted)
        elif dotted == "os.getcwd":
            self.add("cwd", "<process>", "read", line, dotted)
        elif short == "bind":
            port = self._tuple_port(call)
            self.add("port", str(port) if port is not None else "<dynamic>", "write", line, dotted)
        elif short == "connect":
            port = self._tuple_port(call)
            self.add("port", str(port) if port is not None else "<dynamic>", "read", line, dotted)
        elif dotted.startswith("torch.device") or dotted.startswith("torch.cuda"):
            self.add("device", "gpu", "execute", line, dotted)
        for keyword in call.keywords:
            if keyword.arg == "cwd":
                self.add("cwd", _literal_text(keyword.value) or "<dynamic>", "write", line, dotted)

    def walk(self, node: ast.AST) -> None:
        self.params = _parameters(node)
        for item in _iter_nodes(getattr(node, "body", [])):
            line = getattr(item, "lineno", 0)
            if isinstance(item, ast.Global):
                self.globals.update(item.names)
            elif isinstance(item, ast.Call):
                self._call(item, line)
            elif isinstance(item, ast.Subscript):
                key = self._env_subscript(item)
                if key is not None:
                    mode = "write" if isinstance(item.ctx, ast.Store) else "read"
                    self.add("env", key, mode, line, "os.environ[...]")
            elif isinstance(item, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in self.globals:
                        self.add("global", target.id, "write", line, "global declaration")
            elif isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load):
                if item.id in self.module_names and item.id not in self.params:
                    self.add("global", item.id, "read", line, "module-level name")



def _symbols(body: Sequence[ast.stmt], prefix: str = "") -> Iterator[Tuple[ast.AST, str]]:
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            yield from _symbols(stmt.body, prefix="%s%s." % (prefix, stmt.name))
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield stmt, "%s%s" % (prefix, stmt.name)


def analyze_resource_conflicts(source: str, filename: str = "<memory>") -> ConflictReport:
    """Return the resource-access/conflict report of ``source``."""

    tree = ast.parse(source, filename=filename)
    module_names = _module_names(tree)
    accesses: List[ResourceAccess] = []
    for node, symbol in _symbols(tree.body):
        collector = _Collector(symbol, module_names)
        collector.walk(node)
        accesses.extend(collector.accesses)

    groups: Dict[str, List[ResourceAccess]] = {}
    for access in accesses:
        groups.setdefault(access.resource, []).append(access)

    conflicts: List[ResourceConflict] = []
    for resource in sorted(groups):
        items = groups[resource]
        symbols = sorted({item.symbol for item in items})
        if len(symbols) < 2:
            continue
        modes = sorted({item.mode for item in items})
        severity = "blocking" if "write" in modes else "shared-read"
        conflicts.append(
            ResourceConflict(
                resource=resource,
                kind=items[0].kind,
                symbols=tuple(symbols),
                modes=tuple(modes),
                severity=severity,
            )
        )

    report = ConflictReport(
        accesses=tuple(sorted(accesses, key=lambda a: (a.resource, a.symbol, a.line, a.mode))),
        conflicts=tuple(conflicts),
        source_digest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )
    report.validate()
    return report

