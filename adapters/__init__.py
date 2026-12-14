"""
Adapters package — pluggable step executors for the agentic workflow.

Each adapter implements the AdapterInterface contract and handles one
step in the workflow pipeline. The registry in the runtime engine
maps step IDs to adapter instances.
"""

from adapters.tools import (
    ProjectContext,
    TaskGraph,
    TaskStep,
    CodeDiffBundle,
    ValidationResult,
    ValidationError,
    ValidationConstraintError,
)
from adapters.context_extractor import RepoContextExtractor
from adapters.planner import TaskPlanner
from adapters.synthesizer import CodeSynthesizer
from adapters.validator import ValidationGuardrail

__all__ = [
    "ProjectContext",
    "TaskGraph",
    "TaskStep",
    "CodeDiffBundle",
    "ValidationResult",
    "ValidationError",
    "ValidationConstraintError",
    "RepoContextExtractor",
    "TaskPlanner",
    "CodeSynthesizer",
    "ValidationGuardrail",
]
