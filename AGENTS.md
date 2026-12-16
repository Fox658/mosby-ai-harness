# AGENTS.md — agentic-workflow-mosby (project instructions)

Read `CONTEXT.md` first for the whole picture (architecture, contracts, pipeline, current status). This file is the short, always-loaded version. Area-specific nested `AGENTS.md` files exist only for `adapters/` and `services/` (the contract/runtime areas); other areas are covered by the relevant `CONTEXT.md` sections — nested files are added only where an area has distinct contracts/conventions at meaningful scale, to keep the repo readable.

## Project snapshot

- Python harness module for deterministic multi-step agentic workflows (code generation/validation). Probabilistic LLM steps are wrapped in strict Pydantic contracts, context budgets, bounded retries, and human handoff (`review_pending`) instead of crashes.
- Python >=3.14.7, Pydantic v2, uv/uv_build packaging. Role: Software Architect & Code Reviewer. Skills named for this project: `python`, `architecture`, `code-review` (plus the project-local `mosby-contracts` skill in `.opencode/skills/`).
- Pipeline (`config/workflow.yaml`, `feature-scaffold-pipeline`): `context_ingest` (sync, produces `ProjectContext`) → `planner` (LLM, `TaskGraph`) → `code_generator` (LLM, `CodeDiffBundle`) → `validator` (sync deterministic, `ValidationResult`). Handoff policy: `strict_contract_check`; fallback: `review_pending_on_validation_fail`.
- Key files: `services/agent_runtime.py` (runtime), `model/` (all Pydantic schemas + runtime exceptions — `model/runtime_models.py` and `model/exceptions.py`), `adapters/` (step executors), `agentic_runtime/` (session + events), `config/` (workflow + harness settings), `tests/harness_contracts.py` (contract tests).

## Hard constraints

- Always validate adapter output against the Pydantic schemas in `model/runtime_models.py` (exceptions in `model/exceptions.py`) before the next step proceeds. Use Pydantic v2 APIs (`model_validate`, `min_length`, `field_validator` with `ValidationInfo`) — v1 signatures in the current code are known suspects, see `CONTEXT.md` §7.
- On validation failure use the `review_pending` policy: bounded retries, then `WorkflowPauseError` with a review payload for a human. No silent failures — errors surface as `ValidationConstraintError` with field-level detail.
- `context_budget: 4096` in `config/harness_settings.json` is this harness's *internal* budget setting. It is **not** the LLM context window (the local Ollama model here is configured for 131072 tokens in OpenCode). Do not confuse the two; units/behavior of the harness budget must be verified in `services/agent_runtime.py` before relying on them. Separately, `SessionManager` enforces a byte budget (`max_context_bytes`, default 32MB in `agentic_runtime/session_manager.py`).
- `trace_id` is required for observability (`config/harness_settings.json`).

## Anti-hallucination working rules

- Read the relevant nested `AGENTS.md` and `CONTEXT.md` section before editing an area. Read the actual code before asserting what it does — several adapters are stubs/mocks (see `adapters/AGENTS.md`), `controllers/` is empty, and `CONTEXT.md` §7–8 is the verified status list.
- Verify before claiming: run the tests (below), cite file paths for claims, and explicitly list pre-existing failures vs. regressions you introduced. Never report a stub as implemented.
- If a fact is not in code or docs, say it is unknown instead of inventing it (names, fields, registry keys, commands).
- When a change alters status, contracts, or gaps, update `CONTEXT.md` §8 (living status/decisions) and the relevant nested `AGENTS.md` in the same change. Docs are part of the deliverable.

## Guardrails (shell execution)

Shell is PowerShell — use $LASTEXITCODE, never %ERRORLEVEL%. Never run the same command 3 times without progress; if output is identical twice, stop and report. Never dump a whole session export into context; read files selectively.

- Locate executables with `Get-Command <name>` — never bare `where` (in PowerShell that is the `Where-Object` alias, not `where.exe`).
- No `&&` chains and no Unix utilities (`head`, `tail`, `which`, `cd /tmp`) — use `;` separators, PowerShell equivalents, and full Windows paths.
- Empty output means the answer is "none" — do not rerun the command hoping for a different result.
- Before any shell command, check that you have not already run it, or an equivalent command, this turn. Use the previous output instead of rerunning.
- Prefer the read/glob/grep tools for file inspection; use shell only to execute or test.

## Verification commands (honest current state, 2026-12-13)

- Working test run: `uv run --no-project --with pytest python -m pytest tests/harness_contracts.py -q` → **19 passed, 0 failed** (agent_runtime + contract fixes landed). This is the current green baseline; do not claim green on an older 9/10 baseline.
- `uv run pytest tests/ -v` (the test file's docstring command) still fails before collecting tests: project build expects a missing `src/agentic_workflow_mosby/__init__.py` package, and pytest is not a declared dependency in `pyproject.toml`. Use the `--no-project --with pytest` form.
- Syntax check: `uv run --no-project python -m compileall adapters services agentic_runtime tests`

## Tools for this project

`read`, `write`, `edit`, `shell` (plus glob/grep for inspection). Prefer read/glob/grep over shell for looking at the repo.
