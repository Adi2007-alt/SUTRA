"""Thread-safe SQLite-backed background job queue with real measured-rate ETA.

Pure Python, zero web-framework imports.
Never emits fake countdowns: returns ``eta_display: "Calculating..."`` until
at least one step completes.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

DEFAULT_JOBS_DB_PATH = "data/sutra_jobs.sqlite3"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_eta(seconds: Optional[float]) -> str:
    if seconds is None:
        return "Calculating..."
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"~{sec}s remaining"
    mins, rem = divmod(sec, 60)
    return f"~{mins}m {rem}s remaining"


class JobManager:
    """Persistent SQLite-backed background job tracker & executor."""

    def __init__(self, db_path: str | Path = DEFAULT_JOBS_DB_PATH) -> None:
        self._db_path = Path(db_path)
        self._lock = threading.Lock()
        self._cancel_flags: dict[str, threading.Event] = {}
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sutra_jobs (
                    job_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    completed_steps INTEGER NOT NULL DEFAULT 0,
                    total_steps INTEGER NOT NULL DEFAULT 1,
                    started_at_monotonic REAL,
                    elapsed_seconds REAL NOT NULL DEFAULT 0.0,
                    eta_seconds REAL,
                    eta_display TEXT NOT NULL DEFAULT 'Calculating...',
                    checkpoint_json TEXT,
                    result_json TEXT,
                    error_text TEXT,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_created ON sutra_jobs(created_at_utc DESC)"
            )

    def create_job(self, name: str, job_type: str, total_steps: int = 1) -> dict:
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        t_steps = max(1, int(total_steps))
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sutra_jobs
                (job_id, name, job_type, status, completed_steps, total_steps, eta_display, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, 'queued', 0, ?, 'Calculating...', ?, ?)
                """,
                (job_id, name, job_type, t_steps, now, now),
            )
        self._cancel_flags[job_id] = threading.Event()
        return self.get_job(job_id)  # type: ignore[return-value]

    def is_cancelled(self, job_id: str) -> bool:
        ev = self._cancel_flags.get(job_id)
        if ev and ev.is_set():
            return True
        job = self.get_job(job_id)
        return bool(job and job["status"] == "cancelled")

    def request_cancel(self, job_id: str) -> dict:
        ev = self._cancel_flags.get(job_id)
        if ev:
            ev.set()
        with self._lock, self._connect() as conn:
            cur = conn.execute("SELECT status FROM sutra_jobs WHERE job_id = ?", (job_id,))
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Job '{job_id}' not found.")
            if row["status"] in ("queued", "running"):
                conn.execute(
                    "UPDATE sutra_jobs SET status = 'cancelled', eta_display = 'Cancelled', updated_at_utc = ? WHERE job_id = ?",
                    (_utc_now(), job_id),
                )
        return self.get_job(job_id)  # type: ignore[return-value]

    def update_progress(
        self,
        job_id: str,
        completed_steps: int,
        total_steps: int,
        start_mono: float,
        checkpoint: Optional[dict] = None,
    ) -> None:
        elapsed = max(0.0, time.monotonic() - start_mono)
        if completed_steps <= 0:
            eta_sec = None
            eta_disp = "Calculating..."
        else:
            rate = completed_steps / max(elapsed, 1e-6)
            remaining = max(0, total_steps - completed_steps)
            eta_sec = round(remaining / rate, 2) if remaining > 0 else 0.0
            eta_disp = "Done" if remaining == 0 else _format_eta(eta_sec)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE sutra_jobs
                SET status = 'running',
                    completed_steps = ?,
                    total_steps = ?,
                    started_at_monotonic = ?,
                    elapsed_seconds = ?,
                    eta_seconds = ?,
                    eta_display = ?,
                    checkpoint_json = ?,
                    updated_at_utc = ?
                WHERE job_id = ? AND status != 'cancelled'
                """,
                (
                    completed_steps,
                    total_steps,
                    start_mono,
                    round(elapsed, 4),
                    eta_sec,
                    eta_disp,
                    json.dumps(checkpoint) if checkpoint is not None else None,
                    _utc_now(),
                    job_id,
                ),
            )

    def complete_job(self, job_id: str, result: dict, start_mono: float) -> None:
        elapsed = max(0.0, time.monotonic() - start_mono)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE sutra_jobs
                SET status = 'completed',
                    completed_steps = total_steps,
                    elapsed_seconds = ?,
                    eta_seconds = 0.0,
                    eta_display = 'Done',
                    result_json = ?,
                    updated_at_utc = ?
                WHERE job_id = ? AND status != 'cancelled'
                """,
                (round(elapsed, 4), json.dumps(result), _utc_now(), job_id),
            )

    def fail_job(self, job_id: str, error_text: str, start_mono: float) -> None:
        elapsed = max(0.0, time.monotonic() - start_mono)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE sutra_jobs
                SET status = 'failed',
                    elapsed_seconds = ?,
                    eta_display = 'Failed',
                    error_text = ?,
                    updated_at_utc = ?
                WHERE job_id = ? AND status != 'cancelled'
                """,
                (round(elapsed, 4), str(error_text)[:2000], _utc_now(), job_id),
            )

    def run_in_background(
        self,
        job_id: str,
        worker_fn: Callable[[Callable[[int, int, Optional[dict]], None], Callable[[], bool]], dict],
    ) -> threading.Thread:
        """Spawn a daemon thread executing ``worker_fn(progress_cb, is_cancelled_cb)``."""
        def _target() -> None:
            start_mono = time.monotonic()
            self.update_progress(job_id, 0, self.get_job(job_id)["total_steps"], start_mono, {"stage": "starting"})  # type: ignore[index]
            try:
                res = worker_fn(
                    lambda done, total, cp=None: self.update_progress(job_id, done, total, start_mono, cp),
                    lambda: self.is_cancelled(job_id),
                )
                if not self.is_cancelled(job_id):
                    self.complete_job(job_id, res, start_mono)
            except Exception as exc:  # pragma: no cover - defensive runtime boundary
                if not self.is_cancelled(job_id):
                    self.fail_job(job_id, str(exc), start_mono)

        t = threading.Thread(target=_target, daemon=True, name=f"sutra-{job_id}")
        t.start()
        return t

    def _row_to_dict(self, row: sqlite3.Row) -> dict:
        return {
            "job_id": row["job_id"],
            "name": row["name"],
            "job_type": row["job_type"],
            "status": row["status"],
            "completed_steps": row["completed_steps"],
            "total_steps": row["total_steps"],
            "progress_percent": round((row["completed_steps"] / max(1, row["total_steps"])) * 100.0, 1),
            "elapsed_seconds": row["elapsed_seconds"],
            "eta_seconds": row["eta_seconds"],
            "eta_display": row["eta_display"],
            "checkpoint": json.loads(row["checkpoint_json"]) if row["checkpoint_json"] else None,
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": row["error_text"],
            "created_at_utc": row["created_at_utc"],
            "updated_at_utc": row["updated_at_utc"],
        }

    def get_job(self, job_id: str) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sutra_jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def list_jobs(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sutra_jobs ORDER BY created_at_utc DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]


_DEFAULT_JOB_MANAGER: Optional[JobManager] = None


def get_default_job_manager() -> JobManager:
    global _DEFAULT_JOB_MANAGER
    if _DEFAULT_JOB_MANAGER is None:
        _DEFAULT_JOB_MANAGER = JobManager()
    return _DEFAULT_JOB_MANAGER
