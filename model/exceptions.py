"""Runtime exceptions for the agentic workflow Mosby harness.

Moved from the former `tools/runtime_tools.py` (2026-12-16) and kept inside
`model/` so that all Pydantic data contracts and the exceptions that guard
them live in one coherent package.
"""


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
