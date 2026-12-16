# Agentic Workflow Mosby - Context & Architecture Guide

> **Purpose of this document**: This file is a high-density, structured context map for local LLMs/agents working on this codebase. Read this first to understand the architecture, data contracts, and execution flow without needing to scan every file. It is designed to minimize context degradation.

---

## 1. Project Overview

**Agentic Workflow Mosby** is a prototype harness module for orchestrating deterministic, multi-step agentic workflows (specifically targeting code generation and validation, often for Ruby/Rails projects).

**Core Philosophy**: Probabilistic LLM execution must be wrapped in deterministic guardrails. The harness enforces strict input/output contracts, context budgeting, retry limits, and graceful human-in-the-loop handoffs.

**Current State**: The architecture and interfaces are built out, but many adapters and entry points are still stubs/placeholders. There are no active LLM API calls or real file system validations yet.

---

## 2. Directory Map

```text
.
├── adapters/               # Pluggable step executors (context, planning, synthesis, validation)
├── agentic_runtime/        # Core infrastructure for sessions and event streaming
├── config/                 # Workflow definitions and harness settings
├── controllers/            # API/UI entry points (currently empty stub)
├── model/                  # Pydantic data contracts (runtime_models.py) + runtime exceptions (exceptions.py)
├── services/               # Core execution engine (AgenticRuntime)
├── tests/                  # Contract tests
├── tools/.keep             # Placeholder dir (kept for git; content moved to model/exceptions.py, 2026-12-16)
├── production_hardening.md # Design notes for scaling to production
├── prompts.yaml            # Prompt templates for LLM adapters
└── pyproject.toml          # Python project metadata (requires Python >=3.14.7, uses Pydantic v2)
```

---

## 3. Core Components

### A. `AgenticRuntime` (`services/agent_runtime.py`)
The heart of the harness. It executes a workflow step-by-step.
- **`start_session(user_input, context_kwargs)`**: Initializes a `WorkflowState` and returns a `trace_id`.
- **`step(step_name, inputs, trace_id)`**: Executes a single step. It:
  1. Looks up step config in `workflow.yaml`.
  2. Calls the appropriate adapter via `_execute_adapter`.
  3. Checks the **context budget** via `SessionManager`.
  4. Validates output against the expected **Pydantic schema**.
  5. Handles retries on `ValidationConstraintError` (injects errors back into inputs).
  6. Emits events (`STEP_START`, `VALIDATION_PASS`, etc.).
  7. Raises `WorkflowPauseError` if retries are exhausted (human handoff).

### B. `SessionManager` (`agentic_runtime/session_manager.py`)
Tracks session state and enforces **context budgets**.
- Statuses: `QUEUED`, `RUNNING`, `PAUSED`, `COMPLETED`, `FAILED`, `EXPIRED`.
- `step(...)` increments `context_size_bytes` and pauses the session if `max_context_bytes` (default 32MB) is exceeded. This is a graceful degradation mechanism.

### C. `EventEmitter` (`agentic_runtime/event_stream.py`)
A framework-agnostic event bus for streaming updates to UIs (e.g., Rails frontend).
- Event types: `STEP_START`, `TOOL_CALL`, `VALIDATION_PASS`, `VALIDATION_FAIL`, `REVIEW_PENDING`, `WORKFLOW_COMPLETE`, `SESSION_INTERRUPTED`.
- Supports multiple listeners per `session_id`.

### D. Adapters (`adapters/`)
Pluggable components that implement the actual work of each step.

| Adapter | File | Role | Status |
|---------|------|------|--------|
| `RepoContextExtractor` | `context_extractor.py` | Scans repo for naming conventions, module boundaries, auth patterns, and DB schema (first 500 chars). Deterministic, no LLM. | Implemented |
| `TaskPlanner` | `planner.py` | Decomposes a request into a `TaskGraph` of `TaskStep`s. | Mock/Stub |
| `CodeSynthesizer` | `synthesizer.py` | Generates a `CodeDiffBundle` (unified diffs) from tasks + context. | Stub |
| `ValidationGuardrail` | `validator.py` | Runs linters (rubocop, rspec, brakeman) against generated diffs. | Mock (returns empty errors) |

### E. Data Contracts (`model/runtime_models.py`)
All inter-step communication uses strict Pydantic models.
- **`ProjectContext`**: `naming_conventions`, `module_boundaries`, `auth_patterns`, `db_schema_snippet`, `cache_version`.
- **`TaskGraph`**: List of `TaskStep`s (name, input_context, expected_artifact, prompt_template_key).
- **`CodeDiffBundle`**: `diffs` (list of dicts), `target_paths`, `estimated_impact`.
- **`ValidationResult`**: `passed`, `errors`, `suggestions`, `confidence_score`.

---

## 4. Workflow Execution Flow (`config/workflow.yaml`)

The default pipeline is `feature-scaffold-pipeline`:

1. **`context_ingest`** (`sync` / `repo_context_extractor`)
   - Extracts `ProjectContext` from the repo.
   - Constraints: `curated_paths`, `max_depth`.
2. **`planner`** (`llm` / `task_planner`)
   - Input: `ProjectContext`
   - Output: `TaskGraph`
   - Constraints: `require_conventions`, `max_subtasks`.
3. **`code_generator`** (`llm` / `code_synthesizer`)
   - Input: `TaskGraph`, `ProjectContext`
   - Output: `CodeDiffBundle`
   - Constraints: `diff_format: unified`, hard fails on syntax/schema.
4. **`validator`** (`sync_deterministic` / `rubocop_linter`)
   - Input: `CodeDiffBundle`
   - Output: `ValidationResult`
   - Constraints: `auto_retry: false`, `fail_threshold: 1`.

**Handoff Policy**: `strict_contract_check`
**Fallback Mode**: `review_pending_on_validation_fail`

---

## 5. Configuration (`config/harness_settings.json`)

Key settings:
- `context_budget`: Max tokens/bytes before pausing.
- `step_timeout_seconds`: 25
- `retry_policy`: max 2 attempts, backoff 300ms, fallback to `review_pending`.
- `observability`: trace IDs required.

---

## 6. Design Patterns & Constraints

- **Strict Contracts**: Every adapter output must validate against a Pydantic model before the next step proceeds.
- **Graceful Degradation**: Instead of crashing, the runtime pauses (`WorkflowPauseError`) and yields a `review_payload` for a human when:
  - Validation retries are exhausted.
  - Context budget is exceeded.
  - An LLM call times out.
- **No Silent Failures**: Errors are wrapped in `ValidationConstraintError` with field-level details injected back into the next retry's inputs.
- **Token Bloat Prevention**: Validation errors are truncated to 5 in retries; DB schema snippets are capped at 500 chars.
- **Config/Code Sync**: Every `output_schema` in `config/workflow.yaml` must be a class in `model/runtime_models.py`, and every `adapter` name must be registered in `services/agent_runtime.py` (`AdapterRegistry`). Keep all three in sync when adding steps.
- **Legacy Template Paths**: `workflow.yaml` step 1 constraints still list Ruby/Rails `curated_paths` (`app/models/`, `db/schema.rb`, `config/routes.rb`) from the template's origin — verify against this Python repo before relying on them.

---

## 7. Important Gaps / TODOs for the Local Model

Verified status as of 2026-12-13 (several earlier notes here were outdated — trust this section, the root `AGENTS.md`, and the `adapters/`+`services/` nested `AGENTS.md` files over older summaries):

- `controllers/agentic_workflow_controller.py` is **empty (0 lines)**. There is no API/UI entry point yet.
- `prompts.yaml` is **populated** (~5 KB of LLM adapter templates).
- `adapters/planner.py` — **RESOLVED 2026-12-15 (Ticket 1)**: `TaskPlanner.execute(self, inputs, trace_id) -> StepResult` now matches `AdapterInterface`; returns `StepResult(output=TaskGraph, trace_id=...)`; `_load_prompt` implemented (soft-fail to `{}` on missing/unreadable template); `input_context` values reference real pipeline keys; mock validated via `TaskGraph.model_validate`; covered by `TestTaskPlanner` (5 tests). Still a deterministic mock (no LLM call).
- `adapters/synthesizer.py` is a stub: `synthesize()` is a bare `pass`, and `_load_prompt` is called but not defined.
- `adapters/validator.py` helpers are placeholders returning `[]`/0-1 confidence, and `execute()` references `CodeDiffBundle` fields that do not exist (`diff_content`, `expected_artifacts`).
- `model/runtime_models.py` (schemas, formerly `adapters/tools.py`) — **RESOLVED** (2026-12-13): `TaskGraph.check_step_ordering` (v1-style validator referencing a non-existent `expected_artifacts`) removed; `min_items` → `min_length` (Pydantic v2). `ProjectContext` fields are now **required** (strict contract, `ProjectContext()` raises).
- `tests/harness_contracts.py` is a real contract suite (9 test classes incl. `TestTaskPlanner`) — now **24 passed / 0 failed** via `uv run --no-project --with pytest python -m pytest tests/harness_contracts.py -q` (baseline was **9 passed / 10 failed**; 19 passed after the 2026-12-13 runtime/contract fixes; +5 planner tests 2026-12-15). All failures were resolved: schema contract fixes, `EventType.SESSION_START`, test-side `TestCase`/`EventEmitter`/child-mock fixes, and `agent_runtime` runtime bugs (see §8 decision log 2026-12-13). Known remaining gap: the test docstring command `uv run pytest …` still fails at project build (missing `src/agentic_workflow_mosby/__init__.py`; pytest not a declared dependency) — use the `--no-project --with pytest` form.
- `pyproject.toml` declares console script `agentic-workflow-mosby = "agentic_workflow_mosby:main"`, but no such package exists in the repo.
- `SessionManager` requires an injected `db_store` (`upsert_session`/`get_session`/`update_session`/`pause_session`/`purge_expired_sessions`); no concrete store implementation exists in the repo yet. Its `step()` pauses with reason `context_budget_exceeded` past `max_context_bytes`. Quirk: `last_activity_ms` stores `time.time()` seconds despite the name.
- `AgenticRuntime` now has an `AdapterRegistry` (`register/get/is_registered/register_all`) — older notes about a missing registry/`_execute_adapter` no longer apply. Read `services/agent_runtime.py` and `services/AGENTS.md` before changing step execution.

---

## 8. Living Status & Decisions (maintain this section)

This section is the current-truth record. When a change alters implementation status, contracts, or known gaps, update §7, the affected nested `AGENTS.md`, and the decision log below **in the same change**. Never leave a stub recorded as implemented.

### Status matrix (verified 2026-12-13)

| Area | Status | Evidence |
|---|---|---|
| `model/runtime_models.py` schemas | Implemented, strict contracts (v1-validator/deprecation suspects resolved); exceptions in `model/exceptions.py` | 24/24 passing |
| `adapters/context_extractor.py` | Implemented; construction aligned to strict `ProjectContext`; `execute` signature/return still not wired to `AdapterInterface` (gap) | see §7 |
| `adapters/planner.py` | Implemented mock (Ticket 1 fixed 2026-12-15); `execute(self, inputs, trace_id) -> StepResult` matches `AdapterInterface`; output validated via `TaskGraph.model_validate`; 5 contract tests | `TestTaskPlanner` in `tests/harness_contracts.py` |
| `adapters/synthesizer.py` | Stub (`pass`, missing `_load_prompt`) | 9 lines |
| `adapters/validator.py` | Placeholders + schema field mismatches | `_run_linter` returns `[]` |
| `services/agent_runtime.py` | Registry + runtime present; contract bugs fixed (EventType, list/dict config, StepResult unwrap, budget, trace_id); tests green | `tests/harness_contracts.py` 19/19 |
| `agentic_runtime/` | Session + events implemented; needs injected store | `session_manager.py`, `event_stream.py` |
| `config/` | Pipeline + settings defined | `workflow.yaml`, `harness_settings.json` |
| `controllers/` | Empty | 0 lines |
| `tests/` | Real suite, **24 passed / 0 failed** | working command in root `AGENTS.md` |

### Decision log

- **2026-12-13** — Added layered markdown context system: root `AGENTS.md`, nested `AGENTS.md` per top-level directory, this living-status section, project skill `mosby-contracts`, and project subagent `contract-reviewer`. Reason: give local/OpenCode agents a verified whole-project picture per area, minimizing hallucinated status/contracts. Also recorded the honest test baseline (9/10) and the broken `uv run` project build instead of the outdated placeholder/empty notes that were here before.
- **2026-12-13** — Slimmed to the hybrid layout: kept nested `AGENTS.md` only in `adapters/` and `services/` (the contract/runtime areas), removed the nested files from `agentic_runtime/`, `config/`, `tests/`, and `controllers/`, and folded their unique facts into §6–7 above. Reason: a nested agent file in every directory of a 12-file repo looks unorganized to human readers and duplicates status facts across files (drift risk); nested files are now reserved for areas with distinct contracts/conventions at meaningful scale. The global `project-bootstrap` agent and template were updated with the same criteria.
- **2026-12-13** — Fixed `agent_runtime` and brought contract tests to green (19/19). Changes: (1) `EventType.SESSION_START` added to the shared `event_stream.EventType`; (2) `step()` now resolves `steps` as either dict or list-of-steps (matches `workflow.yaml`); (3) adapters returning a `StepResult` are unwrapped so the chain carries the artifact; (4) budget check is real (`SessionManager`-backed when injected, else in-memory per-session running total) and `WorkflowPauseError` carries the correct `trace_id` (removed the `WorkflowState.trace_id` AttributeError); (5) `ValidationError` from an adapter now propagates; (6) `min_items` → `min_length` and the broken `TaskGraph.check_step_ordering` validator removed; (7) `ProjectContext` fields made required (strict contract) and `RepoContextExtractor.execute` rewritten to build a complete `ProjectContext`. Test-side: classes subclass `TestCase`, `EventEmitter` imported at top, child-mock `return_value` used in `test_run_pipeline`. Residual gap: `RepoContextExtractor.execute(self, repo_root)` still does not match `AdapterInterface.execute(inputs, trace_id) -> StepResult` — wiring interface is unknown/unimplemented.
- **2026-12-15** — Fixed `adapters/planner.py` (Ticket 1) and extended contract tests to 24/24. Changes: (1) `execute(self, inputs, trace_id) -> StepResult` — added `self` (was defined without it, so it could not be called on an instance) and aligned return to the `AdapterInterface` contract (raw `TaskGraph` → wrapped `StepResult`); (2) `_load_prompt` implemented (was a bare `pass` returning `None`): parses JSON/YAML, soft-fails to `{}` on missing/unreadable file since the mock does not depend on template content; (3) `input_context` values corrected to reference real pipeline context keys (`ProjectContext`, `requirements.json`, `convention_map.json`) instead of fabricated artifact names; (4) mock graph validated via `TaskGraph.model_validate` before return to catch schema drift early. Added `TestTaskPlanner` (5 tests) to `tests/harness_contracts.py`. Still a deterministic mock — no LLM call (deferred to a later ticket).
- **2026-12-16** — Consolidated contract locations and cleaned up package layout. Changes: (1) added `model/__init__.py` (re-exports all models + exceptions) and created `model/exceptions.py` (moved `ValidationError`/`ValidationConstraintError` from the former `tools/runtime_tools.py`); (2) deleted the root `tools/` directory and left `tools/.keep` as a git-visible placeholder; (3) updated all 5 import references from `tools.runtime_tools` → `model.exceptions` (`services/agent_runtime.py`, `adapters/__init__.py`, `adapters/validator.py`, `tests/harness_contracts.py` ×2); (4) synced docs (root `AGENTS.md`, `adapters/AGENTS.md`, `CONTEXT.md` §2/§3E/§7/§8) to the new `model/` layout. Rationale: `adapters/` is the wrong home for shared data contracts (runtime + tests + adapters all import them), and a root `tools/` holding only two exceptions was confusingly named. All 24 contract tests still pass after the move.
