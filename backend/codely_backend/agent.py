"""The agentic loop.

Streams model output, runs tools with permission gating that respects the
session's permission mode, feeds results back, and repeats until the model stops
calling tools. Also hosts read-only sub-agents (spawn_subagent tool)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Awaitable, Callable

from . import safety
from . import tools as tools_mod
from .agents import load_agents
from .providers.base import Done, TextDelta, ThinkingDelta, ToolUse, Usage
from .session import Session

SUBAGENT_SYSTEM = (
    "You are a focused, read-only research sub-agent. Investigate the task using "
    "your available tools, then report concise findings. Do not attempt edits unless your tools allow it."
)

_MENTION = re.compile(r"@([^\s`'\"]+)")


def expand_mentions(text: str, cwd: str, max_files: int = 6, max_bytes: int = 20_000) -> list[dict]:
    """Turn @path tokens that point at real files into context blocks for the model."""
    blocks: list[dict] = []
    seen: set[str] = set()
    for rel in _MENTION.findall(text):
        if rel in seen or len(blocks) >= max_files:
            continue
        seen.add(rel)
        p = (Path(cwd) / rel).resolve()
        if p.is_file():
            try:
                body = p.read_text(encoding="utf-8", errors="replace")[:max_bytes]
            except OSError:
                continue
            blocks.append({"type": "text", "text": f"Contents of @{rel}:\n```\n{body}\n```"})
    return blocks

Emit = Callable[[dict], Awaitable[None]]
AskPermission = Callable[[str, dict], Awaitable[str]]

MAX_STEPS = 60
SUBAGENT_MAX_STEPS = 12

# Set by main at startup so sub-agents can reach the model providers.
MODEL_REGISTRY = None


def _auto_decision(session: Session, name: str, sensitive: bool) -> str | None:
    """Return 'allow', 'plan_block', or None (=ask the user)."""
    if not sensitive:
        return "allow"
    mode = session.permission_mode
    if mode == "plan":
        return "plan_block"
    if mode == "bypass":
        return "allow"
    if mode == "acceptEdits" and name in ("write_file", "edit_file"):
        return "allow"
    if name in session.auto_approve:
        return "allow"
    return None


async def _summarize(provider, model: str, convo: str) -> str:
    out: list[str] = []
    prompt = (
        "Summarize this coding conversation so work can continue with the detail lost. "
        "Preserve decisions made, file paths touched, and any open tasks. Be concise.\n\n" + convo
    )
    async for ev in provider.stream(
        model=model, messages=[{"role": "user", "content": [{"type": "text", "text": prompt}]}],
        system="You compress conversations without losing actionable detail.",
    ):
        if isinstance(ev, TextDelta):
            out.append(ev.text)
    return "".join(out).strip()


async def compact(session: Session, model_registry) -> str:
    """Replace the message history with a summary, freeing context."""
    convo = []
    for m in session.messages:
        for b in m["content"]:
            if b.get("type") == "text":
                convo.append(f"{m['role']}: {b['text']}")
            elif b.get("type") == "tool_use":
                convo.append(f"assistant called {b['name']}({b['input']})")
            elif b.get("type") == "tool_result":
                convo.append(f"result: {str(b.get('content',''))[:500]}")
    provider = model_registry.provider_for(session.model)
    summary = await _summarize(provider, session.model, "\n".join(convo)[:60_000])
    session.messages = [{"role": "user", "content": [{"type": "text", "text": f"[Summary of earlier conversation]\n{summary}"}]}]
    return summary


async def run_turn(
    session: Session,
    model_registry,
    user_text: str,
    emit: Emit,
    ask_permission: AskPermission,
    tool_registry: "tools_mod.ToolRegistry | None" = None,
    images: list[dict] | None = None,
) -> None:
    registry = tool_registry or tools_mod.REGISTRY

    # Auto-compact when context is ~85% full, so the turn doesn't blow the window.
    window = model_registry.context(session.model)
    if session.messages and session.context_tokens() > 0.85 * window:
        await emit({"type": "compacting"})
        try:
            await compact(session, model_registry)
            await emit({"type": "compacted", "context_tokens": session.context_tokens()})
        except Exception:
            pass

    extra = expand_mentions(user_text, session.cwd)
    for im in (images or [])[:6]:
        if im.get("data"):
            extra.append({"type": "image", "media_type": im.get("media_type", "image/png"), "data": im["data"]})
    cp = session.begin_checkpoint(user_text)
    session.add_user_text(user_text, extra)
    await emit({"type": "checkpoint", "id": cp.id, "label": cp.label})
    provider_tools = registry.provider_tools()
    fallback_used = False

    for _ in range(MAX_STEPS):
        if session.budget_usd and session.cost_usd >= session.budget_usd:
            await emit({"type": "budget_exceeded", "cost_usd": session.cost_usd, "budget_usd": session.budget_usd})
            return

        provider = model_registry.provider_for(session.model)
        text_buf: list[str] = []
        tool_uses: list[ToolUse] = []

        try:
            async for ev in provider.stream(
                model=session.model,
                messages=session.messages,
                system=session.effective_system(),
                tools=provider_tools,
            ):
                if isinstance(ev, TextDelta):
                    text_buf.append(ev.text)
                    await emit({"type": "assistant_delta", "text": ev.text})
                elif isinstance(ev, ThinkingDelta):
                    await emit({"type": "thinking_delta", "text": ev.text})
                elif isinstance(ev, ToolUse):
                    tool_uses.append(ev)
                elif isinstance(ev, Usage):
                    session.input_tokens += ev.input_tokens
                    session.output_tokens += ev.output_tokens
                    pin, pout = model_registry.price(session.model)
                    session.cost_usd += (ev.input_tokens * pin + ev.output_tokens * pout) / 1_000_000
                    await emit(
                        {
                            "type": "usage",
                            "input_tokens": session.input_tokens,
                            "output_tokens": session.output_tokens,
                            "context_tokens": session.context_tokens(),
                            "cost_usd": session.cost_usd,
                        }
                    )
        except Exception as e:
            other = model_registry.first_available_other(session.model)
            if not fallback_used and other:
                fallback_used = True
                session.model = other
                await emit({"type": "model_changed", "model": other})
                await emit({"type": "note", "text": f"Provider error; switched to {other}."})
                continue
            await emit({"type": "error", "message": str(e)})
            return

        blocks: list[dict] = []
        full_text = "".join(text_buf)
        if full_text.strip():
            blocks.append({"type": "text", "text": full_text})
        for tu in tool_uses:
            blocks.append({"type": "tool_use", "id": tu.id, "name": tu.name, "input": tu.input})
        session.add_assistant(blocks)

        if not tool_uses:
            await emit({"type": "turn_done", "context_tokens": session.context_tokens()})
            return

        results: list[dict] = []
        for tu in tool_uses:
            spec = registry.get(tu.name)
            await emit({"type": "tool_start", "id": tu.id, "name": tu.name, "input": tu.input})

            if spec is None:
                content = f"Error: unknown tool '{tu.name}'."
                await emit({"type": "tool_end", "id": tu.id, "name": tu.name, "ok": False, "output": content})
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
                continue

            gate_reason = await safety.gate(session.cwd, tu.name, tu.input)
            if gate_reason:
                content = f"Blocked: {gate_reason}"
                await emit({"type": "tool_end", "id": tu.id, "name": tu.name, "ok": False, "output": content})
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
                continue

            decision = _auto_decision(session, tu.name, spec.sensitive)
            if decision == "plan_block":
                content = f"[plan mode] Did not run {tu.name}; proposing only. Switch out of plan mode to execute."
                await emit({"type": "tool_end", "id": tu.id, "name": tu.name, "ok": False, "output": content})
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
                continue
            if decision is None:
                preview = await spec.preview(tu.input, session) if spec.preview else {}
                verdict = await ask_permission(tu.id, {"tool": tu.name, "input": tu.input, "preview": preview})
                if verdict == "deny":
                    content = "User denied this action."
                    await emit({"type": "tool_end", "id": tu.id, "name": tu.name, "ok": False, "output": content})
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
                    continue
                if verdict == "allow_always":
                    session.auto_approve.add(tu.name)

            try:
                content = await spec.handler(tu.input, session)
                ok = not content.startswith("Error")
            except Exception as e:
                content, ok = f"Error: {e}", False

            await emit({"type": "tool_end", "id": tu.id, "name": tu.name, "ok": ok, "output": content})
            if tu.name == "set_tasks":
                await emit({"type": "tasks", "tasks": session.tasks})
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})

        session.add_tool_results(results)

    await emit({"type": "error", "message": f"Stopped after {MAX_STEPS} steps."})


async def run_subagent(session: Session, task: str, agent: str | None = None, parent: str | None = None) -> str:
    """A nested investigation. Routes to the fast model (or a custom agent's config)."""
    from . import store

    if MODEL_REGISTRY is None:
        return "Error: sub-agent unavailable (no model registry)."

    model = session.fast_model or MODEL_REGISTRY.fast_default(session.model)
    system = SUBAGENT_SYSTEM
    tool_names = set(tools_mod.READONLY_TOOLS)
    if agent:
        cfg = next((a for a in load_agents(session.cwd) if a["name"] == agent), None)
        if cfg:
            model = cfg["model"] or model
            system = cfg["prompt"] or system
            if cfg["tools"]:
                tool_names = set(cfg["tools"]) & set(tools_mod.REGISTRY.by_name)

    try:
        provider = MODEL_REGISTRY.provider_for(model)
    except KeyError:
        model = session.model
        provider = MODEL_REGISTRY.provider_for(model)
    sub_tools = tools_mod.REGISTRY.subset(tool_names)
    messages: list[dict] = [{"role": "user", "content": [{"type": "text", "text": task}]}]
    final = ""
    store.log_event(session.id, "subagent_start", {"agent": agent or "default", "model": model, "task": task}, parent=parent)

    for _ in range(SUBAGENT_MAX_STEPS):
        text_buf: list[str] = []
        tool_uses: list[ToolUse] = []
        async for ev in provider.stream(
            model=model, messages=messages, system=system, tools=sub_tools.provider_tools()
        ):
            if isinstance(ev, TextDelta):
                text_buf.append(ev.text)
            elif isinstance(ev, ToolUse):
                tool_uses.append(ev)

        full = "".join(text_buf)
        blocks: list[dict] = []
        if full.strip():
            blocks.append({"type": "text", "text": full})
        for tu in tool_uses:
            blocks.append({"type": "tool_use", "id": tu.id, "name": tu.name, "input": tu.input})
        messages.append({"role": "assistant", "content": blocks})

        if not tool_uses:
            final = full
            break

        results: list[dict] = []
        for tu in tool_uses:
            spec = sub_tools.get(tu.name)
            store.log_event(session.id, "subagent_tool_start", {"tool": tu.name, "input": tu.input}, parent=parent)
            if spec is None:
                content = f"Error: tool '{tu.name}' is not available to sub-agents."
            else:
                try:
                    content = await spec.handler(tu.input, session)
                except Exception as e:
                    content = f"Error: {e}"
            store.log_event(session.id, "subagent_tool_end", {"tool": tu.name, "output": content[:2000]}, parent=parent)
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
        messages.append({"role": "user", "content": results})

    store.log_event(session.id, "subagent_done", {"output": final[:2000]}, parent=parent)
    return final or "(sub-agent produced no summary)"
