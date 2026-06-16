"""Shell tool — always sensitive (requires approval). The preview is simply the
command so the user sees exactly what will run before allowing it."""

from __future__ import annotations

import asyncio

from .spec import ToolSpec

MAX_OUTPUT = 30_000


async def _run_bash(args: dict, session) -> str:
    command = args["command"]
    timeout = int(args.get("timeout", 120))
    proc = await asyncio.create_subprocess_shell(
        command,
        cwd=session.cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return f"Error: command timed out after {timeout}s."
    text = out.decode("utf-8", "replace")
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + f"\n... [truncated at {MAX_OUTPUT} chars]"
    return f"(exit {proc.returncode})\n{text}".rstrip()


async def _preview_bash(args: dict, session) -> dict:
    return {"kind": "command", "command": args["command"]}


SPECS = [
    ToolSpec(
        name="run_bash",
        description="Run a shell command in the working directory and return its output.",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "description": "Seconds (default 120)."},
            },
            "required": ["command"],
        },
        handler=_run_bash,
        sensitive=True,
        preview=_preview_bash,
    ),
]
