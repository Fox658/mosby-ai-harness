"""Model package for Agentic Workflow Mosby.

Holds the Pydantic data contracts (`runtime_models`) and the runtime
exceptions (`exceptions`) that guard them.

Convenience re-exports so callers can do:
    from model import ProjectContext, TaskGraph, ValidationConstraintError
"""

from .runtime_models import (
    EventType,
    StreamEvent,
    StepResult,
    WorkflowState,
    ProjectContext,
    TaskStep,
    TaskGraph,
    CodeDiffBundle,
    ValidationResult,
)

from .exceptions import ValidationError, ValidationConstraintError

__all__ = [
    # Pydantic data contracts
    "EventType",
    "StreamEvent",
    "StepResult",
    "WorkflowState",
    "ProjectContext",
    "TaskStep",
    "TaskGraph",
    "CodeDiffBundle",
    "ValidationResult",
    # Exceptions
    "ValidationError",
    "ValidationConstraintError",
]
