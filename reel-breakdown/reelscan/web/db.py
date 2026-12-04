"""SQLite schema and connection helpers for jobs, leads and inspo."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  report_id TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL,
  url TEXT NOT NULL,
  source_kind TEXT NOT NULL,
  source_path TEXT,
  status TEXT NOT NULL,
  stage TEXT,
  progress REAL NOT NULL DEFAULT 0,
  error TEXT,
  ip TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
  email TEXT PRIMARY KEY,
  list_token TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inspo (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL,
  url TEXT NOT NULL,
  submitted_at TEXT NOT NULL,
  account TEXT,
  caption TEXT,
  cover_path TEXT,
  job_id TEXT,
  report_id TEXT,
  status TEXT NOT NULL,
  UNIQUE(email, url)
);

CREATE INDEX IF NOT EXISTS idx_jobs_email_created ON jobs(email, created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_ip_created ON jobs(ip, created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
