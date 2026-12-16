# model/runtime_models.py — Pydantic data contracts for the agentic workflow Mosby harness.
# (Formerly `adapters/tools.py`; exceptions moved to `model/exceptions.py`, 2026-12-16)
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
from dataclasses import field
from enum import Enum

class EventType(Enum):
    SESSION_START = "session_start"
    STEP_START = "step_start"
    TOOL_CALL = "tool_call"
    VALIDATION_PASS = "validation_pass"
    VALIDATION_FAIL = "validation_fail"
    REVIEW_PENDING = "review_pending"
    WORKFLOW_COMPLETE = "workflow_complete"
    SESSION_INTERRUPTED = "session_interrupted"

class StepResult(BaseModel):
    """Result of executing a single workflow step."""
    step_name: str
    output: Any
    success: bool = True
    errors: List[str] = field(default_factory=list)
    trace_id: Optional[str] = None

class WorkflowState(BaseModel):
    """Internal state tracking for a workflow session."""
    session_id: str
    step_index: int = 0
    current_result: Optional[StepResult] = None
    context_snapshot: Dict[str, Any] = field(default_factory=dict)
    execution_log: List[Dict] = field(default_factory=list)

class ProjectContext(BaseModel):
    """Lean, structured context extracted from project structure."""
    naming_conventions: Dict[str, str] = Field(..., description="Detected naming conventions")
    module_boundaries: List[Dict[str, str]] = Field(
        ..., description="Module/path boundaries in the repo"
    )
    auth_patterns: List[Dict[str, str]] = Field(..., description="Detected auth patterns")
    db_schema_snippet: Optional[str] = Field(
        ..., description="DB schema snippet (capped, e.g. 500 chars)"
    )
    common_files: List[str] = Field(..., description="High-signal files to inspect")
    cache_version: str = Field(..., description="Cache invalidation version")
    last_updated: float = Field(..., description="Unix epoch of extraction")

class TaskStep(BaseModel):
    """A single deterministic step in the workflow."""
    name: str = Field(..., description="Descriptive action (e.g., 'create_user_model')")
    input_context: List[str] = Field(default_factory=list)  # e.g., ['ProjectContext', 'task_1_output']
    expected_artifact: str = Field(..., description="Output artifact path or type (e.g., 'app/models/user.rb')")
    prompt_template_key: Optional[str] = None  # Reference to a templated prompt

class TaskGraph(BaseModel):
    """Ordered step graph with explicit dependencies."""
    steps: List[TaskStep] = Field(..., min_length=1)
    context_dependencies: List[str] = Field(default_factory=list)


class CodeDiffBundle(BaseModel):
    """Generated code in unified diff format."""
    diffs: List[Dict[str, str]] = Field(..., min_length=1)
    target_paths: List[str] = Field(...)
    estimated_impact: str = "medium"  # low/medium/high

class ValidationResult(BaseModel):
    """Deterministic output from the validation gate."""
    passed: bool = False
    errors: List[Dict[str, str]] = Field(default_factory=list)
    suggestions: Optional[List[str]] = None
    confidence_score: float = 0.0
    step_name: str = "validator"

class StreamEvent(BaseModel):
    session_id: str
    trace_id: str
    event_type: EventType
    step_name: Optional[str] = None
    payload: dict = field(default_factory=dict)
    latency_ms: float = 0.0