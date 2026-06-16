import os
import sys

from codely_backend.mcp import MCPStdioClient

SERVER = os.path.join(os.path.dirname(__file__), "mock_mcp_server.py")


async def test_mcp_initialize_and_call():
    client = MCPStdioClient("mock", sys.executable, [SERVER])
    try:
        await client.start()
        assert any(t["name"] == "echo" for t in client.tools)
        result = await client.call_tool("echo", {"text": "hi"})
        assert "echo: hi" in result
    finally:
        await client.stop()
