import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CodelyClient,
  Decision,
  deleteSession,
  fetchSessions,
  resolveBackendPort,
} from "./api";
import type { ModelInfo, Preview, ServerEvent, SessionMeta, UiItem } from "./types";

interface PermissionReq {
  id: string;
  tool: string;
  input: any;
  preview: Preview;
}

const MODE_LABEL: Record<string, string> = {
  default: "Ask",
  acceptEdits: "Auto-edit",
  plan: "Plan",
  bypass: "Bypass",
};

export default function App() {
  const [connected, setConnected] = useState(false);
  const [items, setItems] = useState<UiItem[]>([]);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState("");
  const [mode, setMode] = useState("default");
  const [modes, setModes] = useState<string[]>(["default", "acceptEdits", "plan", "bypass"]);
  const [cwd, setCwd] = useState("");
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [perm, setPerm] = useState<PermissionReq | null>(null);
  const [usage, setUsage] = useState({ in: 0, out: 0, ctx: 0 });

  const clientRef = useRef<CodelyClient | null>(null);
  const openAssistant = useRef(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    (async () => {
      const port = await resolveBackendPort();
      const client = new CodelyClient(port, {
        onEvent: handleEvent,
        onOpen: () => {
          setConnected(true);
          refreshSessions(port);
        },
        onClose: () => setConnected(false),
      });
      clientRef.current = client;
      client.connect();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [items, perm]);

  async function refreshSessions(port?: number) {
    const p = port ?? clientRef.current?.port ?? 8765;
    setSessions(await fetchSessions(p));
  }

  function applyReady(e: Extract<ServerEvent, { type: "ready" | "resumed" | "rewound" }>) {
    setModels(e.models);
    setModel(e.model);
    setMode(e.mode);
    setModes(e.modes);
    setCwd(e.cwd);
    setSessionId(e.session);
    setItems(e.transcript);
    setBusy(false);
    openAssistant.current = false;
  }

  function handleEvent(e: ServerEvent) {
    switch (e.type) {
      case "ready":
      case "resumed":
      case "rewound":
        applyReady(e);
        break;
      case "assistant_delta":
        setItems((prev) => {
          const next = [...prev];
          if (openAssistant.current && next.length && next[next.length - 1].kind === "assistant") {
            const last = next[next.length - 1] as Extract<UiItem, { kind: "assistant" }>;
            next[next.length - 1] = { ...last, text: last.text + e.text };
          } else {
            openAssistant.current = true;
            next.push({ kind: "assistant", text: e.text });
          }
          return next;
        });
        break;
      case "checkpoint":
        setItems((prev) => {
          const next = [...prev];
          for (let i = next.length - 1; i >= 0; i--) {
            if (next[i].kind === "user") {
              next[i] = { ...(next[i] as any), checkpoint: e.id };
              break;
            }
          }
          return next;
        });
        break;
      case "tool_start":
        openAssistant.current = false;
        setBusy(true);
        setItems((prev) => [...prev, { kind: "tool", id: e.id, name: e.name, input: e.input, status: "running" }]);
        break;
      case "tool_end":
        setItems((prev) =>
          prev.map((it) =>
            it.kind === "tool" && it.id === e.id ? { ...it, status: e.ok ? "ok" : "err", output: e.output } : it
          )
        );
        break;
      case "permission_request":
        setPerm({ id: e.id, tool: e.tool, input: e.input, preview: e.preview });
        break;
      case "usage":
        setUsage({ in: e.input_tokens, out: e.output_tokens, ctx: e.context_tokens });
        break;
      case "turn_done":
        openAssistant.current = false;
        setBusy(false);
        refreshSessions();
        break;
      case "interrupted":
        openAssistant.current = false;
        setBusy(false);
        setItems((prev) => [...prev, { kind: "error", text: "Interrupted." }]);
        break;
      case "error":
        openAssistant.current = false;
        setBusy(false);
        setItems((prev) => [...prev, { kind: "error", text: e.message }]);
        break;
      case "model_changed":
        setModel(e.model);
        break;
      case "mode_changed":
        setMode(e.mode);
        break;
      case "cwd_changed":
        setCwd(e.cwd);
        break;
    }
  }

  function submit() {
    const text = input.trim();
    if (!text || busy || !connected) return;
    setItems((prev) => [...prev, { kind: "user", text }]);
    openAssistant.current = false;
    setBusy(true);
    clientRef.current?.user(text);
    setInput("");
  }

  function cycleMode() {
    const i = modes.indexOf(mode);
    const next = modes[(i + 1) % modes.length];
    setMode(next);
    clientRef.current?.setMode(next);
  }

  function decide(decision: Decision) {
    if (!perm) return;
    clientRef.current?.permission(perm.id, decision);
    setPerm(null);
  }

  async function pickDir() {
    const dir = await (window as any).codely?.pickDirectory?.();
    if (dir) clientRef.current?.setCwd(dir);
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <button className="new-btn" onClick={() => clientRef.current?.newSession()}>+ New session</button>
        <div className="mode-row">
          <span className="dim">Mode (Shift+Tab)</span>
          <button className={"mode-pill " + mode} onClick={cycleMode}>{MODE_LABEL[mode] ?? mode}</button>
        </div>
        <div className="sessions">
          {sessions.length === 0 && <div className="dim small">No saved sessions yet.</div>}
          {sessions.map((s) => (
            <div key={s.id} className={"session " + (s.id === sessionId ? "active" : "")}>
              <button className="session-open" onClick={() => clientRef.current?.resume(s.id)} title={s.cwd}>
                <div className="session-title">{s.title}</div>
                <div className="session-meta">{s.model?.split("/").pop()} · {s.messages} msgs</div>
              </button>
              <button
                className="session-del"
                title="Delete"
                onClick={async () => {
                  await deleteSession(clientRef.current!.port, s.id);
                  refreshSessions();
                }}
              >
                ×
              </button>
            </div>
          ))}
        </div>
        <div className="sidebar-foot dim small">◆ Codely · model-agnostic</div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="controls">
            <select
              value={model}
              onChange={(ev) => {
                setModel(ev.target.value);
                clientRef.current?.setModel(ev.target.value);
              }}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id} disabled={!m.available}>
                  {m.label}
                  {m.available ? "" : " · no key"}
                </option>
              ))}
            </select>
            <button className="ghost" onClick={pickDir} title={cwd}>📁 {cwd ? cwd.split("/").pop() : "cwd"}</button>
          </div>
          <span className={"status " + (connected ? "on" : "off")}>{connected ? "online" : "offline"}</span>
        </header>

        <main className="transcript" ref={scrollRef}>
          {items.length === 0 && (
            <div className="empty">
              <p>Ask Codely to do something in <code>{cwd || "your repo"}</code>.</p>
              <p className="dim">Pick any model above — Anthropic, OpenAI, OpenRouter, DeepSeek, or local Ollama.</p>
            </div>
          )}
          {items.map((it, i) => (
            <Message key={i} item={it} onRewind={(id) => clientRef.current?.rewind(id)} />
          ))}
        </main>

        {perm && <PermissionModal req={perm} onDecide={decide} />}

        <footer className="composer">
          <textarea
            value={input}
            placeholder={busy ? "Working…" : "Message Codely  (Enter send · Shift+Enter newline · Shift+Tab mode)"}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Tab" && e.shiftKey) {
                e.preventDefault();
                cycleMode();
              } else if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
          />
          {busy ? (
            <button className="stop" onClick={() => clientRef.current?.interrupt()}>Stop</button>
          ) : (
            <button className="send" onClick={submit} disabled={!connected}>Send</button>
          )}
        </footer>

        <div className="statusline">
          <span className={"mode-dot " + mode}>● {MODE_LABEL[mode] ?? mode}</span>
          <span>ctx ~{usage.ctx.toLocaleString()} tok</span>
          <span>· in {usage.in.toLocaleString()} / out {usage.out.toLocaleString()}</span>
        </div>
      </div>
    </div>
  );
}

function Message({ item, onRewind }: { item: UiItem; onRewind: (id: string) => void }) {
  if (item.kind === "user") {
    return (
      <div className="msg user">
        <div className="bubble">
          {item.text}
          {item.checkpoint && (
            <button className="rewind" title="Rewind to before this message" onClick={() => onRewind(item.checkpoint!)}>
              ↺ rewind
            </button>
          )}
        </div>
      </div>
    );
  }
  if (item.kind === "assistant") {
    return (
      <div className="msg assistant">
        <div className="bubble markdown">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{item.text}</ReactMarkdown>
        </div>
      </div>
    );
  }
  if (item.kind === "error") return <div className="msg error">⚠ {item.text}</div>;

  const icon = item.status === "running" ? "●" : item.status === "ok" ? "✓" : "✗";
  return (
    <div className={"tool " + item.status}>
      <div className="tool-head">
        <span className="tool-icon">{icon}</span>
        <span className="tool-name">{item.name}</span>
        <span className="tool-arg">{summarizeInput(item.name, item.input)}</span>
      </div>
      {item.output && <pre className="tool-out">{item.output.slice(0, 4000)}</pre>}
    </div>
  );
}

function summarizeInput(name: string, input: any): string {
  if (!input) return "";
  if (name === "run_bash") return input.command || "";
  if (input.path) return input.path;
  if (input.task) return input.task;
  return JSON.stringify(input).slice(0, 80);
}

function PermissionModal({ req, onDecide }: { req: PermissionReq; onDecide: (d: Decision) => void }) {
  const p = req.preview as any;
  return (
    <div className="modal-backdrop">
      <div className="modal">
        <h3>Allow <code>{req.tool}</code>?</h3>
        {p?.kind === "diff" && (
          <>
            <div className="dim">{p.path}</div>
            <pre className="diff">
              {(p.diff || "").split("\n").map((line: string, i: number) => (
                <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : ""}>
                  {line + "\n"}
                </span>
              ))}
            </pre>
          </>
        )}
        {p?.kind === "command" && <pre className="diff"><span className="cmd">$ {p.command}</span></pre>}
        {!p?.kind && <pre className="diff">{JSON.stringify(req.input, null, 2)}</pre>}
        <div className="modal-actions">
          <button className="deny" onClick={() => onDecide("deny")}>Deny</button>
          <button className="allow-always" onClick={() => onDecide("allow_always")}>Always allow {req.tool}</button>
          <button className="allow" onClick={() => onDecide("allow")}>Allow once</button>
        </div>
      </div>
    </div>
  );
}
