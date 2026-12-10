"""In-memory background jobs for ICA."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class JobRecord:
    job_id: str
    session_id: str
    kind: str
    status: str = "pending"
    progress: float = 0.0
    message: str = ""
    result: Any = None
    error: Optional[str] = None


class JobManager:
    def __init__(self):
        self._jobs: dict[str, JobRecord] = {}
        self._lock = threading.Lock()

    def create(self, session_id: str, kind: str) -> str:
        job_id = str(uuid.uuid4())
        with self._lock:
            self._jobs[job_id] = JobRecord(job_id=job_id, session_id=session_id, kind=kind)
        return job_id

    def get(self, job_id: str) -> Optional[JobRecord]:
        return self._jobs.get(job_id)

    def update(self, job_id: str, **kwargs) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                for k, v in kwargs.items():
                    setattr(job, k, v)

    def run_in_thread(self, job_id: str, fn: Callable[[], Any]) -> None:
        def wrapper():
            self.update(job_id, status="running", progress=0.0)
            try:
                result = fn()
                self.update(job_id, status="done", progress=1.0, result=result, message="Complete")
            except Exception as exc:
                self.update(job_id, status="failed", error=str(exc), message=str(exc))

        threading.Thread(target=wrapper, daemon=True).start()

    def delete_for_session(self, session_id: str) -> None:
        with self._lock:
            to_del = [jid for jid, j in self._jobs.items() if j.session_id == session_id]
            for jid in to_del:
                del self._jobs[jid]


job_manager = JobManager()