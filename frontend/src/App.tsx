import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CodelyClient,
  Decision,
  deleteSession,
  fetchSessions,
  resolveBackendPort,
} from "./api";
import type { ModelInfo, Preview, ServerEvent, SessionMeta, Usage, UiItem } from "./types";

interface PermissionReq {
  id: string;
  tool: string;
  input: any;
  preview: Preview;
}

const MODE_BTNS: { mode: string; label: string }[] = [
  { mode: "default", label: "Ask" },
  { mode: "acceptEdits", label: "Auto" },
  { mode: "plan", label: "Plan" },
  { mode: "bypass", label: "Bypass" },
];
const MODE_LABEL: Record<string, string> = { default: "ASK", acceptEdits: "AUTO", plan: "PLAN", bypass: "BYPASS" };

interface Cmd { cmd: string; desc: string; run: (c: CodelyClient) => void; }
const COMMANDS: Cmd[] = [
  { cmd: "/new", desc: "Start a fresh session", run: (c) => c.newSession() },
  { cmd: "/ask", desc: "Mode → ask before edits", run: (c) => c.setMode("default") },
  { cmd: "/auto", desc: "Mode → auto-approve edits", run: (c) => c.setMode("acceptEdits") },
  { cmd: "/plan", desc: "Mode → read-only planning", run: (c) => c.setMode("plan") },
  { cmd: "/bypass", desc: "Mode → skip all prompts", run: (c) => c.setMode("bypass") },
];

export default function App() {
  const [connected, setConnected] = useState(false);
  const [items, setItems] = useState<UiItem[]>([]);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState("");
  const [mode, setMode] = useState("default");
  const [cwd, setCwd] = useState("");
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [perm, setPerm] = useState<PermissionReq | null>(null);
  const [usage, setUsage] = useState<Usage>({ input_tokens: 0, output_tokens: 0, context_tokens: 0, cost_usd: 0 });
  const [openTools, setOpenTools] = useState<Set<string>>(new Set());
  const [sel, setSel] = useState(0);

  const clientRef = useRef<CodelyClient | null>(null);
  const openAssistant = useRef(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const palette = useMemo(
    () => (input.startsWith("/") ? COMMANDS.filter((c) => c.cmd.startsWith(input.split(" ")[0])) : []),
    [input]
  );

  useEffect(() => {
    (async () => {
      const port = await resolveBackendPort();
      const client = new CodelyClient(port, {
        onEvent: handleEvent,
        onOpen: () => { setConnected(true); refreshSessions(port); },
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

  useEffect(() => setSel(0), [input]);

  async function refreshSessions(port?: number) {
    setSessions(await fetchSessions(port ?? clientRef.current?.port ?? 8765));
  }

  function applyReady(e: Extract<ServerEvent, { type: "ready" | "resumed" | "rewound" }>) {
    setModels(e.models);
    setModel(e.model);
    setMode(e.mode);
    setCwd(e.cwd);
    setSessionId(e.session);
    setItems(e.transcript);
    setUsage(e.usage);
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
            if (next[i].kind === "user") { next[i] = { ...(next[i] as any), checkpoint: e.id }; break; }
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
        setItems((prev) => prev.map((it) => (it.kind === "tool" && it.id === e.id ? { ...it, status: e.ok ? "ok" : "err", output: e.output } : it)));
        if (!e.ok) setOpenTools((s) => new Set(s).add(e.id));
        break;
      case "permission_request":
        setPerm({ id: e.id, tool: e.tool, input: e.input, preview: e.preview });
        break;
      case "usage":
        setUsage({ input_tokens: e.input_tokens, output_tokens: e.output_tokens, context_tokens: e.context_tokens, cost_usd: e.cost_usd });
        break;
      case "turn_done":
        openAssistant.current = false; setBusy(false); refreshSessions();
        break;
      case "interrupted":
        openAssistant.current = false; setBusy(false);
        setItems((prev) => [...prev, { kind: "error", text: "Interrupted." }]);
        break;
      case "error":
        openAssistant.current = false; setBusy(false);
        setItems((prev) => [...prev, { kind: "error", text: e.message }]);
        break;
      case "model_changed": setModel(e.model); break;
      case "mode_changed": setMode(e.mode); break;
      case "cwd_changed": setCwd(e.cwd); break;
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

  function runCommand(c: Cmd) {
    if (clientRef.current) c.run(clientRef.current);
    setInput("");
  }

  function changeMode(m: string) {
    setMode(m);
    clientRef.current?.setMode(m);
  }
  function cycleMode() {
    const order = MODE_BTNS.map((b) => b.mode);
    changeMode(order[(order.indexOf(mode) + 1) % order.length]);
  }

  function executePlan() {
    changeMode("acceptEdits");
    setItems((prev) => [...prev, { kind: "user", text: "Proceed — implement the plan above." }]);
    openAssistant.current = false;
    setBusy(true);
    clientRef.current?.user("Proceed — implement the plan above.");
  }

  function decide(d: Decision) {
    if (!perm) return;
    clientRef.current?.permission(perm.id, d);
    setPerm(null);
  }

  async function pickDir() {
    const dir = await (window as any).codely?.pickDirectory?.();
    if (dir) clientRef.current?.setCwd(dir);
  }

  function onKey(e: React.KeyboardEvent) {
    if (palette.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => (s + 1) % palette.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => (s - 1 + palette.length) % palette.length); return; }
      if (e.key === "Enter") { e.preventDefault(); runCommand(palette[sel]); return; }
      if (e.key === "Escape") { setInput(""); return; }
    }
    if (e.key === "Tab" && e.shiftKey) { e.preventDefault(); cycleMode(); return; }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
  }

  const showPlanBar = mode === "plan" && !busy && items.some((it) => it.kind === "assistant");

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className={"brand-mark" + (busy ? " live" : "")}>◆</span>
          <span className="brand-name">co<b>dely</b></span>
        </div>
        <button className="new-btn" onClick={() => clientRef.current?.newSession()}>+ NEW SESSION</button>
        <div>
          <div className="seg-label">Permission · ⇧⇥</div>
          <div className="seg">
            {MODE_BTNS.map((b) => (
              <button key={b.mode} className={(mode === b.mode ? "active " + b.mode : "")} onClick={() => changeMode(b.mode)}>
                {b.label}
              </button>
            ))}
          </div>
        </div>
        <div className="sessions">
          {sessions.length === 0 && <div className="sessions-empty">no saved sessions</div>}
          {sessions.map((s) => (
            <div key={s.id} className={"session " + (s.id === sessionId ? "active" : "")}>
              <button className="session-open" onClick={() => clientRef.current?.resume(s.id)} title={s.cwd}>
                <div className="session-title">{s.title}</div>
                <div className="session-meta">{s.model?.split("/").pop()} · {s.messages} msg</div>
              </button>
              <button className="session-del" title="Delete" onClick={async () => { await deleteSession(clientRef.current!.port, s.id); refreshSessions(); }}>×</button>
            </div>
          ))}
        </div>
        <div className="sidebar-foot">model-agnostic agent</div>
      </aside>

      <div className="main">
        <header className="topbar">
          <select className="model-select" value={model} onChange={(ev) => { setModel(ev.target.value); clientRef.current?.setModel(ev.target.value); }}>
            {models.map((m) => (
              <option key={m.id} value={m.id} disabled={!m.available}>{m.label}{m.available ? "" : " · no key"}</option>
            ))}
          </select>
          <button className="cwd-chip" onClick={pickDir} title={cwd}>📁 {cwd ? cwd.split("/").pop() : "cwd"}</button>
          <div className="spacer" />
          <span className="cost">${usage.cost_usd.toFixed(4)}</span>
          <span className={"status-dot " + (connected ? "on" : "off")}><span className="dot" />{connected ? "online" : "offline"}</span>
        </header>

        <main className="transcript" ref={scrollRef}>
          {items.length === 0 && (
            <div className="empty">
              <div className="glyph">◆</div>
              <h1>codely</h1>
              <p>Put any model to work in <code>{cwd ? cwd.split("/").pop() : "your repo"}</code>.</p>
              <p className="hint">type <code>/</code> for commands · <code>⇧⇥</code> to change mode</p>
            </div>
          )}
          {items.map((it, i) => (
            <Item
              key={i}
              item={it}
              streaming={busy && i === items.length - 1 && it.kind === "assistant"}
              planMode={mode === "plan"}
              open={it.kind === "tool" && openTools.has(it.id)}
              onToggle={(id) => setOpenTools((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; })}
              onRewind={(id) => clientRef.current?.rewind(id)}
            />
          ))}
          {showPlanBar && (
            <div className="plan-bar"><button onClick={executePlan}>▶ Execute this plan</button></div>
          )}
        </main>

        {perm && <PermissionModal req={perm} onDecide={decide} />}

        <div className="composer-wrap">
          {palette.length > 0 && (
            <div className="palette">
              <div className="palette-hdr">commands</div>
              {palette.map((c, i) => (
                <div key={c.cmd} className={"palette-item " + (i === sel ? "sel" : "")} onMouseEnter={() => setSel(i)} onMouseDown={(e) => { e.preventDefault(); runCommand(c); }}>
                  <span className="palette-cmd">{c.cmd}</span>
                  <span className="palette-desc">{c.desc}</span>
                </div>
              ))}
            </div>
          )}
          <div className="composer">
            <div className={"mode-chip " + mode} onClick={cycleMode} title="Shift+Tab to cycle">{MODE_LABEL[mode]}</div>
            <textarea
              value={input}
              placeholder={busy ? "working…" : "message codely   ·   / for commands   ·   ⇧↵ newline"}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKey}
            />
            {busy ? <button className="stop" onClick={() => clientRef.current?.interrupt()}>STOP</button>
                  : <button className="send" onClick={submit} disabled={!connected}>SEND</button>}
          </div>
        </div>

        <div className="statusline">
          <span><span className={"mode " + mode}>{MODE_LABEL[mode]}</span></span>
          <span><span className="k">ctx</span> ~{usage.context_tokens.toLocaleString()}</span>
          <span><span className="k">tok</span> {usage.input_tokens.toLocaleString()}↑ {usage.output_tokens.toLocaleString()}↓</span>
          <span><span className="k">cost</span> ${usage.cost_usd.toFixed(4)}</span>
        </div>
      </div>
    </div>
  );
}

function Item({ item, streaming, planMode, open, onToggle, onRewind }: {
  item: UiItem; streaming: boolean; planMode: boolean; open: boolean;
  onToggle: (id: string) => void; onRewind: (id: string) => void;
}) {
  if (item.kind === "user") {
    return (
      <div className="row msg-user">
        <div className="bubble">
          {item.text}
          {item.checkpoint && <button className="rewind" title="Rewind to before this" onClick={() => onRewind(item.checkpoint!)}>↺ rewind</button>}
        </div>
      </div>
    );
  }
  if (item.kind === "assistant") {
    return (
      <div className={"row msg-asst" + (planMode ? " plan" : "")}>
        <div className="who">{planMode ? "codely · plan" : "codely"}</div>
        <div className="markdown">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{item.text}</ReactMarkdown>
          {streaming && <span className="caret" />}
        </div>
      </div>
    );
  }
  if (item.kind === "error") return <div className="row msg-err">⚠ {item.text}</div>;

  const ic = item.status === "running" ? "◐" : item.status === "ok" ? "✓" : "✗";
  return (
    <div className={"row tool " + item.status + (open ? " open" : "")}>
      <div className="tool-head" onClick={() => item.output && onToggle(item.id)}>
        <span className="tool-ic">{ic}</span>
        <span className="tool-name">{item.name}</span>
        <span className="tool-arg">{summarize(item.name, item.input)}</span>
        {item.output && <span className="tool-caret">▸</span>}
      </div>
      {open && item.output && <pre className="tool-out">{item.output.slice(0, 6000)}</pre>}
    </div>
  );
}

function summarize(name: string, input: any): string {
  if (!input) return "";
  if (name === "run_bash") return input.command || "";
  if (input.pattern) return input.pattern + (input.path ? ` in ${input.path}` : "");
  if (input.path) return input.path;
  if (input.task) return input.task;
  return JSON.stringify(input).slice(0, 100);
}

function PermissionModal({ req, onDecide }: { req: PermissionReq; onDecide: (d: Decision) => void }) {
  const p = req.preview as any;
  return (
    <div className="modal-backdrop" onClick={() => onDecide("deny")}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>allow <code>{req.tool}</code>?</h3>
        {p?.kind === "diff" && <div className="sub">{p.path}</div>}
        {p?.kind === "diff" && (
          <pre className="diff">
            {(p.diff || "").split("\n").map((line: string, i: number) => (
              <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : ""}>{line + "\n"}</span>
            ))}
          </pre>
        )}
        {p?.kind === "command" && <pre className="diff"><span className="cmd">$ {p.command}</span></pre>}
        {!p?.kind && <pre className="diff">{JSON.stringify(req.input, null, 2)}</pre>}
        <div className="modal-actions">
          <button className="deny" onClick={() => onDecide("deny")}>Deny</button>
          <button className="allow-always" onClick={() => onDecide("allow_always")}>Always allow</button>
          <button className="allow" onClick={() => onDecide("allow")}>Allow once</button>
        </div>
      </div>
    </div>
  );
}
