# services/ — execution engine

Read `../CONTEXT.md` §3A first. `agent_runtime.py` (~505 lines) is the heart of the harness.

## Key pieces

- `StepResult`, `WorkflowState`, `WorkflowPauseError` (with `to_review_payload()` — the human handoff payload).
- `AdapterInterface.execute(inputs, trace_id) -> StepResult` — the adapter contract.
- `AdapterRegistry` — `register` / `get` / `is_registered` / `register_all`. Step/adapter names in `config/workflow.yaml` must match registered names; unknown adapters must fail loudly, not silently skip.
- `AgenticRuntime`: `start_session`, `step` (resolve `steps` as dict **or** list-of-steps → registry adapter → unwrap a returned `StepResult` → context-budget check → Pydantic validation → bounded retry with field errors injected → emit events → `WorkflowPauseError` when retries exhaust), `run_pipeline`, `cancel`, `_emit`, `_check_context_budget`, `_validate_output`, `get_tracers`.
  - `__init__` accepts an optional `session_manager` (delegated, DB-backed budget via `session_manager.step()`) and `max_context_bytes` (in-memory per-session running total); budget check is now real, no longer a no-op stub.
  - `EventType` is the shared `agentic_runtime.event_stream.EventType` enum (now includes `SESSION_START`).
  - `ValidationError` raised by an adapter propagates as-is (hard contract violation); `WorkflowPauseError` carries the correct `trace_id`.

## Rules

- Graceful degradation is the contract: pause with `review_pending` instead of crashing on validation exhaustion, budget overflow, or timeouts.
- No silent failures: validation errors must be truncated/injected into retries as field-level detail, and final failures must produce a review payload.
- Keep `trace_id` flowing through every step/event. Read the actual `step()` implementation before changing retry/budget/validation behavior — older notes in `CONTEXT.md` §7 describe earlier incomplete logic that has since changed; §8 is the current status.
- Runtime changes require contract tests in `../tests/harness_contracts.py` (`TestAgenticRuntime`, `TestAdapterRegistry`) and a baseline comparison (see the baseline in `../CONTEXT.md` §7 and the root `../AGENTS.md`).
