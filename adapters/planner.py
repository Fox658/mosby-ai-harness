import re
import json
from typing import Any, List, Dict, Optional
from model.runtime_models import TaskGraph, TaskStep, ProjectContext, StepResult


class TaskPlanner:
    """Decomposes natural language requests into deterministic subtasks."""

    def __init__(self, prompt_template_path: str):
        self.template = self._load_prompt(prompt_template_path)  # Versioned YAML/JSON

    def execute(self, inputs: List[Any], trace_id: str) -> StepResult:
        # In production: call LLM with templated instruction + injected context
        # For now: return a deterministic mock that respects constraints
        plan = {
            "steps": [
                TaskStep(
                    name="extract_requirements",
                    input_context=["ProjectContext"],
                    expected_artifact="requirements.json",
                    prompt_template_key="planner_extract_requirements"
                ),
                TaskStep(
                    name="map_to_conventions",
                    input_context=["ProjectContext", "requirements.json"],
                    expected_artifact="convention_map.json",
                    prompt_template_key="planner_map_conventions"
                ),
                TaskStep(
                    name="generate_diffs",
                    input_context=["requirements.json", "convention_map.json"],
                    expected_artifact="diff_bundle.patch",
                    prompt_template_key="synthesizer_generate_diffs"
                )
            ],
            "context_dependencies": ["ProjectContext"]
        }

        # Validate the mock graph against the strict TaskGraph contract
        # before returning. This catches any drift between the mock and
        # the schema that the runtime will enforce on the real LLM output.
        validated_graph = TaskGraph.model_validate(plan)

        return StepResult(
            step_name="planner",
            output=validated_graph,
            success=True,
            trace_id=trace_id,
        )

    def _load_prompt(self, path: str):
        """Load a versioned prompt template (YAML/JSON) from disk.

        Returns the parsed template dict on success.
        Returns a default placeholder dict when the file is missing or
        unreadable — the planner mock does not depend on the template
        content, so a soft failure here is acceptable.
        """
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            if not content.strip():
                return {}
            if content.lstrip().startswith("{"):
                return json.loads(content)
            # YAML is the expected format for prompts.yaml
            try:
                import yaml
                return yaml.safe_load(content)
            except ImportError:
                return {}
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return {}
