# Agentic Workflow Mosby

Agentic Workflow Mosby is a prototype harness module designed to orchestrate deterministic, multi-step agentic workflows. It provides a structured framework for defining, executing, and monitoring multi-agent tasks, featuring pluggable adapters, configurable settings, and a robust runtime environment.

## Core Philosophy

Probabilistic LLM execution must be wrapped in deterministic guardrails. The harness enforces strict input/output contracts, context budgeting, retry limits, and graceful human-in-the-loop handoffs.

## Directory Structure

```text
.
├── adapters/               # Pluggable step executors
│   ├── __init__.py
│   ├── context_extractor.py    # Deterministic repo context extraction
│   ├── planner.py              # Task decomposition into TaskGraph
│   ├── synthesizer.py          # Code diff generation
│   └── validator.py            # Linter & validation guardrails
├── agentic_runtime/          # Core infrastructure
│   ├── __init__.py
│   ├── event_stream.py         # Streaming event bus
│   └── session_manager.py      # Session lifecycle & context budgeting
├── config/                   # Workflow definitions & harness settings
│   ├── harness_settings.json   # Runtime config (budgets, retries, observability)
│   └── workflow.yaml           # Step pipeline definition
├── controllers/              # API/UI entry points (stub)
│   └── agentic_workflow_controller.py
├── model/                  # Pydantic data contracts + runtime exceptions
│   ├── __init__.py
│   ├── exceptions.py         # ValidationError, ValidationConstraintError
│   └── runtime_models.py     # ProjectContext, TaskGraph, CodeDiffBundle, ValidationResult, etc.
├── services/                 # Execution engine
│   └── agent_runtime.py        # Core AgenticRuntime step executor
├── tests/                    # Contract tests
│   ├── adapters_suites/
│   └── harness_contracts.py
├── .python-version
├── CONTEXT.md                # Architecture context for LLMs
├── production_hardening.md   # Design notes for scaling to production
├── prompts.yaml              # Prompt templates for LLM adapters
├── pyproject.toml            # Project metadata (Python >=3.14.7, Pydantic v2)
└── uv.lock
```

## Key Components

| Component | File | Purpose |
|-----------|------|---------|
| **AgenticRuntime** | `services/agent_runtime.py` | Core execution engine; runs steps, enforces contracts, handles retries & `WorkflowPauseError` |
| **SessionManager** | `agentic_runtime/session_manager.py` | Tracks session state, enforces context budgets, manages lifecycle |
| **EventEmitter** | `agentic_runtime/event_stream.py` | Framework-agnostic event bus for real-time streaming to UIs |
| **Adapters** | `adapters/*.py` | Pluggable step executors (context extraction, planning, synthesis, validation) |
| **Data Contracts** | `model/runtime_models.py` (+ `model/exceptions.py`) | Pydantic models: `ProjectContext`, `TaskGraph`, `CodeDiffBundle`, `ValidationResult` |

## Configuration

- **`config/workflow.yaml`**: Defines the step pipeline (e.g., `context_ingest` → `planner` → `code_generator` → `validator`)
- **`config/harness_settings.json`**: Runtime settings including context budget, retry policy, timeouts, and observability flags

## Getting Started

1. Install dependencies: `uv sync`
2. Review `prompts.yaml` for LLM adapter templates
3. Run contract tests: `uv run pytest tests/`

## Architecture Context

For detailed architecture guidance, see `CONTEXT.md`. For production hardening strategies, see `production_hardening.md`.
