"""use_skill — load a skill's full instructions on demand (progressive disclosure)."""

from __future__ import annotations

from .spec import ToolSpec


async def _use_skill(args: dict, session) -> str:
    from ..skills import get_skill

    skill = get_skill(session.cwd, args["name"])
    if skill is None:
        return f"Error: no skill named '{args['name']}'."
    header = f"# Skill: {skill['name']}\n(files for this skill live in {skill['dir']})\n\n"
    return header + skill["body"]


SPECS = [
    ToolSpec(
        name="use_skill",
        description=(
            "Load the full instructions for one of the available skills (listed in the system prompt). "
            "Call this when a task matches a skill's description, then follow the returned instructions."
        ),
        input_schema={
            "type": "object",
            "properties": {"name": {"type": "string", "description": "The skill name."}},
            "required": ["name"],
        },
        handler=_use_skill,
    ),
]
