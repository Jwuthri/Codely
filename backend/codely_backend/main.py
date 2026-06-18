"""FastAPI app: REST for discovery/sessions + a WebSocket that streams an agent session.

WS protocol (JSON both ways)
  client → server: {type:"user", text}
                   {type:"permission", id, decision: "allow"|"allow_always"|"deny"}
                   {type:"set_model", model}
                   {type:"set_mode", mode: "default"|"acceptEdits"|"plan"|"bypass"}
                   {type:"set_cwd", cwd}
                   {type:"new"}
                   {type:"resume", id}
                   {type:"rewind", checkpoint_id}
                   {type:"interrupt"}
  server → client: ready / resumed / assistant_delta / checkpoint / tool_start /
                   tool_end / permission_request / usage / turn_done / rewound /
                   mode_changed / model_changed / cwd_changed / error / interrupted
"""

from __future__ import annotations

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from . import agent, store
from . import tools as tools_mod
from .agents import load_agents
from .commands import load_commands
from .skills import load_skills
from .agent import run_turn
from .mcp import MCPManager
from .registry import Registry
from .session import MODES, Session

try:
    import codely_core
except Exception:  # pragma: no cover
    codely_core = None

load_dotenv()
load_dotenv(dotenv_path=Path.cwd() / ".env")

registry = Registry()
agent.MODEL_REGISTRY = registry  # let sub-agents reach the providers
mcp_manager = MCPManager()
mcp_tools: list[str] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    global mcp_tools
    try:
        mcp_tools = await mcp_manager.start_all(tools_mod.REGISTRY)
    except Exception:
        mcp_tools = []
    try:
        await registry.discover()
    except Exception:
        pass
    yield
    await mcp_manager.stop_all()


app = FastAPI(title="Codely backend", version=__version__, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
async def health() -> dict:
    return {
        "ok": True,
        "version": __version__,
        "rust_core": codely_core is not None,
        "tools": [s.name for s in tools_mod.REGISTRY.specs()],
        "mcp_tools": mcp_tools,
    }


@app.get("/api/models")
async def models() -> dict:
    return {"models": registry.models(), "default": registry.default_model()}


@app.post("/api/models/discover")
async def models_discover() -> dict:
    added = await registry.discover()
    return {"added": added, "models": registry.models()}


@app.get("/api/files")
async def files(path: str = "") -> dict:
    from .tools.fs import _walk

    root = path or os.getcwd()
    try:
        return {"files": _walk(root, 4000)}
    except OSError:
        return {"files": []}


async def _git(cwd: str, args: list[str]) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", *args, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
        return out.decode("utf-8", "replace")
    except Exception as e:
        return f"error: {e}"


def _parse_status(porcelain: str) -> dict:
    branch, staged, unstaged, untracked = "", [], [], []
    for line in porcelain.splitlines():
        if line.startswith("## "):
            branch = line[3:].split("...")[0]
            continue
        if len(line) < 4:
            continue
        x, y, path = line[0], line[1], line[3:]
        if x == "?" and y == "?":
            untracked.append(path)
        else:
            if x != " ":
                staged.append({"code": x, "path": path})
            if y != " ":
                unstaged.append({"code": y, "path": path})
    return {"branch": branch, "staged": staged, "unstaged": unstaged, "untracked": untracked}


@app.get("/api/git/status")
async def git_status(path: str = "") -> dict:
    raw = await _git(path or os.getcwd(), ["status", "--porcelain=v1", "-b"])
    return _parse_status(raw)


@app.get("/api/git/diff")
async def git_diff(path: str = "", file: str = "", staged: bool = False) -> dict:
    args = ["diff"]
    if staged:
        args.append("--cached")
    if file:
        args.extend(["--", file])
    return {"diff": await _git(path or os.getcwd(), args)}


@app.post("/api/git/stage")
async def git_stage(req: Request) -> dict:
    body = await req.json()
    files = body.get("files") or []
    if not files:
        return {"ok": False}
    await _git(body.get("path") or os.getcwd(), ["add", "--"] + files)
    return {"ok": True}


@app.post("/api/git/unstage")
async def git_unstage(req: Request) -> dict:
    body = await req.json()
    files = body.get("files") or []
    if not files:
        return {"ok": False}
    await _git(body.get("path") or os.getcwd(), ["reset", "HEAD", "--"] + files)
    return {"ok": True}


# --- settings: edit config files in-app ---------------------------------------
# Whitelisted relative paths under cwd that the UI is allowed to read/write.
_EDITABLE = {"CODELY.md", "CLAUDE.md", ".codely/permissions.json", ".codely/hooks.json", ".codely/mcp.json"}


def _is_editable(rel: str) -> bool:
    if rel in _EDITABLE:
        return True
    # single-file agents/skills directly under their dir, no nested traversal
    for prefix in (".codely/agents/", ".codely/skills/"):
        if rel.startswith(prefix) and rel.endswith(".md") and "/" not in rel[len(prefix):]:
            return True
    return False


def _resolve_config(cwd: str, rel: str) -> Path | None:
    if not _is_editable(rel):
        return None
    p = (Path(cwd) / rel).resolve()
    try:
        p.relative_to(Path(cwd).resolve())
    except ValueError:
        return None
    return p


@app.get("/api/config")
async def config_get(path: str = "", file: str = "") -> dict:
    p = _resolve_config(path or os.getcwd(), file)
    if p is None:
        return {"error": "not editable"}
    return {"content": p.read_text(encoding="utf-8", errors="replace") if p.is_file() else "", "exists": p.is_file()}


@app.put("/api/config")
async def config_put(req: Request) -> dict:
    body = await req.json()
    p = _resolve_config(body.get("path") or os.getcwd(), body.get("file", ""))
    if p is None:
        return {"ok": False, "error": "not editable"}
    content = body.get("content", "")
    if not content:
        if p.is_file():
            p.unlink()
        return {"ok": True, "deleted": True}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return {"ok": True}


@app.get("/api/plugins")
async def plugins_list(path: str = "") -> dict:
    from . import plugins

    return {"plugins": plugins.list_installed(path or os.getcwd())}


@app.post("/api/plugins/install")
async def plugins_install(req: Request) -> dict:
    from . import plugins

    body = await req.json()
    source = (body.get("source") or "").strip()
    if not source:
        return {"ok": False, "error": "no source"}
    try:
        result = await plugins.install(body.get("path") or os.getcwd(), source)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    await mcp_reload()  # pick up any MCP servers the plugin added
    return result


@app.post("/api/plugins/uninstall")
async def plugins_uninstall(req: Request) -> dict:
    from . import plugins

    body = await req.json()
    return plugins.uninstall(body.get("path") or os.getcwd(), body.get("name", ""))


@app.get("/api/mcp")
async def mcp_status() -> dict:
    return {
        "servers": [
            {"name": c.name, "tools": [t["name"] for t in c.tools], "running": True}
            for c in mcp_manager.clients
        ],
        "registered_tools": mcp_tools,
    }


@app.post("/api/mcp/reload")
async def mcp_reload() -> dict:
    global mcp_tools
    # Drop currently-registered MCP tools, restart all configured servers.
    for tname in mcp_tools:
        tools_mod.REGISTRY.by_name.pop(tname, None)
    await mcp_manager.stop_all()
    mcp_tools = await mcp_manager.start_all(tools_mod.REGISTRY)
    return {"servers": len(mcp_manager.clients), "tools": mcp_tools}


@app.get("/api/agents")
async def agents_list(path: str = "") -> dict:
    cwd = path or os.getcwd()
    base = Path(cwd) / ".codely" / "agents"
    files = sorted(p.name for p in base.glob("*.md")) if base.is_dir() else []
    return {"agents": files, "loaded": load_agents(cwd)}


@app.get("/api/skills")
async def skills_list(path: str = "") -> dict:
    from .skills import load_skills

    cwd = path or os.getcwd()
    base = Path(cwd) / ".codely" / "skills"
    files = sorted(p.name for p in base.glob("*.md")) if base.is_dir() else []
    return {"skills": files, "loaded": load_skills(cwd)}


@app.get("/api/sessions")
async def sessions() -> dict:
    return {"sessions": store.list_sessions()}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    return {"deleted": store.delete(session_id)}


@app.get("/api/sessions/{session_id}/events")
async def session_events(session_id: str) -> dict:
    return {"events": store.get_events(session_id)}


@app.get("/api/search")
async def search(q: str = "", limit: int = 50) -> dict:
    return {"results": store.search(q, limit)}


class Connection:
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.session = self._fresh_session()
        self.pending: dict[str, asyncio.Future] = {}
        self.turn: asyncio.Task | None = None

    def _fresh_session(self) -> Session:
        return Session(
            id=uuid.uuid4().hex,
            cwd=os.environ.get("CODELY_CWD", os.getcwd()),
            model=registry.default_model() or "",
        )

    async def emit(self, event: dict) -> None:
        # Log every server-emitted event (ready/usage/streaming-delta noise excluded).
        if event.get("type") not in ("assistant_delta", "usage", "ready", "resumed", "rewound"):
            try:
                store.log_event(self.session.id, event["type"], event)
            except Exception:
                pass
        await self.ws.send_json(event)

    async def ask_permission(self, pid: str, request: dict) -> str:
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[pid] = fut
        await self.emit({"type": "permission_request", "id": pid, **request})
        try:
            return await fut
        finally:
            self.pending.pop(pid, None)

    def _ready_payload(self, kind: str) -> dict:
        return {
            "type": kind,
            "session": self.session.id,
            "model": self.session.model,
            "mode": self.session.permission_mode,
            "modes": list(MODES),
            "models": registry.models(),
            "cwd": self.session.cwd,
            "title": self.session.title,
            "transcript": self.session.ui_transcript(),
            "commands": load_commands(self.session.cwd),
            "agents": [a["name"] for a in load_agents(self.session.cwd)],
            "skills": [{"name": s["name"], "desc": s["description"]} for s in load_skills(self.session.cwd)],
            "fast_model": self.session.fast_model or registry.fast_default(self.session.model),
            "fast_auto": not self.session.fast_model,
            "budget_usd": self.session.budget_usd,
            "tasks": self.session.tasks,
            "usage": {
                "input_tokens": self.session.input_tokens,
                "output_tokens": self.session.output_tokens,
                "context_tokens": self.session.context_tokens(),
                "cost_usd": self.session.cost_usd,
            },
        }

    async def run_compare(self, text: str, models: list[str]) -> None:
        """Stream the same prompt through two models in parallel (text-only)."""
        from .providers.base import TextDelta

        async def one(slot: int, model: str) -> None:
            try:
                provider = registry.provider_for(model)
            except KeyError:
                await self.emit({"type": "compare_delta", "slot": slot, "text": f"[unknown model {model}]"})
                await self.emit({"type": "compare_done", "slot": slot})
                return
            try:
                async for ev in provider.stream(
                    model=model, messages=[{"role": "user", "content": [{"type": "text", "text": text}]}],
                    system="You are a helpful coding assistant.",
                ):
                    if isinstance(ev, TextDelta):
                        await self.emit({"type": "compare_delta", "slot": slot, "text": ev.text})
            except Exception as e:
                await self.emit({"type": "compare_delta", "slot": slot, "text": f"\n[error: {e}]"})
            await self.emit({"type": "compare_done", "slot": slot})

        await asyncio.gather(*(one(i, m) for i, m in enumerate(models[:2])))

    async def run_direct(self, command: str, display: str) -> None:
        """Execute a shell command directly (no LLM round-trip), then store the
        result in session history so a follow-up turn keeps the context."""
        from .tools.shell import _run_bash
        import uuid as _uuid

        tu_id = "sh_" + _uuid.uuid4().hex[:8]
        cp = self.session.begin_checkpoint(display)
        self.session.add_user_text(display)
        await self.emit({"type": "checkpoint", "id": cp.id, "label": cp.label})
        await self.emit({"type": "tool_start", "id": tu_id, "name": "run_bash", "input": {"command": command}})
        try:
            output = await _run_bash({"command": command}, self.session)
            ok = not output.startswith("Error")
        except Exception as e:
            output, ok = f"Error: {e}", False
        await self.emit({"type": "tool_end", "id": tu_id, "name": "run_bash", "ok": ok, "output": output})
        self.session.add_assistant([{"type": "tool_use", "id": tu_id, "name": "run_bash", "input": {"command": command}}])
        self.session.add_tool_results([{"type": "tool_result", "tool_use_id": tu_id, "content": output}])
        await self.emit({"type": "turn_done", "context_tokens": self.session.context_tokens()})
        store.save(self.session)

    async def start_turn(self, text: str, images: list[dict] | None = None) -> None:
        async def go() -> None:
            try:
                await run_turn(self.session, registry, text, self.emit, self.ask_permission, images=images)
            except asyncio.CancelledError:
                await self.emit({"type": "interrupted"})
            except Exception as e:  # pragma: no cover
                await self.emit({"type": "error", "message": str(e)})
            finally:
                store.save(self.session)

        self.turn = asyncio.create_task(go())

    async def run(self) -> None:
        await self.emit(self._ready_payload("ready"))
        while True:
            data = await self.ws.receive_json()
            t = data.get("type")
            if t == "user":
                if self.turn and not self.turn.done():
                    await self.emit({"type": "error", "message": "A turn is already running."})
                else:
                    store.log_event(self.session.id, "user", {"text": data.get("text", ""), "images": bool(data.get("images"))})
                    await self.start_turn(data.get("text", ""), data.get("images"))
            elif t == "direct":
                if self.turn and not self.turn.done():
                    await self.emit({"type": "error", "message": "A turn is already running."})
                else:
                    cmd, disp = data.get("command", ""), data.get("display", "")
                    if cmd.strip():
                        store.log_event(self.session.id, "user", {"text": disp, "direct": True})
                        self.turn = asyncio.create_task(self.run_direct(cmd, disp))
            elif t == "permission":
                fut = self.pending.get(data.get("id"))
                if fut and not fut.done():
                    fut.set_result(data.get("decision", "deny"))
            elif t == "set_model":
                self.session.model = data["model"]
                await self.emit({"type": "model_changed", "model": self.session.model})
            elif t == "set_mode":
                if data.get("mode") in MODES:
                    self.session.permission_mode = data["mode"]
                    await self.emit({"type": "mode_changed", "mode": self.session.permission_mode})
            elif t == "set_fast_model":
                self.session.fast_model = data.get("model", "")
                eff = self.session.fast_model or registry.fast_default(self.session.model)
                await self.emit({"type": "fast_model_changed", "model": eff, "auto": not self.session.fast_model})
            elif t == "set_budget":
                self.session.budget_usd = float(data.get("budget", 0) or 0)
                await self.emit({"type": "budget_changed", "budget_usd": self.session.budget_usd})
            elif t == "set_cwd":
                self.session.cwd = data["cwd"]
                await self.emit({"type": "cwd_changed", "cwd": self.session.cwd})
            elif t == "new":
                self.session = self._fresh_session()
                await self.emit(self._ready_payload("resumed"))
            elif t == "resume":
                loaded = store.load(data.get("id", ""))
                if loaded:
                    self.session = loaded
                    await self.emit(self._ready_payload("resumed"))
                else:
                    await self.emit({"type": "error", "message": "Session not found."})
            elif t == "rewind":
                if self.session.rewind_to(data.get("checkpoint_id", "")):
                    store.save(self.session)
                    payload = self._ready_payload("rewound")
                    await self.emit(payload)
                else:
                    await self.emit({"type": "error", "message": "Checkpoint not found."})
            elif t == "context_breakdown":
                breakdown = self.session.context_breakdown(tools_mod.REGISTRY.provider_tools())
                await self.emit({"type": "context_breakdown", "parts": breakdown})
            elif t == "compare":
                if not (self.turn and not self.turn.done()):
                    models = data.get("models", [])
                    if data.get("text", "").strip() and len(models) >= 2:
                        self.turn = asyncio.create_task(self.run_compare(data["text"], models))
            elif t == "compact":
                if not (self.turn and not self.turn.done()):
                    await self.emit({"type": "compacting"})
                    try:
                        await agent.compact(self.session, registry)
                        store.save(self.session)
                        await self.emit({"type": "compacted", "context_tokens": self.session.context_tokens()})
                    except Exception as e:
                        await self.emit({"type": "error", "message": f"compact failed: {e}"})
            elif t == "interrupt":
                if self.turn and not self.turn.done():
                    self.turn.cancel()


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    conn = Connection(ws)
    try:
        await conn.run()
    except WebSocketDisconnect:
        pass
    finally:
        if conn.turn and not conn.turn.done():
            conn.turn.cancel()


def main() -> None:
    import uvicorn

    host = os.environ.get("CODELY_HOST", "127.0.0.1")
    port = int(os.environ.get("CODELY_PORT", "8765"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
