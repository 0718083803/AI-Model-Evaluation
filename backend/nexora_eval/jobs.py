"""Persistent background job system for a single-user desktop app.

* Jobs are rows in the ``jobs`` table, so status survives restarts.
* A small scheduler thread runs up to ``MAX_CONCURRENT`` jobs in worker threads.
* Jobs that declare a ``resource_key`` (e.g. ``"inference"``) are exclusive per key, which
  prevents two jobs from loading models at the same time on limited hardware.
* On startup, jobs left in ``running`` are re-queued if ``resumable`` (their handlers are
  idempotent and skip finished work) or marked ``interrupted`` otherwise.
* Cancellation is cooperative: handlers call ``ctx.check_cancelled()``.
"""
from __future__ import annotations

import logging
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import select

from .db import session_scope, utcnow
from .orm import Experiment, Job

log = logging.getLogger(__name__)

MAX_CONCURRENT = 2


class JobCancelled(Exception):
    pass


@dataclass
class JobContext:
    job_id: str
    params: dict[str, Any]
    _last_flush: float = 0.0
    # Structured, secret-free diagnostics recorded with the job result (downloads use this).
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def update(self, progress: float | None = None, total: float | None = None, message: str | None = None, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_flush < 0.5:
            return
        self._last_flush = now
        with session_scope() as s:
            job = s.get(Job, self.job_id)
            if job is None:
                return
            if progress is not None:
                job.progress = progress
            if total is not None:
                job.total = total
            if message is not None:
                job.message = message[:2000]

    def cancelled(self) -> bool:
        with session_scope() as s:
            job = s.get(Job, self.job_id)
            return bool(job and job.cancel_requested)

    def check_cancelled(self) -> None:
        if self.cancelled():
            raise JobCancelled()


Handler = Callable[[JobContext], dict[str, Any] | None]
HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return deco


def submit(kind: str, params: dict[str, Any], *, resumable: bool = False, resource_key: str | None = None,
           message: str | None = None, session: Any = None) -> str:
    """Queue a job. Pass ``session`` when called inside an open write transaction (SQLite allows a
    single writer, so opening a second session there would block)."""
    if kind not in HANDLERS:
        raise ValueError(f"Unknown job kind: {kind}")
    if session is not None:
        job = Job(kind=kind, params=params, resumable=resumable, resource_key=resource_key, message=message or "Queued")
        session.add(job)
        session.flush()
        return job.id
    with session_scope() as s:
        job = Job(kind=kind, params=params, resumable=resumable, resource_key=resource_key, message=message or "Queued")
        s.add(job)
        s.flush()
        return job.id


def request_cancel(job_id: str) -> bool:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if not job or job.status not in ("queued", "running"):
            return False
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = utcnow()
            job.message = "Cancelled before start"
        return True


def recover_interrupted_jobs() -> dict[str, int]:
    requeued = interrupted = 0
    with session_scope() as s:
        for job in s.scalars(select(Job).where(Job.status == "running")):
            exp = s.get(Experiment, job.params.get("experiment_id")) if job.kind.startswith("experiment") else None
            if job.resumable and not job.cancel_requested and job.attempts < 5:
                job.status = "queued"
                job.message = "Re-queued after application restart"
                if exp is not None:
                    exp.status = "queued"
                requeued += 1
            else:
                job.status = "interrupted"
                job.finished_at = utcnow()
                job.message = "Interrupted by application shutdown"
                if exp is not None:
                    exp.status = "interrupted"
                    exp.job_id = None
                interrupted += 1
    return {"requeued": requeued, "interrupted": interrupted}


class JobRunner:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._active: dict[str, threading.Thread] = {}
        self._busy_resources: set[str] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="job-scheduler", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._schedule()
            except Exception:  # never let the scheduler die
                log.exception("Job scheduler error")
            self._stop.wait(0.5)

    def _schedule(self) -> None:
        with self._lock:
            for jid, t in list(self._active.items()):
                if not t.is_alive():
                    self._active.pop(jid)
            if len(self._active) >= MAX_CONCURRENT:
                return
            with session_scope() as s:
                queued = list(s.scalars(select(Job).where(Job.status == "queued").order_by(Job.created_at)))
                for job in queued:
                    if len(self._active) >= MAX_CONCURRENT:
                        break
                    if job.resource_key and job.resource_key in self._busy_resources:
                        continue
                    job.status = "running"
                    job.started_at = job.started_at or utcnow()
                    job.attempts += 1
                    if job.resource_key:
                        self._busy_resources.add(job.resource_key)
                    t = threading.Thread(target=self._run, args=(job.id, job.kind, dict(job.params), job.resource_key), daemon=True)
                    self._active[job.id] = t
                    t.start()

    def _run(self, job_id: str, kind: str, params: dict[str, Any], resource_key: str | None) -> None:
        ctx = JobContext(job_id=job_id, params=params)
        status, result, error, message = "completed", None, None, "Completed"
        try:
            result = HANDLERS[kind](ctx)
        except JobCancelled:
            status, message = "cancelled", "Paused — partial progress kept; use Resume to continue"
            result = {"paused": True, "resumable": True}
        except Exception as e:  # recorded, never silently swallowed
            status, error, message = "failed", f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=8)}", f"Failed: {e}"
            log.exception("Job %s (%s) failed", job_id, kind)
        finally:
            if ctx.diagnostics:
                result = {**(result or {}), "diagnostics": ctx.diagnostics}
            with self._lock:
                if resource_key:
                    self._busy_resources.discard(resource_key)
            with session_scope() as s:
                job = s.get(Job, job_id)
                if job:
                    job.status = status
                    job.result = result
                    job.error = error
                    job.message = (result or {}).get("message", message) if isinstance(result, dict) else message
                    job.finished_at = utcnow()
                    if status == "completed" and job.total:
                        job.progress = job.total


runner = JobRunner()


def wait_for(job_id: str, timeout: float = 60.0) -> Job:
    """Test helper: block until a job leaves queued/running."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with session_scope() as s:
            job = s.get(Job, job_id)
            if job and job.status not in ("queued", "running"):
                s.expunge(job)
                return job
        time.sleep(0.1)
    raise TimeoutError(job_id)
