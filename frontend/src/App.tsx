import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CodelyClient,
  Decision,
  deleteSession,
  discoverModels,
  fetchEvents,
  fetchFiles,
  fetchGitDiff,
  fetchGitStatus,
  fetchSessions,
  gitStage,
  resolveBackendPort,
  searchEvents,
  type GitStatus,
} from "./api";
import Settings from "./Settings";
import type { CustomCommand, ModelInfo, Preview, ServerEvent, SessionMeta, Task, Usage, UiItem } from "./types";

interface PermissionReq { id: string; tool: string; input: any; preview: Preview; }
interface PendingImage { media_type: string; data: string; url: string; }
interface Workspace { title: string; body: string; isDiff: boolean; }
interface PItem { cmd: string; desc: string; action?: () => void; prompt?: string; body?: string; shell?: string; }

const MODE_BTNS = [
  { mode: "default", label: "Ask" },
  { mode: "acceptEdits", label: "Auto" },
  { mode: "plan", label: "Plan" },
  { mode: "bypass", label: "Bypass" },
];
const MODE_LABEL: Record<string, string> = { default: "Ask", acceptEdits: "Auto", plan: "Plan", bypass: "Bypass" };

const INIT_PROMPT =
  "Explore this repository and create a concise CODELY.md at the project root capturing: how to build, test, and run it; the architecture and key directories; and important conventions. Use write_file to create the file.";

const STARTERS = [
  { title: "Explain this repo", desc: "Map the modules and how they connect", prompt: "Give me a high-level map of this codebase — the main modules and how they fit together." },
  { title: "Find a bug", desc: "Hunt for a likely issue and fix it", prompt: "Look through the code for a likely bug and propose a fix." },
  { title: "Add tests", desc: "Cover an untested module", prompt: "Find an important module that lacks tests and write tests for it." },
  { title: "Refactor a file", desc: "Clean it up, same behavior", prompt: "Suggest and apply a clean refactor to one file without changing its behavior." },
];

function BrandMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden>
      <rect width="24" height="24" rx="6" fill="#5e6ad2" />
      <path d="M8 8l4 4-4 4" stroke="#f7f8f8" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M12.5 16.5H17" stroke="#f7f8f8" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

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
  const [modelOpen, setModelOpen] = useState(false);
  const [cwdOpen, setCwdOpen] = useState(false);
  const [cwdInput, setCwdInput] = useState("");
  const [fileList, setFileList] = useState<string[]>([]);
  const [customCmds, setCustomCmds] = useState<CustomCommand[]>([]);
  const [skills, setSkills] = useState<{ name: string; desc: string }[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [pendingImages, setPendingImages] = useState<PendingImage[]>([]);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [paneOpen, setPaneOpen] = useState(false);
  const [paneTab, setPaneTab] = useState<"output" | "git" | "events">("output");
  const [git, setGit] = useState<GitStatus>({ branch: "", staged: [], unstaged: [], untracked: [] });
  const [events, setEvents] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [searchHits, setSearchHits] = useState<any[]>([]);
  const [budget, setBudget] = useState(0);
  const [budgetOpen, setBudgetOpen] = useState(false);
  const [budgetInput, setBudgetInput] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [ctxOpen, setCtxOpen] = useState(false);
  const [ctxParts, setCtxParts] = useState<Record<string, number>>({});
  const [compareWith, setCompareWith] = useState("");
  const [compare, setCompare] = useState<{ a: string; b: string; texts: [string, string]; done: [boolean, boolean] } | null>(null);

  const clientRef = useRef<CodelyClient | null>(null);
  const openAssistant = useRef(false);
  const openThinking = useRef(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const taRef = useRef<HTMLTextAreaElement | null>(null);
  const ddRef = useRef<HTMLDivElement | null>(null);
  const cwdRef = useRef<HTMLDivElement | null>(null);
  const budgetRef = useRef<HTMLDivElement | null>(null);

  const paletteItems: PItem[] = [
    // session & navigation
    { cmd: "/new", desc: "Start a fresh session", action: () => clientRef.current?.newSession() },
    { cmd: "/clear", desc: "Clear and start fresh", action: () => clientRef.current?.newSession() },
    { cmd: "/compact", desc: "Summarize history to free context", action: () => clientRef.current?.compact() },
    { cmd: "/model", desc: "Switch the model", action: () => setModelOpen(true) },
    { cmd: "/cwd", desc: "Set the working directory", action: () => { setCwdInput(cwd); setCwdOpen(true); } },
    { cmd: "/workspace", desc: "Toggle the workspace pane", action: () => setPaneOpen((v) => !v) },
    { cmd: "/settings", desc: "Edit memory, permissions, hooks, sub-agents", action: () => setSettingsOpen(true) },
    // permission modes
    { cmd: "/ask", desc: "Mode → ask before edits", action: () => changeMode("default") },
    { cmd: "/auto", desc: "Mode → auto-approve edits", action: () => changeMode("acceptEdits") },
    { cmd: "/plan", desc: "Mode → read-only planning", action: () => changeMode("plan") },
    { cmd: "/bypass", desc: "Mode → skip all prompts", action: () => changeMode("bypass") },
    // utilities
    { cmd: "/copy", desc: "Copy the last reply", action: copyLast },
    { cmd: "/export", desc: "Download the transcript", action: exportTranscript },
    { cmd: "/retry", desc: "Resend the last message", action: retryLast },
    { cmd: "/stop", desc: "Interrupt the agent", action: () => clientRef.current?.interrupt() },
    // agent skills (prompt templates)
    { cmd: "/init", desc: "Generate a CLAUDE.md for this repo", prompt: INIT_PROMPT },
    { cmd: "/review", desc: "Review the current changes", prompt: "Run `git diff` and review the changes for bugs, edge cases, and style. List findings; don't fix yet." },
    { cmd: "/commit", desc: "Commit the changes", prompt: "Inspect the changes with git, then create a single git commit with a clear, conventional message." },
    { cmd: "/git", desc: "Run git directly  (args, no LLM)", shell: "git $ARGUMENTS" },
    { cmd: "/sh", desc: "Run a shell command directly  (args, no LLM)", shell: "$ARGUMENTS" },
    { cmd: "/test", desc: "Run tests and fix failures", prompt: "Find and run the project's test suite. If anything fails, diagnose, fix it, and re-run until green." },
    { cmd: "/security", desc: "Security review of changes", prompt: "Run `git diff` and review for security issues (injection, secrets, authz, unsafe deserialization). Report findings with severity." },
    { cmd: "/pr", desc: "Draft a PR description", prompt: "Summarize this branch's changes (git diff vs the main branch) into a concise PR title and description with a testing section." },
    { cmd: "/explain", desc: "Explain code  (args)", body: "Explain how $ARGUMENTS works, step by step — inputs, outputs, and key edge cases." },
    { cmd: "/fix", desc: "Fix a described bug  (args)", body: "Fix this bug: $ARGUMENTS. Investigate first, then apply a minimal correct fix and verify it." },
    { cmd: "/optimize", desc: "Find performance wins  (args)", body: "Inspect $ARGUMENTS for performance problems and propose concrete optimizations." },
    { cmd: "/docs", desc: "Write docs  (args)", body: "Write or update clear documentation for $ARGUMENTS, with usage examples." },
    ...customCmds.map((c) => ({ cmd: "/" + c.name, desc: c.desc || "custom command", body: c.body })),
    ...skills.map((s) => ({ cmd: "/skill:" + s.name, desc: s.desc || "skill", prompt: `Use the "${s.name}" skill via use_skill, then carry out the task.` })),
  ];

  const grouped = useMemo(() => {
    const g: Record<string, ModelInfo[]> = {};
    models.forEach((m) => { (g[m.provider] ??= []).push(m); });
    return g;
  }, [models]);
  const palette = input.startsWith("/") ? paletteItems.filter((c) => c.cmd.startsWith(input.split(" ")[0])) : [];
  const lastWord = useMemo(() => (input.match(/(\S+)$/)?.[1] ?? ""), [input]);
  const atMatches = useMemo(
    () => (!input.startsWith("/") && lastWord.startsWith("@"))
      ? fileList.filter((f) => f.toLowerCase().includes(lastWord.slice(1).toLowerCase())).slice(0, 8)
      : [],
    [lastWord, fileList, input]
  );
  const window_ = models.find((m) => m.id === model)?.context ?? 200_000;
  const ctxPct = Math.min(100, Math.round((usage.context_tokens / window_) * 100));
  const defaultModel = models.find((m) => m.available)?.id ?? "";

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

  useEffect(() => { scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" }); }, [items, perm]);
  useEffect(() => setSel(0), [input]);

  useEffect(() => {
    if (!modelOpen && !cwdOpen && !budgetOpen) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (ddRef.current && !ddRef.current.contains(t)) setModelOpen(false);
      if (cwdRef.current && !cwdRef.current.contains(t)) setCwdOpen(false);
      if (budgetRef.current && !budgetRef.current.contains(t)) setBudgetOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [modelOpen, cwdOpen, budgetOpen]);

  async function refreshGit() {
    setGit(await fetchGitStatus(clientRef.current?.port ?? 8765, cwd));
  }
  async function refreshEvents() {
    if (sessionId) setEvents(await fetchEvents(clientRef.current?.port ?? 8765, sessionId));
  }
  useEffect(() => {
    if (paneOpen && paneTab === "git") refreshGit();
    if (paneOpen && paneTab === "events") refreshEvents();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paneOpen, paneTab, cwd, sessionId, items.length]);

  useEffect(() => {
    const port = clientRef.current?.port ?? 8765;
    const id = setTimeout(async () => setSearchHits(await searchEvents(port, search)), 250);
    return () => clearTimeout(id);
  }, [search]);

  async function refreshSessions(port?: number) { setSessions(await fetchSessions(port ?? clientRef.current?.port ?? 8765)); }
  async function refreshFiles(cwd: string) { setFileList(await fetchFiles(clientRef.current?.port ?? 8765, cwd)); }

  function applyReady(e: Extract<ServerEvent, { type: "ready" | "resumed" | "rewound" }>) {
    setModels(e.models); setModel(e.model); setMode(e.mode); setCwd(e.cwd);
    setSessionId(e.session); setItems(e.transcript); setUsage(e.usage); setCustomCmds(e.commands ?? []); setSkills(e.skills ?? []); setTasks(e.tasks ?? []);
    setBudget(e.budget_usd);
    setBusy(false); openAssistant.current = false; refreshFiles(e.cwd);
  }

  function handleEvent(e: ServerEvent) {
    switch (e.type) {
      case "ready": case "resumed": case "rewound": applyReady(e); break;
      case "assistant_delta":
        openThinking.current = false;
        setItems((prev) => {
          const next = [...prev];
          if (openAssistant.current && next.length && next[next.length - 1].kind === "assistant") {
            const last = next[next.length - 1] as Extract<UiItem, { kind: "assistant" }>;
            next[next.length - 1] = { ...last, text: last.text + e.text };
          } else { openAssistant.current = true; next.push({ kind: "assistant", text: e.text }); }
          return next;
        });
        break;
      case "thinking_delta":
        openAssistant.current = false;
        setItems((prev) => {
          const next = [...prev];
          if (openThinking.current && next.length && next[next.length - 1].kind === "thinking") {
            const last = next[next.length - 1] as Extract<UiItem, { kind: "thinking" }>;
            next[next.length - 1] = { ...last, text: last.text + e.text };
          } else { openThinking.current = true; next.push({ kind: "thinking", text: e.text }); }
          return next;
        });
        break;
      case "tasks": setTasks(e.tasks); break;
      case "checkpoint":
        setItems((prev) => {
          const next = [...prev];
          for (let i = next.length - 1; i >= 0; i--) if (next[i].kind === "user") { next[i] = { ...(next[i] as any), checkpoint: e.id }; break; }
          return next;
        });
        break;
      case "tool_start":
        openAssistant.current = false; openThinking.current = false; setBusy(true);
        setItems((prev) => [...prev, { kind: "tool", id: e.id, name: e.name, input: e.input, status: "running" }]);
        break;
      case "tool_end":
        setItems((prev) => prev.map((it) => (it.kind === "tool" && it.id === e.id ? { ...it, status: e.ok ? "ok" : "err", output: e.output } : it)));
        if (!e.ok) setOpenTools((s) => new Set(s).add(e.id));
        if (e.output) setWorkspace({ title: e.name, body: e.output, isDiff: false });
        break;
      case "permission_request":
        setPerm({ id: e.id, tool: e.tool, input: e.input, preview: e.preview });
        if ((e.preview as any)?.kind === "diff") setWorkspace({ title: (e.preview as any).path, body: (e.preview as any).diff, isDiff: true });
        break;
      case "usage": setUsage({ input_tokens: e.input_tokens, output_tokens: e.output_tokens, context_tokens: e.context_tokens, cost_usd: e.cost_usd }); break;
      case "turn_done": openAssistant.current = false; setBusy(false); refreshSessions(); break;
      case "compare_delta":
        setCompare((c) => {
          if (!c) return c;
          const texts: [string, string] = [...c.texts] as [string, string];
          texts[e.slot] = (texts[e.slot] || "") + e.text;
          return { ...c, texts };
        });
        break;
      case "compare_done":
        setCompare((c) => { if (!c) return c; const done: [boolean, boolean] = [...c.done] as [boolean, boolean]; done[e.slot] = true; if (done[0] && done[1]) setBusy(false); return { ...c, done }; });
        break;
      case "context_breakdown": setCtxParts(e.parts); break;
      case "compacting": setItems((prev) => [...prev, { kind: "note", text: "Compacting context…" }]); break;
      case "compacted": setUsage((u) => ({ ...u, context_tokens: e.context_tokens })); setItems((prev) => [...prev, { kind: "note", text: "Context compacted to free space." }]); break;
      case "interrupted": openAssistant.current = false; setBusy(false); setItems((prev) => [...prev, { kind: "error", text: "Interrupted." }]); break;
      case "error": openAssistant.current = false; setBusy(false); setItems((prev) => [...prev, { kind: "error", text: e.message }]); break;
      case "model_changed": setModel(e.model); break;
      case "mode_changed": setMode(e.mode); break;
      case "cwd_changed": setCwd(e.cwd); refreshFiles(e.cwd); break;
      case "fast_model_changed": break;
      case "budget_changed": setBudget(e.budget_usd); break;
      case "budget_exceeded": setBusy(false); setItems((prev) => [...prev, { kind: "note", text: `Budget $${e.budget_usd.toFixed(2)} reached — stopped.` }]); break;
      case "note": setItems((prev) => [...prev, { kind: "note", text: e.text }]); break;
    }
  }

  function submitText(text: string, images: { media_type: string; data: string }[] = [], display?: string) {
    if (!text.trim() || busy || !connected) return;
    setItems((prev) => [...prev, { kind: "user", text: display ?? text }]);
    openAssistant.current = false; setBusy(true);
    clientRef.current?.user(text, images);
  }
  function submit() {
    const text = input.trim();
    if (!text || busy || !connected) return;
    if (compareWith) {
      const aLabel = models.find((m) => m.id === model)?.label ?? model;
      const bLabel = models.find((m) => m.id === compareWith)?.label ?? compareWith;
      setCompare({ a: aLabel, b: bLabel, texts: ["", ""], done: [false, false] });
      setBusy(true);
      clientRef.current?.compare(text, [model, compareWith]);
      setInput("");
      return;
    }
    submitText(text, pendingImages.map(({ media_type, data }) => ({ media_type, data })));
    setInput(""); setPendingImages([]);
  }
  function copyLast() {
    const last = [...items].reverse().find((it) => it.kind === "assistant") as any;
    if (last) navigator.clipboard?.writeText(last.text);
  }
  function retryLast() {
    const last = [...items].reverse().find((it) => it.kind === "user") as any;
    if (last) submitText(last.text);
  }
  function exportTranscript() {
    const md = items.map((it) => {
      if (it.kind === "user") return `## You\n\n${it.text}`;
      if (it.kind === "assistant") return `## Codely\n\n${it.text}`;
      if (it.kind === "tool") return `\`${it.name}\` ${summarize(it.name, it.input)}\n\n${(it.output || "").slice(0, 2000)}`;
      if (it.kind === "note") return `_${it.text}_`;
      if (it.kind === "error") return `**Error:** ${it.text}`;
      return "";
    }).join("\n\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([md], { type: "text/markdown" }));
    a.download = `codely-${(sessionId || "session").slice(0, 8)}.md`;
    a.click();
  }

  function runCommand(item: PItem) {
    const typed = input.trim();
    const args = input.split(/\s+/).slice(1).join(" ");
    if (item.action) item.action();
    else if (item.shell !== undefined) {
      const cmd = item.shell.split("$ARGUMENTS").join(args).trim();
      if (cmd && !busy && connected) {
        setItems((prev) => [...prev, { kind: "user", text: typed }]);
        setBusy(true);
        clientRef.current?.directCommand(cmd, typed);
      }
    }
    else if (item.prompt) submitText(item.prompt, [], typed);
    else if (item.body !== undefined) {
      const expanded = item.body.includes("$ARGUMENTS")
        ? item.body.split("$ARGUMENTS").join(args)
        : args ? item.body + "\n\n" + args : item.body;
      submitText(expanded, [], typed);
    }
    setInput("");
  }
  function completeMention(f: string) { setInput(input.slice(0, input.length - lastWord.length) + "@" + f + " "); taRef.current?.focus(); }
  function changeMode(m: string) { setMode(m); clientRef.current?.setMode(m); }
  function cycleMode() { const o = MODE_BTNS.map((b) => b.mode); changeMode(o[(o.indexOf(mode) + 1) % o.length]); }
  function pickModel(id: string) { setModel(id); clientRef.current?.setModel(id); setModelOpen(false); }
  function applyBudget() { clientRef.current?.setBudget(parseFloat(budgetInput) || 0); setBudgetOpen(false); }
  function applyCwd() { const p = cwdInput.trim(); if (p) clientRef.current?.setCwd(p); setCwdOpen(false); }
  function executePlan() {
    changeMode("acceptEdits");
    submitText("Proceed — implement the plan above.");
  }
  function decide(d: Decision) { if (!perm) return; clientRef.current?.permission(perm.id, d); setPerm(null); }

  function onPaste(e: React.ClipboardEvent) {
    const list = e.clipboardData?.items;
    if (!list) return;
    for (const it of list) {
      if (it.type.startsWith("image/")) {
        const file = it.getAsFile();
        if (!file) continue;
        const reader = new FileReader();
        reader.onload = () => {
          const url = String(reader.result);
          setPendingImages((p) => [...p, { media_type: file.type, data: url.split(",")[1], url }]);
        };
        reader.readAsDataURL(file);
      }
    }
  }

  function onKey(e: React.KeyboardEvent) {
    const cmd = palette.length > 0;
    const at = !cmd && atMatches.length > 0;
    const n = cmd ? palette.length : at ? atMatches.length : 0;
    if (n) {
      if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => (s + 1) % n); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => (s - 1 + n) % n); return; }
      if (e.key === "Enter") { e.preventDefault(); cmd ? runCommand(palette[sel]) : completeMention(atMatches[sel]); return; }
      if (e.key === "Escape" && cmd) { setInput(""); return; }
    }
    if (e.key === "Tab" && e.shiftKey) { e.preventDefault(); cycleMode(); return; }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
  }

  const showPlanBar = mode === "plan" && !busy && items.some((it) => it.kind === "assistant");
  const currentLabel = models.find((m) => m.id === model)?.label ?? "Select model";
  const paneShown = paneOpen;

  return (
    <div className={"app" + (paneShown ? " with-pane" : "")}>
      <aside className="rail">
        <div className="brand"><BrandMark size={20} /><span className="brand-name">codely</span></div>
        <button className="new-btn" onClick={() => clientRef.current?.newSession()}>+ New session</button>
        <input className="search" value={search} placeholder="Search…" onChange={(e) => setSearch(e.target.value)} />
        <div className="sessions">
          {search.trim() ? (
            searchHits.length === 0 ? <div className="sessions-empty">no matches</div>
            : searchHits.map((h, i) => (
                <button key={i} className="session-open hit" onClick={() => { clientRef.current?.resume(h.session_id); setSearch(""); }}>
                  <div className="session-title">{h.session_title}</div>
                  <div className="session-meta">{h.kind} · {eventSummary(h).slice(0, 60)}</div>
                </button>
              ))
          ) : sessions.length === 0 ? (
            <div className="sessions-empty">no saved sessions</div>
          ) : sessions.map((s) => (
            <div key={s.id} className={"session " + (s.id === sessionId ? "active" : "")}>
              <button className="session-open" onClick={() => clientRef.current?.resume(s.id)} title={s.cwd}>
                <div className="session-title">{s.title}</div>
                <div className="session-meta">{s.model?.split("/").pop()} · {s.messages} msg</div>
              </button>
              <button className="session-del" title="Delete" onClick={async () => { await deleteSession(clientRef.current!.port, s.id); refreshSessions(); }}>×</button>
            </div>
          ))}
        </div>
        <div className="rail-foot">model-agnostic agent</div>
      </aside>

      <div className="main">
        <main className="transcript" ref={scrollRef}>
          {items.length === 0 ? (
            <div className="empty">
              <BrandMark size={44} />
              <h1>codely</h1>
              <p>Put any model to work in <code>{cwd ? cwd.split("/").pop() : "your repo"}</code>.</p>
              <div className="starters">
                {STARTERS.map((s) => (
                  <button key={s.title} className="starter" onClick={() => { setInput(s.prompt); taRef.current?.focus(); }}>
                    <span className="starter-title">{s.title}</span>
                    <span className="starter-desc">{s.desc}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="stream">
              {items.map((it, i) => (
                <Node key={i} item={it}
                  streaming={busy && i === items.length - 1 && (it.kind === "assistant" || it.kind === "thinking")}
                  planMode={mode === "plan"}
                  open={it.kind === "tool" && openTools.has(it.id)}
                  onToggle={(id) => setOpenTools((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; })}
                  onRewind={(id) => clientRef.current?.rewind(id)} />
              ))}
              {showPlanBar && <div className="plan-bar"><button onClick={executePlan}>▶ Execute this plan</button></div>}
            </div>
          )}
        </main>

        {perm && <PermissionModal req={perm} onDecide={decide} />}
        {settingsOpen && <Settings port={clientRef.current?.port ?? 8765} cwd={cwd} onClose={() => setSettingsOpen(false)} />}
        {compare && (
          <div className="modal-backdrop" onClick={() => { if (compare.done[0] && compare.done[1]) setCompare(null); }}>
            <div className="compare" onClick={(e) => e.stopPropagation()}>
              <div className="compare-head"><span>Model comparison</span><button className="pane-x" onClick={() => { clientRef.current?.interrupt(); setCompare(null); setBusy(false); }}>×</button></div>
              <div className="compare-cols">
                {[0, 1].map((slot) => (
                  <div key={slot} className="compare-col">
                    <div className="compare-col-head"><span className="dd-dot" />{slot === 0 ? compare.a : compare.b}{!compare.done[slot] && <span className="think-live">·</span>}</div>
                    <div className="compare-body markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{compare.texts[slot] || ""}</ReactMarkdown></div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        <div className="dock">
          <TaskPanel tasks={tasks} />
          {palette.length > 0 && (
            <div className="palette">
              <div className="palette-hdr">commands</div>
              {palette.map((c, i) => (
                <div key={c.cmd} ref={i === sel ? (el) => el?.scrollIntoView({ block: "nearest" }) : undefined}
                  className={"palette-item " + (i === sel ? "sel" : "")} onMouseEnter={() => setSel(i)} onMouseDown={(e) => { e.preventDefault(); runCommand(c); }}>
                  <span className="palette-cmd">{c.cmd}</span><span className="palette-desc">{c.desc}</span>
                </div>
              ))}
            </div>
          )}
          {palette.length === 0 && atMatches.length > 0 && (
            <div className="palette">
              <div className="palette-hdr">files</div>
              {atMatches.map((f, i) => (
                <div key={f} className={"palette-item " + (i === sel ? "sel" : "")} onMouseEnter={() => setSel(i)} onMouseDown={(e) => { e.preventDefault(); completeMention(f); }}>
                  <span className="palette-desc" style={{ fontFamily: "var(--mono)", fontSize: 12.5 }}>@{f}</span>
                </div>
              ))}
            </div>
          )}

          {pendingImages.length > 0 && (
            <div className="thumbs">
              {pendingImages.map((im, i) => (
                <div key={i} className="thumb">
                  <img src={im.url} alt="" />
                  <button onClick={() => setPendingImages((p) => p.filter((_, j) => j !== i))}>×</button>
                </div>
              ))}
            </div>
          )}

          <div className="dock-input">
            <textarea ref={taRef} value={input}
              placeholder={busy ? "working…" : "Message codely…   @ files · / commands · paste an image"}
              onChange={(e) => setInput(e.target.value)} onKeyDown={onKey} onPaste={onPaste} />
            {busy ? <button className="stop" onClick={() => clientRef.current?.interrupt()}>Stop</button>
                  : <button className="send" onClick={submit} disabled={!connected}>Send</button>}
          </div>

          <div className="dock-controls">
            <div className="modesw">
              {MODE_BTNS.map((b) => (<button key={b.mode} className={mode === b.mode ? "active " + b.mode : ""} onClick={() => changeMode(b.mode)}>{b.label}</button>))}
            </div>

            {compareWith && (
              <button className="vs-chip" onClick={() => setCompareWith("")} title="Cancel comparison">
                vs {models.find((m) => m.id === compareWith)?.label ?? compareWith} ×
              </button>
            )}

            <div className="dd" ref={cwdRef}>
              <button className="cwd-chip" onClick={() => { setCwdInput(cwd); setCwdOpen((v) => !v); }} title={cwd}>
                <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden><path d="M1.6 4.4a1 1 0 011-1h3.1l1.3 1.5h6.4a1 1 0 011 1v6a1 1 0 01-1 1H2.6a1 1 0 01-1-1V4.4z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round" /></svg>
                {cwd ? cwd.split("/").pop() : "set cwd"}
              </button>
              {cwdOpen && (
                <div className="cwd-pop">
                  <div className="cwd-pop-label">Working directory</div>
                  <input autoFocus value={cwdInput} placeholder="/path/to/repo" onChange={(e) => setCwdInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") applyCwd(); if (e.key === "Escape") setCwdOpen(false); }} />
                  <button onClick={applyCwd}>Set</button>
                </div>
              )}
            </div>

            <div className="dd" ref={ddRef}>
              <button className="cwd-chip" onClick={() => setModelOpen((v) => !v)} title="Model · sub-agents auto-route to the cheapest in the same provider">
                ⚡ {model === defaultModel ? "auto" : currentLabel}
              </button>
              {modelOpen && (
                <div className="dd-panel">
                  <div className="dd-group">
                    model
                    <button className="dd-mini" onClick={async (e) => { e.stopPropagation(); const m = await discoverModels(clientRef.current?.port ?? 8765); if (m.length) setModels(m); }}>↻ discover</button>
                  </div>
                  <div className={"dd-opt " + (model === defaultModel ? "on" : "")} onClick={() => defaultModel && pickModel(defaultModel)}>
                    Auto · {models.find((m) => m.id === defaultModel)?.label ?? "default"}
                    {model === defaultModel && <span className="check">✓</span>}
                  </div>
                  {Object.entries(grouped).map(([prov, list]) => (
                    <div key={prov}>
                      <div className="dd-group">{prov}</div>
                      {list.map((m) => (
                        <div key={m.id} className={"dd-opt " + (m.available ? "" : "disabled") + (m.id === model && m.id !== defaultModel ? " on" : "")} onClick={() => m.available && pickModel(m.id)}>
                          {m.label}{m.id === model && m.id !== defaultModel && <span className="check">✓</span>}{!m.available && <span className="nokey">no key</span>}
                          {m.available && m.id !== model && (
                            <button className="dd-vs" title="Compare against this model" onClick={(e) => { e.stopPropagation(); setCompareWith(compareWith === m.id ? "" : m.id); setModelOpen(false); }}>
                              {compareWith === m.id ? "vs ✓" : "vs"}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="dd" ref={budgetRef}>
              <button className="cwd-chip" onClick={() => { setBudgetInput(budget ? String(budget) : ""); setBudgetOpen((v) => !v); }} title="Spend cap for this session">
                {budget > 0 ? `budget $${budget}` : "no budget"}
              </button>
              {budgetOpen && (
                <div className="cwd-pop">
                  <div className="cwd-pop-label">Session budget (USD, 0 = off)</div>
                  <input autoFocus type="number" min="0" step="0.5" value={budgetInput} placeholder="0.00"
                    onChange={(e) => setBudgetInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") applyBudget(); if (e.key === "Escape") setBudgetOpen(false); }} />
                  <button onClick={applyBudget}>Set</button>
                </div>
              )}
            </div>

            <button className={"pane-toggle " + (workspace ? "has" : "")} onClick={() => setPaneOpen((v) => !v)} title="Toggle workspace">⧉</button>
            <button className="pane-toggle" onClick={() => setSettingsOpen(true)} title="Settings — memory · permissions · hooks · sub-agents">⚙</button>

            <div className="spacer" />
            <div className="dd">
              <button className="ctx-meter" title="Click for context breakdown" onClick={() => { setCtxOpen((v) => !v); clientRef.current?.contextBreakdown(); }}>
                <div className="ctx-bar"><div className="ctx-fill" style={{ width: ctxPct + "%" }} /></div>
                <span className="meta">{ctxPct}%</span>
              </button>
              {ctxOpen && <CtxPopover parts={ctxParts} ctx={usage.context_tokens} window={window_} onClose={() => setCtxOpen(false)} />}
            </div>
            <span className="meta">${usage.cost_usd.toFixed(4)}</span>
            <span className={"status-dot " + (connected ? "on" : "off")}><span className="dot" />{connected ? "online" : "offline"}</span>
          </div>
        </div>
      </div>

      {paneShown && (
        <aside className="pane">
          <div className="pane-tabs">
            <button className={paneTab === "output" ? "active" : ""} onClick={() => setPaneTab("output")}>Output</button>
            <button className={paneTab === "git" ? "active" : ""} onClick={() => setPaneTab("git")}>Git</button>
            <button className={paneTab === "events" ? "active" : ""} onClick={() => setPaneTab("events")}>Events</button>
            <div className="spacer" />
            {paneTab === "git" && <button className="pane-x" onClick={refreshGit} title="Refresh">↻</button>}
            {paneTab === "events" && <button className="pane-x" onClick={refreshEvents} title="Refresh">↻</button>}
            <button className="pane-x" onClick={() => setPaneOpen(false)}>×</button>
          </div>
          {paneTab === "output" ? (
            workspace ? (
              workspace.isDiff ? (
                <pre className="diff">
                  {workspace.body.split("\n").map((line, i) => (
                    <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : ""}>{line + "\n"}</span>
                  ))}
                </pre>
              ) : (
                <pre className="pane-out"><b className="pane-sub">{workspace.title}</b>{"\n\n" + workspace.body}</pre>
              )
            ) : (
              <div className="pane-empty">No output yet — tool results and diffs appear here.</div>
            )
          ) : paneTab === "git" ? (
            <GitPanel git={git} port={clientRef.current?.port ?? 8765} cwd={cwd} onChange={refreshGit}
              onCommit={() => submitText("Inspect the staged changes with git, then create a single git commit with a clear, conventional message.")} />
          ) : (
            <EventsPanel events={events} />
          )}
        </aside>
      )}
    </div>
  );
}

function Node({ item, streaming, planMode, open, onToggle, onRewind }: {
  item: UiItem; streaming: boolean; planMode: boolean; open: boolean;
  onToggle: (id: string) => void; onRewind: (id: string) => void;
}) {
  if (item.kind === "user") {
    return (
      <div className="node node-user">
        <div className="node-label">you</div>
        <div className="node-body user-text">
          {item.text}
          {item.checkpoint && <button className="rewind" title="Rewind to before this" onClick={() => onRewind(item.checkpoint!)}>↺ rewind</button>}
        </div>
      </div>
    );
  }
  if (item.kind === "assistant") {
    return (
      <div className="node node-asst">
        <div className="node-label">codely{planMode ? " · plan" : ""}</div>
        <div className={"node-body markdown" + (planMode ? " plan" : "")}>
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{item.text}</ReactMarkdown>
          {streaming && <span className="caret" />}
        </div>
      </div>
    );
  }
  if (item.kind === "thinking") return <ThinkingNode text={item.text} streaming={streaming} />;
  if (item.kind === "note") return <div className="node node-note"><div className="node-body note-text">{item.text}</div></div>;
  if (item.kind === "error") return <div className="node node-err"><div className="node-body msg-err">⚠ {item.text}</div></div>;

  const ic = item.status === "running" ? "◐" : item.status === "ok" ? "✓" : "✗";
  return (
    <div className={"node node-tool " + item.status}>
      <div className={"tool " + item.status + (open ? " open" : "") + (item.output ? " has-out" : "")}>
        <div className="tool-head" onClick={() => item.output && onToggle(item.id)}>
          <span className="tool-ic">{ic}</span>
          <span className="tool-name">{item.name}</span>
          <span className="tool-arg">{summarize(item.name, item.input)}</span>
          {item.output && <span className="tool-caret">▸</span>}
        </div>
        {open && item.output && <pre className="tool-out">{item.output.slice(0, 6000)}</pre>}
      </div>
    </div>
  );
}

const GIT_CODE: Record<string, { label: string; color: string }> = {
  M: { label: "modified", color: "amber" },
  A: { label: "added", color: "emerald" },
  D: { label: "deleted", color: "crimson" },
  R: { label: "renamed", color: "blue" },
  C: { label: "copied", color: "blue" },
  U: { label: "conflict", color: "crimson" },
  "?": { label: "untracked", color: "slate" },
};

function GitPanel({ git, port, cwd, onChange, onCommit }: {
  git: GitStatus; port: number; cwd: string; onChange: () => void; onCommit: () => void;
}) {
  const [openFile, setOpenFile] = useState<{ path: string; staged: boolean } | null>(null);
  const [diff, setDiff] = useState("");
  const total = git.staged.length + git.unstaged.length + git.untracked.length;

  async function toggleFile(path: string, staged: boolean) {
    if (openFile?.path === path && openFile?.staged === staged) { setOpenFile(null); setDiff(""); return; }
    setOpenFile({ path, staged });
    setDiff(await fetchGitDiff(port, cwd, path, staged));
  }
  async function stage(files: string[], unstage = false) {
    await gitStage(port, cwd, files, unstage);
    setOpenFile(null); setDiff("");
    onChange();
  }

  if (total === 0 && !git.branch) {
    return <div className="pane-empty">Not a git repository (or git unavailable).</div>;
  }

  return (
    <div className="git2">
      <div className="git2-head">
        <span className="git2-branch"><svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden><path d="M5 3a2 2 0 100 4 2 2 0 000-4zm0 6a2 2 0 100 4 2 2 0 000-4zm6-6a2 2 0 100 4 2 2 0 000-4zM5 7v2m6-2c0 2-3 2-6 2" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/></svg> {git.branch || "no branch"}</span>
        <span className="meta">{total === 0 ? "clean" : `${total} change${total === 1 ? "" : "s"}`}</span>
      </div>

      <GitSection title="Staged" files={git.staged} accent="emerald" actionLabel="Unstage"
        onAction={(files) => stage(files, true)}
        onClick={(f) => toggleFile(f, true)} openFile={openFile?.staged ? openFile.path : null} />

      <GitSection title="Changed" files={git.unstaged} accent="amber" actionLabel="Stage"
        onAction={(files) => stage(files, false)}
        onClick={(f) => toggleFile(f, false)} openFile={!openFile?.staged ? openFile?.path ?? null : null} />

      {git.untracked.length > 0 && (
        <GitSection title="Untracked" files={git.untracked.map((p) => ({ code: "?", path: p }))} accent="slate"
          actionLabel="Stage" onAction={(files) => stage(files, false)}
          onClick={() => { /* no diff for untracked */ }} openFile={null} />
      )}

      {openFile && (
        <div className="git2-diff-wrap">
          <div className="git2-diff-head"><span>{openFile.staged ? "staged" : "unstaged"} · {openFile.path}</span><button onClick={() => { setOpenFile(null); setDiff(""); }}>×</button></div>
          <pre className="diff">
            {(diff || "no diff").split("\n").map((line, i) => (
              <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : ""}>{line + "\n"}</span>
            ))}
          </pre>
        </div>
      )}

      <div className="git2-foot">
        <button className="git2-commit" disabled={git.staged.length === 0} onClick={onCommit}>
          Commit {git.staged.length > 0 && <span className="badge">{git.staged.length}</span>}
        </button>
      </div>
    </div>
  );
}

function GitSection({ title, files, accent, actionLabel, onAction, onClick, openFile }: {
  title: string; files: { code: string; path: string }[]; accent: string;
  actionLabel: string; onAction: (files: string[]) => void; onClick: (path: string) => void; openFile: string | null;
}) {
  if (files.length === 0) return null;
  return (
    <div className="git2-sec">
      <div className="git2-sec-head">
        <span className={"git2-dot " + accent} /> {title}
        <span className="meta">{files.length}</span>
        <div className="spacer" />
        <button className="git2-sec-act" onClick={() => onAction(files.map((f) => f.path))}>{actionLabel} all</button>
      </div>
      {files.map((f) => {
        const info = GIT_CODE[f.code] || { label: f.code, color: "slate" };
        return (
          <div key={f.path} className={"git2-file " + (openFile === f.path ? "open" : "")}>
            <button className="git2-file-row" onClick={() => onClick(f.path)}>
              <span className={"git2-code " + info.color}>{f.code === "?" ? "U" : f.code}</span>
              <span className="git2-path">{f.path}</span>
              <span className="git2-label">{info.label}</span>
            </button>
            <button className="git2-act" onClick={(e) => { e.stopPropagation(); onAction([f.path]); }}>{actionLabel}</button>
          </div>
        );
      })}
    </div>
  );
}

const EV_META: Record<string, { icon: string; color: string; label: string }> = {
  user: { icon: "▸", color: "indigo", label: "You" },
  checkpoint: { icon: "◇", color: "slate", label: "checkpoint" },
  tool_start: { icon: "◐", color: "amber", label: "tool" },
  tool_end: { icon: "✓", color: "emerald", label: "tool result" },
  permission_request: { icon: "?", color: "amber", label: "permission" },
  subagent_start: { icon: "▷", color: "indigo", label: "sub-agent" },
  subagent_tool_start: { icon: "◐", color: "amber", label: "sub tool" },
  subagent_tool_end: { icon: "✓", color: "emerald", label: "sub result" },
  subagent_done: { icon: "✓", color: "indigo", label: "sub-agent done" },
  turn_done: { icon: "●", color: "slate", label: "turn done" },
  error: { icon: "⚠", color: "crimson", label: "error" },
  note: { icon: "·", color: "slate", label: "note" },
  budget_exceeded: { icon: "$", color: "crimson", label: "budget" },
  compacting: { icon: "≡", color: "slate", label: "compacting" },
  compacted: { icon: "≡", color: "slate", label: "compacted" },
};

function relativeTime(ts: number): string {
  const s = Math.max(1, Math.floor((Date.now() / 1000) - ts));
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m";
  if (s < 86400) return Math.floor(s / 3600) + "h";
  return Math.floor(s / 86400) + "d";
}

function EventsPanel({ events }: { events: any[] }) {
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  if (events.length === 0) return <div className="pane-empty">No events yet for this session.</div>;

  // Group events into "turns" — each user message opens a new group.
  const turns: any[][] = [];
  for (const ev of events) {
    if (ev.kind === "user" || turns.length === 0) turns.push([ev]);
    else turns[turns.length - 1].push(ev);
  }

  return (
    <div className="events2">
      {turns.map((group, gi) => (
        <div key={gi} className="ev-turn">
          {group.map((ev) => {
            const m = EV_META[ev.kind] || { icon: "·", color: "slate", label: ev.kind };
            const open = expanded.has(ev.id);
            return (
              <div key={ev.id} className={"ev2 " + (ev.parent ? "nested " : "") + (open ? "open" : "")}>
                <button className="ev2-row" onClick={() => setExpanded((s) => { const n = new Set(s); n.has(ev.id) ? n.delete(ev.id) : n.add(ev.id); return n; })}>
                  <span className={"ev2-ic " + m.color}>{m.icon}</span>
                  <span className="ev2-kind">{m.label}</span>
                  <span className="ev2-summary">{eventSummary(ev)}</span>
                  <span className="ev2-time">{relativeTime(ev.ts)}</span>
                </button>
                {open && <pre className="ev2-json">{JSON.stringify(ev.payload, null, 2)}</pre>}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function fmtTok(n: number): string {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + "M";
  if (n >= 1_000) return (n / 1_000).toFixed(1) + "k";
  return n.toString();
}

function CtxPopover({ parts, ctx, window: win, onClose }: { parts: Record<string, number>; ctx: number; window: number; onClose: () => void }) {
  const total = ctx || Object.values(parts).reduce((a, b) => a + b, 0);
  const used = Object.values(parts).reduce((a, b) => a + b, 0);
  const free = Math.max(0, win - used);
  const rows = [...Object.entries(parts).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]), ["Free space", free] as [string, number]];
  return (
    <div className="ctx-pop" onMouseLeave={onClose}>
      <div className="ctx-pop-head">
        <span>Context window</span>
        <span className="meta">{fmtTok(total)} / {fmtTok(win)} ({Math.round((used / win) * 100)}%)</span>
      </div>
      {rows.map(([k, v]) => (
        <div key={k} className={"ctx-row" + (k === "Free space" ? " free" : "")}>
          <span className="ctx-name">{k}</span>
          <span className="ctx-val">{fmtTok(v)}</span>
          <span className="ctx-pct">{((v / win) * 100).toFixed(1)}%</span>
        </div>
      ))}
    </div>
  );
}

function eventSummary(ev: any): string {
  const p = ev.payload || {};
  if (p.text) return String(p.text);
  if (p.tool) return `${p.tool}${p.input ? " " + JSON.stringify(p.input).slice(0, 80) : ""}${p.output ? " → " + String(p.output).slice(0, 80) : ""}`;
  if (p.message) return String(p.message);
  if (p.command) return `$ ${p.command}`;
  if (p.task) return String(p.task);
  return JSON.stringify(p).slice(0, 120);
}

function ThinkingNode({ text, streaming }: { text: string; streaming: boolean }) {
  const [open, setOpen] = useState(true);
  const show = streaming || open;
  return (
    <div className="node node-think">
      <button className="think-head" onClick={() => setOpen((v) => !v)}>
        <span className="think-ic">✦</span> thinking {streaming && <span className="think-live">·</span>}
        <span className="think-caret">{show ? "▾" : "▸"}</span>
      </button>
      {show && <div className="think-body">{text}{streaming && <span className="caret" />}</div>}
    </div>
  );
}

function TaskPanel({ tasks }: { tasks: Task[] }) {
  if (tasks.length === 0) return null;
  const done = tasks.filter((t) => t.status === "done").length;
  return (
    <div className="tasks">
      <div className="tasks-head"><span>Tasks</span><span className="meta">{done}/{tasks.length}</span></div>
      {tasks.map((t) => (
        <div key={t.id} className={"task task-" + t.status}>
          <span className="task-box">{t.status === "done" ? "✓" : t.status === "in_progress" ? "◐" : "○"}</span>
          <span className="task-text">{t.text}</span>
        </div>
      ))}
    </div>
  );
}

function summarize(name: string, input: any): string {
  if (!input) return "";
  if (name === "run_bash") return input.command || "";
  if (name === "web_fetch") return input.url || "";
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
