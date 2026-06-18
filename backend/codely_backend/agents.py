"""Custom sub-agents defined in .codely/agents/*.md.

Frontmatter (simple key: value) + a Markdown body that becomes the system prompt:

    ---
    name: reviewer
    description: Critically reviews a diff for bugs
    model: claude-opus-4-8
    tools: read_file, grep, glob
    ---
    You are a meticulous code reviewer. ...
"""

from __future__ import annotations

from pathlib import Path


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    fm: dict = {}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    fm[k.strip()] = v.strip()
            body = text[end + 4 :].lstrip("\n")
    return fm, body


def load_agents(cwd: str) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for base in (Path(cwd) / ".codely" / "agents", Path.home() / ".codely" / "agents"):
        if not base.is_dir():
            continue
        for p in sorted(base.glob("*.md")):
            try:
                fm, body = _parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            name = fm.get("name", p.stem)
            if name in seen:
                continue
            seen.add(name)
            tools = [t.strip() for t in fm.get("tools", "").split(",") if t.strip()]
            out.append({
                "name": name,
                "description": fm.get("description", ""),
                "model": fm.get("model") or "",
                "tools": tools,
                "prompt": body.strip(),
            })
    return out
