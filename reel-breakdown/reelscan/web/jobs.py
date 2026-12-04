"""Job store, rate limits, leads and inspo capture."""

from __future__ import annotations

import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

RATE_LIMIT = 3
RATE_WINDOW = timedelta(hours=24)


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class Job:
    id: str
    report_id: str
    email: str
    url: str
    source_kind: str
    source_path: str | None
    status: str
    stage: str | None
    progress: float
    error: str | None
    ip: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Inspo:
    id: int
    email: str
    url: str
    submitted_at: str
    account: str | None
    caption: str | None
    cover_path: str | None
    job_id: str | None
    report_id: str | None
    status: str


def _job_from_row(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        report_id=row["report_id"],
        email=row["email"],
        url=row["url"],
        source_kind=row["source_kind"],
        source_path=row["source_path"],
        status=row["status"],
        stage=row["stage"],
        progress=float(row["progress"]),
        error=row["error"],
        ip=row["ip"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _inspo_from_row(row: sqlite3.Row) -> Inspo:
    return Inspo(
        id=int(row["id"]),
        email=row["email"],
        url=row["url"],
        submitted_at=row["submitted_at"],
        account=row["account"],
        caption=row["caption"],
        cover_path=row["cover_path"],
        job_id=row["job_id"],
        report_id=row["report_id"],
        status=row["status"],
    )


class RateLimitExceeded(Exception):
    """Too many jobs for this email or IP in the last 24 hours."""


class JobStore:
    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._lock = threading.RLock()

    def ensure_lead(self, email: str) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT list_token FROM leads WHERE email = ?", (email,)
            ).fetchone()
            if row:
                return row["list_token"]
            token = secrets.token_urlsafe(16)
            self._conn.execute(
                "INSERT INTO leads (email, list_token, created_at) VALUES (?, ?, ?)",
                (email, token, _now()),
            )
            self._conn.commit()
            return token

    def count_recent(self, *, email: str | None = None, ip: str | None = None) -> int:
        since = (datetime.now(UTC) - RATE_WINDOW).replace(microsecond=0).isoformat()
        with self._lock:
            if email is not None:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM jobs WHERE email = ? AND created_at >= ?",
                    (email, since),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM jobs WHERE ip = ? AND created_at >= ?",
                    (ip, since),
                ).fetchone()
            return int(row["n"])

    def check_rate_limit(self, email: str, ip: str | None) -> None:
        if self.count_recent(email=email) >= RATE_LIMIT:
            raise RateLimitExceeded("rate limit: 3 jobs per email per 24 hours")
        if ip and self.count_recent(ip=ip) >= RATE_LIMIT:
            raise RateLimitExceeded("rate limit: 3 jobs per IP per 24 hours")

    def create_job(
        self,
        *,
        email: str,
        url: str,
        source_kind: str,
        source_path: str | None,
        ip: str | None,
    ) -> Job:
        self.ensure_lead(email)
        self.check_rate_limit(email, ip)
        job_id = secrets.token_urlsafe(16)
        report_id = secrets.token_urlsafe(16)
        while report_id == job_id:
            report_id = secrets.token_urlsafe(16)
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (
                  id, report_id, email, url, source_kind, source_path,
                  status, stage, progress, error, ip, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'queued', NULL, 0, NULL, ?, ?, ?)
                """,
                (job_id, report_id, email, url, source_kind, source_path, ip, now, now),
            )
            existing = self._conn.execute(
                "SELECT id FROM inspo WHERE email = ? AND url = ?",
                (email, url),
            ).fetchone()
            if existing:
                self._conn.execute(
                    """
                    UPDATE inspo
                    SET submitted_at = ?, job_id = ?, report_id = NULL, status = 'queued',
                        account = NULL, caption = NULL, cover_path = NULL
                    WHERE id = ?
                    """,
                    (now, job_id, int(existing["id"])),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO inspo (
                      email, url, submitted_at, account, caption, cover_path,
                      job_id, report_id, status
                    ) VALUES (?, ?, ?, NULL, NULL, NULL, ?, NULL, 'queued')
                    """,
                    (email, url, now, job_id),
                )
            self._conn.commit()
        job = self.get_job(job_id)
        assert job is not None
        return job

    def get_job(self, job_id: str) -> Job | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job_from_row(row) if row else None

    def get_inspo_by_job(self, job_id: str) -> Inspo | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM inspo WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
        return _inspo_from_row(row) if row else None

    def list_queued(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM jobs WHERE status = 'queued' ORDER BY created_at ASC"
            ).fetchall()
        return [row["id"] for row in rows]

    def requeue_running(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT id FROM jobs WHERE status = 'running'").fetchall()
            ids = [row["id"] for row in rows]
            if ids:
                now = _now()
                self._conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'queued', stage = NULL, progress = 0, error = NULL,
                        updated_at = ?
                    WHERE status = 'running'
                    """,
                    (now,),
                )
                self._conn.execute(
                    """
                    UPDATE inspo SET status = 'queued'
                    WHERE job_id IN (SELECT id FROM jobs WHERE status = 'queued')
                      AND status = 'running'
                    """
                )
                self._conn.commit()
        return ids

    def claim_job(self, job_id: str) -> Job | None:
        now = _now()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE jobs
                SET status = 'running', stage = 'fetching', progress = 0, error = NULL,
                    updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (now, job_id),
            )
            if cur.rowcount == 0:
                self._conn.commit()
                return None
            self._conn.execute(
                "UPDATE inspo SET status = 'running' WHERE job_id = ?",
                (job_id,),
            )
            self._conn.commit()
        return self.get_job(job_id)

    def update_progress(self, job_id: str, stage: str, progress: float) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE jobs
                SET stage = ?, progress = ?, updated_at = ?
                WHERE id = ?
                """,
                (stage, progress, _now(), job_id),
            )
            self._conn.commit()

    def mark_done(self, job_id: str, *, account: str | None, caption: str | None) -> None:
        job = self.get_job(job_id)
        if job is None:
            return
        with self._lock:
            self._conn.execute(
                """
                UPDATE jobs
                SET status = 'done', stage = 'rendering', progress = 1, error = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (_now(), job_id),
            )
            self._conn.execute(
                """
                UPDATE inspo
                SET status = 'done', report_id = ?, account = ?, caption = ?
                WHERE job_id = ?
                """,
                (job.report_id, account, caption, job_id),
            )
            self._conn.commit()

    def mark_failed(self, job_id: str, error: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error = ?, updated_at = ?
                WHERE id = ?
                """,
                (error, _now(), job_id),
            )
            self._conn.execute(
                "UPDATE inspo SET status = 'failed' WHERE job_id = ?",
                (job_id,),
            )
            self._conn.commit()

    def set_source_path(self, job_id: str, source_path: Path) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET source_path = ?, updated_at = ? WHERE id = ?",
                (str(source_path), _now(), job_id),
            )
            self._conn.commit()

    def set_cover_path(self, job_id: str, cover_path: Path) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE inspo SET cover_path = ? WHERE job_id = ?",
                (str(cover_path), job_id),
            )
            self._conn.commit()
