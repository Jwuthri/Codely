"""OpenAI-compatible provider — covers OpenAI, OpenRouter, DeepSeek, Ollama, and
any server speaking the /chat/completions wire format."""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from .base import Done, Provider, TextDelta, ThinkingDelta, Tool, ToolUse, Usage


def _to_openai_messages(messages: list[dict], system: str | None) -> list[dict]:
    out: list[dict] = []
    if system:
        out.append({"role": "system", "content": system})
    for msg in messages:
        role = msg["role"]
        blocks = msg["content"]
        if isinstance(blocks, str):
            out.append({"role": role, "content": blocks})
            continue

        if role == "user":
            # Split into plain text, images, and any tool_result blocks (→ role: tool).
            text_parts = [b["text"] for b in blocks if b["type"] == "text"]
            images = [b for b in blocks if b["type"] == "image"]
            tool_results = [b for b in blocks if b["type"] == "tool_result"]
            if images:
                content: list[dict] = []
                if text_parts:
                    content.append({"type": "text", "text": "\n".join(text_parts)})
                for im in images:
                    content.append({"type": "image_url", "image_url": {"url": f"data:{im['media_type']};base64,{im['data']}"}})
                out.append({"role": "user", "content": content})
            elif text_parts:
                out.append({"role": "user", "content": "\n".join(text_parts)})
            for tr in tool_results:
                out.append(
                    {"role": "tool", "tool_call_id": tr["tool_use_id"], "content": tr["content"]}
                )
        elif role == "assistant":
            text = "".join(b["text"] for b in blocks if b["type"] == "text")
            tool_calls = [
                {
                    "id": b["id"],
                    "type": "function",
                    "function": {"name": b["name"], "arguments": json.dumps(b["input"])},
                }
                for b in blocks
                if b["type"] == "tool_use"
            ]
            entry: dict[str, Any] = {"role": "assistant", "content": text or None}
            if tool_calls:
                entry["tool_calls"] = tool_calls
            out.append(entry)
    return out


def _to_openai_tools(tools: list[Tool] | None) -> list[dict] | None:
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
        }
        for t in tools
    ]


class OpenAICompatProvider(Provider):
    kind = "openai"

    async def stream(
        self, *, model, messages, system=None, tools=None
    ) -> AsyncIterator[TextDelta | ToolUse | Usage | Done]:
        headers = {"Content-Type": "application/json", **self.cfg.extra_headers}
        if self.cfg.api_key:
            headers["Authorization"] = f"Bearer {self.cfg.api_key}"

        payload: dict[str, Any] = {
            "model": model,
            "messages": _to_openai_messages(messages, system),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        oa_tools = _to_openai_tools(tools)
        if oa_tools:
            payload["tools"] = oa_tools

        # Accumulate streamed tool-call fragments keyed by their stream index.
        tool_acc: dict[int, dict] = {}
        stop_reason: str | None = None

        url = f"{self.cfg.base_url.rstrip('/')}/chat/completions"
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "replace")
                    raise RuntimeError(f"{self.cfg.name} HTTP {resp.status_code}: {body[:500]}")

                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    if usage := chunk.get("usage"):
                        yield Usage(
                            input_tokens=usage.get("prompt_tokens", 0),
                            output_tokens=usage.get("completion_tokens", 0),
                        )

                    for choice in chunk.get("choices", []):
                        delta = choice.get("delta", {})
                        if (rt := delta.get("reasoning_content") or delta.get("reasoning")):
                            yield ThinkingDelta(rt)
                        if (text := delta.get("content")):
                            yield TextDelta(text)
                        for tc in delta.get("tool_calls", []):
                            idx = tc.get("index", 0)
                            slot = tool_acc.setdefault(idx, {"id": None, "name": "", "args": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function", {})
                            if fn.get("name"):
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["args"] += fn["arguments"]
                        if choice.get("finish_reason"):
                            stop_reason = choice["finish_reason"]

        for slot in tool_acc.values():
            if not slot["name"]:
                continue
            try:
                args = json.loads(slot["args"]) if slot["args"] else {}
            except json.JSONDecodeError:
                args = {}
            yield ToolUse(id=slot["id"] or f"call_{slot['name']}", name=slot["name"], input=args)

        yield Done(stop_reason=stop_reason)
