# Agentic Workflow Mosby

Agentic Workflow Mosby is a prototype harness module designed to orchestrate complex agentic workflows. It provides a structured framework for defining, executing, and monitoring multi-agent tasks, featuring pluggable adapters, configurable settings, and a robust runtime environment.

## Directory Structure

```text
.
├── adapters/
│   ├── __init__.py
│   ├── validator.py
│   ├── tools.py
│   ├── synthesizer.py
│   ├── prompts.yaml
│   ├── planner.py
│   └── context_extractor.py
├── config/
│   ├── workflow.yaml
│   └── harness_settings.json
├── controllers/
│   └── agentic_workflow_controller.py
├── services/
│   └── agent_runtime.py
├── tests/
│   └── harness_contracts.py
├── production_hardening.md
├── pyproject.toml
├── README.md
└── uv.lock
```
