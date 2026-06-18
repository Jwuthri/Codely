import json

from codely_backend.agent import run_turn
from codely_backend.agents import load_agents
from codely_backend.providers.base import Done, TextDelta, ToolUse, Usage
from codely_backend.registry import Registry
from codely_backend.safety import check_denied, gate
from codely_backend.session import Session
from helpers import ScriptedProvider, StubRegistry


def test_fast_default_cheapest(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    r = Registry()
    assert r.fast_default("claude-opus-4-8") == "claude-haiku-4-5"  # cheapest anthropic
    other = r.first_available_other("claude-opus-4-8")
    assert other and other != "claude-opus-4-8"


async def test_load_skills_and_use(tmp_path):
    from codely_backend.skills import load_skills, get_skill
    from codely_backend.tools.skill_tool import _use_skill

    # subdir form
    d = tmp_path / ".codely" / "skills" / "changelog"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: changelog\ndescription: Update the changelog\n---\nStep 1. Edit CHANGELOG.md")
    # single-file form
    (tmp_path / ".codely" / "skills" / "lint.md").write_text("---\ndescription: Run the linter\n---\nrun ruff")

    skills = load_skills(str(tmp_path))
    names = {s["name"] for s in skills}
    assert names == {"changelog", "lint"}
    assert get_skill(str(tmp_path), "changelog")["description"] == "Update the changelog"

    s = Session(id="s", cwd=str(tmp_path), model="m")
    body = await _use_skill({"name": "changelog"}, s)
    assert "Edit CHANGELOG.md" in body
    assert "changelog" in s.effective_system()  # listed in system prompt


def test_load_agents(tmp_path):
    d = tmp_path / ".codely" / "agents"
    d.mkdir(parents=True)
    (d / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: reviews code\nmodel: claude-opus-4-8\ntools: read_file, grep\n---\nYou are a strict reviewer."
    )
    agents = load_agents(str(tmp_path))
    assert len(agents) == 1
    a = agents[0]
    assert a["name"] == "reviewer" and a["model"] == "claude-opus-4-8"
    assert a["tools"] == ["read_file", "grep"]
    assert "reviewer" in a["prompt"].lower()


def test_check_denied(tmp_path):
    d = tmp_path / ".codely"
    d.mkdir()
    (d / "permissions.json").write_text(json.dumps({"deny": ["web_fetch", "run_bash:rm -rf"]}))
    assert check_denied(str(tmp_path), "web_fetch", {})
    assert check_denied(str(tmp_path), "run_bash", {"command": "rm -rf /"})
    assert check_denied(str(tmp_path), "read_file", {"path": "x"}) is None


async def test_pre_hook_blocks(tmp_path):
    d = tmp_path / ".codely"
    d.mkdir()
    (d / "hooks.json").write_text(json.dumps({"PreToolUse": [{"command": "exit 2"}]}))
    assert await gate(str(tmp_path), "run_bash", {"command": "ls"}) is not None


async def test_gate_allows_by_default(tmp_path):
    assert await gate(str(tmp_path), "read_file", {"path": "x"}) is None


async def test_budget_guard_stops_turn(tmp_path):
    (tmp_path / "f.txt").write_text("hi")
    provider = ScriptedProvider([
        [TextDelta("checking"), Usage(1000, 1000), ToolUse("t1", "read_file", {"path": "f.txt"}), Done()],
        [TextDelta("done"), Done()],
    ])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model", budget_usd=0.0001)
    events = []

    async def emit(e):
        events.append(e)

    async def ask(pid, req):
        return "allow"

    await run_turn(s, StubRegistry(provider), "go", emit, ask)
    assert any(e["type"] == "budget_exceeded" for e in events)
