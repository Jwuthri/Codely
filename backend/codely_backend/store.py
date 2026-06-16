"""Session persistence to ~/.codely/sessions/<id>.json (override dir via CODELY_HOME)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .session import Session


def _dir() -> Path:
    home = Path(os.environ.get("CODELY_HOME", Path.home() / ".codely"))
    d = home / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(session: Session) -> None:
    if not session.messages:
        return  # don't persist empty sessions
    path = _dir() / f"{session.id}.json"
    path.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")


def load(session_id: str) -> Session | None:
    path = _dir() / f"{session_id}.json"
    if not path.is_file():
        return None
    try:
        return Session.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, KeyError):
        return None


def delete(session_id: str) -> bool:
    path = _dir() / f"{session_id}.json"
    if path.is_file():
        path.unlink()
        return True
    return False


def list_sessions() -> list[dict]:
    out: list[dict] = []
    for path in _dir().glob("*.json"):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        out.append(
            {
                "id": d.get("id"),
                "title": d.get("title") or "(untitled)",
                "model": d.get("model"),
                "cwd": d.get("cwd"),
                "updated_at": d.get("updated_at", 0),
                "messages": len(d.get("messages", [])),
            }
        )
    out.sort(key=lambda s: s["updated_at"], reverse=True)
    return out
