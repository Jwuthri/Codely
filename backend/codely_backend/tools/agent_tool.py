"""The spawn_subagent tool — delegate a focused, read-only investigation to a
nested agent that shares the session's model and working directory."""

from __future__ import annotations

from .spec import ToolSpec


async def _spawn(args: dict, session) -> str:
    from ..agent import run_subagent  # lazy import to avoid a circular dependency

    # ponytail: tool_use id isn't threaded down; spawn_subagent calls are the parents.
    parent = f"spawn:{args.get('agent', 'default')}"
    return await run_subagent(session, args["task"], args.get("agent"), parent=parent)


SPECS = [
    ToolSpec(
        name="spawn_subagent",
        description=(
            "Delegate a focused subtask to a nested agent (runs on a fast/cheap model by default). "
            "Pass 'agent' to use a custom agent defined in .codely/agents (its own model, prompt, and tools). "
            "Returns the sub-agent's findings as text. Use for exploration that would otherwise bloat context."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "The subtask to perform."},
                "agent": {"type": "string", "description": "Optional name of a custom agent."},
            },
            "required": ["task"],
        },
        handler=_spawn,
        sensitive=False,
    ),
]
