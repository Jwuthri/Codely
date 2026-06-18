"""Provider abstraction and the canonical wire format.

The canonical conversation format is Anthropic-shaped (content blocks):

    {"role": "user"|"assistant", "content": [block, ...]}

    block ∈
      {"type": "text", "text": str}
      {"type": "tool_use", "id": str, "name": str, "input": dict}
      {"type": "tool_result", "tool_use_id": str, "content": str}

Each Provider translates this canonical form to its own API. Providers stream
normalized events (TextDelta / ToolUse / Usage / Done) so the agent loop and the
frontend never care which vendor is behind a given model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator


@dataclass
class TextDelta:
    text: str


@dataclass
class ThinkingDelta:
    text: str


@dataclass
class ToolUse:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Done:
    stop_reason: str | None = None


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)


class Provider:
    """Base class. Subclasses implement `stream`."""

    kind: str = "base"

    def __init__(self, cfg) -> None:
        self.cfg = cfg

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict],
        system: str | None = None,
        tools: list[Tool] | None = None,
    ) -> AsyncIterator[TextDelta | ToolUse | Usage | Done]:
        raise NotImplementedError
        yield  # pragma: no cover  (makes this an async generator)
