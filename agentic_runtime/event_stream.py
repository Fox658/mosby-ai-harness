# agentic_runtime/event_stream.py
import uuid
from typing import List, Callable, Any, Optional
from dataclasses import dataclass, field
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


@dataclass
class StreamEvent:
    session_id: str
    trace_id: str
    event_type: EventType
    step_name: Optional[str] = None
    payload: dict = field(default_factory=dict)
    latency_ms: float = 0.0

class EventEmitter:
    """Framework-agnostic event bus with backpressure-aware streaming."""
    
    def __init__(self, max_concurrent_listeners: int = 5):
        self.listeners = {}  # session_id -> list of callbacks
        self.max_listeners = max_concurrent_listeners
        
    def subscribe(self, session_id: str, callback: Callable[[StreamEvent], None]):
        if not isinstance(session_id, str) or len(session_id.split()) > 1:
            raise ValueError("session_id must be a single alphanumeric string")
            
        if session_id not in self.listeners:
            self.listeners[session_id] = []
        
        if len(self.listeners[session_id]) >= self.max_listeners:
            raise RuntimeError(f"Max concurrent listeners ({self.max_listeners}) reached for session {session_id}")
            
        self.listeners[session_id].append(callback)

    def emit(self, event: StreamEvent):
        listeners = self.listeners.get(event.session_id) or []
        for cb in listeners:
            try:
                # Non-blocking emit. In production, wrap in thread/async to avoid blocking the runtime
                cb(event)
            except Exception as e:
                print(f"[STREAM] Listener error (session={event.session_id}): {e}")

    def unsubscribe(self, session_id: str):
        if session_id in self.listeners:
            del self.listeners[session_id]

    def cleanup_expired_sessions(self, active_session_ids: set):
        """Remove listeners for disconnected or expired sessions."""
        orphaned = [sid for sid in self.listeners if sid not in active_session_ids]
        for sid in orphaned:
            del self.listeners[sid]
