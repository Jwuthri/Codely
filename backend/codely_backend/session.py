"""Per-conversation state: messages, permission mode, and rewind checkpoints."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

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

    def add_user_text(self, text: str) -> None:
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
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
        return self.system + (PLAN_ADDENDUM if self.permission_mode == "plan" else "")

    def context_tokens(self) -> int:
        total = _estimate(self.system)
        for m in self.messages:
            for b in m["content"]:
                if b.get("type") == "text":
                    total += _estimate(b["text"])
                elif b.get("type") == "tool_result":
                    total += _estimate(str(b.get("content", "")))
                elif b.get("type") == "tool_use":
                    total += _estimate(str(b.get("input", "")))
        return total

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
            for b in m["content"]:
                if m["role"] == "user" and b.get("type") == "text":
                    items.append({"kind": "user", "text": b["text"]})
                elif m["role"] == "assistant" and b.get("type") == "text":
                    items.append({"kind": "assistant", "text": b["text"]})
                elif m["role"] == "assistant" and b.get("type") == "tool_use":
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
            "system": self.system,
            "permission_mode": self.permission_mode,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": self.messages,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "auto_approve": sorted(self.auto_approve),
            "checkpoints": [c.to_dict() for c in self.checkpoints],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        s = cls(
            id=d["id"],
            cwd=d["cwd"],
            model=d["model"],
            system=d.get("system", SYSTEM_PROMPT),
            permission_mode=d.get("permission_mode", "default"),
            title=d.get("title", ""),
            created_at=d.get("created_at", time.time()),
            updated_at=d.get("updated_at", time.time()),
            messages=d.get("messages", []),
            input_tokens=d.get("input_tokens", 0),
            output_tokens=d.get("output_tokens", 0),
            cost_usd=d.get("cost_usd", 0.0),
            auto_approve=set(d.get("auto_approve", [])),
            checkpoints=[Checkpoint.from_dict(c) for c in d.get("checkpoints", [])],
        )
        return s
