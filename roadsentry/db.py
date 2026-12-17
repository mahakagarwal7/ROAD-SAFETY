"""SQLite storage. One file, nothing to install."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL, road TEXT NOT NULL, km REAL NOT NULL,
  lat REAL, lon REAL,
  limit_kmh REAL NOT NULL, heavy_limit_kmh REAL,
  direction TEXT NOT NULL DEFAULT 'both',
  points TEXT NOT NULL, width_m REAL NOT NULL, length_m REAL NOT NULL,
  calibration_error REAL NOT NULL DEFAULT 0.05,
  frame_width INTEGER NOT NULL, frame_height INTEGER NOT NULL,
  simulated INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS videos (
  id TEXT PRIMARY KEY, filename TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL,
  width INTEGER, height INTEGER, duration_s REAL, fps REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY,
  site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  video_id TEXT REFERENCES videos(id),
  recorded_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued', progress REAL NOT NULL DEFAULT 0, error TEXT,
  duration_s REAL NOT NULL DEFAULT 0,
  unmeasured INTEGER NOT NULL DEFAULT 0  -- moving vehicles seen too briefly to time
);
CREATE TABLE IF NOT EXISTS passages (
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  track_id INTEGER, label TEXT NOT NULL, at TEXT NOT NULL, video_s REAL NOT NULL DEFAULT 0,
  speed_kmh REAL NOT NULL, peak_kmh REAL NOT NULL, margin_kmh REAL NOT NULL,
  limit_kmh REAL NOT NULL, over INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS passages_job ON passages(job_id);
CREATE TABLE IF NOT EXISTS violations (
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  number INTEGER NOT NULL, kind TEXT NOT NULL, track_id INTEGER, label TEXT NOT NULL,
  at TEXT NOT NULL, video_s REAL NOT NULL,
  speed_kmh REAL, peak_kmh REAL, margin_kmh REAL, limit_kmh REAL NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
  id INTEGER PRIMARY KEY,
  road TEXT NOT NULL, km_from REAL NOT NULL,  -- the 5 km stretch where police acted
  started_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  simulated INTEGER NOT NULL DEFAULT 0
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    def rows(self, sql: str, *args) -> list[dict]:
        with self.connect() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        found = self.rows(sql, *args)
        return found[0] if found else None

    def insert(self, table: str, **values) -> int:
        with self.connect() as c:
            return insert(c, table, **values)


def insert(c: sqlite3.Connection, table: str, **values) -> int:
    names = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return c.execute(
        f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values())
    ).lastrowid
