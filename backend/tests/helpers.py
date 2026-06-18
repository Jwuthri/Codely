"""Shared test doubles."""

from __future__ import annotations

from codely_backend.providers.base import Done


class ScriptedProvider:
    """Yields a predetermined list of events per stream() call (one 'round' each)."""

    def __init__(self, rounds: list[list]) -> None:
        self.rounds = list(rounds)
        self.calls = 0
        self.systems: list[str] = []

    async def stream(self, *, model, messages, system=None, tools=None):
        self.systems.append(system or "")
        rnd = self.rounds[self.calls] if self.calls < len(self.rounds) else [Done()]
        self.calls += 1
        for ev in rnd:
            yield ev


class StubRegistry:
    def __init__(self, provider) -> None:
        self.provider = provider

    def provider_for(self, model_id):
        return self.provider

    def price(self, model_id):
        return (3.0, 15.0)

    def context(self, model_id):
        return 200_000

    def fast_default(self, model_id):
        return "stub-model"

    def default_model(self):
        return "stub-model"

    def models(self):
        return [{"id": "stub-model", "provider": "stub", "label": "Stub", "context": 1000, "available": True}]
