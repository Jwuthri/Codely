from codely_backend.agent import run_turn
from codely_backend.providers.base import Done, TextDelta, Usage
from codely_backend.registry import Registry
from codely_backend.session import Session
from helpers import ScriptedProvider, StubRegistry


def test_registry_price():
    r = Registry()
    assert r.price("claude-opus-4-8") == (5.0, 25.0)
    assert r.price("gpt-4o") == (2.5, 10.0)
    assert r.price("does-not-exist") == (0.0, 0.0)


async def test_cost_accumulates_in_usage_event(tmp_path):
    provider = ScriptedProvider([[TextDelta("hi"), Usage(1000, 500), Done()]])
    s = Session(id="s", cwd=str(tmp_path), model="stub-model")
    events = []

    async def emit(e):
        events.append(e)

    async def ask(pid, req):
        return "allow"

    await run_turn(s, StubRegistry(provider), "hello", emit, ask)
    usage = [e for e in events if e["type"] == "usage"][-1]
    expected = (1000 * 3.0 + 500 * 15.0) / 1_000_000  # StubRegistry price = (3, 15)
    assert abs(usage["cost_usd"] - expected) < 1e-9
    assert abs(s.cost_usd - expected) < 1e-9
