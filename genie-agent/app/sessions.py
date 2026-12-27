"""User-scoped conversation session and server-side pending preview store."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings


@dataclass
class PendingPreview:
    """Server-side preview binding a confirmation token to one user & session.

    The raw `confirmation_token` is never sent to the browser or stored in localStorage.
    """

    preview_id: str
    user_id: str
    session_id: str
    confirmation_token: str
    preview_data: dict[str, Any]
    expires_at: datetime | None
    consumed: bool = False


@dataclass
class ConversationSession:
    """Isolated conversation history for a single authenticated user."""

    session_id: str
    user_id: str
    messages: list[dict[str, str]] = field(default_factory=list)
    pending_previews: dict[str, PendingPreview] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class SessionStore:
    """Thread-safe in-memory session store with TTL expiry and strict owner checks."""

    def __init__(self, ttl_seconds: int | None = None, max_messages: int | None = None) -> None:
        settings = get_settings()
        self.ttl_seconds = ttl_seconds if ttl_seconds is not None else settings.session_ttl_seconds
        self.max_messages = (
            max_messages if max_messages is not None else settings.session_max_messages
        )
        self._lock = threading.Lock()
        self._sessions: dict[str, ConversationSession] = {}

    def _cleanup_expired_locked(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=self.ttl_seconds)
        expired_ids = [sid for sid, s in self._sessions.items() if s.updated_at < cutoff]
        for sid in expired_ids:
            del self._sessions[sid]

    def create_session(self, user_id: str) -> ConversationSession:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._cleanup_expired_locked(now)
            sid = str(uuid.uuid4())
            session = ConversationSession(session_id=sid, user_id=user_id, created_at=now, updated_at=now)
            self._sessions[sid] = session
            return session

    def get_session(self, session_id: str, user_id: str) -> ConversationSession | None:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._cleanup_expired_locked(now)
            session = self._sessions.get(session_id)
            if session is None or session.user_id != user_id:
                return None
            return session

    def get_or_create_session(self, session_id: str | None, user_id: str) -> tuple[ConversationSession, bool]:
        """Return (session, ownership_error). Rejects accessing another user's session_id."""
        now = datetime.now(timezone.utc)
        with self._lock:
            self._cleanup_expired_locked(now)
            if session_id:
                existing = self._sessions.get(session_id)
                if existing is not None:
                    if existing.user_id != user_id:
                        return existing, True
                    existing.updated_at = now
                    return existing, False
            sid = session_id or str(uuid.uuid4())
            session = ConversationSession(session_id=sid, user_id=user_id, created_at=now, updated_at=now)
            self._sessions[sid] = session
            return session, False

    def append_message(self, session: ConversationSession, role: str, content: str) -> None:
        with self._lock:
            session.messages.append({"role": role, "content": content})
            if len(session.messages) > self.max_messages:
                session.messages = session.messages[-self.max_messages :]
            session.updated_at = datetime.now(timezone.utc)

    def store_pending_preview(
        self,
        session: ConversationSession,
        preview_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Persist confirmation_token server-side and return sanitized preview without token."""
        raw_token = str(preview_payload.get("confirmation_token") or "")
        if not raw_token:
            return preview_payload

        expires_raw = preview_payload.get("expires_at")
        expires_at: datetime | None = None
        if isinstance(expires_raw, str):
            try:
                expires_at = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
            except ValueError:
                expires_at = None

        preview_id = str(uuid.uuid4())
        sanitized = {k: v for k, v in preview_payload.items() if k != "confirmation_token"}
        sanitized["preview_id"] = preview_id

        with self._lock:
            session.pending_previews[preview_id] = PendingPreview(
                preview_id=preview_id,
                user_id=session.user_id,
                session_id=session.session_id,
                confirmation_token=raw_token,
                preview_data=sanitized,
                expires_at=expires_at,
            )
            session.updated_at = datetime.now(timezone.utc)

        return sanitized

    def get_pending_preview(
        self,
        user_id: str,
        session_id: str,
        preview_id: str,
    ) -> PendingPreview | None:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._cleanup_expired_locked(now)
            session = self._sessions.get(session_id)
            if session is None or session.user_id != user_id:
                return None
            return session.pending_previews.get(preview_id)

    def revoke_user_sessions(self, user_id: str) -> None:
        """Drop all active chat sessions and unconsumed previews for a logged-out user."""
        with self._lock:
            owned = [sid for sid, s in self._sessions.items() if s.user_id == user_id]
            for sid in owned:
                del self._sessions[sid]

    def mark_preview_consumed(self, preview: PendingPreview) -> None:
        with self._lock:
            preview.consumed = True
