# Ticket 023: PIPE-007 Code2Logic: Ekstrakcja warunkow i petli

- **ID**: ticket-023
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-10

## Goal and scope

PIPE-007 — **ekstrakcja warunków i pętli** jako publiczny, stabilny model danych
(schema `code2logic.control_flow/v1`), na którym pipeline może planować fale DAG
i bramkować efekty bez parsowania AST.

## Zmiana

`code2logic/control_flow.py`:
- `Condition` — `if` / `elif` / `while` / `assert` / `ternary` / `except` /
  `match_guard`, z tekstem wyrażenia, linią, liczbą gałęzi i flagą negacji
- `Loop` — `for` / `while` / `comprehension`, z celem, iteratorem, głębokością
  zagnieżdżenia oraz dowodami `break` / `continue` / `else` (break z zagnieżdżonej
  pętli nie jest przypisywany do zewnętrznej)
- `SymbolControlFlow` — warunki, pętle, `max_loop_depth` i **estymowana**
  złożoność cyklomatyczna (1 + warunki + pętle; jawnie oznaczona jako estymacja)
- `ControlFlowReport` — `names()`, `symbol()`, `with_loops()`, `branching()`,
  `to_dict`/`from_dict`/`to_json`/`from_json`, `digest`, `validate`
- `extract_control_flow(source)` — deterministyczny, fail-closed (nieznany rodzaj,
  zła liczba gałęzi/głębokość, obcy symbol, duplikat, zła schema → `ValueError`)

## Acceptance criteria

- [x] AC-01: Wersjonowana schema `code2logic.control_flow/v1` z walidacją fail-closed.
- [x] AC-02: `if`/`elif`/`while`/`assert`/`ternary`/`except`/`match_guard` są
      rozróżniane wraz z liczbą gałęzi.
- [x] AC-03: Pętle `for`/`while`/`comprehension` mają cel, iterator, głębokość
      i dowody `break`/`continue`/`else`.
- [x] AC-04: Metody używają symboli kwalifikowanych (`Class.method`).
- [x] AC-05: Raport jest deterministyczny, przechodzi JSON round-trip i zachowuje
      digest; złożoność jest jawnie estymacją.
- [x] AC-06: `pytest tests/test_control_flow.py` → 15 passed; pełny zestaw repo
      → 423 passed, `GOV-PASS`.

## Evidence

- `code2logic/control_flow.py`, `tests/test_control_flow.py`
- `code2logic/__init__.py` — re-eksporty (`CONTROL_FLOW_SCHEMA`, `Condition`,
  `Loop`, `SymbolControlFlow`, `ControlFlowReport`, `extract_control_flow`)
- `pytest tests -q` → `423 passed in 9.04s`, `GOV-PASS`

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
