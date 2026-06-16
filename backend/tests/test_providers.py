from codely_backend.providers.anthropic import _to_anthropic_tools
from codely_backend.providers.base import Tool
from codely_backend.providers.openai_compat import _to_openai_messages, _to_openai_tools


def test_openai_message_translation():
    msgs = [
        {"role": "user", "content": [{"type": "text", "text": "hi"}]},
        {"role": "assistant", "content": [
            {"type": "text", "text": "ok"},
            {"type": "tool_use", "id": "t1", "name": "read_file", "input": {"path": "a"}},
        ]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "data"}]},
    ]
    out = _to_openai_messages(msgs, "sys")
    assert out[0] == {"role": "system", "content": "sys"}
    assert out[1] == {"role": "user", "content": "hi"}
    assert out[2]["role"] == "assistant"
    assert out[2]["tool_calls"][0]["function"]["name"] == "read_file"
    assert out[3] == {"role": "tool", "tool_call_id": "t1", "content": "data"}


def test_openai_tool_translation():
    t = _to_openai_tools([Tool("read_file", "desc", {"type": "object"})])
    assert t[0]["type"] == "function"
    assert t[0]["function"]["name"] == "read_file"


def test_anthropic_tool_translation():
    t = _to_anthropic_tools([Tool("x", "d", {"type": "object"})])
    assert t[0]["name"] == "x"
    assert "input_schema" in t[0]
