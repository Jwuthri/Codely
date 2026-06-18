"""set_tasks — the agent maintains a visible checklist of its plan as it works."""

from __future__ import annotations

from .spec import ToolSpec

VALID = {"pending", "in_progress", "done"}


async def _set_tasks(args: dict, session) -> str:
    items = args.get("tasks") or []
    tasks = []
    for i, it in enumerate(items):
        text = (it.get("text") or "").strip()
        if not text:
            continue
        status = it.get("status", "pending")
        tasks.append({"id": i, "text": text, "status": status if status in VALID else "pending"})
    session.tasks = tasks
    done = sum(1 for t in tasks if t["status"] == "done")
    return f"Task list updated: {done}/{len(tasks)} done."


SPECS = [
    ToolSpec(
        name="set_tasks",
        description=(
            "Maintain your visible task checklist for a multi-step job. Call this to lay out the plan, "
            "and call it again to mark items done / in_progress as you progress. Pass the FULL list each time. "
            "Keep exactly one item in_progress. Use for non-trivial tasks so the user can follow along."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "tasks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "done"]},
                        },
                        "required": ["text", "status"],
                    },
                }
            },
            "required": ["tasks"],
        },
        handler=_set_tasks,
    ),
]
