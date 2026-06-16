"""Minimal MCP (Model Context Protocol) client.

Speaks newline-delimited JSON-RPC 2.0 over a stdio subprocess — the common MCP
transport. Discovered tools are registered into Codely's tool registry namespaced
as ``mcp__<server>__<tool>`` and are treated as sensitive (require approval).

Configure servers in ./.codely/mcp.json or ~/.codely/mcp.json:

    {"mcpServers": {"files": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "."]}}}
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from .tools.spec import ToolSpec

PROTOCOL_VERSION = "2024-11-05"


class MCPStdioClient:
    def __init__(self, name: str, command: str, args: list[str], env: dict | None = None) -> None:
        self.name = name
        self.command = command
        self.args = args
        self.env = env or {}
        self.proc: asyncio.subprocess.Process | None = None
        self.tools: list[dict] = []
        self._pending: dict[int, asyncio.Future] = {}
        self._id = 0
        self._reader: asyncio.Task | None = None

    async def start(self, timeout: float = 20.0) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            self.command,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={**os.environ, **self.env},
        )
        self._reader = asyncio.create_task(self._read_loop())
        await self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "codely", "version": "0.1.0"},
            },
            timeout=timeout,
        )
        await self._notify("notifications/initialized", {})
        result = await self._request("tools/list", {}, timeout=timeout)
        self.tools = result.get("tools", []) if result else []

    async def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            mid = msg.get("id")
            if mid is not None and mid in self._pending:
                fut = self._pending.pop(mid)
                if not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(str(msg["error"])))
                    else:
                        fut.set_result(msg.get("result"))

    async def _request(self, method: str, params: dict, timeout: float = 30.0):
        assert self.proc and self.proc.stdin
        self._id += 1
        mid = self._id
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        payload = {"jsonrpc": "2.0", "id": mid, "method": method, "params": params}
        self.proc.stdin.write((json.dumps(payload) + "\n").encode())
        await self.proc.stdin.drain()
        return await asyncio.wait_for(fut, timeout=timeout)

    async def _notify(self, method: str, params: dict) -> None:
        assert self.proc and self.proc.stdin
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        self.proc.stdin.write((json.dumps(payload) + "\n").encode())
        await self.proc.stdin.drain()

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        result = await self._request("tools/call", {"name": tool_name, "arguments": arguments})
        parts = []
        for block in (result or {}).get("content", []):
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            else:
                parts.append(json.dumps(block))
        text = "\n".join(parts) or "(no output)"
        return ("Error: " + text) if (result or {}).get("isError") else text

    async def stop(self) -> None:
        if self._reader:
            self._reader.cancel()
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.terminate()
                await asyncio.wait_for(self.proc.wait(), timeout=5)
            except (asyncio.TimeoutError, ProcessLookupError):
                self.proc.kill()


def _load_config() -> dict:
    for path in (Path.cwd() / ".codely" / "mcp.json", Path.home() / ".codely" / "mcp.json"):
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
    return {}


async def _preview(args: dict, session) -> dict:
    return {"kind": "command", "command": json.dumps(args)}


def _make_handler(client: MCPStdioClient, tool_name: str):
    async def handler(args: dict, session) -> str:
        try:
            return await client.call_tool(tool_name, args)
        except Exception as e:  # pragma: no cover
            return f"Error: {e}"

    return handler


class MCPManager:
    """Starts configured MCP servers and registers their tools."""

    def __init__(self) -> None:
        self.clients: list[MCPStdioClient] = []

    async def start_all(self, registry) -> list[str]:
        cfg = _load_config()
        registered: list[str] = []
        for name, spec in cfg.get("mcpServers", {}).items():
            if "command" not in spec:
                continue  # only stdio servers supported here
            client = MCPStdioClient(
                name=name,
                command=spec["command"],
                args=spec.get("args", []),
                env=spec.get("env", {}),
            )
            try:
                await client.start()
            except Exception:
                continue
            self.clients.append(client)
            for tool in client.tools:
                tname = f"mcp__{name}__{tool['name']}"
                registry.register(
                    ToolSpec(
                        name=tname,
                        description=tool.get("description", f"MCP tool {tool['name']} from {name}"),
                        input_schema=tool.get("inputSchema", {"type": "object"}),
                        handler=_make_handler(client, tool["name"]),
                        sensitive=True,
                        preview=_preview,
                    )
                )
                registered.append(tname)
        return registered

    async def stop_all(self) -> None:
        for c in self.clients:
            await c.stop()
        self.clients.clear()
