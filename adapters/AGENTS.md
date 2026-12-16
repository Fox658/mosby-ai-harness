# adapters/ — step executors and contracts

Read `../CONTEXT.md` §3D–E first. This directory implements the workflow steps; the Pydantic contracts live in `model/runtime_models.py` and the runtime exceptions in `model/exceptions.py`.

## Contracts (`model/runtime_models.py`) — read before touching any adapter

- `ProjectContext`: `naming_conventions`, `module_boundaries`, `auth_patterns`, `db_schema_snippet`, `common_files`, `cache_version`, `last_updated` — **all required** (strict contract, `ProjectContext()` raises; `db_schema_snippet` is Optional/None-allowed).
- `TaskStep` (`name`, `input_context`, `expected_artifact`, `prompt_template_key`), `TaskGraph` (`steps` `min_length=1`, `context_dependencies`).
- `CodeDiffBundle`: `diffs` (`min_length=1`), `target_paths`, `estimated_impact`. There are **no** `diff_content` or `expected_artifacts` fields.
- `ValidationResult`: `passed`, `errors` (list of dicts), `suggestions`, `confidence_score`, `step_name`.
- Exceptions: `ValidationError`, `ValidationConstraintError(step_name, errors, schema_type)` — field-level errors must be carried, never swallowed.
- The `TaskGraph.check_step_ordering` v1-style validator and `min_items` deprecations are **resolved**: the validator was removed and `min_items` → `min_length` (Pydantic v2).

## Adapter status (verified 2026-12-13 — do not assume working)

- `context_extractor.py` — `RepoContextExtractor`. Deterministic logic implemented; `execute()` now builds a complete `ProjectContext` (dict → `ProjectContext(**data)`), consistent with the strict contract. **Gap:** its signature `execute(self, repo_root: str) -> ProjectContext` does not match `AdapterInterface.execute(self, inputs, trace_id) -> StepResult` — it is not yet wired into the runtime and `repo_root`/return conventions are unimplemented. Also: `common_files` is not computed (returned as `[]`), and `curated_paths`/`_compute_repo_hash` contain latent logic to review.
- `planner.py` — `TaskPlanner` returns a deterministic mock `TaskGraph`. **Fixed 2026-12-15 (Ticket 1):** `execute(self, inputs, trace_id) -> StepResult` now matches `AdapterInterface` (was defined without `self`), returns `StepResult(output=TaskGraph, trace_id=...)`, `_load_prompt` is implemented (soft-fail to `{}` when the template is missing/unreadable), `input_context` values reference real pipeline keys (`ProjectContext`, `requirements.json`, `convention_map.json`), and the mock is validated via `TaskGraph.model_validate` before return. Covered by `TestTaskPlanner` (5 tests) in `tests/harness_contracts.py`. Still a deterministic mock — no LLM call (that is a later ticket).
- `synthesizer.py` — `synthesize()` is a bare `pass` (returns `None`) and `_load_prompt` is called in `__init__` but not defined. Stub.
- `validator.py` — `ValidationGuardrail` helpers are placeholders (`_run_linter` and `_validate_dependencies` return `[]`, confidence is a 0/1 heuristic), and `execute()` references non-existent `CodeDiffBundle` fields (`diff_content`, `expected_artifacts`) plus a class-level `ValidationResult.suggestions.append`. Broken scaffold until fixed and covered by tests.

## Rules

- Validate every output with Pydantic v2 (`model_validate`) against the schemas in `model/runtime_models.py`; on violation raise/return `ValidationConstraintError` (from `model/exceptions.py`) with field-level errors for the runtime's retry injection.
- No raw LLM API calls outside adapters; keep deterministic steps (extraction, validation) deterministic.
- When implementing a stub, update its status here and in `../CONTEXT.md` §8 in the same change, and add/extend contract tests in `../tests/`.
