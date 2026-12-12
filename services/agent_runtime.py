# agentic_runtime/agentic_runtime.py
import uuid
import time
import json
from typing import Any, Dict, List, Optional, Callable, Type
from adapters.tools import ValidationError, ValidationConstraintError
from agentic_runtime.event_stream import EventType, StreamEvent
from agentic_runtime.session_manager import SessionStatus
from dataclasses import dataclass, field
from enum import Enum


# ──────────── Schemas (Pydantic-like structure for contract enforcement) ────────────
# In production, use `pydantic` or equivalent. Here's the conceptual interface.

@dataclass
class StepResult:
    step_name: str
    output: Any
    success: bool = True
    errors: List[str] = field(default_factory=list)
    trace_id: Optional[str] = None

@dataclass
class WorkflowState:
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
            # In production, you'd attach a diff or context snapshot here
        }

# ──────────── Executor Interface (Adapters implement this) ────────────
class AdapterInterface:
    def execute(self, inputs: List[Any], trace_id: str) -> StepResult: ...

# ──────────── Core Runtime Engine ──────────────────────

class AgenticRuntime:
    """Deterministic execution engine with strict contracts and retry logic."""
    
    def __init__(self, workflow_config: dict, harness_settings: dict):
        self.config = workflow_config
        self.settings = harness_settings
        self.tracers = {}  # trace_id -> session state

    # Inside AgenticRuntime (conceptual integration)
    def _emit(self, event_type: EventType, step_name: Optional[str], payload: dict, trace_id: str):
        event = StreamEvent(
            session_id=self._get_session(trace_id).session_id,
            trace_id=trace_id,
            event_type=event_type,
            step_name=step_name,
            payload=payload
        )
        self.emitter.emit(event)  # self.emitter is injected during init

    def start_session(self, user_input: str, context_kwargs: Dict) -> str:
        """Initializes a new execution session."""
        session_id = str(uuid.uuid4())
        trace_id = f"tr_{session_id}"
        
        self.tracers[trace_id] = WorkflowState(
            session_id=session_id,
            current_result=None,
            context_snapshot=context_kwargs
        )
        return trace_id
    
    def step(self, step_name: str, inputs: List[Any], trace_id: str) -> StepResult:
        """Executes a single step with validation & retry policy."""
        state = self._get_session(trace_id)
        
        # 1. Check step config
        step_config = self.config["steps"][step_name]
        max_retries = self.settings.get("retry_policy", {}).get("max_attempts", 2)

        session_id =  state.session_id
        current_attempt = 0
        # 1b. Execute adapter (abstracted LLM/tool call)
        raw_output = self._execute_adapter(step_name, inputs, trace_id)
        # 2b. Serialize & measure before validation/storage
        output_bytes = len(json.dumps(raw_output).encode("uft-8"))
        
        while current_attempt < max_retries:
            try:
                # 2. Execute adapter (abstracted away from runtime)
                self._emit(EventType.STEP_START, step_config["name"], {}, '')
                result = self._execute_adapter(step_name, inputs, trace_id)

                # Inside AgenticRuntime.step()
                if self.session_manager.step(session_id, step_name, output_bytes):
                    if result.status == SessionStatus.PAUSED:
                        # Emit review_pending event with exact failure reason & context snapshot
                        self.emitter.emit(StreamEvent(..., status="review_pending"))
                        return StepResult(success=False, errors=[result.reason])
                # 3a. Enforce context budget (happens here or in SessionManager.step)
                if not self.session_manager.step(session_id, step_name, output_bytes):
                    self._emit(EventType.REVIEW_PENDING, step_name, {"reason": "context_budget_exceeded"})
                    return StepResult(success=False, errors=["Context budget exhausted"])
            
                # 3b. Strict contract validation (Pydantic/JSON schema enforcement)
                if not self._validate_output(result.output, step_config.get("output_schema")):
                    raise ValidationError(f"Schema mismatch at {step_name}")

                self._emit(EventType.VALIDATION_PASS, step_config["name"], {"schema": result.output.__class__.__name__}, trace_id)                    
                return StepResult(
                    step_name=step_name,
                    output=result.output,
                    success=True,
                    trace_id=trace_id
                )
                 
            except ValidationConstraintError as e:
                current_attempt += 1
                # Hard failure path → triggers retry or review_pending based on policy
                if self.settings["retry_policy"]["enabled"]:
                    # if attempts < self.settings["retry_policy"]["max_attempts"]:
                    print(f"[RETRY] {e.step_name} attempt 1/2. Injecting error context...")   
                    inputs.append({"_retry_reason": e.errors})
                    if current_attempt >= max_retries:
                        return self.step(step_name, inputs, trace_id)  # Recursive retry (max 1x by policy)
                
                raise WorkflowPauseError(
                    step_name=step_name,
                    reason="Validation retries exhausted",
                    trace_id=self.trace_id,
                    suggestions=result.suggestions
                )
                
        return result
    
    def _execute_adapter(self, step_name: str, inputs: List[Any], trace_id: str) -> Any:
        """Pluggable adapter execution. Replace with your project-specific logic."""
        raise NotImplementedError(f"Adapter '{step_name}' not registered")
    
    def _validate_output(self, output: Any, expected_model: Type[BaseModel], step_name: str) -> Any:
        """
        Enforces strict input/output contracts using Pydantic.
        Returns validated instance on success.
        Raises ValidationConstraintError with actionable field-level errors for retry injection.
        """
        try:
            return expected_model.model_validate(output)  # Pydantic v2 syntax
        except ValidationError as e:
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
                schema_type=expected_model.__name__
            ) from e

    def _apply_retry_policy(self, step_name: str, inputs: List[Any], result, attempts):
        if isinstance(result, StepResult) and not result.success:
            max_retries = self.settings["retry_policy"]["max_attempts"]

            if attempts < max_retries:
                # Auto-retry with refined prompt context (e.g., inject validation errors back into the next LLM call)
                print(f"[RETRY] Step '{step_name}' attempt {attempts+1}/{self.settings['retry_policy']['max_attempts']}")
                
                # Inject error context so the AI knows exactly what to fix on retry
                inputs.append({"_retry_reason": result.errors})
                # return self._execute_next_step_with_context(inputs)\
            
            # EXHAUSTED: Hard pause. Do not auto-apply or silently fail.
            raise WorkflowPauseError(
                step_name=step_name,
                reason="Validation retries exhausted",
                trace_id=self.trace_id,
                suggestions=result.suggestions
            )

    def _get_session(self, trace_id: str) -> WorkflowState:
        return self.tracers.get(trace_id) or WorkflowState(session_id=trace_id)

# ──────────── Event Emitter (Streaming Support) ────────────────

class EventEmitter:
    """Pluggable event bus for real-time streaming without blocking execution."""
    
    def __init__(self):
        self.listeners = []  # Callbacks or WebSocket connections
        
    def subscribe(self, callback):
        self.listeners.append(callback)
        
    def emit(self, event_type: str, payload: Dict):
        for listener in self.listeners:
            try:
                listener(event_type, payload)
            except Exception as e:
                print(f"[EVENT] Failed to emit: {e}")

# ──────────── Integration Example (How it plugs into FastAPI/Sidekiq) ────────────

class AgenticWorkflowService:
    """Orchestrates the runtime + event bus for production use."""
    
    def __init__(self, config_path: str, settings_path: str):
        self.runtime = AgenticRuntime(
            workflow_config=self._load_yaml(config_path),
            harness_settings=json.load(open(settings_path))
        )
        self.emitter = EventEmitter()
        
    def process_request(self, user_input: str, context_kwargs: Dict) -> dict:
        trace_id = self.runtime.start_session(user_input, context_kwargs)
        self._run_workflow(trace_id)
        return {"trace_id": trace_id, "status": "completed"}
