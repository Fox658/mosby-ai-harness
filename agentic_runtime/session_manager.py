# agentic_runtime/session_manager.py
from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, Any
import hashlib
import time
import json

class SessionStatus(Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"       # Human review pending (aligns with your 1-retry → pause policy)
    COMPLETED = "completed"
    FAILED = "failed"
    EXPIRED = "expired"

@dataclass
class SessionState:
    session_id: str
    status: SessionStatus
    step_index: int = 0
    context_size_bytes: int = 0
    max_context_bytes: int = 32 * 1024 * 1024  # 32MB default (adjust per project)
    last_activity_ms: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)

class SessionManager:
    """Deterministic session lifecycle & context budget enforcement."""
    
    def __init__(self, db_store, max_session_duration_s=86400):
        self.db = db_store  # Abstracted store (Postgres/Redis/etc.)
        self.max_duration = max_session_duration_s

    def create(self, user_input: str, context_kwargs: dict) -> SessionState:
        session_id = hashlib.sha256(user_input.encode()).hexdigest()[:16] + "_" + str(int(time.time()))
        ctx_bytes = len(json.dumps(context_kwargs).encode())
        
        return self.db.upsert_session(
            session_id=session_id,
            status=SessionStatus.QUEUED,
            context_size_bytes=ctx_bytes,
            metadata={"user_input": user_input}
        )

    def step(self, session_id: str, step_name: str, output_bytes: int) -> SessionState:
        state = self.db.get_session(session_id)
        if not state or state.status == SessionStatus.EXPIRED:
            raise RuntimeError("Session expired or not found")

        new_size = state.context_size_bytes + output_bytes
        if new_size > state.max_context_bytes:
            # Graceful degradation: pause & route to human review
            return self.db.pause_session(session_id, reason="context_budget_exceeded")
        
        self.db.update_session(
            session_id=session_id,
            step_index=state.step_index + 1,
            context_size_bytes=new_size,
            last_activity_ms=time.time(),
            status=SessionStatus.RUNNING if state.status == SessionStatus.QUEUED else state.status
        )
        return self.db.get_session(session_id)

    def complete(self, session_id: str):
        self.db.update_session(session_id, status=SessionStatus.COMPLETED)

    def fail(self, session_id: str, error_msg: str):
        self.db.update_session(session_id, status=SessionStatus.FAILED, metadata={"error": error_msg})

    def cleanup_expired(self):
        """Background job: purge sessions older than TTL to control storage costs."""
        self.db.purge_expired_sessions(self.max_duration)
