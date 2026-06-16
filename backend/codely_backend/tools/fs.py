"""Filesystem tools. Write/edit are 'sensitive' and produce a diff preview that
the frontend shows in the approval prompt.

Hot paths (repo walk, diff) call into the Rust `codely_core` extension when it's
available, and fall back to pure Python otherwise so the backend still boots.
"""

from __future__ import annotations

import difflib
import os
from pathlib import Path

from .spec import ToolSpec

try:  # Rust core (built via maturin); optional so the server still runs without it.
    import codely_core
except Exception:  # pragma: no cover
    codely_core = None

MAX_READ = 200_000
_SKIP = {".git", "node_modules", "target", ".venv", "venv", "dist", "build", ".codely"}


def _resolve(session, path: str) -> Path:
    return (Path(session.cwd) / path).resolve()


def _diff(old: str, new: str, path: str) -> str:
    if codely_core is not None:
        return codely_core.unified_diff(old, new, path, 3)
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=f"a/{path}", tofile=f"b/{path}",
        )
    )


def _walk(root: str, limit: int = 4000) -> list[str]:
    if codely_core is not None:
        return codely_core.walk_repo(root, limit)
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP]
        for f in filenames:
            rel = os.path.relpath(os.path.join(dirpath, f), root)
            out.append(rel.replace("\\", "/"))
            if len(out) >= limit:
                return sorted(out)
    return sorted(out)


# --- handlers -------------------------------------------------------------

async def _read_file(args: dict, session) -> str:
    p = _resolve(session, args["path"])
    if not p.is_file():
        return f"Error: no such file: {args['path']}"
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_READ:
        text = text[:MAX_READ] + f"\n... [truncated at {MAX_READ} chars]"
    return text


async def _list_files(args: dict, session) -> str:
    root = str(_resolve(session, args.get("path", ".")))
    files = _walk(root)
    listing = "\n".join(files[:2000])
    extra = "" if len(files) <= 2000 else f"\n... ({len(files)} files total)"
    return listing + extra or "(empty)"


async def _grep(args: dict, session) -> str:
    root = str(_resolve(session, args.get("path", ".")))
    pattern = args["pattern"]
    if codely_core is not None:
        try:
            hits = codely_core.grep_files(root, pattern, 200)
        except ValueError as e:
            return f"Error: {e}"
    else:
        import re

        try:
            rx = re.compile(pattern)
        except re.error as e:
            return f"Error: bad regex: {e}"
        hits = []
        for rel in _walk(root):
            try:
                text = open(os.path.join(root, rel), encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{rel}:{i}:{line[:300]}")
            if len(hits) >= 200:
                break
        hits = hits[:200]
    return "\n".join(hits) if hits else "(no matches)"


async def _glob(args: dict, session) -> str:
    root = str(_resolve(session, args.get("path", ".")))
    pattern = args["pattern"]
    if codely_core is not None:
        try:
            files = codely_core.glob_files(root, pattern, 1000)
        except ValueError as e:
            return f"Error: {e}"
    else:
        import fnmatch

        files = [rel for rel in _walk(root) if fnmatch.fnmatch(rel, pattern)]
    return "\n".join(files) if files else "(no matches)"


async def _write_file(args: dict, session) -> str:
    p = _resolve(session, args["path"])
    p.parent.mkdir(parents=True, exist_ok=True)
    existed = p.is_file()
    old = p.read_text(encoding="utf-8", errors="replace") if existed else ""
    new = args["content"]
    session.backup_file(str(p), old if existed else None)
    p.write_text(new, encoding="utf-8")
    added = new.count("\n") - old.count("\n")
    return f"Wrote {args['path']} ({len(new)} bytes, {added:+d} lines)."


async def _preview_write(args: dict, session) -> dict:
    p = _resolve(session, args["path"])
    old = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    return {"kind": "diff", "path": args["path"], "diff": _diff(old, args["content"], args["path"])}


async def _edit_file(args: dict, session) -> str:
    p = _resolve(session, args["path"])
    if not p.is_file():
        return f"Error: no such file: {args['path']}"
    text = p.read_text(encoding="utf-8", errors="replace")
    old_s, new_s = args["old_string"], args["new_string"]
    count = text.count(old_s)
    if count == 0:
        return "Error: old_string not found."
    if count > 1:
        return f"Error: old_string is not unique ({count} matches). Add more context."
    session.backup_file(str(p), text)
    p.write_text(text.replace(old_s, new_s, 1), encoding="utf-8")
    return f"Edited {args['path']}."


async def _preview_edit(args: dict, session) -> dict:
    p = _resolve(session, args["path"])
    old = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    new = old.replace(args["old_string"], args["new_string"], 1)
    return {"kind": "diff", "path": args["path"], "diff": _diff(old, new, args["path"])}


SPECS = [
    ToolSpec(
        name="read_file",
        description="Read a UTF-8 text file relative to the working directory.",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "File path."}},
            "required": ["path"],
        },
        handler=_read_file,
    ),
    ToolSpec(
        name="list_files",
        description="List files in the repo (gitignore-aware), optionally under a subdirectory.",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Directory (default repo root)."}},
        },
        handler=_list_files,
    ),
    ToolSpec(
        name="grep",
        description="Search file contents with a regular expression (gitignore-aware). Returns path:line:text matches.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Regular expression."},
                "path": {"type": "string", "description": "Directory to search (default repo root)."},
            },
            "required": ["pattern"],
        },
        handler=_grep,
    ),
    ToolSpec(
        name="glob",
        description="Find files whose path matches a glob (e.g. '**/*.py', 'src/**/test_*.ts').",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Glob pattern."},
                "path": {"type": "string", "description": "Directory to search (default repo root)."},
            },
            "required": ["pattern"],
        },
        handler=_glob,
    ),
    ToolSpec(
        name="write_file",
        description="Create or overwrite a file with the given content.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        handler=_write_file,
        sensitive=True,
        preview=_preview_write,
    ),
    ToolSpec(
        name="edit_file",
        description="Replace a unique snippet (old_string) in a file with new_string.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
            },
            "required": ["path", "old_string", "new_string"],
        },
        handler=_edit_file,
        sensitive=True,
        preview=_preview_edit,
    ),
]
