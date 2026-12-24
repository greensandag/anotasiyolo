"""Pekerjaan latar belakang dengan kemajuan dan pembatalan.

Disimpan di memori saja. Setiap pekerjaan menulis hasilnya di akhir dalam satu transaksi,
jadi pekerjaan yang terputus tidak meninggalkan data setengah jadi.
"""

import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from pydantic import BaseModel, PrivateAttr

logger = logging.getLogger(__name__)


class JobCancelled(Exception):
    pass


class JobError(Exception):
    """Pesannya ditampilkan ke pengguna."""


class Job(BaseModel):
    id: str
    kind: Literal["extract", "track", "measure", "export", "backup"]
    project_id: int
    video_id: int | None = None
    state: Literal["running", "done", "failed", "cancelled"] = "running"
    progress: float = 0
    message: str = ""
    result: Any = None
    _cancel: threading.Event = PrivateAttr(default_factory=threading.Event)

    def advance(self, progress: float) -> None:
        """Laporkan kemajuan. Melempar JobCancelled jika pengguna membatalkan."""
        if self._cancel.is_set():
            raise JobCancelled
        self.progress = min(1.0, max(self.progress, progress))


class Jobs:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        # Satu per satu: ekstraksi dan pelacakan sama-sama memakai CPU penuh.
        self._pool = ThreadPoolExecutor(max_workers=1)

    def start(self, kind: str, project_id: int, video_id: int | None, work: Callable[[Job], str]) -> Job:
        with self._lock:
            if video_id is not None and self.busy(video_id=video_id):
                raise JobError("Video ini masih diproses")
            if video_id is None and any(j.kind == kind for j in self.running(project_id)):
                raise JobError("Pekerjaan yang sama masih berjalan")
            job = Job(id=uuid.uuid4().hex, kind=kind, project_id=project_id, video_id=video_id)
            self._jobs[job.id] = job
        self._pool.submit(self._run, job, work)
        return job

    def _run(self, job: Job, work: Callable[[Job], str]) -> None:
        try:
            job.advance(0)
            job.message = work(job)
            job.progress = 1
            job.state = "done"
        except JobCancelled:
            job.state = "cancelled"
        except JobError as error:
            job.message, job.state = str(error), "failed"
        except Exception as error:
            logger.exception("Pekerjaan %s gagal", job.kind)
            job.message, job.state = f"Gagal: {error}", "failed"

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def running(self, project_id: int) -> list[Job]:
        return [j for j in self._jobs.values() if j.project_id == project_id and j.state == "running"]

    def any_running(self) -> bool:
        return any(job.state == "running" for job in list(self._jobs.values()))

    def busy(self, project_id: int | None = None, video_id: int | None = None) -> bool:
        return any(
            job.state == "running" and (
                (video_id is not None and job.video_id == video_id)
                or (project_id is not None and job.project_id == project_id)
            )
            for job in list(self._jobs.values())
        )

    def cancel(self, job: Job) -> None:
        job._cancel.set()

    def close(self) -> None:
        for job in list(self._jobs.values()):
            job._cancel.set()
        self._pool.shutdown(wait=True)
