"""SQLite history store. One file, all local."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from .protocol import Vitals

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    start_ts REAL NOT NULL,
    end_ts REAL,
    device_name TEXT,
    device_address TEXT,
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS vitals (
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ts REAL NOT NULL,
    spo2 INTEGER, pulse INTEGER, resp_rate INTEGER, pi_percent REAL
);
CREATE INDEX IF NOT EXISTS idx_vitals_session ON vitals(session_id, ts);
CREATE TABLE IF NOT EXISTS wave (
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ts REAL NOT NULL,
    value INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wave_session ON wave(session_id, ts);
"""


@dataclass
class Session:
    id: int
    start_ts: float
    end_ts: Optional[float]
    device_name: str
    device_address: str
    notes: str
    n_samples: int = 0

    @property
    def duration(self) -> float:
        return max(0.0, (self.end_ts or self.start_ts) - self.start_ts)


class Database:
    def __init__(self, path: "str | Path" = ":memory:"):
        self.conn = sqlite3.connect(str(path))
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.close_orphans()

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()

    # --- sessions -------------------------------------------------------
    def close_orphans(self) -> None:
        """Sessions left open by a crash end at their last sample (or their start)."""
        self.conn.execute(
            """UPDATE sessions SET end_ts = COALESCE(
                   (SELECT MAX(ts) FROM vitals WHERE session_id = sessions.id), start_ts)
               WHERE end_ts IS NULL"""
        )
        self.conn.commit()

    def start_session(self, device_name: str = "", device_address: str = "",
                      ts: Optional[float] = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO sessions (start_ts, device_name, device_address) VALUES (?,?,?)",
            (ts if ts is not None else time.time(), device_name, device_address),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def end_session(self, session_id: int, ts: Optional[float] = None) -> None:
        self.conn.execute("UPDATE sessions SET end_ts = ? WHERE id = ?",
                          (ts if ts is not None else time.time(), session_id))
        self.conn.commit()

    def set_notes(self, session_id: int, notes: str) -> None:
        self.conn.execute("UPDATE sessions SET notes = ? WHERE id = ?", (notes, session_id))
        self.conn.commit()

    def delete_session(self, session_id: int) -> None:
        self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.conn.commit()

    def get_session(self, session_id: int) -> Optional[Session]:
        for s in self.list_sessions():
            if s.id == session_id:
                return s
        return None

    def list_sessions(self) -> List[Session]:
        rows = self.conn.execute(
            """SELECT s.id, s.start_ts, s.end_ts, s.device_name, s.device_address, s.notes,
                      (SELECT COUNT(*) FROM vitals v WHERE v.session_id = s.id)
               FROM sessions s ORDER BY s.start_ts DESC"""
        ).fetchall()
        return [Session(r[0], r[1], r[2], r[3] or "", r[4] or "", r[5] or "", r[6]) for r in rows]

    # --- samples --------------------------------------------------------
    def add_vitals(self, session_id: int, ts: float, v: Vitals) -> None:
        if not v.finger:
            return
        self.conn.execute(
            "INSERT INTO vitals VALUES (?,?,?,?,?,?)",
            (session_id, ts, v.spo2, v.pulse, v.resp_rate, v.pi_percent),
        )

    def add_wave(self, session_id: int, samples: Iterable[Sequence[float]]) -> None:
        self.conn.executemany(
            "INSERT INTO wave VALUES (?,?,?)", ((session_id, t, int(x)) for t, x in samples)
        )

    def commit(self) -> None:
        self.conn.commit()

    def get_vitals(self, session_id: int) -> List[tuple]:
        """Rows of (ts, spo2, pulse, resp_rate, pi_percent), oldest first."""
        return self.conn.execute(
            "SELECT ts, spo2, pulse, resp_rate, pi_percent FROM vitals "
            "WHERE session_id = ? ORDER BY ts", (session_id,)
        ).fetchall()

    def get_wave(self, session_id: int) -> List[tuple]:
        return self.conn.execute(
            "SELECT ts, value FROM wave WHERE session_id = ? ORDER BY ts", (session_id,)
        ).fetchall()
