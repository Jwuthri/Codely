"""Tool gating: deny rules + PreToolUse hooks.

.codely/permissions.json:  {"deny": ["run_bash:rm -rf", "web_fetch"]}
    - a bare tool name blocks that tool entirely
    - "run_bash:SUBSTR" blocks run_bash when SUBSTR is in the command

.codely/hooks.json:  {"PreToolUse": [{"command": "./check.sh"}]}
    - each command receives {"tool":..., "input":...} JSON on stdin
    - exit code 2 blocks the tool (stderr becomes the reason); other codes allow
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path


def _load(cwd: str, name: str) -> dict:
    p = Path(cwd) / ".codely" / name
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def check_denied(cwd: str, tool: str, args: dict) -> str | None:
    for rule in _load(cwd, "permissions.json").get("deny", []):
        if rule == tool:
            return f"denied by rule '{rule}'"
        if ":" in rule:
            t, substr = rule.split(":", 1)
            if t == tool and substr in json.dumps(args):
                return f"denied by rule '{rule}'"
    return None


async def run_pre_hooks(cwd: str, tool: str, args: dict) -> str | None:
    payload = json.dumps({"tool": tool, "input": args}).encode()
    for hook in _load(cwd, "hooks.json").get("PreToolUse", []):
        command = hook.get("command")
        if not command:
            continue
        try:
            proc = await asyncio.create_subprocess_shell(
                command, cwd=cwd,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            _, err = await asyncio.wait_for(proc.communicate(payload), timeout=30)
        except (asyncio.TimeoutError, OSError):
            continue
        if proc.returncode == 2:  # contrary to Unix convention: 2 blocks (matches Claude Code)
            return err.decode("utf-8", "replace").strip() or "blocked by PreToolUse hook"
    return None


async def gate(cwd: str, tool: str, args: dict) -> str | None:
    """Return a block reason, or None to allow."""
    return check_denied(cwd, tool, args) or await run_pre_hooks(cwd, tool, args)
