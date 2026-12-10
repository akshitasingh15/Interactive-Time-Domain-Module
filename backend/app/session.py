"""Session storage with idle timeout."""

from __future__ import annotations

import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import mne

from eeg_core.pipeline import PIPELINE_STEPS, PipelineState

IDLE_TIMEOUT_S = 60 * 60
MAX_SESSIONS = 32


@dataclass
class Session:
    session_id: str
    created_at: float
    last_active: float
    source: str
    pipeline: PipelineState
    metadata: dict[str, Any]
    temp_dir: Path
    csv_pending: bool = False
    uploaded_path: Optional[Path] = None
    feature_cache: Optional[dict] = None


class SessionStore:
    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or Path(tempfile.gettempdir()) / "eeg_sessions"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, Session] = {}

    def touch(self, session_id: str) -> None:
        s = self._sessions.get(session_id)
        if s:
            s.last_active = time.time()

    def cleanup_idle(self) -> None:
        now = time.time()
        expired = [sid for sid, s in self._sessions.items() if now - s.last_active > IDLE_TIMEOUT_S]
        for sid in expired:
            self.delete(sid)

    def create_session(self, raw: mne.io.BaseRaw, metadata: dict, source: str, uploaded_path: Optional[Path] = None) -> Session:
        self.cleanup_idle()
        if len(self._sessions) >= MAX_SESSIONS:
            raise ValueError("Too many concurrent sessions; try again later")
        session_id = str(uuid.uuid4())
        temp_dir = self.base_dir / session_id
        temp_dir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        sess = Session(
            session_id=session_id,
            created_at=now,
            last_active=now,
            source=source,
            pipeline=PipelineState(raw),
            metadata=metadata,
            temp_dir=temp_dir,
            uploaded_path=uploaded_path,
        )
        self._sessions[session_id] = sess
        return sess

    def get(self, session_id: str) -> Optional[Session]:
        s = self._sessions.get(session_id)
        if s:
            if time.time() - s.last_active > IDLE_TIMEOUT_S:
                self.delete(session_id)
                return None
            s.last_active = time.time()
        return s

    def delete(self, session_id: str) -> bool:
        s = self._sessions.pop(session_id, None)
        if s and s.temp_dir.exists():
            shutil.rmtree(s.temp_dir, ignore_errors=True)
        return s is not None


session_store = SessionStore()