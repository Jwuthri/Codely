"""The agentic loop.

Streams model output, runs tools with permission gating that respects the
session's permission mode, feeds results back, and repeats until the model stops
calling tools. Also hosts read-only sub-agents (spawn_subagent tool)."""

from __future__ import annotations

from typing import Awaitable, Callable

from . import tools as tools_mod
from .providers.base import Done, TextDelta, ToolUse, Usage
from .session import Session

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


async def run_turn(
    session: Session,
    model_registry,
    user_text: str,
    emit: Emit,
    ask_permission: AskPermission,
    tool_registry: "tools_mod.ToolRegistry | None" = None,
) -> None:
    registry = tool_registry or tools_mod.REGISTRY
    cp = session.begin_checkpoint(user_text)
    session.add_user_text(user_text)
    await emit({"type": "checkpoint", "id": cp.id, "label": cp.label})
    provider_tools = registry.provider_tools()

    for _ in range(MAX_STEPS):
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
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})

        session.add_tool_results(results)

    await emit({"type": "error", "message": f"Stopped after {MAX_STEPS} steps."})


async def run_subagent(session: Session, task: str) -> str:
    """A nested, read-only investigation. Shares model + cwd; can't edit."""
    if MODEL_REGISTRY is None:
        return "Error: sub-agent unavailable (no model registry)."

    provider = MODEL_REGISTRY.provider_for(session.model)
    sub_tools = tools_mod.REGISTRY.subset(tools_mod.READONLY_TOOLS)
    system = (
        "You are a focused, read-only research sub-agent. Investigate the task using "
        "read_file and list_files only, then report concise findings. Do not attempt edits."
    )
    messages: list[dict] = [{"role": "user", "content": [{"type": "text", "text": task}]}]
    final = ""

    for _ in range(SUBAGENT_MAX_STEPS):
        text_buf: list[str] = []
        tool_uses: list[ToolUse] = []
        async for ev in provider.stream(
            model=session.model, messages=messages, system=system, tools=sub_tools.provider_tools()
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
            if spec is None:
                content = f"Error: tool '{tu.name}' is not available to sub-agents."
            else:
                try:
                    content = await spec.handler(tu.input, session)
                except Exception as e:
                    content = f"Error: {e}"
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": content})
        messages.append({"role": "user", "content": results})

    return final or "(sub-agent produced no summary)"
