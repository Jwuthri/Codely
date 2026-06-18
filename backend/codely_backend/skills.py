"""Agent Skills — progressive-disclosure instructions, à la Claude Code.

A skill lives at .codely/skills/<name>/SKILL.md (or .codely/skills/<name>.md).
Frontmatter declares `name` + `description`; the model sees only those, and pulls
the full body in via the `use_skill` tool when a task matches the description.

    ---
    name: changelog
    description: How to update the changelog. Use when adding a release entry.
    ---
    1. Open CHANGELOG.md
    2. Add a `## <version>` section at the top
    ...
"""

from __future__ import annotations

from pathlib import Path

from .agents import _parse_frontmatter


def load_skills(cwd: str) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for base in (Path(cwd) / ".codely" / "skills", Path.home() / ".codely" / "skills"):
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                f, default = entry / "SKILL.md", entry.name
            elif entry.is_file() and entry.suffix == ".md":
                f, default = entry, entry.stem
            else:
                continue
            try:
                fm, body = _parse_frontmatter(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            name = fm.get("name", default)
            if name in seen:
                continue
            seen.add(name)
            out.append({
                "name": name,
                "description": fm.get("description", ""),
                "body": body.strip(),
                "dir": str(f.parent),
            })
    return out


def get_skill(cwd: str, name: str) -> dict | None:
    return next((s for s in load_skills(cwd) if s["name"] == name), None)
