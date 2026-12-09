# Ticket 019: PIPE-002 Code2Logic: Publiczny model przeplywu danych DFG

- **ID**: ticket-019
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-09

## Goal and scope

Deliver a **public, versioned data-flow graph (DFG) contract** for Code2Logic so that
downstream pipeline tools consume one stable model instead of internal fingerprints.

Scope (allowed paths): `code2logic/**`, `tests/**`, `project/ticket-019/**`,
`project/TICKETS.md`, `TODO.md`.

Delivered contract: `code2logic.dfg/v1` in `code2logic/data_flow.py`
- `DataFlowNode` (parameter, local, global, attribute, call, constant, predicate, return)
- `DataFlowEdge` (def, use, argument, call, return) with deterministic ids
  `<symbol>::<kind>:<name>:<ordinal>`
- `FunctionDataFlow` / `DataFlowGraph` with `to_dict`/`from_dict`/`to_json`/`from_json`,
  `digest`, `validate`, `producers`/`consumers`
- builders `build_data_flow(source)` (whole module, `Class.method` symbols) and
  `data_flow_for_function(node)`
- public re-exports in `code2logic/__init__.py` (`DFG_SCHEMA`, `DataFlowGraph`,
  `FunctionDataFlow`, `DataFlowNode`, `DataFlowEdge`, `build_data_flow`,
  `data_flow_for_function`)

Non-goals (owned by sibling tickets): typed argument bindings (PIPE-003, Code2Graph),
condition/loop extraction model (PIPE-007), pipeline DAG composition (PIPE-005/006).

## Acceptance criteria

- [x] AC-01: A public module exposes the DFG model with the versioned schema
      `code2logic.dfg/v1` and stable node/edge kinds.
- [x] AC-02: Node ids are deterministic for identical sources
      (`<symbol>::<kind>:<name>:<ordinal>`), verified by rebuild equality.
- [x] AC-03: The graph round-trips losslessly through `to_dict`/`from_dict` and
      `to_json`/`from_json`, preserving per-symbol and whole-graph digests.
- [x] AC-04: Graph construction covers assignments, annotations, augmented assignment,
      calls with positional/keyword argument labels, attributes, returns, `if`/`while`
      predicates, `for` iteration, `with` contexts and `try` handlers.
- [x] AC-05: Invalid kinds, unsupported schemas and dangling edges fail closed with
      `ValueError`.
- [x] AC-06: `pytest tests/test_data_flow.py` passes (18 tests) with the repository
      governance plugin reporting `GOV-PASS`.

## Evidence

- `code2logic/data_flow.py` — model, builders, digest and validation.
- `code2logic/__init__.py` — public re-exports.
- `tests/test_data_flow.py` — 18 tests; run: `python3 -m pytest tests/test_data_flow.py -q`.
- Result: `18 passed in 0.37s`, `GOV-PASS: passed (0 errors, 0 warnings)`.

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
