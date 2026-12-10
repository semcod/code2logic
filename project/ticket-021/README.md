# Ticket 021: DAG-024 Code2Logic: Analiza konfliktow zasobowych

- **ID**: ticket-021
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-10

## Goal and scope

DAG-024 — **resource-conflict analysis**: decide which symbols may run in the same
DAG wave and which must be serialised because they touch the same shared resource.

Delivered contract `code2logic.conflicts/v1` in `code2logic/conflicts.py`:
- `ResourceAccess` — `resource` key (`global:<name>`, `env:<KEY>`, `file:<path>`,
  `port:<n>`, `device:gpu`, `cwd:<path>`), `kind`, `mode` (`read`/`write`/`execute`),
  `symbol`, `line`, `evidence`
- `ResourceConflict` — `resource`, `kind`, `symbols`, `modes`, `severity`
  (`blocking` when a write is shared, `shared-read` when only reads/executes)
- `ConflictReport` — `accesses`, `conflicts`, `resources()`, `accesses_for()`,
  `conflicts_for()`, `blocking()`, `can_run_in_parallel(left, right)`,
  `to_dict`/`from_dict`/`to_json`/`from_json`, `digest`, `validate`
- `analyze_resource_conflicts(source)` — deterministic AST analysis; conflicts
  require at least two distinct symbols

Detected access patterns: `os.getenv`/`os.environ[...]` (read/write),
`open(...)` with real mode parsing, `Path(...)`, `read_text`/`write_text`,
`os.chdir`/`os.getcwd`, `socket.bind`/`socket.connect` (literal port),
`torch.device`/`torch.cuda`, `subprocess(... cwd=...)`, `global` declarations and
module-level reads. Dynamic targets are recorded as `<dynamic>` rather than
silently dropped.

## Acceptance criteria

- [x] AC-01: Versioned schema `code2logic.conflicts/v1` with fail-closed validation
      (unknown kind, mode, severity, schema and unknown-resource conflicts rejected).
- [x] AC-02: Env, global, file, port, device and cwd resources are keyed
      deterministically and recorded with evidence and line.
- [x] AC-03: Severity is `blocking` when any access writes, `shared-read` when only
      reads/executes; single-writer resources are not reported as conflicts.
- [x] AC-04: `can_run_in_parallel(left, right)` answers the DAG wave question
      directly.
- [x] AC-05: Report is deterministic, JSON round-trips losslessly and preserves
      whole-report digests.
- [x] AC-06: `pytest tests/test_conflicts.py tests/test_effects.py tests/test_data_flow.py`
      passes (52 tests) with `GOV-PASS`.

## Evidence

- `code2logic/conflicts.py` — model, collector, conflict assembly.
- `code2logic/__init__.py` — public re-exports (`CONFLICTS_SCHEMA`,
  `ConflictReport`, `ResourceAccess`, `ResourceConflict`,
  `analyze_resource_conflicts`).
- `tests/test_conflicts.py` — 16 tests; combined run: `52 passed in 0.54s`,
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
