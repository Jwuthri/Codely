import { useEffect, useState } from "react";
import {
  fetchAgents, fetchConfig, fetchMcp, fetchPlugins, fetchSkills,
  installPlugin, reloadMcp, uninstallPlugin, writeConfig,
} from "./api";

type Tab = "memory" | "permissions" | "hooks" | "agents" | "skills" | "mcp" | "plugins";

const FILES: Record<"memory" | "permissions" | "hooks", { file: string; placeholder: string; mono: boolean }> = {
  memory: {
    file: "CODELY.md",
    placeholder: "# Project memory\n\nHow to build, test, and run this project.\nConventions, key directories, anything Codely should always know.",
    mono: false,
  },
  permissions: {
    file: ".codely/permissions.json",
    placeholder: `{\n  "deny": [\n    "web_fetch",\n    "run_bash:rm -rf"\n  ]\n}\n`,
    mono: true,
  },
  hooks: {
    file: ".codely/hooks.json",
    placeholder: `{\n  "PreToolUse": [\n    { "command": "./scripts/check-tool.sh" }\n  ]\n}\n`,
    mono: true,
  },
};

// agents + skills are "collection" tabs: a folder of .md files managed with a dropdown.
const COLLECTIONS: Record<"agents" | "skills", { dir: string; template: string }> = {
  agents: {
    dir: ".codely/agents/",
    template: "---\nname: reviewer\ndescription: Reviews a diff for bugs\nmodel: claude-opus-4-8\ntools: read_file, grep, glob\n---\nYou are a meticulous code reviewer. Focus on correctness and edge cases.\n",
  },
  skills: {
    dir: ".codely/skills/",
    template: "---\nname: my-skill\ndescription: One line on WHEN the model should use this skill.\n---\nDetailed instructions the model follows after invoking this skill.\nReference bundled files by relative path; they live next to this file.\n",
  },
};

const MCP_TEMPLATE = `{\n  "mcpServers": {\n  }\n}\n`;

// Known integrations — picking one merges its server block into mcp.json.
const INTEGRATIONS: { label: string; name: string; note: string; config: any }[] = [
  { label: "Filesystem", name: "filesystem", note: "Read/write files via MCP.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-filesystem", "."] } },
  { label: "GitHub", name: "github", note: "Set GITHUB_PERSONAL_ACCESS_TOKEN.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-github"], env: { GITHUB_PERSONAL_ACCESS_TOKEN: "" } } },
  { label: "Gmail", name: "gmail", note: "Community server; runs OAuth on first use.", config: { command: "npx", args: ["-y", "@gongrzhe/server-gmail-autoauth-mcp"] } },
  { label: "Google Drive", name: "gdrive", note: "Runs OAuth on first use.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-gdrive"] } },
  { label: "Slack", name: "slack", note: "Set SLACK_BOT_TOKEN + SLACK_TEAM_ID.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-slack"], env: { SLACK_BOT_TOKEN: "", SLACK_TEAM_ID: "" } } },
  { label: "Notion (remote)", name: "notion", note: "Remote MCP; authorize via /mcp.", config: { url: "https://mcp.notion.com/mcp" } },
  { label: "Postgres", name: "postgres", note: "Replace with your connection URL.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-postgres", "postgresql://localhost/db"] } },
  { label: "Brave Search", name: "brave", note: "Set BRAVE_API_KEY.", config: { command: "npx", args: ["-y", "@modelcontextprotocol/server-brave-search"], env: { BRAVE_API_KEY: "" } } },
];

export default function Settings({ port, cwd, onClose }: { port: number; cwd: string; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>("memory");
  const [body, setBody] = useState("");
  const [saved, setSaved] = useState<"idle" | "saving" | "ok" | "err">("idle");
  const [colFiles, setColFiles] = useState<string[]>([]);
  const [colFile, setColFile] = useState<string>("");
  const [mcpServers, setMcpServers] = useState<{ name: string; tools: string[]; running: boolean }[]>([]);
  const [reloading, setReloading] = useState(false);
  const [repo, setRepo] = useState(cwd);
  const [repoInput, setRepoInput] = useState(cwd);
  const [plugins, setPlugins] = useState<Record<string, { description: string; source: string; files: string[] }>>({});
  const [pluginSrc, setPluginSrc] = useState("");
  const [installing, setInstalling] = useState("");

  const isCol = tab === "agents" || tab === "skills";

  async function loadPlugins() { setPlugins(await fetchPlugins(port, repo)); }
  async function doInstall() {
    if (!pluginSrc.trim()) return;
    setInstalling("installing…");
    const r = await installPlugin(port, repo, pluginSrc.trim());
    setInstalling(r.ok ? `installed ${r.name}` : `failed: ${r.error}`);
    setPluginSrc("");
    loadPlugins();
    setTimeout(() => setInstalling(""), 3000);
  }
  async function doUninstall(name: string) {
    if (!confirm(`Remove plugin "${name}" and its files?`)) return;
    await uninstallPlugin(port, repo, name);
    loadPlugins();
  }

  async function loadCol() {
    const r = tab === "skills" ? await fetchSkills(port, repo) : await fetchAgents(port, repo);
    setColFiles(r.files);
    setColFile(r.files[0] ?? "");
    return r.files[0] ?? "";
  }
  async function loadMcp() { setMcpServers((await fetchMcp(port)).servers); }

  async function load(t: Tab, name?: string) {
    if (t === "agents" || t === "skills") {
      const f = name ?? colFile;
      setBody(f ? await fetchConfig(port, repo, COLLECTIONS[t].dir + f) : "");
    } else if (t === "mcp") {
      setBody(await fetchConfig(port, repo, ".codely/mcp.json"));
      loadMcp();
    } else if (t === "plugins") {
      loadPlugins();
    } else {
      setBody(await fetchConfig(port, repo, FILES[t].file));
    }
    setSaved("idle");
  }

  // Reload everything when the repo changes.
  useEffect(() => { load(tab); /* eslint-disable-next-line */ }, [repo]);
  // When switching tabs, (re)load — collection tabs first fetch their file list.
  useEffect(() => {
    if (isCol) loadCol().then((f) => load(tab, f));
    else if (tab === "plugins") loadPlugins();
    else load(tab);
    /* eslint-disable-next-line */
  }, [tab]);
  useEffect(() => { if (isCol) load(tab, colFile); /* eslint-disable-next-line */ }, [colFile]);

  function targetFor(t: Tab): string {
    if (t === "agents" || t === "skills") return COLLECTIONS[t].dir + (colFile || "untitled.md");
    if (t === "mcp") return ".codely/mcp.json";
    if (t === "plugins") return ".codely/plugins.json";
    return FILES[t as "memory" | "permissions" | "hooks"].file;
  }

  async function save() {
    setSaved("saving");
    const ok = await writeConfig(port, repo, targetFor(tab), body);
    setSaved(ok ? "ok" : "err");
    if (isCol) loadCol();
    setTimeout(() => setSaved("idle"), 1800);
  }

  async function newFile() {
    const which = tab as "agents" | "skills";
    const name = prompt(`New ${which.slice(0, -1)} file name:`, which === "skills" ? "my-skill.md" : "agent.md");
    if (!name) return;
    const fname = name.endsWith(".md") ? name : name + ".md";
    setColFile(fname);
    setBody(COLLECTIONS[which].template);
    await writeConfig(port, repo, COLLECTIONS[which].dir + fname, COLLECTIONS[which].template);
    loadCol();
  }
  async function delFile() {
    if (!colFile || !isCol) return;
    if (!confirm(`Delete ${colFile}?`)) return;
    await writeConfig(port, repo, COLLECTIONS[tab as "agents" | "skills"].dir + colFile, "");
    setColFile(""); setBody("");
    loadCol();
  }

  async function reload() { setReloading(true); await reloadMcp(port); await loadMcp(); setReloading(false); }

  function addIntegration(name: string) {
    const item = INTEGRATIONS.find((i) => i.name === name);
    if (!item) return;
    let obj: any;
    try { obj = JSON.parse(body.trim() || MCP_TEMPLATE); } catch { obj = JSON.parse(MCP_TEMPLATE); }
    obj.mcpServers = obj.mcpServers || {};
    obj.mcpServers[item.name] = item.config;
    setBody(JSON.stringify(obj, null, 2) + "\n");
    setSaved("idle");
  }

  const cfg = !isCol && tab !== "mcp" && tab !== "plugins" ? FILES[tab] : null;
  const placeholder = cfg ? cfg.placeholder : tab === "mcp" ? MCP_TEMPLATE : COLLECTIONS[tab as "agents" | "skills"].template;
  const mono = cfg ? cfg.mono : true;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="settings" onClick={(e) => e.stopPropagation()}>
        <div className="settings-head"><h3>Settings</h3><button className="pane-x" onClick={onClose}>×</button></div>
        <div className="settings-tabs">
          {(["memory", "permissions", "hooks", "agents", "skills", "mcp", "plugins"] as Tab[]).map((t) => (
            <button key={t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
              {t === "memory" ? "Project memory" : t === "mcp" ? "MCP servers" : t === "agents" ? "Sub-agents" : t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>

        {tab === "mcp" && (
          <div className="agent-bar">
            <div className="mcp-list">
              {mcpServers.length === 0 ? <span className="meta">no servers running</span>
                : mcpServers.map((s) => (
                    <span key={s.name} className="mcp-pill" title={s.tools.join(", ") || "no tools"}><span className="dot" />{s.name} · {s.tools.length} tool{s.tools.length === 1 ? "" : "s"}</span>
                  ))}
            </div>
            <select value="" onChange={(e) => { addIntegration(e.target.value); e.target.value = ""; }}>
              <option value="">+ Add integration…</option>
              {INTEGRATIONS.map((i) => <option key={i.name} value={i.name}>{i.label} — {i.note}</option>)}
            </select>
            <button onClick={reload} disabled={reloading}>{reloading ? "reloading…" : "Reload"}</button>
          </div>
        )}

        {isCol && (
          <div className="agent-bar">
            <select value={colFile} onChange={(e) => setColFile(e.target.value)}>
              <option value="">— none —</option>
              {colFiles.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <button onClick={newFile}>+ New</button>
            {colFile && <button onClick={delFile} className="del">Delete</button>}
          </div>
        )}

        {tab === "plugins" ? (
          <div className="plugins-view">
            <div className="plugin-install">
              <input value={pluginSrc} placeholder="git URL or local path to a plugin…"
                onChange={(e) => setPluginSrc(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") doInstall(); }} />
              <button className="save" onClick={doInstall}>Install</button>
            </div>
            {installing && <div className="meta plugin-status">{installing}</div>}
            <div className="plugin-list">
              {Object.keys(plugins).length === 0 && <div className="pane-empty">No plugins installed. Install one from a git repo or folder containing a <code>codely-plugin.json</code>.</div>}
              {Object.entries(plugins).map(([name, p]) => (
                <div key={name} className="plugin-card">
                  <div className="plugin-info">
                    <div className="plugin-name">{name}</div>
                    <div className="plugin-desc">{p.description || p.source}</div>
                    <div className="plugin-files">{p.files.length} file{p.files.length === 1 ? "" : "s"}</div>
                  </div>
                  <button className="del" onClick={() => doUninstall(name)}>Remove</button>
                </div>
              ))}
            </div>
            <div className="settings-meta"><span className="meta">target repo</span>
              <input className="repo-input" value={repoInput} onChange={(e) => setRepoInput(e.target.value)} onBlur={() => repoInput.trim() && setRepo(repoInput.trim())} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
            </div>
          </div>
        ) : (
        <>
        <div className="settings-meta">
          <span className="meta">editing <code>{targetFor(tab)}</code> in</span>
          <input className="repo-input" value={repoInput} placeholder="/path/to/repo"
            onChange={(e) => setRepoInput(e.target.value)}
            onBlur={() => repoInput.trim() && setRepo(repoInput.trim())}
            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
          {repo !== cwd && <button className="repo-reset" onClick={() => { setRepo(cwd); setRepoInput(cwd); }} title="Reset to active session's repo">↺</button>}
        </div>

        <textarea className={"settings-ed " + (mono ? "mono" : "")} value={body} placeholder={placeholder}
          onChange={(e) => { setBody(e.target.value); setSaved("idle"); }} />
        <div className="settings-foot">
          <span className={"save-state " + saved}>{saved === "saving" ? "saving…" : saved === "ok" ? "saved" : saved === "err" ? "save failed" : ""}</span>
          <div className="spacer" />
          <button onClick={() => load(tab)}>Reload</button>
          <button className="save" onClick={save}>Save</button>
        </div>
        </>
        )}
      </div>
    </div>
  );
}
