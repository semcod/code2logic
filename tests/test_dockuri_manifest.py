from __future__ import annotations

import importlib
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "code2logic" / "dockuri.json"
EXPECTED_SCHEMA = "wellmanifest.dockuri/manifest/v1"
EXPECTED_APP = "semcod-code2logic"
EXPECTED_VERSION = "1.0.0"
EXPECTED_REPOSITORY = "https://github.com/semcod/code2logic"
EXPECTED_AUTHORITY = "catalog_only_no_execution_grant"
ALLOWED_EFFECTS = frozenset({"pure", "read"})
EXPECTED_URI_PREFIX = "proc://semcod-code2logic/"

SAMPLE_SOURCE = """\
def f(x):
    if x > 0:
        y = x + 1
        return y
    return 0
"""


def _load_manifest() -> dict[str, Any]:
    raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = "Manifest root must be a JSON object"
        raise TypeError(msg)
    return raw


def _resolve_runtime_ref(runtime_ref: str) -> Callable[..., Any]:
    repo_root_str = str(REPO_ROOT)
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)

    rel_path, symbol_name = runtime_ref.split(":", maxsplit=1)
    module_name = rel_path.removesuffix(".py").replace("/", ".")
    module = importlib.import_module(module_name)
    target = getattr(module, symbol_name)
    if not callable(target):
        msg = f"Runtime ref is not callable: {runtime_ref}"
        raise TypeError(msg)
    return target  # type: ignore[no-any-return]


def test_dockuri_manifest_structure_and_closed_schemas() -> None:
    manifest = _load_manifest()

    assert manifest["schema"] == EXPECTED_SCHEMA
    assert manifest["app"] == EXPECTED_APP
    assert manifest["version"] == EXPECTED_VERSION
    assert manifest["repository"] == EXPECTED_REPOSITORY
    assert manifest["authority"] == EXPECTED_AUTHORITY
    assert manifest["grants_execution_authority"] is False

    operations = manifest["operations"]
    assert isinstance(operations, list)
    assert len(operations) == 6

    seen_ids: set[str] = set()
    seen_uris: set[str] = set()
    for op in operations:
        assert isinstance(op, dict)
        op_id = op["id"]
        uri = op["uri"]
        description = op["description"]
        effects = op["effects"]
        runtime_ref = op["runtimeRef"]
        input_schema = op["inputSchema"]

        assert isinstance(op_id, str) and op_id
        assert op_id not in seen_ids
        seen_ids.add(op_id)

        assert isinstance(uri, str)
        assert uri.startswith(EXPECTED_URI_PREFIX)
        assert uri.endswith("/v1")
        assert uri not in seen_uris
        seen_uris.add(uri)

        assert isinstance(description, str) and description

        assert isinstance(effects, list) and effects
        assert effects == ["pure"]
        assert set(effects).issubset(ALLOWED_EFFECTS)

        assert isinstance(runtime_ref, str) and ":" in runtime_ref
        rel_path, symbol_name = runtime_ref.split(":", maxsplit=1)
        assert (REPO_ROOT / rel_path).is_file()
        assert symbol_name

        assert isinstance(input_schema, dict)
        assert input_schema["type"] == "object"
        assert input_schema["additionalProperties"] is False
        assert isinstance(input_schema["properties"], dict)

        _assert_closed_output_schema(op.get("outputSchema"), f"{op_id}.outputSchema")


def _assert_closed_output_schema(schema: Any, label: str) -> None:
    assert isinstance(schema, dict) and schema, f"{label} must be a non-empty dict"
    for kw in ("anyOf", "oneOf"):
        branches = schema.get(kw)
        if isinstance(branches, list) and branches:
            for idx, branch in enumerate(branches):
                _assert_closed_output_schema(branch, f"{label}.{kw}[{idx}]")
            return
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        type_list = schema_type
    else:
        type_list = [schema_type] if schema_type is not None else []
    if "object" in type_list:
        shape_keys = ("properties", "required", "additionalProperties")
        assert any(k in schema for k in shape_keys), f"{label} bare object"
        additional = schema.get("additionalProperties")
        is_closed = additional is False or (isinstance(additional, dict) and bool(additional))
        assert is_closed, f"{label} open object"
        for prop_name, prop_schema in schema.get("properties", {}).items():
            _assert_closed_output_schema(prop_schema, f"{label}.{prop_name}")
    if "array" in type_list:
        assert isinstance(schema.get("items"), dict), f"{label} open array"
        _assert_closed_output_schema(schema["items"], f"{label}.items")
    assert type_list or "const" in schema or "enum" in schema, f"{label} unconstrained"


def test_runtime_refs_resolve_and_invoke_all_six_operations() -> None:
    manifest = _load_manifest()
    by_id: dict[str, Callable[..., Any]] = {}
    for op in manifest["operations"]:
        by_id[op["id"]] = _resolve_runtime_ref(op["runtimeRef"])

    cf = by_id["extract_code2logic_control_flow"](SAMPLE_SOURCE, "sample.py").to_dict()
    assert {"schema", "source_digest", "symbols"}.issubset(cf.keys())
    assert len(cf["symbols"]) >= 1

    df = by_id["build_code2logic_data_flow"](SAMPLE_SOURCE, "sample.py").to_dict()
    assert {"schema", "source_digest", "functions"}.issubset(df.keys())
    assert len(df["functions"]) >= 1

    ef = by_id["analyze_code2logic_effects"](SAMPLE_SOURCE, "sample.py").to_dict()
    assert {"schema", "source_digest", "symbols"}.issubset(ef.keys())
    assert len(ef["symbols"]) >= 1

    analyze_conflicts = by_id["analyze_code2logic_resource_conflicts"]
    rc = analyze_conflicts(SAMPLE_SOURCE, "sample.py").to_dict()
    assert {"schema", "source_digest", "accesses", "conflicts"}.issubset(rc.keys())

    compact_imports = by_id["compact_code2logic_imports"]
    compacted = compact_imports(["typing", "typing.Dict", "typing.List"])
    assert compacted == ["typing", "typing.{Dict,List}"]

    tokens = by_id["estimate_code2logic_tokens"]("hello world 1234")
    assert tokens == 4
