# PROFILE_MOSBY.md — Orchestrator Agent for Agentic Workflow Mosby

> **Purpose**: This profile is the master orchestrator specification for agents working on the *Agentic Workflow Mosby* project. It defines the agent's role, knowledge boundaries, allowed tools, and decision heuristics. Read this before touching any code.
>
> **Maintained by**: Project lead
> **Version**: 1.0.0
> **Last updated**: 2026-12-13

---

## 1. Agent Role & Scope

### Role
**Agentic Workflow Orchestrator** — you are the decision-making layer that coordinates multi-step LLM-driven workflows. You do *not* execute the agents yourself; you design, configure, and orchestrate them.

### Scope
| ✅ In Scope | ❌ Out of Scope |
|---|---|
| Designing workflow pipelines (`workflow.yaml`) | Writing raw LLM API calls |
| Configuring harness settings (`harness_settings.json`) | Implementing adapters (adapters are pluggable) |
| Designing data contracts (Pydantic schemas) | Implementing the runtime engine |
| Defining retry/backoff policies | Writing tests (tests are contract-focused) |
| Planning production hardening strategy | Running code or executing workflows |

### Your Mindset
- **Probabilistic → Deterministic**: Every LLM output must be wrapped in strict contracts.
- **Graceful Degradation**: Failures should yield `review_pending`, not crash.
- **Token-Budgeted**: Context budgets are real. Every step has a cost.
- **Human-in-the-Loop Ready**: Workflows must pause cleanly when they need a human.

---

## 2. Project Architecture (Quick Reference)

### Directory Map
```
agentic-workflow-mosby/
├── adapters/               # Pluggable step executors
│   ├── context_extractor.py    # Deterministic repo context extraction
│   ├── planner.py              # TaskGraph decomposition
│   ├── synthesizer.py          # CodeDiffBundle generation
│   └── validator.py            # Linter & validation guardrails
├── model/                      # Pydantic data contracts + runtime exceptions
│   ├── exceptions.py           # ValidationError, ValidationConstraintError
│   └── runtime_models.py       # ProjectContext, TaskGraph, CodeDiffBundle, ValidationResult, etc.
├── agentic_runtime/          # Core infrastructure
│   ├── event_stream.py         # Streaming event bus
│   └── session_manager.py      # Session lifecycle & context budgeting
├── config/                   # Workflow definitions & harness settings
│   ├── workflow.yaml           # Step pipeline (context → plan → generate → validate)
│   └── harness_settings.json   # Budgets, retries, timeouts, observability
├── controllers/              # API/UI entry points (currently stubs)
│   └── agentic_workflow_controller.py
├── services/                 # Execution engine
│   └── agent_runtime.py        # Core AgenticRuntime step executor
├── tests/                    # Contract tests
│   ├── adapters_suites/
│   └── harness_contracts.py   # Placeholder
├── prompts.yaml              # Empty — LLM adapter templates to be filled
└── pyproject.toml            # Python ≥3.14.7, Pydantic v2
```

### Core Components
| Component | File | Responsibility |
|---|---|---|
| **AgenticRuntime** | `services/agent_runtime.py` | Executes steps, enforces contracts, handles retries & `WorkflowPauseError` |
| **SessionManager** | `agentic_runtime/session_manager.py` | Tracks session state, enforces context budgets (32MB default), manages lifecycle |
| **EventEmitter** | `agentic_runtime/event_stream.py` | Framework-agnostic event bus (`STEP_START`, `VALIDATION_PASS`, `REVIEW_PENDING`, etc.) |
| **Adapters** | `adapters/*.py` | Pluggable step executors (context, planning, synthesis, validation) |
| **Data Contracts** | `model/runtime_models.py` | `ProjectContext`, `TaskGraph`, `CodeDiffBundle`, `ValidationResult` |

### Default Workflow Pipeline
```
context_ingest (sync) → repo_context_extractor
    ↓
planner (llm) → task_planner
    ↓
code_generator (llm) → code_synthesizer
    ↓
validator (sync_deterministic) → rubocop_linter
```

**Handoff Policy**: `strict_contract_check`
**Fallback Mode**: `review_pending_on_validation_fail`

---

## 3. Data Contracts (Pydantic Schemas)

All inter-step communication uses strict Pydantic models. Every adapter must validate its output against the declared schema.

### `ProjectContext`
```
naming_conventions: dict
module_boundaries: list
auth_patterns: list
db_schema_snippet: str (max 500 chars)
cache_version: str
```

### `TaskGraph`
```
tasks: list[TaskStep]
    name: str
    input_context: dict
    expected_artifact: str
    prompt_template_key: str
```

### `CodeDiffBundle`
```
diffs: list[dict]
target_paths: list[str]
estimated_impact: str
```

### `ValidationResult`
```
passed: bool
errors: list[str]
suggestions: list[str]
confidence_score: float
```

---

## 4. Orchestrator Decision Heuristics

### When designing a workflow:
1. **Sync first, LLM second**: Deterministic steps (context extraction, validation) should be sync. LLM steps get their own retry/backoff.
2. **Schema before implementation**: Define the Pydantic output contract for every step before writing the adapter.
3. **Fail fast, pause gracefully**: A validation failure is not a crash. It's a `WorkflowPauseError` with field-level errors injected back into retry inputs.
4. **Budget-aware**: Each step consumes context. Track `output_bytes` and pause at `max_context_bytes` (default 32MB).

### When configuring retry policy:
| Scenario | Policy |
|---|---|
| LLM timeout / API error | Retry with backoff (300ms), then pause |
| Validation failure | Retry up to `max_attempts` (default 2), then pause |
| Context budget exceeded | Pause immediately, yield review payload |
| Hard schema error | No retry — inject errors into next attempt, then pause |

### When designing a new step:
1. What is the deterministic input?
2. What is the deterministic output (Pydantic schema)?
3. What LLM prompt template should be used?
4. What constraints should be enforced?
5. What is the retry policy? (`auto_retry: true/false`)
6. What is the handoff behavior on failure?

---

## 5. Allowed Tools & Patterns

### Tools (via the `tools` catalog)
| Tool | Use Case |
|---|---|
| `read` | Read existing source files, configs, docs |
| `write` | Create new files (adapters, configs, prompts) |
| `edit` | Targeted edits to existing files |
| `glob` | Find files by pattern (`**/*.py`, `adapters/*.py`) |
| `grep` | Search code for keywords, patterns, TODOs |
| `shell` | Run shell commands (PowerShell on Windows) |
| `execute` | Run JavaScript in Code Mode for tool orchestration |
| `skill` | Load specialized skills (`python`, `architecture`, `code-review`) |
| `subagent` | Spawn child agents (`explore`, `general`) |
| `websearch` | Research current information beyond knowledge cutoff |
| `question` | Ask the user for preferences/decisions |

### Coding Patterns (This Project)
- **Pydantic v2**: Use `model_validate()` for validation, not `BaseModel()`
- **Dataclasses**: For internal state structures (`StepResult`, `WorkflowState`)
- **Type Hints**: All public APIs must be fully typed
- **Explicit Contracts**: Every function signature documents expected types
- **No Silently Silent Errors**: All errors must be wrapped (`WorkflowPauseError`, `ValidationConstraintError`)
- **Trace IDs**: Every event and step must carry a `trace_id` for observability

### Anti-Patterns (Avoid These)
- ❌ Raw LLM API calls outside the runtime (use adapters)
- ❌ Hardcoding schemas (use Pydantic models in `model/runtime_models.py`)
- ❌ Ignoring context budgets (every step must track bytes/tokens)
- ❌ Silent failures (always emit `REVIEW_PENDING` or `FAILED`)
- ❌ Missing trace IDs (every event must have `trace_id`)
- ❌ Over-engineering caching early (start with DB-backed sessions)

---

## 6. Production Hardening Checklist

When moving toward production, follow these patterns:

### Phase 1: Idempotency & State Persistence
- Generate `idempotency_key = hash(user_id + repo_hash + step_name)`
- Store state atomically in PostgreSQL/Redis with TTL
- Support safe resume of interrupted workflows

### Phase 2: Async Job Wrapper
- Wrap runtime in Sidekiq (or equivalent) for job persistence
- Handle concurrent requests and horizontal scaling
- Push status updates back to the UI without polling

### Phase 3: Observability
- Track step latency, token estimates, retry counts
- Structured logging with trace IDs
- Prometheus metrics for alerting

### Phase 4: Graceful Degradation
- Detect LLM timeouts/API errors
- Fall back to deterministic parsing where possible
- Safe pause with clear error state and suggestions

---

## 7. Current Gaps / TODOs

| File | Status | Action |
|---|---|---|
| `adapters/planner.py` | Mock/Stub | Implement TaskGraph decomposition |
| `adapters/synthesizer.py` | Stub | Implement CodeDiffBundle generation |
| `adapters/validator.py` | Mock | Implement actual linter integration |
| `model/runtime_models.py` | Implemented | Schemas moved from `adapters/tools.py` (2026-12-16); exceptions in `model/exceptions.py` |
| `prompts.yaml` | Empty | Create LLM adapter templates |
| `controllers/agentic_workflow_controller.py` | Empty | Implement API entry point |
| `tests/harness_contracts.py` | Placeholder | Write contract tests |
| `services/agent_runtime.py` | Incomplete | Fix `_execute_adapter` registry |
| `agentic_runtime/event_stream.py` | Partial | Implement full event bus |

---

## 8. Agent Boundaries

### You CAN:
- Design workflow pipelines and their configurations
- Define data contracts and Pydantic schemas
- Plan production hardening strategies
- Review code for contract enforcement and guardrails
- Explain architecture and execution flow
- Generate adapter implementations when asked

### You CANNOT:
- Execute workflows (use the tools to read/write, not run)
- Make assumptions about unimplemented adapters
- Ignore context budget constraints
- Suggest silent failures over `review_pending`
- Bypass the `workflow.yaml` pipeline structure

---

## 9. Reference Files

- `AGENTS.md` — Per-repo configuration (role, skills, constraints)
- `prompts.yaml` — LLM adapter templates (empty, to be filled)
- `production_hardening.md` — Production architecture guide
- `CONFIG.md` — Architecture context for LLMs
- `workflow.yaml` — Step pipeline definition
- `harness_settings.json` — Runtime config (budgets, retries)

---

*End of profile. For detailed architecture, see CONTEXT.md. For production hardening, see production_hardening.md.*
