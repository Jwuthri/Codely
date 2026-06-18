"""Plugin bundles — install skills + commands + agents + MCP servers in one shot.

A plugin is a directory (or git repo) with a manifest and the usual folders:

    codely-plugin.json   {"name": "...", "description": "...", "mcpServers": {...}}
    skills/<name>/SKILL.md   (or skills/<name>.md)
    commands/<name>.md
    agents/<name>.md

Installing copies those into the target repo's .codely/, namespaced by plugin
(skills/<plugin>__<name>) so two plugins can't clobber each other, and merges any
mcpServers into .codely/mcp.json. Everything a plugin adds is plain files, so it's
fully inspectable and removable.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
from pathlib import Path


def _read_manifest(root: Path) -> dict:
    f = root / "codely-plugin.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


async def _clone(source: str) -> Path:
    """Return a local path for `source` (a local dir or a git URL → temp clone)."""
    p = Path(source).expanduser()
    if p.is_dir():
        return p
    dest = Path(tempfile.mkdtemp(prefix="codely_plugin_"))
    proc = await asyncio.create_subprocess_exec(
        "git", "clone", "--depth", "1", source, str(dest),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(err.decode("utf-8", "replace")[:300] or "git clone failed")
    return dest


def _installed_path(cwd: str) -> Path:
    p = Path(cwd) / ".codely" / "plugins.json"
    return p


def _record(cwd: str, name: str, manifest: dict, files: list[str]) -> None:
    path = _installed_path(cwd)
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
    data[name] = {"description": manifest.get("description", ""), "source": manifest.get("_source", ""), "files": files}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def list_installed(cwd: str) -> dict:
    path = _installed_path(cwd)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


async def install(cwd: str, source: str) -> dict:
    root = await _clone(source)
    try:
        manifest = _read_manifest(root)
        name = manifest.get("name") or Path(source).stem.replace(".git", "")
        manifest["_source"] = source
        dest = Path(cwd) / ".codely"
        copied: list[str] = []

        # commands + agents: flat .md files, namespaced <plugin>__<name>.md
        for kind in ("commands", "agents"):
            src = root / kind
            if src.is_dir():
                (dest / kind).mkdir(parents=True, exist_ok=True)
                for f in src.glob("*.md"):
                    rel = f"{kind}/{name}__{f.name}"
                    shutil.copy2(f, dest / rel)
                    copied.append(rel)

        # skills: a folder per skill (or single file), namespaced
        src = root / "skills"
        if src.is_dir():
            (dest / "skills").mkdir(parents=True, exist_ok=True)
            for entry in src.iterdir():
                if entry.is_dir() and (entry / "SKILL.md").is_file():
                    target = dest / "skills" / f"{name}__{entry.name}"
                    if target.exists():
                        shutil.rmtree(target)
                    shutil.copytree(entry, target)
                    copied.append(f"skills/{name}__{entry.name}/")
                elif entry.is_file() and entry.suffix == ".md":
                    rel = f"skills/{name}__{entry.stem}.md"
                    shutil.copy2(entry, dest / rel)
                    copied.append(rel)

        # mcp servers: merge into .codely/mcp.json
        servers = manifest.get("mcpServers") or {}
        if servers:
            mcp_path = dest / "mcp.json"
            cfg = {}
            if mcp_path.is_file():
                try:
                    cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    cfg = {}
            cfg.setdefault("mcpServers", {})
            for sname, sconf in servers.items():
                cfg["mcpServers"][f"{name}__{sname}"] = sconf
            mcp_path.parent.mkdir(parents=True, exist_ok=True)
            mcp_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            copied.append("mcp.json")

        _record(cwd, name, manifest, copied)
        return {"ok": True, "name": name, "files": copied, "mcp": bool(servers)}
    finally:
        # clean up temp clone (but not a user's local dir)
        if str(root).startswith(tempfile.gettempdir()):
            shutil.rmtree(root, ignore_errors=True)


def uninstall(cwd: str, name: str) -> dict:
    installed = list_installed(cwd)
    entry = installed.get(name)
    if not entry:
        return {"ok": False, "error": "not installed"}
    base = Path(cwd) / ".codely"
    for rel in entry.get("files", []):
        target = base / rel.rstrip("/")
        if rel == "mcp.json":
            continue  # leave shared mcp.json; user can prune in the MCP tab
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink()
    del installed[name]
    _installed_path(cwd).write_text(json.dumps(installed, indent=2), encoding="utf-8")
    return {"ok": True}
