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
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"Error: {e}"
    lines = text.splitlines()
    offset = max(1, int(args.get("offset", 1) or 1))
    limit = args.get("limit")
    end = len(lines) if limit is None else min(len(lines), offset - 1 + int(limit))
    out_lines = [f"{offset + i:>6}\t{line}" for i, line in enumerate(lines[offset - 1:end])]
    out = "\n".join(out_lines)
    if len(out) > MAX_READ:
        out = out[:MAX_READ] + f"\n... [truncated at {MAX_READ} chars]"
    if end < len(lines):
        out += f"\n... ({len(lines) - end} more lines; use offset/limit to read them)"
    return out or "(empty)"


async def _list_files(args: dict, session) -> str:
    root = str(_resolve(session, args.get("path", ".")))
    recursive = bool(args.get("recursive", False))
    hidden = bool(args.get("hidden", False))

    if recursive:
        files = _walk(root)
        listing = "\n".join(files[:2000])
        extra = "" if len(files) <= 2000 else f"\n... ({len(files)} files total)"
        return listing + extra or "(empty)"

    try:
        entries = sorted(os.listdir(root))
    except OSError as e:
        return f"Error: {e}"
    out: list[str] = []
    for name in entries:
        if not hidden and name.startswith("."):
            continue
        if name in _SKIP:
            continue
        out.append(name + "/" if os.path.isdir(os.path.join(root, name)) else name)
    return "\n".join(out) if out else "(empty)"


async def _grep(args: dict, session) -> str:
    import fnmatch
    import re

    root = str(_resolve(session, args.get("path", ".")))
    pattern = args["pattern"]
    case_insensitive = bool(args.get("case_insensitive", False))
    context = max(0, int(args.get("context", 0) or 0))
    file_glob = args.get("glob") or ""
    output_mode = args.get("output_mode", "content")  # content | files_with_matches
    limit = int(args.get("limit", 200) or 200)
    multiline = bool(args.get("multiline", False))

    flags = (re.IGNORECASE if case_insensitive else 0) | (re.MULTILINE | re.DOTALL if multiline else 0)
    try:
        rx = re.compile(pattern, flags)
    except re.error as e:
        return f"Error: bad regex: {e}"

    files = _walk(root)
    if file_glob:
        files = [f for f in files if fnmatch.fnmatch(f, file_glob)]

    out: list[str] = []
    files_hit: list[str] = []
    for rel in files:
        try:
            text = open(os.path.join(root, rel), encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if output_mode == "files_with_matches":
            if rx.search(text):
                files_hit.append(rel)
                if len(files_hit) >= limit:
                    break
            continue

        if multiline:
            for m in rx.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                snippet = (m.group(0) or "").splitlines()[0][:300]
                out.append(f"{rel}:{line_no}:{snippet}")
                if len(out) >= limit:
                    break
        else:
            lines = text.splitlines()
            hits = [i for i, line in enumerate(lines) if rx.search(line)]
            if not hits:
                continue
            shown: set[int] = set()
            for li in hits:
                shown.update(range(max(0, li - context), min(len(lines), li + context + 1)))
            for ci in sorted(shown):
                sep = ":" if ci in hits else "-"
                out.append(f"{rel}{sep}{ci+1}{sep}{lines[ci][:300]}")
                if len(out) >= limit:
                    break
        if len(out) >= limit:
            break

    if output_mode == "files_with_matches":
        return "\n".join(files_hit) if files_hit else "(no matches)"
    return "\n".join(out) if out else "(no matches)"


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
        description=(
            "Read a UTF-8 text file. Returns lines prefixed with 1-indexed line numbers "
            "(`     1\\tfoo`). Use offset/limit to read a slice of a large file."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path."},
                "offset": {"type": "integer", "description": "1-indexed first line to show (default 1)."},
                "limit": {"type": "integer", "description": "Max number of lines to return."},
            },
            "required": ["path"],
        },
        handler=_read_file,
    ),
    ToolSpec(
        name="list_files",
        description=(
            "List directory entries (non-recursive by default, like `ls`). Set recursive=true "
            "for a full gitignore-aware repo walk. Hidden dotfiles are skipped unless hidden=true."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory (default repo root)."},
                "recursive": {"type": "boolean", "description": "Walk the whole tree."},
                "hidden": {"type": "boolean", "description": "Include dotfiles."},
            },
        },
        handler=_list_files,
    ),
    ToolSpec(
        name="grep",
        description=(
            "Search file contents with a regular expression (gitignore-aware). Supports case-insensitive "
            "search, N lines of context, file globs, and a files-only output mode. "
            "Output for content mode is `path:line:text` for matches and `path-line-text` for context lines."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Regular expression."},
                "path": {"type": "string", "description": "Directory to search (default repo root)."},
                "case_insensitive": {"type": "boolean", "description": "Match case-insensitively."},
                "context": {"type": "integer", "description": "Lines of context around each match."},
                "glob": {"type": "string", "description": "Only search files matching this glob (e.g. '*.py')."},
                "output_mode": {"type": "string", "enum": ["content", "files_with_matches"], "description": "Output style."},
                "multiline": {"type": "boolean", "description": "Treat pattern as multiline (re.DOTALL | re.MULTILINE)."},
                "limit": {"type": "integer", "description": "Max results (default 200)."},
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
