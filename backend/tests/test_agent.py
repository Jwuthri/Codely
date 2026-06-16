import codely_backend.agent as agent_mod
from codely_backend.agent import run_turn, run_subagent
from codely_backend.providers.base import Done, TextDelta, ToolUse, Usage
from codely_backend.session import Session
from helpers import ScriptedProvider, StubRegistry


async def _drive(session, provider, text, ask):
    events = []

    async def emit(e):
        events.append(e)

    await run_turn(session, StubRegistry(provider), text, emit, ask)
    return events


async def test_write_with_allow(tmp_path):
    provider = ScriptedProvider([
        [TextDelta("creating"), ToolUse("t1", "write_file", {"path": "a.txt", "content": "hello\n"}), Usage(1, 1), Done()],
        [TextDelta("done"), Done()],
    ])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model")
    events = await _drive(s, provider, "make file", lambda pid, req: _ret("allow"))
    assert (tmp_path / "a.txt").read_text() == "hello\n"
    types = [e["type"] for e in events]
    assert "checkpoint" in types and "turn_done" in types
    # checkpoint recorded the file as new (None original)
    assert None in s.checkpoints[0].backups.values()


async def test_deny_blocks_write(tmp_path):
    provider = ScriptedProvider([
        [ToolUse("t1", "write_file", {"path": "a.txt", "content": "x"}), Done()],
        [TextDelta("ok"), Done()],
    ])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model")
    await _drive(s, provider, "make file", lambda pid, req: _ret("deny"))
    assert not (tmp_path / "a.txt").exists()
    # tool result recorded the denial
    joined = str(s.messages)
    assert "denied" in joined


async def test_plan_mode_blocks_without_asking(tmp_path):
    asked = []
    provider = ScriptedProvider([
        [ToolUse("t1", "write_file", {"path": "a.txt", "content": "x"}), Done()],
        [TextDelta("planned"), Done()],
    ])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model", permission_mode="plan")

    async def ask(pid, req):
        asked.append(pid)
        return "allow"

    events = await _drive(s, provider, "do it", ask)
    assert not (tmp_path / "a.txt").exists()
    assert asked == []  # never prompted
    assert any(e.get("output", "").startswith("[plan mode]") for e in events if e["type"] == "tool_end")
    # plan addendum injected into the system prompt
    assert "PLAN MODE" in provider.systems[0]


async def test_accept_edits_auto_approves(tmp_path):
    asked = []
    provider = ScriptedProvider([
        [ToolUse("t1", "write_file", {"path": "a.txt", "content": "auto\n"}), Done()],
        [TextDelta("ok"), Done()],
    ])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model", permission_mode="acceptEdits")

    async def ask(pid, req):
        asked.append(pid)
        return "allow"

    await _drive(s, provider, "edit", ask)
    assert (tmp_path / "a.txt").read_text() == "auto\n"
    assert asked == []  # auto-approved, no prompt


async def test_subagent_reads_file(tmp_path):
    (tmp_path / "f.txt").write_text("secret123")
    provider = ScriptedProvider([
        [ToolUse("r1", "read_file", {"path": "f.txt"}), Done()],
        [TextDelta("The file contains secret123."), Done()],
    ])
    agent_mod.MODEL_REGISTRY = StubRegistry(provider)
    s = Session(id="s", cwd=str(tmp_path), model="stub-model")
    out = await run_subagent(s, "what is in f.txt?")
    assert "secret123" in out


def _ret(value):
    async def coro():
        return value

    return coro()
