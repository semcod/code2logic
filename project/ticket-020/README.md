# Ticket 020: PW-SEC-07 Code2Logic: Analiza efektow ubocznych

- **ID**: ticket-020
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-09

## Goal and scope

PW-SEC-07 — **side-effect analysis**: decide per symbol whether a persistent
(already-warm) worker may execute it again, and record the evidence.

Delivered contract `code2logic.effects/v1` in `code2logic/effects.py`:
- `SideEffect` — kind (`io`, `network`, `fs_read`, `fs_write`, `process`, `env`,
  `global_write`, `mutation`, `raise`, `random`, `time`, `logging`,
  `external_call`), target, line, detail
- `SymbolEffects` — purity (`pure`, `read_only`, `impure`, `unknown`), effects,
  `mutates_parameters`, `kinds`, `has(kind)`, digest
- `EffectReport` — module report with `to_dict`/`from_dict`/`to_json`/`from_json`,
  `digest`, `validate`, `names()`, `pure_symbols()`, `impure_symbols()`,
  `unknown_symbols()`
- `analyze_effects(source)` — AST analyzer with transitive local-helper purity,
  cycle-safe memoisation and fail-closed handling of unresolved callees
- `classify_call(call)` — declared rule table plus real `open()` mode detection
  (`r`/`w`/`a`/`x`/`+`) and `Path`-style read/write methods

Semantics: `raise` is recorded as evidence but never escalates purity (it leaks
no shared state); unresolved calls classify as `external_call` + `unknown`, never
as `pure`. Parameter mutations are reported with the mutated parameter name, so a
worker pool can refuse reuse or isolate state instead of guessing.

## Acceptance criteria

- [x] AC-01: Versioned schema `code2logic.effects/v1` with fail-closed validation.
- [x] AC-02: Pure, read-only, impure and unknown verdicts are distinguished
      (`print`→io, `open(...,"w")`→fs_write, `open(...)`→fs_read/read_only).
- [x] AC-03: Network, env, random, time, process and logging effects come from a
      declared rule table, not ad-hoc string matching.
- [x] AC-04: Global writes, instance (`self`) writes and parameter mutations are
      detected; mutated parameter names are reported.
- [x] AC-05: Purity propagates transitively through local helpers; unknown
      callees never yield `pure`.
- [x] AC-06: Report is deterministic, JSON round-trips losslessly and preserves
      whole-report and per-symbol digests.
- [x] AC-07: `pytest tests/test_effects.py tests/test_data_flow.py` passes
      (36 tests) with `GOV-PASS`.

## Evidence

- `code2logic/effects.py` — model, rules, analyzer.
- `code2logic/__init__.py` — public re-exports (`EFFECTS_SCHEMA`, `EffectReport`,
  `SideEffect`, `SymbolEffects`, `analyze_effects`, `classify_call`).
- `tests/test_effects.py` — 18 tests; combined run: `36 passed in 0.13s`,
  `GOV-PASS: passed (0 errors, 0 warnings)`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
