# adapters/ — step executors and contracts

Read `../CONTEXT.md` §3D–E first. This directory implements the workflow steps; `tools.py` defines every inter-step contract.

## Contracts (`tools.py`) — read before touching any adapter

- `ProjectContext`: `naming_conventions`, `module_boundaries`, `auth_patterns`, `db_schema_snippet`, `common_files`, `cache_version`, `last_updated`.
- `TaskStep` (`name`, `input_context`, `expected_artifact`, `prompt_template_key`), `TaskGraph` (`steps`, `context_dependencies`).
- `CodeDiffBundle`: `diffs`, `target_paths`, `estimated_impact`. There are **no** `diff_content` or `expected_artifacts` fields.
- `ValidationResult`: `passed`, `errors` (list of dicts), `suggestions`, `confidence_score`, `step_name`.
- Exceptions: `ValidationError`, `ValidationConstraintError(step_name, errors, schema_type)` — field-level errors must be carried, never swallowed.
- Known suspect: `TaskGraph.check_step_ordering` uses a Pydantic v1-style validator signature and a non-existent `expected_artifacts` value; `min_items` is deprecated in v2. Verify against `tests/` before relying on it.

## Adapter status (verified 2026-12-13 — do not assume working)

- `context_extractor.py` — `RepoContextExtractor`. Read the file before relying on extraction details; `CONTEXT.md` §3D summarizes its intended deterministic role.
- `planner.py` — `TaskPlanner` returns a deterministic mock `TaskGraph`, but `execute()` is defined **without `self`** (line 11) and `_load_prompt` is a `pass`. Treat as broken scaffold, not a working planner.
- `synthesizer.py` — `synthesize()` is a bare `pass` (returns `None`) and `_load_prompt` is called in `__init__` but not defined. Stub.
- `validator.py` — `ValidationGuardrail` helpers are placeholders (`_run_linter` and `_validate_dependencies` return `[]`, confidence is a 0/1 heuristic), and `execute()` references non-existent `CodeDiffBundle` fields (`diff_content`, `expected_artifacts`) plus a class-level `ValidationResult.suggestions.append`. Broken scaffold until fixed and covered by tests.

## Rules

- Validate every output with Pydantic v2 (`model_validate`) against `tools.py` schemas; on violation raise/return `ValidationConstraintError` with field-level errors for the runtime's retry injection.
- No raw LLM API calls outside adapters; keep deterministic steps (extraction, validation) deterministic.
- When implementing a stub, update its status here and in `../CONTEXT.md` §8 in the same change, and add/extend contract tests in `../tests/`.
