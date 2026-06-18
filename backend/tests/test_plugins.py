import json

from codely_backend import plugins
from codely_backend.agents import load_agents
from codely_backend.commands import load_commands
from codely_backend.skills import load_skills


def _make_plugin(root):
    (root / "codely-plugin.json").write_text(json.dumps({
        "name": "acme", "description": "ACME pack",
        "mcpServers": {"files": {"command": "echo", "args": ["hi"]}},
    }))
    (root / "commands").mkdir()
    (root / "commands" / "deploy.md").write_text("Deploy it.")
    (root / "agents").mkdir()
    (root / "agents" / "reviewer.md").write_text("---\nname: reviewer\n---\nReview.")
    sk = root / "skills" / "changelog"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: changelog\ndescription: changelog\n---\nedit it")


async def test_install_and_uninstall(tmp_path):
    src = tmp_path / "plugin_src"
    src.mkdir()
    _make_plugin(src)
    repo = tmp_path / "repo"
    repo.mkdir()

    res = await plugins.install(str(repo), str(src))
    assert res["ok"] and res["name"] == "acme" and res["mcp"]

    # namespaced files landed and are picked up by the loaders
    assert (repo / ".codely" / "commands" / "acme__deploy.md").is_file()
    assert any(a["name"] == "reviewer" for a in load_agents(str(repo)))
    assert any(s["name"] == "changelog" for s in load_skills(str(repo)))
    assert any(c["name"] == "acme__deploy" for c in load_commands(str(repo)))

    # mcp.json merged, server namespaced
    mcp = json.loads((repo / ".codely" / "mcp.json").read_text())
    assert "acme__files" in mcp["mcpServers"]

    # recorded as installed
    assert "acme" in plugins.list_installed(str(repo))

    # uninstall removes the plugin's files
    assert plugins.uninstall(str(repo), "acme")["ok"]
    assert not (repo / ".codely" / "commands" / "acme__deploy.md").exists()
    assert "acme" not in plugins.list_installed(str(repo))


async def test_uninstall_unknown(tmp_path):
    assert plugins.uninstall(str(tmp_path), "nope")["ok"] is False
