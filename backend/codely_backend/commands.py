"""Custom slash-commands: Markdown prompt templates in .codely/commands/*.md.

The file name becomes the command (deploy.md -> /deploy). The frontend lists
them in the palette and submits the body (with $ARGUMENTS substituted) as a turn.
"""

from __future__ import annotations

from pathlib import Path


def load_commands(cwd: str) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for base in (Path(cwd) / ".codely" / "commands", Path.home() / ".codely" / "commands"):
        if not base.is_dir():
            continue
        for p in sorted(base.glob("*.md")):
            if p.stem in seen:
                continue
            try:
                body = p.read_text(encoding="utf-8", errors="replace")[:8_000]
            except OSError:
                continue
            seen.add(p.stem)
            first = body.strip().splitlines()[0] if body.strip() else ""
            out.append({"name": p.stem, "body": body, "desc": first[:80]})
    return out
