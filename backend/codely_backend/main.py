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
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import __version__
from . import agent, store
from . import tools as tools_mod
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
    yield
    await mcp_manager.stop_all()


app = FastAPI(title="Codely backend", version=__version__, lifespan=lifespan)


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


@app.get("/api/sessions")
async def sessions() -> dict:
    return {"sessions": store.list_sessions()}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    return {"deleted": store.delete(session_id)}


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
            "usage": {
                "input_tokens": self.session.input_tokens,
                "output_tokens": self.session.output_tokens,
                "context_tokens": self.session.context_tokens(),
                "cost_usd": self.session.cost_usd,
            },
        }

    async def start_turn(self, text: str) -> None:
        async def go() -> None:
            try:
                await run_turn(self.session, registry, text, self.emit, self.ask_permission)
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
                    await self.start_turn(data.get("text", ""))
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
