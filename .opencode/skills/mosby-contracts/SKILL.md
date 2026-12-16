---
name: Mosby Contracts
description: Use when working in the agentic-workflow-mosby repo on adapters, Pydantic schemas, the runtime, config, or contract tests — keeps changes aligned with CONTEXT.md status and the nested AGENTS.md rules instead of assuming stub behavior.
---

# Mosby Contracts

## Before changing anything

1. Read `CONTEXT.md` §8 (living status) and §7 (verified gaps), then `adapters/AGENTS.md` or `services/AGENTS.md` if working in those areas; for other areas, use the relevant `CONTEXT.md` section (nested files exist only where contracts/conventions are distinct at scale).
2. Read the actual code for the files involved. Several components are stubs or broken scaffolds — never build on assumed behavior (see the status matrix in `CONTEXT.md` §8).

## Contract rules

- Schemas live in `model/runtime_models.py` (exceptions in `model/exceptions.py`). Validate with Pydantic v2 (`model_validate`); field errors become `ValidationConstraintError` with field-level detail. Keep `config/workflow.yaml` schema/adapter names in sync with the `model/runtime_models.py` classes and `AdapterRegistry` registrations in `services/agent_runtime.py`.
- Failures degrade to `review_pending` / `WorkflowPauseError` with a review payload — never silent errors or crashes on validation/budget exhaustion.
- Distinguish the three budgets: harness `context_budget: 4096` (`config/harness_settings.json`), `SessionManager.max_context_bytes` (32MB default, bytes), and the LLM context window. Verify units in code before relying on them.

## Verify before claiming done

- Run: `uv run --no-project --with pytest python -m pytest tests/harness_contracts.py -q`
- Compare against the recorded baseline (9 passed / 10 failed on 2026-12-13; see `CONTEXT.md` §7). Report pre-existing failures separately from regressions. Never claim green without running it.

## Keep the picture current

- If your change alters status, schemas, registry names, or gaps: update `CONTEXT.md` §7–8 (status matrix + decision log) and the affected nested `AGENTS.md` in the same change.
- Shell work follows the PowerShell guardrails in the root `AGENTS.md` (no rerunning identical commands, `Get-Command`, `$LASTEXITCODE`, no Unix-isms).
