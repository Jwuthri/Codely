"""Per-conversation state: messages, permission mode, and rewind checkpoints."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

try:
    import codely_core
except Exception:  # pragma: no cover
    codely_core = None

SYSTEM_PROMPT = """You are Codely, a precise, model-agnostic coding agent running in a user's repository.

- Work in small, verifiable steps. Prefer reading before writing.
- Use the provided tools (read_file, list_files, write_file, edit_file, run_bash, spawn_subagent) to inspect and change the codebase.
- Keep prose between tool calls short. Explain what you're about to do, then do it.
- Never fabricate file contents — read first. Match the surrounding code style.
"""

PLAN_ADDENDUM = """

[PLAN MODE ACTIVE] Do NOT modify files or run commands. Investigate read-only, then
present a concrete, numbered plan. The user will switch you out of plan mode to execute.
"""

MODES = ("default", "acceptEdits", "plan", "bypass")


def _estimate(text: str) -> int:
    if codely_core is not None:
        return codely_core.estimate_tokens(text)
    return max(1, len(text) // 4)


def project_memory(cwd: str) -> str:
    """Project instructions. CODELY.md is preferred; CLAUDE.md/AGENTS.md kept for compat."""
    # ponytail: re-reads on each turn; cache by mtime if it ever shows in a profile.
    for name in ("CODELY.md", ".codely/CODELY.md", "CLAUDE.md", "AGENTS.md"):
        p = Path(cwd) / name
        if p.is_file():
            try:
                return p.read_text(encoding="utf-8", errors="replace")[:20_000]
            except OSError:
                pass
    return ""


@dataclass
class Checkpoint:
    id: str
    msg_index: int  # len(messages) just before the user turn that opened it
    label: str
    backups: dict[str, str | None] = field(default_factory=dict)  # abs path -> original (None = new file)

    def to_dict(self) -> dict:
        return {"id": self.id, "msg_index": self.msg_index, "label": self.label, "backups": self.backups}

    @classmethod
    def from_dict(cls, d: dict) -> "Checkpoint":
        return cls(id=d["id"], msg_index=d["msg_index"], label=d["label"], backups=d.get("backups", {}))


@dataclass
class Session:
    id: str
    cwd: str
    model: str
    fast_model: str = ""  # "" = auto (cheapest in main provider)
    budget_usd: float = 0.0  # 0 = no budget cap
    system: str = SYSTEM_PROMPT
    permission_mode: str = "default"
    title: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    messages: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    auto_approve: set[str] = field(default_factory=set)
    tasks: list[dict] = field(default_factory=list)  # [{id, text, status}]
    checkpoints: list[Checkpoint] = field(default_factory=list)
    _current: Checkpoint | None = field(default=None, repr=False, compare=False)

    # --- conversation -----------------------------------------------------
    def begin_checkpoint(self, label: str) -> Checkpoint:
        cp = Checkpoint(id=uuid.uuid4().hex[:8], msg_index=len(self.messages), label=label[:60])
        self.checkpoints.append(cp)
        self._current = cp
        if not self.title:
            self.title = label[:60]
        return cp

    def backup_file(self, abs_path: str, original: str | None) -> None:
        if self._current is not None and abs_path not in self._current.backups:
            self._current.backups[abs_path] = original

    def add_user_text(self, text: str, extra_blocks: list[dict] | None = None) -> None:
        content = [{"type": "text", "text": text}, *(extra_blocks or [])]
        self.messages.append({"role": "user", "content": content})
        self.updated_at = time.time()

    def add_assistant(self, blocks: list[dict]) -> None:
        if blocks:
            self.messages.append({"role": "assistant", "content": blocks})
            self.updated_at = time.time()

    def add_tool_results(self, results: list[dict]) -> None:
        if results:
            self.messages.append({"role": "user", "content": results})
            self.updated_at = time.time()

    # --- rewind -----------------------------------------------------------
    def rewind_to(self, checkpoint_id: str) -> bool:
        """Restore file backups from this checkpoint onward and truncate messages."""
        import os

        idx = next((i for i, c in enumerate(self.checkpoints) if c.id == checkpoint_id), None)
        if idx is None:
            return False
        target = self.checkpoints[idx]
        # Restore newest-first so earlier originals win.
        for cp in reversed(self.checkpoints[idx:]):
            for path, original in cp.backups.items():
                try:
                    if original is None:
                        if os.path.exists(path):
                            os.remove(path)
                    else:
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(original)
                except OSError:
                    pass
        self.messages = self.messages[: target.msg_index]
        self.checkpoints = self.checkpoints[:idx]
        self._current = None
        self.updated_at = time.time()
        return True

    # --- views ------------------------------------------------------------
    def effective_system(self) -> str:
        system = self.system
        if mem := project_memory(self.cwd):
            system += f"\n\n# Project memory (CLAUDE.md)\n{mem}"
        from .agents import load_agents
        from .skills import load_skills

        if skills := load_skills(self.cwd):
            listing = "\n".join(f"- {s['name']}: {s['description']}" for s in skills)
            system += f"\n\n# Skills (call use_skill to load full instructions when a task matches)\n{listing}"
        if agents := load_agents(self.cwd):
            listing = "\n".join(f"- {a['name']}: {a['description']}" for a in agents)
            system += f"\n\n# Custom sub-agents (call via spawn_subagent with agent=<name>)\n{listing}"
        if self.permission_mode == "plan":
            system += PLAN_ADDENDUM
        return system

    def context_tokens(self) -> int:
        return sum(self.context_breakdown().values())

    def context_breakdown(self, tools: list | None = None) -> dict[str, int]:
        """Per-category token estimate of what's in the next request's context."""
        from .agents import load_agents

        parts: dict[str, int] = {"System prompt": _estimate(self.system)}
        if mem := project_memory(self.cwd):
            parts["Memory (CODELY.md)"] = _estimate(mem)
        if agents := load_agents(self.cwd):
            parts["Custom agents"] = _estimate("\n".join(f"- {a['name']}: {a['description']}" for a in agents))
        if self.permission_mode == "plan":
            parts["Plan mode"] = _estimate(PLAN_ADDENDUM)

        msg = 0
        for m in self.messages:
            for b in m["content"]:
                if b.get("type") == "text":
                    msg += _estimate(b["text"])
                elif b.get("type") == "tool_result":
                    msg += _estimate(str(b.get("content", "")))
                elif b.get("type") == "tool_use":
                    msg += _estimate(str(b.get("input", "")))
        parts["Messages"] = msg

        if tools:
            parts["Tool schemas"] = sum(_estimate(t.name + t.description + str(t.input_schema)) for t in tools)
        return parts

    def ui_transcript(self) -> list[dict]:
        """Rebuild the frontend transcript (used on resume/rewind)."""
        outputs: dict[str, str] = {}
        for m in self.messages:
            if m["role"] == "user":
                for b in m["content"]:
                    if b.get("type") == "tool_result":
                        outputs[b["tool_use_id"]] = str(b.get("content", ""))
        items: list[dict] = []
        for m in self.messages:
            if m["role"] == "user":
                # Only the typed text; any appended @-file context blocks are hidden.
                tb = next((b for b in m["content"] if b.get("type") == "text"), None)
                if tb:
                    items.append({"kind": "user", "text": tb["text"]})
                continue
            for b in m["content"]:
                if b.get("type") == "text":
                    items.append({"kind": "assistant", "text": b["text"]})
                elif b.get("type") == "tool_use":
                    items.append(
                        {
                            "kind": "tool",
                            "id": b["id"],
                            "name": b["name"],
                            "input": b["input"],
                            "status": "ok",
                            "output": outputs.get(b["id"], ""),
                        }
                    )
        return items

    # --- persistence ------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "cwd": self.cwd,
            "model": self.model,
            "fast_model": self.fast_model,
            "budget_usd": self.budget_usd,
            "system": self.system,
            "permission_mode": self.permission_mode,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": self.messages,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "tasks": self.tasks,
            "auto_approve": sorted(self.auto_approve),
            "checkpoints": [c.to_dict() for c in self.checkpoints],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        s = cls(
            id=d["id"],
            cwd=d["cwd"],
            model=d["model"],
            fast_model=d.get("fast_model", ""),
            budget_usd=d.get("budget_usd", 0.0),
            system=d.get("system", SYSTEM_PROMPT),
            permission_mode=d.get("permission_mode", "default"),
            title=d.get("title", ""),
            created_at=d.get("created_at", time.time()),
            updated_at=d.get("updated_at", time.time()),
            messages=d.get("messages", []),
            input_tokens=d.get("input_tokens", 0),
            output_tokens=d.get("output_tokens", 0),
            cost_usd=d.get("cost_usd", 0.0),
            tasks=d.get("tasks", []),
            auto_approve=set(d.get("auto_approve", [])),
            checkpoints=[Checkpoint.from_dict(c) for c in d.get("checkpoints", [])],
        )
        return s
