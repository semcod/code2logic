# Ticket 022: Make local verification independent of LiteLLM remote cost map

- **ID**: ticket-022
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-10

## Goal and scope

## Goal and scope

Naprawa fałszywego FAIL w lokalnej weryfikacji (`onedev/local-verify`): gate padał na
sieciowym pobieraniu mapy kosztów LiteLLM w środowisku bez internetu, mimo że testy
przechodzą.

## Root cause (dowód)

Executor lokalnej publikacji (`ifuri-onedev-pr-executor-*`) publikował:

```
PR #28: local verification failed: LiteLLM:WARNING: get_model_cost_map.py:509 -
        LiteLLM: Failed to fetch remote model cost map from ...
PR #29: local verification failed: (identycznie)
```

`code2logic/__init__.py` importuje moduły LLM (przez `subactor-subllm`), więc pierwszy
`import code2logic` uruchamia LiteLLM, który próbuje pobrać zdalną mapę kosztów.
W sandboxie bez sieci to pobieranie kończy się ostrzeżeniem/błędem i gate raportuje
porażkę, mimo że sam zestaw testów jest zielony.

## Zmiana

- `code2logic/__init__.py` — `os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")`
  **przed** importami podmodułów (działa dla CLI, pluginu pytest i użycia bibliotecznego).
- `tests/conftest.py` — ten sam `setdefault` przed importem `code2logic.models`, aby
  konfiguracja obowiązywała również przy bezpośrednim uruchomieniu pytest.

Brak zmiany zachowania produktu: wymuszona jest wyłącznie lokalna (wbudowana) mapa
kosztów; nie jest wyłączane żadne inne API LiteLLM.

## Acceptance criteria

- [x] AC-01: `import code2logic` ustawia `LITELLM_LOCAL_MODEL_COST_MAP` zanim LiteLLM
      zostanie zaimportowany.
- [x] AC-02: `tests/conftest.py` ustawia flagę przed jakimkolwiek importem pakietu.
- [x] AC-03: Pełny zestaw testów przechodzi w symulacji offline
      (`http_proxy/https_proxy=http://127.0.0.1:9`, flaga usunięta z otoczenia):
      `406 passed`, `0` wystąpień „Failed to fetch remote model cost map".
- [x] AC-04: Zachowanie produktu bez zmian — żadne inne wywołania LiteLLM nie są
      modyfikowane.

## Evidence

- Log gate'a: `ifuri-onedev-pr-executor-2` (PR #28) i `-fast-2` (PR #29).
- Symulacja offline: `.subactor/recovery/c2l-offline-gate.log` → `406 passed`.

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
