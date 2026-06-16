import json

import httpx

from codely_backend.mcp import MCPHttpClient


def _handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    method, mid = body.get("method"), body.get("id")
    if method == "initialize":
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "http-mock"}}},
            headers={"Mcp-Session-Id": "sess-1"},
        )
    if method == "notifications/initialized":
        return httpx.Response(202)
    if method == "tools/list":
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": "ping", "description": "ping", "inputSchema": {"type": "object"}}]}})
    if method == "tools/call":
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "pong"}]}})
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "nope"}})


async def test_http_mcp_client():
    client = MCPHttpClient("mock", "http://test/mcp")
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    try:
        await client.start()
        assert client._session_id == "sess-1"
        assert any(t["name"] == "ping" for t in client.tools)
        out = await client.call_tool("ping", {})
        assert "pong" in out
    finally:
        await client.stop()
