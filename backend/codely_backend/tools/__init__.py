"""Tool registry — built-in tools plus anything registered at runtime (MCP)."""

from __future__ import annotations

from ..providers.base import Tool
from . import agent_tool, fs, shell, skill_tool, task_tool, web
from .spec import ToolSpec


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._specs[spec.name] = spec

    def register_many(self, specs: list[ToolSpec]) -> None:
        for s in specs:
            self.register(s)

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    @property
    def by_name(self) -> dict[str, ToolSpec]:
        return self._specs

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def provider_tools(self) -> list[Tool]:
        return [Tool(name=s.name, description=s.description, input_schema=s.input_schema) for s in self._specs.values()]

    def subset(self, names: set[str]) -> "ToolRegistry":
        r = ToolRegistry()
        r.register_many([s for s in self._specs.values() if s.name in names])
        return r


REGISTRY = ToolRegistry()
REGISTRY.register_many([*fs.SPECS, *shell.SPECS, *agent_tool.SPECS, *web.SPECS, *skill_tool.SPECS, *task_tool.SPECS])

# Read-only tools a sub-agent is allowed to use.
READONLY_TOOLS = {"read_file", "list_files", "grep", "glob", "web_fetch", "use_skill"}

__all__ = ["ToolRegistry", "REGISTRY", "READONLY_TOOLS", "ToolSpec", "Tool"]
