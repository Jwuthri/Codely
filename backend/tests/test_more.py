from codely_backend.commands import load_commands
from codely_backend.providers.anthropic import _to_anthropic_messages
from codely_backend.providers.openai_compat import _to_openai_messages
from codely_backend.tools.web import _strip_html


def test_strip_html():
    out = _strip_html("<html><style>x{}</style><body><h1>Hi</h1><script>bad()</script><p>there</p></body></html>")
    assert "Hi" in out and "there" in out
    assert "bad()" not in out and "<" not in out


def test_load_commands(tmp_path):
    d = tmp_path / ".codely" / "commands"
    d.mkdir(parents=True)
    (d / "deploy.md").write_text("Deploy the app to staging.\nmore detail")
    cmds = load_commands(str(tmp_path))
    assert any(c["name"] == "deploy" for c in cmds)
    c = next(c for c in cmds if c["name"] == "deploy")
    assert "Deploy the app" in c["body"] and c["desc"]


def test_openai_image_translation():
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": "what is this"},
        {"type": "image", "media_type": "image/png", "data": "AAAA"},
    ]}]
    out = _to_openai_messages(msgs, None)
    content = out[0]["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "what is this"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == "data:image/png;base64,AAAA"


def test_anthropic_image_translation():
    msgs = [{"role": "user", "content": [{"type": "image", "media_type": "image/jpeg", "data": "ZZZ"}]}]
    out = _to_anthropic_messages(msgs)
    block = out[0]["content"][0]
    assert block["type"] == "image"
    assert block["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "ZZZ"}
