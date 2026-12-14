# adapters/tools.py
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict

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

class ValidationError(Exception):
    """Raised when validation fails beyond retry capacity."""
    pass
class ValidationConstraintError(Exception):
    """Raised when an adapter output violates a strict contract."""
    def __init__(self, step_name: str, errors: list, schema_type: str):
        self.step_name = step_name
        self.errors = errors
        self.schema_type = schema_type
        super().__init__(f"Contract violation at '{step_name}' ({schema_type}): {errors}")

class ValidationResult(BaseModel):
    """Deterministic output from the validation gate."""
    passed: bool = False
    errors: List[Dict[str, str]] = Field(default_factory=list)
    suggestions: Optional[List[str]] = None
    confidence_score: float = 0.0
    step_name: str = "validator"
