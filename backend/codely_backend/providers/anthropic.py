"""Anthropic Messages API provider (native streaming).

The canonical format is already Anthropic-shaped, so translation is minimal.
Note: this uses an API key (BYOK). Reusing Claude Pro/Max subscription OAuth in a
third-party tool violates Anthropic's ToS, so Codely never does that.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from .base import Done, Provider, TextDelta, ThinkingDelta, Tool, ToolUse, Usage

ANTHROPIC_VERSION = "2023-06-01"


def _to_anthropic_messages(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        blocks = []
        for b in m["content"]:
            if b.get("type") == "image":
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": b["media_type"], "data": b["data"]}})
            else:
                blocks.append(b)
        out.append({"role": m["role"], "content": blocks})
    return out


def _to_anthropic_tools(tools: list[Tool] | None) -> list[dict] | None:
    if not tools:
        return None
    return [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in tools
    ]


class AnthropicProvider(Provider):
    kind = "anthropic"

    async def stream(
        self, *, model, messages, system=None, tools=None
    ) -> AsyncIterator[TextDelta | ToolUse | Usage | Done]:
        headers = {
            "content-type": "application/json",
            "anthropic-version": ANTHROPIC_VERSION,
            **self.cfg.extra_headers,
        }
        if self.cfg.api_key:
            headers["x-api-key"] = self.cfg.api_key

        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": 8192,
            "stream": True,
            "messages": _to_anthropic_messages(messages),
        }
        if system:
            payload["system"] = system
        a_tools = _to_anthropic_tools(tools)
        if a_tools:
            payload["tools"] = a_tools

        # Per-content-block accumulation for streamed tool_use input JSON.
        block_acc: dict[int, dict] = {}
        stop_reason: str | None = None

        url = f"{self.cfg.base_url.rstrip('/')}/v1/messages"
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "replace")
                    raise RuntimeError(f"anthropic HTTP {resp.status_code}: {body[:500]}")

                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue

                    etype = event.get("type")
                    if etype == "message_start":
                        usage = event.get("message", {}).get("usage", {})
                        if usage:
                            yield Usage(input_tokens=usage.get("input_tokens", 0))
                    elif etype == "content_block_start":
                        block = event.get("content_block", {})
                        if block.get("type") == "tool_use":
                            block_acc[event["index"]] = {
                                "id": block.get("id"),
                                "name": block.get("name"),
                                "json": "",
                            }
                    elif etype == "content_block_delta":
                        delta = event.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield TextDelta(delta.get("text", ""))
                        elif delta.get("type") == "thinking_delta":
                            yield ThinkingDelta(delta.get("thinking", ""))
                        elif delta.get("type") == "input_json_delta":
                            slot = block_acc.get(event["index"])
                            if slot is not None:
                                slot["json"] += delta.get("partial_json", "")
                    elif etype == "content_block_stop":
                        slot = block_acc.pop(event["index"], None)
                        if slot and slot["name"]:
                            try:
                                args = json.loads(slot["json"]) if slot["json"] else {}
                            except json.JSONDecodeError:
                                args = {}
                            yield ToolUse(id=slot["id"], name=slot["name"], input=args)
                    elif etype == "message_delta":
                        stop_reason = event.get("delta", {}).get("stop_reason", stop_reason)
                        if usage := event.get("usage"):
                            yield Usage(output_tokens=usage.get("output_tokens", 0))
                    elif etype == "message_stop":
                        break

        yield Done(stop_reason=stop_reason)
