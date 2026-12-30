# Ticket 026: close-dockuri-output-schemas

- **ID**: ticket-026
- **Owner**: antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Close `outputSchema` contracts for all 6 operations in `code2logic/dockuri.json` (`wellmanifest.dockuri/manifest/v1`) matching exact `to_dict()` shapes, and add recursive closed-schema assertions in `tests/test_dockuri_manifest.py`.

Zero edits to runtime `.py` files. Preserves `authority: "catalog_only_no_execution_grant"`, `grants_execution_authority: false`, and `production_gate: HOLD`.

## Acceptance criteria

- [x] AC-01: All 6 operations in `code2logic/dockuri.json` classify as `closed` under CoTutorial `_classify_output_schema`; `pytest tests/test_dockuri_manifest.py`, `ruff`, `governance-check.sh`, and `wellman check` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
