from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalJobStore:
    """Small in-process job registry for the single-user local dashboard."""

    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._active: dict[str, str] = {}

    def start(
        self,
        *,
        key: str,
        label: str,
        operation: Callable[[], Awaitable[Any]],
    ) -> dict[str, Any]:
        active_id = self._active.get(key)
        if active_id and self._jobs[active_id]["status"] in {"queued", "running"}:
            return self.public(active_id)

        job_id = str(uuid.uuid4())
        self._jobs[job_id] = {
            "job_id": job_id,
            "key": key,
            "label": label,
            "status": "queued",
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "result": None,
            "error": None,
        }
        self._active[key] = job_id
        asyncio.create_task(self._run(job_id, operation))
        return self.public(job_id)

    async def _run(
        self, job_id: str, operation: Callable[[], Awaitable[Any]]
    ) -> None:
        job = self._jobs[job_id]
        job.update(status="running", started_at=_now())
        try:
            result = await operation()
            job.update(status="completed", result=result, finished_at=_now())
        except Exception as error:
            job.update(status="failed", error=str(error), finished_at=_now())
        finally:
            if self._active.get(job["key"]) == job_id:
                del self._active[job["key"]]

    def public(self, job_id: str) -> dict[str, Any]:
        try:
            job = self._jobs[job_id]
        except KeyError as error:
            raise FileNotFoundError(f"Unknown dashboard job: {job_id}") from error
        return {key: value for key, value in job.items() if key != "key"}


jobs = LocalJobStore()
