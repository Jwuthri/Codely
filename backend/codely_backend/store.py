"""SQLite store for sessions and the per-event log.

Single DB file at $CODELY_HOME/codely.db. Two tables:

  sessions(id PK, ...)      — the session blob (json), kept current after each turn
  events(session_id, ts, kind, parent, payload)
                            — every agent/sub-agent event in order

ponytail: stdlib sqlite3, one connection per call, isolation_level=None (autocommit).
Migrate to a connection pool if it ever shows up in a profile.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from .session import Session


def _db_path() -> Path:
    home = Path(os.environ.get("CODELY_HOME", Path.home() / ".codely"))
    home.mkdir(parents=True, exist_ok=True)
    return home / "codely.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()), isolation_level=None)
    c.execute("PRAGMA journal_mode = WAL")
    c.execute(
        """CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            title TEXT,
            model TEXT,
            cwd TEXT,
            updated_at REAL,
            messages INTEGER,
            blob TEXT NOT NULL
        )"""
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            ts REAL NOT NULL,
            kind TEXT NOT NULL,
            parent TEXT,
            payload TEXT NOT NULL
        )"""
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id)")
    # FTS5 virtual table mirrors events.payload + a session_title for search.
    c.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5("
        "session_id UNINDEXED, event_id UNINDEXED, kind, text, tokenize='porter')"
    )
    return c


# --- sessions ---------------------------------------------------------------

def save(session: Session) -> None:
    if not session.messages:
        return
    blob = json.dumps(session.to_dict())
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO sessions(id,title,model,cwd,updated_at,messages,blob) VALUES (?,?,?,?,?,?,?)",
            (session.id, session.title or "(untitled)", session.model, session.cwd,
             session.updated_at, len(session.messages), blob),
        )


def load(session_id: str) -> Session | None:
    with _conn() as c:
        row = c.execute("SELECT blob FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return None
    try:
        return Session.from_dict(json.loads(row[0]))
    except (json.JSONDecodeError, KeyError):
        return None


def delete(session_id: str) -> bool:
    with _conn() as c:
        cur = c.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        c.execute("DELETE FROM events WHERE session_id = ?", (session_id,))
        c.execute("DELETE FROM events_fts WHERE session_id = ?", (session_id,))
    return cur.rowcount > 0


def list_sessions() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id,title,model,cwd,updated_at,messages FROM sessions ORDER BY updated_at DESC"
        ).fetchall()
    return [
        {"id": r[0], "title": r[1], "model": r[2], "cwd": r[3], "updated_at": r[4], "messages": r[5]}
        for r in rows
    ]


# --- events -----------------------------------------------------------------

def log_event(session_id: str, kind: str, payload: dict, parent: str | None = None) -> None:
    """Append one event. `parent` lets sub-agent events nest under a tool_use id."""
    blob = json.dumps(payload, default=str)
    text = " ".join(str(v) for v in payload.values() if isinstance(v, str)) or blob[:500]
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO events(session_id, ts, kind, parent, payload) VALUES (?,?,?,?,?)",
            (session_id, time.time(), kind, parent, blob),
        )
        c.execute("INSERT INTO events_fts(session_id, event_id, kind, text) VALUES (?,?,?,?)",
                  (session_id, cur.lastrowid, kind, text))


def search(query: str, limit: int = 50) -> list[dict]:
    """Full-text search across all sessions' event logs. Returns events with their session title."""
    if not query.strip():
        return []
    with _conn() as c:
        rows = c.execute(
            "SELECT e.session_id, e.id, e.ts, e.kind, e.payload, s.title "
            "FROM events_fts f JOIN events e ON e.id = f.event_id "
            "LEFT JOIN sessions s ON s.id = e.session_id "
            "WHERE events_fts MATCH ? ORDER BY e.ts DESC LIMIT ?",
            (query, limit),
        ).fetchall()
    return [
        {"session_id": r[0], "event_id": r[1], "ts": r[2], "kind": r[3],
         "payload": json.loads(r[4]), "session_title": r[5] or "(untitled)"}
        for r in rows
    ]


def get_events(session_id: str, limit: int = 5000) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id, ts, kind, parent, payload FROM events WHERE session_id = ? ORDER BY id LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [
        {"id": r[0], "ts": r[1], "kind": r[2], "parent": r[3], "payload": json.loads(r[4])}
        for r in rows
    ]
