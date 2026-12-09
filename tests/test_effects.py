"""Tests for side-effect analysis — schema code2logic.effects/v1 (PW-SEC-07)."""

import ast

import pytest

from code2logic.effects import (
    SCHEMA,
    EffectReport,
    SideEffect,
    SymbolEffects,
    analyze_effects,
    classify_call,
)

SOURCE = '''
import os
import random
import requests

COUNTER = 0


def pure_sum(a, b):
    return a + b


def logs(message):
    print(message)


def writes(path, data):
    with open(path, "w") as handle:
        handle.write(data)


def reads(path):
    with open(path) as handle:
        return handle.read()


def fetches(url):
    return requests.get(url)


def reads_env():
    return os.getenv("TOKEN")


def nondeterministic():
    return random.random()


def fails(value):
    if value < 0:
        raise ValueError("negative")
    return value


def bumps():
    global COUNTER
    COUNTER += 1


def mutates(items):
    items.append(1)


def outer(value):
    return pure_sum(value, 1)


def outer_io(value):
    logs(value)
    return outer(value)


def uses_unknown(value):
    return mystery(value)


class Service:
    def __init__(self):
        self.cache = {}

    def remember(self, key, value):
        self.cache[key] = value
        return value
'''


def test_schema_is_versioned() -> None:
    assert SCHEMA == "code2logic.effects/v1"


def test_pure_function_has_no_effects() -> None:
    report = analyze_effects(SOURCE)
    symbol = report.symbol("pure_sum")
    assert symbol.purity == "pure"
    assert symbol.effects == ()


def test_print_is_io_and_impure() -> None:
    symbol = analyze_effects(SOURCE).symbol("logs")
    assert symbol.purity == "impure"
    assert symbol.has("io")


def test_open_write_and_read_are_distinguished() -> None:
    report = analyze_effects(SOURCE)
    writes = report.symbol("writes")
    reads = report.symbol("reads")
    assert writes.has("fs_write")
    assert writes.purity == "impure"
    assert reads.has("fs_read")
    assert reads.purity == "read_only"


def test_network_env_and_random_are_detected() -> None:
    report = analyze_effects(SOURCE)
    assert report.symbol("fetches").has("network")
    assert report.symbol("reads_env").has("env")
    assert report.symbol("nondeterministic").has("random")
    assert report.symbol("fetches").purity == "impure"


def test_raise_alone_keeps_purity() -> None:
    symbol = analyze_effects(SOURCE).symbol("fails")
    assert symbol.has("raise")
    assert symbol.purity == "pure"


def test_global_write_is_detected() -> None:
    symbol = analyze_effects(SOURCE).symbol("bumps")
    assert symbol.has("global_write")
    assert symbol.purity == "impure"


def test_parameter_mutation_is_recorded() -> None:
    symbol = analyze_effects(SOURCE).symbol("mutates")
    assert symbol.has("mutation")
    assert symbol.mutates_parameters == ("items",)


def test_purity_is_transitive_through_local_helpers() -> None:
    report = analyze_effects(SOURCE)
    assert report.symbol("outer").purity == "pure"
    outer_io = report.symbol("outer_io")
    assert outer_io.purity == "impure"
    assert outer_io.has("io")
    assert any("via logs" in effect.detail for effect in outer_io.effects)


def test_unresolved_callee_fails_closed_as_unknown() -> None:
    symbol = analyze_effects(SOURCE).symbol("uses_unknown")
    assert symbol.purity == "unknown"
    assert symbol.has("external_call")


def test_instance_state_mutation_is_detected() -> None:
    symbol = analyze_effects(SOURCE).symbol("Service.remember")
    assert symbol.has("mutation")
    assert any(effect.target == "self" for effect in symbol.effects if effect.kind == "mutation")


def test_report_helpers_partition_symbols() -> None:
    report = analyze_effects(SOURCE)
    assert "pure_sum" in report.pure_symbols()
    assert "logs" in report.impure_symbols()
    assert "uses_unknown" in report.unknown_symbols()
    assert "Service.remember" in report.names()


def test_report_is_deterministic_and_roundtrips() -> None:
    first = analyze_effects(SOURCE)
    second = analyze_effects(SOURCE)
    assert first.to_dict() == second.to_dict()
    assert first.digest == second.digest
    restored = EffectReport.from_json(first.to_json())
    assert restored.to_dict() == first.to_dict()
    assert restored.digest == first.digest
    restored.validate()


def test_source_digest_tracks_source_changes() -> None:
    first = analyze_effects(SOURCE)
    second = analyze_effects(SOURCE + "\ndef extra():\n    return 1\n")
    assert first.source_digest != second.source_digest
    assert first.digest != second.digest


def test_classify_call_handles_open_modes_and_rules() -> None:
    def kind(code: str) -> str:
        return classify_call(ast.parse(code, mode="eval").body)[0]

    assert kind("open('a')") == "fs_read"
    assert kind("open('a', 'w')") == "fs_write"
    assert kind("open('a', mode='a')") == "fs_write"
    assert kind("requests.post(url)") == "network"
    assert kind("os.getenv('X')") == "env"
    assert kind("subprocess.run(cmd)") == "process"
    assert kind("handle.read()") == "fs_read"
    assert kind("local_call(1)") == ""


def test_invalid_effect_kind_and_schema_are_rejected() -> None:
    with pytest.raises(ValueError, match="effect kind"):
        SideEffect(kind="teleport", target="x")
    with pytest.raises(ValueError, match="purity"):
        SymbolEffects(symbol="f", purity="maybe")
    with pytest.raises(ValueError, match="schema"):
        EffectReport(symbols=(), schema="code2logic.effects/v0")
    with pytest.raises(ValueError, match="schema"):
        EffectReport.from_dict({"schema": "legacy/v1", "symbols": []})


def test_duplicate_symbols_are_rejected() -> None:
    symbol = SymbolEffects(symbol="f", purity="pure")
    with pytest.raises(ValueError, match="duplicate symbol"):
        EffectReport(symbols=(symbol, symbol)).validate()


def test_empty_source_yields_empty_report() -> None:
    report = analyze_effects("")
    assert len(report) == 0
    assert report.names() == ()
    report.validate()

