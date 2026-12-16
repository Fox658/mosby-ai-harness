"""
Contract tests for the agentic workflow harness.

These tests verify that:
1. Pydantic schemas validate correctly
2. Step results are properly structured
3. Error handling produces correct payloads
4. WorkflowState is created correctly

Run with: uv run pytest tests/ -v
"""

import unittest
from unittest import TestCase
from unittest.mock import MagicMock

from model.exceptions import (
    ValidationError,
    ValidationConstraintError,
)
from model.runtime_models import (
    ProjectContext,
    TaskGraph,
    TaskStep,
    CodeDiffBundle,
    ValidationResult,
)

from services.agent_runtime import (
    StepResult,
    WorkflowState,
    WorkflowPauseError,
    AdapterRegistry,
    AgenticRuntime,
)
from agentic_runtime.event_stream import EventEmitter
from agentic_runtime.session_manager import SessionStatus


# ──────────── Schema Validation Tests ───────────────────────────────────

class TestProjectContext(TestCase):
    """ProjectContext schema should accept valid input and reject invalid."""

    def test_valid_context(self):
        ctx = ProjectContext(
            naming_conventions={"model_plural": "models", "controller_prefix": "controllers"},
            module_boundaries=[{"name": "models", "path": "app/models"}],
            auth_patterns=[],
            db_schema_snippet="create_users ...",
            common_files=["users.rb", "users_test.rb"],
            cache_version="abc123",
            last_updated=1234567890.0,
        )
        assert ctx.naming_conventions == {"model_plural": "models", "controller_prefix": "controllers"}
        assert ctx.module_boundaries == [{"name": "models", "path": "app/models"}]
        assert ctx.cache_version == "abc123"

    def test_missing_required_fields(self):
        with self.assertRaises(Exception):  # Pydantic validation error
            ProjectContext()  # missing required fields


class TestTaskGraph(TestCase):
    """TaskGraph must have at least one step."""

    def test_valid_graph(self):
        graph = TaskGraph(
            steps=[
                TaskStep(name="extract", input_context=[], expected_artifact="reqs.json"),
                TaskStep(name="map", input_context=["reqs.json"], expected_artifact="map.json"),
            ],
            context_dependencies=["ProjectContext"],
        )
        assert len(graph.steps) == 2
        assert graph.context_dependencies == ["ProjectContext"]

    def test_empty_graph(self):
        with self.assertRaises(Exception):  # min_items=1
            TaskGraph(steps=[])


class TestCodeDiffBundle(TestCase):
    """CodeDiffBundle requires at least one diff."""

    def test_valid_bundle(self):
        bundle = CodeDiffBundle(
            diffs=[{"file_path": "app/models/user.rb", "content": "+ def self.active"}],
            target_paths=["app/models/user.rb"],
            estimated_impact="medium",
        )
        assert len(bundle.diffs) == 1
        assert bundle.estimated_impact == "medium"

    def test_empty_diffs(self):
        with self.assertRaises(Exception):  # min_items=1
            CodeDiffBundle(diffs=[], target_paths=[], estimated_impact="low")


class TestValidationResult(TestCase):
    """ValidationResult must track passed/errors/suggestions."""

    def test_passed(self):
        result = ValidationResult(passed=True, errors=[], suggestions=[])
        assert result.passed is True
        assert result.errors == []

    def test_failed_with_errors(self):
        result = ValidationResult(
            passed=False,
            errors=[{"path": "models/user.rb", "message": "Missing requires", "severity": "error"}],
            suggestions=["Add `require 'active_support'` at the top"],
            confidence_score=0.0,
        )
        assert result.passed is False
        assert len(result.errors) == 1
        assert result.confidence_score == 0.0


# ──────────── StepResult Tests ────────────────────────────────────────────

class TestStepResult(TestCase):
    """StepResult structure for each workflow step."""

    def test_success(self):
        result = StepResult(
            step_name="planner",
            output={"steps": []},
            success=True,
            trace_id="tr_abc123",
        )
        assert result.success is True
        assert result.trace_id == "tr_abc123"

    def test_failure_with_errors(self):
        result = StepResult(
            step_name="validator",
            output=None,
            success=False,
            errors=["Validation failed: missing schema"],
            trace_id="tr_abc123",
        )
        assert result.success is False
        assert len(result.errors) == 1


# ──────────── Planner Adapter Contract Tests ──────────────────────────────

class TestTaskPlanner(TestCase):
    """TaskPlanner must emit a valid TaskGraph wrapped in a StepResult."""

    def _make_planner(self, template_path="prompts.yaml"):
        from adapters.planner import TaskPlanner
        return TaskPlanner(template_path)

    def test_execute_returns_step_result(self):
        """execute() must return a StepResult (per AdapterInterface), not a raw TaskGraph."""
        planner = self._make_planner()
        result = planner.execute(["ProjectContext"], "tr_abc123")

        assert isinstance(result, StepResult)
        assert result.step_name == "planner"
        assert result.success is True
        assert result.trace_id == "tr_abc123"

    def test_output_is_valid_task_graph(self):
        """StepResult.output must be a TaskGraph that validates against the strict contract."""
        planner = self._make_planner()
        result = planner.execute(["ProjectContext"], "tr_abc123")

        assert isinstance(result.output, TaskGraph)
        # Re-validate through the strict schema (mirrors the runtime's _validate_output).
        TaskGraph.model_validate(result.output)
        assert len(result.output.steps) >= 1

    def test_steps_reference_real_context_keys(self):
        """input_context must reference real pipeline context keys, not fabricated artifact names."""
        planner = self._make_planner()
        result = planner.execute(["ProjectContext"], "tr_abc123")

        valid_keys = {"ProjectContext", "requirements.json", "convention_map.json"}
        for step in result.output.steps:
            for key in step.input_context:
                assert key in valid_keys, f"Unrecognized context key: {key!r}"

    def test_max_subtasks_constraint(self):
        """The mock must respect the planner step's max_subtasks: 8 constraint."""
        planner = self._make_planner()
        result = planner.execute(["ProjectContext"], "tr_abc123")
        assert len(result.output.steps) <= 8

    def test_trace_id_flows_to_result(self):
        """The trace_id passed to execute() must appear on the returned StepResult."""
        planner = self._make_planner()
        result = planner.execute([], "tr_unique_123")
        assert result.trace_id == "tr_unique_123"


# ──────────── WorkflowPauseError Tests ────────────────────────────────────

class TestWorkflowPauseError(TestCase):
    """WorkflowPauseError must carry review payload."""

    def test_to_review_payload(self):
        error = WorkflowPauseError(
            step_name="validator",
            reason="Validation retries exhausted",
            trace_id="tr_abc123",
            suggestions=["Run rubocop locally"],
        )
        payload = error.to_review_payload()
        assert payload["status"] == "review_pending"
        assert payload["failed_step"] == "validator"
        assert payload["reason"] == "Validation retries exhausted"
        assert payload["trace_id"] == "tr_abc123"
        assert payload["suggestions"] == ["Run rubocop locally"]


# ──────────── Adapter Registry Tests ──────────────────────────────────────

class TestAdapterRegistry(TestCase):
    """Registry must register and resolve adapters correctly."""

    def test_register_and_get(self):
        registry = AdapterRegistry()
        mock_adapter = MagicMock()
        registry.register("planner", mock_adapter)

        retrieved = registry.get("planner")
        assert retrieved is mock_adapter

    def test_get_unregistered_raises(self):
        registry = AdapterRegistry()
        with self.assertRaises(KeyError):
            registry.get("nonexistent")

    def test_register_all(self):
        registry = AdapterRegistry()
        adapters = {
            "planner": MagicMock(),
            "code_synthesizer": MagicMock(),
        }
        registry.register_all(adapters)
        assert registry.is_registered("planner")
        assert registry.is_registered("code_synthesizer")


# ──────────── AgenticRuntime Integration Tests ───────────────────────────

class TestAgenticRuntime(TestCase):
    """End-to-end runtime tests with mock adapters."""

    def test_start_session(self):
        """start_session must return a valid trace_id and create a WorkflowState."""
        emitter = EventEmitter()
        registry = AdapterRegistry()
        runtime = AgenticRuntime(
            workflow_config={"steps": [{"id": "test", "name": "test", "output_schema": None}]},
            harness_settings={"retry_policy": {"enabled": False, "max_attempts": 1}, "context_budget": 4096},
            adapter_registry=registry,
            emitter=emitter,
        )

        trace_id = runtime.start_session("test input", {})
        assert isinstance(trace_id, str)
        assert trace_id.startswith("tr_")

    def test_step_with_valid_adapter(self):
        """Step execution must call the adapter and validate output."""
        from model.runtime_models import TaskGraph, TaskStep

        mock_adapter = MagicMock()
        mock_adapter.execute.return_value = StepResult(
            step_name="test",
            output={"test": "value"},
            success=True,
        )

        emitter = EventEmitter()
        registry = AdapterRegistry()
        registry.register("test", mock_adapter)

        runtime = AgenticRuntime(
            workflow_config={"steps": [{"id": "test", "name": "test", "output_schema": None}]},
            harness_settings={"retry_policy": {"enabled": False, "max_attempts": 1}},
            adapter_registry=registry,
            emitter=emitter,
        )

        trace_id = runtime.start_session("input", {})
        result = runtime.step("test", [], trace_id)

        assert result.success is True
        mock_adapter.execute.assert_called_once_with([], trace_id)

    def test_step_with_validation_error(self):
        """Validation errors must raise ValidationConstraintError."""
        from model.exceptions import ValidationError

        mock_adapter = MagicMock()
        mock_adapter.execute.side_effect = ValidationError("Schema mismatch")

        emitter = EventEmitter()
        registry = AdapterRegistry()
        registry.register("test", mock_adapter)

        runtime = AgenticRuntime(
            workflow_config={"steps": [{"id": "test", "name": "test", "output_schema": None}]},
            harness_settings={"retry_policy": {"enabled": False, "max_attempts": 1}},
            adapter_registry=registry,
            emitter=emitter,
        )

        trace_id = runtime.start_session("input", {})
        with self.assertRaises(ValidationError):
            runtime.step("test", [], trace_id)

    def test_run_pipeline(self):
        """Pipeline must execute all steps in order."""
        from model.runtime_models import TaskGraph, TaskStep

        # Set return value on the child `execute` mock (the parent-level
        # `return_value` is not what `adapter.execute(...)` returns).
        adapter1 = MagicMock()
        adapter1.execute.return_value = StepResult(
            step_name="step1", output={1}, success=True
        )
        adapter2 = MagicMock()
        adapter2.execute.return_value = StepResult(
            step_name="step2", output={2}, success=True
        )

        emitter = EventEmitter()
        registry = AdapterRegistry()
        registry.register("step1", adapter1)
        registry.register("step2", adapter2)

        runtime = AgenticRuntime(
            workflow_config={
                "steps": [
                    {"id": "step1", "name": "step1", "output_schema": None},
                    {"id": "step2", "name": "step2", "output_schema": None},
                ]
            },
            harness_settings={"retry_policy": {"enabled": False, "max_attempts": 1}},
            adapter_registry=registry,
            emitter=emitter,
        )

        trace_id = runtime.start_session("input", {})
        result = runtime.run_pipeline(trace_id)

        assert result == trace_id
        adapter1.execute.assert_called_once()
        adapter2.execute.assert_called_once()
        assert adapter2.execute.call_args[0][0] == [{1}]  # Chained inputs

    def test_pipeline_handles_pause(self):
        """Pipeline must propagate WorkflowPauseError from any step."""
        from model.runtime_models import TaskGraph, TaskStep

        adapter = MagicMock()
        adapter.execute.side_effect = WorkflowPauseError(
            step_name="step1", reason="pause", trace_id="tr_x", suggestions=["fix this"]
        )

        emitter = EventEmitter()
        registry = AdapterRegistry()
        registry.register("step1", adapter)

        runtime = AgenticRuntime(
            workflow_config={"steps": [{"id": "step1", "name": "step1", "output_schema": None}]},
            harness_settings={"retry_policy": {"enabled": False, "max_attempts": 1}},
            adapter_registry=registry,
            emitter=emitter,
        )

        trace_id = runtime.start_session("input", {})
        with self.assertRaises(WorkflowPauseError) as ctx:
            runtime.run_pipeline(trace_id)
        assert "step1" in str(ctx.exception.reason)