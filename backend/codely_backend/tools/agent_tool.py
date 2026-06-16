"""The spawn_subagent tool — delegate a focused, read-only investigation to a
nested agent that shares the session's model and working directory."""

from __future__ import annotations

from .spec import ToolSpec


async def _spawn(args: dict, session) -> str:
    from ..agent import run_subagent  # lazy import to avoid a circular dependency

    task = args["task"]
    return await run_subagent(session, task)


SPECS = [
    ToolSpec(
        name="spawn_subagent",
        description=(
            "Delegate a focused, read-only research/analysis subtask to a nested agent "
            "(it can read and list files and run safe read-only commands). Returns its findings "
            "as text. Use for exploration that would otherwise bloat the main context."
        ),
        input_schema={
            "type": "object",
            "properties": {"task": {"type": "string", "description": "The subtask to investigate."}},
            "required": ["task"],
        },
        handler=_spawn,
        sensitive=False,
    ),
]
