import type { ModelInfo, ServerEvent, SessionMeta } from "./types";

export type Decision = "allow" | "allow_always" | "deny";

export class CodelyClient {
  private ws?: WebSocket;

  constructor(
    public readonly port: number,
    private handlers: {
      onEvent: (e: ServerEvent) => void;
      onOpen: () => void;
      onClose: () => void;
    }
  ) {}

  connect() {
    this.ws = new WebSocket(`ws://127.0.0.1:${this.port}/ws`);
    this.ws.onmessage = (m) => this.handlers.onEvent(JSON.parse(m.data));
    this.ws.onopen = () => this.handlers.onOpen();
    this.ws.onclose = () => this.handlers.onClose();
    this.ws.onerror = () => this.handlers.onClose();
  }

  private send(obj: unknown) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj));
  }

  user(text: string, images?: { media_type: string; data: string }[]) {
    this.send({ type: "user", text, images: images?.length ? images : undefined });
  }
  directCommand(command: string, display: string) { this.send({ type: "direct", command, display }); }
  contextBreakdown() { this.send({ type: "context_breakdown" }); }
  compact() { this.send({ type: "compact" }); }
  permission(id: string, decision: Decision) { this.send({ type: "permission", id, decision }); }
  setModel(model: string) { this.send({ type: "set_model", model }); }
  setFastModel(model: string) { this.send({ type: "set_fast_model", model }); }
  compare(text: string, models: string[]) { this.send({ type: "compare", text, models }); }
  setBudget(budget: number) { this.send({ type: "set_budget", budget }); }
  setMode(mode: string) { this.send({ type: "set_mode", mode }); }
  setCwd(cwd: string) { this.send({ type: "set_cwd", cwd }); }
  newSession() { this.send({ type: "new" }); }
  resume(id: string) { this.send({ type: "resume", id }); }
  rewind(checkpoint_id: string) { this.send({ type: "rewind", checkpoint_id }); }
  interrupt() { this.send({ type: "interrupt" }); }
}

export async function resolveBackendPort(): Promise<number> {
  const anyWin = window as any;
  if (anyWin.codely?.backendPort) {
    try {
      return parseInt(await anyWin.codely.backendPort(), 10) || 8765;
    } catch {
      /* ignore */
    }
  }
  return 8765;
}

export async function discoverModels(port: number): Promise<ModelInfo[]> {
  try {
    return (await (await fetch(`http://127.0.0.1:${port}/api/models/discover`, { method: "POST" })).json()).models ?? [];
  } catch { return []; }
}

export async function fetchSessions(port: number): Promise<SessionMeta[]> {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/api/sessions`);
    return (await r.json()).sessions ?? [];
  } catch {
    return [];
  }
}

export async function fetchConfig(port: number, cwd: string, file: string): Promise<string> {
  try {
    const q = `path=${encodeURIComponent(cwd)}&file=${encodeURIComponent(file)}`;
    return (await (await fetch(`http://127.0.0.1:${port}/api/config?${q}`)).json()).content ?? "";
  } catch { return ""; }
}

export async function writeConfig(port: number, cwd: string, file: string, content: string): Promise<boolean> {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/api/config`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: cwd, file, content }),
    });
    return (await r.json()).ok === true;
  } catch { return false; }
}

export async function fetchEvents(port: number, sessionId: string): Promise<any[]> {
  try {
    return (await (await fetch(`http://127.0.0.1:${port}/api/sessions/${sessionId}/events`)).json()).events ?? [];
  } catch { return []; }
}

export async function searchEvents(port: number, q: string): Promise<any[]> {
  if (!q.trim()) return [];
  try {
    return (await (await fetch(`http://127.0.0.1:${port}/api/search?q=${encodeURIComponent(q)}`)).json()).results ?? [];
  } catch { return []; }
}

export async function fetchMcp(port: number): Promise<{ servers: { name: string; tools: string[]; running: boolean }[]; registered_tools: string[] }> {
  try {
    const r = await (await fetch(`http://127.0.0.1:${port}/api/mcp`)).json();
    return { servers: r.servers ?? [], registered_tools: r.registered_tools ?? [] };
  } catch { return { servers: [], registered_tools: [] }; }
}

export async function reloadMcp(port: number): Promise<{ servers: number; tools: string[] }> {
  try {
    const r = await (await fetch(`http://127.0.0.1:${port}/api/mcp/reload`, { method: "POST" })).json();
    return { servers: r.servers ?? 0, tools: r.tools ?? [] };
  } catch { return { servers: 0, tools: [] }; }
}

export async function fetchAgents(port: number, cwd: string): Promise<{ files: string[] }> {
  try {
    const r = await (await fetch(`http://127.0.0.1:${port}/api/agents?path=${encodeURIComponent(cwd)}`)).json();
    return { files: r.agents ?? [] };
  } catch { return { files: [] }; }
}

export async function fetchPlugins(port: number, cwd: string): Promise<Record<string, { description: string; source: string; files: string[] }>> {
  try {
    return (await (await fetch(`http://127.0.0.1:${port}/api/plugins?path=${encodeURIComponent(cwd)}`)).json()).plugins ?? {};
  } catch { return {}; }
}

export async function installPlugin(port: number, cwd: string, source: string): Promise<{ ok: boolean; name?: string; error?: string }> {
  try {
    return await (await fetch(`http://127.0.0.1:${port}/api/plugins/install`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: cwd, source }),
    })).json();
  } catch (e) { return { ok: false, error: String(e) }; }
}

export async function uninstallPlugin(port: number, cwd: string, name: string): Promise<void> {
  try {
    await fetch(`http://127.0.0.1:${port}/api/plugins/uninstall`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: cwd, name }),
    });
  } catch {}
}

export async function fetchSkills(port: number, cwd: string): Promise<{ files: string[] }> {
  try {
    const r = await (await fetch(`http://127.0.0.1:${port}/api/skills?path=${encodeURIComponent(cwd)}`)).json();
    return { files: r.skills ?? [] };
  } catch { return { files: [] }; }
}

export interface GitFile { code: string; path: string; }
export interface GitStatus { branch: string; staged: GitFile[]; unstaged: GitFile[]; untracked: string[]; }

export async function fetchGitStatus(port: number, cwd: string): Promise<GitStatus> {
  try {
    const r = await (await fetch(`http://127.0.0.1:${port}/api/git/status?path=${encodeURIComponent(cwd)}`)).json();
    return { branch: r.branch ?? "", staged: r.staged ?? [], unstaged: r.unstaged ?? [], untracked: r.untracked ?? [] };
  } catch { return { branch: "", staged: [], unstaged: [], untracked: [] }; }
}

export async function fetchGitDiff(port: number, cwd: string, file: string, staged: boolean): Promise<string> {
  try {
    const q = new URLSearchParams({ path: cwd, file, staged: String(staged) });
    return (await (await fetch(`http://127.0.0.1:${port}/api/git/diff?${q}`)).json()).diff ?? "";
  } catch { return ""; }
}

export async function gitStage(port: number, cwd: string, files: string[], unstage = false): Promise<void> {
  try {
    await fetch(`http://127.0.0.1:${port}/api/git/${unstage ? "unstage" : "stage"}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: cwd, files }),
    });
  } catch {}
}

export async function fetchFiles(port: number, cwd: string): Promise<string[]> {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/api/files?path=${encodeURIComponent(cwd)}`);
    return (await r.json()).files ?? [];
  } catch {
    return [];
  }
}

export async function deleteSession(port: number, id: string): Promise<void> {
  try {
    await fetch(`http://127.0.0.1:${port}/api/sessions/${id}`, { method: "DELETE" });
  } catch {
    /* ignore */
  }
}
