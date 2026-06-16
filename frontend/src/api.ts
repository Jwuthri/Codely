import type { ServerEvent, SessionMeta } from "./types";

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

  user(text: string) { this.send({ type: "user", text }); }
  permission(id: string, decision: Decision) { this.send({ type: "permission", id, decision }); }
  setModel(model: string) { this.send({ type: "set_model", model }); }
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

export async function fetchSessions(port: number): Promise<SessionMeta[]> {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/api/sessions`);
    return (await r.json()).sessions ?? [];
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
