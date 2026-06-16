from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict, Any], Awaitable[str]]
    sensitive: bool = False  # requires user permission before running
    preview: Optional[Callable[[dict, Any], Awaitable[dict]]] = None
