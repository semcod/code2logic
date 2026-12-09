"""Public side-effect analysis model for Code2Logic.

Schema: ``code2logic.effects/v1``.

Answers the reuse question that persistent workers depend on: *may this symbol be
executed again in an already-warm process without leaking state?* Each symbol gets
a purity verdict plus the exact effects that justify it, so a worker pool can
refuse unsafe reuse instead of guessing.

Purity values
-------------
``pure``
    No observable effect (only ``raise`` is tolerated, it carries no shared state).
``read_only``
    Only read effects (``fs_read``) — safe to repeat.
``impure``
    At least one mutating or externally observable effect.
``unknown``
    A call target could not be resolved, so purity cannot be proven.

Every verdict is fail-closed: unresolved calls classify as ``external_call`` with
``unknown`` purity rather than assuming purity.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

SCHEMA = "code2logic.effects/v1"

EFFECT_KINDS = (
    "io",
    "network",
    "fs_read",
    "fs_write",
    "process",
    "env",
    "global_write",
    "mutation",
    "raise",
    "random",
    "time",
    "logging",
    "external_call",
)

PURITY_VALUES = ("pure", "read_only", "impure", "unknown")

READ_ONLY_KINDS = ("fs_read",)
PURITY_IGNORED_KINDS = ("raise",)


def canonical_digest(payload: Mapping[str, Any]) -> str:
    """Return a stable SHA-256 digest of a JSON-compatible payload."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SideEffect:
    """One observable effect attributed to a symbol."""

    kind: str
    target: str
    line: int = 0
    detail: str = ""

    def __post_init__(self) -> None:
        if self.kind not in EFFECT_KINDS:
            raise ValueError(f"unsupported effect kind: {self.kind!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "target": self.target,
            "line": self.line,
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SideEffect":
        return cls(
            kind=str(data["kind"]),
            target=str(data["target"]),
            line=int(data.get("line", 0)),
            detail=str(data.get("detail", "")),
        )


@dataclass(frozen=True)
class SymbolEffects:
    """Purity verdict and evidence for a single function or method."""

    symbol: str
    purity: str
    effects: Tuple[SideEffect, ...] = ()
    mutates_parameters: Tuple[str, ...] = ()
    line: int = 0

    def __post_init__(self) -> None:
        if self.purity not in PURITY_VALUES:
            raise ValueError(f"unsupported purity value: {self.purity!r}")

    @property
    def kinds(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(effect.kind for effect in self.effects))

    def has(self, kind: str) -> bool:
        return any(effect.kind == kind for effect in self.effects)

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "purity": self.purity,
            "line": self.line,
            "effects": [effect.to_dict() for effect in self.effects],
            "mutates_parameters": list(self.mutates_parameters),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SymbolEffects":
        return cls(
            symbol=str(data["symbol"]),
            purity=str(data["purity"]),
            line=int(data.get("line", 0)),
            effects=tuple(SideEffect.from_dict(item) for item in data.get("effects", ())),
            mutates_parameters=tuple(str(name) for name in data.get("mutates_parameters", ())),
        )


@dataclass(frozen=True)
class EffectReport:
    """Purity report of a whole module (``code2logic.effects/v1``)."""

    symbols: Tuple[SymbolEffects, ...]
    schema: str = SCHEMA
    source_digest: str = ""

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise ValueError(f"unsupported effects schema: {self.schema!r}")

    def __iter__(self) -> Iterator[SymbolEffects]:
        return iter(self.symbols)

    def __len__(self) -> int:
        return len(self.symbols)

    def names(self) -> Tuple[str, ...]:
        return tuple(symbol.symbol for symbol in self.symbols)

    def symbol(self, name: str) -> SymbolEffects:
        for candidate in self.symbols:
            if candidate.symbol == name:
                return candidate
        raise KeyError(name)

    def pure_symbols(self) -> Tuple[str, ...]:
        return tuple(s.symbol for s in self.symbols if s.purity == "pure")

    def impure_symbols(self) -> Tuple[str, ...]:
        return tuple(s.symbol for s in self.symbols if s.purity == "impure")

    def unknown_symbols(self) -> Tuple[str, ...]:
        return tuple(s.symbol for s in self.symbols if s.purity == "unknown")

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def validate(self) -> None:
        seen: Set[str] = set()
        for symbol in self.symbols:
            if symbol.symbol in seen:
                raise ValueError(f"duplicate symbol in report: {symbol.symbol!r}")
            seen.add(symbol.symbol)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "source_digest": self.source_digest,
            "symbols": [symbol.to_dict() for symbol in self.symbols],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EffectReport":
        report = cls(
            schema=str(data.get("schema", "")),
            source_digest=str(data.get("source_digest", "")),
            symbols=tuple(SymbolEffects.from_dict(item) for item in data.get("symbols", ())),
        )
        report.validate()
        return report

    def to_json(self, *, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, payload: str) -> "EffectReport":
        return cls.from_dict(json.loads(payload))


# Module/function prefixes with a declared effect. Longest prefix wins.
_CALL_RULES: Tuple[Tuple[str, str], ...] = (
    ("subprocess.", "process"),
    ("multiprocessing.", "process"),
    ("os.system", "process"),
    ("os.popen", "process"),
    ("os.fork", "process"),
    ("os.exec", "process"),
    ("os.spawn", "process"),
    ("os.kill", "process"),
    ("os.remove", "fs_write"),
    ("os.unlink", "fs_write"),
    ("os.rename", "fs_write"),
    ("os.replace", "fs_write"),
    ("os.makedirs", "fs_write"),
    ("os.mkdir", "fs_write"),
    ("os.rmdir", "fs_write"),
    ("os.chmod", "fs_write"),
    ("os.chown", "fs_write"),
    ("os.link", "fs_write"),
    ("os.symlink", "fs_write"),
    ("os.environ", "env"),
    ("os.getenv", "env"),
    ("os.putenv", "env"),
    ("requests.", "network"),
    ("httpx.", "network"),
    ("aiohttp.", "network"),
    ("urllib.", "network"),
    ("socket.", "network"),
    ("random.", "random"),
    ("secrets.", "random"),
    ("time.", "time"),
    ("datetime.", "time"),
    ("logging.", "logging"),
    ("warnings.warn", "logging"),
    ("sys.exit", "process"),
    ("sys.stdout", "io"),
    ("sys.stderr", "io"),
    ("sys.stdin", "io"),
    ("print", "io"),
    ("input", "io"),
)

_WRITE_METHODS = frozenset(
    {
        "append",
        "extend",
        "insert",
        "pop",
        "remove",
        "clear",
        "update",
        "setdefault",
        "sort",
        "reverse",
        "add",
        "discard",
        "write",
        "write_text",
        "write_bytes",
        "writelines",
        "mkdir",
        "unlink",
        "rmdir",
    }
)

_READ_METHODS = frozenset({"read", "read_text", "read_bytes", "readline", "readlines"})


def _dotted(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive for exotic nodes
        return ""


def _literal_mode(call: ast.Call) -> str:
    for index, argument in enumerate(call.args):
        if index == 1 and isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            return argument.value
    for keyword in call.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            if isinstance(keyword.value.value, str):
                return keyword.value.value
    return "r"


def _rule_kind(dotted: str) -> str:
    best = ""
    kind = ""
    for prefix, candidate in _CALL_RULES:
        if (dotted == prefix or dotted.startswith(prefix.rstrip(".") + ".") or dotted.startswith(prefix)) and len(prefix) > len(best):
            best, kind = prefix, candidate
    if best:
        return kind
    short = dotted.rsplit(".", 1)[-1]
    if short == "open":
        return ""
    if short in _WRITE_METHODS:
        return "fs_write" if short in ("write", "write_text", "write_bytes", "writelines") else ""
    return ""


def classify_call(call: ast.Call) -> Tuple[str, str]:
    """Return ``(kind, target)`` for one call expression.

    ``kind`` is ``""`` when the callee is neither a declared effect nor a
    resolvable local function; callers then decide between ``external_call``
    and local transitive analysis.
    """

    dotted = _dotted(call.func)
    short = dotted.rsplit(".", 1)[-1]
    if short == "open":
        mode = _literal_mode(call)
        return ("fs_write" if any(flag in mode for flag in ("w", "a", "x", "+")) else "fs_read", dotted)
    if short in _READ_METHODS:
        return "fs_read", dotted
    kind = _rule_kind(dotted)
    return (kind, dotted) if kind else ("", dotted)


def _parameter_names(node: ast.AST) -> Tuple[str, ...]:
    args = getattr(node, "args", None)
    if args is None:
        return ()
    names = [a.arg for a in getattr(args, "posonlyargs", [])]
    names += [a.arg for a in args.args]
    if args.vararg:
        names.append(args.vararg.arg)
    names += [a.arg for a in args.kwonlyargs]
    if args.kwarg:
        names.append(args.kwarg.arg)
    return tuple(names)


def _iter_nodes(body: Sequence[ast.stmt]) -> Iterator[ast.AST]:
    def walk(node: ast.AST) -> Iterator[ast.AST]:
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            yield from walk(child)

    for stmt in body:
        yield from walk(stmt)


class _FunctionAnalyzer:
    def __init__(self, node: ast.AST, symbol: str, resolve_call) -> None:
        self.node = node
        self.symbol = symbol
        self.resolve_call = resolve_call
        self.parameters = set(_parameter_names(node))
        self.effects: List[SideEffect] = []
        self.mutates: Set[str] = set()
        self.unknown = False
        self.globals: Set[str] = set()

    def add(self, kind: str, target: str, line: int, detail: str = "") -> None:
        effect = SideEffect(kind=kind, target=target, line=line, detail=detail)
        if effect not in self.effects:
            self.effects.append(effect)

    def _base_name(self, node: ast.AST) -> Optional[str]:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
            return "self"
        return None

    def _parameter_mutation(self, target: ast.AST, line: int) -> None:
        probe = target
        while isinstance(probe, (ast.Subscript, ast.Starred)):
            probe = probe.value
        base = self._base_name(probe)
        if base in self.parameters:
            self.mutates.add(base)
            self.add("mutation", base, line, "parameter mutated")
        elif base == "self":
            self.add("mutation", "self", line, "instance state mutated")

    def _call(self, call: ast.Call, line: int) -> None:
        function = call.func
        if isinstance(function, ast.Attribute):
            base = self._base_name(function.value)
            if base in self.parameters and function.attr in _WRITE_METHODS:
                self.mutates.add(base)
                self.add("mutation", f"{base}.{function.attr}", line, "parameter mutated")
                return
        kind, target = classify_call(call)
        if kind:
            self.add(kind, target, line)
            return
        local = self.resolve_call(target)
        if local is None:
            self.unknown = True
            self.add("external_call", target, line, "unresolved callee")
            return
        for effect in local.effects:
            if effect.kind == "raise":
                continue
            self.add(effect.kind, effect.target, line, f"via {local.symbol}")

    def analyze(self) -> SymbolEffects:
        line = getattr(self.node, "lineno", 0)
        body = getattr(self.node, "body", [])
        nodes = list(_iter_nodes(body))
        raised: Set[int] = set()
        for candidate in nodes:
            if isinstance(candidate, ast.Raise) and candidate.exc is not None:
                for child in ast.walk(candidate.exc):
                    raised.add(id(child))
        for node in nodes:
            node_line = getattr(node, "lineno", line)
            if isinstance(node, ast.Global):
                self.globals.update(node.names)
            elif isinstance(node, ast.Raise):
                self.add("raise", _dotted(node.exc) if node.exc else "raise", node_line)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in self.globals:
                        self.add("global_write", target.id, node_line, "global declared")
                    else:
                        self._parameter_mutation(target, node_line)
            elif isinstance(node, ast.Delete):
                for target in node.targets:
                    self._parameter_mutation(target, node_line)
            elif isinstance(node, ast.Call) and id(node) not in raised:
                self._call(node, node_line)

        kinds = {effect.kind for effect in self.effects}
        effective = kinds - set(PURITY_IGNORED_KINDS)
        if self.unknown:
            purity = "unknown"
        elif not effective:
            purity = "pure"
        elif effective <= set(READ_ONLY_KINDS):
            purity = "read_only"
        else:
            purity = "impure"
        return SymbolEffects(
            symbol=self.symbol,
            purity=purity,
            effects=tuple(self.effects),
            mutates_parameters=tuple(sorted(self.mutates)),
            line=line,
        )


def _collect_symbols(body: Sequence[ast.stmt], prefix: str = "") -> Iterator[Tuple[ast.AST, str]]:
    for stmt in body:
        if isinstance(stmt, ast.ClassDef):
            yield from _collect_symbols(stmt.body, prefix=f"{prefix}{stmt.name}.")
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield stmt, f"{prefix}{stmt.name}"


def analyze_effects(source: str, filename: str = "<memory>") -> EffectReport:
    """Return the purity/effect report of every symbol declared in ``source``."""

    tree = ast.parse(source, filename=filename)
    entries = list(_collect_symbols(tree.body))
    by_symbol = {symbol: node for node, symbol in entries}
    by_short: Dict[str, List[str]] = {}
    for symbol in by_symbol:
        by_short.setdefault(symbol.rsplit(".", 1)[-1], []).append(symbol)
    cache: Dict[str, SymbolEffects] = {}
    stack: Set[str] = set()

    def resolve(symbol: str) -> Optional[SymbolEffects]:
        if symbol in stack or symbol not in by_symbol:
            return None
        if symbol in cache:
            return cache[symbol]
        stack.add(symbol)
        try:
            result = _FunctionAnalyzer(by_symbol[symbol], symbol, resolve_dotted).analyze()
        finally:
            stack.discard(symbol)
        cache[symbol] = result
        return result

    def resolve_dotted(dotted: str) -> Optional[SymbolEffects]:
        if dotted in by_symbol:
            return resolve(dotted)
        short = dotted.rsplit(".", 1)[-1]
        candidates = by_short.get(short, [])
        if len(candidates) == 1:
            return resolve(candidates[0])
        return None

    report = EffectReport(
        symbols=tuple(resolve(symbol) for _, symbol in entries),
        source_digest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
    )
    report.validate()
    return report

