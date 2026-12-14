# services/agent_runtime.py
"""
Deterministic execution engine with strict contracts and retry logic.

AgenticRuntime is the heart of the harness. It orchestrates multi-step
workflows, enforces Pydantic contracts between steps, and handles
retry/backoff policies for LLM failures.

Architecture:
    WorkflowState (in SessionManager) → Adapter → StepResult → Validation → Next Step

Every step must:
1. Accept inputs from the previous step
2. Return output matching the step's output_schema
3. Be idempotent where possible
4. Emit events for observability
"""

import uuid
import time
import json
from typing import Any, Dict, List, Optional, Callable, Type
from dataclasses import dataclass, field
from enum import Enum

from adapters.tools import ValidationError, ValidationConstraintError, ProjectContext
from adapters.tools import TaskGraph, CodeDiffBundle, ValidationResult
from agentic_runtime.event_stream import EventType, StreamEvent, EventEmitter
from agentic_runtime.session_manager import SessionManager, SessionStatus


# ──────────── Schemas (Pydantic-based contract enforcement) ────────────────

@dataclass
class StepResult:
    """Result of executing a single workflow step."""
    step_name: str
    output: Any
    success: bool = True
    errors: List[str] = field(default_factory=list)
    trace_id: Optional[str] = None


@dataclass
class WorkflowState:
    """Internal state tracking for a workflow session."""
    session_id: str
    step_index: int = 0
    current_result: Optional[StepResult] = None
    context_snapshot: Dict[str, Any] = field(default_factory=dict)
    execution_log: List[Dict] = field(default_factory=list)


class WorkflowPauseError(Exception):
    """
    Signals that automated execution must halt and yield control to a human reviewer.

    Unlike standard Exceptions, this is a controlled state transition.
    It carries the exact context required for a safe human handoff without
    forcing the developer to parse logs or guess what went wrong.
    """

    def __init__(self, step_name: str, reason: str, trace_id: str = None, suggestions: list = None):
        self.step_name = step_name          # "code_generator", "validator", etc.
        self.reason = reason               # Why it paused (e.g., "validation_exhausted", "context_budget_breach")
        self.trace_id = trace_id           # Links to the full execution log for debugging
        self.suggestions = suggestions or [] # Actionable hints for the human reviewer

        super().__init__(f"Workflow paused at '{step_name}': {reason}")

    def to_review_payload(self):
        """Helper to serialize this error into a clean payload for the Rails UI."""
        return {
            "status": "review_pending",
            "trace_id": self.trace_id,
            "failed_step": self.step_name,
            "reason": self.reason,
            "suggestions": self.suggestions,
        }


# ──────────── Adapter Interface (Adapters implement this) ──────────────────

class AdapterInterface:
    """
    Contract that all workflow adapters must implement.

    Every adapter must:
    1. Accept inputs (list of previous step outputs + context)
    2. Return a StepResult with the expected artifact
    3. Handle its own retries internally (for LLM calls)
    """

    def execute(self, inputs: List[Any], trace_id: str) -> StepResult:
        """Execute the step logic and return a StepResult."""
        pass


# ──────────── Adapter Registry ────────────────────────────────────────────

class AdapterRegistry:
    """
    Registry of step names → adapter instances.

    This is the key fix to the original _execute_adapter. Instead of
    hardcoding string comparisons, we maintain a registry that maps
    workflow step IDs to adapter instances.

    Usage:
        registry = AdapterRegistry()
        registry.register("planner", TaskPlanner(...))
        registry.register("code_synthesizer", CodeSynthesizer(...))

        result = runtime._execute_adapter("planner", inputs, trace_id)
    """

    def __init__(self):
        self._adapters: Dict[str, AdapterInterface] = {}

    def register(self, step_id: str, adapter: AdapterInterface):
        """Register an adapter instance for a given step ID."""
        if step_id in self._adapters:
            raise ValueError(f"Adapter for '{step_id}' already registered: {self._adapters[step_id]}")
        self._adapters[step_id] = adapter

    def get(self, step_id: str) -> AdapterInterface:
        """Get an adapter by step ID. Raises KeyError if not found."""
        if step_id not in self._adapters:
            raise KeyError(
                f"No adapter registered for step '{step_id}'. "
                f"Registered steps: {list(self._adapters.keys())}"
            )
        return self._adapters[step_id]

    def is_registered(self, step_id: str) -> bool:
        """Check if an adapter exists for a given step ID."""
        return step_id in self._adapters

    def register_all(self, adapters_dict: Dict[str, AdapterInterface]):
        """Register multiple adapters at once (used during initialization)."""
        for step_id, adapter in adapters_dict.items():
            self.register(step_id, adapter)

# ──────────── Core Runtime Engine ─────────────────────────────────────────

class AgenticRuntime:
    """
    Deterministic execution engine with strict contracts and retry logic.

    Responsibilities:
    1. Initialize sessions and manage workflow state
    2. Execute steps in pipeline order
    3. Enforce Pydantic contracts between steps
    4. Handle retries on validation failures
    5. Emit events for observability
    6. Raise WorkflowPauseError for graceful human handoff

    Usage:
        runtime = AgenticRuntime(
            workflow_config=workflow_yaml,
            harness_settings=settings_json,
            adapter_registry=registry,
            emitter=event_bus,
        )
        trace_id = runtime.start_session(user_input, context_kwargs)
        runtime.run_pipeline(trace_id)
    """

    def __init__(
        self,
        workflow_config: dict,
        harness_settings: dict,
        adapter_registry: Optional[AdapterRegistry] = None,
        emitter: Optional[EventEmitter] = None,
        session_manager: Optional[SessionManager] = None,
        max_context_bytes: Optional[int] = None,
    ):
        self.config = workflow_config
        self.settings = harness_settings
        self.tracers: Dict[str, WorkflowState] = {}
        self.emitter = emitter or EventEmitter()
        self.registry = adapter_registry or AdapterRegistry()
        self.session_manager = session_manager
        self.max_context_bytes = max_context_bytes
        self._budget_bytes: Dict[str, int] = {}

    # ─── Session Management ────────────────────────────────────────

    def start_session(self, user_input: str, context_kwargs: Dict) -> str:
        """
        Initializes a new execution session.

        Returns:
            str: trace_id that can be used to track this session

        Note:
            The session is stored in self.tracers (in-memory). In production,
            this should be persisted to the DB via SessionManager.
        """
        session_id = str(uuid.uuid4())
        trace_id = f"tr_{session_id}"

        self.tracers[trace_id] = WorkflowState(
            session_id=session_id,
            context_snapshot=context_kwargs,
        )

        # Emit session started event
        self._emit(
            EventType.SESSION_START,
            step_name=None,
            payload={"user_input_preview": user_input[:100]},
            trace_id=trace_id,
        )

        return trace_id

    def _get_session(self, trace_id: str) -> WorkflowState:
        """Get the WorkflowState for a given trace_id."""
        return self.tracers.get(trace_id) or WorkflowState(session_id=trace_id)

    # ─── Step Execution ────────────────────────────────────────────

    def step(self, step_name: str, inputs: List[Any], trace_id: str) -> StepResult:
        """
        Executes a single step with validation & retry policy.

        Flow:
        1. Look up step config in workflow.yaml
        2. Execute the adapter via the registry
        3. Check context budget via SessionManager
        4. Validate output against output_schema (Pydantic)
        5. Handle retries on ValidationConstraintError
        6. Raise WorkflowPauseError if retries are exhausted

        Args:
            step_name: ID of the step (e.g., "context_ingest", "planner")
            inputs: List of previous step outputs
            trace_id: Session trace ID for event tracking

        Returns:
            StepResult with success=True on completion

        Raises:
            WorkflowPauseError: When retries are exhausted and a human handoff is needed
            KeyError: If no adapter is registered for the step
        """
        state = self._get_session(trace_id)

        # 1. Check step config — supports both dict and list-of-steps
        #    layouts (list matches config/workflow.yaml; dict is allowed for
        #    programmatic / test convenience).
        steps = self.config.get("steps")
        if steps is None:
            raise ValueError("workflow_config must have 'steps' key")

        if isinstance(steps, dict):
            step_config = steps.get(step_name)
        else:
            step_config = next((s for s in steps if s.get("id") == step_name), None)
        if not step_config:
            raise KeyError(f"No step config found for '{step_name}'")

        max_retries = self.settings.get("retry_policy", {}).get("max_attempts", 2)
        retry_enabled = self.settings.get("retry_policy", {}).get("enabled", False)

        session_id = state.session_id
        current_attempt = 0

        while current_attempt < max_retries:
            try:
                # 2. Execute adapter via registry
                self._emit(
                    EventType.STEP_START,
                    step_name=step_name,
                    payload={"step_id": step_name},
                    trace_id=trace_id,
                )

                adapter = self.registry.get(step_name)
                raw_output = adapter.execute(inputs, trace_id)

                # Adapters may return a fully-formed StepResult (per
                # AdapterInterface); unwrap it so the runtime chain carries
                # the artifact, not the wrapper.
                if isinstance(raw_output, StepResult):
                    if not raw_output.success:
                        return StepResult(
                            step_name=step_name,
                            output=raw_output.output,
                            success=False,
                            errors=raw_output.errors,
                            trace_id=trace_id,
                        )
                    raw_output = raw_output.output

                # 3. Serialize & measure output size
                #    (fallback for non-JSON-serializable objects, e.g. dataclasses
                #     or adapter objects returned directly)
                try:
                    output_bytes = len(json.dumps(raw_output).encode("utf-8"))
                except (TypeError, ValueError):
                    output_bytes = len(str(raw_output).encode("utf-8"))

                # 4. Enforce context budget (check with SessionManager)
                #    Note: In production, call session_manager.step() here
                #    For now, we have a stub implementation
                budget_exceeded = self._check_context_budget(session_id, output_bytes)
                if budget_exceeded:
                    self._emit(
                        EventType.REVIEW_PENDING,
                        step_name=step_name,
                        payload={"reason": "context_budget_exceeded"},
                        trace_id=trace_id,
                    )
                    return StepResult(
                        step_name=step_name,
                        output=raw_output,
                        success=False,
                        errors=["Context budget exhausted"],
                        trace_id=trace_id,
                    )

                # 5. Strict contract validation (Pydantic)
                output_schema = step_config.get("output_schema")
                if output_schema:
                    validated_output = self._validate_output(raw_output, output_schema, step_name)
                    raw_output = validated_output
                else:
                    # No schema defined; trust the adapter
                    pass

                # 6. Emit validation pass event
                self._emit(
                    EventType.VALIDATION_PASS,
                    step_name=step_name,
                    payload={"schema": output_schema},
                    trace_id=trace_id,
                )

                # Success — return immediately
                return StepResult(
                    step_name=step_name,
                    output=raw_output,
                    success=True,
                    trace_id=trace_id,
                )

            except ValidationConstraintError as e:
                current_attempt += 1
                # Hard failure path → triggers retry or review_pending based on policy
                if retry_enabled and current_attempt < max_retries:
                    # Inject error context so the AI knows exactly what to fix on retry
                    print(f"[RETRY] {step_name} attempt {current_attempt}/{max_retries}. Injecting error context...")
                    inputs.append({"_retry_reason": e.errors})
                    # Continue loop to retry with modified inputs
                    continue
                else:
                    # Exhausted retries — hard pause with human handoff
                    raise WorkflowPauseError(
                        step_name=step_name,
                        reason="Validation retries exhausted",
                        trace_id=trace_id,
                        suggestions=e.errors,
                    )

            except KeyError as e:
                # Adapter not registered — this is a configuration error
                raise RuntimeError(f"Adapter '{step_name}' not registered: {e}") from e

            except ValidationError as e:
                # Contract-level validation failure from the adapter itself —
                # propagate as-is (hard contract violation, caller decides).
                raise

            except Exception as e:
                # Unexpected error — hard pause (don't silently fail)
                print(f"[ERROR] Unexpected error in step '{step_name}': {e}")
                raise WorkflowPauseError(
                    step_name=step_name,
                    reason=str(e),
                    trace_id=trace_id,
                ) from e

        # If we reach here, we should have returned or raised above
        # This is a safety net
        return StepResult(
            step_name=step_name,
            output=raw_output,
            success=False,
            errors=["Unknown error after retries"],
            trace_id=trace_id,
        )

    def run_pipeline(self, trace_id: str) -> str:
        """
        Run the complete workflow pipeline.

        Args:
            trace_id: The trace ID from start_session()

        Returns:
            str: Final trace ID

        Raises:
            WorkflowPauseError: If any step requires human review
            KeyError: If a step is not registered or config is missing
        """
        state = self._get_session(trace_id)
        if not state:
            raise RuntimeError(f"No session found for trace_id '{trace_id}'")

        if "steps" not in self.config:
            raise ValueError("workflow_config must have 'steps' key")

        steps = self.config["steps"]
        step_ids = [step["id"] for step in steps]

        # Chain inputs: each step's output is the next step's input
        current_inputs = []

        for step_def in steps:
            step_id = step_def["id"]
            print(f"[RUNTIME] Executing step: {step_id}")

            result = self.step(step_id, current_inputs, trace_id)

            if not result.success:
                # Step failed or paused — propagate the error
                if isinstance(result, WorkflowPauseError):
                    raise result
                raise RuntimeError(
                    f"Step '{step_id}' failed: {result.errors}"
                )

            # Chain the output as input to the next step
            current_inputs = [result.output]

        # Pipeline complete
        self._emit(
            EventType.WORKFLOW_COMPLETE,
            step_name=None,
            payload={"steps_executed": len(steps)},
            trace_id=trace_id,
        )

        return trace_id

    def cancel(self, trace_id: str) -> None:
        """Cancel a running workflow session."""
        if trace_id in self.tracers:
            del self.tracers[trace_id]
            self._emit(
                EventType.SESSION_INTERRUPTED,
                step_name=None,
                payload={"trace_id": trace_id},
                trace_id=trace_id,
            )

    # ─── Private Helpers ───────────────────────────────────────────

    def _emit(
        self,
        event_type: EventType,
        step_name: Optional[str],
        payload: dict,
        trace_id: str,
    ) -> None:
        """Emit a streaming event for observability."""
        event = StreamEvent(
            session_id=self._get_session(trace_id).session_id,
            trace_id=trace_id,
            event_type=event_type,
            step_name=step_name,
            payload=payload,
            latency_ms=0.0,
        )
        self.emitter.emit(event)

    def _check_context_budget(self, session_id: str, output_bytes: int) -> bool:
        """
        Check if adding this output would exceed the context budget.

        When a SessionManager is injected, it delegates to the DB-backed
        `step()` (which persists state and pauses on budget breach). Otherwise
        falls back to an in-memory running total per session against the
        budget from harness settings or the explicit `max_context_bytes` param.

        Args:
            session_id: The session identifier
            output_bytes: Size of the output to add

        Returns:
            bool: True if budget is exceeded, False otherwise
        """
        if self.session_manager is not None:
            try:
                state = self.session_manager.step(session_id, "_budget_check", output_bytes)
                return state is None or state.status == SessionStatus.PAUSED
            except RuntimeError:
                return True

        if self.max_context_bytes is None:
            return False

        current = self._budget_bytes.get(session_id, 0)
        if current + output_bytes > self.max_context_bytes:
            return True

        self._budget_bytes[session_id] = current + output_bytes
        return False

    def _validate_output(
        self,
        output: Any,
        expected_model: Type,
        step_name: str,
    ) -> Any:
        """
        Enforce strict contracts using Pydantic.

        Args:
            output: Adapter's raw output
            expected_model: Pydantic model class to validate against
            step_name: Step name for error messages

        Returns:
            Validated instance

        Raises:
            ValidationConstraintError: With actionable field-level errors
        """
        from pydantic import ValidationError as PydanticValidationError

        try:
            return expected_model.model_validate(output)
        except PydanticValidationError as e:
            # Extract top-level & key field errors for clear agent feedback
            errors = []
            for err in e.errors():
                path = ".".join(str(loc) for loc in err["loc"]) if isinstance(err["loc"], list) else str(err["loc"])
                msg = err.get("msg", "invalid value")
                errors.append(f"[{path}] {msg}")

            # Limit to 5 errors to prevent token bloat during retry context injection
            raise ValidationConstraintError(
                step_name=step_name,
                errors=errors[:5],
                schema_type=expected_model.__name__,
            ) from e

    def get_tracers(self) -> Dict[str, WorkflowState]:
        """Return all active session tracers (for debugging/testing)."""
        return dict(self.tracers)
